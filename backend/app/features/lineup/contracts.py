from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

LINEUP_MODEL_VERSION = "daily-lineup-exact-assignment-v1"
VALUATION_MODEL_VERSION = "waiver-season-blend-phase8"

OptimizationStatus = Literal["EXACT", "QUALIFIED", "INCOMPLETE"]
ScheduleCoverageState = Literal["PARTIAL", "UNKNOWN", "STALE", "UNAVAILABLE"]


class LineupAssignment(BaseModel):
    player_id: str
    player_name: str
    slot: str
    eligible_positions: list[str] = Field(default_factory=list)
    yahoo_status: str | None = None
    status_state: str
    status_label: str | None = None
    status_detail: str | None = None
    historical_fp_g: float | None = None
    historical_fp_g_state: str = "unavailable"
    historical_fp_g_as_of: datetime | None = None
    model_production_value: float | None = None
    model_production_label: str = ""
    historical_value_detail: str = ""
    historical_value_state: str = "unavailable"
    historical_value_as_of: datetime | None = None
    scheduled_opportunity_games: int | None = None
    actual_recorded_points: float | None = None
    actual_recorded_points_state: Literal["NOT_LOADED"] = "NOT_LOADED"
    projection_status: Literal["UNAVAILABLE_PROJECTION"] = "UNAVAILABLE_PROJECTION"
    valuation_label: Literal["HISTORICAL_FP_G", "UNAVAILABLE_PROJECTION"] = "HISTORICAL_FP_G"
    schedule_state: str
    known_scheduled_games: int | None = None
    completed_games: int = 0
    uncertain: bool = False
    explanation: list[str] = Field(default_factory=list)


class OpenStartingSlot(BaseModel):
    slot: str
    reason: str


class SuggestedChange(BaseModel):
    player_id: str
    player_name: str
    action: Literal["START", "BENCH"]
    slot: str | None = None
    reason: str


class LineupResponse(BaseModel):
    model_version: str = LINEUP_MODEL_VERSION
    valuation_model_version: str = VALUATION_MODEL_VERSION
    league_key: str
    team_key: str
    fantasy_date: date
    timezone: str = "America/Los_Angeles"
    generated_at: datetime
    plan_kind: Literal["CONDITIONAL"] = "CONDITIONAL"
    executable: Literal[False] = False
    optimization_status: OptimizationStatus
    objective: str
    current_lineup: list[LineupAssignment] | None = None
    current_lineup_state: Literal["UNAVAILABLE", "DATE_SPECIFIC_SAVED_ASSIGNMENT"] = "UNAVAILABLE"
    recommended_starters: list[LineupAssignment] = Field(default_factory=list)
    recommended_bench: list[LineupAssignment] = Field(default_factory=list)
    open_starting_slots: list[OpenStartingSlot] = Field(default_factory=list)
    suggested_changes: list[SuggestedChange] = Field(default_factory=list)
    known_playable_starts: int = 0
    historical_value_basis: str = "Historical Yahoo-rule fantasy points per game; not a future projection."
    known_value_total: float | None = None
    value_complete: bool = False
    schedule_coverage: ScheduleCoverageState = "UNKNOWN"
    source_freshness: dict[str, datetime | None] = Field(default_factory=dict)
    uncertainty: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
