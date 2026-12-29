"""Read-only loading and assembly for the daily lineup plan and the conditional 14-day plan."""

import asyncio
import copy
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.lineup.contracts import (
    LINEUP_MODEL_VERSION,
    PLAN_WINDOW_DAYS,
    BenchedOpportunity,
    LineupAssignment as ContractAssignment,
    LineupContextResponse,
    LineupGame,
    LineupPlanDay,
    LineupPlanResponse,
    LineupPlanSummary,
    LineupResponse,
    LineupScenarioBatchResponse,
    LineupScenarioDay,
    LineupScenarioPairResult,
    LineupScenarioResponse,
    LineupScenarioTotals,
    HistoricalRateEstimate,
    ACTIVATION_TIMING_NOT_VERIFIED,
    CONFIRMED_START_BLOCKING_STATUSES,
    ActivationDropGate,
    ActivationHistoricalRateEstimate,
    LineupActivationDay,
    LineupActivationResult,
    LineupActivationScenario,
    LineupActivationTotals,
    LineupIlState,
    OpenStartingSlot,
    SCENARIO_BATCH_MAX_PAIRS,
    ScenarioPairError,
    scenario_window_label,
    ScheduleCompletenessSummary,
    SuggestedChange,
)
from app.features.lineup.optimizer import (
    LineupPlayer,
    OptimizationResult,
    PlayerAssignment,
    optimize_lineup,
    positions_accept_slot,
    status_excluded,
)
from app.features.leagues.models import League, Team
from app.features.nba.models import NbaGame, NbaTeam, PlayerSchedule
from app.features.players.models import FantasyTeam, LeaguePlayer, PlayerIdentity, RosterEntry
from app.features.waivers.capacity import INJURY_SLOTS, eligible_positions_from_payload, player_positions
from app.features.waivers.contracts import RESOLVED_IDENTITY_STATES
from app.features.waivers.service import load_context, window_end_date
from app.services.nba.game_eligibility import counts_for_fantasy_regular_season
from app.services.nba.game_status import GameStatusEvidence, classify_game_status
from app.services.nba.schedule_completeness import (
    TeamScheduleManifest,
    load_nba_team_assignments,
    load_team_schedule_manifest,
    verify_current_team,
)

PACIFIC = ZoneInfo("America/Los_Angeles")
EASTERN = ZoneInfo("America/New_York")
# V2.2: a today row imported before the Pacific date is accepted only this close to its tip-off.
TODAY_TIPOFF_MAX_IMPORT_LEAD = timedelta(hours=36)
PLAN_LIMITATIONS = [
    "This is a conditional, read-only plan from the currently persisted roster; it is not saved to Yahoo.",
    "Yahoo lineup-lock, game-time lock, and date-specific eligibility semantics are not verified.",
    "Yahoo player status is not a medical-health guarantee; unknown status remains unknown.",
    "A missing NBA schedule row is a verified zero-game date only when the persisted regular-season schedule "
    "passes nba-team-schedule-completeness-v1 (1,230 games, 30 teams x 82 games, one import snapshot) and the "
    "player's NBA team assignment (roster status 1) comes from that same snapshot; otherwise a missing row is not "
    "a zero-game finding and stays unknown. Trades or signings, and schedule changes such as postponements or "
    "reschedules, after that import are not detected.",
    "NBA game status is read from the persisted source code: only gameStatus 1 with a tip-off time and "
    "postponedStatus 'N' is playable; in-progress, postponed and other representations are unverified and unknown.",
    "Historical fantasy points per game are not a future-points projection; actual recorded points are not forecast.",
    "Open-slot counts assume each player's current persisted Yahoo designation (including O, OFS and NA) and IL "
    "placement hold on the analyzed date; return dates are not inferred, so a returning player could fill a "
    "confirmed open slot on a later date.",
    "No Yahoo or NBA provider is contacted, and no lineup or fantasy transaction is executed.",
]
PLAN_WINDOW_LIMITATIONS = [
    "Each date is optimized independently from the same currently persisted roster; future adds, drops, "
    "trades and IL returns are not modeled.",
    "Yahoo matchup-week boundaries are not inferred from this 14-day window, and daily values are not summed "
    "into a weekly or 14-day points prediction.",
    "A today schedule row imported before the Pacific date counts only when its persisted tip-off instant is "
    "timezone-aware, still in the future, on the row's Eastern and Pacific dates, matches the status text time "
    "and is at most 36 hours after the import; it is labeled not refreshed since the import (postponements or "
    "reschedules after import are not detected). Any other such row stays unknown, never zero. Later dates rely "
    "on the persisted import and can change before game day.",
    "NBA game_date is the Eastern date; it matched the Pacific tip-off date for every persisted 2026-27 "
    "regular-season game, which is not a guarantee for future imports.",
]


@dataclass(frozen=True)
class ScheduleRow:
    """One player_schedule row joined to its persisted nba_games source record."""

    nba_player_id: str
    game_id: str
    game_date: date
    status_text: str | None
    imported_at: datetime | None
    status_code: Any
    postponed_status: Any
    game_status_text: str | None
    game_record_date: date | None
    # Display-only game context (additive); never used by classification or optimization.
    player_team_id: str | None = None
    home_team_id: str | None = None
    away_team_id: str | None = None
    home_team_abbreviation: str | None = None
    away_team_abbreviation: str | None = None
    # V2.2: persisted nba_games.source_payload["gameDateTimeUTC"]; read only by the today tip-off refinement.
    game_datetime_utc: Any = None


@dataclass
class DateScheduleEvidence:
    """Per-date input to `_assemble_date`; a roster player absent from `date_games` has unknown games."""

    date_games: dict[int, tuple[int | None, int]] = field(default_factory=dict)
    stale_ids: set[int] = field(default_factory=set)
    game_status_uncertainty: list[str] = field(default_factory=list)
    # Slice 4: players whose date schedule agrees with a complete team schedule and verified current team.
    verified_ids: set[int] = field(default_factory=set)
    completeness_notes: list[str] = field(default_factory=list)
    # Display-only persisted game context per player; never read by classification or optimization.
    player_games: dict[int, list[LineupGame]] = field(default_factory=dict)
    # V2.2: per-player qualifying note for a today game accepted from a pre-date import (future tip-off).
    player_notes: dict[int, str] = field(default_factory=dict)


@dataclass
class LineupInputs:
    context: Any
    eligible_positions: dict[int, tuple[str, ...] | None]
    nba_id_to_internal: dict[str, int]
    schedule_collision_ids: set[int]
    query_nba_ids: set[str]
    season: str
    manifest: TeamScheduleManifest | None = None
    current_team_ids: dict[int, str] = field(default_factory=dict)
    schedule_completeness: ScheduleCompletenessSummary | None = None


def _schedule_imported_before_la_date(imported_at: datetime | None, target_date: date) -> bool:
    if imported_at is None:
        return False
    instant = imported_at
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(PACIFIC).date() < target_date


def fantasy_date(now: datetime | None = None) -> date:
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(PACIFIC).date()


def validate_analysis_date(target_date: date, today: date | None = None) -> None:
    current = today or fantasy_date()
    if target_date < current or target_date > current + timedelta(days=PLAN_WINDOW_DAYS - 1):
        raise HTTPException(422, "date must be from today through 13 days ahead in America/Los_Angeles")


def _open_slot_reason(slot: str, assignments: Iterable[PlayerAssignment]) -> str:
    """Explain an open starting slot without denying an eligible starter who already fills another slot."""
    if any(positions_accept_slot(slot, item.positions) for item in assignments):
        return (
            "Every supported player with a persisted, date-specific regular-season game who is Yahoo-eligible "
            "for this slot already fills another starting slot; no additional player can fill it."
        )
    return "No supported player has a persisted, date-specific regular-season game and matching Yahoo eligibility."


def _bench_reason(item: LineupPlayer) -> str:
    """D-2: a player excluded by his saved Yahoo status is explained by that status (no return date is inferred)."""
    if status_excluded(item):
        code = (item.yahoo_status or "").strip().upper()
        return (f"Not started: saved Yahoo status {code} excludes this player from lineup recommendations."
            if code else "Not started: the saved Yahoo status classification excludes this player from lineup recommendations.")
    return "The exact assignment preferred other supported players or this player could not fill an open eligible slot."


def build_plan(
    context: Any,
    *,
    team_key: str,
    target_date: date,
    now: datetime | None = None,
    current_lineup: list[ContractAssignment] | None = None,
    date_games: dict[int, tuple[int | None, int]] | None = None,
    yahoo_eligible_positions: dict[int, tuple[str, ...] | None] | None = None,
    stale_date_schedule_ids: set[int] | None = None,
    schedule_collision_ids: set[int] | None = None,
    game_status_uncertainty: list[str] | None = None,
    verified_schedule_ids: set[int] | None = None,
    schedule_completeness: ScheduleCompletenessSummary | None = None,
    schedule_completeness_uncertainty: list[str] | None = None,
) -> LineupResponse:
    """Translate the existing waiver context to a conditional daily assignment.

    `date_games` maps internal player IDs to (supported scheduled games, completed games) loaded in
    one date-scoped batch. `None` for a player's scheduled count means the absence is unknown.
    """
    return _assemble_plan(
        context,
        team_key=team_key,
        target_date=target_date,
        now=now,
        current_lineup=current_lineup,
        date_games=date_games,
        yahoo_eligible_positions=yahoo_eligible_positions,
        stale_date_schedule_ids=stale_date_schedule_ids,
        schedule_collision_ids=schedule_collision_ids,
        game_status_uncertainty=game_status_uncertainty,
        verified_schedule_ids=verified_schedule_ids,
        schedule_completeness=schedule_completeness,
        schedule_completeness_uncertainty=schedule_completeness_uncertainty,
    )[0]


