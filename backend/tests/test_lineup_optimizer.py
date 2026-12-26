from itertools import permutations
import random

import pytest

from app.features.lineup.optimizer import LineupPlayer, optimize_lineup


def player(player_id, positions, value, *, games=1, status="NO_CURRENT_YAHOO_DESIGNATION", il=False):
    return LineupPlayer(
        player_id=str(player_id),
        player_name=f"Player {player_id}",
        positions=tuple(positions),
        playable_games=games,
        historical_value=value,
        status_state="EXCLUDED" if status in {"O", "OFS", "NA"} else "UNCERTAIN",
        yahoo_status=status,
        injury_slot=il,
    )


def test_exact_assignment_uses_flex_player_to_preserve_narrow_slot():
    result = optimize_lineup(
        ["PG", "G"],
        [player("combo", ("PG", "SG"), 12), player("pg", ("PG",), 5)],
    )

    assert [(row.slot, row.player_id) for row in result.assignments] == [
        ("PG", "combo"),
        ("G", "pg"),
    ]
    assert result.known_playable_starts == 2
    assert result.known_value_total == 17


def test_expanded_slot_competition_and_multiple_identical_slots_assign_once():
    result = optimize_lineup(
        ["PG", "SG", "G", "SF", "PF", "F", "C", "C", "UTIL", "UTIL"],
        [
            player("guard", ("PG", "SG"), 8),
            player("wing", ("SF", "PF"), 7),
            player("center", ("C",), 6),
            player("utility", ("PG", "SF", "C"), 10),
        ],
    )

    assigned = [row.player_id for row in result.assignments]
    assert len(assigned) == len(set(assigned))
    assert result.known_playable_starts == 4
    assert len(result.open_starting_slots) == 6


def test_two_centers_and_multiple_util_slots_fill_exactly_once():
    result = optimize_lineup(
        ["C", "C", "UTIL", "UTIL"],
        [
            player("center-a", ("C",), 7),
            player("center-b", ("C",), 6),
            player("guard", ("PG",), 5),
            player("forward", ("SF",), 4),
        ],
    )
    assert result.known_playable_starts == 4
    assert [row.slot for row in result.assignments].count("C") == 2
    assert [row.slot for row in result.assignments].count("UTIL") == 2
    assert len({row.player_id for row in result.assignments}) == 4


def test_forward_flex_competition_uses_exact_global_assignment():
    result = optimize_lineup(
        ["SF", "PF", "F"],
        [
            player("combo", ("SF", "PF"), 20),
            player("sf-only", ("SF",), 7),
            player("pf-only", ("PF",), 8),
        ],
    )
    assert result.known_playable_starts == 3
    assert {row.player_id for row in result.assignments} == {"combo", "sf-only", "pf-only"}
    assert all(
        row.slot == "F" and set(row.positions).intersection({"SF", "PF"})
        or row.slot in row.positions
        for row in result.assignments
    )


def test_bench_quality_matters_and_il_occupants_never_start():
    result = optimize_lineup(
        ["PG"],
        [
            player("saved-slot", ("PG",), 2),
            player("bench", ("PG",), 20),
            player("il", ("PG",), 100, il=True),
        ],
    )
    assert result.assignments[0].player_id == "bench"
    assert "il" not in {row.player_id for row in result.assignments}
    assert "saved-slot" in result.benched_player_ids


@pytest.mark.parametrize("status", ["O", "OFS", "NA"])
def test_unavailable_yahoo_status_is_not_assigned(status):
    result = optimize_lineup(["C"], [player("out", ("C",), 100, status=status)])
    assert result.assignments == []
    assert result.open_starting_slots == ["C"]


@pytest.mark.parametrize("status", ["Q", "P", "UNKNOWN"])
def test_uncertain_status_is_visible_and_does_not_count_as_confirmed_health(status):
    result = optimize_lineup(["C"], [player("uncertain", ("C",), 10, status=status)])
    assert len(result.assignments) == 1
    assert result.assignments[0].uncertain
    assert result.optimization_status == "QUALIFIED"


def test_missing_values_are_not_zero_filled_and_qualify_the_optimum():
    result = optimize_lineup(
        ["PG"],
        [player("known", ("PG",), 1), player("unknown", ("PG",), None)],
    )
    assert result.known_value_total is None
    assert result.value_complete is False
    assert result.optimization_status == "QUALIFIED"


def test_schedule_unknown_does_not_claim_playable_and_invalid_positions_do_not_match():
    result = optimize_lineup(
        ["PG", "SG"],
        [
            player("unknown-schedule", ("PG",), 10, games=None),
            player("invalid-position", (), 20),
        ],
    )
    assert result.known_playable_starts == 0
    assert result.optimization_status == "INCOMPLETE"
    assert result.assignments == []


def test_deterministic_stable_tie_break():
    players = [player("z", ("C",), 5), player("a", ("C",), 5)]
    first = optimize_lineup(["C"], players)
    second = optimize_lineup(["C"], list(reversed(players)))
    assert first.assignments[0].player_id == second.assignments[0].player_id == "a"


def test_duplicate_player_inputs_never_start_twice_and_mark_conflicting_evidence():
    result = optimize_lineup(
        ["PG", "G"],
        [
            player("same", ("PG",), 5),
            player("same", ("SG",), 8),
        ],
    )
    assert len([row for row in result.assignments if row.player_id == "same"]) <= 1
    assert result.optimization_status == "INCOMPLETE"
    assert any("duplicate" in item.lower() for item in result.uncertainty)


def test_conflicting_duplicate_with_excluded_identity_is_never_assigned():
    result = optimize_lineup(
        ["PG"],
        [
            player("same", ("PG",), 5, status="O"),
            player("same", ("PG",), 8),
        ],
    )

    assert result.assignments == []
    assert "same" in result.benched_player_ids
    assert result.optimization_status == "INCOMPLETE"
    assert any("duplicate" in item.lower() for item in result.uncertainty)


def test_exact_small_rosters_match_brute_force_objective():
    rng = random.Random(1907)
    slot_names = ["PG", "SG", "C"]
    position_choices = [("PG",), ("SG",), ("C",), ("PG", "SG"), ("PG", "C")]

    for _ in range(32):
        roster = [
            player(f"p{index}", rng.choice(position_choices), rng.randint(1, 25))
            for index in range(5)
        ]
        result = optimize_lineup(slot_names, roster)
        # Enumerating partial assignments separately avoids requiring every slot to be filled.
        best_count = max((len(row.assignments) for row in [result]), default=0)
        brute = []
        for mask in range(1 << len(roster)):
            subset = [roster[i] for i in range(len(roster)) if mask & (1 << i)]
            if len(subset) > len(slot_names):
                continue
            for slots in permutations(slot_names, len(subset)):
                if all(slot in item.positions for slot, item in zip(slots, subset)):
                    brute.append((len(subset), sum(item.historical_value for item in subset)))
        brute_best_count = max(row[0] for row in brute)
        assert result.known_playable_starts == brute_best_count
        assert result.known_value_total == max(
            value for count, value in brute if count == brute_best_count
        )


def test_full_roster_exact_assignment_handles_sixteen_players():
    roster = [
        player(f"p{index:02}", (("PG", "SG"), ("SF", "PF"), ("C",), ("PG",), ("UTIL",))[index % 5], index + 1)
        for index in range(16)
    ]
    result = optimize_lineup(
        ["PG", "SG", "G", "SF", "PF", "F", "C", "C", "UTIL", "UTIL"],
        roster,
    )
    assigned = [row.player_id for row in result.assignments]
    assert result.known_playable_starts == 10
    assert len(assigned) == len(set(assigned))
