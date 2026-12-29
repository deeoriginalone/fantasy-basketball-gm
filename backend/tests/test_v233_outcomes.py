"""V2.3.3 Phase C - observing actual results (owner prompt section 9; tests E, F, G, H, I)."""

import copy
import json
from datetime import date

import pytest

from v232_fixtures import SCORING, fp_stats, log
from v233_fixtures import TIPOFF_UTC, capture_record, game

from app.learning import dataset as ds
from app.learning import outcomes as oc

FIELDS = ds.scoring_fields_from_settings(SCORING)
DAY = date(2026, 12, 28)
AFTER = "2026-12-29T06:00:00+00:00"    # after the 00:30Z tipoff and game end
BEFORE = "2026-12-29T00:10:00+00:00"   # before tipoff


def _final(status="Final"):
    return game(1, DAY, "T1", "T2", status=status)


def _one(records, games, logs, observed_at=AFTER, previous=None):
    out = oc.observe(records, games, logs, FIELDS, observed_at=observed_at, previous=previous, input_version="v-res")
    assert len(out) == len(records)
    return out


# ---------------------------------------------------------------- E matching

def test_e_matches_player_and_game_and_records_minutes_and_source_time():
    g = _final()
    rec = capture_record("P1", g, predicted=20.0)
    row = log("P1", g, "T1", fp_stats(26.5, minutes=31.5))
    [out] = _one([rec], [g], [row])
    assert out["status"] == oc.OBSERVED and out["participation"] == oc.APPEARED
    assert out["actual_fp"] == pytest.approx(26.5) and out["actual_minutes"] == pytest.approx(31.5)
    assert out["result_source_imported_at"] == row["imported_at"] and out["observed_at"] == AFTER
    assert out["prediction_id"] == rec["prediction_id"] and out["classification"] == "GENUINE PREGAME"


def test_e_wrong_game_date_or_foreign_team_is_unknown_team_membership():
    g = _final()
    rec = capture_record("P1", g, team="T9")  # predicted team is not in this game and no log for the player
    team_log = log("X1", g, "T1", fp_stats(10))
    [out] = _one([rec], [g], [team_log])
    assert out["status"] == oc.UNKNOWN_TEAM and out["actual_fp"] is None and out["error"] is None
    [nodate] = _one([capture_record("P1", g, team=None)], [g], [team_log])
    assert nodate["status"] == oc.UNKNOWN_TEAM and nodate["participation"] is None


# ---------------------------------------------------------------- F DNP separation

def test_f_dnp_is_participation_not_a_zero_point_production_error():
    g = _final()
    rec = capture_record("P1", g, predicted=22.0)
    [out] = _one([rec], [g], [log("X1", g, "T1", fp_stats(10))])
    assert out["status"] == oc.DNP and out["participation"] == oc.DID_NOT_PLAY
    assert out["actual_fp"] is None and out["error"] is None and out["abs_error"] is None
    assert out["production_scored"] is False


# ---------------------------------------------------------------- G postponed / cancelled / not yet played

@pytest.mark.parametrize("status,expected", [("Postponed", oc.POSTPONED), ("PPD", oc.POSTPONED),
    ("Cancelled", oc.CANCELLED), ("7:30 pm ET", oc.PENDING), ("Q3 5:12", oc.PENDING)])
def test_g_postponed_cancelled_and_unfinished_games_are_never_scored(status, expected):
    g = _final(status)
    [out] = _one([capture_record("P1", g)], [g], [log("P1", g, "T1", fp_stats(30))])
    assert out["status"] == expected and out["actual_fp"] is None and out["error"] is None


def test_g_no_outcome_is_claimed_before_tipoff_even_if_a_final_row_exists():
    g = _final()
    [out] = _one([capture_record("P1", g)], [g], [log("P1", g, "T1", fp_stats(30))], observed_at=BEFORE)
    assert out["status"] == oc.PENDING and out["actual_fp"] is None
    assert "precedes" in out["detail"]


def test_g_missing_box_score_is_missing_result():
    g = _final()
    [out] = _one([capture_record("P1", g)], [g], [])
    assert out["status"] == oc.MISSING_RESULT and out["actual_fp"] is None
    [nogame] = _one([capture_record("P1", g)], [], [])
    assert nogame["status"] == oc.PENDING  # the game is not in the result extract yet


# ---------------------------------------------------------------- H late stat corrections

def test_h_late_stat_correction_keeps_the_earlier_observation_and_the_original_prediction():
    g = _final()
    rec = capture_record("P1", g, predicted=20.0)
    original = copy.deepcopy(rec)
    [first] = _one([rec], [g], [log("P1", g, "T1", fp_stats(26.0))])
    frozen = json.dumps(first, sort_keys=True)
    [second] = _one([rec], [g], [log("P1", g, "T1", fp_stats(29.0))], previous=[first])
    assert second["status"] == oc.LATE_STAT_CORRECTION
    assert second["previous_actual_fp"] == pytest.approx(26.0) and second["actual_fp"] == pytest.approx(29.0)
    assert second["error"] == pytest.approx(9.0)
    assert json.dumps(first, sort_keys=True) == frozen and rec == original
    assert second["original_prediction_sha256"] == first["original_prediction_sha256"]


def test_h_unchanged_payload_on_reobservation_is_not_a_correction():
    g = _final()
    rec = capture_record("P1", g)
    [first] = _one([rec], [g], [log("P1", g, "T1", fp_stats(26.0))])
    [again] = _one([rec], [g], [log("P1", g, "T1", fp_stats(26.0))], previous=[first])
    assert again["status"] == oc.OBSERVED


# ---------------------------------------------------------------- I error arithmetic

@pytest.mark.parametrize("predicted,actual,error,sq", [(20.0, 26.5, 6.5, 42.25), (30.0, 18.0, -12.0, 144.0),
    (15.25, 15.25, 0.0, 0.0)])
def test_i_error_is_actual_minus_predicted(predicted, actual, error, sq):
    g = _final()
    [out] = _one([capture_record("P1", g, predicted=predicted)], [g], [log("P1", g, "T1", fp_stats(actual))])
    assert out["error"] == pytest.approx(error) and out["abs_error"] == pytest.approx(abs(error))
    assert out["squared_error"] == pytest.approx(sq)


def test_duplicate_logs_are_rejected_and_summary_separates_participation():
    g = _final()
    recs = [capture_record("P1", g), capture_record("P2", g, prediction_id="p2"), capture_record("P3", g,
        prediction_id="p3")]
    logs = [log("P1", g, "T1", fp_stats(20)), log("P2", g, "T1", fp_stats(20)), log("P2", g, "T1", fp_stats(21))]
    out = _one(recs, [g], logs)
    assert [o["status"] for o in out] == [oc.OBSERVED, oc.DUPLICATE_REJECTED, oc.DNP]
    summary = oc.summarize(out)
    assert summary["conditional_production"]["n"] == 1
    assert summary["participation"] == {"appeared": 1, "did_not_play": 1, "unknown": 1}
    assert summary["observed_genuine_pregame"] == 1


def test_replay_and_shadow_classes_are_carried_never_upgraded():
    g = _final()
    recs = [capture_record("P1", g, model="B", classification="SHADOW PREDICTION")]
    [out] = _one(recs, [g], [log("P1", g, "T1", fp_stats(20))])
    assert out["classification"] == "SHADOW PREDICTION"
    assert oc.summarize([out])["observed_genuine_pregame"] == 0
