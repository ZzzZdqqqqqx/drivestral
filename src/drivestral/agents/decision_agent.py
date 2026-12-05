"""Decision Agent: Q50 plan vs Q90 plan, then Mistral Large 4 picks one and explains it.

The numbers (vehicles, cost, unserved trips) come from a deterministic fleet
simulation; the LLM only chooses between the two computed plans and writes the
rationale. Validation of the final action happens in code.

DATA LIMIT: the dataset has demand (pickups) only, not supply. Fleet capacity is
SIMULATED with the assumptions in ASSUMPTIONS below, stated in every recommendation.
"""

from __future__ import annotations

import json
import math
import os

import numpy as np

from drivestral.agents.contracts import (
    DecisionResult, EvaluationResult, ForecastResult, ForecastSpec, PlanOption, ZoneAction,
)
from drivestral.tools import llm

TRIPS_PER_VEHICLE_H = float(os.getenv("SIM_TRIPS_PER_VEHICLE_H", "2.5"))
COST_PER_REPOSITION_USD = float(os.getenv("SIM_COST_PER_REPOSITION_USD", "12"))
ASSUMPTIONS = [
    "SIMULATED supply: the dataset has pickups only, no vehicle positions.",
    "Baseline supply per zone-hour = demand of the same hour last week (fleet sized to last week).",
    f"One repositioned vehicle serves {TRIPS_PER_VEHICLE_H:g} pickups/hour.",
    f"One repositioning costs ${COST_PER_REPOSITION_USD:g} (empty miles + driver time).",
]

SYSTEM = """You are the Decision Agent of a NYC ride-hail fleet copilot. Two repositioning plans
were computed from Timestral quantiles: one sized on Q50 (median demand), one on Q90 (a bad but
plausible case). Choose one. Weigh the extra repositioning cost against the unserved trips it
avoids, and the Evaluation Agent's risk assessment. If the evaluation risk is high, say clearly
that the recommendation needs extra human scrutiny. Fleet supply is SIMULATED: say so.
Write `operator_message` as ONE sentence an operator would sign, at most 40 words: vehicle count,
the top 2-3 zones only, then "(+N more)" where N = zone_count minus the zones you named, the deadline = that plan's `first_move` as a weekday and hour
(e.g. "before Sat 14:00"; never use a window end),
and the Q50 vs Q90 trade-off in round numbers. End with "Approval required."
Example: "Reposition 290 vehicles to West Village, East Village and Union Sq (+12 more) before Sat 00:00:
planning on Q90 costs $3.5k vs $1.3k on Q50 but cuts unserved trips from ~2,200 to ~30 if Q90 hits.
Approval required."""

PARAMS = {
    "type": "object",
    "properties": {
        "chosen": {"type": "string", "enum": ["q50", "q90"]},
        "operator_message": {"type": "string"},
        "rationale": {"type": "string", "description": "2-4 sentences: trade-off and risk."},
    },
    "required": ["chosen", "operator_message", "rationale"],
}


def _plan(fc: ForecastResult, basis: str, fleet: int) -> PlanOption:
    needs = []
    for z in fc.zones:
        target = np.asarray(z.q90 if basis == "q90" else z.q50, dtype=float)
        gap = np.clip(target - np.asarray(z.naive, dtype=float), 0, None)
        if gap.max() <= 0:
            continue
        peak = int(gap.argmax())
        lo = hi = peak                       # contiguous shortfall run around the peak hour
        while lo > 0 and gap[lo - 1] > 0:
            lo -= 1
        while hi < len(gap) - 1 and gap[hi + 1] > 0:
            hi += 1
        hot = np.arange(lo, hi + 1)
        needs.append((z, math.ceil(gap.max() / TRIPS_PER_VEHICLE_H), hot, peak))
    needs.sort(key=lambda n: -n[1])
    total_need = sum(n[1] for n in needs)
    # Fleet cap: scale every zone's need by the same factor instead of starving the tail.
    scale = min(1.0, fleet / total_need) if total_need else 0.0

    actions = []
    for z, vehicles, hot, peak in needs:
        vehicles = int(math.floor(vehicles * scale))
        if vehicles <= 0:
            continue
        actions.append(ZoneAction(
            zone_id=z.zone_id, zone_name=z.zone_name, vehicles=vehicles,
            window_start=z.ts[int(hot[0])], window_end=z.ts[int(hot[-1])],
            q50_peak=round(float(z.q50[peak]), 1), q90_peak=round(float(z.q90[peak]), 1),
        ))
    return PlanOption(basis=basis, vehicles=sum(a.vehicles for a in actions),
                      repositioning_cost_usd=round(sum(a.vehicles for a in actions)
                                                   * COST_PER_REPOSITION_USD, 2),
                      expected_unserved_if_q90_hits=_unserved(fc, actions),
                      actions=actions)


