-- Orchestration tables (phase 3: multi-agent missions).
-- Applied at API startup by drivestral.services.store.ensure_orchestration_schema().
-- Every row carries the Langfuse trace_id so a decision links back to its trace.

CREATE TABLE IF NOT EXISTS missions
(
    mission_id   String,
    trace_id     String,
    question     String,
    as_of        DateTime('UTC'),           -- injected by code, never by the LLM
    status       LowCardinality(String),    -- running | completed | escalated | stopped | failed
    spec         String,                    -- JSON ForecastSpec chosen by the orchestrator
    summary      String,
    cost_usd     Float64,
    latency_s    Float64,
    created_at   DateTime64(3, 'UTC') DEFAULT now64(3, 'UTC'),
    updated_at   DateTime64(3, 'UTC') DEFAULT now64(3, 'UTC')
)
ENGINE = ReplacingMergeTree(updated_at)
ORDER BY mission_id;

-- One row per agent step (CLAUDE.md: agent_runs).
CREATE TABLE IF NOT EXISTS agent_runs
(
    mission_id   String,
    trace_id     String,
    step         UInt16,
    agent        LowCardinality(String),
    status       LowCardinality(String),    -- completed | warning | stopped | failed
    summary      String,
    input        String,                    -- JSON
    output       String,                    -- JSON
    sql          Array(String),             -- every SQL string the step ran
    rows_read    UInt64,
    latency_s    Float64,
    cost_usd     Float64,
    created_at   DateTime64(3, 'UTC') DEFAULT now64(3, 'UTC')
)
ENGINE = MergeTree
ORDER BY (mission_id, step);

CREATE TABLE IF NOT EXISTS agent_evaluations
(
    mission_id   String,
    trace_id     String,
    name         LowCardinality(String),
    value        Float64,
    comment      String,
    created_at   DateTime64(3, 'UTC') DEFAULT now64(3, 'UTC')
)
ENGINE = MergeTree
ORDER BY (mission_id, name);

-- Approval-gated proposals. Nothing is dispatched for real (sandbox).
CREATE TABLE IF NOT EXISTS proposed_actions
(
    action_id    String,
    mission_id   String,
    trace_id     String,
    zone_id      LowCardinality(String),
    zone_name    String,
    vehicles     UInt32,
    window_start DateTime('UTC'),
    window_end   DateTime('UTC'),
    q50          Float32,
    q90          Float32,
    basis        LowCardinality(String),    -- q50 | q90
    rationale    String,
    status       LowCardinality(String),    -- pending_approval | approved | rejected
    decided_by   String,
    created_at   DateTime64(3, 'UTC') DEFAULT now64(3, 'UTC'),
    updated_at   DateTime64(3, 'UTC') DEFAULT now64(3, 'UTC')
)
ENGINE = ReplacingMergeTree(updated_at)
ORDER BY action_id;

-- Missions write their forecasts into the existing `forecasts` table
-- (run_label = 'mission'); this links each row to its trace.
ALTER TABLE forecasts ADD COLUMN IF NOT EXISTS trace_id String DEFAULT '';
