"""Question replay: a Langfuse dataset of operator questions, run through the full pipeline.

    .venv/bin/python -m drivestral.experiment            # create/refresh dataset + run an experiment
    .venv/bin/python -m drivestral.experiment --limit 3  # quick smoke run

Each dataset item is an operator question plus the scenario date (`as_of`, set by code,
never by the LLM). The task runs one full mission (orchestrator -> data -> Timestral ->
evaluation -> gate -> decision) inside the experiment item's trace, so every agent span
shows up under the experiment row in Langfuse.

Scoring happens after the decision is stored, against actuals the agents never saw
(`orchestrator.score_against_actuals`): forecast error vs the seasonal-naive baseline,
Q90 coverage, simulated trips recovered, plus whether the orchestrator picked the right
scope. Run-level scores aggregate them. A results table is written to docs/experiment.md.
"""

from __future__ import annotations

import argparse
import uuid
from datetime import datetime, timezone
from statistics import mean

from drivestral.agents import orchestrator
from drivestral.agents.contracts import MissionRequest
from drivestral.config import REPO_ROOT
from drivestral.tools import tracing

DATASET = "drivestral-operator-questions"

# question, as_of (scenario "now"), expected scope, why this day
QUESTIONS = [
    ("Prepare Manhattan for tomorrow's demand.", "2015-06-18", {"scope": "borough", "borough": "Manhattan"}, "normal weekday"),
    ("Prepare Manhattan for tomorrow's demand.", "2015-06-27", {"scope": "borough", "borough": "Manhattan"}, "unseen demand shock (Pride weekend)"),
    ("Should we reposition taxis to JFK and LaGuardia tomorrow?", "2015-05-22", {"scope": "zones", "any_zone": ["JFK", "LaGuardia"]}, "Friday before Memorial Day"),
    ("Which zones will be underserved or spike tomorrow?", "2015-06-20", {"scope": "all_active"}, "Saturday"),
    ("How should we prepare Brooklyn for Saturday?", "2015-06-13", {"scope": "borough", "borough": "Brooklyn"}, "Saturday"),
    ("Where will demand rise in the next 24 hours?", "2015-05-01", {"scope": "all_active"}, "Friday"),
    ("Do we need more cars in Queens tomorrow?", "2015-04-02", {"scope": "borough", "borough": "Queens"}, "Thursday"),
    ("Prepare the fleet for tomorrow around Times Square and Midtown.", "2015-03-14", {"scope": "zones", "any_zone": ["Times Sq", "Midtown"]}, "Saturday"),
    ("Is there a demand spike coming in Manhattan tomorrow?", "2015-01-27", {"scope": "borough", "borough": "Manhattan"}, "day of the January 2015 blizzard travel ban"),
    ("Tomorrow is Memorial Day, where should idle vehicles go?", "2015-05-25", {"scope": "all_active"}, "public holiday"),
]


def ensure_dataset(lf) -> None:
    lf.create_dataset(name=DATASET, description="Operator questions replayed through the full Drivestral pipeline. "
                      "as_of is the scenario 'now'; actuals after as_of are only used for scoring.",
                      metadata={"source": "src/drivestral/experiment.py"})
    for i, (q, as_of, expected, why) in enumerate(QUESTIONS):
        lf.create_dataset_item(  # deterministic id: re-running upserts instead of duplicating
            dataset_name=DATASET, id=f"dq-{i:02d}",
            input={"question": q, "as_of": f"{as_of}T00:00:00Z", "fleet_available": 300},
            expected_output=expected, metadata={"day": why})


def task(*, item, **_):
    """One full mission, nested in the experiment item's trace."""
    lf = tracing.client()
    inp = item.input if hasattr(item, "input") else item["input"]
    req = MissionRequest(question=inp["question"], as_of=inp["as_of"], fleet_available=inp.get("fleet_available", 300))
    m = orchestrator.Mission(mission_id=uuid.uuid4().hex[:12], trace_id=lf.get_current_trace_id(), request=req,
                             as_of=datetime.fromisoformat(inp["as_of"].replace("Z", "+00:00")).astimezone(timezone.utc),
                             parent_span_id=lf.get_current_observation_id())
    orchestrator.run_mission(m, m.events.append)   # events drive step numbering in agent_runs
    r = m.result
    dec, out = r.get("decision") or {}, r.get("outcome") or {}
    plan = (dec.get("q90_plan") if dec.get("chosen") == "q90" else dec.get("q50_plan")) or {}
    return {
        "mission_id": m.mission_id, "status": m.status, "spec": r.get("spec") or _spec_from_events(m),
        "risk_level": (r.get("evaluation") or {}).get("risk_level"), "gate": (r.get("gate") or {}).get("route"),
        "chosen": dec.get("chosen"), "vehicles": plan.get("vehicles"), "operator_message": dec.get("operator_message"),
        "wape": out.get("wape"), "naive_wape": out.get("naive_wape"), "q90_coverage": out.get("q90_coverage"),
        "trips_recovered": (out.get("decision_impact") or {}).get("trips_recovered"),
        "cost_usd": r.get("cost_usd"), "latency_s": r.get("latency_s"),
        "error": r.get("error") or r.get("stop_reason"),
    }


def _spec_from_events(m) -> dict | None:
    """A stopped mission has no final result spec; read it from the orchestrator's plan event."""
    for e in m.events:
        if e.detail.get("spec"):
            return e.detail["spec"]
    return None


