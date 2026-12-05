"""Typed contracts between agents. Agents exchange these, never free text."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class MissionRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    # Simulated "now". Set by the operator/UI, never by an LLM. Context is ts < as_of.
    as_of: datetime | None = None
    fleet_available: int = Field(default=300, ge=0, le=2000)   # SIMULATED idle vehicles
    model_size: Literal["28M", "209M"] = "209M"   # largest Timestral by default (docs/benchmark.md)


class ForecastSpec(BaseModel):
    """What the orchestrator (Mistral Large 4) decided to forecast."""

    scope: Literal["borough", "zones", "all_active"] = "all_active"
    borough: str | None = None
    zone_names: list[str] = Field(default_factory=list)
    max_zones: int = Field(default=12, ge=1, le=60)
    horizon_h: int = Field(default=24, ge=1, le=72)
    context_h: int = Field(default=504, ge=168, le=2016)
    min_mean_per_h: float = 20.0
    model_size: Literal["28M", "209M"] = "28M"
    focus: str = ""          # orchestrator's one-line intent, shown in the UI
    as_of: datetime          # injected by code


class ZoneInfo(BaseModel):
    zone_id: str
    zone_name: str
    borough: str
    mean_per_hour: float
    peak_hour: float
    zero_share: float


class DataResult(BaseModel):
    zones: list[ZoneInfo]
    context_hours: int
    missing_cells: int
    completeness: float
    quality_notes: list[str]
    citywide: dict = Field(default_factory=dict)   # context KPIs, all strictly before as_of


class ZoneForecast(BaseModel):
    zone_id: str
    zone_name: str
    ts: list[datetime]
    q10: list[float]
    q50: list[float]
    q90: list[float]
    naive: list[float]           # seasonal naive (same hour last week)
    history: list[float]         # last 72 h of context, for charts


class ForecastResult(BaseModel):
    forecast_id: str
    spec_hash: str
    model: str
    cached: bool
    runtime_s: float
    zones: list[ZoneForecast]


class ZoneRisk(BaseModel):
    zone_id: str
    zone_name: str
    interval_ratio: float        # (q90 - q10) / q50 over the horizon
    anomaly_score: float         # share of last-24h actuals outside Timestral's Q10-Q90
    surge_vs_last_week: float    # sum(q50) / sum(naive) - 1
    past_wape: float | None
    past_q90_coverage: float | None


class EvaluationResult(BaseModel):
    risk_level: Literal["low", "medium", "high"]
    warnings: list[str]
    zones: list[ZoneRisk]
    narrative: str = ""


class GateDecision(BaseModel):
    route: Literal["proceed", "escalate", "stop"]
    reason: str


class ZoneAction(BaseModel):
    zone_id: str
    zone_name: str
    vehicles: int
    window_start: datetime
    window_end: datetime
    q50_peak: float
    q90_peak: float
    rationale: str = ""


class PlanOption(BaseModel):
    basis: Literal["q50", "q90"]
    vehicles: int
    repositioning_cost_usd: float
    expected_unserved_if_q90_hits: float
    actions: list[ZoneAction]


class DecisionResult(BaseModel):
    chosen: Literal["q50", "q90"]
    q50_plan: PlanOption
    q90_plan: PlanOption
    operator_message: str
    rationale: str
    requires_human_review: bool = True
    assumptions: list[str]


class AgentEvent(BaseModel):
    step: int
    agent: str
    status: Literal["running", "completed", "warning", "stopped", "failed", "awaiting_approval"]
    summary: str
    detail: dict = Field(default_factory=dict)
    at: datetime
