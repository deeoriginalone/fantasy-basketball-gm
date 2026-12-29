"""R-1: among assignments with the same primary objective, prefer the saved Yahoo slots (fewest changes).

Primary objective (unchanged): known supported playable starts, then known historical-FP/G opportunity, then fewest
uncertain starters. Only when all of those are equal does the optimizer minimise changes versus the saved Yahoo
roster slots; then the existing deterministic slot/player order applies. Synthetic inputs only.
"""

from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
import random
from types import SimpleNamespace

from app.features.lineup.optimizer import LineupPlayer, optimize_lineup
from app.features.lineup.service import build_plan

LEAGUE_SLOTS = ["PG", "SG", "G", "SF", "PF", "F", "C", "C", "UTIL", "UTIL"]
STARTING = set(LEAGUE_SLOTS)
BARRETT_LIKE = ("F", "G", "PF", "SF", "SG", "UTIL")
JOHNSON_LIKE = ("F", "PF", "SF", "UTIL")
CENTER = ("C", "UTIL")


def strict_accepts(slot, labels):
    """Independent reference of the Yahoo slot contract (as in the D-1 tests)."""
    labels = {label.upper() for label in labels}
    if slot == "UTIL":
        return bool(labels & {"PG", "SG", "G", "SF", "PF", "F", "C"})
    if slot == "G":
        return bool(labels & {"PG", "SG", "G"})
    if slot == "F":
        return bool(labels & {"SF", "PF", "F"})
    return slot in labels


def lp(player_id, positions, value=30.0, *, games=1, status=None, state=None, il=False):
    return LineupPlayer(
        player_id=str(player_id), player_name=f"Synthetic {player_id}", positions=tuple(positions),
        playable_games=games, historical_value=value,
        status_state=state or ("EXCLUDED" if status in {"O", "OFS", "NA"} else "NO_CURRENT_YAHOO_DESIGNATION"),
        yahoo_status=status, schedule_state="COMPLETE", injury_slot=il,
    )


def slots_of(result):
    return {row.player_id: row.slot for row in result.assignments}


def changes(result, players, saved):
    """Players (that the optimizer could start) whose recommended position differs from the saved slot."""
    final = slots_of(result)
    count = 0
    for player in players:
        saved_slot = saved.get(player.player_id)
        if player.player_id in final:
            count += final[player.player_id] != saved_slot
        else:
            count += saved_slot in STARTING
    return count


# --- 12-28 shape: Barrett legally saved at SG, Johnson legally saved at SF ----------------------------------------

def _dec28():
    players = [lp("10177", BARRETT_LIKE, 33.15), lp("10183", JOHNSON_LIKE, 22.95),
        lp("allen", CENTER, 30.43), lp("maluach", CENTER, 19.70),
        lp("curry", ("G", "PG", "UTIL"), 40.67, status="O")]
    saved = {"10177": "SG", "10183": "SF", "allen": "C", "maluach": "C", "curry": "G"}
    return players, saved


def test_barrett_legally_saved_at_sg_is_not_moved():
    players, saved = _dec28()
    result = optimize_lineup(LEAGUE_SLOTS, players, saved_slots=saved)
    assert slots_of(result)["10177"] == "SG"


def test_johnson_legally_saved_at_sf_is_not_moved():
    players, saved = _dec28()
    result = optimize_lineup(LEAGUE_SLOTS, players, saved_slots=saved)
    assert slots_of(result)["10183"] == "SF"
    # Primary objective identical to the no-saved-slot solve.
    baseline = optimize_lineup(LEAGUE_SLOTS, players)
    assert result.known_playable_starts == baseline.known_playable_starts == 4
    assert result.known_value_total == baseline.known_value_total
    assert set(slots_of(result)) == set(slots_of(baseline))
    assert "curry" not in slots_of(result)  # O status: excluded exactly as before


def test_equal_value_alternatives_choose_the_saved_assignment():
    # Two interchangeable guards; either arrangement is optimal. The saved arrangement wins both ways round.
    players = [lp("a", ("PG", "SG", "G", "UTIL"), 20), lp("b", ("PG", "SG", "G", "UTIL"), 25)]
    for saved in ({"a": "PG", "b": "SG"}, {"a": "SG", "b": "PG"}, {"a": "G", "b": "UTIL"}):
        result = optimize_lineup(LEAGUE_SLOTS, players, saved_slots=saved)
        assert slots_of(result) == saved
        assert changes(result, players, saved) == 0


