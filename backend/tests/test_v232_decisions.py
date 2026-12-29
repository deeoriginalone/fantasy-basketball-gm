"""V2.3.2 counterfactual decisions: optimizer reuse (R), Yahoo eligibility (S), IL holdover (U), transaction scenario
math (X), replacement value / permanent-drop (Y, W), owner protection (V), outcome evaluation (AD), missing waiver
history (AE)."""

from datetime import date

import pytest

from app.features.lineup import optimizer as canonical_optimizer
from app.learning import decisions as dec

P = dec.RosterPlayer
D1, D2 = date(2026, 12, 1), date(2026, 12, 2)


def test_r_decisions_reuse_the_existing_optimizer(monkeypatch):
    assert dec.optimize_lineup is canonical_optimizer.optimize_lineup
    calls = []
    original = canonical_optimizer.optimize_lineup
    monkeypatch.setattr(dec, "optimize_lineup", lambda *a, **k: calls.append(1) or original(*a, **k))
    dec.lineup_day(["PG"], [P("a", "A", ("PG", "Util"), "PG", "T1")], {"a": 1.0}, {"a"}, {"a": 3.0})
    assert calls


def test_r_lineup_day_known_answer_and_regret():
    roster = [P("a", "A", ("PG", "G", "Util"), "PG", "T1"), P("b", "B", ("C", "Util"), "C", "T2"),
        P("c", "C", ("PG", "G", "Util"), "BN", "T3"), P("d", "D", ("C", "Util"), "BN", "T4"),
        P("e", "E", ("SF", "F", "Util"), "BN", "T5")]
    values = {"a": 30.0, "b": 20.0, "c": 25.0, "d": 10.0, "e": 5.0}
    playing = {"a", "b", "c", "e"}
    actual = {"a": 25.0, "b": 40.0, "c": 10.0, "e": 50.0}
    out = dec.lineup_day(["PG", "C", "UTIL"], roster, values, playing, actual)
    assert out["label"] == dec.COUNTERFACTUAL_LABEL
    assert sorted(out["starters"]) == ["a", "b", "c"]
    assert out["expected_fp"] == pytest.approx(75.0)
    assert out["realized_fp"] == pytest.approx(75.0) and out["usable_starts"] == 3
    assert out["oracle_fp"] == pytest.approx(115.0) and out["regret"] == pytest.approx(40.0)
    assert out["bench_points"] == pytest.approx(50.0)


def test_r_started_player_who_did_not_appear_is_a_missed_start():
    roster = [P("a", "A", ("PG", "Util"), "PG", "T1"), P("b", "B", ("PG", "Util"), "BN", "T2")]
    out = dec.lineup_day(["PG"], roster, {"a": 30.0, "b": 10.0}, {"a", "b"}, {"b": 12.0})
    assert out["starters"] == ["a"] and out["usable_starts"] == 0 and out["missed_starts"] == 1
    assert out["realized_fp"] == 0 and out["oracle_fp"] == 12.0


def test_s_literal_yahoo_eligibility_g_label_never_fills_pg():
    roster = [P("f", "F", ("G", "Util"), "BN", "T1"), P("a", "A", ("PG", "Util"), "BN", "T2")]
    out = dec.lineup_day(["PG"], roster, {"f": 100.0, "a": 1.0}, {"f", "a"}, {"f": 90.0, "a": 2.0})
    assert out["starters"] == ["a"]


def test_u_il_holdover_is_never_started():
    roster = [P("g", "G", ("PG", "Util"), "IL", "T1", injury_slot=True), P("a", "A", ("PG", "Util"), "BN", "T2")]
    out = dec.lineup_day(["PG", "UTIL"], roster, {"g": 100.0, "a": 1.0}, {"g", "a"}, {"g": 90.0, "a": 2.0})
    assert out["starters"] == ["a"]
    assert out["oracle_fp"] == 2.0  # hindsight still respects the IL slot


