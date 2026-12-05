-- Forecasts and backtest results (Phase 3 + 4).
-- Applied by drivestral.ingest.ensure_schema(client, "sql/002_forecast.sql").

-- One row per (forecast run, zone, future hour). Every Timestral call lands here,
-- with the spec that produced it, so forecasts are reusable by spec_hash.
CREATE TABLE IF NOT EXISTS forecasts
(
    forecast_id    String,
    trace_id       String DEFAULT '',
    spec_hash      String,
    spec           String,                       -- JSON ForecastSpec
    created_at     DateTime('UTC') DEFAULT now('UTC'),
    model          LowCardinality(String),       -- e.g. Timestral-28M
    multivariate   Bool,
    context_window UInt32,                       -- hours of history fed to the model
    horizon        UInt16,                       -- hours forecast
    as_of          DateTime('UTC'),              -- context is strictly ts < as_of
    runtime_s      Float32,                      -- model wall time for the whole run
    zone_id        LowCardinality(String),
    ts             DateTime('UTC'),
    q10            Float32,
    q50            Float32,
    q90            Float32,
    quantiles      Array(Float32)                -- all 21 native levels (0.01 .. 0.99)
)
ENGINE = MergeTree
ORDER BY (spec_hash, forecast_id, zone_id, ts);

-- One row per (backtest run, window, variant, zone). Counts are stored (not only
-- ratios) so any roll-up stays exact: WAPE = sum(sum_abs_err) / sum(sum_actual).
CREATE TABLE IF NOT EXISTS backtest_results
(
    run_id        String,
    created_at    DateTime('UTC') DEFAULT now('UTC'),
    window_start  DateTime('UTC'),               -- = as_of of the forecast
    variant       LowCardinality(String),        -- e.g. Timestral-28M/mv/ctx504, seasonal_naive
    forecast_id   String DEFAULT '',
    zone_id       LowCardinality(String),
    n             UInt32,
    sum_pred      Float64,
    sum_actual    Float64,
    sum_abs_err   Float64,
    q90_hits      Nullable(UInt32),              -- actual <= q90 (NULL for point baselines)
    band_hits     Nullable(UInt32),              -- q10 <= actual <= q90
    mae           Float64 DEFAULT sum_abs_err / n,
    wape          Float64 DEFAULT if(sum_actual > 0, sum_abs_err / sum_actual, nan),
    q90_coverage  Nullable(Float64) DEFAULT q90_hits / n
)
ENGINE = MergeTree
ORDER BY (run_id, variant, window_start, zone_id);