def _assemble_plan(
    context: Any,
    *,
    team_key: str,
    target_date: date,
    now: datetime | None,
    current_lineup: list[ContractAssignment] | None,
    date_games: dict[int, tuple[int | None, int]] | None,
    yahoo_eligible_positions: dict[int, tuple[str, ...] | None] | None,
    stale_date_schedule_ids: set[int] | None,
    schedule_collision_ids: set[int] | None,
    game_status_uncertainty: list[str] | None,
    verified_schedule_ids: set[int] | None = None,
    schedule_completeness: ScheduleCompletenessSummary | None = None,
    schedule_completeness_uncertainty: list[str] | None = None,
) -> tuple[LineupResponse, OptimizationResult]:
    now = now or datetime.now(timezone.utc)
    verified_schedule_ids = verified_schedule_ids or set()
    game_status_uncertainty = sorted(set(game_status_uncertainty or []))
    date_games = date_games or {}
    yahoo_eligible_positions = yahoo_eligible_positions or {}
    stale_date_schedule_ids = stale_date_schedule_ids or set()
    schedule_collision_ids = schedule_collision_ids or set()
    roster_ids = list(getattr(context, "roster_ids", []))
    players = getattr(context, "players", {})
    capacity = getattr(context, "roster_capacity", None)
    assignments = getattr(capacity, "assignments", []) if capacity else []
    roster_slot_by_id = {row.player_id: row.roster_slot for row in assignments}
    eligibility_known_by_id = {
        row.player_id: bool(getattr(row, "eligible_positions_known", False))
        for row in assignments
    }
    injury_ids = {
        row.player_id for row in assignments
        if row.slot_kind == "injury" or (row.roster_slot or "").upper() in INJURY_SLOTS
    }

    schedule_qualities: list[str] = []
    optimizer_players: list[LineupPlayer] = []
    contract_players: dict[str, Any] = {}
    unresolved_identity_reasons: list[str] = []
    for player_id in roster_ids:
        candidate = players.get(player_id)
        if candidate is None:
            continue
        internal_id = candidate.player_id
        identity_state = getattr(candidate, "identity_mapping_state", None)
        identity_unresolved = identity_state not in RESOLVED_IDENTITY_STATES
        schedule = getattr(candidate, "schedule", None)
        schedule_freshness = getattr(schedule, "freshness", "unknown")
        schedule_rows = getattr(schedule, "source_row_count", 0)
        completed = 0
        if identity_unresolved:
            schedule_state = "UNAVAILABLE"
            games = None
            unresolved_identity_reasons.append(
                f"{candidate.player_name}: unresolved identity mapping ({identity_state or 'UNKNOWN'}); date-schedule attribution is blocked."
            )
        elif internal_id in schedule_collision_ids:
            schedule_state = "UNAVAILABLE"
            games = None
        elif internal_id in stale_date_schedule_ids:
            schedule_state = "STALE"
            games = None
            completed = date_games.get(internal_id, (None, 0))[1]
        elif schedule_freshness == "stale":
            schedule_state = "STALE"
            games: int | None = None
        elif getattr(candidate, "mapping_diagnostic", "") in {
            "NBA_ID_UNMAPPED", "NBA_PLAYER_MISSING", "TEAM_MAPPING_MISSING",
        }:
            schedule_state = "UNAVAILABLE"
            games = None
        else:
            games, completed = date_games.get(internal_id, (None, 0))
            if internal_id in verified_schedule_ids:
                schedule_state = "COMPLETE"
            else:
                schedule_state = "PARTIAL" if schedule_rows or games or completed else "UNKNOWN"
        if schedule_state not in schedule_qualities:
            schedule_qualities.append(schedule_state)
        value = getattr(getattr(candidate, "ranking_value", None), "value", None)
        ranking = getattr(candidate, "ranking_value", None)
        season_evidence = getattr(candidate, "ros", None)
        season_quality = getattr(candidate, "data_quality", {}).get("ros")
        status_state = getattr(candidate, "decision_status_state", "UNKNOWN")
        persisted_positions = yahoo_eligible_positions.get(internal_id)
        position_values = (
            tuple(sorted(set(persisted_positions)))
            if internal_id in yahoo_eligible_positions and persisted_positions is not None
            else tuple(sorted(player_positions(candidate)))
            if eligibility_known_by_id.get(internal_id, False)
            else ()
        )
        optimizer_players.append(LineupPlayer(
            player_id=str(internal_id),
            player_name=candidate.player_name,
            positions=position_values,
            playable_games=games,
            historical_value=value,
            status_state=status_state,
            yahoo_status=getattr(candidate, "yahoo_status", None),
            injury_slot=internal_id in injury_ids,
            schedule_state=schedule_state,
            completed_games=completed,
            status_label=getattr(candidate, "status_label", None),
            status_detail=getattr(candidate, "status_detail", None),
            historical_value_detail=getattr(ranking, "label", ""),
            historical_value_state="available" if value is not None else "unavailable",
            historical_value_as_of=None,
            historical_fp_g=getattr(season_evidence, "value", None),
            historical_fp_g_state=getattr(season_quality, "state", "unavailable"),
            historical_fp_g_as_of=getattr(season_quality, "as_of", None),
        ))
        contract_players[str(internal_id)] = candidate

    optimizer_players.sort(key=lambda row: (row.player_id, row.player_name))
    # R-1: the saved Yahoo roster slots (the latest roster import; no future Yahoo lineup is persisted, so every
    # plan date uses them) only break exact ties of the primary objective.
    result: OptimizationResult = optimize_lineup(
        list(getattr(context, "slots", [])),
        optimizer_players,
        saved_slots={str(player_id): slot for player_id, slot in roster_slot_by_id.items()},
    )
    response_assignments = [_contract_assignment(item) for item in result.assignments]
    selected_ids = {row.player_id for row in result.assignments}
    bench: list[ContractAssignment] = []
    changes: list[SuggestedChange] = []
    for item in optimizer_players:
        if item.player_id in selected_ids:
            continue
        candidate = contract_players[item.player_id]
        slot = roster_slot_by_id.get(candidate.player_id)
        if candidate.player_id in injury_ids:
            slot = slot or "IL"
        else:
            slot = "BN"
        bench_item = _as_bench_assignment(item, str(slot))
        bench.append(bench_item)
        if item.playable_games and not item.injury_slot:
            changes.append(SuggestedChange(
                player_id=item.player_id,
                player_name=item.player_name,
                action="BENCH",
                reason=_bench_reason(item),
            ))
    for item in result.assignments:
        changes.append(SuggestedChange(
            player_id=item.player_id,
            player_name=item.player_name,
            action="START",
            slot=item.slot,
            reason="Exact roster-wide slot assignment under persisted Yahoo position eligibility.",
        ))

    source_freshness = {
        key: getattr(value, "as_of", None)
        for key, value in getattr(context, "quality", {}).items()
    }
    if "UNAVAILABLE" in schedule_qualities:
        schedule_coverage = "UNAVAILABLE"
    elif "STALE" in schedule_qualities:
        schedule_coverage = "STALE"
    elif "PARTIAL" in schedule_qualities or {"COMPLETE", "UNKNOWN"} <= set(schedule_qualities):
        schedule_coverage = "PARTIAL"
    elif schedule_qualities and set(schedule_qualities) == {"COMPLETE"}:
        schedule_coverage = "COMPLETE"
    else:
        schedule_coverage = "UNKNOWN"
    uncertainty = list(result.uncertainty)
    uncertainty.extend(unresolved_identity_reasons)
    uncertainty.extend(game_status_uncertainty)
    uncertainty.extend(schedule_completeness_uncertainty or [])
    if schedule_collision_ids:
        uncertainty.extend(
            f"{contract_players[str(internal_id)].player_name}: NBA player identity collision prevents reliable schedule mapping."
            for internal_id in sorted(schedule_collision_ids)
            if str(internal_id) in contract_players
        )
    if schedule_coverage in {"PARTIAL", "UNKNOWN", "STALE", "UNAVAILABLE"}:
        uncertainty.append(f"Schedule coverage is {schedule_coverage}; source completeness is not verified.")
    if result.unresolved_open_slot_count:
        uncertainty.append(
            f"{result.unresolved_open_slot_count} open starting slot(s) could be filled by a player whose schedule, "
            "eligibility or identity evidence is unknown; they are not confirmed opportunities."
        )
    if not getattr(context, "slots", []):
        raise slot_configuration_error(context)
    # V2.2: the shared Yahoo transaction eligibility and slot-coverage date (read-only; never changes assignments).
    transaction_eligibility = getattr(capacity, "transaction_eligibility", None) if capacity else None
    if transaction_eligibility is not None and transaction_eligibility.state != "CLEAR":
        uncertainty.append(
            f"Yahoo transaction eligibility: {transaction_eligibility.state} — "
            + ("; ".join(transaction_eligibility.reasons[:2]) or "roster evidence needs a Yahoo check.")
        )
    slot_assignment_as_of = getattr(capacity, "assignment_as_of", None) if capacity else None
    if not isinstance(slot_assignment_as_of, date):
        slot_assignment_as_of = None
    if slot_assignment_as_of is not None and slot_assignment_as_of < fantasy_date(now):
        uncertainty.append(
            f"Persisted slot assignments describe {slot_assignment_as_of.isoformat()}; lineup or IL changes made in "
            "Yahoo after that date are not reflected."
        )
    il_states = [
        LineupIlState(
            player_id=int(row.player_id),
            player_name=getattr(row, "player_name", None) or getattr(players.get(row.player_id), "player_name", None),
            roster_slot=row.roster_slot,
            il_state=row.il_state,
        )
        for row in assignments if getattr(row, "il_state", None)
    ]

    blockers = []
    blockers.extend(unresolved_identity_reasons)
    if schedule_collision_ids:
        blockers.append(
            "NBA player identity collision detected; collided roster identities are excluded from date schedule mapping."
        )
    if not response_assignments:
        blockers.append("No starting assignment is supported by both persisted position eligibility and date-specific schedule evidence.")
    response = LineupResponse(
        model_version=LINEUP_MODEL_VERSION,
        league_key=context.league.league_key,
        team_key=team_key,
        fantasy_date=target_date,
        generated_at=now,
        optimization_status=(
            "INCOMPLETE"
            if result.optimization_status == "INCOMPLETE"
            or schedule_coverage in {"UNKNOWN", "STALE", "UNAVAILABLE"}
            else "QUALIFIED"
            if result.optimization_status == "QUALIFIED" or uncertainty
            else "EXACT"
        ),
        objective=result.objective,
        current_lineup=current_lineup,
        current_lineup_state="DATE_SPECIFIC_SAVED_ASSIGNMENT" if current_lineup is not None else "UNAVAILABLE",
        recommended_starters=response_assignments,
        recommended_bench=bench,
        open_starting_slots=[
            OpenStartingSlot(slot=slot, reason=_open_slot_reason(slot, result.assignments))
            for slot in result.open_starting_slots
        ],
        suggested_changes=changes,
        known_playable_starts=result.known_playable_starts,
        confirmed_open_slot_count=result.confirmed_open_slot_count,
        unresolved_open_slot_count=result.unresolved_open_slot_count,
        known_value_total=result.known_value_total,
        value_complete=result.value_complete,
        schedule_coverage=schedule_coverage,
        schedule_completeness=schedule_completeness or ScheduleCompletenessSummary(),
        game_status_uncertainty=game_status_uncertainty,
        source_freshness=source_freshness,
        uncertainty=sorted(set(uncertainty)),
        blockers=blockers,
        limitations=list(PLAN_LIMITATIONS),
        transaction_eligibility=transaction_eligibility,
        il_states=il_states,
        slot_assignment_as_of=slot_assignment_as_of,
    )
    return response, result


def _contract_assignment(item: Any) -> ContractAssignment:
    explanations = list(item.reasons)
    return ContractAssignment(
        player_id=item.player_id,
        player_name=item.player_name,
        slot=item.slot,
        eligible_positions=list(item.positions),
        yahoo_status=item.yahoo_status,
        status_state=item.status_state,
        status_label=item.status_label,
        status_detail=item.status_detail,
        historical_fp_g=item.historical_fp_g,
        historical_fp_g_state=item.historical_fp_g_state,
        historical_fp_g_as_of=item.historical_fp_g_as_of,
        model_production_value=item.historical_value,
        model_production_label=item.historical_value_detail or "Historical production unavailable; no projection.",
        historical_value_detail=item.historical_value_detail,
        historical_value_state=item.historical_value_state,
        historical_value_as_of=item.historical_value_as_of,
        scheduled_opportunity_games=item.playable_games,
        valuation_label="HISTORICAL_FP_G" if item.historical_value is not None else "UNAVAILABLE_PROJECTION",
        schedule_state=item.schedule_state,
        known_scheduled_games=item.playable_games,
        completed_games=item.completed_games,
        uncertain=item.uncertain,
        explanation=explanations,
    )


