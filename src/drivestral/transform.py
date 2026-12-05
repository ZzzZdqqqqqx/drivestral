"""Reshape the nested Hugging Face artifact into queryable tables."""

from __future__ import annotations

import urllib.request
from pathlib import Path

import polars as pl

from drivestral.hf_source import RawDataset

ZONE_LOOKUP_URL = "https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv"

# Column order shared by the parquet cache and the ClickHouse table.
DEMAND_COLUMNS = ["zone_id", "location_id", "borough", "zone_name", "service_zone", "ts", "pickups"]
LOOKUP_COLUMNS = ["location_id", "borough", "zone_name", "service_zone"]


class TransformError(RuntimeError):
    """Raised when the data does not have the expected shape."""


def to_long_df(raw: RawDataset) -> pl.DataFrame:
    """Explode 262 list-columns into 262 x 4344 = 1,138,128 rows.

    Returns columns: zone_id, location_id, ts, pickups (sorted by zone, then time).
    """
    zone_ids: list[str] = []
    stamps: list[object] = []
    values: list[int] = []
    for series in raw.series:
        zone_ids.extend([series.zone_id] * series.length)
        stamps.extend(series.timestamps)
        values.extend(series.values)

    frame = pl.DataFrame(
        {
            "zone_id": pl.Series(zone_ids, dtype=pl.String),
            "ts": pl.Series(stamps, dtype=pl.Datetime("us")),
            "pickups": pl.Series(values, dtype=pl.Int64),
        }
    )

    frame = frame.with_columns(
        pl.col("zone_id").str.extract(r"(\d+)$", 1).cast(pl.UInt16).alias("location_id"),
        pl.col("pickups").cast(pl.UInt32),
    ).select("zone_id", "location_id", "ts", "pickups")

    if any(frame[column].null_count() for column in frame.columns):
        raise TransformError("Nulls appeared while reshaping; check the timestamp parsing.")

    return frame.sort("zone_id", "ts")


def fetch_zone_lookup(cache_dir: Path, *, refresh: bool = False) -> pl.DataFrame:
    """Download the official TLC zone lookup (263 zones + EWR) and cache it.

    The remote CSV starts with a UTF-8 BOM, which would otherwise turn the first
    column name into '\\ufeffLocationID' and silently break the join.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / "taxi_zone_lookup.csv"
    if refresh or not target.exists():
        with urllib.request.urlopen(ZONE_LOOKUP_URL, timeout=30) as response:
            payload = response.read()
        target.write_bytes(payload)

    text = target.read_bytes().decode("utf-8-sig")
    lookup = pl.read_csv(text.encode("utf-8")).rename(
        {
            "LocationID": "location_id",
            "Borough": "borough",
            "Zone": "zone_name",
            "service_zone": "service_zone",
        }
    )
    return lookup.with_columns(
        pl.col("location_id").cast(pl.UInt16),
        pl.col("borough").str.strip_chars().cast(pl.String),
        pl.col("zone_name").str.strip_chars().cast(pl.String),
        pl.col("service_zone").str.strip_chars().cast(pl.String),
    ).select(LOOKUP_COLUMNS)


def attach_zone_lookup(
    demand: pl.DataFrame, lookup: pl.DataFrame
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Join borough + zone names onto the demand table.

    Raises:
        TransformError: if some zones have no lookup row, so that a partial
            mapping can never reach ClickHouse unnoticed.
    """
    joined = demand.join(lookup, on="location_id", how="left")

    unmatched = (
        joined.filter(pl.col("borough").is_null())
        .select("zone_id", "location_id")
        .unique()
        .sort("location_id")
    )
    if unmatched.height:
        ids = ", ".join(str(v) for v in unmatched["location_id"].to_list()[:10])
        raise TransformError(
            f"{unmatched.height} zone(s) have no TLC lookup row (e.g. location_id {ids}). "
            "The anonymised IDs do not line up with the lookup; fall back to zone_id only."
        )

    return joined.select(DEMAND_COLUMNS), lookup


def write_demand_parquet(demand: pl.DataFrame, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    demand.write_parquet(path, compression="zstd", statistics=True)
    return path