def _unserved(fc: ForecastResult, actions: list[ZoneAction]) -> float:
    """Pickups left unserved over the horizon if demand lands on Q90, given this plan."""
    extra = {a.zone_id: a.vehicles * TRIPS_PER_VEHICLE_H for a in actions}
    total = 0.0
    for z in fc.zones:
        supply = np.asarray(z.naive, dtype=float) + extra.get(z.zone_id, 0.0)
        total += float(np.clip(np.asarray(z.q90) - supply, 0, None).sum())
    return round(total, 1)


def run(spec: ForecastSpec, fc: ForecastResult, ev: EvaluationResult,
        fleet_available: int) -> tuple[DecisionResult, llm.LLMResult]:
    p50, p90 = _plan(fc, "q50", fleet_available), _plan(fc, "q90", fleet_available)
    default = "q50" if ev.risk_level == "high" and p90.vehicles > fleet_available * 0.8 else "q90"
    chosen_plan = p90 if default == "q90" else p50
    top = ", ".join(a.zone_name for a in chosen_plan.actions[:3]) or "no zone"
    deadline = chosen_plan.actions[0].window_start.strftime("%a %H:%M") if chosen_plan.actions else "-"
    fallback = {
        "chosen": default,
        "operator_message": (
            f"Reposition up to {chosen_plan.vehicles} vehicles to {top} before {deadline} "
            f"(plan on {default.upper()}): costs ${chosen_plan.repositioning_cost_usd:,.0f}, leaves "
            f"{chosen_plan.expected_unserved_if_q90_hits:,.0f} pickups unserved if Q90 hits vs "
            f"{p50.expected_unserved_if_q90_hits:,.0f} on the Q50 plan. Supply is simulated. "
            "Approval required."),
        "rationale": f"Rule-based choice ({default}); evaluation risk {ev.risk_level}.",
    }
    res = llm.call_tool(
        name="llm.decision", system=SYSTEM,
        user=json.dumps({
            "as_of": spec.as_of.isoformat(), "fleet_available_simulated": fleet_available,
            "evaluation": {"risk_level": ev.risk_level, "warnings": ev.warnings[:10],
                           "narrative": ev.narrative},
            "q50_plan": {**p50.model_dump(), "first_move": _first_move(p50), "zone_count": len(p50.actions)},
            "q90_plan": {**p90.model_dump(), "first_move": _first_move(p90), "zone_count": len(p90.actions)},
            "assumptions": ASSUMPTIONS,
        }, default=str),
        tool_name="choose_plan", tool_description="Choose the Q50 or Q90 plan and explain.",
        parameters=PARAMS, fallback=fallback,
    )
    chosen = res.args.get("chosen") if res.args.get("chosen") in ("q50", "q90") else default
    return DecisionResult(
        chosen=chosen, q50_plan=p50, q90_plan=p90,
        operator_message=str(res.args.get("operator_message") or fallback["operator_message"]),
        rationale=str(res.args.get("rationale") or fallback["rationale"]),
        requires_human_review=True, assumptions=ASSUMPTIONS,
    ), res


def _first_move(plan: PlanOption) -> str:
    """Earliest repositioning window start, e.g. 'Sat 00:00' (the deadline the operator must meet)."""
    if not plan.actions:
        return "-"
    return min(a.window_start for a in plan.actions).strftime("%a %H:%M")


def validate(decision: DecisionResult, fc: ForecastResult, fleet_available: int) -> list[str]:
    """Deterministic checks on the proposal. Any error rejects the action."""
    plan = decision.q90_plan if decision.chosen == "q90" else decision.q50_plan
    known = {z.zone_id for z in fc.zones}
    errors = []
    if plan.vehicles > fleet_available:
        errors.append(f"{plan.vehicles} vehicles > {fleet_available} available")
    for a in plan.actions:
        if a.zone_id not in known:
            errors.append(f"unknown zone {a.zone_id}")
        if a.vehicles <= 0:
            errors.append(f"non-positive vehicles for {a.zone_name}")
    return errors
