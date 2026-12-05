"""FastAPI app: missions (REST + SSE), forecasts, backtests, approvals.

Run:  .venv/bin/uvicorn drivestral.api.main:app --reload --port 8000
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from drivestral.agents import decision_agent, forecast_agent
from drivestral.agents.contracts import MissionRequest
from drivestral.services import approval_service, hotspots as hotspots_svc, mission_service, store
from drivestral.tools import clickhouse as chx
from drivestral.tools import llm, tracing

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_: FastAPI):
    client = chx.new_client()
    store.ensure_orchestration_schema(client)
    client.close()
    threading.Thread(target=forecast_agent.warm, daemon=True).start()   # load Timestral once
    yield
    tracing.flush()


app = FastAPI(title="Drivestral", version="0.3.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def _rows(sql: str, params: dict | None = None) -> list[dict]:
    client = chx.new_client()
    try:
        res = client.query(sql, parameters=params or {})
        return [dict(zip(res.column_names, r)) for r in res.result_rows]
    finally:
        client.close()


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "mistral": llm.available(), "orchestrator_model": llm.ORCHESTRATOR_MODEL,
            "agent_model": llm.AGENT_MODEL, "langfuse": tracing.enabled(),
            "langfuse_host": os.getenv("LANGFUSE_BASE_URL") or os.getenv("LANGFUSE_HOST"),
            "sim": {"trips_per_vehicle_h": decision_agent.TRIPS_PER_VEHICLE_H,
                    "cost_per_reposition_usd": decision_agent.COST_PER_REPOSITION_USD,
                    "assumptions": decision_agent.ASSUMPTIONS}}


# --- missions -------------------------------------------------------------------


@app.post("/api/missions")
def create_mission(req: MissionRequest) -> dict:
    return mission_service.snapshot(mission_service.start(req))


@app.get("/api/missions")
def list_missions() -> list[dict]:
    client = chx.new_client()
    try:
        return store.list_missions(client)
    finally:
        client.close()


@app.get("/api/missions/{mission_id}")
def get_mission(mission_id: str) -> dict:
    m = mission_service.get(mission_id)
    if m is not None:
        return mission_service.snapshot(m)
    client = chx.new_client()   # finished in an earlier server process: rebuild from ClickHouse
    try:
        rows = [r for r in store.list_missions(client, 500) if r["mission_id"] == mission_id]
        if not rows:
            raise HTTPException(404, "unknown mission")
        return {**rows[0], "runs": store.agent_runs(client, mission_id),
                "actions": store.list_actions(client, mission_id=mission_id)}
    finally:
        client.close()


@app.get("/api/missions/{mission_id}/events")
async def mission_events(mission_id: str) -> StreamingResponse:
    m = mission_service.get(mission_id)
    if m is None:
        raise HTTPException(404, "unknown or expired mission")

    async def stream():
        sent = 0
        while True:
            while sent < len(m.events):
                yield f"event: agent\ndata: {m.events[sent].model_dump_json()}\n\n"
                sent += 1
            if m.status not in ("running",) and sent >= len(m.events):
                yield f"event: done\ndata: {json.dumps(mission_service.snapshot(m), default=str)}\n\n"
                return
            await asyncio.sleep(0.3)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# --- forecasts / backtests ----------------------------------------------------------


@app.get("/api/forecasts")
def forecasts(spec_hash: str | None = None, limit: int = Query(2000, le=20000)) -> list[dict]:
    if spec_hash:
        return _rows("SELECT zone_id, zone_name, ts, step, q10, q50, q90, model FROM forecasts "
                     "WHERE spec_hash = {h:String} ORDER BY zone_id, ts LIMIT {n:UInt32}",
                     {"h": spec_hash, "n": limit})
    return _rows("SELECT run_label, spec_hash, model, as_of, uniqExact(zone_id) AS zones, "
                 "max(step) + 1 AS horizon, any(trace_id) AS trace_id, max(created_at) AS created_at "
                 "FROM forecasts GROUP BY run_label, spec_hash, model, as_of "
                 "ORDER BY created_at DESC LIMIT 100")


@app.get("/api/backtests")
def backtests() -> dict:
    pooled = _rows("""
        SELECT count() AS points,
               round(sum(abs(actual - pred_q50)) / sum(actual), 4) AS wape,
               round(sum(abs(toFloat64(actual) - naive)) / sum(actual), 4) AS naive_wape,
               round(1 - wape / naive_wape, 4) AS skill_wape,
               round(avg(actual <= pred_q90), 4) AS q90_coverage,
               round(avg(actual BETWEEN pred_q10 AND pred_q90), 4) AS q10_q90_coverage,
               any(model) AS model, any(baseline) AS baseline,
               min(ts) AS first_ts, max(ts) AS last_ts
        FROM backtest_results""")
    by_day = _rows("""
        SELECT toDate(ts) AS day, formatDateTime(ts, '%a') AS dow,
               round(sum(abs(actual - pred_q50)) / sum(actual), 4) AS wape,
               round(sum(abs(toFloat64(actual) - naive)) / sum(actual), 4) AS naive_wape,
               round(avg(actual <= pred_q90), 4) AS q90_coverage, sum(actual) AS pickups
        FROM backtest_results GROUP BY day, dow ORDER BY day""")
    by_zone = _rows("SELECT zone_name, borough, points, mae, wape, q90_coverage, naive_wape, "
                    "skill_wape FROM backtest_scores ORDER BY wape")
    try:   # latest 28M vs 209M benchmark (docs/benchmark.md), same protocol as the backtest
        bench = _rows("""
            SELECT model, count() AS points,
                   round(sum(abs(actual - q50)) / sum(actual), 4) AS wape,
                   round(sum(abs(actual - naive)) / sum(actual), 4) AS naive_wape,
                   round(1 - wape / naive_wape, 4) AS skill_wape,
                   round(avg(actual <= q90), 4) AS q90_coverage
            FROM model_benchmark
            WHERE run_id = (SELECT argMax(run_id, created_at) FROM model_benchmark)
            GROUP BY model ORDER BY model""")
    except Exception:  # noqa: BLE001 - table not created yet
        bench = []
    return {"pooled": pooled[0] if pooled else {}, "by_day": by_day, "by_zone": by_zone,
            "benchmark": {r["model"].replace("mistralai/", ""): r for r in bench}}


# --- approvals ------------------------------------------------------------------------


@app.get("/api/approvals")
def approvals(status: str | None = "pending_approval", mission_id: str | None = None) -> list[dict]:
    client = chx.new_client()
    try:
        return store.list_actions(client, status=status or None, mission_id=mission_id)
    finally:
        client.close()


class ApprovalBody(BaseModel):
    approve: bool
    operator: str = "operator"


@app.post("/api/approvals/{action_id}")
def decide(action_id: str, body: ApprovalBody) -> dict:
    try:
        return approval_service.decide(action_id, body.approve, body.operator)
    except approval_service.ApprovalError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/hotspots")
def hotspots(as_of: str = "2015-06-27T00:00:00Z", model_size: str = "209M") -> dict:
    """Tomorrow's demand for every active zone (Timestral, cached), for the overview map."""
    from datetime import datetime

    return hotspots_svc.hotspots(datetime.fromisoformat(as_of.replace("Z", "+00:00")), model_size)


@app.get("/api/overview")
def overview() -> dict:
    zones = _rows("SELECT uniqExact(zone_id) AS zones, count() AS rows, min(ts) AS first_ts, "
                  "max(ts) AS last_ts FROM hourly_zone_demand")[0]
    pending = _rows("SELECT count() AS n FROM proposed_actions FINAL WHERE status = 'pending_approval'")[0]["n"]
    missions = _rows("SELECT count() AS n FROM missions FINAL")[0]["n"]
    return {**zones, "pending_actions": pending, "missions": missions, "backtest": backtests()["pooled"]}