def _transaction(drop_value=20.0, protected=frozenset()):
    roster = [P("a", "A", ("PG", "Util"), "PG", "T1"), P("b", "B", ("C", "Util"), "C", "T2")]
    adds = [P("h", "H", ("C", "Util"), None, "T3")]
    values = {D1: {"a": 30.0, "b": drop_value, "h": 15.0}, D2: {"a": 30.0, "b": drop_value, "h": 15.0}}
    playing = {D1: {"a", "b", "h"}, D2: {"a", "h"}}
    actual = {D1: {"a": 25.0, "b": 40.0, "h": 10.0}, D2: {"a": 25.0, "h": 12.0}}
    return dec.transaction_scenarios(["PG", "C", "UTIL"], roster, adds, [D1, D2], values, playing, actual,
        model_values={"a": 30.0, "b": drop_value, "h": 15.0}, rest_games={"a": 40, "b": 40, "h": 40},
        replacement=("r", "R", 18.0), protected=protected)


def test_x_transaction_scenario_reoptimizes_and_compares_totals():
    rows = {(s["add"], s["drop"]): s for s in _transaction()}
    s = rows[("h", "b")]
    assert s["before_expected"] == pytest.approx(80.0) and s["after_expected"] == pytest.approx(90.0)
    assert s["net_expected_gain"] == pytest.approx(10.0)
    assert s["extra_usable_starts_expected"] == 1
    assert s["before_realized"] == pytest.approx(90.0) and s["after_realized"] == pytest.approx(72.0)
    assert s["realized_gain"] == pytest.approx(-18.0)
    assert s["label"] == dec.COUNTERFACTUAL_LABEL


def test_y_w_replacement_value_and_permanent_drop_gate_use_existing_check():
    s = {(r["add"], r["drop"]): r for r in _transaction()}[("h", "b")]
    check = s["permanent_drop"]
    # drop 20 vs replacement 18 (>= add 15): excess 2.0 x (40 - 1 window game) = 78.0 > +10 gain -> blocked
    assert check["replacement_value"] == 18.0 and check["drop_excess"] == 2.0
    assert check["permanent_cost"] == 78.0 and check["supported"] is False and s["blocked"] is True
    low = {(r["add"], r["drop"]): r for r in _transaction(drop_value=5.0)}[("h", "b")]
    assert low["permanent_drop"] is None and low["blocked"] is False  # production-led: gate not applicable


def test_v_protected_players_are_never_dropped():
    rows = _transaction(drop_value=5.0, protected=frozenset({"b"}))
    assert all(r["drop"] != "b" for r in rows)


def test_ad_recommended_move_vs_hold_outcome():
    rec = dec.recommend(_transaction(drop_value=5.0))
    assert rec["model_recommended"]["add"] == "h" and rec["model_recommended"]["drop"] == "b"
    assert rec["owner_executed"] == "UNKNOWN" and rec["yahoo_confirmed"] == "UNKNOWN"
    assert rec["counterfactual_realized_gain_vs_hold"] == pytest.approx(
        rec["model_recommended"]["after_realized"] - rec["model_recommended"]["before_realized"])
    held = dec.recommend(_transaction())  # the only positive pair is blocked -> HOLD
    assert held["model_recommended"] == "HOLD" and held["counterfactual_realized_gain_vs_hold"] == 0.0


def test_ae_missing_historical_waiver_evidence_is_unavailable():
    out = dec.historical_transaction_outcome(None)
    assert out["status"] == "OUTCOME NOT VERIFIABLE"
    assert "UNAVAILABLE" in out["evidence"]
    assert dec.historical_lineup_outcome(None)["status"] == "OUTCOME NOT VERIFIABLE"


def test_x_common_coverage_mask_hides_challenger_where_a_has_no_value_and_never_zero_fills():
    from app.learning.decisions import mask_to_common_coverage
    values = {"A": {"p1": 10.0, "p2": None, "p3": 0.0}, "E": {"p1": 12.0, "p2": 30.0, "p3": 5.0}}
    masked = mask_to_common_coverage(values)
    assert masked["E"] == {"p1": 12.0, "p2": None, "p3": 5.0}
    assert masked["A"] == values["A"]
    assert values["E"]["p2"] == 30.0  # input not mutated