def test_a_necessary_move_that_improves_points_still_happens():
    # Saved: low-value center starts at C, high-value center on the bench, only one C/UTIL-capable opening.
    slots = ["C"]
    players = [lp("low", CENTER, 10), lp("high", CENTER, 40)]
    saved = {"low": "C", "high": "BN"}
    result = optimize_lineup(slots, players, saved_slots=saved)
    assert slots_of(result) == {"high": "C"}
    assert result.known_value_total == 40


def test_a_necessary_move_that_increases_usable_starts_still_happens():
    # Saved: the flexible wing sits at SF, which blocks the SF-only forward; PF stays empty. Keeping the saved
    # slot yields 1 start; moving the wing SF -> PF lets the SF-only forward start: 2 starts (strictly better).
    slots = ["SF", "PF"]
    players = [lp("wing", JOHNSON_LIKE, 30), lp("sf", ("SF", "F", "UTIL"), 10)]
    saved = {"wing": "SF", "sf": "BN"}
    kept = [p for p in players if strict_accepts(saved[p.player_id], p.positions)]
    assert len(kept) == 1  # the saved arrangement can only start one player
    result = optimize_lineup(slots, players, saved_slots=saved)
    assert slots_of(result) == {"wing": "PF", "sf": "SF"}  # the saved starter MOVES
    assert result.known_playable_starts == 2
    assert result.known_value_total == 40
    assert result.open_starting_slots == []


def test_starts_and_value_are_never_traded_for_stability():
    # Saved: high guard at UTIL, low guard at PG, high-value center on the bench. Keeping both saved slots gives
    # 2 starts and 15; the optimum also has 2 starts but 40 (high guard UTIL -> PG, center to UTIL, low guard sits).
    slots = ["PG", "UTIL"]
    players = [lp("g_high", ("PG", "G", "UTIL"), 10), lp("g_low", ("PG", "G", "UTIL"), 5), lp("big", CENTER, 30)]
    saved = {"g_high": "UTIL", "g_low": "PG", "big": "BN"}
    result = optimize_lineup(slots, players, saved_slots=saved)
    assert slots_of(result) == {"g_high": "PG", "big": "UTIL"}  # g_high MOVES; the saved PG starter is benched
    assert result.known_playable_starts == 2
    assert result.known_value_total == 40  # not the saved arrangement's 15
    assert changes(result, players, saved) == 3


def test_multiple_players_competing_for_util():
    # Three centers, two C slots and two UTIL slots: all start; the saved C/UTIL split is kept.
    players = [lp("c1", CENTER, 30), lp("c2", CENTER, 25), lp("c3", CENTER, 20), lp("c4", CENTER, 15)]
    saved = {"c1": "UTIL", "c2": "C", "c3": "UTIL", "c4": "C"}
    result = optimize_lineup(LEAGUE_SLOTS, players, saved_slots=saved)
    assert slots_of(result) == saved
    # One more center than C+UTIL capacity: the lowest value sits regardless of where it was saved.
    players.append(lp("c5", CENTER, 50))
    saved["c5"] = "BN"
    result = optimize_lineup(LEAGUE_SLOTS, players, saved_slots=saved)
    assert "c4" not in slots_of(result) and result.known_playable_starts == 4
    assert slots_of(result)["c5"] == "C"  # takes the slot c4 vacated (one change for c5, one for c4)
    assert changes(result, players, saved) == 2


def test_insufficient_position_coverage_keeps_saved_legal_slots_and_open_slots():
    players = [lp("w1", ("SG", "G", "SF", "F", "UTIL")), lp("w2", ("SG", "G", "SF", "F", "UTIL")),
        lp("big", CENTER)]
    saved = {"w1": "F", "w2": "G", "big": "UTIL"}
    result = optimize_lineup(LEAGUE_SLOTS, players, saved_slots=saved)
    assert slots_of(result) == saved
    assert {"PG", "PF"} <= set(result.open_starting_slots)


def test_illegal_saved_slot_is_never_kept():
    # A saved slot the player is not Yahoo-eligible for (G label at PG) is a change, never a preference.
    players = [lp("barrett", BARRETT_LIKE)]
    result = optimize_lineup(LEAGUE_SLOTS, players, saved_slots={"barrett": "PG"})
    assert strict_accepts(slots_of(result)["barrett"], BARRETT_LIKE)
    assert slots_of(result)["barrett"] != "PG"


