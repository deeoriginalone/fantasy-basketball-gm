"""Deterministic exact assignment for daily fantasy starting slots.

The value score is a historical-value-weighted opportunity, not a projection. The solver never
fills unknown values with zero: it can choose deterministically using measured contributions, but
marks the result qualified whenever an unknown input could change that choice.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from math import isfinite

from app.features.waivers.capacity import INJURY_SLOTS, slot_accepts


@dataclass(frozen=True)
class LineupPlayer:
    player_id: str
    player_name: str
    positions: tuple[str, ...]
    playable_games: int | None
    historical_value: float | None
    status_state: str = "UNKNOWN"
    yahoo_status: str | None = None
    injury_slot: bool = False
    schedule_state: str = "UNKNOWN"
    completed_games: int = 0
    status_label: str | None = None
    status_detail: str | None = None
    historical_value_detail: str = ""
    historical_value_state: str = "unavailable"
    historical_value_as_of: datetime | None = None
    historical_fp_g: float | None = None
    historical_fp_g_state: str = "unavailable"
    historical_fp_g_as_of: datetime | None = None


EXCLUDED_YAHOO_STATUSES = frozenset({"O", "OFS", "NA"})


def status_excluded(player: LineupPlayer) -> bool:
    """The optimizer's status exclusion: backend EXCLUDED classification or a Yahoo O/OFS/NA code."""
    return player.status_state == "EXCLUDED" or (player.yahoo_status or "").strip().upper() in EXCLUDED_YAHOO_STATUSES


def positions_accept_slot(slot: str, positions: tuple[str, ...]) -> bool:
    """The optimizer's own slot test (shared capacity/utility rule) for saved Yahoo labels."""
    return slot_accepts(slot, _PositionCandidate(",".join(positions)))


@dataclass(frozen=True)
class PlayerAssignment:
    player_id: str
    player_name: str
    slot: str
    positions: tuple[str, ...]
    status_state: str
    yahoo_status: str | None
    historical_value: float | None
    schedule_state: str
    playable_games: int | None
    completed_games: int
    uncertain: bool
    reasons: tuple[str, ...] = ()
    status_label: str | None = None
    status_detail: str | None = None
    historical_value_detail: str = ""
    historical_value_state: str = "unavailable"
    historical_value_as_of: datetime | None = None
    historical_fp_g: float | None = None
    historical_fp_g_state: str = "unavailable"
    historical_fp_g_as_of: datetime | None = None


@dataclass(frozen=True)
class OptimizationResult:
    assignments: list[PlayerAssignment] = field(default_factory=list)
    benched_player_ids: list[str] = field(default_factory=list)
    open_starting_slots: list[str] = field(default_factory=list)
    known_playable_starts: int = 0
    known_value_total: float | None = None
    value_complete: bool = False
    optimization_status: str = "INCOMPLETE"
    # Start-eligible players with known games left unassigned because no open eligible slot remained.
    unassigned_playable_ids: list[str] = field(default_factory=list)
    # Open slots that would stay open even if every player with unknown schedule, eligibility or
    # identity evidence could play; the remaining open slots are unresolved, not confirmed openings.
    confirmed_open_slot_count: int = 0
    unresolved_open_slot_count: int = 0
    objective: str = (
        "Maximize known supported playable starting slots; then maximize known historical-FP/G "
        "opportunity; then minimize uncertain assignments; then fewest changes from the saved Yahoo slots; "
        "then deterministic player/slot order."
    )
    uncertainty: list[str] = field(default_factory=list)


def _usable_value(value: float | None) -> float | None:
    if value is None or not isfinite(value):
        return None
    return float(value)


def _maximum_slot_matching(slot_count: int, candidates: list[tuple[bool, ...]]) -> int:
    """Largest number of distinct slots that distinct candidates can fill (augmenting paths)."""
    slot_owner: list[int | None] = [None] * slot_count

    def augment(candidate: int, visited: set[int]) -> bool:
        for slot in range(slot_count):
            if candidates[candidate][slot] and slot not in visited:
                visited.add(slot)
                owner = slot_owner[slot]
                if owner is None or augment(owner, visited):
                    slot_owner[slot] = candidate
                    return True
        return False

    return sum(augment(index, set()) for index in range(len(candidates)))


