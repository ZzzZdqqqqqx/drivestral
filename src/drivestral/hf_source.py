"""Download the Uber TLC hourly demand benchmark from Hugging Face.

The dataset stores one row per taxi zone, with the whole time series packed into
two list-columns (`timestamp`, `target`). This module turns that artifact into a
plain Python structure, keeping the "raw" shape visible so the notebook can show
what the download actually looks like before reshaping it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import polars as pl

DATASET_ID = "autogluon/chronos_datasets"
CONFIG_NAME = "uber_tlc_hourly"
SOURCE_NOTE = "FiveThirtyEight FOIL response of NYC TLC Uber pickups, Jan-Jun 2015"

PARQUET_REVISION = "refs/convert/parquet"
PARQUET_FILENAME = f"{CONFIG_NAME}/train/0000.parquet"


class DownloadError(RuntimeError):
    """Raised when neither the datasets library nor the parquet fallback works."""


@dataclass(frozen=True)
class RawSeries:
    """One zone's full hourly series, exactly as delivered by the dataset."""

    zone_id: str
    timestamps: list[datetime]
    values: list[int]

    @property
    def length(self) -> int:
        return len(self.values)


@dataclass(frozen=True)
class RawDataset:
    series: list[RawSeries]
    backend: str
    source: str = DATASET_ID

    @property
    def n_series(self) -> int:
        return len(self.series)

    @property
    def n_observations(self) -> int:
        return sum(s.length for s in self.series)


def load_uber_hourly_raw() -> RawDataset:
    """Load the nested dataset.

    Primary path is the ~2 MB parquet served by the HF viewer: it is what the
    `datasets` loader produces anyway, downloads in about two seconds, and does
    not pull the whole `datasets` dependency tree into the critical path.
    `datasets.load_dataset` stays as a fallback for the canonical API.
    """
    try:
        return _load_via_parquet()
    except Exception as first_error:  # noqa: BLE001 - any failure should fall back
        try:
            return _load_via_datasets()
        except Exception as second_error:  # noqa: BLE001
            raise DownloadError(
                "Could not download uber_tlc_hourly.\n"
                f"  parquet : {first_error}\n"
                f"  datasets: {second_error}"
            ) from second_error


def _load_via_datasets() -> RawDataset:
    from datasets import load_dataset

    dataset = load_dataset(DATASET_ID, CONFIG_NAME, split="train")
    series = [
        RawSeries(
            zone_id=str(row["id"]),
            timestamps=list(row["timestamp"]),
            values=[int(v) for v in row["target"]],
        )
        for row in dataset
    ]
    return RawDataset(series=series, backend=f"datasets {_version('datasets')}")


def _load_via_parquet() -> RawDataset:
    frame = _read_parquet_with_cache()
    rows: list[dict[str, Any]] = frame.to_dicts()
    series = [
        RawSeries(
            zone_id=str(row["id"]),
            timestamps=list(row["timestamp"]),
            values=[int(v) for v in row["target"]],
        )
        for row in rows
    ]
    return RawDataset(series=series, backend="parquet (huggingface_hub)")


def _read_parquet_with_cache() -> pl.DataFrame:
    from huggingface_hub import hf_hub_download

    path = hf_hub_download(
        repo_id=DATASET_ID,
        filename=PARQUET_FILENAME,
        repo_type="dataset",
        revision=PARQUET_REVISION,
        token=os.getenv("HF_TOKEN") or None,
    )
    return pl.read_parquet(path)


def _version(package: str) -> str:
    try:
        from importlib.metadata import version

        return version(package)
    except Exception:  # noqa: BLE001
        return "unknown"
