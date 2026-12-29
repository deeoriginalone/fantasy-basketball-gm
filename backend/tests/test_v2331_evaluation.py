"""V2.3.3.1 Phases D-H - actual-result readiness, genuine evaluation workflow, error measurement, out-of-sample
pattern persistence and champion protection (owner tests P, Q, R, S, T, U, V, W, X, Y and AF).

Every evaluation here is SYNTHETIC TEST: synthetic stores, synthetic NBA results. Expected numbers are computed by
hand in the test from the chosen errors, never by the code under test.
"""

import copy
import math
from datetime import date

import pytest

from test_v2331_store_selection import _identity, _select, _shadow, build
from v232_fixtures import SCORING, fp_stats, log
from v233_fixtures import game

from app.learning import capture as cap
from app.learning import dataset as ds
from app.learning import error_intelligence as ei
from app.learning import genuine_evaluation as ge
from app.learning import store_selection as sel

FIELDS = ds.scoring_fields_from_settings(SCORING)
DAY = date(2026, 12, 28)
AFTER = "2026-12-29T07:00:00+00:00"       # results read after the 00:30Z tipoff
BEFORE = "2026-12-29T00:10:00+00:00"      # before tipoff
RESULT_IMPORTED = "2026-12-29T06:30:00+00:00"


def _store(tmp_path, games=1, shadow=True):
    root, registry, _ = build(tmp_path, games=games, shadow=shadow)
    chosen = _select(root, registry)
    return chosen


def _games(chosen, status="Final"):
    ids = sorted({r["nba_game_id"] for r in chosen.records})
    out = []
    for gid in ids:
        rec = next(r for r in chosen.records if r["nba_game_id"] == gid)
        home = rec["team_id"] if rec["home"] else rec["opponent_id"]
        away = rec["opponent_id"] if rec["home"] else rec["team_id"]
        out.append({"game_id": gid, "season": "2026-27", "game_date": DAY.isoformat(), "game_status": status,
            "home_team_id": home, "away_team_id": away, "imported_at": RESULT_IMPORTED})
    return out


def _logs(chosen, actual_by_player, minutes=30.0, imported_at=RESULT_IMPORTED):
    rows = []
    for rec in chosen.records:
        if rec["model_id"] != "A" or rec["player_id"] not in actual_by_player:
            continue
        g = {"game_id": rec["nba_game_id"], "game_date": DAY.isoformat()}
        row = log(rec["player_id"], g, rec["team_id"], fp_stats(actual_by_player[rec["player_id"]], minutes))
        row["imported_at"] = imported_at
        rows.append(row)
    return rows


def _a(chosen):
    return sorted((r for r in chosen.records if r["model_id"] == "A"), key=lambda r: r["player_id"])


def _set_predictions(chosen, values):
    """Fix each model's prediction per player (identity fields untouched, so the store records stay valid)."""
    for rec in chosen.records:
        if rec["player_id"] in values:
            rec["expected_fantasy_points"] = values[rec["player_id"]][rec["model_id"]]


def _evaluate(chosen, games, logs, observed_at=AFTER, previous=None):
    return ge.evaluate(chosen, games, logs, FIELDS, observed_at=observed_at, result_input_version="synthetic-results",
        previous=previous)


# ---------------------------------------------------------------- P. prediction before tipoff

def test_p_no_outcome_before_tipoff_and_every_prediction_was_created_before_tipoff(tmp_path):
    chosen = _store(tmp_path)
    for rec in _a(chosen):
        assert rec["prediction_created_at"] < rec["scheduled_tipoff"].replace("Z", "+00:00")
    players = {r["player_id"]: 30.0 for r in _a(chosen)}
    out = _evaluate(chosen, _games(chosen), _logs(chosen, players), observed_at=BEFORE)
    assert out["counts"]["evaluated"] == 0 and out["counts"]["pending"] == out["counts"]["recorded"]
    assert out["label"] == sel.SYNTHETIC_TEST


# ---------------------------------------------------------------- Q. future-data leakage rejection

