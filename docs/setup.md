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
