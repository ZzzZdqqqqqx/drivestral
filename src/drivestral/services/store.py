"""ClickHouse persistence for missions, agent runs, evaluations and actions."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from clickhouse_connect.driver.client import Client

from drivestral.config import REPO_ROOT
from drivestral.ingest import split_statements

DDL = REPO_ROOT / "sql" / "003_orchestration.sql"


def now() -> datetime:
    return datetime.now(timezone.utc)


def ensure_orchestration_schema(client: Client, ddl: Path = DDL) -> None:
    for statement in split_statements(ddl.read_text(encoding="utf-8")):
        client.command(statement)


def _j(value) -> str:
    return json.dumps(value, default=str)


def upsert_mission(client: Client, *, mission_id: str, trace_id: str, question: str,
                   as_of: datetime, status: str, spec: dict | None = None, summary: str = "",
                   cost_usd: float = 0.0, latency_s: float = 0.0, created_at: datetime | None = None) -> None:
    client.insert("missions", [(mission_id, trace_id, question, as_of, status, _j(spec or {}),
                                summary, cost_usd, latency_s, created_at or now(), now())],
                  column_names=["mission_id", "trace_id", "question", "as_of", "status", "spec",
                                "summary", "cost_usd", "latency_s", "created_at", "updated_at"])


def insert_agent_run(client: Client, *, mission_id: str, trace_id: str, step: int, agent: str,
                     status: str, summary: str, input, output, sql: list[str], rows_read: int,
                     latency_s: float, cost_usd: float) -> None:
    client.insert("agent_runs", [(mission_id, trace_id, step, agent, status, summary, _j(input),
                                  _j(output), sql, rows_read, latency_s, cost_usd)],
                  column_names=["mission_id", "trace_id", "step", "agent", "status", "summary",
                                "input", "output", "sql", "rows_read", "latency_s", "cost_usd"])


def insert_evaluations(client: Client, *, mission_id: str, trace_id: str,
                       scores: dict[str, tuple[float, str]]) -> None:
    rows = [(mission_id, trace_id, k, float(v), c) for k, (v, c) in scores.items()]
    if rows:
        client.insert("agent_evaluations", rows,
                      column_names=["mission_id", "trace_id", "name", "value", "comment"])


def insert_actions(client: Client, rows: list[dict]) -> None:
    if not rows:
        return
    cols = ["action_id", "mission_id", "trace_id", "zone_id", "zone_name", "vehicles",
            "window_start", "window_end", "q50", "q90", "basis", "rationale", "status",
            "decided_by", "created_at", "updated_at"]
    client.insert("proposed_actions", [[r.get(c, "") for c in cols] for r in rows], column_names=cols)


def list_actions(client: Client, *, status: str | None = None, mission_id: str | None = None) -> list[dict]:
    where, params = [], {}
    if status:
        where.append("status = {s:String}")
        params["s"] = status
    if mission_id:
        where.append("mission_id = {m:String}")
        params["m"] = mission_id
    sql = ("SELECT action_id, mission_id, trace_id, zone_id, zone_name, vehicles, window_start, "
           "window_end, q50, q90, basis, rationale, status, decided_by, created_at, updated_at "
           "FROM proposed_actions FINAL" + (" WHERE " + " AND ".join(where) if where else "")
           + " ORDER BY created_at DESC, vehicles DESC LIMIT 500")
    res = client.query(sql, parameters=params)
    return [dict(zip(res.column_names, r)) for r in res.result_rows]


def get_action(client: Client, action_id: str) -> dict | None:
    res = client.query("SELECT * FROM proposed_actions FINAL WHERE action_id = {a:String} LIMIT 1",
                       parameters={"a": action_id})
    return dict(zip(res.column_names, res.result_rows[0])) if res.result_rows else None


def list_missions(client: Client, limit: int = 50) -> list[dict]:
    res = client.query(
        "SELECT mission_id, trace_id, question, as_of, status, summary, cost_usd, latency_s, "
        f"created_at FROM missions FINAL ORDER BY created_at DESC LIMIT {int(limit)}")
    return [dict(zip(res.column_names, r)) for r in res.result_rows]


def agent_runs(client: Client, mission_id: str) -> list[dict]:
    res = client.query(
        "SELECT step, agent, status, summary, output, sql, rows_read, latency_s, cost_usd, created_at "
        "FROM agent_runs WHERE mission_id = {m:String} ORDER BY step", parameters={"m": mission_id})
    out = []
    for r in res.result_rows:
        d = dict(zip(res.column_names, r))
        d["output"] = json.loads(d["output"] or "{}")
        out.append(d)
    return out
