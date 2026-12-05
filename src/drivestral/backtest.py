"""Scoring: MAE, WAPE, quantile coverage, pinball loss, seasonal-naive baseline.

Pure NumPy + Polars, no ClickHouse and no model: the same functions score the
demo forecast, the rolling backtest and (later) the live agent pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Sequence

import numpy as np
import polars as pl

SEASON_HOURS = 168  # same hour, one week earlier
BASELINE_NAME = "seasonal_naive_168h"


@dataclass(frozen=True)
class Score:
    """Aggregate error of one block of points."""

    points: int
    mae: float
    wape: float
    q90_coverage: float
    naive_mae: float
    naive_wape: float

    @property
    def skill_wape(self) -> float:
        """Fraction of the baseline's WAPE removed. >0 beats seasonal naive."""
        return 1.0 - self.wape / self.naive_wape if self.naive_wape else float("nan")


def seasonal_naive(
    values: np.ndarray,
    origin: int,
    horizon: int,
    season: int = SEASON_HOURS,
) -> np.ndarray:
    """Same-hour-last-week prediction for [origin, origin + horizon).

    Args:
        values: (series, time) matrix spanning at least `origin + horizon`.
        origin: index of the first hour to predict.
    """
    start = origin - season
    if start < 0:
        raise ValueError(
            f"no week of history before index {origin}; need origin >= {season}"
        )
    return values[:, start : start + horizon]


def mae(actual: np.ndarray, pred: np.ndarray) -> float:
    return float(np.mean(np.abs(actual - pred)))


def wape(actual: np.ndarray, pred: np.ndarray) -> float:
    """Weighted absolute percentage error = sum|e| / sum(actual)."""
    total = float(np.sum(actual))
    if total <= 0:
        return float("nan")
    return float(np.sum(np.abs(actual - pred)) / total)


def coverage(actual: np.ndarray, upper: np.ndarray) -> float:
    return float(np.mean(actual <= upper))


def pinball(actual: np.ndarray, pred: np.ndarray, level: float) -> float:
    """Quantile (pinball) loss for one level; lower is better."""
    error = actual - pred
    return float(np.mean(np.maximum(level * error, (level - 1.0) * error)))


def score(
    actual: np.ndarray,
    q50: np.ndarray,
    q90: np.ndarray,
    naive: np.ndarray,
) -> Score:
    """Score a block of points against Timestral Q50 and the naive baseline."""
    return Score(
        points=int(np.size(actual)),
        mae=mae(actual, q50),
        wape=wape(actual, q50),
        q90_coverage=coverage(actual, q90),
        naive_mae=mae(actual, naive),
        naive_wape=wape(actual, naive),
    )


def forecast_points(
    zone_ids: Sequence[str],
    as_of: Sequence[datetime],
    values: np.ndarray,
    levels: np.ndarray,
) -> pl.DataFrame:
    """(series, variates, horizon, quantiles) -> one row per origin x zone x hour."""
    q10 = _level(values, levels, 0.1)
    q50 = _level(values, levels, 0.5)
    q90 = _level(values, levels, 0.9)
    rows: list[dict[str, object]] = []
    for b, origin in enumerate(as_of):
        for v, zone_id in enumerate(zone_ids):
            for h in range(values.shape[2]):
                rows.append(
                    {
                        "zone_id": str(zone_id),
                        "as_of": _utc(origin),
                        "ts": _utc(origin + timedelta(hours=h)),
                        "step": h + 1,
                        "q10": float(q10[b, v, h]),
                        "q50": float(q50[b, v, h]),
                        "q90": float(q90[b, v, h]),
                        "quantiles": [float(x) for x in values[b, v, h]],
                    }
                )
    return pl.DataFrame(rows)


def result_points(
    zone_ids: Sequence[str],
    as_of: Sequence[datetime],
    actual: np.ndarray,
    q50: np.ndarray,
    q10: np.ndarray,
    q90: np.ndarray,
    naive: np.ndarray,
) -> pl.DataFrame:
    """One row per origin x zone x hour: what happened vs what we said."""
    rows: list[dict[str, object]] = []
    for b, origin in enumerate(as_of):
        for v, zone_id in enumerate(zone_ids):
            for h in range(actual.shape[2]):
                rows.append(
                    {
                        "zone_id": str(zone_id),
                        "as_of": _utc(origin),
                        "ts": _utc(origin + timedelta(hours=h)),
                        "step": h + 1,
                        "actual": int(actual[b, v, h]),
                        "pred_q50": float(q50[b, v, h]),
                        "pred_q10": float(q10[b, v, h]),
                        "pred_q90": float(q90[b, v, h]),
                        "naive": float(naive[b, v, h]),
                    }
                )
    return pl.DataFrame(rows)


