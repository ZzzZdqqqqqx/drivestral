"""Timestral inference — the only forecasting model in Drivestral.

Torch is an optional dependency (`requirements-forecast.txt`) and is imported
lazily, so the ingestion notebook keeps working without it.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from typing import Sequence

import numpy as np

DEFAULT_MODEL = "mistralai/Timestral-28M"
MODEL_SIZES = {
    "5M": "mistralai/Timestral-5M",
    "28M": "mistralai/Timestral-28M",
    "123M": "mistralai/Timestral-123M",
    "209M": "mistralai/Timestral-209M",
}


class ForecastError(RuntimeError):
    """Raised when the model output does not have the shape the pipeline expects."""


@dataclass(frozen=True)
class QuantileForecast:
    """One Timestral call: 21 quantiles for every series/variate/step."""

    model: str
    values: np.ndarray          # (series, variates, horizon, quantiles)
    levels: np.ndarray          # (quantiles,), e.g. 0.01 .. 0.99
    context_steps: int
    seconds: float

    @property
    def horizon(self) -> int:
        return int(self.values.shape[-2])

    @property
    def n_quantiles(self) -> int:
        return int(self.values.shape[-1])

    def quantile(self, level: float) -> np.ndarray:
        """Slice one quantile level; refuses a level the model did not produce."""
        index = int(np.abs(self.levels - level).argmin())
        if abs(float(self.levels[index]) - level) > 1e-6:
            raise ForecastError(
                f"Timestral did not return the {level} quantile; "
                f"available: {np.round(self.levels, 2).tolist()}"
            )
        return self.values[..., index]

    def clipped(self, floor: float = 0.0) -> "QuantileForecast":
        """Counts cannot be negative; low-demand zones can still predict below 0."""
        return QuantileForecast(
            model=self.model,
            values=np.clip(self.values, floor, None),
            levels=self.levels,
            context_steps=self.context_steps,
            seconds=self.seconds,
        )


def load_forecaster(
    model_id: str = DEFAULT_MODEL,
    *,
    device: str = "cpu",
    local_files_only: bool = False,
):
    """Download (once) and instantiate a Timestral checkpoint.

    Returns:
        (forecaster, seconds_it_took_to_load)
    """
    try:
        from timestral import TimestralForecaster
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise ForecastError(
            "Timestral is not installed. Run "
            "`pip install -r requirements-forecast.txt` first."
        ) from exc

    started = time.perf_counter()
    forecaster = TimestralForecaster.from_pretrained(
        model_id,
        device=device,
        local_files_only=local_files_only,
    )
    return forecaster, round(time.perf_counter() - started, 2)


def forecast(
    forecaster,
    context: np.ndarray,
    *,
    prediction_length: int = 24,
    model_id: str = DEFAULT_MODEL,
) -> QuantileForecast:
    """Run one forward pass.

    Args:
        context: (series, variates, time), (series, time) or (time,).
            NaN marks a missing observation.
        prediction_length: hours to forecast per series.
    """
    values = np.asarray(context, dtype=np.float32)
    if values.ndim == 1:
        values = values[None, None, :]
    elif values.ndim == 2:
        values = values[:, None, :]
    if values.ndim != 3:
        raise ForecastError(f"context must be 1-3 dimensional, got shape {values.shape}")

    started = time.perf_counter()
    result = forecaster.forecast(values, prediction_length=prediction_length)
    seconds = time.perf_counter() - started

    quantiles = np.asarray(result.quantiles, dtype=np.float32)
    levels = np.asarray(result.quantile_levels, dtype=np.float32)
    expected = (values.shape[0], values.shape[1], prediction_length, len(levels))
    if quantiles.shape != expected:
        raise ForecastError(
            f"unexpected forecast shape {quantiles.shape}, expected {expected}"
        )
    return QuantileForecast(
        model=model_id,
        values=quantiles,
        levels=levels,
        context_steps=int(values.shape[-1]),
        seconds=round(seconds, 2),
    )


def spec_hash(
    model: str,
    zone_ids: Sequence[str],
    as_of: str,
    horizon: int,
    context_steps: int,
) -> str:
    """Stable id for a forecast request, so repeats can be cached instead of rerun."""
    payload = "|".join(
        [
            model,
            ",".join(sorted(zone_ids)),
            str(as_of),
            f"h{int(horizon)}",
            f"c{int(context_steps)}",
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