def _scope_ok(spec: dict | None, expected: dict) -> bool:
    if not spec or spec.get("scope") != expected["scope"]:
        return False
    if expected["scope"] == "borough":
        return spec.get("borough") == expected["borough"]
    if expected["scope"] == "zones":
        names = " ".join(spec.get("zone_names") or []).lower()
        return any(z.lower() in names for z in expected["any_zone"])
    return True


def evaluate(*, input, output, expected_output, **_):
    """Item scores. Forecast/decision scores use actuals, computed after the decision."""
    o = output or {}
    ev = [
        {"name": "completed", "value": 1.0 if o.get("status") in ("awaiting_approval", "escalated") else 0.0,
         "comment": o.get("error") or o.get("status")},
        {"name": "scope_correct", "value": 1.0 if _scope_ok(o.get("spec"), expected_output) else 0.0,
         "comment": f"expected {expected_output}, got scope={(o.get('spec') or {}).get('scope')} "
                    f"borough={(o.get('spec') or {}).get('borough')} zones={(o.get('spec') or {}).get('zone_names')}"},
    ]
    if o.get("wape") is not None:
        ev += [
            {"name": "forecast_wape", "value": o["wape"], "comment": "Timestral Q50 vs actuals"},
            {"name": "baseline_wape", "value": o["naive_wape"], "comment": "same hour last week vs actuals"},
            {"name": "beats_baseline", "value": 1.0 if o["wape"] < o["naive_wape"] else 0.0},
            {"name": "q90_coverage", "value": o["q90_coverage"], "comment": "share of zone-hours with actual <= Q90"},
        ]
    if o.get("trips_recovered") is not None:
        ev.append({"name": "trips_recovered_sim", "value": o["trips_recovered"], "comment": "simulated supply, actual demand"})
    if o.get("cost_usd") is not None:
        ev.append({"name": "llm_cost_usd", "value": o["cost_usd"]})
    return ev


def summarize(*, item_results, **_):
    """Run-level scores (shown on the experiment in Langfuse)."""
    def vals(name):
        return [e.value for r in item_results for e in (r.evaluations or []) if e.name == name]
    out = []
    for name, label in [("completed", "completion_rate"), ("scope_correct", "scope_accuracy"),
                        ("beats_baseline", "share_beats_baseline"), ("forecast_wape", "mean_forecast_wape"),
                        ("baseline_wape", "mean_baseline_wape"), ("q90_coverage", "mean_q90_coverage"),
                        ("llm_cost_usd", "mean_llm_cost_usd")]:
        v = vals(name)
        if v:
            out.append({"name": label, "value": round(mean(v), 4), "comment": f"over {len(v)} questions"})
    return out


def write_report(result, path=REPO_ROOT / "docs" / "experiment.md") -> None:
    rows = []
    for r in result.item_results:
        inp = r.item.input if hasattr(r.item, "input") else r.item["input"]
        o = r.output or {}
        sc = {e.name: e.value for e in (r.evaluations or [])}
        fmt = lambda x, p=True: "–" if x is None else (f"{x:.1%}" if p else f"{x:,.0f}")
        rows.append(f"| {inp['as_of'][:10]} | {inp['question']} | {o.get('status')} | "
                    f"{'✓' if sc.get('scope_correct') else '✗'} | {o.get('risk_level') or '–'} | {o.get('chosen') or '–'} | "
                    f"{fmt(o.get('wape'))} | {fmt(o.get('naive_wape'))} | {fmt(o.get('q90_coverage'))} | "
                    f"{fmt(o.get('trips_recovered'), False)} |")
    runs = "\n".join(f"- **{e.name}**: {e.value} ({e.comment})" for e in (result.run_evaluations or []))
    path.write_text(f"""# Question replay: Langfuse experiment

Generated by `python -m drivestral.experiment` on {datetime.now():%Y-%m-%d %H:%M}.
Dataset `{DATASET}` ({len(QUESTIONS)} operator questions), run `{result.run_name}`.
Langfuse: {getattr(result, 'experiment_url', None) or '(see Datasets in the Langfuse project)'}

Each question runs the full pipeline with `as_of` = scenario date (set by code). Accuracy and
trips recovered are computed **after** the decision is stored, against actuals no agent saw.
Fleet supply is simulated (the data has demand only).

## Run-level scores

{runs}

## Per question

| as_of | question | status | scope | risk | plan | Timestral WAPE | baseline WAPE | Q90 coverage | trips recovered (sim.) |
|---|---|---|---|---|---|---|---|---|---|
{chr(10).join(rows)}
""", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--run-name", default=f"pipeline-{datetime.now():%Y%m%d-%H%M}")
    args = ap.parse_args()
    if not tracing.enabled():
        raise SystemExit("Langfuse keys missing (.env): the experiment needs Langfuse.")
    lf = tracing.client()
    ensure_dataset(lf)
    items = lf.get_dataset(DATASET).items
    items = sorted(items, key=lambda it: it.id)[: args.limit] if args.limit else items
    data = items
    result = lf.run_experiment(
        name="Drivestral question replay", run_name=args.run_name,
        description="Full pipeline (Mistral Large 4 + Timestral-209M) on operator questions; scored against actuals after the decision.",
        data=data, task=task, evaluators=[evaluate], run_evaluators=[summarize], max_concurrency=2,
        metadata={"orchestrator": "mistral-large-4", "forecaster": "Timestral-209M"},
    )
    lf.flush()
    write_report(result)
    print(f"run: {result.run_name}\nurl: {getattr(result, 'experiment_url', None)}")
    for e in result.run_evaluations or []:
        print(f"  {e.name}: {e.value}")


if __name__ == "__main__":
    main()
