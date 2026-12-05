"""Read helpers that the notebook and the future Data Agent share.

All aggregation happens inside ClickHouse: Python only receives the (small) result.
"""

from __future__ import annotations

from datetime import datetime, timezone

import polars as pl
from clickhouse_connect.driver.client import Client

from drivestral.ingest import DEMAND_TABLE


def zone_series(
    client: Client,
    zone_id: str,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
) -> pl.DataFrame:
    """Full hourly history for one zone, oldest first."""
    where = ["zone_id = {zone_id:String}"]
    params: dict[str, object] = {"zone_id": zone_id}
    if start is not None:
        where.append("ts >= {start:DateTime}")
        params["start"] = _utc(start)
    if end is not None:
        where.append("ts < {end:DateTime}")
        params["end"] = _utc(end)

    return _query(
        client,
        f"SELECT ts, pickups FROM {DEMAND_TABLE} "
        f"WHERE {' AND '.join(where)} ORDER BY ts",
        params,
    )


def top_zones(
    client: Client,
    start: datetime,
    end: datetime,
    *,
    limit: int = 10,
    borough: str | None = None,
) -> pl.DataFrame:
    """Zones ranked by total pickups over [start, end)."""
    extra = ""
    params: dict[str, object] = {"start": _utc(start), "end": _utc(end)}
    if borough:
        extra = " AND borough = {borough:String}"
        params["borough"] = borough

    return _query(
        client,
        f"""
        SELECT
            zone_id,
            any(zone_name) AS zone_name,
            any(borough)  AS borough,
            sum(pickups)  AS total_pickups,
            round(avg(pickups), 2) AS mean_per_hour
        FROM {DEMAND_TABLE}
        WHERE ts >= {{start:DateTime}} AND ts < {{end:DateTime}}{extra}
        GROUP BY zone_id
        ORDER BY total_pickups DESC
        LIMIT {int(limit)}
        """,
        params,
    )


def borough_hourly(client: Client, start: datetime, end: datetime) -> pl.DataFrame:
    """Borough-level hourly demand, read from the SQL view."""
    return _query(
        client,
        """
        SELECT ts, borough, pickups
        FROM borough_hourly_demand
        WHERE ts >= {start:DateTime} AND ts < {end:DateTime}
        ORDER BY borough, ts
        """,
        {"start": _utc(start), "end": _utc(end)},
    )


def context_window(
    client: Client,
    zone_id: str,
    *,
    end: datetime,
    steps: int = 504,
) -> pl.Series:
    """The last `steps` hourly values strictly before `end`, oldest first.

    This is the exact array shape Timestral expects for one univariate series
    (24 * 21 = 504 hours = 3 weeks of context in our demo).
    """
    rows = client.query(
        f"""
        SELECT pickups
        FROM {DEMAND_TABLE}
        WHERE zone_id = {{zone_id:String}} AND ts < {{end:DateTime}}
        ORDER BY ts DESC
        LIMIT {int(steps)}
        """,
        {"zone_id": zone_id, "end": _utc(end)},
    ).result_rows

    values = [int(r[0]) for r in reversed(rows)]
    return pl.Series("pickups", values, dtype=pl.Float32)


def _query(client: Client, sql: str, parameters: dict[str, object]) -> pl.DataFrame:
    result = client.query(sql, parameters=parameters)
    if not result.result_rows:
        return pl.DataFrame({name: [] for name in result.column_names})
    return pl.DataFrame(
        result.result_rows, schema=result.column_names, orient="row", strict=False
    )


def _utc(value: datetime) -> datetime:
    """ClickHouse DateTime parameters are compared as instants; normalise to UTC."""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