def _as_bench_assignment(item: LineupPlayer, slot: str) -> ContractAssignment:
    return ContractAssignment(
        player_id=item.player_id,
        player_name=item.player_name,
        slot=slot,
        eligible_positions=list(item.positions),
        yahoo_status=item.yahoo_status,
        status_state=item.status_state,
        status_label=item.status_label,
        status_detail=item.status_detail,
        historical_fp_g=item.historical_fp_g,
        historical_fp_g_state=item.historical_fp_g_state,
        historical_fp_g_as_of=item.historical_fp_g_as_of,
        model_production_value=item.historical_value,
        model_production_label=item.historical_value_detail or "Historical production unavailable; no projection.",
        historical_value_detail=item.historical_value_detail,
        historical_value_state=item.historical_value_state,
        historical_value_as_of=item.historical_value_as_of,
        scheduled_opportunity_games=item.playable_games,
        valuation_label="HISTORICAL_FP_G" if item.historical_value is not None else "UNAVAILABLE_PROJECTION",
        schedule_state=item.schedule_state,
        known_scheduled_games=item.playable_games,
        completed_games=item.completed_games,
        uncertain=(
            item.playable_games is None
            or item.status_state in {"UNKNOWN", "UNCERTAIN", "NO_CURRENT_YAHOO_DESIGNATION"}
            or item.status_detail is not None
            or item.historical_value is None
        ),
        explanation=[
            "Not assigned to a starting slot by the exact roster-wide optimizer.",
            "IL occupants remain in their persisted injury slot and are never treated as starters."
            if item.injury_slot else "Bench recommendation is conditional on the persisted current roster.",
        ],
    )


async def load_schedule_rows(
    session: AsyncSession,
    nba_ids: Iterable[str],
    season: str,
    start: date,
    end: date,
) -> list[ScheduleRow]:
    """One batched read of player schedule rows joined to the source status of their NBA game."""
    ids = sorted(set(nba_ids))
    if not ids:
        return []
    home_team = aliased(NbaTeam)
    away_team = aliased(NbaTeam)
    rows = (await session.execute(
        select(
            PlayerSchedule.nba_player_id,
            PlayerSchedule.game_id,
            PlayerSchedule.game_date,
            PlayerSchedule.game_status,
            PlayerSchedule.imported_at,
            NbaGame.source_payload["gameStatus"],
            NbaGame.source_payload["postponedStatus"],
            NbaGame.game_status,
            NbaGame.game_date,
            PlayerSchedule.team_id,
            NbaGame.home_team_id,
            NbaGame.away_team_id,
            home_team.abbreviation,
            away_team.abbreviation,
            NbaGame.source_payload["gameDateTimeUTC"],
        )
        .join(NbaGame, NbaGame.game_id == PlayerSchedule.game_id)
        .outerjoin(home_team, home_team.nba_team_id == NbaGame.home_team_id)
        .outerjoin(away_team, away_team.nba_team_id == NbaGame.away_team_id)
        .where(
            PlayerSchedule.nba_player_id.in_(ids),
            PlayerSchedule.season == season,
            PlayerSchedule.game_date >= start,
            PlayerSchedule.game_date <= end,
        )
    )).all()
    return [ScheduleRow(*row) for row in rows]


def game_context(row: ScheduleRow) -> LineupGame:
    """Display-only game context from one persisted row; opponent only when the player's team matches a side."""
    player_team = row.player_team_id
    home_away = None
    opponent = None
    if player_team is not None and player_team == row.home_team_id and player_team != row.away_team_id:
        home_away, opponent = "HOME", row.away_team_abbreviation
    elif player_team is not None and player_team == row.away_team_id and player_team != row.home_team_id:
        home_away, opponent = "AWAY", row.home_team_abbreviation
    return LineupGame(
        game_id=row.game_id,
        game_date=row.game_date,
        home_team=row.home_team_abbreviation,
        away_team=row.away_team_abbreviation,
        opponent=opponent,
        home_away=home_away,
        status_label=row.game_status_text,
        tip_off_utc=_tipoff_instant(row.game_datetime_utc),
    )


def date_game_context(
    rows: Iterable[ScheduleRow],
    *,
    dates: list[date],
    nba_id_to_internal: dict[str, int],
    schedule_collision_ids: set[int],
) -> dict[date, dict[int, list[LineupGame]]]:
    """Per-date persisted regular-season games per roster player, for display only (sorted by game ID)."""
    window = set(dates)
    games: dict[date, dict[int, dict[str, LineupGame]]] = defaultdict(lambda: defaultdict(dict))
    for row in rows:
        if row.game_date not in window or row.nba_player_id not in nba_id_to_internal:
            continue
        internal_id = nba_id_to_internal[row.nba_player_id]
        if internal_id in schedule_collision_ids or not counts_for_fantasy_regular_season(row.game_id):
            continue
        games[row.game_date][internal_id].setdefault(row.game_id, game_context(row))
    return {
        day: {internal_id: [by_id[key] for key in sorted(by_id)] for internal_id, by_id in players.items()}
        for day, players in games.items()
    }


def schedule_row_status(row: ScheduleRow) -> GameStatusEvidence:
    """Classify a joined row; a player row that disagrees with its game record is unknown."""
    if row.game_record_date != row.game_date:
        return GameStatusEvidence(
            "UNKNOWN",
            "Player schedule date disagrees with the persisted NBA game record.",
            row.status_code, row.status_text, row.postponed_status,
        )
    if (row.status_text or "").strip() != (row.game_status_text or "").strip():
        return GameStatusEvidence(
            "UNKNOWN",
            "Player schedule status text disagrees with the persisted NBA game record.",
            row.status_code, row.status_text, row.postponed_status,
        )
    return classify_game_status(row.status_code, row.game_status_text, row.postponed_status)


