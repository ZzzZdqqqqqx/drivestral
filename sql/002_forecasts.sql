-- Forecast and backtest tables (phase 2).
-- Every Timestral call lands in `forecasts`; every scored holdout point lands in
-- `backtest_results`; the per-zone aggregates land in `backtest_scores`.
--
-- `run_label` separates the demo run ('demo') from the rolling backtest
-- ('backtest'), so a re-run can replace one label without touching the other.

CREATE TABLE IF NOT EXISTS forecasts
(
    run_label   LowCardinality(String),
    model       LowCardinality(String),
    spec_hash   String,
    as_of       DateTime('UTC'),
    zone_id     LowCardinality(String),
    zone_name   LowCardinality(String),
    borough     LowCardinality(String),
    ts          DateTime('UTC'),
    step        UInt16,
    q10         Float32,
    q50         Float32,
    q90         Float32,
    quantiles   Array(Float32),
    created_at  DateTime('UTC') DEFAULT now('UTC')
)
ENGINE = MergeTree
ORDER BY (run_label, as_of, zone_id, ts);

CREATE TABLE IF NOT EXISTS backtest_results
(
    run_label   LowCardinality(String),
    model       LowCardinality(String),
    baseline    LowCardinality(String),
    zone_id     LowCardinality(String),
    as_of       DateTime('UTC'),
    ts          DateTime('UTC'),
    step        UInt16,
    actual      UInt32,
    pred_q50    Float32,
    pred_q10    Float32,
    pred_q90    Float32,
    naive       Float32,
    created_at  DateTime('UTC') DEFAULT now('UTC')
)
ENGINE = MergeTree
ORDER BY (zone_id, as_of, ts);

CREATE TABLE IF NOT EXISTS backtest_scores
(
    run_label     LowCardinality(String),
    model         LowCardinality(String),
    baseline      LowCardinality(String),
    zone_id       LowCardinality(String),
    zone_name     LowCardinality(String),
    borough       LowCardinality(String),
    points        UInt32,
    mae           Float32,
    wape          Float32,
    q90_coverage  Float32,
    naive_mae     Float32,
    naive_wape    Float32,
    skill_wape    Float32,
    created_at    DateTime('UTC') DEFAULT now('UTC')
)
ENGINE = MergeTree
ORDER BY (zone_id);
