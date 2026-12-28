from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.features.waivers.contracts import IlState, TransactionEligibility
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


class LineupGame(BaseModel):
    """One persisted regular-season NBA game for the player on the fantasy date (read-only; no tip-off time)."""

    game_id: str
    game_date: date
    home_team: str | None = None
    away_team: str | None = None
    opponent: str | None = Field(
        None, description="Set only when the player's persisted schedule team matches one side of the game.",
    )
    home_away: Literal["HOME", "AWAY"] | None = None
    status_label: str | None = Field(None, description="Persisted NBA game status text, verbatim.")
    tip_off_utc: datetime | None = Field(
        None, description="V2.2: persisted gameDateTimeUTC when timezone-aware; display only.",
    )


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
    nba_team: str | None = Field(None, description="Persisted NBA team abbreviation; null when unknown.")
    games: list[LineupGame] = Field(
        default_factory=list,
        description=(
            "Persisted regular-season games on the fantasy date; display context only. An empty list is not a "
            "zero-game finding: use schedule_state and known_scheduled_games."
        ),
    )
    schedule_note: str | None = Field(
        None,
        description=(
            "V2.2: why the player's game count differs from the displayed team game: set when games are listed but "
            "known_scheduled_games is null (the team game exists; the player's participation is not established), "
            "or when a today game is counted from a pre-date import (not refreshed since that import)."
        ),
    )


class LineupContextResponse(BaseModel):
    """The configured analysis team; Yahoo-authenticated ownership is not verified."""

    league_key: str
    team_key: str
    team_name: str | None = None
    league_name: str | None = None
    timezone: str = "America/Los_Angeles"
    pacific_today: date
    ownership_verified: Literal[False] = False
    ownership_note: str = "Configured analysis team; Yahoo authenticated ownership is not verified."


class OpenStartingSlot(BaseModel):
    slot: str
    reason: str


class SuggestedChange(BaseModel):
    player_id: str
    player_name: str
    action: Literal["START", "BENCH"]
    slot: str | None = None
    reason: str


class LineupIlState(BaseModel):
    """V2.2: one injury-slot occupant's IL state from the shared roster-capacity analysis."""

    player_id: int
    player_name: str | None = None
    roster_slot: str | None = None
    il_state: IlState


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
    transaction_eligibility: TransactionEligibility | None = Field(
        None, description="V2.2: the shared roster-capacity transaction eligibility (null when capacity is absent).",
    )
    il_states: list[LineupIlState] = Field(default_factory=list)
    slot_assignment_as_of: date | None = Field(
        None, description="V2.2: Pacific date the persisted Yahoo slot assignments describe.",
    )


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


SCENARIO_MODEL_VERSION = "lineup-add-drop-scenario-v1"
SCENARIO_WINDOW_LABEL = "ROLLING WINDOW (not the Yahoo matchup week)"
SINGLE_DATE_WINDOW_LABEL = "SINGLE PACIFIC DATE — not the Yahoo matchup week"
HISTORICAL_RATE_LABEL = "HISTORICAL-RATE SCENARIO ESTIMATE"
ScenarioWindow = Literal["today", "tomorrow", "this_week", "next_7_days", "next_14_days"]
SINGLE_DATE_WINDOWS = ("today", "tomorrow")


def scenario_window_label(window: str) -> str:
    """Single Pacific date for today/tomorrow; every other window is a rolling window. Neither is a Yahoo week."""
    return SINGLE_DATE_WINDOW_LABEL if window in SINGLE_DATE_WINDOWS else SCENARIO_WINDOW_LABEL


class LineupScenarioDay(BaseModel):
    """One date run through the existing per-date assignment twice: current roster and roster - drop + add."""

    date: date
    baseline_usable_starts: int
    scenario_usable_starts: int
    baseline_scheduled_games: int = Field(..., description="Known regular-season games on the roster; not starts.")
    scenario_scheduled_games: int
    baseline_open_slots: int
    scenario_open_slots: int
    baseline_confirmed_open_slots: int = 0
    scenario_confirmed_open_slots: int = 0
    baseline_unknown_schedule_players: int = 0
    scenario_unknown_schedule_players: int = 0
    baseline_status: OptimizationStatus
    scenario_status: OptimizationStatus
    baseline_value_complete: bool = False
    scenario_value_complete: bool = False
    baseline_value_total: float | None = None
    scenario_value_total: float | None = None
    add_starts: bool = False
    drop_starts: bool = False