def _exact_contributions(players: list[LineupPlayer]) -> list[int]:
    """Each player's known value x games as an exact integer on one common power-of-two scale.

    The per-player term is the same float product as before (value * playable games); only the summation is
    exact, so equal-value alternatives compare equal regardless of addition order and a stability preference
    can never be decided by float rounding noise.
    """
    ratios: list[tuple[int, int]] = []
    for player in players:
        value = _usable_value(player.historical_value)
        ratios.append((0, 1) if value is None else (value * (player.playable_games or 0)).as_integer_ratio())
    scale = max((denominator for _numerator, denominator in ratios), default=1)
    return [numerator * (scale // denominator) for numerator, denominator in ratios]


def optimize_lineup(
    slots: list[str],
    players: list[LineupPlayer],
    saved_slots: Mapping[str, str | None] | None = None,
) -> OptimizationResult:
    """Solve the roster-wide assignment exactly with deterministic lexicographic objectives.

    ``saved_slots`` (player id -> saved Yahoo roster slot) only breaks exact ties of the primary objective
    (starts, then value, then fewest uncertain starters): among equally good legal assignments the one with the
    fewest changes from the saved slots wins. It never makes an ineligible or excluded player start.
    """
    normalized_slots = [str(slot).strip().upper() for slot in slots]
    saved_by_id = {
        str(player_id): str(slot or "").strip().upper() for player_id, slot in (saved_slots or {}).items()
    }
    starting_slot_names = set(normalized_slots)
    eligible: list[LineupPlayer] = []
    uncertainty: list[str] = []
    hard_incomplete = False
    value_evidence_complete = True
    status_evidence_uncertain = False
    canonical_players: dict[str, LineupPlayer] = {}
    conflicted_player_ids: set[str] = set()
    # Players whose unknown evidence could still let them fill a slot; used only to bound open slots.
    unknown_candidates: list[tuple[bool, ...]] = []
    any_slot = tuple(True for _ in normalized_slots)
    for player in sorted(players, key=lambda row: (
        row.player_id, row.player_name, row.positions, str(row.playable_games),
        str(row.historical_value), row.status_state, str(row.yahoo_status),
    )):
        previous = canonical_players.get(player.player_id)
        if previous is None:
            canonical_players[player.player_id] = player
            continue
        if previous == player:
            continue
        uncertainty.append(f"{player.player_name}: duplicate player inputs conflict; identity evidence is incomplete.")
        hard_incomplete = True
        conflicted_player_ids.add(player.player_id)
        canonical_players[player.player_id] = LineupPlayer(
            player_id=player.player_id,
            player_name=min(previous.player_name, player.player_name),
            positions=tuple(sorted(set(previous.positions).intersection(player.positions))),
            playable_games=(
                previous.playable_games if previous.playable_games == player.playable_games else None
            ),
            historical_value=(
                previous.historical_value if previous.historical_value == player.historical_value else None
            ),
            status_state=(
                previous.status_state if previous.status_state == player.status_state else "UNKNOWN"
            ),
            yahoo_status=(
                previous.yahoo_status if previous.yahoo_status == player.yahoo_status else None
            ),
            injury_slot=previous.injury_slot or player.injury_slot,
            schedule_state=(
                previous.schedule_state if previous.schedule_state == player.schedule_state else "UNKNOWN"
            ),
            completed_games=max(previous.completed_games, player.completed_games),
            status_label=(
                previous.status_label if previous.status_label == player.status_label else None
            ),
            status_detail=(
                previous.status_detail if previous.status_detail == player.status_detail else None
            ),
            historical_value_detail=(
                previous.historical_value_detail
                if previous.historical_value_detail == player.historical_value_detail else ""
            ),
            historical_value_state=(
                previous.historical_value_state
                if previous.historical_value_state == player.historical_value_state else "unknown"
            ),
            historical_value_as_of=(
                previous.historical_value_as_of
                if previous.historical_value_as_of == player.historical_value_as_of else None
            ),
            historical_fp_g=(
                previous.historical_fp_g if previous.historical_fp_g == player.historical_fp_g else None
            ),
            historical_fp_g_state=(
                previous.historical_fp_g_state
                if previous.historical_fp_g_state == player.historical_fp_g_state else "unknown"
            ),
            historical_fp_g_as_of=(
                previous.historical_fp_g_as_of
                if previous.historical_fp_g_as_of == player.historical_fp_g_as_of else None
            ),
        )

    for player in sorted(canonical_players.values(), key=lambda row: (row.player_id, row.player_name)):
        if player.player_id in conflicted_player_ids:
            unknown_candidates.append(any_slot)
            continue
        if player.injury_slot or (player.yahoo_status or "").strip().upper() in INJURY_SLOTS:
            continue
        if status_excluded(player):
            continue
        if not player.positions:
            uncertainty.append(f"{player.player_name}: Yahoo position eligibility is missing.")
            hard_incomplete = True
            if player.playable_games != 0:
                unknown_candidates.append(any_slot)
            continue
        player_accepts = tuple(
            slot_accepts(slot, _PositionCandidate(",".join(player.positions))) for slot in normalized_slots
        )
        if not any(player_accepts):
            continue
        if player.playable_games is None or player.playable_games < 0:
            unknown_candidates.append(player_accepts)
            if _usable_value(player.historical_value) is None:
                value_evidence_complete = False
                uncertainty.append(f"{player.player_name}: historical FP/G is unavailable; its value could change the assignment.")
            uncertainty.append(f"{player.player_name}: schedule opportunity for this date is unknown.")
            hard_incomplete = True
            continue
        if player.playable_games <= 0:
            continue
        if _usable_value(player.historical_value) is None:
            value_evidence_complete = False
            uncertainty.append(f"{player.player_name}: historical FP/G is unavailable; its value could change the assignment.")
        if player.status_state in {"UNCERTAIN", "UNKNOWN", "NO_CURRENT_YAHOO_DESIGNATION"}:
            status_evidence_uncertain = True
            uncertainty.append(f"{player.player_name}: Yahoo status evidence does not establish health.")
        eligible.append(player)

    # Bitmask dynamic programming is exact and avoids factorial enumeration on a full Yahoo roster.
    # State count is bounded by slots * 2**players; the league roster is small, but the result is
    # still globally optimal rather than greedy.
    accepts = [
        [
            slot_accepts(slot, _PositionCandidate(",".join(player.positions)))
            for player in eligible
        ]
        for slot in normalized_slots
    ]

    exact_values = _exact_contributions(eligible)
    # Stability cost of starting player i in slot s relative to leaving that player unassigned: +1 if the
    # recommended slot differs from the saved slot, -1 if the saved slot is a starting slot (leaving such a player
    # unassigned would itself be a change). Summed over the chosen assignment this equals the number of changed
    # players minus a constant, so minimizing it minimizes changes from the saved Yahoo slots.
    saved_for = [saved_by_id.get(player.player_id, "") for player in eligible]
    stability_cost = [
        [
            int(saved_for[index] != slot) - int(saved_for[index] in starting_slot_names)
            for index in range(len(eligible))
        ]
        for slot in normalized_slots
    ]

    @lru_cache(maxsize=None)
    def solve(
        slot_index: int,
        used_mask: int,
    ) -> tuple[tuple[int, int, int, int], tuple[tuple[bool, str], ...], tuple[int | None, ...]]:
        if slot_index == len(normalized_slots):
            return (0, 0, 0, 0), (), ()
        best_score: tuple[int, int, int, int] | None = None
        best_tie: tuple[tuple[bool, str], ...] | None = None
        best_vector: tuple[int | None, ...] = ()
        choices: list[int | None] = [None]
        choices.extend(
            index for index in range(len(eligible))
            if not used_mask & (1 << index) and accepts[slot_index][index]
        )
        for index in choices:
            next_mask = used_mask if index is None else used_mask | (1 << index)
            suffix_score, suffix_tie, suffix_vector = solve(slot_index + 1, next_mask)
            if index is None:
                candidate_score = suffix_score
                candidate_tie = ((True, ""), *suffix_tie)
            else:
                player = eligible[index]
                value = _usable_value(player.historical_value)
                uncertain = int(
                    player.status_state in {"UNCERTAIN", "UNKNOWN", "NO_CURRENT_YAHOO_DESIGNATION"}
                    or value is None
                )
                # Primary objective unchanged (starts, known value, fewest uncertain); value summed exactly.
                candidate_score = (
                    suffix_score[0] + 1,
                    suffix_score[1] + exact_values[index],
                    suffix_score[2] - uncertain,
                    suffix_score[3] - stability_cost[slot_index][index],
                )
                candidate_tie = ((False, player.player_id), *suffix_tie)
            candidate_vector = (index, *suffix_vector)
            if (
                best_score is None
                or candidate_score > best_score
                or (candidate_score == best_score and candidate_tie < best_tie)
            ):
                best_score, best_tie, best_vector = candidate_score, candidate_tie, candidate_vector
        return best_score or (0, 0, 0, 0), best_tie or (), best_vector

    _best_score, _best_tie, best_vector = solve(0, 0)
    selected_ids = {eligible[index].player_id for index in best_vector if index is not None}
    assigned: list[PlayerAssignment] = []
    for slot, index in zip(normalized_slots, best_vector):
        if index is None:
            continue
        player = eligible[index]
        reasons = ["Persisted schedule evidence shows at least one regular-season game on this date."]
        if player.status_detail:
            reasons.append(player.status_detail)
        if player.historical_value is None:
            reasons.append("Historical value is unavailable; no zero fill or projection was used.")
            uncertainty.append(f"{player.player_name}: historical FP/G is unavailable.")
        if player.status_state in {"UNCERTAIN", "UNKNOWN", "NO_CURRENT_YAHOO_DESIGNATION"}:
            reasons.append("Yahoo status evidence does not establish health.")
        if player.schedule_state in {"PARTIAL", "UNKNOWN", "STALE", "UNAVAILABLE"}:
            reasons.append(f"Schedule source quality is {player.schedule_state}; completeness is not verified.")
        assigned.append(PlayerAssignment(
            player_id=player.player_id,
            player_name=player.player_name,
            slot=slot,
            positions=player.positions,
            status_state=player.status_state,
            yahoo_status=player.yahoo_status,
            historical_value=_usable_value(player.historical_value),
            schedule_state=player.schedule_state,
            playable_games=player.playable_games,
            completed_games=player.completed_games,
            uncertain=bool(reasons[1:]),
            reasons=tuple(reasons),
            status_label=player.status_label,
            status_detail=player.status_detail,
            historical_value_detail=player.historical_value_detail,
            historical_value_state=player.historical_value_state,
            historical_value_as_of=player.historical_value_as_of,
            historical_fp_g=player.historical_fp_g,
            historical_fp_g_state=player.historical_fp_g_state,
            historical_fp_g_as_of=player.historical_fp_g_as_of,
        ))

    open_slots = [slot for slot, index in zip(normalized_slots, best_vector) if index is None]
    possible_starts = _maximum_slot_matching(
        len(normalized_slots),
        [tuple(row[index] for row in accepts) for index in range(len(eligible))] + unknown_candidates,
    )
    confirmed_open = len(normalized_slots) - max(possible_starts, len(assigned))
    relevant_values_complete = value_evidence_complete
    known_total = (
        sum(float(_usable_value(player.historical_value)) * (player.playable_games or 0)
            for player in (eligible[index] for index in best_vector if index is not None))
        if relevant_values_complete else None
    )
    status_uncertain = any(item.uncertain for item in assigned)
    incomplete = hard_incomplete
    optimization_status = (
        "INCOMPLETE" if incomplete
        else "QUALIFIED" if status_uncertain or status_evidence_uncertain or not value_evidence_complete
        else "EXACT"
    )
    return OptimizationResult(
        assignments=assigned,
        benched_player_ids=sorted(
            {player.player_id for player in players if player.player_id not in selected_ids}
        ),
        open_starting_slots=open_slots,
        known_playable_starts=len(assigned),
        known_value_total=known_total,
        value_complete=relevant_values_complete,
        optimization_status=optimization_status,
        unassigned_playable_ids=sorted(
            player.player_id for player in eligible if player.player_id not in selected_ids
        ),
        confirmed_open_slot_count=confirmed_open,
        unresolved_open_slot_count=len(open_slots) - confirmed_open,
        uncertainty=sorted(set(uncertainty)),
    )


class _PositionCandidate:
    """Adapter for the established capacity helper; it owns no eligibility rules."""

    def __init__(self, position: str):
        self.position = position
        self.yahoo_status = None