def _tipoff_instant(value: Any) -> datetime | None:
    """A persisted gameDateTimeUTC only when it is a string parsing to a timezone-aware instant; else None."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        instant = datetime.fromisoformat(text)
    except ValueError:
        return None
    if instant.tzinfo is None or instant.utcoffset() is None:
        return None
    return instant.astimezone(timezone.utc)


def _aware(instant: datetime) -> datetime:
    return instant if instant.tzinfo is not None else instant.replace(tzinfo=timezone.utc)


def _eastern_status_text(tip: datetime) -> str:
    eastern = tip.astimezone(EASTERN)
    hour = eastern.hour % 12 or 12
    return f"{hour}:{eastern.minute:02d} {'am' if eastern.hour < 12 else 'pm'} ET"


def _today_tipoff_accepted(row: ScheduleRow, today: date, now: datetime) -> bool:
    """V2.2 DQ conditions for a today SCHEDULED row imported before the Pacific date; every failure is unknown."""
    tip = _tipoff_instant(row.game_datetime_utc)
    if tip is None or row.imported_at is None:
        return False
    imported = _aware(row.imported_at)
    return (
        _aware(now) < tip
        and imported < tip
        and tip - imported <= TODAY_TIPOFF_MAX_IMPORT_LEAD
        and tip.astimezone(PACIFIC).date() == today
        and tip.astimezone(EASTERN).date() == row.game_date
        and (row.game_status_text or "").strip() == _eastern_status_text(tip)
    )


def _tipped_at_or_before_import(row: ScheduleRow) -> bool:
    tip = _tipoff_instant(row.game_datetime_utc)
    return tip is not None and row.imported_at is not None and tip <= _aware(row.imported_at)


def _not_refreshed_note(name: Any, row: ScheduleRow) -> str:
    imported = _aware(row.imported_at).astimezone(timezone.utc).isoformat() if row.imported_at else "unknown"
    return (f"{name}: game status not refreshed since {imported}; postponements/reschedules after import "
        "not detected.")


def classify_date_schedules(
    rows: Iterable[ScheduleRow],
    *,
    dates: list[date],
    today: date,
    nba_id_to_internal: dict[str, int],
    roster_ids: Iterable[int],
    schedule_collision_ids: set[int],
    player_names: dict[int, str],
    manifest: TeamScheduleManifest | None = None,
    current_team_ids: dict[int, str] | None = None,
    now: datetime | None = None,
) -> dict[date, DateScheduleEvidence]:
    """Turn batched rows into per-date (scheduled, completed) counts with fail-closed status handling.

    With a COMPLETE team-schedule manifest and a verified current team, a date whose player rows exactly match the
    team's games is verified, a team off-day without rows is a verified zero, and any disagreement is unknown.
    Without them the Slice 3 result is unchanged.

    V2.2: with `now`, a today SCHEDULED row imported before the Pacific date counts only when
    `_today_tipoff_accepted` holds (labeled not refreshed since the import); a same-date import at or after the
    tip-off is unknown. Without `now` the previous stale handling is unchanged.
    """
    window = set(dates)
    row_game_ids: dict[date, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    scheduled: dict[date, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    completed: dict[date, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    unknown_status: dict[date, set[int]] = defaultdict(set)
    stale: dict[date, set[int]] = defaultdict(set)
    status_notes: dict[date, set[str]] = defaultdict(set)
    accepted_notes: dict[date, dict[int, str]] = defaultdict(dict)
    for row in rows:
        if row.game_date not in window or row.nba_player_id not in nba_id_to_internal:
            continue
        internal_id = nba_id_to_internal[row.nba_player_id]
        if not counts_for_fantasy_regular_season(row.game_id):
            continue
        row_game_ids[row.game_date][internal_id].add(row.game_id)
        status = schedule_row_status(row)
        if status.state == "FINAL" and row.game_date > today:
            status = GameStatusEvidence(
                "UNKNOWN",
                "A Final status on a future Pacific date contradicts the persisted schedule.",
                status.source_code, status.source_text, status.source_postponed_status,
            )
        if status.state in {"POSTPONED", "CANCELLED"}:
            continue
        if status.state == "FINAL":
            completed[row.game_date][internal_id].add(row.game_id)
        elif status.state == "SCHEDULED":
            if row.game_date == today and _schedule_imported_before_la_date(row.imported_at, row.game_date):
                if now is not None and _today_tipoff_accepted(row, today, now):
                    scheduled[row.game_date][internal_id].add(row.game_id)
                    accepted_notes[row.game_date].setdefault(
                        internal_id, _not_refreshed_note(player_names.get(internal_id, internal_id), row))
                else:
                    stale[row.game_date].add(internal_id)
            elif row.game_date == today and now is not None and _tipped_at_or_before_import(row):
                # Status 1 persisted after the tip-off already passed: the status is outdated, so unknown.
                stale[row.game_date].add(internal_id)
            else:
                scheduled[row.game_date][internal_id].add(row.game_id)
        else:
            unknown_status[row.game_date].add(internal_id)
            status_notes[row.game_date].add(
                f"{player_names.get(internal_id, internal_id)}: NBA game {row.game_id} status is unknown; {status.reason}"
            )
    evidence: dict[date, DateScheduleEvidence] = {}
    for target_date in dates:
        day = DateScheduleEvidence(
            stale_ids=set(stale[target_date]),
            game_status_uncertainty=sorted(status_notes[target_date]),
        )
        # A player with any stale or unknown row on the date stays unknown; its acceptance note is dropped.
        day.player_notes = {internal_id: note for internal_id, note in sorted(accepted_notes[target_date].items())
            if internal_id not in day.stale_ids and internal_id not in unknown_status[target_date]
            and internal_id not in schedule_collision_ids}
        day.completeness_notes.extend(day.player_notes.values())
        for internal_id in roster_ids:
            if internal_id in schedule_collision_ids:
                continue
            player_schedule = scheduled[target_date].get(internal_id)
            player_completed = completed[target_date].get(internal_id, set())
            if internal_id in day.stale_ids or internal_id in unknown_status[target_date]:
                day.date_games[internal_id] = (None, len(player_completed))
            elif player_schedule:
                day.date_games[internal_id] = (len(player_schedule), len(player_completed))
            elif player_completed:
                day.date_games[internal_id] = (0, len(player_completed))
        if manifest is not None and manifest.complete and current_team_ids:
            _verify_date_against_manifest(
                day,
                target_date=target_date,
                today=today,
                manifest=manifest,
                current_team_ids=current_team_ids,
                roster_ids=roster_ids,
                schedule_collision_ids=schedule_collision_ids,
                unknown_status_ids=unknown_status[target_date],
                row_game_ids=row_game_ids[target_date],
                player_names=player_names,
                now=now,
            )
        evidence[target_date] = day
    return evidence


def _verify_date_against_manifest(
    day: DateScheduleEvidence,
    *,
    target_date: date,
    today: date,
    manifest: TeamScheduleManifest,
    current_team_ids: dict[int, str],
    roster_ids: Iterable[int],
    schedule_collision_ids: set[int],
    unknown_status_ids: set[int],
    row_game_ids: dict[int, set[str]],
    player_names: dict[int, str],
    now: datetime | None = None,
) -> None:
    """Mark agreeing player dates verified (a team off-day without rows is a verified zero); disagreement is unknown.

    V2.2: with `now`, a today snapshot imported before the Pacific date is not blanket-skipped: a team without a
    game that date is a verified zero labeled with the import time, and a team with games needs player rows that
    passed the tip-off refinement (stale or unknown rows stay unknown, never zero)."""
    today_snapshot_stale = target_date == today and _schedule_imported_before_la_date(
        manifest.snapshot_imported_at, target_date,
    ) and now is None
    early_snapshot = now is not None and target_date == today and _schedule_imported_before_la_date(
        manifest.snapshot_imported_at, target_date,
    )
    for internal_id in roster_ids:
        team_id = current_team_ids.get(internal_id)
        if internal_id in schedule_collision_ids or team_id is None:
            continue
        if today_snapshot_stale:
            note = (
                f"The complete NBA team schedule was imported before the Pacific date {target_date}; "
                "zero-game days on that date are not verified."
            )
            if note not in day.completeness_notes:
                day.completeness_notes.append(note)
            continue
        if internal_id in day.stale_ids or internal_id in unknown_status_ids:
            continue
        team_ids = set(manifest.team_game_ids(team_id, target_date))
        player_ids = row_game_ids.get(internal_id, set())
        if team_ids == player_ids:
            if not team_ids:
                day.date_games[internal_id] = (0, 0)
                day.verified_ids.add(internal_id)
                if early_snapshot:
                    imported = _aware(manifest.snapshot_imported_at).astimezone(timezone.utc).isoformat()
                    note = (f"The complete NBA team schedule was imported before the Pacific date {target_date} "
                        f"({imported}); zero-game days on that date are not refreshed since the import, so games "
                        "added or rescheduled after it are not detected.")
                    if note not in day.completeness_notes:
                        day.completeness_notes.append(note)
            elif internal_id in day.date_games and day.date_games[internal_id][0] is not None:
                day.verified_ids.add(internal_id)
            else:
                # Every matching row was postponed or cancelled: the date stays unknown, never a zero.
                day.completeness_notes.append(
                    f"{player_names.get(internal_id, internal_id)}: team game(s) on {target_date} are postponed or "
                    "cancelled in the persisted schedule; schedule is unknown."
                )
            continue
        completed_count = day.date_games.get(internal_id, (None, 0))[1]
        day.date_games[internal_id] = (None, completed_count)
        day.completeness_notes.append(
            f"{player_names.get(internal_id, internal_id)}: persisted player schedule disagrees with the complete "
            f"NBA team schedule on {target_date}; schedule is unknown."
        )


def planning_window(today: date) -> list[date]:
    """The fixed conditional planning window: the Pacific fantasy date and the following 13 dates."""
    return [today + timedelta(days=offset) for offset in range(PLAN_WINDOW_DAYS)]


SETTINGS_FRESHNESS_POLICY = "24 hours"
# Adjective form for messages ("older than the 24-hour freshness policy"); the policy itself is unchanged.
SETTINGS_FRESHNESS_POLICY_ADJECTIVE = "24-hour"


def _iso(value: Any) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def slot_configuration_error(context: Any) -> HTTPException:
    """V2.3.1: the HTTP 409 raised when the waiver context has no usable starting slots, with its specific cause.

    Read-only explanation of the existing gate (still HTTP 409; the 24-hour settings freshness policy is unchanged):
    MISSING when no league settings import exists, INVALID when the persisted roster positions do not describe a
    usable starting-slot configuration (regardless of age), STALE when they do but the import is older than the
    freshness policy. No credentials or provider payloads are included.
    """
    quality = getattr(context, "quality", None) or {}
    settings = quality.get("settings")
    roster = quality.get("roster")
    settings_state = getattr(settings, "state", None)
    settings_as_of = _iso(getattr(settings, "as_of", None))
    if settings_state == "missing" or settings is None:
        code, field = "SLOT_SETTINGS_MISSING", "league_settings"
        message = ("No persisted Yahoo league settings import exists, so the starting-slot configuration is missing. "
                   "Import league settings before lineup analysis.")
    elif not getattr(context, "needs_slots", None):
        code, field = "SLOT_SETTINGS_INVALID", "league_settings.roster_positions"
        message = ("The persisted Yahoo roster positions do not describe a usable starting-slot configuration, "
                   "so lineup analysis cannot assign slots.")
    elif settings_state == "stale":
        code, field = "SLOT_SETTINGS_STALE", "league_settings.imported_at"
        message = (f"The saved Yahoo starting-slot settings are older than the {SETTINGS_FRESHNESS_POLICY_ADJECTIVE} freshness "
                   f"policy (imported {settings_as_of or 'at an unknown time'}), so lineup analysis is not run on them. "
                   "Refresh the Yahoo league settings import before relying on lineup advice.")
    else:
        code, field = "SLOT_SETTINGS_INVALID", "league_settings.roster_positions"
        message = "The persisted Yahoo starting-slot configuration could not be validated for lineup analysis."
    return HTTPException(409, {
        "code": code,
        "message": message,
        "field": field,
        "settings_state": settings_state,
        "settings_imported_at": settings_as_of,
        "roster_state": getattr(roster, "state", None),
        "roster_as_of": _iso(getattr(roster, "as_of", None)),
        "freshness_policy": SETTINGS_FRESHNESS_POLICY,
    })


async def _load_checked_context(session: AsyncSession, league_key: str, team_key: str) -> Any:
    context = await load_context(session, league_key, team_key, "this_week")
    if context.league.league_key != league_key:
        raise HTTPException(404, "Persisted Yahoo league was not found")
    if not context.slots:
        raise slot_configuration_error(context)
    return context


async def _load_roster_identity_rows(
    session: AsyncSession, league_key: str, team_key: str, context: Any,
) -> list[tuple]:
    """One roster/identity query; schedule rows are read separately in one batch. No per-player lookups."""
    if not context.roster_ids:
        return []
    return list((await session.execute(
        select(
            RosterEntry.player_identity_id,
            PlayerIdentity.nba_player_id,
            RosterEntry.source_payload,
        )
        .join(PlayerIdentity, PlayerIdentity.id == RosterEntry.player_identity_id)
        .where(
            RosterEntry.league_key == league_key,
            RosterEntry.team_key == team_key,
            RosterEntry.player_identity_id.in_(context.roster_ids),
        )
    )).all())


def _derive_lineup_inputs(context: Any, identity_rows: Iterable[tuple], season: str) -> LineupInputs:
    """Pure: identity mapping, NBA-ID collision detection and eligibility for exactly the given roster's rows."""
    identity_rows = list(identity_rows)
    resolved_identity_rows = []
    for row in identity_rows:
        internal_id, nba_id, _payload = row
        candidate = context.players.get(internal_id)
        if (
            candidate is not None
            and getattr(candidate, "identity_mapping_state", None) in RESOLVED_IDENTITY_STATES
        ):
            resolved_identity_rows.append(row)
    internal_ids_by_nba: dict[str, set[int]] = defaultdict(set)
    for internal_id, nba_id, _payload in resolved_identity_rows:
        if nba_id:
            internal_ids_by_nba[nba_id].add(internal_id)
    collided_nba_ids = {
        nba_id for nba_id, internal_ids in internal_ids_by_nba.items()
        if len(internal_ids) > 1
    }
    schedule_collision_ids = {
        internal_id
        for internal_id, nba_id, _payload in resolved_identity_rows
        if nba_id in collided_nba_ids
    }
    nba_id_to_internal = {
        nba_id: next(iter(internal_ids))
        for nba_id, internal_ids in internal_ids_by_nba.items()
        if nba_id not in collided_nba_ids
    }
    eligible_positions = {
        internal_id: eligible_positions_from_payload(payload)
        for internal_id, _nba_id, payload in identity_rows
    }
    return LineupInputs(
        context=context,
        eligible_positions=eligible_positions,
        nba_id_to_internal=nba_id_to_internal,
        schedule_collision_ids=schedule_collision_ids,
        query_nba_ids=set(nba_id_to_internal) | collided_nba_ids,
        season=season,
    )


async def _load_lineup_inputs(
    session: AsyncSession,
    league_key: str,
    team_key: str,
    today: date,
    *,
    context: Any = None,
) -> LineupInputs:
    if context is None:
        context = await _load_checked_context(session, league_key, team_key)
    identity_rows = await _load_roster_identity_rows(session, league_key, team_key, context)
    return _derive_lineup_inputs(context, identity_rows, _current_season(context.league.season, today))


def _classify_evidence(
    inputs: LineupInputs,
    rows: list[ScheduleRow],
    dates: list[date],
    today: date,
    now: datetime | None = None,
) -> dict[date, DateScheduleEvidence]:
    """Pure: the persisted schedule rows for exactly this roster's NBA IDs, classified per date."""
    subset = [row for row in rows if row.nba_player_id in inputs.query_nba_ids]
    evidence = classify_date_schedules(
        subset,
        dates=dates,
        today=today,
        nba_id_to_internal=inputs.nba_id_to_internal,
        roster_ids=list(inputs.context.roster_ids),
        schedule_collision_ids=inputs.schedule_collision_ids,
        player_names={
            internal_id: getattr(candidate, "player_name", str(internal_id))
            for internal_id, candidate in inputs.context.players.items()
        },
        manifest=inputs.manifest,
        current_team_ids=inputs.current_team_ids,
        now=now,
    )
    games_by_date = date_game_context(
        subset,
        dates=dates,
        nba_id_to_internal=inputs.nba_id_to_internal,
        schedule_collision_ids=inputs.schedule_collision_ids,
    )
    for target_date, day in evidence.items():
        day.player_games = games_by_date.get(target_date, {})
    return evidence


async def _load_date_evidence(
    session: AsyncSession,
    inputs: LineupInputs,
    dates: list[date],
    today: date,
    now: datetime | None = None,
) -> dict[date, DateScheduleEvidence]:
    rows = (
        await load_schedule_rows(session, inputs.query_nba_ids, inputs.season, dates[0], dates[-1])
        if inputs.query_nba_ids else []
    )
    if inputs.query_nba_ids:
        await _load_team_schedule_evidence(session, inputs)
    return _classify_evidence(inputs, rows, dates, today, now)


