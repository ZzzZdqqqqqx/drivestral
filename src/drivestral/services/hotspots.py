"""Citywide overview: Timestral forecast for every active zone, for the map before any question.

Univariate batch (one series per zone) so all ~200 active zones fit in one call. Cached in
`forecasts` (run_label='overview') by spec_hash; traced in Langfuse like any other Timestral call.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np

from drivestral import forecasting
from drivestral.agents import forecast_agent
from drivestral.tools import clickhouse as chx
from drivestral.tools import tracing

RUN_LABEL = "overview"
CONTEXT_H, HORIZON_H = 504, 24


def hotspots(as_of: datetime, model_size: str = "209M") -> dict:
    as_of = chx.utc(as_of).replace(minute=0, second=0, microsecond=0)
    client = chx.new_client()
    step = chx.StepLog()
    trace_id = tracing.new_trace_id()
    try:
        with tracing.root(trace_id, "overview.hotspots", input={"as_of": as_of.isoformat()},
                          tags=["drivestral", "overview"]) as root:
            zones = chx.candidate_zones(client, step, as_of=as_of, context_h=CONTEXT_H, borough=None,
                                        zone_names=None, limit=300, min_mean_per_h=1.0)
            ids = zones["zone_id"].to_list()
            model_id = forecasting.MODEL_SIZES[model_size]
            shash = forecasting.spec_hash(model_id, ids, as_of.isoformat(), HORIZON_H, CONTEXT_H) + "-uni"
            cached = chx.read(client, step, "overview_cache", """
                SELECT zone_id, step, q10, q50, q90 FROM forecasts
                WHERE run_label = {l:String} AND spec_hash = {h:String}
                ORDER BY zone_id, step LIMIT 1 BY zone_id, step
            """, {"l": RUN_LABEL, "h": shash})
            hours = [as_of + timedelta(hours=h) for h in range(HORIZON_H)]
            if cached.height == len(ids) * HORIZON_H:
                q = {k: np.zeros((len(ids), HORIZON_H), dtype=np.float32) for k in ("q10", "q50", "q90")}
                pos = {z: i for i, z in enumerate(ids)}
                for r in cached.iter_rows(named=True):
                    for k in q:
                        q[k][pos[r["zone_id"]], r["step"]] = r[k]
                is_cached = True
            else:
                matrix = chx.context_matrix(client, step, zone_ids=ids, as_of=as_of, context_h=CONTEXT_H)
                forecaster, _ = forecast_agent._model(model_size)
                with tracing.observe("timestral.overview", as_type="tool", metadata={
                        "model": model_id, "series": len(ids), "context_steps": CONTEXT_H,
                        "horizon": HORIZON_H, "multivariate": False}) as obs:
                    fc = forecasting.forecast(forecaster, matrix[:, None, :], prediction_length=HORIZON_H,
                                              model_id=model_id).clipped(0.0)
                    obs.update(output={"shape": list(fc.values.shape), "seconds": fc.seconds})
                q = {f"q{int(l * 100)}": fc.quantile(l)[:, 0, :] for l in (0.1, 0.5, 0.9)}
                names = dict(zip(ids, zones["zone_name"].to_list()))
                boroughs = dict(zip(ids, zones["borough"].to_list()))
                allq = fc.values[:, 0]
                rows = [(RUN_LABEL, model_id, shash, as_of, z, names[z], boroughs[z], hours[h], h,
                         float(q["q10"][i, h]), float(q["q50"][i, h]), float(q["q90"][i, h]),
                         [float(x) for x in allq[i, h]], trace_id)
                        for i, z in enumerate(ids) for h in range(HORIZON_H)]
                client.insert("forecasts", rows, column_names=[
                    "run_label", "model", "spec_hash", "as_of", "zone_id", "zone_name", "borough",
                    "ts", "step", "q10", "q50", "q90", "quantiles", "trace_id"])
                is_cached = False
            naive = chx.last_week_same_hours(client, step, zone_ids=ids, as_of=as_of, horizon_h=HORIZON_H)
            nsum = {r["zone_id"]: r["n"] for r in naive.group_by("zone_id").agg(
                n=__import__("polars").col("naive").sum()).iter_rows(named=True)}
            out = []
            for i, r in enumerate(zones.iter_rows(named=True)):
                q50 = q["q50"][i]
                total = float(q50.sum())
                last = float(nsum.get(r["zone_id"], 0.0))
                out.append({"zone_id": r["zone_id"], "zone_name": r["zone_name"], "borough": r["borough"],
                            "q10": round(float(q["q10"][i].sum()), 1), "q50": round(total, 1),
                            "q90": round(float(q["q90"][i].sum()), 1), "last_week": last,
                            "surge": round(total / last - 1, 4) if last > 0 else None,
                            "peak_hour": int(q50.argmax()), "peak_q50": round(float(q50.max()), 1)})
            out.sort(key=lambda z: -z["q50"])
            res = {"as_of": as_of.isoformat(), "model": model_id, "cached": is_cached, "trace_id": trace_id,
                   "trace_url": tracing.trace_url(trace_id), "zones": out,
                   "total_q50": round(sum(z["q50"] for z in out)), "total_q10": round(sum(z["q10"] for z in out)),
                   "total_q90": round(sum(z["q90"] for z in out)), "total_last_week": round(sum(z["last_week"] for z in out)),
                   "sql": step.sql}
            root.update(output={k: v for k, v in res.items() if k not in ("zones", "sql")})
        return res
    finally:
        tracing.flush()
        client.close()
