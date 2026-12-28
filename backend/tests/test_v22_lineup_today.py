"""V2.2 B3/B4: today's future-tip-off SCHEDULED rows, surfaced Yahoo-check uncertainty, and the activate scenario.

Synthetic fixtures only. A today row imported before the Pacific date is accepted only with a consistent, future,
timezone-aware tip-off instant (the DQ guardian's conditions); every failure stays unknown, never zero.
"""

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from test_lineup_schedule_completeness import (
    IMPORTED as SC_IMPORTED, _only_game, _teams_off, _teams_on, complete_manifest,
)

TARGET = date(2027, 1, 5)
EARLY = datetime(2027, 1, 4, 18, tzinfo=timezone.utc)          # 10:00 PST on the previous Pacific date
TIP = "2027-01-06T00:00:00Z"                                     # 7:00 pm ET / 4:00 pm PT on TARGET
NOW = datetime(2027, 1, 5, 20, tzinfo=timezone.utc)              # 12:00 PST on TARGET
TIP_AT = datetime(2027, 1, 6, tzinfo=timezone.utc)


def _service():
    from app.features.lineup import service
    return service


def _row(*, tip=TIP, text="7:00 pm ET", code=1, postponed="N", imported=EARLY, day=TARGET, game="0022600601",
         nba_id="p1"):
    return _service().ScheduleRow(nba_id, game, day, text, imported, code, postponed, text, day,
                                  game_datetime_utc=tip)


def _classify(rows, *, now=NOW, manifest=None, teams=None, roster=(1,), today=TARGET):
    return _service().classify_date_schedules(
        rows,
        dates=[TARGET],
        today=today,
        nba_id_to_internal={f"p{internal}": internal for internal in roster},
        roster_ids=list(roster),
        schedule_collision_ids=set(),
        player_names={internal: f"Player {internal}" for internal in roster},
        manifest=manifest,
        current_team_ids=teams,
        now=now,
    )[TARGET]


def _assert_unknown(day, internal_id=1):
    games = day.date_games.get(internal_id)
    assert games is None or games[0] is None, f"must stay unknown, never zero or counted: {games}"
    assert internal_id not in day.verified_ids


# --- RED 4: future tip-off today rows -----------------------------------------------------------------------------

def test_red4_future_tipoff_today_row_imported_before_pacific_date_is_counted_with_a_qualifying_note():
    day = _classify([_row()])
    assert day.date_games[1] == (1, 0)
    assert day.stale_ids == set()
    assert "not refreshed since" in day.player_notes[1]
    assert "postponements" in day.player_notes[1]
    assert any("not refreshed since" in note for note in day.completeness_notes), "uncertainty caps at QUALIFIED"


def test_without_now_the_previous_stale_behavior_is_unchanged():
    day = _classify([_row()], now=None)
    assert 1 in day.stale_ids and day.date_games[1] == (None, 0)


@pytest.mark.parametrize("now", [TIP_AT, TIP_AT + timedelta(seconds=1)], ids=["now_eq_tip", "tip_plus_1s"])
def test_dq_tipped_or_tipping_game_stays_unknown(now):
    _assert_unknown(_classify([_row()], now=now))


@pytest.mark.parametrize("tip", [None, 1767657600, "2027-01-06T00:00:00", "not-a-time", "", "2027-13-45T00:00:00Z"],
                         ids=["missing", "non_string", "naive", "garbage", "empty", "invalid_date"])
def test_dq_missing_or_malformed_tipoff_stays_unknown(tip):
    _assert_unknown(_classify([_row(tip=tip)]))


def test_dq_pacific_and_et_date_mismatch_stays_unknown():
    # 2027-01-05T04:00Z is 11:00 pm ET and 8:00 pm PT on 2027-01-04: both dates disagree with the Jan 5 row.
    _assert_unknown(_classify([_row(tip="2027-01-05T04:00:00Z", text="11:00 pm ET")],
                              now=datetime(2027, 1, 5, 1, tzinfo=timezone.utc)))


def test_dq_et_date_mismatch_stays_unknown():
    # 2027-01-06T05:00Z is 9:00 pm PT on Jan 5 (Pacific date matches) but 12:00 am ET on Jan 6 (ET date disagrees).
    _assert_unknown(_classify([_row(tip="2027-01-06T05:00:00Z", text="12:00 am ET")]))


@pytest.mark.parametrize("text", ["7:30 pm ET", "7:00 PM", "TBD", ""], ids=["other_time", "no_zone", "tbd", "blank"])
def test_dq_status_text_and_tipoff_time_mismatch_stays_unknown(text):
    _assert_unknown(_classify([_row(text=text)]))


