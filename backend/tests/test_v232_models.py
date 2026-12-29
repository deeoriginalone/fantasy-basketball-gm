"""V2.3.2 projection models: Model A parity (E/F), recency (L), shrinkage (M), minutes (N), matchup (O),
small-sample shrinkage (P), uncertainty (Q)."""

import math
from datetime import date, datetime, timedelta

import pytest

from v232_fixtures import extract, fp_stats, game, log, prior, daily_league

from app.features.waivers import production as canonical
from app.learning import dataset as ds
from app.learning import models as m

C = date(2026, 11, 17)


def _player_extract(fp_by_offset, minutes=30, prior_fpg=None, extra_logs=()):
    games, logs = [], []
    for number, (offset, value) in enumerate(sorted(fp_by_offset.items()), start=1):
        row = game(number, C + timedelta(days=offset), "T1", "T2")
        games.append(row)
        logs.append(log("P1", row, "T1", fp_stats(value, minutes)))
    for row, entry in extra_logs:
        games.append(row)
        logs.append(entry)
    return extract(games, logs, [prior("P1", prior_fpg)] if prior_fpg is not None else [])


def test_model_a_is_the_canonical_player_value_and_matches_the_phase8_formula(monkeypatch):
    # recent (last 14 days): -1, -3, -10 ; earlier: -20, -30 ; prior 25 FP/G
    data = ds.build_dataset(_player_extract({-1: 30.0, -3: 20.0, -10: 10.0, -20: 40.0, -30: 15.0}, prior_fpg=25.0))
    seen = {}
    original = canonical.player_value

    def spy(**kwargs):
        seen.update(kwargs)
        return original(**kwargs)
    monkeypatch.setattr(canonical, "player_value", spy)
    result = m.model_a(data, "P1", C)
    assert seen["mode"] in {"next_7_days", "this_week", "next_14_days"}
    assert seen["today"] == C and seen["now"].date() == C
    assert all(row.game_date < C for row in seen["recent_logs"])
    assert {row.game_date for row in seen["recent_logs"]} == {C - timedelta(days=d) for d in (1, 3, 10)}
    assert seen["earlier"].games == 2 and seen["earlier"].value == pytest.approx(27.5)
    # (30 + 20 + 10 + 40 + 15 + 2*25) / (5 + 2) = 165 / 7
    assert result.value == pytest.approx(165 / 7, abs=1e-9)
    assert result.formula_value == pytest.approx(165 / 7, abs=1e-12)
    assert result.current_games == 5 and result.prior_used


def test_model_a_without_prior_is_current_mean_and_stale_or_no_recent_is_unavailable():
    data = ds.build_dataset(_player_extract({-2: 10.0, -5: 20.0}))
    assert m.model_a(data, "P1", C).value == pytest.approx(15.0)
    stale = ds.build_dataset(_player_extract({-8: 10.0, -9: 20.0}, prior_fpg=20.0))
    assert m.model_a(stale, "P1", C).value is None  # latest game older than 7 days: production rule
    earlier_only = ds.build_dataset(_player_extract({-15: 10.0, -16: 20.0}, prior_fpg=20.0))
    assert m.model_a(earlier_only, "P1", C).value is None


def test_e_f_model_a_ignores_games_on_or_after_the_cutoff():
    base = _player_extract({-1: 30.0, -2: 10.0}, prior_fpg=20.0)
    future = _player_extract({-1: 30.0, -2: 10.0, 0: 500.0, 3: 900.0}, prior_fpg=20.0)
    assert m.model_a(ds.build_dataset(base), "P1", C).value == m.model_a(ds.build_dataset(future), "P1", C).value


def test_l_recency_weighting_exact():
    data = ds.build_dataset(_player_extract({-1: 10.0, -2: 20.0}))
    rows = m.history(data, "P1", C)
    lam = 0.1
    w1, w2 = math.exp(-lam * 1), math.exp(-lam * 2)
    assert m.recency_estimate(rows, C, lam) == pytest.approx((10 * w1 + 20 * w2) / (w1 + w2), abs=1e-12)
    assert m.recency_estimate(rows, C, 0.0) == pytest.approx(15.0)
    assert m.recency_estimate(rows, C, math.log(2)) == pytest.approx((10 * .5 + 20 * .25) / .75)
    assert m.model_b(rows, C, 0.0) == pytest.approx(15.0)
    assert m.recency_estimate((), C, 0.1) is None


