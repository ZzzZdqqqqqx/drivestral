"""Drivestral data layer: Uber TLC hourly demand -> ClickHouse."""

# Must be imported before polars (see drivestral/_compat.py).
from drivestral import _compat  # noqa: F401
from drivestral import ch, checks, config, hf_source, ingest, profile, queries, transform, verify

__all__ = [
    "ch",
    "checks",
    "config",
    "hf_source",
    "ingest",
    "profile",
    "queries",
    "transform",
    "verify",
]

__version__ = "0.1.0"
