"""V2.3.1 D-1/D-2 regression: Yahoo position eligibility is read literally from the saved player labels.

The flex slots expand on the SLOT side only: a G slot accepts PG, SG or G-labeled players and an F slot accepts SF,
PF or F-labeled players. A player's own G label never grants PG or SG, and F never grants SF or PF. All players
below are SYNTHETIC; the Barrett/Randle-like label sets mirror the saved Yahoo contract shape, not player rules.
"""

from datetime import date, datetime, timezone
from itertools import permutations
import random
from types import SimpleNamespace

import pytest

from app.features.lineup.optimizer import LineupPlayer, _PositionCandidate, optimize_lineup
from app.features.lineup.service import build_plan
from app.features.waivers.capacity import position_set, slot_accepts, uncovered_slots
from app.services.draft import mock_simulation, utility
from app.services.draft.metrics import _selected_position_positions

try:  # the shared literal-label helper is introduced by the D-1 fix; its absence is a RED failure, not a collection error
    from app.services.draft.metrics import eligible_position_labels
except ImportError:  # pragma: no cover - only before the fix
    eligible_position_labels = None

LEAGUE_SLOTS = ["PG", "SG", "G", "SF", "PF", "F", "C", "C", "UTIL", "UTIL"]
BARRETT_LIKE = ("SG", "G", "SF", "PF", "F", "UTIL")
RANDLE_LIKE = ("PF", "F", "UTIL")
WING_LIKE = ("SG", "G", "SF", "F", "UTIL")


def strict_accepts(slot: str, labels) -> bool:
    """Independent reference of the verified Yahoo contract (written separately from the product helper)."""
    labels = {label.upper() for label in labels}
    if slot in {"UTIL", "UT"}:
        return bool(labels & {"PG", "SG", "G", "SF", "PF", "F", "C"})
    if slot == "G":
        return bool(labels & {"PG", "SG", "G"})
    if slot == "F":
        return bool(labels & {"SF", "PF", "F"})
    return slot in labels


def strict_max_starts(slots, players) -> int:
    best = 0
    n = len(players)

    def search(index, used, count):
        nonlocal best
        if index == len(slots):
            best = max(best, count)
            return
        if count + (len(slots) - index) <= best:
            return
        search(index + 1, used, count)
        for j in range(n):
            if not used & (1 << j) and strict_accepts(slots[index], players[j]):
                search(index + 1, used | (1 << j), count + 1)

    search(0, 0, 0)
    return best


def lineup_player(player_id, positions, value=30.0, *, games=1, status=None):
    return LineupPlayer(
        player_id=str(player_id), player_name=f"Synthetic {player_id}", positions=tuple(positions),
        playable_games=games, historical_value=value,
        status_state="EXCLUDED" if status in {"O", "OFS", "NA"} else "NO_CURRENT_YAHOO_DESIGNATION",
        yahoo_status=status, schedule_state="COMPLETE",
    )


# --- shared rule -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("slot,labels,expected", [
    ("PG", {"SG", "G", "SF", "PF", "F"}, False),
    ("SG", {"PG", "G"}, False),
    ("SF", {"PF", "F"}, False),
    ("PF", {"SF", "F"}, False),
    ("G", {"G"}, True),
    ("G", {"PG"}, True),
    ("G", {"SG"}, True),
    ("F", {"F"}, True),
    ("F", {"SF"}, True),
    ("F", {"PF"}, True),
    ("G", {"SF", "PF", "F"}, False),
    ("F", {"PG", "SG", "G"}, False),
    ("C", {"PF", "F"}, False),
    ("PG", {"PG"}, True),
    ("UTIL", {"F"}, True),
])
def test_shared_slot_rule_expands_slots_not_player_labels(slot, labels, expected):
    assert utility._slot_accepts(slot, labels) is expected


