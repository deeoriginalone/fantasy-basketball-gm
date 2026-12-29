"""V2.3.3 Phase F/G/L - learning cycle, champion vs challenger, experiments (tests N, O, P, Q, R, S, AH)."""

import copy
import json

import pytest

from app.learning import champion as ch
from app.learning import champion_challenger as cc
from app.learning import experiments as ex
from app.learning import learning_cycle as lc

TUNING, EVAL = (1, 2, 3), (4, 5, 6, 7, 8)


def replay_rows(bias: float = 0.0, players: int = 30, per_window: int = 60, model: str = "A") -> list[dict]:
    """Backtest-replay-shaped rows: deterministic alternating noise (mean 0 per window) plus a constant bias."""
    rows = []
    for w in range(1, 9):
        for i in range(per_window):
            pred = 15.0 + (i % 9) * 2
            noise = (1.0 if i % 2 == 0 else -1.0) + (0.25 if i % 4 < 2 else -0.25)
            rows.append({"model": model, "window": w, "player_id": f"P{i % players}", "game_id": f"G{w}-{i}",
                "game_date": f"2026-11-{w + 10:02d}", "prediction": pred, "actual": pred + bias + noise,
                "current_games": 2 + w + (i % 3), "interval80": [-6.0, 6.0]})
    return rows


SPEC = {"id": "X-TEST-SHIFT", "hypothesis": "constant bias", "model_change": "add a shrunk mean residual",
    "base_model": "A", "transform": "bias_shift", "grid": [{"k": 0}, {"k": 50}, {"k": 500}],
    "primary_metric": "mae", "secondary_metrics": ["rmse", "bias"],
    "acceptance": {"min_mae_improvement": 0.05, "ci_upper_below": 0.0},
    "regression_limits": {"max_abs_bias_increase": 0.25, "max_window_mae_worsening": 0.5}}


def _run(rows, spec=SPEC):
    return ex.run_experiment(spec, rows, tuning_windows=TUNING, evaluation_windows=EVAL, seed=20261228)


# ---------------------------------------------------------------- N chronological training

def test_n_transforms_only_see_strictly_earlier_windows(monkeypatch):
    seen = []

    def spy(params, history, row):
        seen.append((row["window"], max((h["window"] for h in history), default=0)))
        return row["prediction"]
    monkeypatch.setitem(ex.TRANSFORMS, "spy", spy)
    _run(replay_rows(), {**SPEC, "transform": "spy", "grid": [{}]})
    assert seen and all(hist < target for target, hist in seen)


def test_n_future_actuals_do_not_change_earlier_predictions():
    rows = replay_rows(bias=3.0)
    base = _run(rows)
    poisoned = copy.deepcopy(rows)
    for r in poisoned:
        if r["window"] == 8:
            r["actual"] += 100.0
    after = _run(poisoned)
    for w in (4, 5, 6, 7):
        assert base["by_window"][str(w)]["experiment_mae"] == after["by_window"][str(w)]["experiment_mae"]


# ---------------------------------------------------------------- O held-out evaluation

def test_o_selection_uses_tuning_windows_only():
    rows = replay_rows(bias=3.0)
    base = _run(rows)
    changed = copy.deepcopy(rows)
    for r in changed:
        if r["window"] in EVAL:
            r["actual"] -= 7.0
    assert _run(changed)["selected"] == base["selected"]
    assert base["training_data"]["tuning_windows"] == list(TUNING)
    assert base["evaluation_period"]["windows"] == list(EVAL)


# ---------------------------------------------------------------- P/Q rejection and champion preservation

def test_p_a_worse_challenger_is_rejected():
    spec = {**SPEC, "id": "X-BAD", "transform": "constant_shift", "grid": [{"c": 3.0}]}
    result = _run(replay_rows(bias=0.0), spec)
    assert result["result"]["mae_difference"] > 0
    assert result["promotion_verdict"] == ex.REJECTED


def test_q_best_case_is_pending_validation_and_champion_stays_a():
    result = _run(replay_rows(bias=3.0))
    assert result["result"]["mae_difference"] < 0 and result["result"]["mae_difference_ci"][1] < 0
    assert result["promotion_verdict"] == ex.PENDING_VALIDATION
    assert result["champion"] == "A" and "PROMOTED" not in ex.VERDICTS
    assert "decision" in result["promotion_reason"].lower()


