<<<<<<< HEAD
The Hackathon : A few ground rules

Timestral does the forecasting Mistral Large 4 decides what to forecast and what to do with the answer. Other models only as a baseline to beat

Everything lands in ClickHouse Raw data, every forecast (when it was made, which model size) and every agent output

Everything shows up in Langfuse If an agent ran, thereʼs a trace for it

Show one backtest Forecast a window the model never saw and say how far off it was. We also score a holdout at judging

Nothing touches the real world unsupervised Tickets, orders and messages go to a sandbox or wait for a human to approve them

Tell us whatʼs new Bring whatever code you like, and be upfront about what you built during the event

The business problem

Taxi fleet operators need to anticipate demand across geographical zones to decide where to position their available vehicles.

Our system answers:
- Where will demand increase over the next 24 hours?
- Which zones are likely to experience a shortage of taxis?
- How confident are we in these predictions?
- What should the operator do to prepare?
- What happens if we act on the median forecast versus the Q90 forecast?
The key distinction: Timestral predicts demand. Mistral Large 4 decides what to forecast, interprets uncertainty, and recommends what the operator should do.
1. Architecture matching the judging criteria
I'd use four logical agents, orchestrated by Mistral Large 4. They can all use the same underlying LLM, but have distinct responsibilities.
Mistral Large 4 — Orchestrator

Receives the operator's question, creates a plan and delegates tasks.


1. Data Agent

Queries ClickHouse, selects zones and retrieves historical data.


2. Forecast Agent

Calls Timestral. Returns quantiles and forecast metadata.


3. Evaluation Agent

Measures forecast accuracy, uncertainty and anomalies.


4. Decision Agent

Recommends vehicle repositioning and explains trade-offs.




Human approval / Sandbox

Proposed actions only. No real-world dispatch without approval.


ClickHouse

Raw data, forecasts, model versions, agent decisions and backtest results.

Langfuse

Complete traces, handoffs, latency, token usage and costs.



Important implementation detail: log every forecast with its timestamp, model checkpoint, context window, horizon and quantiles. Every agent execution should have a Langfuse trace, ideally grouped into one session/trace for the overall operator request.
2. What the actual demo should look like
I would demonstrate one concrete incident:
"Tomorrow, Manhattan is expected to experience unusually high taxi demand. How should we prepare our fleet?"

The workflow:
1. Orchestrator: decides which zones and historical periods to investigate.
2. Data Agent: executes SQL against ClickHouse.
3. Forecast Agent: calls Timestral for the next 24 hours.
4. Evaluation Agent: checks historical accuracy and uncertainty.
5. Decision Agent: recommends repositioning vehicles between zones.
6. Human: approves or rejects the proposed action.
Example of the final output (illustrative, not actual predictions):
Manhattan — Fleet recommendation
Approval required
Median demand (Q50)
310
Expected pickups / hour

High-demand scenario (Q90)
420
Expected pickups / hour



Recommended action

Reposition up to 110 additional available vehicles towards high-demand zones, subject to availability.

The decision agent explains the trade-off between service level and repositioning cost. Numbers here are placeholders.
Approve (sandbox)Reject

This gives you a strong story for the 25 points on decision quality.
3. Backtesting: this is essential
This is where I'd spend more time than on the UI.

You need two separate evaluation exercises:

A. Demonstration backtest

Choose a historical date that Timestral has never seen in its input context.

For example:
- Context: 3 weeks of historical hourly taxi demand.
- Forecast: next 24 hours.
- Compare: Timestral Q50 against actual demand.
- Measure: MAE, WAPE and Q90 coverage.
- Show: actual vs predicted demand, including uncertainty.
B. Judging holdout

Keep a separate, untouched period for evaluation. Never use it to tune the model or the agent's decision rules.

Compare Timestral with:
- Seasonal naïve: same hour last week.
- Optionally, another permitted forecasting model as a baseline.
Timestral supports 21 probabilistic quantiles, multivariate forecasting and known-future covariates. This makes Q50/Q90 and coverage particularly useful for your demonstration. 
GitHub+1


One important rule: do not let Mistral Large 4 see the actual holdout values before it generates its recommendation.
4. ClickHouse data model
Keep the schema simple. I'd start with these tables:
Table	Contents
raw_taxi_trips	Original dataset
hourly_zone_demand	Aggregated pickups per hour and zone
forecasts	Model, run timestamp, horizon, Q10–Q90
agent_runs	Inputs, outputs, decisions and agent roles
backtest_results	Predictions, actuals, MAE, WAPE, coverage
proposed_actions	Recommendations, approval status