class LineupScenarioTotals(BaseModel):
    """Sums of known usable starts and known scheduled games; INCOMPLETE dates make these known-evidence counts only."""

    state: Literal["COMPLETE", "INCOMPLETE"]
    baseline_usable_starts: int
    scenario_usable_starts: int
    usable_starts_delta: int
    baseline_scheduled_games: int
    scenario_scheduled_games: int
    scheduled_games_delta: int
    add_usable_starts: int = Field(..., description="Dates on which the added player is a starter in the scenario.")
    drop_usable_starts: int = Field(..., description="Dates on which the dropped player is a starter today.")
    incomplete_dates: list[date] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class HistoricalRateEstimate(BaseModel):
    state: Literal["AVAILABLE", "NOT_ESTIMABLE"]
    label: str = HISTORICAL_RATE_LABEL
    baseline: float | None = None
    scenario: float | None = None
    delta: float | None = None
    basis: str = (
        "Sum over the window dates of the existing per-date known_value_total: each starter's historical "
        "season-blend FP/G basis x known playable games. Historical rate, not a projection or a forecast."
    )
    reasons: list[str] = Field(default_factory=list)


class LineupScenarioResponse(BaseModel):
    model_version: str = SCENARIO_MODEL_VERSION
    lineup_model_version: str = LINEUP_MODEL_VERSION
    valuation_model_version: str = VALUATION_MODEL_VERSION
    league_key: str
    team_key: str
    timezone: str = "America/Los_Angeles"
    generated_at: datetime
    plan_kind: Literal["CONDITIONAL"] = "CONDITIONAL"
    executable: Literal[False] = False
    add_player_id: int
    add_player_name: str
    add_availability_classification: str | None = None
    drop_player_id: int
    drop_player_name: str
    window: ScenarioWindow
    window_start: date
    window_end: date
    label: str = SCENARIO_WINDOW_LABEL
    days: list[LineupScenarioDay] = Field(default_factory=list)
    totals: LineupScenarioTotals
    historical_rate_estimate: HistoricalRateEstimate
    uncertainty: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


SCENARIO_BATCH_MAX_PAIRS = 5


class ScenarioPairError(BaseModel):
    """An inline per-entry error inside an HTTP 200 batch (D-05: kept 200 so one invalid entry never fails the others).
    `code` is typed: VALIDATION_ERROR, or for activations NOT_ON_ROSTER, INVALID_DROP, NOT_IN_INJURY_SLOT,
    CAPACITY_UNDETERMINED, DROP_REQUIRED, DROP_NOT_ALLOWED."""
    status_code: int
    detail: str
    code: str = "VALIDATION_ERROR"


class LineupScenarioPairResult(BaseModel):
    """One requested ADD:DROP pair: either the same scenario the single endpoint returns or its validation error."""

    add_player_id: int
    drop_player_id: int
    status: Literal["OK", "ERROR"]
    scenario: LineupScenarioResponse | None = None
    error: ScenarioPairError | None = None


class LineupScenarioBatchResponse(BaseModel):
    """Up to five pairs sharing one context/input load; results keep the request order. Nothing is executed."""

    model_version: str = SCENARIO_MODEL_VERSION
    league_key: str
    team_key: str
    timezone: str = "America/Los_Angeles"
    generated_at: datetime
    plan_kind: Literal["CONDITIONAL"] = "CONDITIONAL"
    executable: Literal[False] = False
    window: ScenarioWindow
    window_start: date
    window_end: date
    label: str = SCENARIO_WINDOW_LABEL
    results: list[LineupScenarioPairResult] = Field(default_factory=list)
    activations: list["LineupActivationResult"] = Field(default_factory=list)
    transaction_eligibility: TransactionEligibility | None = None


# --- V2.2 B4: activate scenario ---------------------------------------------------------------------------------
ACTIVATION_TIMING_NOT_VERIFIED = "ACTIVATION TIMING NOT VERIFIED"
CONFIRMED_START_BLOCKING_STATUSES = frozenset({"D", "Q", "GTD", "DTD", "O", "OFS", "NA", "INJ", "SUSP",
    "IL", "IL+", "IR", "IR+"})