def test_q_a_record_carrying_a_source_after_its_cutoff_is_excluded_not_evaluated(tmp_path):
    chosen = _store(tmp_path, shadow=False)
    leaked = copy.deepcopy(_a(chosen)[0])
    leaked["source_import_timestamps"]["player_game_logs"] = "2026-12-29T06:00:00+00:00"   # after the cutoff
    leaked["classification"] = cap.classify_existing(leaked)
    assert leaked["classification"] == cap.LATE_OR_INVALID
    chosen.records[chosen.records.index(_a(chosen)[0])] = leaked
    players = {r["player_id"]: 30.0 for r in _a(chosen)}
    out = _evaluate(chosen, _games(chosen), _logs(chosen, players))
    row = next(r for r in out["rows"] if r["prediction_id"] == leaked["prediction_id"])
    assert row["bucket"] == ge.EXCLUDED and row["reason"] == ge.EX_LEAKAGE
    assert out["by_model"]["A"]["exclusion_reasons"] == {ge.EX_LEAKAGE: 1}


def test_q_result_rows_imported_before_tipoff_cannot_be_the_outcome(tmp_path):
    chosen = _store(tmp_path, shadow=False)
    players = {r["player_id"]: 30.0 for r in _a(chosen)}
    out = _evaluate(chosen, _games(chosen), _logs(chosen, players, imported_at="2026-12-28T20:00:00+00:00"))
    assert out["counts"]["evaluated"] == 0
    assert set(out["by_model"]["A"]["exclusion_reasons"]) == {ge.EX_RESULT_BEFORE_TIPOFF}


def test_q_evaluation_never_modifies_a_frozen_prediction(tmp_path):
    chosen = _store(tmp_path)
    frozen = copy.deepcopy(chosen.records)
    players = {r["player_id"]: 41.0 for r in _a(chosen)}
    out = _evaluate(chosen, _games(chosen), _logs(chosen, players))
    assert chosen.records == frozen
    for row in out["rows"]:
        rec = next(r for r in frozen if r["prediction_id"] == row["prediction_id"])
        assert row["predicted_fp"] == rec["expected_fantasy_points"]


# ---------------------------------------------------------------- R. final counting game requirement

@pytest.mark.parametrize("status", ["7:30 pm ET", "Halftime", "Q3 5:12", ""])
def test_r_only_final_games_enter_the_evaluation(tmp_path, status):
    chosen = _store(tmp_path, shadow=False)
    players = {r["player_id"]: 30.0 for r in _a(chosen)}
    out = _evaluate(chosen, _games(chosen, status=status), _logs(chosen, players))
    assert out["counts"]["evaluated"] == 0 and out["counts"]["pending"] == out["counts"]["recorded"]


def test_r_a_non_counting_game_is_excluded_even_when_final(tmp_path):
    chosen = _store(tmp_path, shadow=False)
    rec = copy.deepcopy(_a(chosen)[0])
    rec["nba_game_id"] = "0062600900"
    rec["classification"] = cap.classify_existing(rec)
    rec = _identity(rec)
    out = _evaluate(type(chosen)(records=[rec], provenance=chosen.provenance, evidence_label=chosen.evidence_label),
        [{**_games(chosen)[0], "game_id": "0062600900"}], [])
    assert out["rows"][0]["bucket"] == ge.EXCLUDED and out["rows"][0]["reason"] in (ge.EX_NOT_COUNTING,
        ge.EX_INVALID)


# ---------------------------------------------------------------- S. DNP participation handling

def test_s_dnp_is_a_participation_outcome_not_a_zero_point_error(tmp_path):
    chosen = _store(tmp_path, shadow=False)
    a = _a(chosen)
    played = {r["player_id"]: 25.0 for r in a[1:]}           # first player has no log: team played, he did not
    _set_predictions(chosen, {r["player_id"]: {"A": 20.0} for r in a})
    out = _evaluate(chosen, _games(chosen), _logs(chosen, played))
    row = next(r for r in out["rows"] if r["player_id"] == a[0]["player_id"])
    assert row["bucket"] == ge.PARTICIPATION and row["status"] == "DNP" and row["error"] is None
    metrics = out["by_model"]["A"]["metrics"]
    assert metrics["n"] == len(a) - 1
    assert metrics["mae"] == pytest.approx(5.0) and metrics["bias"] == pytest.approx(5.0)   # never (5*(n-1)+20)/n
    assert metrics["participation"]["did_not_play"] == 1 and metrics["participation"]["appeared"] == len(a) - 1
    assert metrics["participation"]["state"] == ge.UNAVAILABLE   # no model predicts participation


