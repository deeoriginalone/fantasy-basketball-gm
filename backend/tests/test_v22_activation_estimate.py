"""V2.2 B4b: historical-rate estimate for the hypothetical IL activation scenario.

Synthetic fixtures only. The estimate reuses the pair scenario's per-date known_value_total (the existing optimizer's
historical value x known playable games for every starter) and its value-complete rules; no new scoring formula.
Slots PG, C, UTIL. Values: 1 PG 30, 2 PG 20, 3 C 25, 4 C 40 (activated), 5 SF 10 (drop).
Games (D index): 1 [0,1,3], 2 [0,1,2], 3 [0,2], 4 [0,1,2,3], 5 [0].
Baseline (4 in IL): D0 1+3+2 = 75, D1 1+2 = 50, D2 2+3 = 45, D3 1 = 30 -> 200.
Scenario (4 active, 5 dropped): D0 1+4+3 = 95, D1 1+4+2 = 90, D2 2+4+3 = 85, D3 1+4 = 70 -> 340.
Activated contribution 4 x 40 = 160 -> confirmed scenario 180 (D0 loses Guard B's start: -20).
"""

from datetime import timedelta

import pytest

from test_v22_lineup_today import _activate, _activation_context, _activation_evidence, _scenario_mod


def _activate_with(context, *, unknown=None, window="next_7_days", activate_id=4, drop_id=5):
    from app.features.lineup.service import assemble_activation_scenario, scenario_dates
    sc = _scenario_mod()
    inputs = sc._inputs(context)
    inputs.eligible_positions[4] = ("C",)
    dates = scenario_dates(sc.TODAY, 2026, window)
    roster = list(context.roster_ids)
    scenario_ids = [pid for pid in roster if pid != drop_id]
    baseline, scenario = _activation_evidence(roster, dates), _activation_evidence(scenario_ids, dates)
    for internal_id, days in (unknown or {}).items():
        for day in days:
            for evidence in (baseline, scenario):
                evidence[day].date_games.pop(internal_id, None)
                evidence[day].verified_ids.discard(internal_id)
    return assemble_activation_scenario(
        inputs, team_key=sc.TEAM, activate_id=activate_id, drop_id=drop_id, window=window, dates=dates, now=sc.NOW,
        baseline_evidence=baseline, scenario_evidence=scenario,
    )


def test_activation_estimate_under_d_separates_confirmed_from_conditional():
    result = _activate(_activation_context())
    estimate = result.historical_rate_estimate
    assert estimate.state == "AVAILABLE"
    assert estimate.label == "HISTORICAL-RATE SCENARIO ESTIMATE"
    assert estimate.baseline == pytest.approx(200.0)
    assert estimate.conditional_estimate == pytest.approx(340.0)
    assert estimate.conditional_delta == pytest.approx(140.0)
    assert estimate.activated_conditional_value == pytest.approx(160.0)
    assert estimate.confirmed_estimate == pytest.approx(180.0)
    assert estimate.confirmed_delta == pytest.approx(-20.0)
    assert estimate.delta == estimate.confirmed_delta, "the headline delta never includes conditional value"
    assert estimate.status_label == "GAME STATUS UNCERTAIN (D)"
    assert "not a projection" in estimate.basis


def test_activation_estimate_days_reuse_the_per_date_known_value_totals():
    result = _activate(_activation_context())
    estimate = result.historical_rate_estimate
    assert estimate.baseline == pytest.approx(sum(day.baseline_value_total for day in result.days))
    assert estimate.conditional_estimate == pytest.approx(sum(day.scenario_value_total for day in result.days))
    assert estimate.activated_conditional_value == pytest.approx(sum(day.activated_value for day in result.days))
    sc = _scenario_mod()
    by_date = {day.date: day for day in result.days}
    assert by_date[sc.D[0]].activated_value == pytest.approx(40.0)
    assert by_date[sc.D[0]].baseline_value_total == pytest.approx(75.0)
    assert by_date[sc.D[0]].scenario_value_total == pytest.approx(95.0)
    assert by_date[sc.D[4]].activated_value == 0.0


def test_activation_estimate_without_a_designation_has_confirmed_equal_to_conditional():
    result = _activate(_activation_context(status=None, decision="NO_CURRENT_YAHOO_DESIGNATION"))
    estimate = result.historical_rate_estimate
    assert estimate.state == "AVAILABLE"
    assert estimate.confirmed_estimate == estimate.conditional_estimate == pytest.approx(340.0)
    assert estimate.delta == estimate.confirmed_delta == pytest.approx(140.0)
    assert estimate.activated_conditional_value == 0.0
    assert estimate.status_label is None


def test_activation_estimate_without_drop_reuses_open_spot():
    result = _activate(_activation_context(open_spots=1), drop_id=None)
    estimate = result.historical_rate_estimate
    assert estimate.state == "AVAILABLE"
    assert estimate.conditional_estimate is not None and estimate.confirmed_estimate is not None
    assert estimate.confirmed_estimate <= estimate.conditional_estimate


def test_activation_estimate_with_unknown_schedule_is_not_estimable_never_zero_filled():
    sc = _scenario_mod()
    result = _activate_with(_activation_context(), unknown={1: [sc.D[1]]})
    estimate = result.historical_rate_estimate
    assert estimate.state == "NOT_ESTIMABLE"
    assert (estimate.baseline, estimate.confirmed_estimate, estimate.conditional_estimate) == (None, None, None)
    assert (estimate.delta, estimate.confirmed_delta, estimate.conditional_delta) == (None, None, None)
    assert estimate.activated_conditional_value is None
    assert estimate.reasons and any("INCOMPLETE" in reason for reason in estimate.reasons)
    assert estimate.status_label == "GAME STATUS UNCERTAIN (D)"


def test_activation_estimate_with_missing_activated_value_is_not_estimable():
    context = _activation_context()
    context.players[4].ranking_value.value = None
    result = _activate_with(context)
    estimate = result.historical_rate_estimate
    assert estimate.state == "NOT_ESTIMABLE"
    assert estimate.delta is None and estimate.confirmed_estimate is None
    assert any("value" in reason.lower() for reason in estimate.reasons)


def test_activation_estimate_for_unknown_status_uses_a_generic_uncertain_label():
    result = _activate(_activation_context(status=None, decision="UNKNOWN"))
    estimate = result.historical_rate_estimate
    assert estimate.status_label == "GAME STATUS UNCERTAIN (UNKNOWN)"
    assert estimate.delta == estimate.confirmed_delta
    assert estimate.confirmed_estimate < estimate.conditional_estimate


def test_activation_estimate_is_serialized_in_the_scenario():
    payload = _activate(_activation_context()).model_dump(mode="json")
    estimate = payload["historical_rate_estimate"]
    assert set(estimate) >= {"state", "label", "baseline", "confirmed_estimate", "conditional_estimate",
                             "confirmed_delta", "conditional_delta", "delta", "activated_conditional_value",
                             "status_label", "basis", "reasons"}
    assert set(payload["days"][0]) >= {"baseline_value_total", "scenario_value_total", "activated_value"}