def scores_by_zone(
    results: pl.DataFrame,
    catalog: pl.DataFrame,
) -> pl.DataFrame:
    """Aggregate point-level results into one row per zone."""
    return (
        results.group_by("zone_id")
        .agg(
            pl.len().alias("points"),
            (pl.col("actual") - pl.col("pred_q50")).abs().mean().alias("mae"),
            (
                (pl.col("actual") - pl.col("pred_q50")).abs().sum()
                / pl.col("actual").sum()
            ).alias("wape"),
            (pl.col("actual") <= pl.col("pred_q90")).mean().alias("q90_coverage"),
            (pl.col("actual") - pl.col("naive")).abs().mean().alias("naive_mae"),
            (
                (pl.col("actual") - pl.col("naive")).abs().sum()
                / pl.col("actual").sum()
            ).alias("naive_wape"),
        )
        .with_columns((1 - pl.col("wape") / pl.col("naive_wape")).alias("skill_wape"))
        .join(
            catalog.select("zone_id", "zone_name", "borough"),
            on="zone_id",
            how="left",
        )
        .sort("mae")
    )


def overall(results: pl.DataFrame) -> pl.DataFrame:
    """Pool every point into one line.

    Pooled, not a mean of per-zone means: WAPE must be sum|e| / sum(actual),
    otherwise a 5-pickup zone weighs as much as Midtown.
    """
    return results.select(
        pl.len().alias("points"),
        (pl.col("actual") - pl.col("pred_q50")).abs().mean().alias("mae"),
        (
            (pl.col("actual") - pl.col("pred_q50")).abs().sum()
            / pl.col("actual").sum()
        ).alias("wape"),
        (pl.col("actual") <= pl.col("pred_q90")).mean().alias("q90_coverage"),
        (pl.col("actual") - pl.col("naive")).abs().mean().alias("naive_mae"),
        (
            (pl.col("actual") - pl.col("naive")).abs().sum()
            / pl.col("actual").sum()
        ).alias("naive_wape"),
    ).with_columns((1 - pl.col("wape") / pl.col("naive_wape")).alias("skill_wape"))


def _level(values: np.ndarray, levels: np.ndarray, level: float) -> np.ndarray:
    index = int(np.abs(levels - level).argmin())
    if abs(float(levels[index]) - level) > 1e-6:
        raise ValueError(f"quantile {level} not present in {levels.tolist()}")
    return values[..., index]


@dataclass(frozen=True)
class BacktestWindows:
    """Everything one rolling-origin backtest needs, sliced from a (V, T) matrix."""

    origins: list[int]
    contexts: np.ndarray   # (B, V, context_steps)
    actuals: np.ndarray    # (B, V, horizon)
    naive: np.ndarray      # (B, V, horizon)


def rolling_windows(
    values: np.ndarray,
    origins: Sequence[int],
    *,
    context_steps: int = 504,
    horizon: int = 24,
    season: int = SEASON_HOURS,
) -> BacktestWindows:
    """Slice context / actual / seasonal-naive blocks for every origin index."""
    total = values.shape[1]
    origin_list = [int(origin) for origin in origins]
    if not origin_list:
        raise ValueError("no origins requested")
    if min(origin_list) - max(context_steps, season) < 0:
        raise ValueError("not enough history before the first origin")
    if max(origin_list) + horizon > total:
        raise ValueError("an origin has no full horizon of actuals")

    return BacktestWindows(
        origins=origin_list,
        contexts=np.stack(
            [values[:, origin - context_steps : origin] for origin in origin_list]
        ),
        actuals=np.stack([values[:, origin : origin + horizon] for origin in origin_list]),
        naive=np.stack([seasonal_naive(values, origin, horizon, season) for origin in origin_list]),
    )


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
