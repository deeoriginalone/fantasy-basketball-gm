"""V2.3.2 prediction snapshots (G) and actual-results tracker (H, I, J, K, duplicates, team change)."""

import json
from datetime import date, datetime, timezone

import pytest

from v232_fixtures import SCORING, fp_stats, game, log, stats

from app.learning import results as res
from app.learning import snapshots as snap

FIELDS = {"PTS": 1.0, "REB": 1.2, "AST": 1.5, "BLK": 3.0, "STL": 3.0, "TOV": -1.0}
GD = date(2026, 12, 30)


def _snapshot(kind=snap.BACKTEST_REPLAY, created="2026-12-29T18:00:00+00:00", cutoff="2026-12-29",
        game_id="0022600500", player="P1", team="T1", fp=25.0, tipoff=None, include_availability=False):
    return snap.PredictionSnapshot.create(kind=kind, model_version="waiver-season-blend-phase8", player_id=player,
        nba_game_id=game_id, prediction_created_at=created, evidence_cutoff=cutoff, game_date=GD.isoformat(),
        game_tipoff=tipoff, expected_fantasy_points=fp, expected_minutes=30.0, matchup_adjustment=None,
        availability_assumptions={"team_id": team, "included_in_expected_points": include_availability},
        uncertainty={"interval80": [15.0, 35.0]}, data_quality={"state": "available"},
        input_version="sha256:abc", model_artifact_version="A@1",
        # V2.3.2 review fix (19 F4): a replay must record its real replay instant; a genuine forecast must not
        replay_created_at="2026-12-28T20:30:00+00:00" if kind == snap.BACKTEST_REPLAY else None)


def test_g_snapshot_contract_has_every_required_field():
    record = _snapshot().to_record()
    for field in ("prediction_id", "model_version", "player_id", "nba_game_id", "prediction_created_at",
            "evidence_cutoff", "game_date", "expected_fantasy_points", "expected_minutes", "matchup_adjustment",
            "availability_assumptions", "uncertainty", "data_quality", "input_version", "model_artifact_version",
            "kind", "schema_version"):
        assert field in record
    assert record["kind"] == "BACKTEST REPLAY"


def test_g_append_only_store_refuses_overwrite_and_detects_tampering(tmp_path):
    store = snap.SnapshotStore(tmp_path / "p.jsonl")
    first = _snapshot()
    store.append(first)
    with pytest.raises(snap.SnapshotError, match="immutable"):
        store.append(first)
    with pytest.raises(snap.SnapshotError, match="immutable"):
        store.append(_snapshot(fp=99.0))  # same identity, different value: never rewritten
    assert [r["expected_fantasy_points"] for r in store.records()] == [25.0]
    lines = (tmp_path / "p.jsonl").read_text().splitlines()
    doc = json.loads(lines[0])
    doc["record"]["expected_fantasy_points"] = 30.0
    (tmp_path / "p.jsonl").write_text(json.dumps(doc) + "\n")
    with pytest.raises(snap.SnapshotError, match="checksum"):
        list(snap.SnapshotStore(tmp_path / "p.jsonl").records())


def test_g_genuine_forecast_must_precede_game_and_cutoff():
    ok = _snapshot(kind=snap.GENUINE_FORECAST, created="2026-12-30T01:00:00+00:00", cutoff="2026-12-29",
        tipoff="2026-12-31T00:30:00+00:00")
    snap.validate(ok)
    with pytest.raises(snap.SnapshotError):
        snap.validate(_snapshot(kind=snap.GENUINE_FORECAST, created="2026-12-31T01:00:00+00:00",
            tipoff="2026-12-31T00:30:00+00:00"))
    with pytest.raises(snap.SnapshotError):
        snap.validate(_snapshot(kind=snap.GENUINE_FORECAST, cutoff="2026-12-30"))
    with pytest.raises(snap.SnapshotError):  # no tipoff: must be created before the game date starts (Pacific)
        snap.validate(_snapshot(kind=snap.GENUINE_FORECAST, created="2026-12-30T09:00:00+00:00"))
    with pytest.raises(snap.SnapshotError):
        snap.validate(_snapshot(kind="FORECAST"))


def test_g_replay_created_after_game_is_allowed_only_as_backtest_replay():
    late = _snapshot(created="2027-01-05T00:00:00+00:00")
    snap.validate(late)
    assert late.kind == "BACKTEST REPLAY"


def _games(status="Final"):
    return [dict(game(500, GD, "T1", "T2", status=status), game_id="0022600500")]