class ActivationDropGate(BaseModel):
    """The existing Phase 9 permanent-drop gate for the activated player vs the drop (no new math)."""

    state: Literal["PASSED", "BLOCKED", "NOT_APPLICABLE", "NOT_EVALUATED"]
    detail: str = ""
    check: str | None = Field(None, description="The Phase 9 permanent-drop check text, verbatim.")
    net_improvement: float | None = None


class LineupActivationDay(BaseModel):
    date: date
    baseline_usable_starts: int
    scenario_usable_starts: int
    baseline_status: OptimizationStatus
    scenario_status: OptimizationStatus
    activated_conditional_start: bool = Field(
        False, description="The activated player is a scenario starter on this date (conditional on playing).",
    )
    activated_confirmed_start: bool = Field(
        False, description="Conditional start and the player has no current D/Q/unknown designation.",
    )
    benched_starters: list[int] = Field(
        default_factory=list, description="Baseline starters (never the drop) who no longer start in the scenario.",
    )
    drop_started_baseline: bool = False
    baseline_value_total: float | None = Field(None, description="The existing per-date known_value_total, current roster.")
    scenario_value_total: float | None = Field(
        None, description="The existing per-date known_value_total with the player activated (and the drop removed).",
    )
    activated_value: float | None = Field(
        None, description="The activated player's own term of scenario_value_total (0.0 when he does not start).",
    )


class ActivationHistoricalRateEstimate(BaseModel):
    """V2.2 B4b: the pair scenario's historical-rate estimate (same per-date known_value_total, same value-complete
    rules) split so value that depends on an uncertain game status is never added into the confirmed figure."""

    state: Literal["AVAILABLE", "NOT_ESTIMABLE"]
    label: str = HISTORICAL_RATE_LABEL
    baseline: float | None = None
    confirmed_estimate: float | None = Field(
        None, description="Scenario total minus the activated player's conditional (uncertain-status) starts.",
    )
    conditional_estimate: float | None = Field(
        None, description="Scenario total including the activated player's conditional starts.",
    )
    confirmed_delta: float | None = None
    conditional_delta: float | None = None
    delta: float | None = Field(None, description="Headline delta; always confirmed_delta.")
    activated_conditional_value: float | None = Field(
        None, description="The activated player's value on starts that are conditional only (0.0 when confirmable).",
    )
    status_label: str | None = Field(
        None, description='"GAME STATUS UNCERTAIN (<status>)" when the activated player\'s starts are conditional.',
    )
    basis: str = (
        "Sum over the window dates of the existing per-date known_value_total: each starter's historical "
        "season-blend FP/G basis x known playable games. Lost starts (the drop, benched starters) are those the "
        "per-date scenario assignment already omits. Historical rate, not a projection or a forecast."
    )
    reasons: list[str] = Field(default_factory=list)


class LineupActivationTotals(BaseModel):
    state: Literal["COMPLETE", "INCOMPLETE"]
    conditional_starts: int
    confirmed_starts: int
    baseline_usable_starts: int
    scenario_usable_starts: int
    usable_starts_delta: int
    benched_starter_dates: int = 0
    incomplete_dates: list[date] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class LineupActivationScenario(BaseModel):
    """V2.2: hypothetical IL activation (optionally with one drop). Conditional only; nothing is executed."""

    model_version: str = SCENARIO_MODEL_VERSION
    team_key: str
    generated_at: datetime
    plan_kind: Literal["CONDITIONAL"] = "CONDITIONAL"
    executable: Literal[False] = False
    activate_player_id: int
    activate_player_name: str
    activate_yahoo_status: str | None = None
    activate_status_state: str | None = None
    drop_player_id: int | None = None
    drop_player_name: str | None = None
    requires_drop: bool
    activation_timing: Literal["ACTIVATION TIMING NOT VERIFIED"] = ACTIVATION_TIMING_NOT_VERIFIED
    window: ScenarioWindow
    window_start: date
    window_end: date
    label: str = SCENARIO_WINDOW_LABEL
    days: list[LineupActivationDay] = Field(default_factory=list)
    totals: LineupActivationTotals
    historical_rate_estimate: ActivationHistoricalRateEstimate | None = None
    permanent_drop_gate: ActivationDropGate
    uncertainty: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class LineupActivationResult(BaseModel):
    activate_player_id: int
    drop_player_id: int | None = None
    status: Literal["OK", "ERROR"]
    scenario: LineupActivationScenario | None = None
    error: ScenarioPairError | None = None


LineupScenarioBatchResponse.model_rebuild()