# ---------------------------------------------------------------- T. postponed-game handling

@pytest.mark.parametrize("status,expected", [("PPD", "POSTPONED"), ("Postponed", "POSTPONED"),
    ("Cancelled", "CANCELLED")])
def test_t_postponed_or_cancelled_games_are_excluded_with_their_reason(tmp_path, status, expected):
    chosen = _store(tmp_path, shadow=False)
    out = _evaluate(chosen, _games(chosen, status=status), [])
    assert out["counts"]["evaluated"] == 0
    assert out["by_model"]["A"]["exclusion_reasons"] == {expected: len(_a(chosen))}


# ---------------------------------------------------------------- U. stat correction handling

def test_u_stat_correction_uses_the_corrected_value_and_keeps_the_previous_one(tmp_path):
    chosen = _store(tmp_path, shadow=False)
    a = _a(chosen)
    _set_predictions(chosen, {r["player_id"]: {"A": 20.0} for r in a})
    first = _evaluate(chosen, _games(chosen), _logs(chosen, {r["player_id"]: 24.0 for r in a}))
    corrected = {r["player_id"]: 24.0 for r in a}
    corrected[a[0]["player_id"]] = 27.0
    second = _evaluate(chosen, _games(chosen), _logs(chosen, corrected), previous=first["observations"])
    row = next(r for r in second["rows"] if r["player_id"] == a[0]["player_id"])
    assert row["status"] == "LATE STAT CORRECTION" and row["bucket"] == ge.EVALUATED
    assert row["actual_fp"] == pytest.approx(27.0) and row["previous_actual_fp"] == pytest.approx(24.0)
    n = len(a)
    assert second["by_model"]["A"]["metrics"]["mae"] == pytest.approx((7.0 + 4.0 * (n - 1)) / n)


# ---------------------------------------------------------------- V. missing actual result

def test_v_missing_box_score_and_unknown_membership_are_excluded(tmp_path):
    chosen = _store(tmp_path, shadow=False)
    out = _evaluate(chosen, _games(chosen), [])        # Final game, no logs at all for either team
    assert out["counts"]["evaluated"] == 0
    assert out["by_model"]["A"]["exclusion_reasons"] == {"MISSING RESULT": len(_a(chosen))}
    rec = copy.deepcopy(_a(chosen)[0])
    rec["team_membership"] = {**rec["team_membership"], "status": cap.UNKNOWN_TEAM_MEMBERSHIP}
    rec["classification"] = cap.classify_existing(rec)
    out2 = _evaluate(type(chosen)(records=[rec], provenance=chosen.provenance, evidence_label=chosen.evidence_label),
        _games(chosen), _logs(chosen, {rec["player_id"]: 30.0}))
    assert out2["rows"][0]["bucket"] == ge.EXCLUDED
    assert out2["rows"][0]["reason"] in (ge.EX_MEMBERSHIP, ge.EX_INVALID)


# ---------------------------------------------------------------- W. identical champion/challenger sample