def test_dq_status_one_but_tipped_before_import_stays_unknown():
    # The 2026-12-27 03:35Z case: imported 5 minutes after tip-off with a stale status 1 (same Pacific date).
    imported = TIP_AT + timedelta(minutes=5)
    _assert_unknown(_classify([_row(imported=imported)], now=imported + timedelta(minutes=1)))
    # Clock skew: even with `now` before the tip, a tip-off at or before the import is never accepted.
    _assert_unknown(_classify([_row(imported=TIP_AT)], now=NOW))


def test_dq_status_two_stays_unknown():
    day = _classify([_row(code=2, text="Q2 5:12")])
    _assert_unknown(day)
    assert day.game_status_uncertainty


@pytest.mark.parametrize("postponed", ["Y", "P", None, ""])
def test_dq_postponed_not_n_is_never_counted(postponed):
    _assert_unknown(_classify([_row(postponed=postponed)]))


def test_dq_import_too_far_before_tipoff_stays_unknown():
    _assert_unknown(_classify([_row(imported=TIP_AT - timedelta(hours=37))]))


# --- manifest zero-game for today ---------------------------------------------------------------------------------

def _manifest():
    return complete_manifest(imported=EARLY)


def test_manifest_team_without_a_game_today_is_a_verified_zero_with_a_note_when_now_is_given():
    manifest = _manifest()
    team = _teams_off(manifest, TARGET)[0]
    day = _classify([], manifest=manifest, teams={1: team})
    assert day.date_games[1] == (0, 0) and day.verified_ids == {1}
    assert any("not refreshed since" in note or "imported before" in note for note in day.completeness_notes)


def test_manifest_team_with_future_tipoff_row_today_is_verified_and_qualified():
    manifest = _manifest()
    team = _teams_on(manifest, TARGET)[0]
    day = _classify([_row(game=_only_game(manifest, team, TARGET))], manifest=manifest, teams={1: team})
    assert day.date_games[1] == (1, 0) and day.verified_ids == {1}
    assert day.completeness_notes


def test_dq_team_whose_only_game_already_tipped_stays_unknown_never_zero():
    manifest = _manifest()
    team = _teams_on(manifest, TARGET)[0]
    day = _classify([_row(game=_only_game(manifest, team, TARGET))], manifest=manifest, teams={1: team},
                    now=TIP_AT + timedelta(minutes=10))
    _assert_unknown(day)
    assert day.date_games[1] != (0, 0)


def test_manifest_team_game_without_player_row_today_stays_unknown():
    manifest = _manifest()
    team = _teams_on(manifest, TARGET)[0]
    _assert_unknown(_classify([], manifest=manifest, teams={1: team}))


# --- B3 surfaced fields ---------------------------------------------------------------------------------------------

def _scenario_mod():
    import test_lineup_scenario
    return test_lineup_scenario


def test_lineup_response_surfaces_transaction_eligibility_il_states_and_slot_date():
    from app.features.lineup.service import DateScheduleEvidence, _assemble_date
    from app.features.lineup.contracts import LineupGame
    from app.features.waivers.contracts import TransactionEligibility
    sc = _scenario_mod()
    context = sc._context()
    eligibility = TransactionEligibility(state="YAHOO_CHECK_REQUIRED", reasons=["Synthetic Injured D holdover."])
    context.roster_capacity.transaction_eligibility = eligibility
    context.roster_capacity.assignment_as_of = sc.TODAY - timedelta(days=1)
    for row in context.roster_capacity.assignments:
        row.il_state = "POSSIBLE_IL_HOLDOVER" if row.player_id == 4 else None
        row.player_name = context.players[row.player_id].player_name
    inputs = sc._inputs(context)
    evidence = sc._evidence(context.roster_ids, [sc.D[0]], unknown={1: [sc.D[0]]})[sc.D[0]]
    evidence.player_games[1] = [LineupGame(game_id="0022600101", game_date=sc.D[0], status_label="7:00 pm ET")]
    response, _ = _assemble_date(inputs, sc.TEAM, sc.D[0], sc.NOW, evidence)
    assert response.transaction_eligibility == eligibility
    assert [(row.player_id, row.il_state) for row in response.il_states] == [(4, "POSSIBLE_IL_HOLDOVER")]
    assert response.slot_assignment_as_of == sc.TODAY - timedelta(days=1)
    assert any("Yahoo transaction eligibility" in note for note in response.uncertainty)
    assert any("slot assignments describe" in note for note in response.uncertainty)
    assert response.optimization_status != "EXACT"
    guard = next(row for row in [*response.recommended_starters, *response.recommended_bench] if row.player_id == "1")
    assert guard.known_scheduled_games is None and guard.games
    assert guard.schedule_note and "participation" in guard.schedule_note


