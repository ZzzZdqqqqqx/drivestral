"""Orchestrator (Mistral Large 4) + the controlled mission state machine.

    question ─► plan (LLM → ForecastSpec, as_of injected by code)
             ─► Data Agent ─► Forecast Agent ─► Evaluation Agent
             ─► gate (LLM route, code enforces stop/escalate rules)
             ─► Decision Agent ─► validation (code) ─► proposed_actions (pending_approval)
             ─► post-hoc scoring vs actuals (after the decision is stored; never shown to an LLM)

Stop conditions (deterministic): insufficient data, missing forecast, invalid action.
Escalation: evaluation risk "high" forces human review; nothing is dispatched without approval.
"""

from __future__ import annotations

import json
import re
import time
import traceback
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from drivestral.agents import data_agent, decision_agent, evaluation_agent, forecast_agent
from drivestral.agents.contracts import AgentEvent, ForecastSpec, GateDecision, MissionRequest
from drivestral.agents.data_agent import StopMission
from drivestral.services import store
from drivestral.tools import clickhouse as chx
from drivestral.tools import llm, tracing

DEFAULT_AS_OF = datetime(2015, 6, 27, tzinfo=timezone.utc)   # demo "now": Saturday 27 June 2015
BOROUGHS = ["Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island", "EWR"]

PLAN_SYSTEM = """You are the Orchestrator (Mistral Large 4) of Drivestral, a NYC ride-hail fleet
copilot. Turn the operator's question into a forecast specification for Timestral by calling
`create_forecast_spec`. Rules:
- "where will demand rise / which zones" without a place => scope "all_active".
- A borough (Manhattan, Brooklyn, Queens, Bronx, Staten Island) => scope "borough".
- Named places (JFK, LaGuardia, Midtown, Times Sq, ...) => scope "zones" with short name fragments
  as they appear in NYC TLC zone names (e.g. "JFK", "LaGuardia", "Midtown").
- "tomorrow" / "next day" => horizon_h 24. Max 72.
- max_zones: 8-20 for a borough, up to 30 for all_active.
- You do NOT choose the date: `as_of` (now) is set by the system.
Data available: hourly pickups per TLC zone, Jan-Jun 2015. Supply is not in the data."""

PLAN_PARAMS = {
    "type": "object",
    "properties": {
        "scope": {"type": "string", "enum": ["borough", "zones", "all_active"]},
        "borough": {"type": "string", "enum": BOROUGHS},
        "zone_names": {"type": "array", "items": {"type": "string"}},
        "max_zones": {"type": "integer", "minimum": 1, "maximum": 30},
        "horizon_h": {"type": "integer", "minimum": 1, "maximum": 72},
        "focus": {"type": "string", "description": "One line: what you will look for and why."},
    },
    "required": ["scope", "max_zones", "horizon_h", "focus"],
}

GATE_SYSTEM = """You are the Orchestrator. The Evaluation Agent assessed the forecast. Decide the
route: "proceed" (forecast reliable, go to the Decision Agent), "escalate" (go to the Decision
Agent but flag for extra human scrutiny), or "stop" (no recommendation at all).
Use "stop" ONLY when the forecast is unusable: missing or broken data, empty zones, nonsensical
numbers. Wide ranges, anomalies, demand shocks or weak past coverage are NOT reasons to stop:
"escalate", so a human decides with the Q50/Q90 ranges and the warnings in hand. The operator
still needs a plan for tomorrow; withholding one is worse than a flagged one."""

GATE_PARAMS = {
    "type": "object",
    "properties": {"route": {"type": "string", "enum": ["proceed", "escalate", "stop"]},
                   "reason": {"type": "string"}},
    "required": ["route", "reason"],
}


def heuristic_plan(question: str) -> dict:
    q = question.lower()
    for b in BOROUGHS:
        if b.lower() in q:
            return {"scope": "borough", "borough": b, "max_zones": 12, "horizon_h": 24,
                    "focus": f"Keyword match on {b} (fallback planner)."}
    names = [n for n in ("JFK", "LaGuardia", "Midtown", "Times Sq") if n.lower() in q]
    if names:
        return {"scope": "zones", "zone_names": names, "max_zones": 12, "horizon_h": 24,
                "focus": f"Keyword match on {', '.join(names)} (fallback planner)."}
    m = re.search(r"(\d+)\s*h", q)
    return {"scope": "all_active", "max_zones": 20, "horizon_h": int(m.group(1)) if m else 24,
            "focus": "All active zones (fallback planner)."}


