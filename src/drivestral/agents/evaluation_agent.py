"""Evaluation Agent: how much should the operator trust this forecast?

Deterministic metrics decide the floor of the risk level; Mistral Large 4 reads
them and writes the explanation. The LLM may raise the risk level, never lower it.
"""

from __future__ import annotations

import json

import numpy as np
from clickhouse_connect.driver.client import Client

from drivestral.agents.contracts import EvaluationResult, ForecastResult, ForecastSpec, ZoneRisk
from drivestral.tools import clickhouse as chx
from drivestral.tools import llm

LEVELS = ["low", "medium", "high"]

SYSTEM = """You are the Evaluation Agent of a NYC ride-hail fleet copilot.
You receive Timestral forecast diagnostics per zone (interval width, anomaly score from
Timestral's own quantiles on the last observed day, surge vs same hour last week, and the
zone's past backtest accuracy measured only on hours before as_of).
Judge whether the forecast is reliable enough to act on. Be concrete, cite zones and numbers.
You may raise the risk level above the rule-based floor, never lower it."""

PARAMS = {
    "type": "object",
    "properties": {
        "risk_level": {"type": "string", "enum": LEVELS},
        "warnings": {"type": "array", "items": {"type": "string"},
                     "description": "Short, specific warnings (zone + number)."},
        "narrative": {"type": "string", "description": "2-3 sentences for the operator."},
    },
    "required": ["risk_level", "warnings", "narrative"],
}


def _rules(zones: list[ZoneRisk]) -> tuple[str, list[str]]:
    level, warnings = 0, []
    for z in zones:
        if z.anomaly_score >= 0.5:
            level = 2
            warnings.append(f"{z.zone_name}: {z.anomaly_score:.0%} of the last 24 h fell outside "
                            "Timestral's Q10-Q90 (demand shock in progress).")
        elif z.anomaly_score >= 0.3:
            level = max(level, 1)
            warnings.append(f"{z.zone_name}: anomaly score {z.anomaly_score:.0%} on the last day.")
        if z.past_q90_coverage is not None and z.past_q90_coverage < 0.8:
            level = 2
            warnings.append(f"{z.zone_name}: past Q90 coverage only {z.past_q90_coverage:.0%}.")
        if z.interval_ratio > 1.2:
            level = max(level, 1)
            warnings.append(f"{z.zone_name}: wide interval (Q10-Q90 = {z.interval_ratio:.0%} of Q50).")
    surges = [z for z in zones if z.surge_vs_last_week > 0.25]
    if surges:
        level = max(level, 1)
        warnings.append("Forecast above last week by >25%: " + ", ".join(
            f"{z.zone_name} (+{z.surge_vs_last_week:.0%})" for z in surges[:5]))
    return LEVELS[level], warnings


def run(client: Client, spec: ForecastSpec, fc: ForecastResult, anomaly: np.ndarray,
        step: chx.StepLog) -> tuple[EvaluationResult, llm.LLMResult]:
    past = chx.past_accuracy(client, step, zone_ids=[z.zone_id for z in fc.zones], as_of=spec.as_of)
    past_by = {r["zone_id"]: r for r in past.iter_rows(named=True)}

    zones = []
    for i, z in enumerate(fc.zones):
        q10, q50, q90, naive = (np.asarray(v, dtype=float) for v in (z.q10, z.q50, z.q90, z.naive))
        p = past_by.get(z.zone_id)
        zones.append(ZoneRisk(
            zone_id=z.zone_id, zone_name=z.zone_name,
            interval_ratio=round(float((q90 - q10).sum() / max(q50.sum(), 1.0)), 3),
            anomaly_score=round(float(anomaly[i]), 3),
            surge_vs_last_week=round(float(q50.sum() / max(naive.sum(), 1.0) - 1.0), 3),
            past_wape=p["wape"] if p else None,
            past_q90_coverage=p["q90_coverage"] if p else None,
        ))

    floor, warnings = _rules(zones)
    fallback = {"risk_level": floor, "warnings": warnings,
                "narrative": f"Rule-based assessment: risk {floor}. " + (warnings[0] if warnings else
                             "No anomaly, intervals and past coverage within bounds.")}
    res = llm.call_tool(
        name="llm.evaluation", system=SYSTEM,
        user=json.dumps({"as_of": spec.as_of.isoformat(), "horizon_h": spec.horizon_h,
                         "model": fc.model, "rule_based_floor": floor, "rule_warnings": warnings,
                         "zones": [z.model_dump() for z in zones]}, default=str),
        tool_name="report_forecast_risk",
        tool_description="Report how reliable the forecast is.",
        parameters=PARAMS, fallback=fallback,
    )
    level = res.args.get("risk_level", floor)
    if LEVELS.index(level) < LEVELS.index(floor):   # LLM cannot de-escalate
        level = floor
    llm_warnings = [w for w in res.args.get("warnings", []) if isinstance(w, str)]
    merged = list(dict.fromkeys(warnings + llm_warnings))
    return EvaluationResult(risk_level=level, warnings=merged, zones=zones,
                            narrative=str(res.args.get("narrative", fallback["narrative"]))), res