def test_m_shrinkage_regression_exact_with_kish_ess():
    data = ds.build_dataset(_player_extract({-1: 20.0, -2: 20.0, -3: 20.0, -4: 20.0}, prior_fpg=10.0))
    rows = m.history(data, "P1", C)
    assert m.kish_ess([1, 1, 1, 1]) == 4
    assert m.kish_ess([1.0, 0.5]) == pytest.approx(1.5 ** 2 / 1.25)
    # lambda 0: ESS 4, k 4 -> a = 0.5 -> 0.5*20 + 0.5*10 = 15
    assert m.model_c(rows, C, 0.0, 4, data.prior["P1"].fpg) == pytest.approx(15.0)
    # without prior, HistoricalBaseline = unweighted current FP/G (a stays): result = current mean
    assert m.model_c(rows, C, 0.05, 4, None) == pytest.approx(20.0)


def test_p_small_samples_shrink_harder():
    one = ds.build_dataset(_player_extract({-1: 40.0}, prior_fpg=10.0))
    many = ds.build_dataset(_player_extract({-d: 40.0 for d in range(1, 21)}, prior_fpg=10.0))
    small = m.model_c(m.history(one, "P1", C), C, 0.0, 5, 10.0)
    large = m.model_c(m.history(many, "P1", C), C, 0.0, 5, 10.0)
    assert small == pytest.approx(1 / 6 * 40 + 5 / 6 * 10)
    assert large == pytest.approx(20 / 25 * 40 + 5 / 25 * 10)
    assert abs(small - 10) < abs(large - 10)


def test_n_minutes_projection_exact():
    data = ds.build_dataset(_player_extract({-1: 30.0, -2: 30.0}, minutes=30, prior_fpg=10.0))
    rows = m.history(data, "P1", C)
    # prior MPG 30 in fixture -> use explicit priors: MPG 20, FP/min 0.5
    pred, minutes, rate = m.model_d(rows, C, 0.0, 2, 0.0, 30, 20.0, 0.5)
    assert minutes == pytest.approx((60 + 2 * 20) / 4)            # 25
    assert rate == pytest.approx((60 + 30 * 0.5) / (60 + 30))      # 0.8333
    assert pred == pytest.approx(25 * 75 / 90)
    # without priors: unweighted current MPG and FP/min
    pred2, minutes2, rate2 = m.model_d(rows, C, 0.0, 2, 0.0, 30, None, None)
    assert (minutes2, rate2, pred2) == pytest.approx((30.0, 1.0, 30.0))


def test_o_matchup_factor_from_pre_cutoff_logs_only_and_shrunk():
    games, logs = [], []
    # T2 allowed 1.2 FP/min in 10 games (players vs T2), T3 allowed 0.8 in 10 games; league mean 1.0.
    for n in range(10):
        day = C - timedelta(days=n + 1)
        a, b = game(100 + n, day, "T1", "T2"), game(200 + n, day, "T4", "T3")
        games += [a, b]
        logs += [log(f"X{n}", a, "T1", fp_stats(36, 30)), log(f"Y{n}", b, "T4", fp_stats(24, 30))]
    future = game(999, C + timedelta(days=1), "T1", "T3")
    games.append(future)
    logs.append(log("Z", future, "T1", fp_stats(300, 30)))
    data = ds.build_dataset(extract(games, logs))
    factors = m.opponent_factors(data, C, shrink_games=10)
    # raw 1.2 and 0.8 over a 1.0 league mean; shrunk with 10 team-games toward 1: (10*1.2 + 10)/20
    assert factors["T2"].factor == pytest.approx(1.1) and factors["T2"].games == 10
    assert factors["T3"].factor == pytest.approx(0.9)
    assert m.opponent_factor(factors, "T_NEW") == 1.0  # no evidence -> exactly 1 (no invented difficulty)
    assert m.matchup_adjust(20.0, 1.1, 0.5) == pytest.approx(21.0)
    assert m.matchup_adjust(20.0, 1.1, 0.0) == 20.0


def test_q_interval_quantiles_and_coverage_exact():
    residuals = [float(x) for x in range(1, 11)]  # 1..10
    lo, hi = m.residual_interval(residuals)
    # type-7 quantiles: q10 = 1 + 0.9*1 = 1.9 ; q90 = 9 + 0.1*1 = 9.1
    assert (lo, hi) == pytest.approx((1.9, 9.1))
    assert m.quantile([5.0], 0.1) == 5.0
    assert m.residual_interval([]) is None
    assert m.games_bucket(1) == "1-4" and m.games_bucket(4) == "1-4" and m.games_bucket(5) == "5-14"
    assert m.games_bucket(15) == "15+"


def test_participation_rate_is_empirical_team_games_not_injury_probability():
    data = ds.build_dataset(daily_league(C - timedelta(days=14), 20))
    rate = m.participation_rate(data, "T1P0", C)
    team_games = [g for g in data.team_games["T1"] if C - timedelta(days=14) <= g.game_date < C]
    played = [r for r in m.history(data, "T1P0", C) if r.game_date >= C - timedelta(days=14)]
    assert rate.rate == pytest.approx(len(played) / len(team_games))
    assert rate.team_id == "T1"
