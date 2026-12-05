# Setup

## 1. Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m ipykernel install --user --name drivestral --display-name "Python (drivestral)"
```

`requirements.txt` installs the package in editable mode (`-e .`), so `src/drivestral`
is importable from anywhere. The notebook also injects `src/` on `sys.path`, so it
works even without the editable install.

### Timestral (notebook 02)

Forecasting dependencies are kept out of the base install so ingestion stays light:

```powershell
pip install -r requirements-forecast.txt   # torch + safetensors + timestral from GitHub
```

On Linux, install the CPU wheel first or pip downloads multi-GB CUDA packages:

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-forecast.txt
```

Weights (`mistralai/Timestral-28M`, 111 MB; 209M is 837 MB) download to the HF cache on
first use. Measured on this machine (emulated x64 CPU, no GPU): model load 1 s once cached
(10 s including the first download), 12 zones × 24 h in 0.4 s, and the full 14-origin
backtest (4,032 scored points) in 5.2 s.

## 2. Credentials

Copy `.env.example` to `.env` and fill in the ClickHouse Cloud credentials. `.env`
is gitignored. The service listens on port 8443 with TLS (`CLICKHOUSE_SECURE=true`).

**If 8443 times out at TCP level** (venue Wi-Fi often only allows 443), use
`CLICKHOUSE_PORT=443`: ClickHouse Cloud answers the same HTTPS interface there.
This happened on the hackathon network; `Test-NetConnection <host> -Port 8443`
returns `False` while `-Port 443` returns `True`.

## 3. Known environment quirk — Windows ARM64

This machine is a Snapdragon laptop running an **emulated x64 Python**. Polars reads
the ARM CPU flags but its wheel advertises x86 flags (`sse3`), so a bare
`import polars` fails with:

```
RuntimeError: unknown feature flag: 'sse3'
```

`drivestral/__init__.py` sets `POLARS_SKIP_CPU_CHECK=1` before Polars is imported,
which is the documented escape hatch. Consequence:

- **always import `drivestral` before `polars`** in scripts and notebooks (the
  provided notebook does this);
- or export `POLARS_SKIP_CPU_CHECK=1` in the shell / kernel if you need a bare
  Polars session.

The same emulation applies to PyTorch in phase 2: it works, but it is not native.
Prefer `Timestral-28M` for the demo and keep `Timestral-209M` for a timed comparison.

## 3b. Hugging Face Xet backend

HF's new Xet transfer fails on this network with `CAS Client Error` and retries
silently for minutes, which looked like a hang in `load_dataset`. `drivestral`
sets `HF_HUB_DISABLE_XET=1` before `huggingface_hub` is imported, so downloads go
through the classic CDN (2 s for this dataset). Import `drivestral` before
`huggingface_hub` if you write your own scripts.

## 4. Why not pandas

The dataset is 1.1M rows of integer counts. Polars keeps the reshape at a few
seconds and avoids a copy-heavy `explode` on nested lists. Every aggregation the
notebook shows is also expressible in ClickHouse SQL, which is where the heavy
lifting belongs.

## 5. Multi-agent API + UI (phase 3)

```bash
uv pip install --python .venv/bin/python -e ".[forecast,api]"
# .env additions (secrets stay in .env):
#   MISTRAL_API_KEY=...            required for live LLM agents (else rule-based fallback, flagged in UI/traces)
#   MISTRAL_MODEL=mistral-large-latest       orchestrator (Mistral Large 4 id from the event)
#   MISTRAL_AGENT_MODEL=...        optional, sub-agents (defaults to MISTRAL_MODEL)
#   MISTRAL_PRICE_INPUT_PER_M=0.5  MISTRAL_PRICE_OUTPUT_PER_M=1.5   USD / 1M tokens, for cost per run
#   LANGFUSE_PUBLIC_KEY=pk-lf-...  LANGFUSE_SECRET_KEY=sk-lf-...  LANGFUSE_HOST=https://cloud.langfuse.com
#   SIM_TRIPS_PER_VEHICLE_H=2.5    SIM_COST_PER_REPOSITION_USD=12  simulated supply assumptions
.venv/bin/uvicorn drivestral.api.main:app --port 8000     # applies sql/003_orchestration.sql at startup
cd app && npm install && npx astro dev --port 4321          # PUBLIC_API defaults to http://localhost:8000
```

Mission flow (`src/drivestral/agents/orchestrator.py`), one Langfuse trace per mission:

| Step | Agent | Intelligence | Writes |
|---|---|---|---|
| 1 | Orchestrator plan | Mistral Large 4, function call → `ForecastSpec` (`as_of` injected by code) | `agent_runs` |
| 2 | Data Agent | guarded SQL tools, `ts < as_of`, allowlist, readonly, timeout | `agent_runs` (SQL + rows) |
| 3 | Forecast Agent | Timestral multivariate, cached by `spec_hash`; anomaly score = last 24 h vs Timestral Q10–Q90 | `forecasts` (`run_label='mission'`) |
| 4 | Evaluation Agent | rule floor + Mistral narrative (may escalate, never de-escalate) | `agent_runs` |
| 5 | Orchestrator gate | Mistral proposes proceed/escalate/stop; code forces escalate on high risk | `agent_runs` |
| 6 | Decision Agent | simulated Q50 vs Q90 plans; Mistral picks one + writes the operator sentence; code validates | `proposed_actions` (`pending_approval`) |
| 7 | Post-hoc scoring | actuals joined in SQL **after** the decision is stored; never shown to an LLM | `agent_evaluations`, Langfuse scores |

Approvals: `POST /api/approvals/{id}` → status + Langfuse `operator_approval` score. Sandbox only.

## 6. Question replay (Langfuse dataset + experiment)

```bash
.venv/bin/python -m drivestral.experiment              # 10 operator questions, full pipeline, ~3 min
.venv/bin/python -m drivestral.experiment --limit 3    # smoke run
```

Creates/updates the Langfuse dataset `drivestral-operator-questions` (question + scenario `as_of`
+ expected scope), runs every item through the full mission (each mission's agent spans nest
under its experiment item trace), then scores it after the decision, against actuals no agent saw:
`completed`, `scope_correct`, `forecast_wape`, `baseline_wape`, `beats_baseline`, `q90_coverage`,
`trips_recovered_sim`, `llm_cost_usd`; run-level means on the experiment. Results table:
`docs/experiment.md`. Re-run after a prompt or model change and compare the runs in Langfuse.
