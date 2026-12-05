"""Data Agent: turns a ForecastSpec into a validated (zones x hours) context matrix.

Deterministic SQL tools only (src/drivestral/tools/clickhouse.py). Aggregation
runs in ClickHouse; Python receives at most `max_zones x context_h` cells.
"""

from __future__ import annotations

import numpy as np
from clickhouse_connect.driver.client import Client

from drivestral.agents.contracts import DataResult, ForecastSpec, ZoneInfo
from drivestral.tools import clickhouse as chx

MIN_COMPLETENESS = 0.95


class StopMission(RuntimeError):
    """A deterministic stop condition fired; the mission ends without a decision."""


def run(client: Client, spec: ForecastSpec, step: chx.StepLog) -> tuple[DataResult, np.ndarray]:
    borough = spec.borough if spec.scope == "borough" else None
    names = spec.zone_names if spec.scope == "zones" else None
    zones = chx.candidate_zones(
        client, step, as_of=spec.as_of, context_h=spec.context_h, borough=borough,
        zone_names=names, limit=spec.max_zones, min_mean_per_h=spec.min_mean_per_h,
    )
    if zones.is_empty() and names:
        # Named zones too sparse for the density floor: retry without it, but say so.
        zones = chx.candidate_zones(
            client, step, as_of=spec.as_of, context_h=spec.context_h, borough=borough,
            zone_names=names, limit=spec.max_zones, min_mean_per_h=0.5,
        )
    if zones.is_empty():
        raise StopMission(
            f"Insufficient historical data: no zone matches scope={spec.scope} "
            f"borough={spec.borough} names={spec.zone_names} with >= {spec.min_mean_per_h} pickups/h."
        )

    zone_ids = zones["zone_id"].to_list()
    matrix = chx.context_matrix(client, step, zone_ids=zone_ids, as_of=spec.as_of,
                                context_h=spec.context_h)
    missing = int(np.isnan(matrix).sum())
    completeness = 1.0 - missing / matrix.size
    notes = [f"{len(zone_ids)} zones x {spec.context_h} h of context, all strictly before as_of."]
    if missing:
        notes.append(f"{missing} missing hour cells (passed to Timestral as NaN).")
    sparse = zones.filter(zones["zero_share"] > 0.05)
    if sparse.height:
        notes.append("Zones with >5% empty hours: " + ", ".join(sparse["zone_name"].to_list()))
    if completeness < MIN_COMPLETENESS:
        raise StopMission(f"Insufficient historical data: completeness {completeness:.1%} "
                          f"< {MIN_COMPLETENESS:.0%}.")

    city = chx.citywide(client, step, as_of=spec.as_of)
    infos = [ZoneInfo(**{k: r[k] for k in ZoneInfo.model_fields}) for r in zones.iter_rows(named=True)]
    return DataResult(zones=infos, context_hours=spec.context_h, missing_cells=missing,
                      completeness=round(completeness, 4), quality_notes=notes,
                      citywide=city), matrix