def test_h_actual_result_matching_by_player_game_date_and_source():
    logs = [dict(log("P1", _games()[0], "T1", stats(pts=20, reb=10, ast=4, stl=1, blk=1, tov=2, minutes=33)))]
    logs.append(log("P9", _games()[0], "T2", fp_stats(5)))
    out = res.match_results([_snapshot()], _games(), logs, FIELDS)
    (row,) = out
    assert row.status == "MATCHED" and row.participated is True
    actual = 20 + 12 + 6 + 3 + 3 - 2
    assert row.actual_fp == pytest.approx(actual)
    assert row.error == pytest.approx(actual - 25.0) and row.abs_error == pytest.approx(abs(actual - 25.0))
    assert row.squared_error == pytest.approx((actual - 25.0) ** 2)
    assert row.source == "nba player_game_logs + nba_games" and row.payload_sha256


def test_h_game_date_mismatch_is_not_matched():
    games = [dict(_games()[0], game_date="2026-12-31")]
    (row,) = res.match_results([_snapshot()], games, [log("P1", games[0], "T1", fp_stats(10))], FIELDS)
    assert row.status == "IDENTITY_MISMATCH" and row.error is None


def test_i_dnp_is_participation_not_a_zero_fp_error():
    logs = [log("P9", _games()[0], "T2", fp_stats(5)), log("P8", _games()[0], "T1", fp_stats(5))]
    (row,) = res.match_results([_snapshot()], _games(), logs, FIELDS)
    assert row.status == "DNP" and row.participated is False
    assert row.error is None and row.actual_fp is None
    summary = res.summarize([row])
    assert summary["conditional_production"]["n"] == 0
    assert summary["participation"]["dnp"] == 1
    assert summary["expected_value"]["n"] == 0  # prediction did not include availability


def test_i_dnp_scored_in_expected_value_only_when_availability_was_included():
    logs = [log("P8", _games()[0], "T1", fp_stats(5))]
    (row,) = res.match_results([_snapshot(include_availability=True)], _games(), logs, FIELDS)
    summary = res.summarize([row])
    assert summary["expected_value"]["n"] == 1 and summary["expected_value"]["mae"] == 25.0
    assert summary["conditional_production"]["n"] == 0


def test_j_postponed_cancelled_and_live_games_are_pending_not_scored():
    for status, expected in (("PPD - Postponed", "POSTPONED"), ("Cancelled", "CANCELLED"), ("7:30 pm ET", "PENDING")):
        (row,) = res.match_results([_snapshot()], _games(status), [], FIELDS)
        assert row.status == expected and row.error is None and row.participated is None
    (row,) = res.match_results([_snapshot()], [], [], FIELDS)
    assert row.status == "PENDING"


def test_missing_box_score_is_not_dnp():
    (row,) = res.match_results([_snapshot()], _games(), [], FIELDS)
    assert row.status == "MISSING_BOX_SCORE" and row.participated is None


def test_k_late_stat_correction_detected_never_silently_rewritten():
    logs = [log("P1", _games()[0], "T1", fp_stats(20))]
    (first,) = res.match_results([_snapshot()], _games(), logs, FIELDS)
    corrected = [log("P1", _games()[0], "T1", fp_stats(23))]
    (second,) = res.match_results([_snapshot()], _games(), corrected, FIELDS, previous=[first])
    assert second.status == "STAT_CORRECTION_DETECTED"
    assert second.previous_actual_fp == 20 and second.actual_fp == 23
    assert first.actual_fp == 20 and first.status == "MATCHED"  # prior match untouched
    (same,) = res.match_results([_snapshot()], _games(), logs, FIELDS, previous=[first])
    assert same.status == "MATCHED"


def test_duplicate_game_records_are_rejected():
    games = _games() + [dict(_games()[0], game_status="Final/OT")]
    (row,) = res.match_results([_snapshot()], games, [log("P1", games[0], "T1", fp_stats(10))], FIELDS)
    assert row.status == "DUPLICATE_REJECTED" and row.error is None
    logs = [log("P1", _games()[0], "T1", fp_stats(10)), log("P1", _games()[0], "T1", fp_stats(12))]
    (row,) = res.match_results([_snapshot()], _games(), logs, FIELDS)
    assert row.status == "DUPLICATE_REJECTED"


def test_player_team_change_handled():
    logs = [log("P1", _games()[0], "T2", fp_stats(18)), log("P8", _games()[0], "T1", fp_stats(5))]
    (row,) = res.match_results([_snapshot(team="T1")], _games(), logs, FIELDS)
    assert row.status == "MATCHED" and row.team_changed is True
    other = [dict(game(501, GD, "T3", "T4"), game_id="0022600500")]
    (row,) = res.match_results([_snapshot(team="T1")], other, [log("P7", other[0], "T3", fp_stats(5))], FIELDS)
    assert row.status == "TEAM_CHANGE" and row.error is None
