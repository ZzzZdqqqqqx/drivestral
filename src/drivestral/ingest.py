"""Schema management and bulk loading into ClickHouse."""

from __future__ import annotations

from pathlib import Path
from time import perf_counter

import polars as pl
from clickhouse_connect.driver.client import Client

from drivestral import ch
from drivestral.config import REPO_ROOT
from drivestral.transform import DEMAND_COLUMNS, LOOKUP_COLUMNS

DEFAULT_DDL = REPO_ROOT / "sql" / "001_schema.sql"
DEMAND_TABLE = "hourly_zone_demand"
LOOKUP_TABLE = "zone_lookup"


def ensure_schema(client: Client, ddl_path: Path | str = DEFAULT_DDL) -> list[str]:
    """Apply the DDL script. Statements are split on ';' after stripping comments."""
    script = Path(ddl_path).read_text(encoding="utf-8")
    statements = split_statements(script)
    for statement in statements:
        client.command(statement)
    return statements


def split_statements(script: str) -> list[str]:
    lines = []
    for line in script.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        lines.append(line)
    raw = "\n".join(lines)
    return [part.strip() for part in raw.split(";") if part.strip()]


def load_lookup(client: Client, lookup: pl.DataFrame) -> int:
    rows = lookup.select(LOOKUP_COLUMNS).rows()
    return ch.insert_rows(client, LOOKUP_TABLE, LOOKUP_COLUMNS, rows)


def load_demand(
    client: Client,
    demand: pl.DataFrame,
    *,
    chunk_rows: int = 100_000,
    show_progress: bool = True,
) -> int:
    """Insert demand in row chunks, sending UTC-aware datetimes.

    Chunking keeps each native insert block reasonable (~100k rows) and gives the
    notebook a visible progress bar instead of a 40-second freeze.
    """
    total = 0
    starts = range(0, demand.height, chunk_rows)
    iterator = _progress(starts) if show_progress else starts
    for start in iterator:
        chunk = demand.slice(start, chunk_rows).with_columns(
            pl.col("ts").dt.replace_time_zone("UTC")
        )
        total += ch.insert_rows(
            client,
            DEMAND_TABLE,
            DEMAND_COLUMNS,
            chunk.select(DEMAND_COLUMNS).rows(),
        )
    return total


def reload_all(
    client: Client,
    demand: pl.DataFrame,
    lookup: pl.DataFrame,
    *,
    ddl_path: Path | str = DEFAULT_DDL,
    show_progress: bool = True,
) -> dict[str, object]:
    """Idempotent full reload: schema, truncate, lookup, demand."""
    started = perf_counter()
    ensure_schema(client, ddl_path)
    ch.truncate(client, DEMAND_TABLE)
    ch.truncate(client, LOOKUP_TABLE)
    lookup_rows = load_lookup(client, lookup)
    demand_rows = load_demand(client, demand, show_progress=show_progress)
    return {
        "demand_rows": demand_rows,
        "lookup_rows": lookup_rows,
        "seconds": round(perf_counter() - started, 2),
    }


def _progress(starts: range):
    """Wrap the chunk iterator in a rich progress bar when rich is installed."""
    try:
        from rich.progress import track

        return track(starts, description="inserting demand", total=len(starts))
    except Exception:  # noqa: BLE001 - rich is optional
        return starts