def test_q_champion_rules_are_the_v232_functions_unchanged():
    assert cc.evaluate is ch.evaluate and cc.overall_verdict is ch.overall_verdict
    assert cc.PREREGISTRATION_04A_SHA256 == "9bc822dc2fef9a88ffc33a429c68b3f8bca6fd5330620b13ddd769b5cbcff125"


def test_g_extended_metrics_arithmetic_and_unavailable_minutes():
    rows = [{"model": "A", "window": 4, "player_id": "P1", "prediction": 10.0, "actual": 13.0,
             "interval80": [-2.0, 4.0]},
            {"model": "A", "window": 4, "player_id": "P2", "prediction": 20.0, "actual": 16.0,
             "interval80": [-2.0, 4.0]}]
    m = cc.extended_metrics(rows, EVAL)["A"]
    assert m["mae"] == pytest.approx(3.5) and m["rmse"] == pytest.approx((12.5) ** 0.5)
    assert m["bias"] == pytest.approx(-0.5)
    assert m["interval80_coverage"] == pytest.approx(0.5)  # +3 inside [-2,4]; -4 outside
    assert m["minutes_accuracy"]["status"] == "UNAVAILABLE"


# ---------------------------------------------------------------- R/S reproducibility and failure preservation

def test_r_experiments_are_reproducible():
    rows = replay_rows(bias=3.0)
    assert json.dumps(_run(rows), sort_keys=True) == json.dumps(_run(rows), sort_keys=True)
    assert _run(rows)["spec_sha256"] == ex.spec_sha256(SPEC)
    for field in ex.SECTION18_FIELDS:
        assert field in _run(rows)


def test_s_failed_experiments_are_preserved_and_the_search_is_bounded():
    # data are under-predicted by +3, so shifting predictions DOWN by 3 doubles the error (independently worse)
    bad = {**SPEC, "id": "X-BAD", "transform": "constant_shift", "grid": [{"c": -3.0}]}
    report = ex.run_registry([SPEC, bad], replay_rows(bias=3.0), tuning_windows=TUNING, evaluation_windows=EVAL,
        seed=20261228)
    ids = [e["id"] for e in report["experiments"]]
    assert ids == ["X-TEST-SHIFT", "X-BAD"]
    assert report["experiments"][1]["promotion_verdict"] == ex.REJECTED
    assert report["parameter_combinations"] == 4 <= ex.MAX_COMBINATIONS == 200
    with pytest.raises(ValueError):
        ex.run_registry([{**SPEC, "grid": [{"k": i} for i in range(201)]}], replay_rows(), tuning_windows=TUNING,
            evaluation_windows=EVAL, seed=1)


def test_registered_experiments_are_bounded_and_fully_specified():
    total = sum(len(spec["grid"]) for spec in ex.REGISTERED)
    assert 0 < len(ex.REGISTERED) <= 5 and total <= ex.MAX_COMBINATIONS
    for spec in ex.REGISTERED:
        for key in ("id", "hypothesis", "model_change", "base_model", "transform", "grid", "primary_metric",
                "secondary_metrics", "acceptance", "regression_limits", "targets_finding"):
            assert key in spec
        assert spec["transform"] in ex.TRANSFORMS


# ---------------------------------------------------------------- F learning cycle

def test_f_cycle_has_ten_steps_never_promotes_and_never_retrains_on_single_games():
    store = [{"classification": "GENUINE PREGAME", "outcome_status": "PENDING - OUTCOME NOT YET OBSERVED",
        "model_id": "A"}]
    cycle = lc.run_cycle({}, store, sources={})
    assert [s["step"] for s in cycle["steps"]] == list(range(1, 11))
    assert cycle["promotion"] == lc.NO_PROMOTION and cycle["champion"] == "A"
    step3 = cycle["steps"][2]
    assert step3["status"] == lc.PENDING and "1" in step3["detail"]
    assert lc.retrain_allowed(new_observed_outcomes=1) is False
    assert lc.retrain_allowed(new_observed_outcomes=lc.MIN_NEW_OUTCOMES) is True
    step7 = cycle["steps"][6]
    assert step7["status"] in (lc.NOT_RUN, lc.COMPLETED) and "chronolog" in step7["rule"].lower()
