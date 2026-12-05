"""Forecast Agent: Timestral only. Wraps drivestral.forecasting (unchanged).

- Multivariate: zones are the variates of one series, so zones inform each other.
- Cached by spec_hash: a repeated spec reads `forecasts` instead of re-running the model.
- Also produces the anomaly score: Timestral forecasts the last observed 24 h
  from the context before it, and we measure how many actuals fell outside Q10-Q90.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from functools import lru_cache

import numpy as np
from clickhouse_connect.driver.client import Client

from drivestral import forecasting
from drivestral.agents.contracts import DataResult, ForecastResult, ForecastSpec, ZoneForecast
from drivestral.tools import clickhouse as chx
from drivestral.tools import tracing

RUN_LABEL = "mission"


@lru_cache(maxsize=2)
def _model(size: str):
    model_id = forecasting.MODEL_SIZES[size]
    try:
        forecaster, _ = forecasting.load_forecaster(model_id, local_files_only=True)
    except Exception:  # noqa: BLE001 - not in the HF cache yet
        forecaster, _ = forecasting.load_forecaster(model_id)
    return forecaster, model_id


def warm(size: str = "209M") -> None:
    _model(size)


def _timestral(name: str, context: np.ndarray, horizon: int, size: str) -> forecasting.QuantileForecast:
    forecaster, model_id = _model(size)
    with tracing.observe(f"timestral.{name}", as_type="tool", metadata={
            "model": model_id, "variates": int(context.shape[0]),
            "context_steps": int(context.shape[1]), "horizon": horizon, "multivariate": True}) as obs:
        fc = forecasting.forecast(forecaster, context[None, :, :], prediction_length=horizon,
                                  model_id=model_id).clipped(0.0)
        obs.update(output={"shape": list(fc.values.shape), "seconds": fc.seconds,
                           "quantile_levels": len(fc.levels)})
    return fc


def run(client: Client, spec: ForecastSpec, data: DataResult, matrix: np.ndarray,
        step: chx.StepLog, trace_id: str) -> tuple[ForecastResult, np.ndarray]:
    """Returns the forecast plus a per-zone anomaly score (np.ndarray, 0..1)."""
    zone_ids = [z.zone_id for z in data.zones]
    names = {z.zone_id: z.zone_name for z in data.zones}
    boroughs = {z.zone_id: z.borough for z in data.zones}
    model_id = forecasting.MODEL_SIZES[spec.model_size]
    shash = forecasting.spec_hash(model_id, zone_ids, spec.as_of.isoformat(), spec.horizon_h,
                                  spec.context_h)
    hours = [spec.as_of + timedelta(hours=h) for h in range(spec.horizon_h)]

    cached = chx.read(client, step, "forecast_cache", """
        SELECT zone_id, step, q10, q50, q90 FROM forecasts
        WHERE run_label = {label:String} AND spec_hash = {h:String}
        ORDER BY zone_id, step LIMIT 1 BY zone_id, step
    """, {"label": RUN_LABEL, "h": shash})

    runtime = 0.0
    if cached.height == len(zone_ids) * spec.horizon_h:
        q = {z: {"q10": [], "q50": [], "q90": []} for z in zone_ids}
        for r in cached.iter_rows(named=True):
            for k in ("q10", "q50", "q90"):
                q[r["zone_id"]][k].append(float(r[k]))
        forecast_id, is_cached = f"cache:{shash}", True
    else:
        fc = _timestral("forecast", matrix, spec.horizon_h, spec.model_size)
        runtime = fc.seconds
        q10, q50, q90 = (fc.quantile(x)[0] for x in (0.1, 0.5, 0.9))   # (zones, horizon)
        allq = fc.values[0]                                             # (zones, horizon, 21)
        forecast_id, is_cached = uuid.uuid4().hex, False
        rows = [
            (RUN_LABEL, model_id, shash, spec.as_of, z, names[z], boroughs[z], hours[h], h,
             float(q10[i, h]), float(q50[i, h]), float(q90[i, h]),
             [float(x) for x in allq[i, h]], trace_id)
            for i, z in enumerate(zone_ids) for h in range(spec.horizon_h)
        ]
        with tracing.observe("clickhouse.insert_forecasts", as_type="tool",
                             input={"table": "forecasts", "rows": len(rows), "spec_hash": shash}):
            client.insert("forecasts", rows, column_names=[
                "run_label", "model", "spec_hash", "as_of", "zone_id", "zone_name", "borough",
                "ts", "step", "q10", "q50", "q90", "quantiles", "trace_id"])
        q = {z: {"q10": q10[i].tolist(), "q50": q50[i].tolist(), "q90": q90[i].tolist()}
             for i, z in enumerate(zone_ids)}

    naive = chx.last_week_same_hours(client, step, zone_ids=zone_ids, as_of=spec.as_of,
                                     horizon_h=spec.horizon_h)
    naive_by = {z: [0.0] * spec.horizon_h for z in zone_ids}
    for r in naive.iter_rows(named=True):
        h = int((chx.utc(r["ts"]) - spec.as_of).total_seconds() // 3600)
        if 0 <= h < spec.horizon_h:
            naive_by[r["zone_id"]][h] = float(r["naive"])

    # Anomaly score: did the last observed day fall outside what Timestral expected?
    prior = _timestral("anomaly_check", matrix[:, :-24], 24, spec.model_size)
    lo, hi = prior.quantile(0.1)[0], prior.quantile(0.9)[0]
    last = matrix[:, -24:]
    anomaly = np.nanmean((last < lo) | (last > hi), axis=1)

    zones = [ZoneForecast(
        zone_id=z, zone_name=names[z], ts=hours, q10=q[z]["q10"], q50=q[z]["q50"],
        q90=q[z]["q90"], naive=naive_by[z],
        history=[float(x) if not np.isnan(x) else 0.0 for x in matrix[i, -72:]],
    ) for i, z in enumerate(zone_ids)]
    return ForecastResult(forecast_id=forecast_id, spec_hash=shash, model=model_id,
                          cached=is_cached, runtime_s=runtime, zones=zones), anomaly