def _llm(res: llm.LLMResult) -> dict:
    """What the chat UI shows for one LLM call: model, thinking, tokens."""
    return {"llm": res.source, "model": res.model, "reasoning": res.reasoning[:6000],
            "thought_s": res.latency_s, "tokens": res.input_tokens + res.output_tokens,
            "llm_error": res.error}


@dataclass
class Mission:
    mission_id: str
    trace_id: str
    request: MissionRequest
    as_of: datetime
    status: str = "running"
    events: list[AgentEvent] = field(default_factory=list)
    result: dict[str, Any] = field(default_factory=dict)
    cost_usd: float = 0.0
    created_at: datetime = field(default_factory=store.now)
    trace_url: str | None = None
    parent_span_id: str | None = None   # set when the mission runs inside a Langfuse experiment item


class _Step:
    """Times one agent step, collects its SQL, emits events, writes agent_runs."""

    def __init__(self, mission: Mission, client, agent: str, emit: Callable[[AgentEvent], None]):
        self.m, self.client, self.agent, self.emit = mission, client, agent, emit
        self.n = len({e.step for e in mission.events}) + 1
        self.log = chx.StepLog()
        self.cost = 0.0
        self.t0 = time.perf_counter()
        emit(AgentEvent(step=self.n, agent=agent, status="running", summary="started", at=store.now()))

    def done(self, status: str, summary: str, input: Any, output: Any, detail: dict | None = None):
        latency = round(time.perf_counter() - self.t0, 2)
        self.m.cost_usd += self.cost
        detail = {**(detail or {}), "sql": self.log.sql, "rows_read": self.log.rows_read,
                  "latency_s": latency, "cost_usd": round(self.cost, 6)}
        self.emit(AgentEvent(step=self.n, agent=self.agent, status=status, summary=summary,
                             detail=detail, at=store.now()))
        store.insert_agent_run(self.client, mission_id=self.m.mission_id, trace_id=self.m.trace_id,
                               step=self.n, agent=self.agent, status=status, summary=summary,
                               input=input, output=output, sql=self.log.sql,
                               rows_read=self.log.rows_read, latency_s=latency, cost_usd=self.cost)