async def _load_team_schedule(
    session: AsyncSession, season: str, nba_ids: Iterable[str],
) -> tuple[TeamScheduleManifest, dict[str, tuple]]:
    """Two bounded SELECTs: the season's team-schedule manifest, then the persisted NBA team assignments."""
    manifest = await load_team_schedule_manifest(session, season)
    assignments = await load_nba_team_assignments(session, nba_ids)
    return manifest, assignments


def _apply_team_schedule(inputs: LineupInputs, manifest: TeamScheduleManifest, assignments: dict[str, tuple]) -> None:
    """Pure: verified current teams and completeness counts for exactly this roster's identities."""
    current_team_ids: dict[int, str] = {}
    for nba_id, internal_id in inputs.nba_id_to_internal.items():
        if internal_id in inputs.schedule_collision_ids:
            continue
        team_id, _reason = verify_current_team(manifest, *assignments.get(nba_id, (None, None, None)))
        if team_id is not None:
            current_team_ids[internal_id] = team_id
    roster_size = len(set(inputs.context.roster_ids))
    inputs.manifest = manifest
    inputs.current_team_ids = current_team_ids
    inputs.schedule_completeness = ScheduleCompletenessSummary(
        state=manifest.state,
        season=inputs.season,
        regular_season_games=manifest.regular_season_games,
        teams=manifest.teams,
        snapshot_imported_at=manifest.snapshot_imported_at,
        reasons=list(manifest.reasons),
        verified_team_assignments=len(current_team_ids),
        unverified_team_assignments=max(roster_size - len(current_team_ids), 0),
    )


async def _load_team_schedule_evidence(session: AsyncSession, inputs: LineupInputs) -> None:
    manifest, assignments = await _load_team_schedule(session, inputs.season, inputs.nba_id_to_internal)
    _apply_team_schedule(inputs, manifest, assignments)


def _assemble_date(
    inputs: LineupInputs,
    team_key: str,
    target_date: date,
    now: datetime,
    evidence: DateScheduleEvidence,
) -> tuple[LineupResponse, OptimizationResult]:
    """The single per-date path shared by the daily endpoint and every day of the 14-day plan."""
    response, result = _assemble_plan(
        inputs.context,
        team_key=team_key,
        target_date=target_date,
        now=now,
        current_lineup=None,
        date_games=evidence.date_games,
        yahoo_eligible_positions=inputs.eligible_positions,
        stale_date_schedule_ids=evidence.stale_ids,
        schedule_collision_ids=inputs.schedule_collision_ids,
        game_status_uncertainty=evidence.game_status_uncertainty,
        verified_schedule_ids=evidence.verified_ids,
        schedule_completeness=inputs.schedule_completeness,
        schedule_completeness_uncertainty=evidence.completeness_notes,
    )
    _attach_game_context(response, inputs, evidence)
    return response, result


def _attach_game_context(response: LineupResponse, inputs: LineupInputs, evidence: DateScheduleEvidence) -> None:
    """Add display-only persisted NBA team and game context after every decision has been made."""
    players = getattr(inputs.context, "players", {})
    for row in [*response.recommended_starters, *response.recommended_bench]:
        try:
            internal_id = int(row.player_id)
        except ValueError:
            continue
        candidate = players.get(internal_id)
        nba_team = getattr(candidate, "nba_team", None) if candidate is not None else None
        row.nba_team = nba_team if isinstance(nba_team, str) and nba_team.strip() else None
        row.games = [game.model_copy() for game in evidence.player_games.get(internal_id, [])]
        if internal_id in evidence.player_notes and row.known_scheduled_games is not None:
            row.schedule_note = evidence.player_notes[internal_id]
        elif row.games and row.known_scheduled_games is None:
            row.schedule_note = (
                f"Team game listed, but the player's participation on this date is not established "
                f"(schedule {row.schedule_state.lower()}); it is not counted as a start or as zero games."
            )


def _plan_one_day(
    inputs: LineupInputs,
    team_key: str,
    target_date: date,
    now: datetime,
    evidence: DateScheduleEvidence,
) -> LineupPlanDay:
    daily, result = _assemble_date(inputs, team_key, target_date, now, evidence)
    roster_rows = [*daily.recommended_starters, *daily.recommended_bench]
    bench_by_id = {row.player_id: row for row in daily.recommended_bench}
    benched = [
        BenchedOpportunity(
            player_id=player_id,
            player_name=bench_by_id[player_id].player_name,
            eligible_positions=list(bench_by_id[player_id].eligible_positions),
            known_scheduled_games=int(bench_by_id[player_id].known_scheduled_games or 0),
        )
        for player_id in result.unassigned_playable_ids
        if player_id in bench_by_id
    ]
    return LineupPlanDay(
        fantasy_date=target_date,
        optimization_status=daily.optimization_status,
        recommended_starters=daily.recommended_starters,
        recommended_bench=daily.recommended_bench,
        open_starting_slots=daily.open_starting_slots,
        known_playable_starts=daily.known_playable_starts,
        benched_players_with_games=benched,
        known_unstarted_games=sum(row.known_scheduled_games for row in benched),
        unfilled_starting_opportunities=len(daily.open_starting_slots),
        confirmed_open_slot_count=daily.confirmed_open_slot_count,
        unresolved_open_slot_count=daily.unresolved_open_slot_count,
        known_scheduled_games=sum(row.known_scheduled_games or 0 for row in roster_rows),
        players_with_unknown_schedule=sum(row.known_scheduled_games is None for row in roster_rows),
        historical_value_basis=daily.historical_value_basis,
        known_value_total=daily.known_value_total,
        value_complete=daily.value_complete,
        schedule_coverage=daily.schedule_coverage,
        game_status_uncertainty=daily.game_status_uncertainty,
        source_freshness=daily.source_freshness,
        uncertainty=daily.uncertainty,
        blockers=daily.blockers,
    )


async def get_lineup_analysis(
    session: AsyncSession,
    league_key: str,
    team_key: str,
    target_date: date,
    *,
    now: datetime | None = None,
) -> LineupResponse:
    now = now or datetime.now(timezone.utc)
    today = fantasy_date(now)
    validate_analysis_date(target_date, today)
    inputs = await _load_lineup_inputs(session, league_key, team_key, today)
    evidence = await _load_date_evidence(session, inputs, [target_date], today, now)
    return _assemble_date(inputs, team_key, target_date, now, evidence[target_date])[0]


async def get_lineup_plan(
    session: AsyncSession,
    league_key: str,
    team_key: str,
    *,
    now: datetime | None = None,
) -> LineupPlanResponse:
    """Conditional 14-day plan: one context load, one identity read, one batched schedule read and, when roster NBA
    IDs exist, one team-schedule manifest read and one NBA team-assignment read."""
    now = now or datetime.now(timezone.utc)
    today = fantasy_date(now)
    dates = planning_window(today)
    inputs = await _load_lineup_inputs(session, league_key, team_key, today)
    evidence = await _load_date_evidence(session, inputs, dates, today, now)
    days: list[LineupPlanDay] = []
    for target_date in dates:
        # Each exact assignment runs off the event loop; cancellation lands between dates.
        days.append(await asyncio.to_thread(
            _plan_one_day, inputs, team_key, target_date, now, evidence[target_date],
        ))
    statuses = [day.optimization_status for day in days]
    overall = (
        "INCOMPLETE" if "INCOMPLETE" in statuses
        else "QUALIFIED" if "QUALIFIED" in statuses
        else "EXACT"
    )
    by_status = {state: statuses.count(state) for state in ("EXACT", "QUALIFIED", "INCOMPLETE")}
    by_coverage: dict[str, int] = {}
    for day in days:
        by_coverage[day.schedule_coverage] = by_coverage.get(day.schedule_coverage, 0) + 1
    summary = LineupPlanSummary(
        days=len(days),
        days_by_optimization_status=by_status,
        days_by_schedule_coverage=by_coverage,
        total_known_playable_starts=sum(day.known_playable_starts for day in days),
        total_open_starting_slots=sum(day.unfilled_starting_opportunities for day in days),
        total_confirmed_open_slots=sum(day.confirmed_open_slot_count for day in days),
        total_unresolved_open_slots=sum(day.unresolved_open_slot_count for day in days),
        total_known_unstarted_games=sum(day.known_unstarted_games for day in days),
        days_with_open_starting_slots=[day.fantasy_date for day in days if day.open_starting_slots],
        days_with_confirmed_open_slots=[day.fantasy_date for day in days if day.confirmed_open_slot_count],
        days_with_unknown_game_status=[day.fantasy_date for day in days if day.game_status_uncertainty],
    )
    uncertainty = []
    if by_status["INCOMPLETE"]:
        uncertainty.append(
            f"{by_status['INCOMPLETE']} of {len(days)} dates are INCOMPLETE because required schedule, "
            "status or identity evidence is unknown."
        )
    if summary.total_unresolved_open_slots:
        uncertainty.append(
            f"{summary.total_unresolved_open_slots} open starting slots on "
            f"{sum(1 for day in days if day.unresolved_open_slot_count)} dates could be filled by a player whose "
            "schedule, eligibility or identity evidence is unknown; they are not confirmed opportunities."
        )
    if summary.days_with_unknown_game_status:
        uncertainty.append(
            f"{len(summary.days_with_unknown_game_status)} dates include NBA games with unverified status."
        )
    return LineupPlanResponse(
        league_key=inputs.context.league.league_key,
        team_key=team_key,
        generated_at=now,
        window_start=dates[0],
        window_end=dates[-1],
        overall_status=overall,
        objective=(
            "Per date: maximize known supported playable starting slots; then known historical-FP/G "
            "opportunity; then minimize uncertain assignments; then fewest changes from the saved Yahoo slots. "
            "Dates are independent and never summed."
        ),
        days=days,
        summary=summary,
        schedule_completeness=inputs.schedule_completeness or ScheduleCompletenessSummary(),
        source_freshness=days[0].source_freshness if days else {},
        uncertainty=uncertainty,
        blockers=sorted({blocker for day in days for blocker in day.blockers}),
        limitations=[*PLAN_LIMITATIONS, *PLAN_WINDOW_LIMITATIONS],
    )


SCENARIO_ROSTERED_CLASSES = frozenset({"ROSTERED_BY_MANAGER", "ROSTERED_BY_OTHER_TEAM"})
SCENARIO_LIMITATIONS = [
    "ROLLING WINDOW of Pacific dates from today; Yahoo matchup-week boundaries are not inferred.",
    "The scenario re-runs the existing per-date exact assignment with the roster minus the drop plus the add; "
    "it does not decide whether Yahoo accepts the move, whether the player is available or whether the move is worth making (see the waiver engine).",
    "The added player's free-agent or waiver state and claim timing are not verified; confirm in Yahoo.",
    "The added player starts in no injury slot; the dropped player's slot (including IL) is simply vacated. "
    "Future IL returns, further moves and acquisition limits are not modeled.",
    "Usable starts count only known supported starts; INCOMPLETE dates make totals known-evidence counts.",
    "The historical-rate estimate sums historical FP/G x known games for starters; it is not a projection.",
]


