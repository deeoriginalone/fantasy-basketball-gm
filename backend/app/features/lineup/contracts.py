from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.services.nba.schedule_completeness import (
    EXPECTED_REGULAR_SEASON_GAMES,
    EXPECTED_TEAMS,
    SCHEDULE_COMPLETENESS_VERSION,
)

LINEUP_MODEL_VERSION = "daily-lineup-exact-assignment-v1"
LINEUP_PLAN_MODEL_VERSION = "lineup-14-day-conditional-plan-v1"
VALUATION_MODEL_VERSION = "waiver-season-blend-phase8"
SCHEDULE_STATUS_VERSION = "nba-schedule-status-code-v1"
PLAN_WINDOW_DAYS = 14
CONFIRMED_OPEN_SLOT_DESCRIPTION = (
    "Open starting slots that stay open even if every unknown-evidence player could play, under current "
    "persisted Yahoo designations and IL placement; not a guaranteed opportunity."
)
UNRESOLVED_OPEN_SLOT_DESCRIPTION = (
    "Open starting slots that a player with unknown schedule, eligibility or identity evidence could fill."
)

OptimizationStatus = Literal["EXACT", "QUALIFIED", "INCOMPLETE"]
ScheduleCoverageState = Literal["COMPLETE", "PARTIAL", "UNKNOWN", "STALE", "UNAVAILABLE"]


class ScheduleCompletenessSummary(BaseModel):
    """Team-schedule completeness evidence behind verified zero-game dates (read-only, from persisted data)."""

    version: str = SCHEDULE_COMPLETENESS_VERSION
    state: Literal["COMPLETE", "INCOMPLETE", "NOT_EVALUATED"] = "NOT_EVALUATED"
    season: str | None = None
    regular_season_games: int = 0
    expected_regular_season_games: int = EXPECTED_REGULAR_SEASON_GAMES
    teams: int = 0
    expected_teams: int = EXPECTED_TEAMS
    snapshot_imported_at: datetime | None = None
    reasons: list[str] = Field(default_factory=list)
    verified_team_assignments: int = 0
    unverified_team_assignments: int = 0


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
    schedule_status_version: str = SCHEDULE_STATUS_VERSION
    schedule_completeness_version: str = SCHEDULE_COMPLETENESS_VERSION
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
    confirmed_open_slot_count: int = Field(0, description=CONFIRMED_OPEN_SLOT_DESCRIPTION)
    unresolved_open_slot_count: int = Field(0, description=UNRESOLVED_OPEN_SLOT_DESCRIPTION)
    historical_value_basis: str = "Historical Yahoo-rule fantasy points per game; not a future projection."
    known_value_total: float | None = None
    value_complete: bool = False
    schedule_coverage: ScheduleCoverageState = "UNKNOWN"
    schedule_completeness: ScheduleCompletenessSummary = Field(default_factory=ScheduleCompletenessSummary)
    game_status_uncertainty: list[str] = Field(default_factory=list)
    source_freshness: dict[str, datetime | None] = Field(default_factory=dict)
    uncertainty: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class BenchedOpportunity(BaseModel):
    """A start-eligible player with a known game who could not fit an open starting slot."""

    player_id: str
    player_name: str
    eligible_positions: list[str] = Field(default_factory=list)
    known_scheduled_games: int


class LineupPlanDay(BaseModel):
    fantasy_date: date
    optimization_status: OptimizationStatus
    recommended_starters: list[LineupAssignment] = Field(default_factory=list)
    recommended_bench: list[LineupAssignment] = Field(default_factory=list)
    open_starting_slots: list[OpenStartingSlot] = Field(default_factory=list)
    known_playable_starts: int = 0
    benched_players_with_games: list[BenchedOpportunity] = Field(default_factory=list)
    known_unstarted_games: int = 0
    unfilled_starting_opportunities: int = 0
    confirmed_open_slot_count: int = Field(0, description=CONFIRMED_OPEN_SLOT_DESCRIPTION)
    unresolved_open_slot_count: int = Field(0, description=UNRESOLVED_OPEN_SLOT_DESCRIPTION)
    known_scheduled_games: int = Field(
        0, description="Roster-wide known regular-season games, including IL and excluded players; not starts.",
    )
    players_with_unknown_schedule: int = 0
    historical_value_basis: str = "Historical Yahoo-rule fantasy points per game; not a future projection."
    known_value_total: float | None = None
    value_complete: bool = False
    schedule_coverage: ScheduleCoverageState = "UNKNOWN"
    game_status_uncertainty: list[str] = Field(default_factory=list)
    source_freshness: dict[str, datetime | None] = Field(default_factory=dict)
    uncertainty: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)


class LineupPlanSummary(BaseModel):
    """Counts only: daily historical values are never summed into a predicted total."""

    days: int
    days_by_optimization_status: dict[str, int]
    days_by_schedule_coverage: dict[str, int]
    total_known_playable_starts: int
    total_open_starting_slots: int
    total_confirmed_open_slots: int = Field(0, description=CONFIRMED_OPEN_SLOT_DESCRIPTION)
    total_unresolved_open_slots: int = Field(0, description=UNRESOLVED_OPEN_SLOT_DESCRIPTION)
    total_known_unstarted_games: int
    days_with_open_starting_slots: list[date] = Field(default_factory=list)
    days_with_confirmed_open_slots: list[date] = Field(
        default_factory=list,
        description=(
            "Dates with a confirmed open starting slot under current persisted Yahoo designations "
            "and IL placement."
        ),
    )
    days_with_unknown_game_status: list[date] = Field(default_factory=list)


class LineupPlanResponse(BaseModel):
    model_version: str = LINEUP_PLAN_MODEL_VERSION
    lineup_model_version: str = LINEUP_MODEL_VERSION
    valuation_model_version: str = VALUATION_MODEL_VERSION
    schedule_status_version: str = SCHEDULE_STATUS_VERSION
    schedule_completeness_version: str = SCHEDULE_COMPLETENESS_VERSION
    league_key: str
    team_key: str
    timezone: str = "America/Los_Angeles"
    generated_at: datetime
    window_start: date
    window_end: date
    window_days: int = PLAN_WINDOW_DAYS
    plan_kind: Literal["CONDITIONAL"] = "CONDITIONAL"
    executable: Literal[False] = False
    overall_status: OptimizationStatus
    objective: str
    days: list[LineupPlanDay] = Field(default_factory=list)
    summary: LineupPlanSummary
    schedule_completeness: ScheduleCompletenessSummary = Field(default_factory=ScheduleCompletenessSummary)
    source_freshness: dict[str, datetime | None] = Field(default_factory=dict)
    uncertainty: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
