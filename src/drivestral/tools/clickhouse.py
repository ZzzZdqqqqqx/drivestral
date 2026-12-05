"""Guarded, traced ClickHouse access for agents.

Guardrails enforced here, in code (an LLM is never the security boundary):
- read queries only (SELECT/WITH), on an allowlist of tables;
- server-side `max_execution_time` and `max_result_rows`;
- `as_of` is a required argument of every history read and is bound as a query
  parameter: nothing at or after `as_of` can reach an agent before it decides;
- every SQL string + row count is recorded on the step (-> agent_runs) and as a
  Langfuse `tool` observation.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import polars as pl
from clickhouse_connect.driver.client import Client

from drivestral.ch import get_client
from drivestral.config import load_settings
from drivestral.tools import tracing

DEMAND = "hourly_zone_demand"
ALLOWED_TABLES = {
    "hourly_zone_demand", "zone_lookup", "borough_hourly_demand",
    "forecasts", "backtest_results", "backtest_scores",
}
READ_SETTINGS = {"max_execution_time": 30, "max_result_rows": 200_000, "readonly": 2,
                 "prefer_column_name_to_alias": 1}
DATA_START = datetime(2015, 1, 1, tzinfo=timezone.utc)
DATA_END = datetime(2015, 7, 1, tzinfo=timezone.utc)


class GuardrailError(ValueError):
    pass


@dataclass
class StepLog:
    """SQL evidence collected during one agent step."""

    sql: list[str] = field(default_factory=list)
    rows_read: int = 0


def new_client() -> Client:
    """One client per mission thread (clickhouse-connect sessions are not thread-safe)."""
    return get_client(load_settings())


def _check_sql(sql: str) -> None:
    head = sql.lstrip().split(None, 1)[0].upper()
    if head not in {"SELECT", "WITH"}:
        raise GuardrailError(f"only SELECT/WITH allowed, got {head}")
    for table in re.findall(r"\b(?:FROM|JOIN)\s+`?([A-Za-z_][\w]*)`?", sql, flags=re.I):
        if table.lower() not in ALLOWED_TABLES:
            raise GuardrailError(f"table {table!r} is not allowlisted")


def read(client: Client, step: StepLog, name: str, sql: str,
         params: dict[str, Any] | None = None) -> pl.DataFrame:
    """Run one guarded SELECT, trace it, record it on the step."""
    _check_sql(sql)
    sql = " ".join(sql.split())
    with tracing.observe(f"sql.{name}", as_type="tool", input={"sql": sql, "params": {
            k: str(v) for k, v in (params or {}).items()}}) as obs:
        started = time.perf_counter()
        result = client.query(sql, parameters=params or {}, settings=READ_SETTINGS)
        rows = result.result_rows
        frame = (pl.DataFrame(rows, schema=result.column_names, orient="row", strict=False)
                 if rows else pl.DataFrame({c: [] for c in result.column_names}))
        obs.update(output={"rows": len(rows), "seconds": round(time.perf_counter() - started, 3)})
    step.sql.append(sql)
    step.rows_read += len(rows)
    return frame


def utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# Data Agent tools (all bounded by as_of)


def boroughs(client: Client, step: StepLog) -> list[str]:
    df = read(client, step, "boroughs",
              f"SELECT DISTINCT borough FROM {DEMAND} WHERE borough NOT IN ('Unknown','N/A') "
              "ORDER BY borough LIMIT 20")
    return df["borough"].to_list()


def candidate_zones(client: Client, step: StepLog, *, as_of: datetime, context_h: int,
                    borough: str | None, zone_names: list[str] | None, limit: int,
                    min_mean_per_h: float) -> pl.DataFrame:
    """Densest zones over the context window, optionally restricted by borough / names."""
    where, params = [], {"start": utc(as_of) - timedelta(hours=context_h), "as_of": utc(as_of),
                         "min_mean": float(min_mean_per_h)}
    if borough:
        where.append("borough = {borough:String}")
        params["borough"] = borough
    if zone_names:
        where.append("(" + " OR ".join(
            f"positionCaseInsensitive(zone_name, {{n{i}:String}}) > 0"
            for i in range(len(zone_names))) + ")")
        params.update({f"n{i}": n for i, n in enumerate(zone_names)})
    extra = (" AND " + " AND ".join(where)) if where else ""
    return read(client, step, "candidate_zones", f"""
        SELECT zone_id, any(zone_name) AS zone_name, any(borough) AS borough,
               count() AS hours, sum(pickups) AS total_pickups,
               round(avg(pickups), 2) AS mean_per_hour, max(pickups) AS peak_hour,
               round(avg(pickups = 0), 4) AS zero_share
        FROM {DEMAND}
        WHERE ts >= {{start:DateTime('UTC')}} AND ts < {{as_of:DateTime('UTC')}}
          AND borough NOT IN ('Unknown', 'N/A'){extra}
        GROUP BY zone_id
        HAVING mean_per_hour >= {{min_mean:Float64}}
        ORDER BY total_pickups DESC
        LIMIT {int(limit)}
    """, params)


def context_matrix(client: Client, step: StepLog, *, zone_ids: list[str], as_of: datetime,
                   context_h: int) -> np.ndarray:
    """(zones, context_h) float32 matrix, strictly ts < as_of. NaN marks a missing hour."""
    start = utc(as_of) - timedelta(hours=context_h)
    df = read(client, step, "context_matrix", f"""
        SELECT zone_id, toUInt32(dateDiff('hour', {{start:DateTime('UTC')}}, ts)) AS i,
               toFloat32(pickups) AS y
        FROM {DEMAND}
        WHERE zone_id IN {{zones:Array(String)}}
          AND ts >= {{start:DateTime('UTC')}} AND ts < {{as_of:DateTime('UTC')}}
    """, {"zones": zone_ids, "start": start, "as_of": utc(as_of)})
    matrix = np.full((len(zone_ids), context_h), np.nan, dtype=np.float32)
    pos = {z: k for k, z in enumerate(zone_ids)}
    if df.height:
        rows = np.array([pos[z] for z in df["zone_id"].to_list()])
        matrix[rows, df["i"].to_numpy().astype(np.int64)] = df["y"].to_numpy()
    return matrix


def last_week_same_hours(client: Client, step: StepLog, *, zone_ids: list[str],
                         as_of: datetime, horizon_h: int) -> pl.DataFrame:
    """Seasonal-naive reference (same hour last week). horizon <= 168 ⇒ all reads < as_of."""
    if horizon_h > 168:
        raise GuardrailError("horizon > 168 h would read the future")
    return read(client, step, "last_week_same_hours", f"""
        SELECT zone_id, ts + INTERVAL 168 HOUR AS ts, toFloat32(pickups) AS naive
        FROM {DEMAND}
        WHERE zone_id IN {{zones:Array(String)}}
          AND ts >= {{s:DateTime('UTC')}} AND ts < {{e:DateTime('UTC')}}
        ORDER BY zone_id, ts
    """, {"zones": zone_ids, "s": utc(as_of) - timedelta(hours=168),
          "e": utc(as_of) - timedelta(hours=168 - horizon_h)})


def citywide(client: Client, step: StepLog, *, as_of: datetime) -> dict:
    """City-level context, bounded by as_of: last 24 h, same 24 h last week (= tomorrow's
    seasonal-naive), and the same weekday a week before, by borough."""
    a = utc(as_of)
    df = read(client, step, "citywide", f"""
        SELECT borough,
               sumIf(pickups, ts >= {{d1:DateTime('UTC')}})                                  AS last_24h,
               sumIf(pickups, ts >= {{w0:DateTime('UTC')}} AND ts < {{w1:DateTime('UTC')}})   AS same_day_last_week,
               sumIf(pickups, ts >= {{p0:DateTime('UTC')}} AND ts < {{p1:DateTime('UTC')}})   AS day_before_last_week
        FROM {DEMAND}
        WHERE ts >= {{p0:DateTime('UTC')}} AND ts < {{as_of:DateTime('UTC')}}
          AND borough NOT IN ('Unknown', 'N/A')
        GROUP BY borough ORDER BY same_day_last_week DESC
    """, {"as_of": a, "d1": a - timedelta(hours=24), "w0": a - timedelta(hours=168),
          "w1": a - timedelta(hours=144), "p0": a - timedelta(hours=192), "p1": a - timedelta(hours=168)})
    rows = df.to_dicts()
    tot = lambda k: float(sum(r[k] for r in rows))
    return {"last_24h": tot("last_24h"), "same_day_last_week": tot("same_day_last_week"),
            "day_before_last_week": tot("day_before_last_week"), "by_borough": rows}


def past_accuracy(client: Client, step: StepLog, *, zone_ids: list[str],
                  as_of: datetime) -> pl.DataFrame:
    """Backtest track record for these zones, only on hours already observed (ts < as_of)."""
    return read(client, step, "past_accuracy", """
        SELECT zone_id, count() AS points,
               round(sum(abs(actual - pred_q50)) / greatest(sum(actual), 1), 4) AS wape,
               round(sum(abs(toFloat64(actual) - naive)) / greatest(sum(actual), 1), 4) AS naive_wape,
               round(avg(actual <= pred_q90), 4) AS q90_coverage
        FROM backtest_results
        WHERE zone_id IN {zones:Array(String)} AND ts < {as_of:DateTime('UTC')}
        GROUP BY zone_id
    """, {"zones": zone_ids, "as_of": utc(as_of)})