class _ScenarioContext:
    """The loaded waiver context with a substituted roster; every other attribute is the original."""

    def __init__(self, base: Any, roster_ids: list[int], roster_capacity: Any = None):
        self._base = base
        self.roster_ids = roster_ids
        if roster_capacity is not None:
            # V2.2 activate scenario: the capacity with the activated player moved out of the injury slot.
            self.roster_capacity = roster_capacity

    def __getattr__(self, name: str) -> Any:
        return getattr(self._base, name)

SINGLE_DATE_LIMITATION = (
    "SINGLE PACIFIC DATE; Yahoo matchup-week boundaries and transaction timing (add/drop effective date, "
    "waiver period, game locks) are not verified."
)


def _scenario_limitations(window: str) -> list[str]:
    if window in ("today", "tomorrow"):
        return [SINGLE_DATE_LIMITATION, *SCENARIO_LIMITATIONS[1:]]
    return SCENARIO_LIMITATIONS


def scenario_dates(today: date, season_year: int, window: str) -> list[date]:
    """Rolling Pacific dates from today through the waiver window end, clipped to the 14-day planning window.

    `today` and `tomorrow` are one Pacific date each (today, today + 1); both lie inside the planning window.
    """
    if window == "today":
        return [today]
    if window == "tomorrow":
        return [today + timedelta(days=1)]
    end = window_end_date(today, season_year, window)  # type: ignore[arg-type]
    return [day for day in planning_window(today) if day <= end]


def validate_scenario_players(context: Any, add_id: int, drop_id: int) -> None:
    if add_id == drop_id:
        raise HTTPException(422, "add_player_id and drop_player_id must differ")
    roster_ids = set(getattr(context, "roster_ids", []))
    if drop_id not in roster_ids:
        raise HTTPException(422, "drop_player_id is not on the configured team's persisted roster")
    candidate = getattr(context, "players", {}).get(add_id)
    if candidate is None:
        raise HTTPException(404, "add_player_id is not a persisted player identity in this league")
    if add_id in roster_ids or getattr(candidate, "availability_classification", None) in SCENARIO_ROSTERED_CLASSES:
        raise HTTPException(422, "add_player_id is on a league roster in the persisted roster snapshot")


async def _load_scenario_add_identities(
    session: AsyncSession, league_key: str, add_ids: list[int],
) -> list[tuple]:
    """One SELECT for every added player: NBA ID and persisted Yahoo eligibility; conflicting rows give unknowns."""
    rows = (await session.execute(
        select(LeaguePlayer.player_identity_id, PlayerIdentity.nba_player_id, LeaguePlayer.source_payload)
        .join(PlayerIdentity, PlayerIdentity.id == LeaguePlayer.player_identity_id)
        .where(LeaguePlayer.league_key == league_key, LeaguePlayer.player_identity_id.in_(add_ids))
    )).all()
    grouped: dict[int, list[tuple]] = defaultdict(list)
    for row in rows:
        grouped[row[0]].append(row)
    identities = []
    for add_id in add_ids:
        add_rows = grouped.get(add_id)
        if not add_rows:
            continue
        nba_ids = {row[1] for row in add_rows}
        positions = {eligible_positions_from_payload(row[2] or {}) for row in add_rows}
        payload = (add_rows[0][2] or {}) if len(positions) == 1 else {}
        identities.append((add_id, next(iter(nba_ids)) if len(nba_ids) == 1 else None, payload))
    return identities


def _scenario_inputs(
    context: Any,
    roster_rows: list[tuple],
    add_rows: dict[int, tuple],
    add_id: int,
    drop_id: int,
    season: str,
) -> LineupInputs:
    """Pure: inputs derived from exactly this pair's roster (roster - drop + add); other batch adds never enter."""
    rows = [row for row in roster_rows if row[0] != drop_id]
    if add_id in add_rows:
        rows.append(add_rows[add_id])
    return _derive_lineup_inputs(
        _ScenarioContext(context, _scenario_roster(context.roster_ids, add_id, drop_id)), rows, season,
    )


def _scenario_roster(roster_ids: Iterable[int], add_id: int, drop_id: int) -> list[int]:
    return [pid for pid in roster_ids if pid != drop_id] + [add_id]


def _value_evidence_reasons(target_date: date, side: str, plan: LineupPlanDay) -> list[str]:
    """The scenario value-complete rule (shared by the pair and activation estimates): one reason per failing plan."""
    if plan.optimization_status == "INCOMPLETE":
        return [f"{target_date} {side}: INCOMPLETE evidence (schedule, eligibility, status or identity)."]
    if not plan.value_complete or plan.known_value_total is None:
        return [f"{target_date} {side}: historical value is incomplete for a relevant player."]
    return []


def _starter_value_term(plan: LineupPlanDay, player_key: str) -> float | None:
    """One starter's own term of the existing known_value_total (historical value x known playable games);
    0.0 when he does not start, None when that term is not known."""
    row = next((row for row in plan.recommended_starters if row.player_id == player_key), None)
    if row is None:
        return 0.0
    if row.model_production_value is None or row.known_scheduled_games is None:
        return None
    return float(row.model_production_value) * row.known_scheduled_games


def assemble_scenario(
    inputs: LineupInputs,
    *,
    team_key: str,
    add_id: int,
    drop_id: int,
    window: str,
    dates: list[date],
    now: datetime,
    baseline_evidence: dict[date, DateScheduleEvidence],
    scenario_evidence: dict[date, DateScheduleEvidence],
    scenario_inputs: LineupInputs | None = None,
) -> LineupScenarioResponse:
    """Pure: each date through the existing `_plan_one_day` for the current roster and for roster - drop + add.
    `scenario_inputs` (identity, collisions, team verification derived from roster - drop + add only) is supplied
    by the service; when omitted the baseline identity inputs are reused (pure unit tests)."""
    context = inputs.context
    if scenario_inputs is None:
        scenario_inputs = LineupInputs(
            context=_ScenarioContext(context, _scenario_roster(context.roster_ids, add_id, drop_id)),
            eligible_positions=inputs.eligible_positions,
            nba_id_to_internal=inputs.nba_id_to_internal,
            schedule_collision_ids=inputs.schedule_collision_ids,
            query_nba_ids=inputs.query_nba_ids,
            season=inputs.season,
            manifest=inputs.manifest,
            current_team_ids=inputs.current_team_ids,
            schedule_completeness=inputs.schedule_completeness,
        )
    add_key, drop_key = str(add_id), str(drop_id)
    days: list[LineupScenarioDay] = []
    uncertainty: set[str] = set()
    blockers: set[str] = set()
    estimate_reasons: list[str] = []
    for target_date in dates:
        base = _plan_one_day(inputs, team_key, target_date, now, baseline_evidence[target_date])
        alt = _plan_one_day(scenario_inputs, team_key, target_date, now, scenario_evidence[target_date])
        uncertainty.update(alt.uncertainty)
        uncertainty.update(base.uncertainty)
        blockers.update(alt.blockers)
        blockers.update(base.blockers)
        for side, plan in (("current roster", base), ("scenario roster", alt)):
            estimate_reasons.extend(_value_evidence_reasons(target_date, side, plan))
        days.append(LineupScenarioDay(
            date=target_date,
            baseline_usable_starts=base.known_playable_starts,
            scenario_usable_starts=alt.known_playable_starts,
            baseline_scheduled_games=base.known_scheduled_games,
            scenario_scheduled_games=alt.known_scheduled_games,
            baseline_open_slots=len(base.open_starting_slots),
            scenario_open_slots=len(alt.open_starting_slots),
            baseline_confirmed_open_slots=base.confirmed_open_slot_count,
            scenario_confirmed_open_slots=alt.confirmed_open_slot_count,
            baseline_unknown_schedule_players=base.players_with_unknown_schedule,
            scenario_unknown_schedule_players=alt.players_with_unknown_schedule,
            baseline_status=base.optimization_status,
            scenario_status=alt.optimization_status,
            baseline_value_complete=base.value_complete,
            scenario_value_complete=alt.value_complete,
            baseline_value_total=base.known_value_total,
            scenario_value_total=alt.known_value_total,
            add_starts=any(row.player_id == add_key for row in alt.recommended_starters),
            drop_starts=any(row.player_id == drop_key for row in base.recommended_starters),
        ))
    incomplete_dates = [
        day.date for day in days if "INCOMPLETE" in (day.baseline_status, day.scenario_status)
    ]
    baseline_starts = sum(day.baseline_usable_starts for day in days)
    scenario_starts = sum(day.scenario_usable_starts for day in days)
    baseline_games = sum(day.baseline_scheduled_games for day in days)
    scenario_games = sum(day.scenario_scheduled_games for day in days)
    totals = LineupScenarioTotals(
        state="INCOMPLETE" if incomplete_dates else "COMPLETE",
        baseline_usable_starts=baseline_starts,
        scenario_usable_starts=scenario_starts,
        usable_starts_delta=scenario_starts - baseline_starts,
        baseline_scheduled_games=baseline_games,
        scenario_scheduled_games=scenario_games,
        scheduled_games_delta=scenario_games - baseline_games,
        add_usable_starts=sum(day.add_starts for day in days),
        drop_usable_starts=sum(day.drop_starts for day in days),
        incomplete_dates=incomplete_dates,
        reasons=(
            [f"{len(incomplete_dates)} of {len(days)} dates are INCOMPLETE; totals count known evidence only."]
            if incomplete_dates else []
        ),
    )
    if estimate_reasons or not days:
        estimate = HistoricalRateEstimate(
            state="NOT_ESTIMABLE",
            reasons=estimate_reasons or ["The window has no dates."],
        )
    else:
        baseline_value = sum(float(day.baseline_value_total) for day in days)  # type: ignore[arg-type]
        scenario_value = sum(float(day.scenario_value_total) for day in days)  # type: ignore[arg-type]
        estimate = HistoricalRateEstimate(
            state="AVAILABLE",
            baseline=round(baseline_value, 2),
            scenario=round(scenario_value, 2),
            delta=round(scenario_value - baseline_value, 2),
        )
    players = getattr(context, "players", {})
    add_candidate = players.get(add_id)
    drop_candidate = players.get(drop_id)
    return LineupScenarioResponse(
        league_key=context.league.league_key,
        team_key=team_key,
        generated_at=now,
        label=scenario_window_label(window),
        add_player_id=add_id,
        add_player_name=getattr(add_candidate, "player_name", str(add_id)),
        add_availability_classification=getattr(add_candidate, "availability_classification", None),
        drop_player_id=drop_id,
        drop_player_name=getattr(drop_candidate, "player_name", str(drop_id)),
        window=window,  # type: ignore[arg-type]
        window_start=dates[0],
        window_end=dates[-1],
        days=days,
        totals=totals,
        historical_rate_estimate=estimate,
        uncertainty=sorted(uncertainty),
        blockers=sorted(blockers),
        limitations=[*_scenario_limitations(window), *PLAN_LIMITATIONS],
    )


