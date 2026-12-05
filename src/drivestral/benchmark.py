"""Timestral model benchmark: 28M vs 209M vs the seasonal-naive baseline.

    .venv/bin/python -m drivestral.benchmark

Same protocol as docs/backtest.md so numbers are comparable: the 12 densest zones,
14 daily origins (2015-06-17 .. 2015-06-30), 504 h of context, 24 h horizon,
multivariate (zones are the variates of one series). All 14 origins go to the model in
one batch per model size. One ClickHouse read builds the matrix; every scored point is
written to `model_benchmark`; the run is one Langfuse trace with a tool span per model
call and scores per model. Report: docs/benchmark.md.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import numpy as np

from drivestral import forecasting
from drivestral.config import REPO_ROOT
from drivestral.queries import demand_matrix
from drivestral.tools import clickhouse as chx
from drivestral.tools import tracing

MODELS = ["28M", "209M"]
CONTEXT_H, HORIZON_H, SEASON_H = 504, 24, 168
FIRST, DAYS = datetime(2015, 6, 17, tzinfo=timezone.utc), 14

DDL = """
CREATE TABLE IF NOT EXISTS model_benchmark
(
    run_id    String,
    trace_id  String,
    model     LowCardinality(String),
    zone_id   LowCardinality(String),
    as_of     DateTime('UTC'),
    ts        DateTime('UTC'),
    step      UInt16,
    actual    Float32,
    q10       Float32,
    q50       Float32,
    q90       Float32,
    naive     Float32,
    created_at DateTime('UTC') DEFAULT now('UTC')
)
ENGINE = MergeTree
ORDER BY (run_id, model, zone_id, as_of, ts)
"""


def _metrics(actual, q10, q50, q90):
    err = np.abs(actual - q50)
    pin = lambda q, lvl: float(np.mean(np.maximum(lvl * (actual - q), (lvl - 1) * (actual - q))))
    return {
        "wape": float(err.sum() / actual.sum()), "mae": float(err.mean()),
        "q90_coverage": float(np.mean(actual <= q90)),
        "band_coverage": float(np.mean((actual >= q10) & (actual <= q90))),
        "pinball_q50": pin(q50, 0.5), "pinball_q90": pin(q90, 0.9),
        "bias": float(q50.sum() / actual.sum() - 1),
    }


def main() -> None:
    client = chx.new_client()
    client.command(DDL)
    run_id = f"bench-{datetime.now():%Y%m%d-%H%M%S}"
    trace_id = tracing.new_trace_id()
    zones = [r[0] for r in client.query(
        "SELECT zone_id FROM backtest_scores GROUP BY zone_id ORDER BY zone_id").result_rows]
    names = dict(client.query("SELECT zone_id, any(zone_name) FROM hourly_zone_demand "
                              "WHERE zone_id IN {z:Array(String)} GROUP BY zone_id", parameters={"z": zones}).result_rows)
    start = FIRST - timedelta(hours=CONTEXT_H)
    end = FIRST + timedelta(days=DAYS)
    origins = [FIRST + timedelta(days=d) for d in range(DAYS)]

    results: dict[str, dict] = {}
    with tracing.root(trace_id, "benchmark.timestral", input={"models": MODELS, "zones": zones,
                      "origins": [o.isoformat() for o in origins]}, tags=["drivestral", "benchmark"]) as root:
        wide = demand_matrix(client, zones, start=start, end=end)          # (hours, zones) validated grid
        mat = wide.select(zones).to_numpy().T.astype(np.float32)           # (zones, hours)
        idx = [CONTEXT_H + 24 * d for d in range(DAYS)]
        ctx = np.stack([mat[:, i - CONTEXT_H:i] for i in idx])             # (origins, zones, 504)
        actual = np.stack([mat[:, i:i + HORIZON_H] for i in idx])          # (origins, zones, 24)
        naive = np.stack([mat[:, i - SEASON_H:i - SEASON_H + HORIZON_H] for i in idx])

        for size in MODELS:
            model_id = forecasting.MODEL_SIZES[size]
            t0 = time.perf_counter()
            forecaster, load_s = forecasting.load_forecaster(model_id, local_files_only=False)
            with tracing.observe(f"timestral.benchmark.{size}", as_type="tool", metadata={
                    "model": model_id, "batch": len(origins), "variates": len(zones),
                    "context_steps": CONTEXT_H, "horizon": HORIZON_H}) as obs:
                fc = forecasting.forecast(forecaster, ctx, prediction_length=HORIZON_H, model_id=model_id).clipped(0.0)
                obs.update(output={"seconds": fc.seconds, "shape": list(fc.values.shape)})
            q10, q50, q90 = (fc.quantile(l) for l in (0.1, 0.5, 0.9))        # (origins, zones, 24)
            m = _metrics(actual, q10, q50, q90)
            m.update(load_s=load_s, infer_s=fc.seconds, total_s=round(time.perf_counter() - t0, 1))
            m["per_day"] = [_metrics(actual[d], q10[d], q50[d], q90[d]) for d in range(DAYS)]
            m["per_zone"] = [_metrics(actual[:, z], q10[:, z], q50[:, z], q90[:, z]) for z in range(len(zones))]
            results[size] = m
            rows = [(run_id, trace_id, model_id, zones[z], origins[d], origins[d] + timedelta(hours=h), h,
                     float(actual[d, z, h]), float(q10[d, z, h]), float(q50[d, z, h]), float(q90[d, z, h]),
                     float(naive[d, z, h]))
                    for d in range(DAYS) for z in range(len(zones)) for h in range(HORIZON_H)]
            client.insert("model_benchmark", rows, column_names=[
                "run_id", "trace_id", "model", "zone_id", "as_of", "ts", "step", "actual", "q10", "q50", "q90", "naive"])
            for k in ("wape", "q90_coverage", "pinball_q50", "pinball_q90"):
                tracing.score(trace_id, f"{k}_{size}", round(m[k], 4), comment=f"{model_id}, {actual.size} zone-hours")
            tracing.score(trace_id, f"infer_seconds_{size}", fc.seconds)

        nerr = np.abs(actual - naive)
        results["naive"] = {"wape": float(nerr.sum() / actual.sum()), "mae": float(nerr.mean()),
                            "per_day": [{"wape": float(np.abs(actual[d] - naive[d]).sum() / actual[d].sum())} for d in range(DAYS)],
                            "per_zone": [{"wape": float(np.abs(actual[:, z] - naive[:, z]).sum() / actual[:, z].sum())} for z in range(len(zones))]}
        tracing.score(trace_id, "wape_seasonal_naive", round(results["naive"]["wape"], 4))
        root.update(output={k: {kk: v for kk, v in r.items() if not kk.startswith("per_")} for k, r in results.items()})
    tracing.flush()
    client.close()
    report(results, zones, names, origins, run_id, trace_id, actual.size)


def report(r, zones, names, origins, run_id, trace_id, points) -> None:
    p = lambda x: f"{x:.1%}"
    n = r["naive"]["wape"]
    lines = [
        "# Timestral benchmark: 28M vs 209M vs seasonal naive", "",
        f"Generated by `python -m drivestral.benchmark` on {datetime.now():%Y-%m-%d %H:%M} · run `{run_id}` · "
        f"Langfuse trace `{trace_id}` · rows in ClickHouse `model_benchmark`.", "",
        f"Protocol (same as `docs/backtest.md`): {len(zones)} densest zones, {len(origins)} daily origins "
        f"({origins[0]:%Y-%m-%d} → {origins[-1]:%Y-%m-%d}), {CONTEXT_H} h context, {HORIZON_H} h horizon, multivariate, "
        f"{points:,} scored zone-hours. Quantiles clipped at 0. CPU inference, all origins in one batch per model.", "",
        "## Pooled", "",
        "| model | WAPE | skill vs naive | MAE | Q90 coverage | Q10–Q90 coverage | pinball Q50 | pinball Q90 | bias | inference |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for size in MODELS:
        m = r[size]
        lines.append(f"| Timestral-{size} | {p(m['wape'])} | {p(1 - m['wape'] / n)} | {m['mae']:.2f} | {p(m['q90_coverage'])} | "
                     f"{p(m['band_coverage'])} | {m['pinball_q50']:.3f} | {m['pinball_q90']:.3f} | {m['bias']:+.2%} | {m['infer_s']:.1f} s |")
    lines.append(f"| seasonal naive (168 h) | {p(n)} | – | {r['naive']['mae']:.2f} | – | – | – | – | – | – |")
    lines += ["", "## Per day (WAPE)", "", "| day | 28M | 209M | naive | Q90 cov. 28M | Q90 cov. 209M | best |", "|---|---|---|---|---|---|---|"]
    for d, o in enumerate(origins):
        a, b, c = r["28M"]["per_day"][d]["wape"], r["209M"]["per_day"][d]["wape"], r["naive"]["per_day"][d]["wape"]
        best = min((a, "28M"), (b, "209M"), (c, "naive"))[1]
        lines.append(f"| {o:%a %m-%d} | {p(a)} | {p(b)} | {p(c)} | {p(r['28M']['per_day'][d]['q90_coverage'])} | "
                     f"{p(r['209M']['per_day'][d]['q90_coverage'])} | {best} |")
    lines += ["", "## Per zone (WAPE)", "", "| zone | 28M | 209M | naive |", "|---|---|---|---|"]
    for z, zid in enumerate(zones):
        lines.append(f"| {names.get(zid, zid)} | {p(r['28M']['per_zone'][z]['wape'])} | {p(r['209M']['per_zone'][z]['wape'])} | {p(r['naive']['per_zone'][z]['wape'])} |")
    (REPO_ROOT / "docs" / "benchmark.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:14]))


if __name__ == "__main__":
    main()