def test_yahoo_eligible_labels_are_literal_and_draft_core_statistics_keep_their_boundary():
    assert eligible_position_labels is not None, "metrics.eligible_position_labels is missing"
    assert eligible_position_labels("SG,G,SF,PF,F,UTIL") == {"SG", "G", "SF", "PF", "F"}
    assert eligible_position_labels("PF,F,Util,IL") == {"PF", "F"}
    assert eligible_position_labels(None) == set()
    assert position_set("SG,G,SF,PF,F,UTIL") == frozenset({"SG", "G", "SF", "PF", "F"})
    # Draft replacement/scarcity statistics are keyed on core positions and are an explicit, unchanged boundary.
    assert _selected_position_positions("PG,SG") == {"PG", "SG"}
    assert _selected_position_positions("SF,PF,C") == {"SF", "PF", "C"}


# --- lineup path (capacity.slot_accepts as used by optimizer.py) ----------------------------------------------------

@pytest.mark.parametrize("slot,expected", [
    ("PG", False), ("SG", True), ("G", True), ("SF", True), ("PF", True), ("F", True), ("UTIL", True), ("C", False),
])
def test_barrett_like_labels_are_rejected_for_pg_and_accepted_where_listed(slot, expected):
    assert slot_accepts(slot, _PositionCandidate(",".join(BARRETT_LIKE))) is expected


@pytest.mark.parametrize("slot,expected", [
    ("SF", False), ("PF", True), ("F", True), ("UTIL", True), ("PG", False), ("SG", False), ("G", False), ("C", False),
])
def test_randle_like_labels_are_rejected_for_sf_and_accepted_where_listed(slot, expected):
    assert slot_accepts(slot, _PositionCandidate(",".join(RANDLE_LIKE))) is expected


def test_roster_without_pg_or_pf_eligibility_does_not_overstate_starts():
    """QA12 SYNTHETIC counterexample: 7 healthy SG/G/SF/F wings on the real league slots."""
    result = optimize_lineup(LEAGUE_SLOTS, [lineup_player(i, WING_LIKE) for i in range(7)])
    assert result.known_playable_starts == 6
    assert sorted(row.slot for row in result.assignments) == ["F", "G", "SF", "SG", "UTIL", "UTIL"]
    assert {"PG", "PF"} <= set(result.open_starting_slots)


def test_barrett_like_player_is_not_moved_into_pg_when_sg_is_open():
    result = optimize_lineup(LEAGUE_SLOTS, [lineup_player("barrett", BARRETT_LIKE), lineup_player("center", ("C",))])
    slots = {row.player_id: row.slot for row in result.assignments}
    assert slots["barrett"] != "PG"
    assert strict_accepts(slots["barrett"], BARRETT_LIKE)
    assert result.known_playable_starts == 2


def test_open_slot_reason_does_not_deny_an_eligible_starter_already_placed_elsewhere():
    """12-28 regression: SG stayed open while the SG-eligible Barrett-like starter filled another slot."""
    from app.features.lineup.service import _open_slot_reason

    result = optimize_lineup(LEAGUE_SLOTS, [lineup_player("barrett", BARRETT_LIKE), lineup_player("center", ("C",))])
    placed = {row.slot for row in result.assignments}
    for slot in result.open_starting_slots:
        reason = _open_slot_reason(slot, result.assignments)
        eligible_starter = any(strict_accepts(slot, row.positions) for row in result.assignments)
        if eligible_starter:
            assert "No supported player" not in reason, (slot, placed, reason)
            assert "another starting slot" in reason
        else:
            assert reason.startswith("No supported player has a persisted, date-specific regular-season game")
    # PG is open and no starter lists PG: the original wording stays.
    assert "PG" in result.open_starting_slots
    assert _open_slot_reason("PG", result.assignments).startswith("No supported player")


YAHOO_SHAPES = [
    ("PG", "G", "UTIL"), ("PG", "SG", "G", "UTIL"), ("SG", "G", "UTIL"), ("SG", "SF", "G", "F", "UTIL"),
    WING_LIKE, BARRETT_LIKE, ("SF", "F", "UTIL"), ("SF", "PF", "F", "UTIL"), RANDLE_LIKE, ("PF", "C", "F", "UTIL"),
    ("C", "UTIL"), ("PG", "SG", "SF", "G", "F", "UTIL"),
]