def test_today_limitation_text_describes_the_tipoff_refinement():
    from app.features.lineup.service import PLAN_WINDOW_LIMITATIONS
    text = " ".join(PLAN_WINDOW_LIMITATIONS)
    assert "tip-off" in text and "Only a today schedule row imported before the Pacific date is marked stale" not in text


# --- RED 5 / RED 6 (investigate) --------------------------------------------------------------------------------

def test_red5_one_unknown_player_does_not_cause_a_global_lineup_failure():
    from app.features.lineup.optimizer import LineupPlayer, optimize_lineup
    players = [
        LineupPlayer(player_id="1", player_name="Known", positions=("PG",), playable_games=1, historical_value=30.0,
                     status_state="NO_CURRENT_YAHOO_DESIGNATION"),
        LineupPlayer(player_id="2", player_name="Unknown", positions=("C",), playable_games=None, historical_value=20.0,
                     status_state="NO_CURRENT_YAHOO_DESIGNATION"),
    ]
    result = optimize_lineup(["PG", "C"], players)
    assert [(row.player_id, row.slot) for row in result.assignments] == [("1", "PG")]
    assert result.optimization_status == "INCOMPLETE"
    assert result.unresolved_open_slot_count == 1 and result.known_playable_starts == 1


def test_red6_historical_rate_estimate_is_not_estimable_without_complete_evidence():
    sc = _scenario_mod()
    response = sc._assemble(unknown={1: [sc.D[1]]})
    estimate = response.historical_rate_estimate
    assert estimate.state == "NOT_ESTIMABLE"
    assert estimate.baseline is None and estimate.scenario is None and estimate.delta is None
    assert estimate.reasons and any("INCOMPLETE" in reason for reason in estimate.reasons)


# --- B4 activate scenario -----------------------------------------------------------------------------------------

def _activation_context(*, open_spots=0, status="D", decision="UNKNOWN", second_il=False):
    sc = _scenario_mod()
    context = sc._context()
    injured = context.players[4]
    injured.yahoo_status, injured.decision_status_state = status, decision
    context.roster_capacity.open_roster_spots = open_spots
    if second_il:
        context.players[6] = sc._player(6, "Synthetic Injured J", "PF", 12.0, yahoo_status="O",
                                        status="EXCLUDED", availability="ROSTERED_BY_MANAGER")
        context.roster_ids.append(6)
        context.roster_capacity.assignments.append(SimpleNamespace(
            player_id=6, roster_slot="IL", slot_kind="injury", eligible_positions_known=True))
    return context


GAMES = {1: [0, 1, 3], 2: [0, 1, 2], 3: [0, 2], 4: [0, 1, 2, 3], 5: [0], 6: []}


def _activation_evidence(ids, dates):
    from app.features.lineup.service import DateScheduleEvidence
    sc = _scenario_mod()
    evidence = {}
    for day in dates:
        row = DateScheduleEvidence()
        for internal_id in ids:
            row.date_games[internal_id] = (1 if sc.D.index(day) in GAMES[internal_id] else 0, 0)
            row.verified_ids.add(internal_id)
        evidence[day] = row
    return evidence


def _activate(context, activate_id=4, drop_id=5, window="next_7_days"):
    from app.features.lineup.service import assemble_activation_scenario, scenario_dates, validate_activation
    sc = _scenario_mod()
    validate_activation(context, activate_id, drop_id)
    inputs = sc._inputs(context)
    inputs.eligible_positions[4] = ("C",)
    dates = scenario_dates(sc.TODAY, 2026, window)
    roster = list(context.roster_ids)
    return assemble_activation_scenario(
        inputs, team_key=sc.TEAM, activate_id=activate_id, drop_id=drop_id, window=window, dates=dates, now=sc.NOW,
        baseline_evidence=_activation_evidence(roster, dates),
        scenario_evidence=_activation_evidence([pid for pid in roster if pid != drop_id], dates),
    )