# --- V2.2 B4: hypothetical IL activation -------------------------------------------------------------------------
ACTIVATION_LIMITATIONS = [
    "ACTIVATION TIMING NOT VERIFIED: when Yahoo allows the player to leave the injury slot, and whether a drop is "
    "processed first, are not verified; confirm in Yahoo. Nothing is executed.",
    "The scenario re-runs the existing per-date exact assignment with the activated player on the bench (and the "
    "drop removed); the activated player's current Yahoo designation is assumed to hold on every date.",
    "A conditional start means the optimizer starts the activated player if he plays; a confirmed start also needs "
    "no current D, Q, GTD, O or unknown designation. Usable starts include conditional (uncertain-status) starts; "
    "they are labelled conditional and never counted as confirmed.",
    "The permanent-drop gate is the existing Phase 9 check in Rest of Week (no new math); it is not evaluated when "
    "the waiver comparison is unavailable.",
    "HISTORICAL-RATE SCENARIO ESTIMATE: the pair scenario's per-date known_value_total and value-complete rules. "
    "The confirmed figure (and the headline delta) excludes the activated player's conditional starts; the "
    "conditional figure includes them (GAME STATUS UNCERTAIN). The confirmed figure does not refill the slot he "
    "would leave empty, so it is conservative. Historical rate, not a projection.",
]
ACTIVATION_UNCONFIRMED_STATES = frozenset({"UNKNOWN", "UNCERTAIN", "EXCLUDED"})


def _injury_slot_ids(context: Any) -> set[int]:
    capacity = getattr(context, "roster_capacity", None)
    return {
        row.player_id for row in (getattr(capacity, "assignments", []) if capacity else [])
        if getattr(row, "slot_kind", None) == "injury" or (getattr(row, "roster_slot", None) or "").upper() in INJURY_SLOTS
    }


class ActivationError(HTTPException):
    """D-05: a 422 activation validation error with a typed `code` (NOT_ON_ROSTER, INVALID_DROP, NOT_IN_INJURY_SLOT,
    CAPACITY_UNDETERMINED, DROP_REQUIRED, DROP_NOT_ALLOWED) so every surface can render a clear typed state."""

    def __init__(self, code: str, detail: str):
        super().__init__(422, detail)
        self.code = code


def validate_activation(context: Any, activate_id: int, drop_id: int | None) -> None:
    """422 unless the activation is well formed: the activated player is in an injury slot, capacity is determined,
    and a drop is given exactly when every non-injury spot is full (never the activated or another IL player)."""
    roster_ids = set(getattr(context, "roster_ids", []))
    injury_ids = _injury_slot_ids(context)
    if activate_id not in roster_ids:
        raise ActivationError("NOT_ON_ROSTER", "activate player is not on the configured team's persisted roster")
    if drop_id is not None and drop_id == activate_id:
        raise ActivationError("INVALID_DROP", "The activated player is never the drop")
    if activate_id not in injury_ids:
        raise ActivationError("NOT_IN_INJURY_SLOT", "activate player is not in an injury slot in the persisted roster")
    capacity = getattr(context, "roster_capacity", None)
    open_spots = getattr(capacity, "open_roster_spots", None) if capacity else None
    if open_spots is None:
        raise ActivationError("CAPACITY_UNDETERMINED", "Roster capacity is undetermined; an activation cannot be evaluated")
    if drop_id is not None and drop_id not in roster_ids:
        raise ActivationError("INVALID_DROP", "drop player is not on the configured team's persisted roster")
    if drop_id is not None and drop_id in injury_ids:
        raise ActivationError("INVALID_DROP", "drop player occupies an injury slot; dropping that player does not free "
            "a non-injury roster spot")
    if open_spots <= 0 and drop_id is None:
        raise ActivationError("DROP_REQUIRED", "Every non-injury roster spot is full; activating this player requires a drop")
    if open_spots > 0 and drop_id is not None:
        raise ActivationError("DROP_NOT_ALLOWED",
            f"{open_spots} open non-injury roster spot(s) exist; an activation needs no drop")


class _ActivatedCapacity:
    """The base capacity with the activated player's assignment moved to the bench; everything else delegates."""

    def __init__(self, base: Any, activate_id: int):
        self._base = base
        rows = []
        for row in getattr(base, "assignments", []):
            if row.player_id == activate_id:
                row = copy.copy(row)
                row.roster_slot, row.slot_kind = "BN", "bench"
                if hasattr(row, "il_state"):
                    row.il_state = None
            rows.append(row)
        self.assignments = rows

    def __getattr__(self, name: str) -> Any:
        return getattr(self._base, name)


def _activation_context(context: Any, activate_id: int, drop_id: int | None) -> _ScenarioContext:
    roster = [pid for pid in context.roster_ids if pid != drop_id]
    return _ScenarioContext(context, roster, _ActivatedCapacity(context.roster_capacity, activate_id))


def activation_drop_gate(ctx: Any, activate_id: int, drop_id: int | None) -> ActivationDropGate:
    """The existing Phase 9 permanent-drop gate for (activated player, drop); no new math."""
    from app.features.waivers.explanation import permanent_drop_blocked
    from app.features.waivers.service import Context as WaiverContext, compare

    if drop_id is None:
        return ActivationDropGate(state="NOT_APPLICABLE", detail="No drop: an open non-injury spot is used.")
    if not isinstance(ctx, WaiverContext) or activate_id not in getattr(ctx, "players", {}):
        return ActivationDropGate(state="NOT_EVALUATED", detail="The waiver comparison context is unavailable.")
    try:
        option = compare(ctx, ctx.players[activate_id].model_copy(update={"eligible": True}), drop_id)
    except HTTPException as error:
        return ActivationDropGate(state="NOT_EVALUATED", detail=str(error.detail))
    if option.net_improvement is None:
        return ActivationDropGate(state="NOT_EVALUATED", detail=next(iter(option.reasons), "Comparison unavailable."))
    blocked = permanent_drop_blocked(option.explanation)
    check = option.explanation.permanent_drop if option.explanation is not None else None
    if blocked is not None:
        return ActivationDropGate(state="BLOCKED", detail=blocked.detail, check=blocked.detail,
            net_improvement=option.net_improvement)
    if check is not None:
        return ActivationDropGate(state="PASSED", detail=check.detail, check=check.detail,
            net_improvement=option.net_improvement)
    return ActivationDropGate(state="NOT_APPLICABLE", net_improvement=option.net_improvement,
        detail="The Phase 9 permanent-drop check applies only to a positive schedule-led pair in a weekly window.")


def assemble_activation_scenario(
    inputs: LineupInputs,
    *,
    team_key: str,
    activate_id: int,
    drop_id: int | None,
    window: str,
    dates: list[date],
    now: datetime,
    baseline_evidence: dict[date, DateScheduleEvidence],
    scenario_evidence: dict[date, DateScheduleEvidence],
    scenario_inputs: LineupInputs | None = None,
    drop_gate: ActivationDropGate | None = None,
) -> LineupActivationScenario:
    """Pure: each date through `_plan_one_day` for the current roster and for the roster with the activated player
    on the bench (minus the drop)."""
    context = inputs.context
    if scenario_inputs is None:
        scenario_inputs = LineupInputs(
            context=_activation_context(context, activate_id, drop_id),
            eligible_positions=inputs.eligible_positions,
            nba_id_to_internal=inputs.nba_id_to_internal,
            schedule_collision_ids=inputs.schedule_collision_ids,
            query_nba_ids=inputs.query_nba_ids,
            season=inputs.season,
            manifest=inputs.manifest,
            current_team_ids=inputs.current_team_ids,
            schedule_completeness=inputs.schedule_completeness,
        )
    players = getattr(context, "players", {})
    activated = players.get(activate_id)
    yahoo_status = getattr(activated, "yahoo_status", None)
    status_state = getattr(activated, "decision_status_state", None)
    confirmable = ((yahoo_status or "").upper() not in CONFIRMED_START_BLOCKING_STATUSES
        and status_state not in ACTIVATION_UNCONFIRMED_STATES)
    activate_key = str(activate_id)
    drop_key = str(drop_id) if drop_id is not None else None
    days: list[LineupActivationDay] = []
    uncertainty: set[str] = set()
    estimate_reasons: list[str] = []
    for target_date in dates:
        base = _plan_one_day(inputs, team_key, target_date, now, baseline_evidence[target_date])
        alt = _plan_one_day(scenario_inputs, team_key, target_date, now, scenario_evidence[target_date])
        uncertainty.update(base.uncertainty)
        uncertainty.update(alt.uncertainty)
        for side, plan in (("current roster", base), ("activation roster", alt)):
            estimate_reasons.extend(_value_evidence_reasons(target_date, side, plan))
        activated_value = _starter_value_term(alt, activate_key)
        if activated_value is None:
            estimate_reasons.append(f"{target_date} activation roster: the activated player's historical value "
                "term is unknown.")
        base_starters = [row.player_id for row in base.recommended_starters]
        alt_starters = {row.player_id for row in alt.recommended_starters}
        conditional = activate_key in alt_starters
        days.append(LineupActivationDay(
            date=target_date,
            baseline_usable_starts=base.known_playable_starts,
            scenario_usable_starts=alt.known_playable_starts,
            baseline_status=base.optimization_status,
            scenario_status=alt.optimization_status,
            activated_conditional_start=conditional,
            activated_confirmed_start=conditional and confirmable,
            benched_starters=sorted(int(pid) for pid in base_starters
                if pid not in alt_starters and pid != drop_key and pid.isdigit()),
            drop_started_baseline=drop_key is not None and drop_key in base_starters,
            baseline_value_total=base.known_value_total,
            scenario_value_total=alt.known_value_total,
            activated_value=activated_value,
        ))
    incomplete = [day.date for day in days if "INCOMPLETE" in (day.baseline_status, day.scenario_status)]
    baseline_starts = sum(day.baseline_usable_starts for day in days)
    scenario_starts = sum(day.scenario_usable_starts for day in days)
    reasons = [f"{len(incomplete)} of {len(days)} dates are INCOMPLETE; totals count known evidence only."] if incomplete else []
    if not confirmable:
        reasons.append(f"Current designation {yahoo_status or status_state or 'unknown'}: starts are conditional on "
            "playing; none is confirmed.")
    totals = LineupActivationTotals(
        state="INCOMPLETE" if incomplete else "COMPLETE",
        conditional_starts=sum(day.activated_conditional_start for day in days),
        confirmed_starts=sum(day.activated_confirmed_start for day in days),
        baseline_usable_starts=baseline_starts,
        scenario_usable_starts=scenario_starts,
        usable_starts_delta=scenario_starts - baseline_starts,
        benched_starter_dates=sum(bool(day.benched_starters) for day in days),
        incomplete_dates=incomplete,
        reasons=reasons,
    )
    if drop_gate is None:
        drop_gate = activation_drop_gate(context, activate_id, drop_id)
    status_label = None if confirmable else (
        f"GAME STATUS UNCERTAIN ({(yahoo_status or status_state or 'UNKNOWN').upper()})"
    )
    if estimate_reasons or not days:
        estimate = ActivationHistoricalRateEstimate(
            state="NOT_ESTIMABLE", status_label=status_label,
            reasons=list(dict.fromkeys(estimate_reasons)) or ["The window has no dates."],
        )
    else:
        baseline_value = sum(float(day.baseline_value_total) for day in days)  # type: ignore[arg-type]
        conditional_value = sum(float(day.scenario_value_total) for day in days)  # type: ignore[arg-type]
        uncertain_value = sum(float(day.activated_value) for day in days  # type: ignore[arg-type]
            if day.activated_conditional_start and not day.activated_confirmed_start)
        confirmed_value = conditional_value - uncertain_value
        estimate = ActivationHistoricalRateEstimate(
            state="AVAILABLE",
            baseline=round(baseline_value, 2),
            confirmed_estimate=round(confirmed_value, 2),
            conditional_estimate=round(conditional_value, 2),
            confirmed_delta=round(confirmed_value - baseline_value, 2),
            conditional_delta=round(conditional_value - baseline_value, 2),
            delta=round(confirmed_value - baseline_value, 2),
            activated_conditional_value=round(uncertain_value, 2),
            status_label=status_label,
        )
    dropped = players.get(drop_id) if drop_id is not None else None
    return LineupActivationScenario(
        team_key=team_key,
        generated_at=now,
        activate_player_id=activate_id,
        activate_player_name=getattr(activated, "player_name", str(activate_id)),
        activate_yahoo_status=yahoo_status,
        activate_status_state=status_state,
        drop_player_id=drop_id,
        drop_player_name=getattr(dropped, "player_name", None) if drop_id is not None else None,
        requires_drop=drop_id is not None,
        activation_timing=ACTIVATION_TIMING_NOT_VERIFIED,
        window=window,  # type: ignore[arg-type]
        window_start=dates[0],
        window_end=dates[-1],
        label=scenario_window_label(window),
        days=days,
        totals=totals,
        historical_rate_estimate=estimate,
        permanent_drop_gate=drop_gate,
        uncertainty=sorted(uncertainty),
        limitations=[*ACTIVATION_LIMITATIONS, *_scenario_limitations(window)[:1], *PLAN_LIMITATIONS],
    )


