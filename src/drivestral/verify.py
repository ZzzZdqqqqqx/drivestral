"""Verify that what is in ClickHouse is exactly what the dataset promised."""

from __future__ import annotations

from typing import Any

import polars as pl
from clickhouse_connect.driver.client import Client

from drivestral.checks import CheckResult, check, check_between, check_min
from drivestral.ingest import DEMAND_TABLE, LOOKUP_TABLE
from drivestral.profile import (
    SPEC_END,
    SPEC_POINTS_PER_ZONE,
    SPEC_ROWS,
    SPEC_START,
    SPEC_TOTAL_PICKUPS_HIGH,
    SPEC_TOTAL_PICKUPS_LOW,
    ExpectedStats,
    expected_stats,
)


def run_checks(client: Client, expected: ExpectedStats | None = None) -> list[CheckResult]:
    """Compare the live tables against the independent dataset spec."""
    exp = expected or expected_stats()

    rows = _scalar(client, f"SELECT count() FROM {DEMAND_TABLE}")
    zones = _scalar(client, f"SELECT uniqExact(zone_id) FROM {DEMAND_TABLE}")
    per_zone = client.query(
        f"SELECT min(c), max(c) FROM ("
        f"  SELECT zone_id, count() AS c FROM {DEMAND_TABLE} GROUP BY zone_id"
        f")"
    ).result_rows[0]
    duplicates = _scalar(
        client,
        f"SELECT count() FROM ("
        f"  SELECT zone_id, ts FROM {DEMAND_TABLE}"
        f"  GROUP BY zone_id, ts HAVING count() > 1"
        f")",
    )
    total_pickups, min_ts, max_ts = client.query(
        f"SELECT sum(pickups), toString(min(ts)), toString(max(ts)) FROM {DEMAND_TABLE}"
    ).result_rows[0]
    lookup_rows = _scalar(client, f"SELECT count() FROM {LOOKUP_TABLE}")
    missing_names = _scalar(
        client, f"SELECT count() FROM {DEMAND_TABLE} WHERE borough = '' OR zone_name = ''"
    )
    orphans = _scalar(
        client,
        f"SELECT count() FROM {DEMAND_TABLE} AS d "
        f"LEFT ANTI JOIN {LOOKUP_TABLE} AS l ON d.location_id = l.location_id",
    )

    return [
        check("table rows", f"{exp.rows:,}", f"{int(rows):,}"),
        check("distinct zones", exp.zones, int(zones)),
        check(
            "points per zone (min/max)",
            f"{exp.points_per_zone:,} / {exp.points_per_zone:,}",
            f"{int(per_zone[0]):,} / {int(per_zone[1]):,}",
        ),
        check("duplicate (zone, timestamp)", 0, int(duplicates)),
        check_between(
            "total pickups",
            SPEC_TOTAL_PICKUPS_LOW,
            SPEC_TOTAL_PICKUPS_HIGH,
            float(total_pickups),
        ),
        check("first timestamp", exp.start, str(min_ts)),
        check("last timestamp", exp.end, str(max_ts)),
        check_min("lookup rows", 262, float(lookup_rows)),
        check("rows without a zone name", 0, int(missing_names)),
        check("rows with no lookup match", 0, int(orphans)),
    ]


def summary(client: Client) -> pl.DataFrame:
    """One-row overview, handy in the notebook and later in the API health check."""
    row = client.query(
        f"SELECT count() AS rows, uniqExact(zone_id) AS zones, "
        f"uniqExact(borough) AS boroughs, sum(pickups) AS pickups, "
        f"toString(min(ts)) AS first_hour, toString(max(ts)) AS last_hour "
        f"FROM {DEMAND_TABLE}"
    ).result_rows[0]
    return pl.DataFrame(
        [row],
        schema=["rows", "zones", "boroughs", "pickups", "first_hour", "last_hour"],
        orient="row",
    )


def _scalar(client: Client, sql: str, parameters: dict[str, Any] | None = None) -> Any:
    return client.query(sql, parameters=parameters or {}).result_rows[0][0]


__all__ = ["run_checks", "summary", "SPEC_ROWS", "SPEC_START", "SPEC_END", "SPEC_POINTS_PER_ZONE"]