Use ClickHouse SQL for the aggregations, ranking zones, calculating actual demand and evaluating forecasts.

Avoid downloading all raw data into Python and doing everything there. That would weaken the ClickHouse-at-scale part of the project.

Langfuse should capture the complete agent workflow, including:
- Orchestrator decisions.
- Agent handoffs.
- LLM calls.
- Tool calls and SQL execution.
- Latency and token/cost metrics.
- Final recommendation.
Langfuse itself uses ClickHouse to store traces, observations and scores in its self-hosted architecture, although your application data and Langfuse storage should still be treated as distinct logical responsibilities. 
Langfuse+1

5. Updated implementation schedule
Assuming you have until approximately 18:00:
Time	Deliverable
11:00–11:45	Download, inspect and aggregate dataset
11:45–12:30	ClickHouse schema and ingestion
12:30–13:30	Timestral integration and first forecast
13:30–14:15	Historical backtest and baseline
14:15–15:15	Mistral Large 4 agents and orchestration
15:15–16:00	Langfuse instrumentation
16:00–17:00	Decision engine, sandbox actions and evaluation
17:00–17:30	Minimal dashboard
17:30–18:00	Demo rehearsal, video and README

Prioritisation if you run out of time:
1. Working Timestral forecast.
2. Measured backtest.
3. ClickHouse persistence.
4. Mistral Large 4 orchestration.
5. Langfuse traces.
6. Decision recommendation.
7. UI polish.
Do not sacrifice the backtest or observability for a prettier interface.
6. One important technical risk
Uber TLC data primarily tells you where and when trips happened. It does not necessarily tell you how many taxis are currently available in each zone.

Therefore, don't claim to optimise actual vehicle repositioning unless you have supply data.

For the POC, you can:
- Predict demand by zone.
- Identify demand hotspots.
- Simulate available fleet capacity.
- Recommend hypothetical vehicle allocation, clearly stating the assumptions.
This is still a compelling operational use case.
7. My Timestral setup recommendation










Timestral 1.0

Start small, benchmark bigger.


- Start with Timestral-28M for fast integration.
- Try Timestral-209M for your final measured comparison.
- Use multivariate forecasting across zones.
- Use Q50 and Q90 for the decision layer.
- Keep the forecasting implementation independent of Mistral Large 4.
Official implementation: Mistral Timestral GitHub.

Final verdict
My recommendation
 Build TaxiOps AI.

I think it maps exceptionally well to the judging criteria:
Judging criterion	What we demonstrate
25 — Forecast quality	Timestral + backtest + uncertainty
25 — Multi-agent	Four specialised agents + approval
20 — Observability	Langfuse traces + evaluation + costs
15 — ClickHouse	Raw data + SQL aggregations + forecast history
15 — Decision impact	Demand planning + operational recommendations

One thing I'd insist on: make the three-minute demo tell a story, from an operator's question to a forecast, to a decision, to its Langfuse trace and measured accuracy.

I would start by getting one Timestral forecast running against ClickHouse data before building any agents. That is the biggest technical uncertainty to eliminate early.

URLS
https://drive.google.com/file/d/1759TH36c4YrkFFQEnxioRHeL0jH5EZPe/view?referrer=luma
https://drive.google.com/file/d/1UM-GmE4JoqBNcMBjLyDxQYgOpx_VZwlu/view?referrer=luma
=======
# Drivestral

Projet du hackathon **Ahead of Time** (Mistral × ClickHouse × Langfuse), Paris, 5 décembre 2026, track **Open (mobilité)**.

**Sujet :** prévoir la demande Uber horaire sur les 262 zones de New York et recommander où pré-positionner les chauffeurs avant les pics.

> Prévoir la demande Uber par zone avec **Timestral**, puis faire décider à des agents orchestrés par **Mistral Large 4** l'action qu'un opérateur prendrait, avec données et prévisions dans **ClickHouse** et chaque run tracé dans **Langfuse**.

## Structure

```
docs/hackathon/   Brief officiel de l'événement (slides)
CLAUDE.md         Contexte projet, règles et barème
```

## Construit pendant l'événement

Tout le code de ce dépôt a été écrit le 5 décembre 2026 pendant le hackathon.
>>>>>>> 7f40ae76060c10b1f83445c670bb8f2fa35dcc22
