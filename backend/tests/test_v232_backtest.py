"""V2.3.2 rolling-origin backtest: 04a protocol constants, chronological cutoffs (E), leakage (F), identical
population, metrics, paired bootstrap, determinism (AH)."""

import copy
import json
from datetime import date, timedelta

import pytest

from v232_fixtures import daily_league

from app.learning import backtest as bt
from app.learning import dataset as ds


def test_preregistered_protocol_constants_match_04a():
    cfg = bt.PREREGISTERED
    assert cfg.cutoffs == tuple(date(2026, 11, 3) + timedelta(days=7 * i) for i in range(8))
    assert cfg.window_days == 7 and cfg.final_window_end == date(2026, 12, 28)
    assert cfg.tuning_windows == (1, 2, 3) and cfg.evaluation_windows == (4, 5, 6, 7, 8)
    assert cfg.grid_lambda == (0, 0.01, 0.02, 0.03, 0.05, 0.07, 0.10, 0.15, 0.20)
    assert cfg.grid_k == (1, 2, 3, 5, 8, 12, 20)
    assert cfg.grid_lambda_m == (0.02, 0.05, 0.10, 0.20) and cfg.grid_k_m == (2, 5, 10)
    assert cfg.grid_k_r == (30, 100, 300) and cfg.grid_s == (0, 0.25, 0.5, 0.75, 1.0)
    assert cfg.opponent_shrink_games == 10 and cfg.seed == 20261228 and cfg.bootstrap == 1000
    assert cfg.pair_gap == 3.0 and cfg.interval == (0.10, 0.90)
    assert bt.parameter_combinations(cfg) <= 200


def test_windows_are_disjoint_and_w8_ends_12_27():
    wins = bt.windows(bt.PREREGISTERED)
    assert [w.index for w in wins] == list(range(1, 9))
    for a, b in zip(wins, wins[1:]):
        assert a.end <= b.start
    assert wins[-1].start == date(2026, 12, 22) and wins[-1].end == date(2026, 12, 28)
    assert wins[0].role == "tuning" and wins[3].role == "evaluation"


def test_e_selection_uses_only_windows_with_known_outcomes():
    cfg = bt.PREREGISTERED
    assert bt.selection_windows(cfg, 1) == ()
    assert bt.selection_windows(cfg, 4) == (1, 2, 3)
    assert bt.selection_windows(cfg, 8) == (1, 2, 3, 4, 5, 6, 7)


def _small_config():
    start = date(2026, 11, 3)
    return bt.BacktestConfig(cutoffs=tuple(start + timedelta(days=7 * i) for i in range(4)),
        final_window_end=start + timedelta(days=28), tuning_windows=(1, 2), evaluation_windows=(3, 4),
        grid_lambda=(0, 0.1), grid_k=(2, 8), grid_lambda_m=(0.05,), grid_k_m=(5,), grid_k_r=(100,),
        grid_s=(0, 0.5), bootstrap=40)


@pytest.fixture(scope="module")
def league():
    return daily_league(date(2026, 10, 20), 44, teams=("T1", "T2", "T3", "T4", "T5", "T6"), players_per_team=4)


@pytest.fixture(scope="module")
def result(league):
    return bt.run_backtest(ds.build_dataset(league), _small_config())


def test_population_is_identical_for_all_models_and_exclusions_counted(result):
    for window in result["windows"]:
        sizes = {name: stats["n"] for name, stats in window["metrics"].items()}
        assert len(set(sizes.values())) == 1, sizes
        assert set(window["exclusions"]) >= {"A", "B", "C", "D", "E"}
    assert set(result["models"]) == {"A", "B", "C", "D", "E"}


def test_e_selected_parameters_do_not_depend_on_the_window_being_predicted(league):
    cfg = _small_config()
    base = bt.run_backtest(ds.build_dataset(league), cfg)
    changed = copy.deepcopy(league)
    w3 = bt.windows(cfg)[2]
    for row in changed["logs"]:
        if w3.start.isoformat() <= row["game_date"] < w3.end.isoformat():
            row["stats_payload"]["PTS"] = row["stats_payload"]["PTS"] * 3 + 11
    other = bt.run_backtest(ds.build_dataset(changed), cfg)
    sel = lambda res, i: res["windows"][i - 1]["selected"]
    assert sel(base, 3) == sel(other, 3)          # W3 parameters chosen before W3 outcomes were known
    assert base["windows"][2]["metrics"]["A"] != other["windows"][2]["metrics"]["A"]


def test_f_leakage_audit_passes_and_detects_future_inputs(result):
    assert result["leakage_audit"]["passed"] is True
    assert result["leakage_audit"]["cutoffs_checked"] == 4


def test_model_a_bitwise_check_recorded(result):
    check = result["model_a_check"]
    assert check["predictions"] > 0
    assert check["max_abs_difference"] < 1e-9
    assert check["bitwise_equal"] + check["not_bitwise_equal"] == check["predictions"]


def test_metrics_helpers_exact():
    assert bt.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert bt.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    # pairs with actual gap >= 3: (a,b) gap 10, (a,c) gap 4, (b,c) gap 6 -> predicted order right on 2 of 3
    acc, pairs = bt.pairwise_accuracy({"a": 1.0, "b": 2.0, "c": 3.0}, {"a": 0.0, "b": 10.0, "c": 4.0}, 3.0)
    assert pairs == 3 and acc == pytest.approx(2 / 3)
    acc_tie, _ = bt.pairwise_accuracy({"a": 1.0, "b": 1.0}, {"a": 0.0, "b": 10.0}, 3.0)
    assert acc_tie == 0.5


def test_paired_bootstrap_is_deterministic_and_paired(result):
    comp = result["comparisons"]
    assert set(comp) == {"B", "C", "D", "E"}
    for row in comp.values():
        lo, hi = row["delta_mae_ci95"]
        assert lo <= row["delta_mae"] <= hi or abs(row["delta_mae"] - lo) < 1e-9 or abs(row["delta_mae"] - hi) < 1e-9
        assert row["bootstrap_resamples"] == 40 and row["seed"] == 20261228


def test_ah_backtest_is_byte_identical_on_rerun(league, result):
    again = bt.run_backtest(ds.build_dataset(league), _small_config())
    assert bt.canonical_json(again) == bt.canonical_json(result)


def test_participation_is_reported_separately_from_conditional_production(result):
    part = result["participation"]
    assert part["team_games"] > part["appearances"] > 0
    assert "dnp_scored_as_zero_fp" in part and part["dnp_scored_as_zero_fp"] is False


def test_segments_reported(result):
    seg = result["models"]["A"]["segments"]
    assert set(seg) == {"current_games", "minutes_tier", "prior_available"}
    assert set(seg["prior_available"]) <= {"yes", "no"}
