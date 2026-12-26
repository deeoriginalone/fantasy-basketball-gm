"""Read-only loading and assembly for the daily lineup plan."""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.lineup.contracts import (
    LINEUP_MODEL_VERSION,
    LineupAssignment as ContractAssignment,
    LineupResponse,
    OpenStartingSlot,
    SuggestedChange,
)
from app.features.lineup.optimizer import LineupPlayer, OptimizationResult, optimize_lineup
from app.features.nba.models import PlayerSchedule
from app.features.players.models import PlayerIdentity, RosterEntry
from app.features.waivers.capacity import INJURY_SLOTS, eligible_positions_from_payload, player_positions
from app.features.waivers.contracts import RESOLVED_IDENTITY_STATES
from app.features.waivers.service import load_context
from app.services.nba.game_eligibility import counts_for_fantasy_regular_season

PACIFIC = ZoneInfo("America/Los_Angeles")
PLAN_LIMITATIONS = [
    "This is a conditional, read-only plan from the currently persisted roster; it is not saved to Yahoo.",
    "Yahoo lineup-lock, game-time lock, and date-specific eligibility semantics are not verified.",
    "Yahoo player status is not a medical-health guarantee; unknown status remains unknown.",
    "NBA schedule evidence has no verified completeness manifest. A missing row is not a zero-game finding.",
    "Historical fantasy points per game are not a future-points projection; actual recorded points are not forecast.",
    "No Yahoo or NBA provider is contacted, and no lineup or fantasy transaction is executed.",
]


def _lineup_schedulable_status(status: str | None) -> bool:
    """Accept only the exact persisted status label with supported scheduled semantics."""
    text = (status or "").strip().lower()
    return text == "scheduled"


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
    if target_date < current or target_date > current + timedelta(days=13):
        raise HTTPException(422, "date must be from today through 13 days ahead in America/Los_Angeles")


def build_plan(
    context: Any,
    *,
    team_key: str,
    target_date: date,
    now: datetime | None = None,
    current_lineup: list[ContractAssignment] | None = None,
    date_games: dict[int, tuple[int, int]] | None = None,
    yahoo_eligible_positions: dict[int, tuple[str, ...] | None] | None = None,
    stale_date_schedule_ids: set[int] | None = None,
    schedule_collision_ids: set[int] | None = None,
) -> LineupResponse:
    """Translate the existing waiver context to a conditional daily assignment.

    `date_games` maps internal player IDs to (supported scheduled games, completed games) loaded in
    one date-scoped batch. `None` for a player's scheduled count means the absence is unknown.
    """
    now = now or datetime.now(timezone.utc)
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
    elif "PARTIAL" in schedule_qualities:
        schedule_coverage = "PARTIAL"
    elif "UNAVAILABLE" in schedule_qualities:
        schedule_coverage = "UNAVAILABLE"
    else:
        schedule_coverage = "UNKNOWN"
    uncertainty = list(result.uncertainty)
    uncertainty.extend(unresolved_identity_reasons)
    if schedule_collision_ids:
        uncertainty.extend(
            f"{contract_players[str(internal_id)].player_name}: NBA player identity collision prevents reliable schedule mapping."
            for internal_id in sorted(schedule_collision_ids)
            if str(internal_id) in contract_players
        )
    if schedule_coverage in {"PARTIAL", "UNKNOWN", "STALE", "UNAVAILABLE"}:
        uncertainty.append(f"Schedule coverage is {schedule_coverage}; source completeness is not verified.")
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
    return LineupResponse(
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
        known_value_total=result.known_value_total,
        value_complete=result.value_complete,
        schedule_coverage=schedule_coverage,
        source_freshness=source_freshness,
        uncertainty=sorted(set(uncertainty)),
        blockers=blockers,
        limitations=list(PLAN_LIMITATIONS),
    )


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


async def get_lineup_analysis(
    session: AsyncSession,
    league_key: str,
    team_key: str,
    target_date: date,
) -> LineupResponse:
    today = fantasy_date()
    validate_analysis_date(target_date, today)
    context = await load_context(session, league_key, team_key, "this_week")
    if context.league.league_key != league_key:
        raise HTTPException(404, "Persisted Yahoo league was not found")
    if not context.slots:
        raise HTTPException(409, "Persisted Yahoo starting-slot configuration is unavailable or invalid.")

    # One roster/identity query plus one batched date query; no per-player lookups and no writes.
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
    date_games: dict[int, tuple[int, int]] = {}
    stale_date_schedule_ids: set[int] = set()
    nba_ids_for_query = set(nba_id_to_internal) | collided_nba_ids
    if nba_ids_for_query:
        schedule_rows = (await session.execute(
            select(
                PlayerSchedule.nba_player_id,
                PlayerSchedule.game_id,
                PlayerSchedule.game_status,
                PlayerSchedule.imported_at,
            ).where(
                PlayerSchedule.nba_player_id.in_(list(nba_ids_for_query)),
                PlayerSchedule.season == _current_season(context.league.season, today),
                PlayerSchedule.game_date == target_date,
            )
        )).all()
        scheduled: dict[int, set[str]] = defaultdict(set)
        completed: dict[int, set[str]] = defaultdict(set)
        unknown_status: set[int] = set()
        for nba_id, game_id, status, imported_at in schedule_rows:
            if nba_id not in nba_id_to_internal:
                continue
            internal_id = nba_id_to_internal[nba_id]
            if not counts_for_fantasy_regular_season(game_id):
                continue
            text = (status or "").strip().lower()
            if text in {"postponed", "cancelled", "canceled"}:
                continue
            if text == "final":
                completed[internal_id].add(game_id)
            elif _lineup_schedulable_status(status):
                if (
                    target_date == today
                    and _schedule_imported_before_la_date(imported_at, target_date)
                ):
                    stale_date_schedule_ids.add(internal_id)
                else:
                    scheduled[internal_id].add(game_id)
            else:
                unknown_status.add(internal_id)
        for internal_id in context.roster_ids:
            if internal_id in schedule_collision_ids:
                continue
            player_schedule = scheduled.get(internal_id)
            player_completed = completed.get(internal_id, set())
            if internal_id in stale_date_schedule_ids:
                date_games[internal_id] = (None, len(player_completed))
            elif internal_id in unknown_status:
                date_games[internal_id] = (None, len(player_completed))
            elif player_schedule:
                date_games[internal_id] = (len(player_schedule), len(player_completed))
            elif player_completed:
                date_games[internal_id] = (0, len(player_completed))

    return build_plan(
        context,
        team_key=team_key,
        target_date=target_date,
        now=datetime.now(timezone.utc),
        current_lineup=None,
        date_games=date_games,
        yahoo_eligible_positions=eligible_positions,
        stale_date_schedule_ids=stale_date_schedule_ids,
        schedule_collision_ids=schedule_collision_ids,
    )


def _current_season(season_year: int | None, today: date) -> str:
    year = season_year or today.year
    return f"{year}-{str(year + 1)[-2:]}"