def test_injured_and_il_players_are_unchanged_by_the_tie_break():
    players = [lp("il", ("PG", "SG", "G", "UTIL"), 50, il=True), lp("out", ("PG", "G", "UTIL"), 45, status="O"),
        lp("guard", ("PG", "SG", "G", "UTIL"), 20)]
    saved = {"il": "IL", "out": "PG", "guard": "G"}
    result = optimize_lineup(LEAGUE_SLOTS, players, saved_slots=saved)
    assert slots_of(result) == {"guard": "G"}
    assert set(result.benched_player_ids) == {"il", "out"}


def test_repeated_runs_and_input_order_give_identical_output():
    players, saved = _dec28()
    first = optimize_lineup(LEAGUE_SLOTS, players, saved_slots=saved)
    for seed in range(5):
        shuffled = players[:]
        random.Random(seed).shuffle(shuffled)
        again = optimize_lineup(LEAGUE_SLOTS, shuffled, saved_slots=dict(reversed(list(saved.items()))))
        assert [(row.player_id, row.slot) for row in again.assignments] == [
            (row.player_id, row.slot) for row in first.assignments]
        assert again.open_starting_slots == first.open_starting_slots


def test_no_saved_slots_and_empty_saved_slots_give_the_same_assignment():
    players, _saved = _dec28()
    assert slots_of(optimize_lineup(LEAGUE_SLOTS, players)) == slots_of(
        optimize_lineup(LEAGUE_SLOTS, players, saved_slots={}))


# --- property test: primary objective preserved; changes minimal (brute force) -----------------------------------

SHAPES = [("PG", "G", "UTIL"), ("PG", "SG", "G", "UTIL"), ("SG", "G", "UTIL"), ("SG", "SF", "G", "F", "UTIL"),
    BARRETT_LIKE, ("SF", "F", "UTIL"), JOHNSON_LIKE, ("PF", "F", "UTIL"), ("PF", "C", "F", "UTIL"), CENTER]


def _brute(slots, players, saved):
    """Exhaustive (starts, exact value, -uncertain) maximum and the minimum changes among those optima."""
    best = None
    best_changes = None
    n = len(players)

    def visit(index, used, assigned):
        nonlocal best, best_changes
        if index == len(slots):
            chosen = [players[j] for j in assigned.values()]
            value = sum((Fraction(p.historical_value) * p.playable_games for p in chosen), Fraction(0))
            uncertain = sum(p.status_state == "NO_CURRENT_YAHOO_DESIGNATION" for p in chosen)
            key = (len(chosen), value, -uncertain)
            final = {players[j].player_id: slots[i] for i, j in assigned.items()}
            moved = sum((final[p.player_id] != saved.get(p.player_id)) if p.player_id in final
                else (saved.get(p.player_id) in STARTING) for p in players)
            if best is None or key > best:
                best, best_changes = key, moved
            elif key == best:
                best_changes = min(best_changes, moved)
            return
        visit(index + 1, used, assigned)
        for j in range(n):
            if not used & (1 << j) and strict_accepts(slots[index], players[j].positions):
                visit(index + 1, used | (1 << j), {**assigned, index: j})

    visit(0, 0, {})
    return best, best_changes


def test_property_primary_objective_preserved_and_changes_minimal_on_random_rosters():
    rng = random.Random(20261228)
    slots = ["PG", "SG", "G", "SF", "PF", "F", "C", "UTIL"]
    for case in range(60):
        players = []
        for index in range(rng.randint(3, 7)):
            # Coarse values create many exact ties; healthy vs no-designation varies the uncertainty key.
            players.append(LineupPlayer(
                player_id=f"p{index}", player_name=f"P{index}", positions=rng.choice(SHAPES),
                playable_games=1, historical_value=float(rng.choice([10, 20, 20, 30])),
                status_state=rng.choice(["NO_CURRENT_YAHOO_DESIGNATION", "AVAILABLE"]), schedule_state="COMPLETE"))
        saved = {p.player_id: rng.choice(slots + ["BN", "BN"]) for p in players}
        result = optimize_lineup(slots, players, saved_slots=saved)
        unsaved = optimize_lineup(slots, players)
        (starts, value, _neg_uncertain), minimal = _brute(slots, players, saved)
        for row in result.assignments:
            assert strict_accepts(row.slot, row.positions), (case, row)
        assert result.known_playable_starts == unsaved.known_playable_starts == starts, case
        assert Fraction(result.known_value_total) == value == Fraction(unsaved.known_value_total), case
        assert changes(result, players, saved) == minimal, case
        assert changes(result, players, saved) <= changes(unsaved, players, saved), case