def test_activate_scenario_under_d_status_has_conditional_starts_and_zero_confirmed():
    sc = _scenario_mod()
    result = _activate(_activation_context())
    assert result.activate_player_id == 4 and result.drop_player_id == 5 and result.requires_drop is True
    assert result.activation_timing == "ACTIVATION TIMING NOT VERIFIED"
    assert result.executable is False
    by_date = {row.date: row for row in result.days}
    # Slots PG, C, UTIL. Baseline D0: 1 PG, 3 C, 2 UTIL. Activated 4 (C, 40.0) takes C, 3 (C, 25.0) moves to UTIL,
    # so Synthetic Guard B (2, 20.0) is the benched starter.
    assert all(by_date[sc.D[i]].activated_conditional_start for i in range(4))
    assert not any(row.activated_confirmed_start for row in result.days)
    assert result.totals.conditional_starts == 4 and result.totals.confirmed_starts == 0
    assert by_date[sc.D[0]].benched_starters == [2]
    assert 5 not in by_date[sc.D[0]].benched_starters, "the drop is never a benched starter"
    assert by_date[sc.D[0]].drop_started_baseline in (True, False)
    assert result.permanent_drop_gate.state == "NOT_EVALUATED"


def test_activate_scenario_with_no_designation_confirms_starts():
    result = _activate(_activation_context(status=None, decision="NO_CURRENT_YAHOO_DESIGNATION"))
    assert result.totals.confirmed_starts == result.totals.conditional_starts == 4


def test_activate_without_drop_when_a_non_injury_spot_is_open():
    result = _activate(_activation_context(open_spots=1), drop_id=None)
    assert result.requires_drop is False and result.drop_player_id is None
    assert result.permanent_drop_gate.state == "NOT_APPLICABLE"


@pytest.mark.parametrize("activate_id,drop_id,open_spots,fragment", [
    (1, 5, 0, "not in an injury slot"),
    (4, None, 0, "requires a drop"),
    (4, 5, 1, "open non-injury"),
    (4, 4, 0, "never the drop"),
    (4, 99, 0, "not on the configured team's persisted roster"),
    (4, 6, 0, "injury slot"),
])
def test_activate_validation_errors_are_422(activate_id, drop_id, open_spots, fragment):
    from app.features.lineup.service import validate_activation
    context = _activation_context(open_spots=open_spots, second_il=True)
    with pytest.raises(HTTPException) as error:
        validate_activation(context, activate_id, drop_id)
    assert error.value.status_code == 422 and fragment in str(error.value.detail)


def test_activate_with_undetermined_capacity_is_422():
    from app.features.lineup.service import validate_activation
    context = _activation_context()
    context.roster_capacity.open_roster_spots = None
    with pytest.raises(HTTPException) as error:
        validate_activation(context, 4, 5)
    assert error.value.status_code == 422 and "undetermined" in str(error.value.detail)


@pytest.mark.parametrize("query,expected", [
    ("10140:10540", [(10140, 10540)]),
    ("10140", [(10140, None)]),
    ("4:5,6", [(4, 5), (6, None)]),
])
def test_activate_query_parses(query, expected):
    from app.features.lineup.router import _parse_activate_query
    assert _parse_activate_query(query) == expected


@pytest.mark.parametrize("query", ["", "a:b", "4:", ":5", "4:5:6", "4;5", "١:٢"])
def test_activate_query_malformed_is_422(query):
    from app.features.lineup.router import _parse_activate_query
    with pytest.raises(HTTPException) as error:
        _parse_activate_query(query)
    assert error.value.status_code == 422


def test_activate_query_identical_duplicates_are_deduplicated():
    """V2.2.1 MINOR-7 (was a 422 in V2.2): identical ACTIVATE[:DROP] entries collapse to one, in order."""
    from app.features.lineup.router import _parse_activate_query
    assert _parse_activate_query("4:5,4:5") == [(4, 5)]
    assert _parse_activate_query("4,4:5,4,4:5") == [(4, None), (4, 5)]


def test_activate_permanent_drop_gate_reuses_phase9_on_a_waiver_context():
    from app.features.lineup.service import activation_drop_gate
    from test_v22_capacity_waivers import holdover_ctx
    ctx = holdover_ctx()
    ctx.players[4].components.player_value = 95
    gate = activation_drop_gate(ctx, 4, 2)
    assert gate.state in {"PASSED", "BLOCKED", "NOT_APPLICABLE"}
    assert gate.net_improvement is not None
    assert activation_drop_gate(SimpleNamespace(), 4, 2).state == "NOT_EVALUATED"
    assert activation_drop_gate(ctx, 4, None).state == "NOT_APPLICABLE"