def run_mission(m: Mission, emit: Callable[[AgentEvent], None]) -> None:
    """Runs in its own thread. One Langfuse root trace, one child observation per agent."""
    client = chx.new_client()
    req = m.request
    started = time.perf_counter()
    store.upsert_mission(client, mission_id=m.mission_id, trace_id=m.trace_id, question=req.question,
                         as_of=m.as_of, status="running", created_at=m.created_at)
    spec: ForecastSpec | None = None
    pending_status = "running"
    fc_holder: list = []
    with tracing.root(m.trace_id, "mission", input={"question": req.question,
                      "as_of": m.as_of.isoformat(), "fleet_available": req.fleet_available},
                      session_id=m.mission_id, tags=["drivestral", "mission"],
                      metadata={"mission_id": m.mission_id},
                      parent_span_id=m.parent_span_id) as root_obs:
        try:
            # 1. Orchestrator: plan -------------------------------------------------
            with tracing.observe("agent.orchestrator.plan", as_type="agent",
                                 input={"question": req.question}) as obs:
                st = _Step(m, client, "Orchestrator", emit)
                res = llm.call_tool(name="llm.orchestrator.plan", system=PLAN_SYSTEM,
                                    user=req.question, tool_name="create_forecast_spec",
                                    tool_description="Forecast specification for Timestral.",
                                    parameters=PLAN_PARAMS, fallback=heuristic_plan(req.question),
                                    model=llm.ORCHESTRATOR_MODEL)
                st.cost += res.cost_usd
                args = {k: v for k, v in res.args.items() if k in PLAN_PARAMS["properties"]}
                spec = ForecastSpec(**args, as_of=m.as_of, model_size=req.model_size,
                                    min_mean_per_h=20.0 if args.get("scope") != "zones" else 2.0)
                obs.update(output=spec.model_dump(mode="json"))
                where = spec.borough if spec.scope == "borough" else (
                    ", ".join(spec.zone_names) if spec.scope == "zones" else "all active zones")
                st.done("completed", f"Plan: {where}, up to {spec.max_zones} zones, "
                        f"{spec.horizon_h} h horizon from {m.as_of:%a %d %b %Y %H:%M} UTC. {spec.focus}",
                        {"question": req.question}, spec.model_dump(mode="json"),
                        {"spec": spec.model_dump(mode="json"), **_llm(res)})

            # 2. Data Agent ----------------------------------------------------------
            with tracing.observe("agent.data", as_type="agent", input=spec.model_dump(mode="json")) as obs:
                st = _Step(m, client, "Data Agent", emit)
                data, matrix = data_agent.run(client, spec, st.log)
                obs.update(output=data.model_dump(mode="json"))
                st.done("completed", f"Retrieved {spec.context_h} h of history for {len(data.zones)} "
                        f"zones ({data.completeness:.1%} complete).", spec.model_dump(mode="json"),
                        data.model_dump(mode="json"), {"zones": [z.model_dump() for z in data.zones],
                                                       "notes": data.quality_notes,
                                                       "citywide": data.citywide})

            # 3. Forecast Agent --------------------------------------------------------
            with tracing.observe("agent.forecast", as_type="agent",
                                 input={"zones": len(data.zones), "model_size": spec.model_size}) as obs:
                st = _Step(m, client, "Forecast Agent", emit)
                fc, anomaly = forecast_agent.run(client, spec, data, matrix, st.log, m.trace_id)
                fc_holder.append(fc)
                if not fc.zones:
                    raise StopMission("Missing forecast: Timestral returned no zone.")
                total50 = sum(sum(z.q50) for z in fc.zones)
                total90 = sum(sum(z.q90) for z in fc.zones)
                obs.update(output={"forecast_id": fc.forecast_id, "spec_hash": fc.spec_hash,
                                   "cached": fc.cached, "sum_q50": total50, "sum_q90": total90})
                st.done("completed", f"{fc.model} {'(cache hit) ' if fc.cached else ''}forecast "
                        f"{len(fc.zones)} zones x {spec.horizon_h} h: Q50 {total50:,.0f} / Q90 "
                        f"{total90:,.0f} pickups.", {"spec_hash": fc.spec_hash},
                        {"forecast_id": fc.forecast_id, "spec_hash": fc.spec_hash, "cached": fc.cached},
                        {"forecast": fc.model_dump(mode="json")})

            # 4. Evaluation Agent ---------------------------------------------------------
            with tracing.observe("agent.evaluation", as_type="agent", input={"forecast_id": fc.forecast_id}) as obs:
                st = _Step(m, client, "Evaluation Agent", emit)
                ev, res = evaluation_agent.run(client, spec, fc, anomaly, st.log)
                st.cost += res.cost_usd
                obs.update(output=ev.model_dump(mode="json"),
                           level="WARNING" if ev.risk_level != "low" else "DEFAULT")
                st.done("warning" if ev.risk_level != "low" else "completed",
                        f"Risk {ev.risk_level}. {ev.narrative}", {"forecast_id": fc.forecast_id},
                        ev.model_dump(mode="json"),
                        {"evaluation": ev.model_dump(mode="json"), **_llm(res)})

            # 5. Orchestrator gate (LLM proposes, code enforces) ----------------------------
            with tracing.observe("agent.orchestrator.gate", as_type="guardrail",
                                 input={"risk_level": ev.risk_level}) as obs:
                st = _Step(m, client, "Orchestrator", emit)
                fb = {"route": "escalate" if ev.risk_level == "high" else "proceed",
                      "reason": f"Rule: risk {ev.risk_level}."}
                res = llm.call_tool(name="llm.orchestrator.gate", system=GATE_SYSTEM,
                                    user=json.dumps({"risk_level": ev.risk_level, "warnings": ev.warnings,
                                                     "narrative": ev.narrative}),
                                    tool_name="route", tool_description="Route the mission.",
                                    parameters=GATE_PARAMS, fallback=fb, model=llm.ORCHESTRATOR_MODEL)
                st.cost += res.cost_usd
                gate = GateDecision(**{**fb, **{k: v for k, v in res.args.items() if k in ("route", "reason")}})
                if ev.risk_level == "high" and gate.route == "proceed":
                    gate = GateDecision(route="escalate", reason="Code rule: high risk always escalates. "
                                        + gate.reason)
                obs.update(output=gate.model_dump())
                st.done("warning" if gate.route != "proceed" else "completed",
                        f"Gate: {gate.route}. {gate.reason}", {"risk_level": ev.risk_level},
                        gate.model_dump(), {"gate": gate.model_dump(), **_llm(res)})
                if gate.route == "stop":
                    raise StopMission(f"Orchestrator stopped the mission: {gate.reason}")

            # 6. Decision Agent -------------------------------------------------------------
            with tracing.observe("agent.decision", as_type="agent",
                                 input={"risk_level": ev.risk_level, "gate": gate.route}) as obs:
                st = _Step(m, client, "Decision Agent", emit)
                dec, res = decision_agent.run(spec, fc, ev, req.fleet_available)
                st.cost += res.cost_usd
                errors = decision_agent.validate(dec, fc, req.fleet_available)
                obs.update(output=dec.model_dump(mode="json"))
                if errors:
                    st.done("stopped", "Invalid action rejected: " + "; ".join(errors), {},
                            dec.model_dump(mode="json"), {"errors": errors})
                    raise StopMission("Invalid proposed action: " + "; ".join(errors))
                plan = dec.q90_plan if dec.chosen == "q90" else dec.q50_plan
                action_rows = [{
                    "action_id": uuid.uuid4().hex[:12], "mission_id": m.mission_id,
                    "trace_id": m.trace_id, "zone_id": a.zone_id, "zone_name": a.zone_name,
                    "vehicles": a.vehicles, "window_start": a.window_start, "window_end": a.window_end,
                    "q50": a.q50_peak, "q90": a.q90_peak, "basis": dec.chosen,
                    "rationale": dec.operator_message, "status": "pending_approval",
                    "decided_by": "", "created_at": store.now(), "updated_at": store.now(),
                } for a in plan.actions]
                store.insert_actions(client, action_rows)
                st.done("awaiting_approval", dec.operator_message, {"chosen": dec.chosen},
                        dec.model_dump(mode="json"),
                        {"decision": dec.model_dump(mode="json"), **_llm(res),
                         "action_ids": [r["action_id"] for r in action_rows]})

            final_status = "escalated" if gate.route == "escalate" else "awaiting_approval"
            m.result = {"spec": spec.model_dump(mode="json"), "data": data.model_dump(mode="json"),
                        "forecast": fc.model_dump(mode="json"), "evaluation": ev.model_dump(mode="json"),
                        "gate": gate.model_dump(), "decision": dec.model_dump(mode="json"),
                        "actions": [{k: str(v) if isinstance(v, datetime) else v for k, v in r.items()}
                                    for r in action_rows]}

            # 7. Post-hoc scoring: AFTER the decision is stored; actuals never reach an LLM.
            with tracing.observe("eval.post_hoc_actuals", as_type="evaluator") as obs:
                outcome = score_against_actuals(client, m, spec, fc, dec)
                obs.update(output=outcome)
                m.result["outcome"] = outcome
            pending_status = final_status
        except StopMission as exc:
            pending_status = "stopped"
            m.result["stop_reason"] = str(exc)
            if "forecast" in m.result or fc_holder:
                try:   # the forecast exists: still score it against actuals (after the stop, never shown to an agent)
                    m.result["outcome"] = score_against_actuals(client, m, spec, fc_holder[0], None)
                except Exception:  # noqa: BLE001
                    pass
            emit(AgentEvent(step=99, agent="Orchestrator", status="stopped", summary=str(exc), at=store.now()))
        except Exception as exc:  # noqa: BLE001
            pending_status = "failed"
            m.result["error"] = f"{type(exc).__name__}: {exc}"
            emit(AgentEvent(step=99, agent="Orchestrator", status="failed",
                            summary=f"{type(exc).__name__}: {exc}",
                            detail={"traceback": traceback.format_exc()[-2000:]}, at=store.now()))
        finally:
            latency = round(time.perf_counter() - started, 2)
            m.result["latency_s"], m.result["cost_usd"] = latency, round(m.cost_usd, 6)
            root_obs.update(output={"status": pending_status, "cost_usd": m.cost_usd, "latency_s": latency,
                                    "operator_message": m.result.get("decision", {}).get("operator_message")})
            tracing.score(m.trace_id, "mission_status", pending_status, data_type="CATEGORICAL")
            tracing.score(m.trace_id, "cost_usd", round(m.cost_usd, 6))
            store.upsert_mission(client, mission_id=m.mission_id, trace_id=m.trace_id,
                                 question=req.question, as_of=m.as_of, status=pending_status,
                                 spec=spec.model_dump(mode="json") if spec else {},
                                 summary=m.result.get("decision", {}).get("operator_message")
                                 or m.result.get("stop_reason") or m.result.get("error", ""),
                                 cost_usd=m.cost_usd, latency_s=latency, created_at=m.created_at)
            tracing.flush()
            client.close()
            m.status = pending_status   # last: SSE "done" fires only once everything is stored