def test_w_champion_and_challenger_are_compared_only_on_identical_rows(tmp_path):
    chosen = _store(tmp_path)
    a = _a(chosen)
    # A predicts 20 for everyone; B predicts 21. B is missing one prediction (its record removed from the sample).
    _set_predictions(chosen, {r["player_id"]: {"A": 20.0, "B": 21.0} for r in a})
    dropped = next(r for r in chosen.records if r["model_id"] == "B" and r["player_id"] == a[0]["player_id"])
    chosen.records.remove(dropped)
    actual = {r["player_id"]: 24.0 for r in a}
    actual[a[0]["player_id"]] = 60.0           # a huge A error on the row B does not have
    out = _evaluate(chosen, _games(chosen), _logs(chosen, actual))
    comparison = next(c for c in out["comparisons"] if c["challenger"] == "B")
    n = len(a) - 1
    assert comparison["n_identical_rows"] == n
    assert comparison["champion_mae"] == pytest.approx(4.0) and comparison["challenger_mae"] == pytest.approx(3.0)
    assert comparison["mae_difference"] == pytest.approx(-1.0)
    # the unequal per-model MAE (A includes the 40-point miss) is never used for the comparison
    assert out["by_model"]["A"]["metrics"]["mae"] == pytest.approx((40.0 + 4.0 * n) / (n + 1))
    assert comparison["status"] == ge.INSUFFICIENT_EVIDENCE        # far below the pre-declared minimum
    assert comparison["promotion"] == ge.NO_PROMOTION


# ---------------------------------------------------------------- X. prediction error arithmetic

def test_x_error_absolute_squared_mae_rmse_bias_minutes_and_calibration(tmp_path):
    chosen = _store(tmp_path, games=2, shadow=False)
    a = _a(chosen)
    errors = [3.0, -1.0, 4.0, -2.0, 0.5, -0.5, 6.0, -6.0, 2.0, 1.0, -3.0, 0.0][: len(a)]
    _set_predictions(chosen, {r["player_id"]: {"A": 20.0} for r in a})
    actual = {r["player_id"]: 20.0 + e for r, e in zip(a, errors)}
    out = _evaluate(chosen, _games(chosen), _logs(chosen, actual, minutes=31.0))
    metrics = out["by_model"]["A"]["metrics"]
    n = len(errors)
    assert metrics["n"] == n
    assert metrics["mae"] == pytest.approx(sum(abs(e) for e in errors) / n)
    assert metrics["rmse"] == pytest.approx(math.sqrt(sum(e * e for e in errors) / n))
    assert metrics["bias"] == pytest.approx(sum(errors) / n)
    for row, e in zip(sorted((r for r in out["rows"] if r["model_id"] == "A"), key=lambda r: r["player_id"]),
            errors):
        assert row["error"] == pytest.approx(e) and row["abs_error"] == pytest.approx(abs(e))
        assert row["squared_error"] == pytest.approx(e * e) and row["actual_minutes"] == pytest.approx(31.0)
    assert metrics["minutes_error"]["state"] == ge.UNAVAILABLE      # Model A has no minutes forecast
    assert metrics["calibration"]["state"] == ge.INSUFFICIENT_EVIDENCE   # n below the pre-declared minimum
    assert out["counts"] == {"recorded": n, "evaluated": n, "participation_only": 0, "pending": 0, "excluded": 0}


def test_x_minutes_error_and_calibration_when_supported():
    rows = [{"model_id": "D", "error": e, "abs_error": abs(e), "squared_error": e * e,
        "expected_minutes": 30.0, "actual_minutes": 30.0 + m, "interval80": [-5.0, 5.0], "participation": "APPEARED"}
        for e, m in zip([1.0, -2.0, 6.0, -7.0] * 10, [2.0, -2.0, 4.0, 0.0] * 10)]
    metrics = ge.metrics(rows, participation={"appeared": 40, "did_not_play": 0})
    assert metrics["minutes_error"]["state"] == ge.AVAILABLE
    assert metrics["minutes_error"]["mae"] == pytest.approx(2.0) and metrics["minutes_error"]["n"] == 40
    assert metrics["calibration"]["state"] == ge.AVAILABLE
    assert metrics["calibration"]["coverage"] == pytest.approx(0.5)   # |1|,|2| inside [-5, 5]; 6, -7 outside
    assert metrics["calibration"]["nominal"] == 0.8


# ---------------------------------------------------------------- Y. historical versus genuine labels

