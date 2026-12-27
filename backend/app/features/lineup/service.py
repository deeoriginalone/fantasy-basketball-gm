"""Read-only loading and assembly for the daily lineup plan and the conditional 14-day plan."""

import asyncio
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.lineup.contracts import (
    LINEUP_MODEL_VERSION,
    PLAN_WINDOW_DAYS,
    BenchedOpportunity,
    LineupAssignment as ContractAssignment,
    LineupPlanDay,
    LineupPlanResponse,
    LineupPlanSummary,
    LineupResponse,
    OpenStartingSlot,
    ScheduleCompletenessSummary,
    SuggestedChange,
)
from app.features.lineup.optimizer import LineupPlayer, OptimizationResult, optimize_lineup
from app.features.nba.models import NbaGame, PlayerSchedule
from app.features.players.models import PlayerIdentity, RosterEntry
from app.features.waivers.capacity import INJURY_SLOTS, eligible_positions_from_payload, player_positions
from app.features.waivers.contracts import RESOLVED_IDENTITY_STATES
from app.features.waivers.service import load_context
from app.services.nba.game_eligibility import counts_for_fantasy_regular_season
from app.services.nba.game_status import GameStatusEvidence, classify_game_status
from app.services.nba.schedule_completeness import (
    TeamScheduleManifest,
    load_nba_team_assignments,
    load_team_schedule_manifest,
    verify_current_team,
)

PACIFIC = ZoneInfo("America/Los_Angeles")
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
    "Only a today schedule row imported before the Pacific date is marked stale; later dates rely on the "
    "persisted import and can change before game day.",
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


@dataclass
class DateScheduleEvidence:
    """Per-date input to `_assemble_date`; a roster player absent from `date_games` has unknown games."""

    date_games: dict[int, tuple[int | None, int]] = field(default_factory=dict)
    stale_ids: set[int] = field(default_factory=set)
    game_status_uncertainty: list[str] = field(default_factory=list)
    # Slice 4: players whose date schedule agrees with a complete team schedule and verified current team.
    verified_ids: set[int] = field(default_factory=set)
    completeness_notes: list[str] = field(default_factory=list)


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
    result: OptimizationResult = optimize_lineup(list(getattr(context, "slots", [])), optimizer_players)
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
                reason="The exact assignment preferred other supported players or this player could not fill an open eligible slot.",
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
        raise HTTPException(409, "Persisted Yahoo starting-slot configuration is unavailable or invalid.")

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
            OpenStartingSlot(
                slot=slot,
                reason="No supported player has a persisted, date-specific regular-season game and matching Yahoo eligibility.",
            )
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
        )
        .join(NbaGame, NbaGame.game_id == PlayerSchedule.game_id)
        .where(
            PlayerSchedule.nba_player_id.in_(ids),
            PlayerSchedule.season == season,
            PlayerSchedule.game_date >= start,
            PlayerSchedule.game_date <= end,
        )
    )).all()
    return [ScheduleRow(*row) for row in rows]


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
) -> dict[date, DateScheduleEvidence]:
    """Turn batched rows into per-date (scheduled, completed) counts with fail-closed status handling.

    With a COMPLETE team-schedule manifest and a verified current team, a date whose player rows exactly match the
    team's games is verified, a team off-day without rows is a verified zero, and any disagreement is unknown.
    Without them the Slice 3 result is unchanged.
    """
    window = set(dates)
    row_game_ids: dict[date, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    scheduled: dict[date, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    completed: dict[date, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    unknown_status: dict[date, set[int]] = defaultdict(set)
    stale: dict[date, set[int]] = defaultdict(set)
    status_notes: dict[date, set[str]] = defaultdict(set)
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
) -> None:
    """Mark agreeing player dates verified (a team off-day without rows is a verified zero); disagreement is unknown."""
    today_snapshot_stale = target_date == today and _schedule_imported_before_la_date(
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


async def _load_lineup_inputs(
    session: AsyncSession,
    league_key: str,
    team_key: str,
    today: date,
) -> LineupInputs:
    context = await load_context(session, league_key, team_key, "this_week")
    if context.league.league_key != league_key:
        raise HTTPException(404, "Persisted Yahoo league was not found")
    if not context.slots:
        raise HTTPException(409, "Persisted Yahoo starting-slot configuration is unavailable or invalid.")

    # One roster/identity query; schedule rows are read separately in one batch. No per-player lookups.
    identity_rows = (await session.execute(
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
    )).all() if context.roster_ids else []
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
        season=_current_season(context.league.season, today),
    )


async def _load_date_evidence(
    session: AsyncSession,
    inputs: LineupInputs,
    dates: list[date],
    today: date,
) -> dict[date, DateScheduleEvidence]:
    rows = (
        await load_schedule_rows(session, inputs.query_nba_ids, inputs.season, dates[0], dates[-1])
        if inputs.query_nba_ids else []
    )
    if inputs.query_nba_ids:
        await _load_team_schedule_evidence(session, inputs)
    return classify_date_schedules(
        rows,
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
    )


async def _load_team_schedule_evidence(session: AsyncSession, inputs: LineupInputs) -> None:
    """Two bounded SELECTs: the season's team-schedule manifest, then the roster's persisted NBA team assignments."""
    manifest = await load_team_schedule_manifest(session, inputs.season)
    assignments = await load_nba_team_assignments(session, inputs.nba_id_to_internal)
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


def _assemble_date(
    inputs: LineupInputs,
    team_key: str,
    target_date: date,
    now: datetime,
    evidence: DateScheduleEvidence,
) -> tuple[LineupResponse, OptimizationResult]:
    """The single per-date path shared by the daily endpoint and every day of the 14-day plan."""
    return _assemble_plan(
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
    evidence = await _load_date_evidence(session, inputs, [target_date], today)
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
    evidence = await _load_date_evidence(session, inputs, dates, today)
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
            "opportunity; then minimize uncertain assignments. Dates are independent and never summed."
        ),
        days=days,
        summary=summary,
        schedule_completeness=inputs.schedule_completeness or ScheduleCompletenessSummary(),
        source_freshness=days[0].source_freshness if days else {},
        uncertainty=uncertainty,
        blockers=sorted({blocker for day in days for blocker in day.blockers}),
        limitations=[*PLAN_LIMITATIONS, *PLAN_WINDOW_LIMITATIONS],
    )


def _current_season(season_year: int | None, today: date) -> str:
    year = season_year or today.year
    return f"{year}-{str(year + 1)[-2:]}"