def score_against_actuals(client, m: Mission, spec: ForecastSpec, fc, dec) -> dict:
    """Realised accuracy of this mission's forecast, computed in SQL after the decision."""
    end = spec.as_of + timedelta(hours=spec.horizon_h)
    if end > chx.DATA_END:
        return {"available": False, "reason": "horizon beyond the dataset"}
    res = client.query("""
        SELECT count() AS n, sum(a.pickups) AS actual, sum(f.q50) AS pred,
               sum(abs(f.q50 - a.pickups)) / greatest(sum(a.pickups), 1) AS wape,
               avg(a.pickups <= f.q90) AS q90_cov,
               avg(a.pickups BETWEEN f.q10 AND f.q90) AS band_cov
        FROM (SELECT zone_id, ts, any(q10) AS q10, any(q50) AS q50, any(q90) AS q90
              FROM forecasts WHERE run_label = 'mission' AND spec_hash = {h:String}
              GROUP BY zone_id, ts) AS f
        INNER JOIN hourly_zone_demand AS a USING (zone_id, ts)
    """, parameters={"h": fc.spec_hash})
    n, actual, pred, wape, q90c, band = res.result_rows[0]
    naive = client.query("""
        SELECT sum(abs(toFloat64(a.pickups) - toFloat64(lw.pickups))) / greatest(sum(a.pickups), 1)
        FROM hourly_zone_demand AS a
        INNER JOIN hourly_zone_demand AS lw ON lw.zone_id = a.zone_id AND lw.ts = a.ts - INTERVAL 168 HOUR
        WHERE a.zone_id IN {z:Array(String)} AND a.ts >= {s:DateTime('UTC')} AND a.ts < {e:DateTime('UTC')}
    """, parameters={"z": [z.zone_id for z in fc.zones], "s": spec.as_of, "e": end}
    ).result_rows[0][0]
    out = {"available": True, "points": int(n), "actual_pickups": float(actual or 0),
           "q50_pickups": float(pred or 0), "wape": round(float(wape), 4),
           "naive_wape": round(float(naive or 0), 4), "q90_coverage": round(float(q90c), 4),
           "q10_q90_coverage": round(float(band), 4)}
    # Did the recommendation help? Replay the simulated supply against what really happened.
    act = client.query("""
        SELECT zone_id, ts, pickups FROM hourly_zone_demand
        WHERE zone_id IN {z:Array(String)} AND ts >= {s:DateTime('UTC')} AND ts < {e:DateTime('UTC')}
        ORDER BY zone_id, ts
    """, parameters={"z": [z.zone_id for z in fc.zones], "s": spec.as_of, "e": end})
    actual_by_zone = {z.zone_id: [0.0] * spec.horizon_h for z in fc.zones}
    for zid, ts, y in act.result_rows:
        h = int((chx.utc(ts) - spec.as_of).total_seconds() // 3600)
        if 0 <= h < spec.horizon_h:
            actual_by_zone[zid][h] = float(y)
    tph = decision_agent.TRIPS_PER_VEHICLE_H

    def unserved(plan) -> float:
        extra = {a.zone_id: a.vehicles * tph for a in (plan.actions if plan else [])}
        return round(sum(max(0.0, y - n - extra.get(z.zone_id, 0.0))
                         for z in fc.zones for y, n in zip(actual_by_zone[z.zone_id], z.naive)), 1)

    out["actual_by_zone"] = actual_by_zone
    impact = None
    if dec is not None:
        chosen = dec.q90_plan if dec.chosen == "q90" else dec.q50_plan
        other = dec.q50_plan if dec.chosen == "q90" else dec.q90_plan
        impact = {"unserved_no_action": unserved(None), "unserved_chosen_plan": unserved(chosen),
                  "unserved_other_plan": unserved(other), "chosen": dec.chosen,
                  "vehicles_chosen": chosen.vehicles, "vehicles_other": other.vehicles}
        impact["trips_recovered"] = round(impact["unserved_no_action"] - impact["unserved_chosen_plan"], 1)
        out["decision_impact"] = impact
        tracing.score(m.trace_id, "trips_recovered_simulated", impact["trips_recovered"],
                      comment="unserved(no action) - unserved(chosen plan), actuals, simulated supply")
    tracing.score(m.trace_id, "realized_wape", out["wape"], comment="post-hoc, after decision")
    tracing.score(m.trace_id, "realized_naive_wape", out["naive_wape"])
    tracing.score(m.trace_id, "realized_q90_coverage", out["q90_coverage"])
    store.insert_evaluations(client, mission_id=m.mission_id, trace_id=m.trace_id, scores={
        "realized_wape": (out["wape"], "Timestral Q50 vs actuals, post-hoc"),
        "realized_naive_wape": (out["naive_wape"], "seasonal naive vs actuals"),
        "realized_q90_coverage": (out["q90_coverage"], "share of actuals <= Q90"),
        **({"trips_recovered_simulated": (impact["trips_recovered"], "simulated supply vs actuals")} if impact else {}),
    })
    return out

