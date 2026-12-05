"""Mission registry: starts missions in worker threads and buffers their events for SSE."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

from drivestral.agents import orchestrator
from drivestral.agents.contracts import AgentEvent, MissionRequest
from drivestral.tools import clickhouse as chx
from drivestral.tools import tracing

_missions: dict[str, orchestrator.Mission] = {}
_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="mission")


def start(req: MissionRequest) -> orchestrator.Mission:
    as_of = chx.utc(req.as_of) if req.as_of else orchestrator.DEFAULT_AS_OF
    as_of = as_of.replace(minute=0, second=0, microsecond=0)
    m = orchestrator.Mission(mission_id=uuid.uuid4().hex[:12], trace_id=tracing.new_trace_id(),
                             request=req, as_of=as_of)
    m.trace_url = tracing.trace_url(m.trace_id)
    with _lock:
        _missions[m.mission_id] = m

    def emit(event: AgentEvent) -> None:
        with _lock:
            m.events.append(event)

    _pool.submit(orchestrator.run_mission, m, emit)
    return m


def get(mission_id: str) -> orchestrator.Mission | None:
    return _missions.get(mission_id)


def snapshot(m: orchestrator.Mission) -> dict:
    return {
        "mission_id": m.mission_id, "trace_id": m.trace_id, "trace_url": m.trace_url,
        "question": m.request.question, "as_of": m.as_of.isoformat(), "status": m.status,
        "fleet_available": m.request.fleet_available, "model_size": m.request.model_size,
        "cost_usd": round(m.cost_usd, 6), "created_at": m.created_at.isoformat(),
        "events": [e.model_dump(mode="json") for e in m.events], "result": m.result,
    }
