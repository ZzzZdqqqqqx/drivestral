# Drivestral

**Ask where your taxis should be tomorrow. Get a demand forecast, a risk zone map, and an approval-ready repositioning plan.**

Drivestral is a fleet-operations copilot for NYC ride-hail. An operator asks a question in plain English. Mistral Large 4 turns it into a forecast spec, Timestral predicts demand by zone, and the agent team returns a concrete recommendation with a confidence range — never a real dispatch.

Built at **Ahead of Time** (Mistral × ClickHouse × Langfuse), December 2026.

---

## The question it answers

> *"Tomorrow Manhattan is expected to see unusually high demand. How should we prepare the fleet?"*

```
Manhattan — Fleet recommendation                    Approval required

Median demand (Q50)     310 pickups/h
High-demand case (Q90)  420 pickups/h

Reposition up to 110 vehicles toward the highest-demand zones before 17:00.
The Q90 plan trades extra repositioning cost for fewer unserved trips.
Sandbox only — a human must approve.
```

*(Illustrative output; figures come from the live pipeline.)*

Timestral does the forecasting. Mistral Large 4 decides **what** to forecast, interprets the uncertainty, and recommends the action.

## Results

Timestral beats a seasonal-naive baseline on the same 4,032 zone-hours (12 densest NYC zones, 14 days, 504 h context, 24 h horizon):

| Model | WAPE | Skill vs. naive | Q90 coverage | Inference |
|---|---:|---:|---:|---:|
| **Timestral-209M** (default) | **18.5%** | **+13.9%** | 91.3% | 16.1 s |
| Timestral-28M | 19.3% | +10.6% | 91.5% | 2.5 s |
| Seasonal naive (168 h) | 21.5% | — | — | — |

209M wins on 10 of 14 days and 9 of 12 zones. Full per-day and per-zone breakdowns: [`docs/benchmark.md`](docs/benchmark.md).

## How it works

```
Operator question
  │
  ▼
Orchestrator (Mistral Large 4)
  question → ForecastSpec { zones, as_of, horizon, quantiles }
  │
  ├─ Data Agent        guarded SQL → ClickHouse (strictly ts < as_of)
  ├─ Forecast Agent    Timestral → Q10 / Q50 / Q90, cached by spec hash
  ├─ Evaluation Agent  interval width, anomalies, past accuracy
  └─ Decision Agent    Q50 vs Q90 plans, cost/reward trade-off
  │
  ▼
Human approval (sandbox)  →  proposed_actions, status = pending_approval
  │
  ▼
Post-hoc scoring against actuals the LLM never saw
```

Every mission is one Langfuse trace: one span per agent, every LLM, Timestral and SQL call, plus latency, token cost and scores. Every forecast, decision and approval is stored in ClickHouse with its `trace_id`.

**Guardrails:** `as_of` is injected by code, not the model; SQL runs read-only against an allowlist; nothing is dispatched without human approval. Fleet capacity is simulated (the TLC data has demand, not supply) and every recommendation states that assumption.

## Stack

| Layer | Technology |
|---|---|
| Forecasting | Timestral (28M / 209M), 21 quantiles, multivariate |
| Orchestration | Mistral Large 4 via function calling |
| Data & storage | ClickHouse Cloud — raw trips, forecasts, agent runs, backtests, actions |
| Observability | Langfuse — traces, sessions, cost, datasets, experiments |
| API / UI | FastAPI + server-sent events, Astro |

## Quickstart

```bash
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Windows
# source .venv/bin/activate           # macOS / Linux
pip install -r requirements.txt       # includes Torch + Timestral

# Create .env with ClickHouse, Mistral and Langfuse credentials
python -m uvicorn drivestral.api.main:app --port 8000
cd app && npm install && npm run dev  # http://localhost:4321
```

Load the data once via [`notebooks/01_ingest_uber_tlc.ipynb`](notebooks/01_ingest_uber_tlc.ipynb). The API applies the orchestration schema at startup.

Run the benchmark and the question-replay experiment:

```bash
python -m drivestral.benchmark
python -m drivestral.experiment --limit 3
```

No `MISTRAL_API_KEY`? The pipeline still runs with a rule-based fallback, clearly flagged in the UI and traces.

## Repository layout

```
src/drivestral/
  agents/       orchestrator + data, forecast, evaluation, decision agents
  api/          FastAPI app (missions, SSE, forecasts, backtests, approvals)
  services/     mission, approval, hotspot and storage logic
  tools/        ClickHouse, LLM and Langfuse tracing wrappers
  forecasting.py, backtest.py, benchmark.py   Timestral inference, scoring
  ingest.py, transform.py, hf_source.py      data loading and schema
sql/            versioned ClickHouse DDL
app/            Astro operator UI
notebooks/      ingestion, Timestral demo, rolling backtest
docs/           setup, backtest, benchmark, experiment, Langfuse notes
```

## Docs

- [Setup](docs/setup.md) — environment, credentials, Windows ARM64 quirks
- [Backtest](docs/backtest.md) — protocol, per-zone and per-day results
- [Benchmark](docs/benchmark.md) — 28M vs 209M vs baseline
- [Experiment](docs/experiment.md) — question replay through the full pipeline
- [Langfuse](docs/langfuse.md) — what gets traced and scored

## Notes

- Dataset: NYC TLC Uber hourly, 262 zones, Jan–Jun 2015, ~1.1M rows.
- All code in this repo was written during the hackathon.
- Actions are proposals only. The sandbox never touches real dispatch.
