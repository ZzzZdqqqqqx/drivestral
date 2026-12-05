"""Drivestral: Uber TLC hourly demand -> ClickHouse -> Timestral forecasts."""

# Must be imported before polars/numpy (see drivestral/_compat.py).
from drivestral import _compat  # noqa: F401
from drivestral import (
    backtest,
    ch,
    checks,
    config,
    forecast_store,
    forecasting,
    hf_source,
    ingest,
    profile,
    queries,
    transform,
    verify,
)

__all__ = [
    "backtest",
    "ch",
    "checks",
    "config",
    "forecast_store",
    "forecasting",
    "hf_source",
    "ingest",
    "profile",
    "queries",
    "transform",
    "verify",
]

__version__ = "0.2.0"
