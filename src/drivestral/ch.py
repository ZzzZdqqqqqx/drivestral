"""Thin, reusable ClickHouse layer.

The notebook and the future FastAPI app both go through this module so that
connection handling, query parameters and DataFrame conversion live in one place.
"""

from __future__ import annotations

from typing import Any, Iterable, Sequence

import clickhouse_connect
import polars as pl
from clickhouse_connect.driver.client import Client

from drivestral.config import CHSettings


def get_client(settings: CHSettings, database: str | None = None) -> Client:
    """Open a client, optionally connected to a database other than settings.database."""
    return clickhouse_connect.get_client(
        host=settings.host,
        port=settings.port,
        username=settings.user,
        password=settings.password,
        database=database or settings.database,
        secure=settings.secure,
        connect_timeout=15,
        send_receive_timeout=300,
    )


def bootstrap(settings: CHSettings) -> Client:
    """Create the application database if needed and return a client on it."""
    admin = get_client(settings, database="default")
    try:
        admin.command(f"CREATE DATABASE IF NOT EXISTS {_ident(settings.database)}")
    except Exception as exc:  # noqa: BLE001 - re-raise with an actionable hint
        raise RuntimeError(
            f"Could not create database {settings.database!r}. If this user is not "
            "allowed to create databases, point CLICKHOUSE_DATABASE at an existing "
            f"one. ClickHouse said: {exc}"
        ) from exc
    finally:
        admin.close()
    return get_client(settings)


def query_df(client: Client, sql: str, parameters: dict[str, Any] | None = None) -> pl.DataFrame:
    """Run a SELECT and return a polars DataFrame (row-oriented, type-inferred)."""
    result = client.query(sql, parameters=parameters or {})
    if not result.result_rows:
        return pl.DataFrame({name: [] for name in result.column_names})
    return pl.DataFrame(
        result.result_rows,
        schema=result.column_names,
        orient="row",
        strict=False,
    )


def execute(client: Client, sql: str, parameters: dict[str, Any] | None = None) -> None:
    client.command(sql, parameters=parameters or {})


def insert_rows(
    client: Client,
    table: str,
    columns: Sequence[str],
    rows: Iterable[Sequence[Any]],
) -> int:
    """Insert row-oriented tuples. Returns the number of rows sent."""
    materialized = list(rows)
    if not materialized:
        return 0
    client.insert(_ident(table), materialized, column_names=list(columns))
    return len(materialized)


def truncate(client: Client, table: str) -> None:
    client.command(f"TRUNCATE TABLE IF EXISTS {_ident(table)}")


def _ident(name: str) -> str:
    """Allow only plain identifiers, since ClickHouse cannot parameterise DDL."""
    if not name.replace("_", "").isalnum():
        raise ValueError(f"Unsafe identifier: {name!r}")
    return f"`{name}`"
