"""V2.3.3 Phase J - recommendation diagnostics are reusable and never tuned to players (tests T, AH)."""

import pytest

from app.learning import diagnostics as dg


def _scenario(delta=4.56, days=((True, True, 1.14), (False, False, 0.0))):
    rows = []
    for i, (add_starts, drop_starts, gain) in enumerate(days):
        rows.append({"date": f"2026-12-{28 + i}", "add_starts": add_starts, "drop_starts": drop_starts,
            "baseline_value_total": 100.0, "scenario_value_total": 100.0 + gain, "baseline_usable_starts": 4,
            "scenario_usable_starts": 4})
    return {"model_version": "lineup-add-drop-scenario-v1", "valuation_model_version": "waiver-season-blend-phase8",
        "generated_at": "2026-12-28T22:32:34+00:00", "add_player_id": 1, "add_player_name": "Add Player",
        "drop_player_id": 2, "drop_player_name": "Drop Player", "window": "this_week", "window_start": "2026-12-28",
        "window_end": "2027-01-03", "days": rows, "totals": {"usable_starts_delta": 0, "add_usable_starts": 1,
        "drop_usable_starts": 1}, "historical_rate_estimate": {"state": "AVAILABLE", "baseline": 200.0,
        "scenario": 200.0 + delta, "delta": delta}, "uncertainty": ["Add Player: Yahoo status evidence does not "
        "establish health."], "limitations": ["x"]}


CASE = {"case": "CASE T", "add": "Add Player", "drop": "Drop Player", "claimed_delta": 4.6,
    "claimed_label": "December 28 historical-rate estimate"}


def test_diagnosis_fields_and_honest_reproducibility():
    out = dg.diagnose_case(CASE, _scenario(), model_inputs={"add": {"model_a_fpg": 20.0}, "drop": {"model_a_fpg": 18.86}},
        per_game={}, archived_original=False)
    for key in dg.FIELDS:
        assert key in out
    assert out["responsible_model"]["valuation"] == "waiver-season-blend-phase8"
    assert out["reproducibility"]["status"] == dg.NOT_REPRODUCIBLE  # original never archived: no exact proof
    assert out["reproducibility"]["current_recomputation"] == dg.MATCHES_WITHIN_ROUNDING
    assert out["hold_vs_swap"]["swap_minus_hold"] == pytest.approx(4.56)
    assert out["hold_vs_swap"]["days_add_starts"] == 1
    assert out["prediction_class"] != "GENUINE PREGAME"
    assert out["tuning_performed"] is False and out["player_exclusions"] == []


def test_mismatch_is_reported_not_adjusted():
    out = dg.diagnose_case({**CASE, "claimed_delta": 9.9}, _scenario(), model_inputs={}, per_game={},
        archived_original=False)
    assert out["reproducibility"]["current_recomputation"] == dg.DIFFERS


def test_champion_vs_challenger_only_where_supported():
    per_game = {"add": {"A": 20.0, "E": 22.0}, "drop": {"A": 18.0, "E": None}}
    out = dg.diagnose_case(CASE, _scenario(), model_inputs={}, per_game=per_game, archived_original=False)
    comp = out["champion_vs_challenger"]
    assert comp["window_estimate"]["status"] == dg.NOT_SUPPORTED
    assert comp["per_game"]["E"]["status"] == dg.NOT_SUPPORTED  # a side has no E value: never zero-filled
    assert comp["per_game"]["A"]["add_minus_drop"] == pytest.approx(2.0)