def test_y_a_synthetic_store_can_never_be_reported_as_genuine(tmp_path):
    chosen = _store(tmp_path)
    fake = type(chosen)(records=chosen.records, provenance=chosen.provenance, evidence_label=sel.GENUINE_PREGAME)
    with pytest.raises(sel.StoreSelectionError, match="genuine"):
        _evaluate(fake, _games(chosen), [])
    out = _evaluate(chosen, _games(chosen), [])
    assert out["label"] == sel.SYNTHETIC_TEST and "SYNTHETIC TEST" in out["headline"]
    assert out["genuine_evaluated"] == 0


def test_y_zero_genuine_outcomes_report_pending_and_refresh_required():
    out = ge.headline(label=sel.GENUINE_PREGAME, genuine_evaluated=0, genuine_pending=359)
    assert out == "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED - 0 GENUINE PREDICTIONS EVALUATED"
    assert "REFRESH" not in ge.headline(label=sel.GENUINE_PREGAME, genuine_evaluated=5, genuine_pending=0)


# ---------------------------------------------------------------- G (Phase G). out-of-sample pattern persistence

def _pattern_rows(segment_error, n_segment=150, n_rest=300, players=60):
    rows = []
    for i in range(n_segment + n_rest):
        segment = i < n_segment
        noise = 1.0 if i % 2 == 0 else -1.0
        rows.append({"model": "A", "player_id": f"P{i % players}", "error": (segment_error if segment else 0.0)
            + noise, "rest_days": 0 if segment else 2, "recent_delta": 0.0, "opponent_id": "X"})
    return rows


def test_g_patterns_are_insufficient_without_genuine_outcomes():
    out = ge.pattern_persistence([], seed=20261229)
    assert {p["id"] for p in out["patterns"]} == {p["id"] for p in ge.PATTERNS}
    assert len(ge.PATTERNS) == 4
    assert {p["label"] for p in out["patterns"]} == {ge.INSUFFICIENT_EVIDENCE}
    assert out["corrective_weights_applied"] is False


def test_g_persistence_labels_from_synthetic_rows():
    back_to_back = next(p for p in ge.PATTERNS if p["dimension"] == "rest")
    supported = ge.pattern_persistence(_pattern_rows(3.0), seed=7, patterns=[back_to_back])["patterns"][0]
    assert supported["label"] == ge.SUPPORTED_PATTERN and supported["bias"] == pytest.approx(3.0)
    flat = ge.pattern_persistence(_pattern_rows(0.0), seed=7, patterns=[back_to_back])["patterns"][0]
    assert flat["label"] == ge.NO_PATTERN
    reversed_ = ge.pattern_persistence(_pattern_rows(-3.0), seed=7, patterns=[back_to_back])["patterns"][0]
    assert reversed_["label"] == ge.UNVERIFIED_HYPOTHESIS        # opposite direction: not the historical pattern
    small = ge.pattern_persistence(_pattern_rows(3.0, n_segment=ei.MIN_ROWS - 1), seed=7,
        patterns=[back_to_back])["patterns"][0]
    assert small["label"] == ge.INSUFFICIENT_EVIDENCE


def test_g_rest_and_recent_form_features_for_genuine_rows():
    games = [game(1, date(2026, 12, 27), "T1", "T2"), game(2, date(2026, 12, 28), "T1", "T3"),
        game(3, date(2026, 12, 25), "T3", "T4")]
    assert ge.rest_days(games, "T1", "2026-12-28") == 0
    assert ge.rest_days(games, "T3", "2026-12-28") == 2
    assert ge.rest_days(games, "T9", "2026-12-28") is None


# ---------------------------------------------------------------- H / AF. champion protection, no promotion

def test_af_no_automatic_promotion_and_champion_wording(tmp_path):
    chosen = _store(tmp_path)
    out = _evaluate(chosen, _games(chosen), [])
    assert out["champion"] == "A" and out["promotion"] == ge.NO_PROMOTION
    assert ge.PROMOTION_PENDING == "PROMOTION PENDING DECISION VALIDATION"
    for c in out["comparisons"]:
        assert c["promotion"] == ge.NO_PROMOTION
    import inspect
    source = inspect.getsource(ge)
    for token in ("registry.promote", "Registry(", "set_champion", "write_artifact"):
        assert token not in source
