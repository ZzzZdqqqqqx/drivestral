"""Timestral 24 h demand forecasts on ClickHouse data, plus the backtest.

Flow (one ClickHouse read, one model call, one ClickHouse write):

    ForecastSpec ─► fetch_context()  SQL, strictly ts < as_of  ─► (zones, hours) matrix
                 ─► run_timestral()  Timestral, 21 quantiles    ─► (zones, horizon, 21)
                 ─► forecasts table  q10 / q50 / q90 + all levels + model metadata

Backtest scoring is pure SQL (INSERT … SELECT joining forecasts to actuals), and the
seasonal naive baseline (same hour last week) is computed in ClickHouse too.

Leakage guards:
- `as_of` bounds every context query (`ts < as_of`); the LLM never sets it.
- Windows ending after HOLDOUT_START are refused unless `allow_holdout=True`.

torch / timestral are imported lazily so the rest of the package works without them.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from time import perf_counter

import numpy as np
import polars as pl
from clickhouse_connect.driver.client import Client

from drivestral.ch import query_df
from drivestral.config import REPO_ROOT
from drivestral.ingest import DEMAND_TABLE, ensure_schema

FORECASTS_TABLE = "forecasts"
BACKTEST_TABLE = "backtest_results"
DDL_PATH = REPO_ROOT / "sql" / "002_forecast.sql"

MODEL_SIZES = ("5M", "28M", "123M", "209M")
SEASON_H = 168  # seasonal naive: same hour, one week earlier

# Dataset covers 2015-01-01 00:00 .. 2015-06-30 23:00 (hourly labels, UTC-typed).
# The last 8 days are the judging holdout: never forecast into them while tuning.
HOLDOUT_START = datetime(2015, 6, 23, tzinfo=timezone.utc)
DATA_END = datetime(2015, 7, 1, tzinfo=timezone.utc)


class HoldoutLeak(ValueError):
    """A forecast window would read or score the untouched holdout."""


# ---------------------------------------------------------------------------
# spec


@dataclass(frozen=True)
class ForecastSpec:
    """What to forecast. Same spec ⇒ same spec_hash ⇒ cached forecast reused."""

    as_of: datetime                      # first forecast hour; context is ts < as_of
    zones: tuple[str, ...] | None = None  # None = all active zones
    context_h: int = 504                 # 3 weeks of hourly history
    horizon_h: int = 24
    model_size: str = "28M"
    multivariate: bool = True            # zones as jointly-forecast variates of one series
    min_mean_per_h: float = 1.0          # "active" = at least this many pickups/h in context

    def __post_init__(self) -> None:
        if self.model_size not in MODEL_SIZES:
            raise ValueError(f"model_size must be one of {MODEL_SIZES}, got {self.model_size!r}")
        object.__setattr__(self, "as_of", _utc(self.as_of))
        if self.zones is not None:
            object.__setattr__(self, "zones", tuple(sorted(set(self.zones))))

    @property
    def model_name(self) -> str:
        return f"Timestral-{self.model_size}"

    @property
    def end(self) -> datetime:
        return self.as_of + timedelta(hours=self.horizon_h)

    @property
    def context_start(self) -> datetime:
        return self.as_of - timedelta(hours=self.context_h)

    @property
    def variant(self) -> str:
        return f"{self.model_name}/{'mv' if self.multivariate else 'uni'}/ctx{self.context_h}"

    def to_json(self) -> str:
        d = asdict(self)
        d["as_of"] = self.as_of.isoformat()
        return json.dumps(d, sort_keys=True)

    def hash(self) -> str:
        return hashlib.sha1(self.to_json().encode()).hexdigest()[:16]


def check_window(spec: ForecastSpec, allow_holdout: bool = False) -> None:
    if spec.context_start < datetime(2015, 1, 1, tzinfo=timezone.utc):
        raise ValueError(f"context starts before the data ({spec.context_start:%Y-%m-%d %H:%M})")
    if spec.end > DATA_END:
        raise ValueError(f"horizon ends after the data ({spec.end:%Y-%m-%d %H:%M})")
    if spec.end > HOLDOUT_START and not allow_holdout:
        raise HoldoutLeak(
            f"window [{spec.as_of:%Y-%m-%d %H:%M}, {spec.end:%Y-%m-%d %H:%M}) overlaps the "
            f"holdout starting {HOLDOUT_START:%Y-%m-%d}; pass allow_holdout=True only for judging."
        )


# ---------------------------------------------------------------------------
# model


@lru_cache(maxsize=4)
def load_model(size: str = "28M", device: str = "cpu"):
    """Download once (HF cache), load once per process."""
    from timestral import TimestralForecaster

    return TimestralForecaster.from_pretrained(f"mistralai/Timestral-{size}", device=device)


def run_timestral(
    model, context: np.ndarray, horizon: int, multivariate: bool, chunk: int = 128
) -> np.ndarray:
    """(zones, T) context → (zones, horizon, Q) quantiles.

    multivariate=True feeds the zones as variates of a single series (B=1, V=zones):
    Timestral's variate-attention layers let zones inform each other.
    multivariate=False forecasts each zone independently (B=zones, V=1), in chunks.
    """
    if multivariate:
        out = model.forecast(context[None], prediction_length=horizon).quantiles[0]
        return out.float().cpu().numpy()
    parts = [
        model.forecast(context[i : i + chunk, None, :], prediction_length=horizon)
        .quantiles[:, 0]
        .float()
        .cpu()
        .numpy()
        for i in range(0, len(context), chunk)
    ]
    return np.concatenate(parts, axis=0)


# ---------------------------------------------------------------------------
# data


def fetch_context(client: Client, spec: ForecastSpec) -> tuple[list[str], np.ndarray]:
    """One query → (zone_ids, float32 matrix (zones, context_h)); NaN = missing hour.

    Bounded by `ts < as_of` here, in code: nothing after as_of can reach the model.
    """
    params: dict[str, object] = {
        "start": spec.context_start,
        "as_of": spec.as_of,
        "min_total": spec.min_mean_per_h * spec.context_h,
    }
    zone_filter = ""
    if spec.zones:
        zone_filter = "AND zone_id IN {zones:Array(String)}"
        params["zones"] = list(spec.zones)

    result = client.query(
        f"""
        SELECT zone_id,
               toUInt32(dateDiff('hour', {{start:DateTime('UTC')}}, ts)) AS i,
               toFloat32(pickups) AS y
        FROM {DEMAND_TABLE}
        WHERE ts >= {{start:DateTime('UTC')}} AND ts < {{as_of:DateTime('UTC')}}
          {zone_filter}
          AND zone_id IN (
              SELECT zone_id FROM {DEMAND_TABLE}
              WHERE ts >= {{start:DateTime('UTC')}} AND ts < {{as_of:DateTime('UTC')}}
              GROUP BY zone_id HAVING sum(pickups) >= {{min_total:Float64}}
          )
        """,
        parameters=params,
    )
    if not result.row_count:
        raise ValueError(f"no active zone in context for {spec}")
    zone_col, idx_col, y_col = result.result_columns
    zones, rows = np.unique(np.asarray(zone_col, dtype=object), return_inverse=True)
    matrix = np.full((len(zones), spec.context_h), np.nan, dtype=np.float32)
    matrix[rows, np.asarray(idx_col, dtype=np.int64)] = np.asarray(y_col, dtype=np.float32)
    return [str(z) for z in zones], matrix


# ---------------------------------------------------------------------------
# forecast


def forecast(
    client: Client,
    spec: ForecastSpec,
    *,
    trace_id: str = "",
    reuse: bool = True,
    allow_holdout: bool = False,
    device: str = "cpu",
) -> pl.DataFrame:
    """Forecast `spec`, persist it, return one row per (zone, hour).

    If the same spec was already forecast, the stored run is returned (no model call).
    """
    check_window(spec, allow_holdout)
    spec_hash = spec.hash()
    if reuse:
        cached = load_forecast(client, spec_hash=spec_hash)
        if not cached.is_empty():
            return cached

    zones, context = fetch_context(client, spec)
    model = load_model(spec.model_size, device)
    t0 = perf_counter()
    q = run_timestral(model, context, spec.horizon_h, spec.multivariate)  # (Z, H, Q)
    runtime_s = perf_counter() - t0

    levels = [round(x, 4) for x in model.quantile_levels]
    i10, i50, i90 = (levels.index(x) for x in (0.1, 0.5, 0.9))
    n_z, n_h, _ = q.shape
    forecast_id = uuid.uuid4().hex
    hours = [spec.as_of + timedelta(hours=h) for h in range(n_h)]
    flat = q.reshape(n_z * n_h, -1)

    columns = {
        "forecast_id": [forecast_id] * len(flat),
        "trace_id": [trace_id] * len(flat),
        "spec_hash": [spec_hash] * len(flat),
        "spec": [spec.to_json()] * len(flat),
        "model": [spec.model_name] * len(flat),
        "multivariate": [spec.multivariate] * len(flat),
        "context_window": [spec.context_h] * len(flat),
        "horizon": [spec.horizon_h] * len(flat),
        "as_of": [spec.as_of] * len(flat),
        "runtime_s": [runtime_s] * len(flat),
        "zone_id": [z for z in zones for _ in range(n_h)],
        "ts": hours * n_z,
        "q10": flat[:, i10].tolist(),
        "q50": flat[:, i50].tolist(),
        "q90": flat[:, i90].tolist(),
        "quantiles": flat.tolist(),
    }
    client.insert(
        FORECASTS_TABLE,
        list(columns.values()),
        column_names=list(columns),
        column_oriented=True,
    )
    return pl.DataFrame({k: v for k, v in columns.items() if k not in ("spec", "quantiles")})


def load_forecast(
    client: Client, *, spec_hash: str | None = None, forecast_id: str | None = None
) -> pl.DataFrame:
    """Latest stored run for a spec_hash, or one forecast_id."""
    if forecast_id is None:
        if spec_hash is None:
            raise ValueError("pass spec_hash or forecast_id")
        where = (
            f"forecast_id = (SELECT argMax(forecast_id, created_at) FROM {FORECASTS_TABLE} "
            "WHERE spec_hash = {h:String})"
        )
    else:
        where = "forecast_id = {h:String}"
    return query_df(
        client,
        f"""
        SELECT forecast_id, trace_id, spec_hash, model, multivariate, context_window, horizon,
               as_of, runtime_s, zone_id, ts, q10, q50, q90
        FROM {FORECASTS_TABLE} WHERE {where} ORDER BY zone_id, ts
        """,
        {"h": forecast_id or spec_hash},
    )


# ---------------------------------------------------------------------------
# backtest (scoring in SQL)


def backtest_windows(n: int = 8, every_days: int = 5, horizon_h: int = 24) -> list[datetime]:
    """`n` as_of dates ending right before the holdout; 5-day spacing rotates weekdays."""
    last = HOLDOUT_START - timedelta(hours=horizon_h)
    return sorted(last - timedelta(days=every_days * k) for k in range(n))


def score_forecast(client: Client, forecast_id: str, run_id: str, variant: str) -> None:
    """Join a stored forecast to actuals and write per-zone metrics."""
    client.command(
        f"""
        INSERT INTO {BACKTEST_TABLE}
            (run_id, window_start, variant, forecast_id, zone_id, n,
             sum_pred, sum_actual, sum_abs_err, q90_hits, band_hits)
        SELECT {{run_id:String}}, any(f.as_of), {{variant:String}}, {{fid:String}}, zone_id, count(),
               sum(f.q50), sum(a.pickups), sum(abs(f.q50 - a.pickups)),
               countIf(a.pickups <= f.q90), countIf(a.pickups BETWEEN f.q10 AND f.q90)
        FROM {FORECASTS_TABLE} AS f
        INNER JOIN {DEMAND_TABLE} AS a USING (zone_id, ts)
        WHERE f.forecast_id = {{fid:String}}
        GROUP BY zone_id
        """,
        parameters={"run_id": run_id, "variant": variant, "fid": forecast_id},
    )


def score_seasonal_naive(
    client: Client, forecast_id: str, run_id: str, as_of: datetime, horizon_h: int = 24
) -> None:
    """Baseline on the same zones and hours: prediction = pickups 168 h earlier.

    Requires horizon_h <= 168, so every prediction is read from before as_of.
    """
    assert horizon_h <= SEASON_H
    client.command(
        f"""
        INSERT INTO {BACKTEST_TABLE}
            (run_id, window_start, variant, forecast_id, zone_id, n,
             sum_pred, sum_actual, sum_abs_err, q90_hits, band_hits)
        SELECT {{run_id:String}}, {{as_of:DateTime('UTC')}}, 'seasonal_naive', {{fid:String}}, zone_id, count(),
               sum(lw.pickups), sum(a.pickups), sum(abs(toInt64(lw.pickups) - toInt64(a.pickups))),
               NULL, NULL
        FROM (
            SELECT zone_id, ts - INTERVAL {SEASON_H} HOUR AS lw_ts, pickups FROM {DEMAND_TABLE}
            WHERE ts >= {{as_of:DateTime('UTC')}} AND ts < {{end:DateTime('UTC')}}
              AND zone_id IN (SELECT zone_id FROM {FORECASTS_TABLE} WHERE forecast_id = {{fid:String}})
        ) AS a
        INNER JOIN (
            SELECT zone_id, ts AS lw_ts, pickups FROM {DEMAND_TABLE}
            WHERE ts >= {{lw_start:DateTime('UTC')}} AND ts < {{lw_end:DateTime('UTC')}}
        ) AS lw USING (zone_id, lw_ts)
        GROUP BY zone_id
        """,
        parameters={
            "run_id": run_id,
            "fid": forecast_id,
            "as_of": _utc(as_of),
            "end": _utc(as_of) + timedelta(hours=horizon_h),
            "lw_start": _utc(as_of) - timedelta(hours=SEASON_H),
            "lw_end": _utc(as_of) + timedelta(hours=horizon_h - SEASON_H),
        },
    )


def run_backtest(
    client: Client,
    specs: list[ForecastSpec],
    *,
    run_id: str | None = None,
    log=print,
) -> str:
    """Forecast + score every spec, and the seasonal naive once per window."""
    run_id = run_id or f"bt-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
    naive_done: set[datetime] = set()
    for spec in specs:
        t0 = perf_counter()
        fc = forecast(client, spec)  # check_window() refuses the holdout
        fid = fc["forecast_id"][0]
        score_forecast(client, fid, run_id, spec.variant)
        if spec.as_of not in naive_done:
            score_seasonal_naive(client, fid, run_id, spec.as_of, spec.horizon_h)
            naive_done.add(spec.as_of)
        log(f"{spec.as_of:%Y-%m-%d %a} {spec.variant:<28} zones={fc['zone_id'].n_unique():>3} "
            f"model={fc['runtime_s'][0]:6.1f}s total={perf_counter() - t0:6.1f}s")
    return run_id


def backtest_summary(client: Client, run_id: str, by_window: bool = False) -> pl.DataFrame:
    """Exact roll-up from counts. WAPE/MAE on q50; coverage on the quantile bands."""
    by = "window_start, variant" if by_window else "variant"
    return query_df(
        client,
        f"""
        SELECT {by},
               uniqExact(window_start)                   AS windows,
               uniqExact(zone_id)                        AS zones,
               round(sum(sum_abs_err) / sum(n), 2)       AS mae,
               round(sum(sum_abs_err) / sum(sum_actual), 4) AS wape,
               round(sum(q90_hits) / sum(n), 3)          AS q90_coverage,
               round(sum(band_hits) / sum(n), 3)         AS q10_q90_coverage,
               round(sum(sum_pred) / sum(sum_actual) - 1, 4) AS bias
        FROM {BACKTEST_TABLE}
        WHERE run_id = {{run_id:String}}
        GROUP BY {by}
        ORDER BY {by if by_window else 'wape'}
        """,
        {"run_id": run_id},
    )


def worst_zones(client: Client, run_id: str, variant: str, limit: int = 10) -> pl.DataFrame:
    """Where the model misses most in absolute pickups (report misses honestly)."""
    return query_df(
        client,
        f"""
        SELECT zone_id, any(z.zone_name) AS zone_name, any(z.borough) AS borough,
               round(sum(sum_abs_err) / sum(n), 1)          AS mae,
               round(sum(sum_abs_err) / sum(sum_actual), 3) AS wape,
               round(sum(q90_hits) / sum(n), 2)             AS q90_coverage,
               round(sum(sum_actual) / sum(n), 1)           AS mean_actual
        FROM {BACKTEST_TABLE} AS b
        LEFT JOIN (SELECT DISTINCT zone_id, zone_name, borough FROM {DEMAND_TABLE}) AS z USING (zone_id)
        WHERE run_id = {{run_id:String}} AND variant = {{variant:String}}
        GROUP BY zone_id
        ORDER BY sum(sum_abs_err) DESC
        LIMIT {int(limit)}
        """,
        {"run_id": run_id, "variant": variant},
    )


def ensure_forecast_schema(client: Client) -> list[str]:
    return ensure_schema(client, DDL_PATH)


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