# --- service level: daily lineup and the per-date path used by every day of the 14-day plan -----------------------

def _candidate(player_id, name, status=None, decision="NO_CURRENT_YAHOO_DESIGNATION", value=30.0):
    return SimpleNamespace(
        player_id=player_id, player_name=name, position="", identity_mapping_state="EXACT_ID",
        yahoo_status=status, decision_status_state=decision, status_label=None, status_detail=None,
        ranking_value=SimpleNamespace(value=value, label="Historical season blend; not a projection"),
        ros=SimpleNamespace(value=value), data_quality={}, schedule=SimpleNamespace(freshness="fresh", source_row_count=1),
    )


def _context(players, saved):
    return SimpleNamespace(
        league=SimpleNamespace(league_key="478.l.50505", season=2026), players={p.player_id: p for p in players},
        roster_ids=[p.player_id for p in players], slots=list(LEAGUE_SLOTS), quality={},
        roster_capacity=SimpleNamespace(assignments=[
            SimpleNamespace(player_id=p.player_id, roster_slot=saved[p.player_id],
                slot_kind="injury" if saved[p.player_id] == "IL" else "starting" if saved[p.player_id] in STARTING
                else "bench", eligible_positions_known=True)
            for p in players]),
    )


def _service_roster():
    players = [_candidate(1, "Synthetic Barrett-like", value=33.15), _candidate(2, "Synthetic Johnson-like", value=22.95),
        _candidate(3, "Synthetic Center A", value=30.43), _candidate(4, "Synthetic Center B", value=19.70),
        _candidate(5, "Synthetic Out Guard", status="O", decision="EXCLUDED", value=40.67),
        _candidate(6, "Synthetic IL Forward", status="O", decision="EXCLUDED", value=35.0)]
    saved = {1: "SG", 2: "SF", 3: "C", 4: "C", 5: "G", 6: "IL"}
    eligible = {1: BARRETT_LIKE, 2: JOHNSON_LIKE, 3: CENTER, 4: CENTER, 5: ("G", "PG", "UTIL"), 6: ("F", "PF", "UTIL")}
    return players, saved, eligible


def _starts(plan):
    return {change.player_id: change.slot for change in plan.suggested_changes if change.action == "START"}


def test_daily_lineup_keeps_saved_legal_slots_for_barrett_and_johnson_like_players():
    players, saved, eligible = _service_roster()
    plan = build_plan(
        _context(players, saved), team_key="478.l.50505.t.9", target_date=date(2026, 12, 28),
        now=datetime(2026, 12, 28, 16, tzinfo=timezone.utc),
        date_games={p.player_id: (1, 0) for p in players}, yahoo_eligible_positions=eligible,
    )
    assert _starts(plan) == {"1": "SG", "2": "SF", "3": "C", "4": "C"}
    assert plan.known_playable_starts == 4
    bench = {change.player_id: change.action for change in plan.suggested_changes if change.action == "BENCH"}
    assert bench == {"5": "BENCH"}  # the O player in G is benched; the IL occupant is untouched
    assert "fewest changes from the saved Yahoo slots" in plan.objective


def test_fourteen_day_per_date_path_minimises_changes_every_day_without_losing_starts():
    players, saved, eligible = _service_roster()
    context = _context(players, saved)
    rng = random.Random(14)
    for offset in range(14):
        target = date(2026, 12, 28) + timedelta(days=offset)
        games = {p.player_id: (rng.choice([0, 1]), 0) for p in players}
        plan = build_plan(
            context, team_key="478.l.50505.t.9", target_date=target,
            now=datetime(2026, 12, 28, 16, tzinfo=timezone.utc),
            date_games=games, yahoo_eligible_positions=eligible,
        )
        playing = [p for p in players if games[p.player_id][0] and p.player_id not in {5, 6}]
        assert plan.known_playable_starts == len(playing), offset  # every healthy player with a game starts
        for pid, slot in _starts(plan).items():
            assert slot == saved[int(pid)], (offset, pid, slot)  # every saved slot is legal here: zero MOVEs