@pytest.mark.parametrize("seed", range(40))
def test_random_rosters_assign_only_legal_slots_and_preserve_strict_maximum_starts(seed):
    rng = random.Random(seed)
    players = [lineup_player(i, rng.choice(YAHOO_SHAPES), rng.uniform(5, 50)) for i in range(rng.randint(4, 11))]
    result = optimize_lineup(LEAGUE_SLOTS, players)
    labels = {row.player_id: row.positions for row in players}
    for row in result.assignments:
        assert strict_accepts(row.slot, labels[row.player_id]), (row.player_id, row.slot, labels[row.player_id])
    assert result.known_playable_starts == strict_max_starts(LEAGUE_SLOTS, [row.positions for row in players])


def test_small_exhaustive_reference_agrees_with_optimizer_on_flex_only_labels():
    slots = ["PG", "G", "SF", "F"]
    players = [lineup_player("a", ("SG", "G")), lineup_player("b", ("PF", "F")), lineup_player("c", ("SG", "G"))]
    # every ordering of the 4 slots against the 3 players (one slot stays empty)
    best = max(sum(strict_accepts(s, players[j].positions) for s, j in zip(order, range(3)))
        for order in permutations(slots))
    result = optimize_lineup(slots, players)
    assert result.known_playable_starts == best == 2
    assert {row.slot for row in result.assignments} == {"G", "F"}


# --- waiver capacity path ----------------------------------------------------------------------------------------

def test_uncovered_slots_do_not_claim_pg_for_flex_labeled_players():
    wings = [_PositionCandidate("SG,G,SF,F"), _PositionCandidate("SG,G,SF,F"), _PositionCandidate("SG,G,SF,F")]
    assert uncovered_slots(wings, ["PG", "SG", "SF"]) == ["PG"]
    forwards = [_PositionCandidate("PF,F"), _PositionCandidate("PF,F")]
    assert uncovered_slots(forwards, ["SF", "PF", "F"]) == ["SF"]


def test_uncovered_slots_unchanged_for_explicit_core_display_positions():
    """/waivers reads display_position (core labels only in the persisted data): behavior must be identical."""
    core = [_PositionCandidate("SG,SF,PF"), _PositionCandidate("PF")]
    assert uncovered_slots(core, LEAGUE_SLOTS) == ["PG", "G", "SF", "F", "C", "C", "UTIL", "UTIL"]
    guards = [_PositionCandidate("PG,SG"), _PositionCandidate("PG")]
    assert uncovered_slots(guards, ["PG", "SG", "G"]) == ["G"]


# --- draft boundary ----------------------------------------------------------------------------------------------

def test_draft_matching_on_core_labels_is_unchanged():
    matching = utility._maximum_slot_matching([{"PG", "SG"}, {"SF", "PF"}, {"C"}], ["PG", "G", "SF", "F", "C", "UTIL"])
    assert len(matching) == 3
    assert mock_simulation._slot_accepts("G", mock_simulation._canonical_positions(["PG"])) is True
    assert mock_simulation._slot_accepts("F", mock_simulation._canonical_positions(["PF"])) is True
    assert mock_simulation._slot_accepts("PG", mock_simulation._canonical_positions(["PG", "SG"])) is True


def test_draft_mock_simulation_follows_the_shared_literal_rule_for_flex_labels():
    assert mock_simulation._slot_accepts("PG", mock_simulation._canonical_positions(["SG", "G"])) is False
    assert mock_simulation._slot_accepts("G", mock_simulation._canonical_positions(["G"])) is True
    assert mock_simulation._slot_accepts("SF", mock_simulation._canonical_positions(["PF", "F"])) is False


# --- service level: MOVE legality and D-2 bench reason -----------------------------------------------------------

def _candidate(player_id, name, display, status=None, decision="NO_CURRENT_YAHOO_DESIGNATION"):
    return SimpleNamespace(
        player_id=player_id, player_name=name, position=display, identity_mapping_state="EXACT_ID",
        yahoo_status=status, decision_status_state=decision, status_label=None, status_detail=None,
        ranking_value=SimpleNamespace(value=30.0, label="Historical season blend; not a projection"),
        ros=SimpleNamespace(value=30.0), data_quality={}, schedule=SimpleNamespace(freshness="fresh", source_row_count=1),
    )


