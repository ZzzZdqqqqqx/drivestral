# CLAUDE.md: Drivestral

Hackathon "Ahead of Time" (Mistral × ClickHouse × Langfuse), 2026-12-05. **HARD STOP 16:00.**
Source of truth for the business problem: `README.md` (team-owned, **never edit it**).
Other refs: `docs/langfuse.md` (read before instrumenting), `docs/hackathon/ahead-of-time-slides.pdf` (official brief).

## Business problem

Fleet operator for NYC ride-hail (Uber) must decide **where to position available vehicles** for the next 24 h.
The system answers:
1. Where will demand increase in the next 24 h?
2. Which zones risk a vehicle shortage?
3. How confident are we? (quantiles)
4. What should the operator do now?
5. What changes if we act on Q50 vs Q90?

Target output (one sentence an operator would sign):
"Reposition up to 110 vehicles to Midtown + JFK before 17:00: Q90 = 420 pickups/h vs Q50 = 310. Acting on Q90 costs X extra repositioning, avoids Y unserved trips. Approval required."

**Data limit:** the dataset has demand (pickups), not supply. Fleet capacity is **simulated**, and every recommendation must state that assumption.

## Data

- Only `uber_tlc_hourly`: 262 NYC TLC zones, hourly, Jan → Jun 2015, ~1.1M rows, in ClickHouse.
- Run `DESCRIBE` / `LIMIT 5` before writing queries. Never guess column names.
- Do not use other hackathon datasets.

## Mandatory stack (judged, non-negotiable)

| Tool | Role | Hard rule |
|---|---|---|
| Timestral | All forecasts + anomaly scores | No other model forecasts, except a baseline (seasonal naive = same hour last week). Start 28M, compare 209M at the end. Use Q50/Q90 (21 quantiles available), multivariate across zones. |
| Mistral Large 4 | Orchestrator: plans, delegates, decides | Smaller Mistral models are OK for sub-agents. It must **never see holdout actuals** before deciding. |
| ClickHouse | Data, aggregations, all forecasts, all agent outputs | SQL does the heavy lifting. Never pull raw data into pandas to aggregate. |
| Langfuse | Trace + score every run | One root trace per operator request; one span per agent; cost per run; ≥1 score. See `docs/langfuse.md`. |

## Agents: forecast adapted to each question

```
Operator question
 → Orchestrator (Mistral Large 4): question → ForecastSpec (structured JSON via function calling)
      {zones | "all_active", context_start, as_of, horizon_h, granularity, quantiles}
 1. Data Agent        writes SQL from the spec → ClickHouse → series (bounded by as_of)
 2. Forecast Agent    Timestral on returned series → Q10/Q50/Q90 → forecasts table
 3. Evaluation Agent  interval width, anomalies, past accuracy on these zones
 4. Decision Agent    repositioning proposal + Q50 vs Q90 trade-off
 → Human approval     sandbox only; proposed_actions, status=pending
```
- Scope is a spec parameter, not fixed: "where will demand rise?" ⇒ `all_active` zones.
- Agents **stop and ask** before any risky action. Nothing is dispatched for real.

### Guardrails for agent-written SQL
- Read-only ClickHouse user, allowlisted tables/views only, enforced `LIMIT` + query timeout.
- **`as_of` is injected by code, not by the LLM**: every query is restricted to `ts < as_of` (parameterized view). This prevents holdout leakage.
- Log every SQL string + row count to Langfuse and `agent_runs`.
- Cache forecasts by spec hash and reuse them instead of calling Timestral again.
- Check the resource pack: if Timestral is exposed as a ClickHouse function, Data + Forecast can be one query.

## ClickHouse schema (versioned in `sql/`)

| Table | Content |
|---|---|
| `uber_tlc_hourly` | raw (provided) |
| `hourly_zone_demand` | pickups per zone × hour |
| `forecasts` | forecast_id, trace_id, spec_hash, spec (JSON), created_at, model (28M/209M), context_window, horizon, zone, ts, q10…q90 |
| `agent_runs` | trace_id, agent, input, output, created_at |
| `backtest_results` | window, zone, pred, actual, MAE, WAPE, q90_coverage |
| `proposed_actions` | trace_id, zone, vehicles, rationale, q50, q90, status |

Store the Langfuse `trace_id` in every agent and action row.

## Backtest (highest priority after first forecast)

- **Question replay:** a fixed set of 10–20 operator questions (Langfuse dataset). Replay the full pipeline with `as_of` before the test window, then score against actuals (Langfuse experiment).
- **Demo backtest:** context = 3 weeks hourly, forecast = next 24 h on an unseen window. Metrics: MAE, WAPE, Q90 coverage. Compare against the seasonal naive baseline. Report misses honestly.
- **Holdout:** a separate untouched period. Never tune on it.
- Push metrics as Langfuse scores (`backtest_wape`, `q90_coverage`).

## Scoring (100 pts, evidence beats polish)

25 forecast + prescription quality · 25 multi-agent design · 20 observability/eval · 15 ClickHouse at scale · 15 decision impact.
Jury checks: forecasts come from Timestral, and every agent run is in Langfuse.

## Priority order (cut from the bottom if late)

1. One Timestral forecast on ClickHouse data (biggest risk: do first)
2. Measured backtest + baseline
3. ClickHouse persistence
4. Mistral Large 4 orchestration
5. Langfuse traces + scores + cost
6. Decision recommendation + approval
7. UI polish

## Schedule (compressed to 16:00)

| By | Deliverable |
|---|---|
| 11:45 | data inspected, `hourly_zone_demand` built |
| 12:30 | first Timestral forecast (register team at 12:30) |
| 13:15 | backtest + baseline, results stored |
| 14:15 | agents + orchestration |
| 14:45 | Langfuse traces, scores, cost |
| 15:30 | decision + approval flow, minimal UI |
| 16:00 | **submit:** repo + demo video + Langfuse project link |

## Demo (3 min)

1. Operator question: "Tomorrow Manhattan expects unusually high demand, how do we prepare the fleet?"
2. Orchestrator plan + which agent does each step
3. SQL + Timestral call that made the numbers
4. Decision with range (Q50 vs Q90)
5. Langfuse trace of that exact run (latency, cost) + backtest accuracy

## Conventions

- Python. Secrets only in `.env` (gitignored); keep `.env.example` current.
- No un-traced LLM, Timestral or SQL call.
- Layout: `src/` agents, `sql/` DDL + queries, `app/` UI, `docs/` notes and backtest results.
- Be explicit about what was built during the event (it all was).
