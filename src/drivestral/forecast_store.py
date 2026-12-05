"""Persistence for `forecasts`, `backtest_results` and `backtest_scores`.

The table shapes live in `sql/002_forecasts.sql`; this module only applies the
DDL, replaces a run idempotently and inserts frames with the exact column order.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
from clickhouse_connect.driver.client import Client

from drivestral import ch
from drivestral.config import REPO_ROOT

DEFAULT_DDL = REPO_ROOT / "sql" / "002_forecasts.sql"

FORECAST_TABLE = "forecasts"
RESULTS_TABLE = "backtest_results"
SCORES_TABLE = "backtest_scores"

FORECAST_COLUMNS = [
    "run_label",
    "model",
    "spec_hash",
    "as_of",
    "zone_id",
    "zone_name",
    "borough",
    "ts",
    "step",
    "q10",
    "q50",
    "q90",
    "quantiles",
]
RESULT_COLUMNS = [
    "run_label",
    "model",
    "baseline",
    "zone_id",
    "as_of",
    "ts",
    "step",
    "actual",
    "pred_q50",
    "pred_q10",
    "pred_q90",
    "naive",
]
SCORE_COLUMNS = [
    "run_label",
    "model",
    "baseline",
    "zone_id",
    "zone_name",
    "borough",
    "points",
    "mae",
    "wape",
    "q90_coverage",
    "naive_mae",
    "naive_wape",
    "skill_wape",
]

TABLES = {
    FORECAST_TABLE: FORECAST_COLUMNS,
    RESULTS_TABLE: RESULT_COLUMNS,
    SCORES_TABLE: SCORE_COLUMNS,
}


def ensure_schema(client: Client, ddl_path: Path | str = DEFAULT_DDL) -> list[str]:
    """Apply `sql/002_forecasts.sql` (idempotent: every statement is IF NOT EXISTS)."""
    from drivestral.ingest import split_statements

    statements = split_statements(Path(ddl_path).read_text(encoding="utf-8"))
    for statement in statements:
        client.command(statement)
    return statements


def reset_tables(
    client: Client,
    *,
    tables: tuple[str, ...] = (FORECAST_TABLE, RESULTS_TABLE, SCORES_TABLE),
) -> None:
    """Empty the derived forecast tables before a full rewrite.

    TRUNCATE, not `DELETE FROM ... WHERE run_label = ...`. On ClickHouse Cloud
    (SharedMergeTree) the lightweight-delete mutation kept applying to parts
    written *after* it, so "delete then insert" silently produced zero visible
    rows even with `mutations_sync=2` (reproduced twice on 2026-12-05).
    TRUNCATE is synchronous, and all three tables are derived artifacts that
    notebook 02 rebuilds in full — there is nothing to preserve.
    """
    for table in tables:
        _guard(table)
        client.command(f"TRUNCATE TABLE `{table}`")


def write_frame(client: Client, table: str, frame: pl.DataFrame) -> int:
    """Insert a frame using the table's fixed column order. Returns rows sent."""
    columns = _guard(table)
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise ValueError(f"{table} is missing columns {missing}")
    return ch.insert_rows(client, table, columns, frame.select(columns).rows())


def _guard(table: str) -> list[str]:
    if table not in TABLES:
        raise ValueError(f"unknown table {table!r}; expected one of {sorted(TABLES)}")
    return TABLES[table]