def parse_scenario_pairs(pairs: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not pairs:
        raise HTTPException(422, "At least one ADD:DROP pair is required")
    if len(pairs) > SCENARIO_BATCH_MAX_PAIRS:
        raise HTTPException(422, f"At most {SCENARIO_BATCH_MAX_PAIRS} ADD:DROP pairs are accepted per request")
    if len(set(pairs)) != len(pairs):
        raise HTTPException(422, "Duplicate ADD:DROP pairs are rejected; list each pair once")
    return [(int(add_id), int(drop_id)) for add_id, drop_id in pairs]


def parse_scenario_activations(activations: list[tuple[int, int | None]]) -> list[tuple[int, int | None]]:
    if not activations:
        raise HTTPException(422, "At least one activation is required")
    # MINOR-7: identical (activate, drop) requests are de-duplicated in order instead of rejected.
    unique = list(dict.fromkeys((int(a), int(d) if d is not None else None) for a, d in activations))
    if len(unique) > SCENARIO_BATCH_MAX_PAIRS:
        raise HTTPException(422, f"At most {SCENARIO_BATCH_MAX_PAIRS} activations are accepted")
    return unique


async def get_lineup_scenarios(
    session: AsyncSession,
    league_key: str,
    team_key: str,
    *,
    pairs: list[tuple[int, int]],
    window: str = "this_week",
    now: datetime | None = None,
    activations: list[tuple[int, int | None]] | None = None,
) -> LineupScenarioBatchResponse:
    """Read-only batch: ONE context load and the same bounded SELECTs as a single scenario for up to five pairs and
    activations in total. Each valid entry reuses the per-date assembly; invalid entries return their error inline."""
    activations = parse_scenario_activations(activations) if activations else []
    pairs = parse_scenario_pairs(pairs) if pairs or not activations else []
    if len(pairs) + len(activations) > SCENARIO_BATCH_MAX_PAIRS:
        raise HTTPException(422, f"At most {SCENARIO_BATCH_MAX_PAIRS} pairs and activations are accepted in total per request")
    now = now or datetime.now(timezone.utc)
    today = fantasy_date(now)
    context = await _load_checked_context(session, league_key, team_key)
    dates = scenario_dates(today, context.league.season or today.year, window)
    errors: dict[tuple[int, int], ScenarioPairError] = {}
    for pair in pairs:
        try:
            validate_scenario_players(context, *pair)
        except HTTPException as error:
            errors[pair] = ScenarioPairError(status_code=error.status_code, detail=str(error.detail))
    valid = [pair for pair in pairs if pair not in errors]
    scenarios: dict[tuple[int, int], LineupScenarioResponse] = {}
    activation_errors: dict[tuple[int, int | None], ScenarioPairError] = {}
    for entry in activations:
        try:
            validate_activation(context, *entry)
        except HTTPException as error:
            # D-05: the batch stays HTTP 200; each invalid entry carries a typed code.
            activation_errors[entry] = ScenarioPairError(status_code=error.status_code, detail=str(error.detail),
                code=getattr(error, "code", "VALIDATION_ERROR"))
    valid_activations = [entry for entry in activations if entry not in activation_errors]
    activation_results: dict[tuple[int, int | None], LineupActivationScenario] = {}
    if valid or valid_activations:
        season = _current_season(context.league.season, today)
        # Shared reads (roster identity, ONE add-identity read, ONE schedule read, manifest, team assignments);
        # every mapping below is derived separately per roster so pairs never influence each other or the baseline.
        roster_rows = await _load_roster_identity_rows(session, league_key, team_key, context)
        add_rows = {
            row[0]: row
            for row in (await _load_scenario_add_identities(session, league_key, sorted({a for a, _d in valid}))
                if valid else [])
        }
        baseline = _derive_lineup_inputs(context, roster_rows, season)
        pair_inputs = {
            (add_id, drop_id): _scenario_inputs(context, roster_rows, add_rows, add_id, drop_id, season)
            for add_id, drop_id in valid
        }
        query_nba_ids = set(baseline.query_nba_ids).union(
            *(inputs.query_nba_ids for inputs in pair_inputs.values())
        )
        rows = (
            await load_schedule_rows(session, query_nba_ids, season, dates[0], dates[-1])
            if query_nba_ids else []
        )
        team_schedule = None
        if query_nba_ids:
            mapped_nba_ids = set(baseline.nba_id_to_internal).union(
                *(inputs.nba_id_to_internal for inputs in pair_inputs.values())
            )
            team_schedule = await _load_team_schedule(session, season, mapped_nba_ids)

        def prepare(inputs: LineupInputs) -> dict[date, DateScheduleEvidence]:
            # Same as `_load_date_evidence`: team verification only when this roster has NBA IDs to read.
            if inputs.query_nba_ids and team_schedule is not None:
                _apply_team_schedule(inputs, *team_schedule)
            return _classify_evidence(inputs, rows, dates, today, now)

        def prepare_baseline() -> None:
            if baseline.query_nba_ids and team_schedule is not None:
                _apply_team_schedule(baseline, *team_schedule)

        # CPU work runs off the event loop; cancellation lands between the baseline and each pair.
        await asyncio.to_thread(prepare_baseline)

        def run_pair(add_id: int, drop_id: int) -> LineupScenarioResponse:
            scenario_inputs = pair_inputs[(add_id, drop_id)]
            return assemble_scenario(
                baseline,
                team_key=team_key,
                add_id=add_id,
                drop_id=drop_id,
                window=window,
                dates=dates,
                now=now,
                # Fresh baseline evidence per pair (never shared mutable state between pairs).
                baseline_evidence=_classify_evidence(baseline, rows, dates, today, now),
                scenario_evidence=prepare(scenario_inputs),
                scenario_inputs=scenario_inputs,
            )

        for add_id, drop_id in valid:
            scenarios[(add_id, drop_id)] = await asyncio.to_thread(run_pair, add_id, drop_id)

        def run_activation(activate_id: int, drop_id: int | None) -> LineupActivationScenario:
            # Roster minus the drop only (the activated player is already on it): identity, collisions and team
            # verification derive from exactly that roster, as for a pair.
            scenario_inputs = _derive_lineup_inputs(
                _activation_context(context, activate_id, drop_id),
                [row for row in roster_rows if row[0] != drop_id], season,
            )
            return assemble_activation_scenario(
                baseline,
                team_key=team_key,
                activate_id=activate_id,
                drop_id=drop_id,
                window=window,
                dates=dates,
                now=now,
                baseline_evidence=_classify_evidence(baseline, rows, dates, today, now),
                scenario_evidence=prepare(scenario_inputs),
                scenario_inputs=scenario_inputs,
            )

        for activate_id, drop_id in valid_activations:
            activation_results[(activate_id, drop_id)] = await asyncio.to_thread(run_activation, activate_id, drop_id)
    capacity = getattr(context, "roster_capacity", None)
    return LineupScenarioBatchResponse(
        league_key=context.league.league_key,
        team_key=team_key,
        generated_at=now,
        window=window,  # type: ignore[arg-type]
        window_start=dates[0],
        window_end=dates[-1],
        label=scenario_window_label(window),
        results=[
            LineupScenarioPairResult(
                add_player_id=add_id,
                drop_player_id=drop_id,
                status="ERROR" if (add_id, drop_id) in errors else "OK",
                scenario=scenarios.get((add_id, drop_id)),
                error=errors.get((add_id, drop_id)),
            )
            for add_id, drop_id in pairs
        ],
        activations=[
            LineupActivationResult(
                activate_player_id=activate_id,
                drop_player_id=drop_id,
                status="ERROR" if (activate_id, drop_id) in activation_errors else "OK",
                scenario=activation_results.get((activate_id, drop_id)),
                error=activation_errors.get((activate_id, drop_id)),
            )
            for activate_id, drop_id in activations
        ],
        transaction_eligibility=getattr(capacity, "transaction_eligibility", None) if capacity else None,
    )


async def get_lineup_scenario(
    session: AsyncSession,
    league_key: str,
    team_key: str,
    *,
    add_player_id: int,
    drop_player_id: int,
    window: str = "this_week",
    now: datetime | None = None,
) -> LineupScenarioResponse:
    """Read-only single pair: the batch path with one pair; a validation error is raised as the HTTP error."""
    if add_player_id == drop_player_id:
        raise HTTPException(422, "add_player_id and drop_player_id must differ")
    batch = await get_lineup_scenarios(
        session, league_key, team_key, pairs=[(add_player_id, drop_player_id)], window=window, now=now,
    )
    result = batch.results[0]
    if result.error is not None:
        raise HTTPException(result.error.status_code, result.error.detail)
    assert result.scenario is not None
    return result.scenario


def configured_league_key(team_key: str) -> str:
    """The league key is the configured team key's prefix before '.t.'."""
    league_key, separator, _team = team_key.rpartition(".t.")
    if not separator or not league_key:
        raise HTTPException(409, "Configured analysis team key is not a Yahoo team key.")
    return league_key


async def get_lineup_context(
    session: AsyncSession,
    team_key: str,
    *,
    now: datetime | None = None,
) -> LineupContextResponse:
    """Read-only: one SELECT of persisted league and team names; no provider call, no write."""
    league_key = configured_league_key(team_key)
    row = (await session.execute(
        select(League.league_name, FantasyTeam.team_name, Team.team_name)
        .select_from(League)
        .outerjoin(FantasyTeam, (FantasyTeam.league_key == League.league_key) & (FantasyTeam.team_key == team_key))
        .outerjoin(Team, (Team.league_key == League.league_key) & (Team.team_key == team_key))
        .where(League.league_key == league_key)
    )).first()
    league_name, fantasy_team_name, team_name = row if row is not None else (None, None, None)
    return LineupContextResponse(
        league_key=league_key,
        team_key=team_key,
        team_name=fantasy_team_name or team_name,
        league_name=league_name,
        pacific_today=fantasy_date(now),
    )


def _current_season(season_year: int | None, today: date) -> str:
    year = season_year or today.year
    return f"{year}-{str(year + 1)[-2:]}"