def _plan(players, saved_slots, eligible):
    context = SimpleNamespace(
        league=SimpleNamespace(league_key="478.l.50505", season=2026), players={p.player_id: p for p in players},
        roster_ids=[p.player_id for p in players], slots=list(LEAGUE_SLOTS), quality={},
        roster_capacity=SimpleNamespace(assignments=[
            SimpleNamespace(player_id=p.player_id, roster_slot=saved_slots[p.player_id],
                slot_kind="starting" if saved_slots[p.player_id] != "BN" else "bench", eligible_positions_known=True)
            for p in players]),
    )
    return build_plan(
        context, team_key="478.l.50505.t.9", target_date=date(2026, 12, 29),
        now=datetime(2026, 12, 28, 16, tzinfo=timezone.utc),
        date_games={p.player_id: (1, 0) for p in players}, yahoo_eligible_positions=eligible,
    )


def test_start_instructions_only_use_slots_listed_in_saved_yahoo_eligibility():
    players = [_candidate(1, "Synthetic Wing", "SG,SF,PF"), _candidate(2, "Synthetic Forward", "PF"),
        _candidate(3, "Synthetic Center", "C")]
    eligible = {1: BARRETT_LIKE, 2: RANDLE_LIKE, 3: ("C", "UTIL")}
    plan = _plan(players, {1: "SG", 2: "PF", 3: "C"}, eligible)
    starts = {change.player_id: change.slot for change in plan.suggested_changes if change.action == "START"}
    assert starts["1"] != "PG" and strict_accepts(starts["1"], BARRETT_LIKE)
    assert starts["2"] != "SF" and strict_accepts(starts["2"], RANDLE_LIKE)
    for row in plan.recommended_starters:
        assert strict_accepts(row.slot, row.eligible_positions), (row.player_name, row.slot)
    assert plan.known_playable_starts == 3
    open_slots = [row.slot for row in plan.open_starting_slots]
    assert "PG" in open_slots and "SF" in open_slots


def test_out_player_bench_reason_states_the_yahoo_status_without_a_return_date():
    players = [_candidate(1, "Synthetic Out Guard", "PG,SG", status="O", decision="EXCLUDED"),
        _candidate(2, "Synthetic Center", "C")]
    plan = _plan(players, {1: "BN", 2: "C"}, {1: ("PG", "SG", "G", "UTIL"), 2: ("C", "UTIL")})
    bench = next(change for change in plan.suggested_changes if change.player_id == "1")
    assert bench.action == "BENCH"
    assert "Yahoo status O" in bench.reason
    assert "preferred other supported players" not in bench.reason
    assert "return" not in bench.reason.lower()


def test_healthy_bench_reason_keeps_the_assignment_explanation():
    players = [_candidate(i, f"Synthetic Center {i}", "C") for i in range(1, 6)]
    plan = _plan(players, {1: "C", 2: "C", 3: "BN", 4: "BN", 5: "BN"}, {i: ("C", "UTIL") for i in range(1, 6)})
    bench = [change for change in plan.suggested_changes if change.action == "BENCH"]
    assert len(bench) == 1
    assert "Yahoo status" not in bench[0].reason
    assert "preferred other supported players" in bench[0].reason


# --- D-3: /waivers schedule wording explains its scope instead of denying that a manifest exists --------------------

def test_waiver_schedule_dimension_explains_scope_and_keeps_partial_state():
    from test_waivers import evidence_dimensions_for, evidence_player
    row = evidence_player(11, "PG", games=7)
    row.schedule.games_remaining, row.schedule.coverage = 3, "PARTIAL"
    schedule = next(item for item in evidence_dimensions_for(row) if item.key == "SCHEDULE")
    assert schedule.state == "ROWS_PRESENT_PARTIAL"
    assert "no completeness manifest" not in schedule.text
    assert "team-schedule completeness check" in schedule.text
    assert "COMPLETE" not in schedule.text
