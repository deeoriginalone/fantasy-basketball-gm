"""V2.3.2 review fixes (18-independent-qa.md QA-1..QA-4, 19-data-quality-review.md C1-C4, F9).

Every scenario is synthetic with an independently known answer (no database, no provider)."""

import json
from datetime import date, timedelta

import pytest

from v232_fixtures import extract, fp_stats, game, log, prior

from app.learning import backtest as bt
from app.learning import champion as ch
from app.learning import dataset as ds
from app.learning import decisions as dec
from app.learning import models as m
from app.learning import results as res
from app.learning import snapshots as snap

FIELDS = {"PTS": 1.0, "REB": 1.2, "AST": 1.5, "BLK": 3.0, "STL": 3.0, "TOV": -1.0}
GD = date(2026, 12, 30)
REPLAYED = "2026-12-28T20:30:00+00:00"


def _snapshot(kind=snap.BACKTEST_REPLAY, created="2026-12-29T18:00:00+00:00", cutoff="2026-12-29", player="P1",
        team="T1", fp=25.0, tipoff=None, replay_created_at=REPLAYED, **extra):
    return snap.PredictionSnapshot.create(kind=kind, model_version="waiver-season-blend-phase8", player_id=player,
        nba_game_id="0022600500", prediction_created_at=created, evidence_cutoff=cutoff, game_date=GD.isoformat(),
        game_tipoff=tipoff, expected_fantasy_points=fp, expected_minutes=30.0, matchup_adjustment=None,
        availability_assumptions={"team_id": team, "included_in_expected_points": False},
        uncertainty={}, data_quality={"state": "AS_OF_CONSISTENT"}, input_version="sha256:abc",
        model_artifact_version="A@1", replay_created_at=replay_created_at, **extra)


def _genuine(**over):
    values = dict(kind=snap.GENUINE_FORECAST, created="2026-12-29T16:00:00+00:00", cutoff="2026-12-29",
        replay_created_at=None, tipoff="2026-12-31T00:30:00+00:00")
    values.update(over)
    return _snapshot(**values)


# ------------------------------------------------------------------ QA-1: hash chain + head

def _store_with(tmp_path, *fps):
    store = snap.SnapshotStore(tmp_path / "s.jsonl")
    for index, value in enumerate(fps):
        store.append(_snapshot(player=f"P{index}", fp=value))
    return store


def test_qa1_records_are_chained_from_a_genesis_hash(tmp_path):
    store = _store_with(tmp_path, 10.0, 11.0, 12.0)
    lines = [json.loads(x) for x in (tmp_path / "s.jsonl").read_text().splitlines()]
    assert [d["record"]["sequence"] for d in lines] == [1, 2, 3]
    assert lines[0]["record"]["prev_record_sha256"] == snap.GENESIS
    assert lines[1]["record"]["prev_record_sha256"] == lines[0]["sha256"]
    assert lines[2]["record"]["prev_record_sha256"] == lines[1]["sha256"]
    head = json.loads(store.head_path.read_text())
    assert head["count"] == 3 and head["last_sha256"] == lines[2]["sha256"]
    assert [r["expected_fantasy_points"] for r in store.records()] == [10.0, 11.0, 12.0]


def test_qa1_deleted_middle_line_is_detected(tmp_path):
    store = _store_with(tmp_path, 10.0, 11.0, 12.0)
    lines = (tmp_path / "s.jsonl").read_text().splitlines(keepends=True)
    (tmp_path / "s.jsonl").write_text(lines[0] + lines[2])
    with pytest.raises(snap.SnapshotError, match="chain"):
        list(store.records())
    with pytest.raises(snap.SnapshotError):
        store.append(_snapshot(player="P9"))


def test_qa1_reordered_lines_are_detected(tmp_path):
    store = _store_with(tmp_path, 10.0, 11.0)
    lines = (tmp_path / "s.jsonl").read_text().splitlines(keepends=True)
    (tmp_path / "s.jsonl").write_text(lines[1] + lines[0])
    with pytest.raises(snap.SnapshotError, match="chain"):
        list(store.records())


def test_qa1_truncate_then_readd_same_identity_is_refused(tmp_path):
    """QA reproduction: append FP 25, truncate the file, append the same identity with FP 99."""
    store = snap.SnapshotStore(tmp_path / "s.jsonl")
    store.append(_snapshot(fp=25.0))
    (tmp_path / "s.jsonl").write_text("")
    with pytest.raises(snap.SnapshotError, match="head"):
        store.append(_snapshot(fp=99.0))
    with pytest.raises(snap.SnapshotError, match="head"):
        list(store.records())


def test_qa1_tail_line_deleted_or_head_removed_is_detected(tmp_path):
    store = _store_with(tmp_path, 10.0, 11.0)
    lines = (tmp_path / "s.jsonl").read_text().splitlines(keepends=True)
    (tmp_path / "s.jsonl").write_text(lines[0])
    with pytest.raises(snap.SnapshotError, match="head"):
        list(store.records())
    (tmp_path / "s.jsonl").write_text("".join(lines))
    assert len(list(store.records())) == 2
    store.head_path.unlink()
    with pytest.raises(snap.SnapshotError, match="head"):
        list(store.records())


# ------------------------------------------------------------------ QA-2: REJECT uses the CI LOWER bound

def test_qa2_reject_rule_uses_ci_lower_bound_not_upper():
    from test_v232_champion_drift_artifacts import GOOD, _summary
    straddle = _summary(pooled_mae=10.01, delta_mae=0.01, delta_mae_ci95=[-0.05, 0.03])
    assert ch.evaluate(straddle, **GOOD)["status"] == ch.KEEP  # upper > 0 but lower < 0: not significantly worse
    worse = _summary(pooled_mae=10.2, delta_mae=0.2, delta_mae_ci95=[0.01, 0.4])
    assert ch.evaluate(worse, **GOOD)["status"] == ch.REJECT
    edge = _summary(pooled_mae=10.2, delta_mae=0.2, delta_mae_ci95=[0.0, 0.4])
    assert ch.evaluate(edge, **GOOD)["status"] == ch.KEEP  # 04a: REJECT only when the lower bound is > 0


# ------------------------------------------------------------------ QA-3 / DQ F3: genuine forecast timing + team

def test_qa3_genuine_forecast_cutoff_must_not_be_after_creation():
    snap.validate(_genuine())
    with pytest.raises(snap.SnapshotError, match="cutoff"):  # QA S5: created 12-01, cutoff 12-04, game 12-05
        snap.validate(_genuine(created="2026-12-28T20:00:00+00:00", cutoff="2026-12-29"))
    snap.validate(_genuine(created="2026-12-29T08:00:00+00:00", cutoff="2026-12-29"))  # == cutoff instant (PT)
    with pytest.raises(snap.SnapshotError, match="cutoff"):
        snap.validate(_genuine(created="2026-12-29T07:59:59+00:00", cutoff="2026-12-29"))


def test_qa3_snapshot_requires_team_id():
    with pytest.raises(snap.SnapshotError, match="team"):
        snap.validate(_genuine(team=None))
    with pytest.raises(snap.SnapshotError, match="team"):
        snap.validate(_snapshot(team=""))


# ------------------------------------------------------------------ QA-4: lookback asserted equal to production

def test_qa4_model_a_lookback_equals_production_constant():
    from app.features.waivers import service
    assert m.RECENT_LOOKBACK_DAYS == service.RECENT_LOOKBACK_DAYS == 14


# ------------------------------------------------------------------ DQ C1/F1: team membership in participation

C = date(2026, 11, 17)


def _trade_extract():
    g1 = game(1, C - timedelta(days=3), "T1", "T3")
    g2 = game(2, C + timedelta(days=1), "T1", "T3")
    g3 = game(3, C + timedelta(days=2), "T2", "T3")
    g4 = game(4, C + timedelta(days=3), "T1", "T3")
    g5 = game(5, C + timedelta(days=4), "T1", "T2")
    logs = [log("P1", g1, "T1", fp_stats(20)), log("P2", g1, "T1", fp_stats(20)), log("P3", g1, "T1", fp_stats(20)),
        log("P1", g2, "T1", fp_stats(20)),              # P1 appears; P3 skips g2 but plays g4 -> DNP
        log("P1", g3, "T2", fp_stats(20)),              # P1 traded to T2
        log("P3", g4, "T1", fp_stats(20)),
        log("P1", g5, "T2", fp_stats(20))]              # P1 plays AGAINST T1: not a T1 appearance
    for g in (g2, g3, g4, g5):  # box-score fillers without pre-cutoff history (never in the population)
        logs.append(log("X" + g["game_id"][-1], g, g["away_team_id"], fp_stats(5)))
    return extract([g1, g2, g3, g4, g5], logs, [prior(p, 20.0) for p in ("P1", "P2", "P3")])


def test_c1_participation_outcome_requires_team_and_reports_unknown_membership():
    data = ds.build_dataset(_trade_extract())
    t1 = {g.game_id: g for g in data.team_games["T1"]}
    outcome = lambda p, n: m.participation_outcome(data, p, "T1", t1[f"0022600{n:03d}"])  # noqa: E731
    assert outcome("P1", 2) == ("APPEARED", None)
    assert outcome("P1", 4) == ("UNKNOWN_MEMBERSHIP", "team_changed")
    assert outcome("P1", 5) == ("UNKNOWN_MEMBERSHIP", "team_changed")  # played, but for the opponent
    assert outcome("P2", 2) == ("UNKNOWN_MEMBERSHIP", "no_later_log")
    assert outcome("P3", 2) == ("DNP", None)
    assert outcome("P3", 4) == ("APPEARED", None)
    assert outcome("P3", 5) == ("UNKNOWN_MEMBERSHIP", "no_later_log")


def test_c1_backtest_participation_counts_known_membership_and_keeps_legacy_counts():
    data = ds.build_dataset(_trade_extract())
    cfg = bt.BacktestConfig(cutoffs=(C,), final_window_end=C + timedelta(days=7), tuning_windows=(),
        evaluation_windows=(1,))
    part = bt._participation(data, cfg, bt.windows(cfg))
    assert part["players"] == 3 and part["team_games"] == 9
    assert part["appearances"] == 2 and part["dnp"] == 1
    assert part["unknown_membership"] == {"total": 6, "team_changed": 2, "no_later_log": 4, "not_yet_on_team": 0}
    assert part["appearance_rate"] == pytest.approx(2 / 3)  # appearances / (appearances + DNP)
    legacy = part["legacy_last_team_by_game_id"]
    assert legacy["appearances"] == 3 and legacy["inferred_dnp"] == 6 and legacy["team_games"] == 9
    # baseline (pre-cutoff rate 1.0 for all): P1 known 1/1 -> 0, P3 known 1/2 -> 0.5, P2 nothing known
    assert part["baseline_measured"] == 2 and part["baseline_last14_rate_mae"] == pytest.approx(0.25)
    assert part["dnp_scored_as_zero_fp"] is False


def test_c1_pre_cutoff_rate_excludes_games_before_the_player_joined_the_team():
    e = game(5, C - timedelta(days=12), "T1", "T2")
    a = game(1, C - timedelta(days=10), "T2", "T3")
    b = game(2, C - timedelta(days=8), "T1", "T3")
    c = game(3, C - timedelta(days=5), "T1", "T3")
    d = game(4, C - timedelta(days=2), "T1", "T3")
    logs = [log("Q", e, "T2", fp_stats(10)), log("Q", a, "T2", fp_stats(10)), log("Q", c, "T1", fp_stats(10))]
    for g in (e, a, b, c, d):
        logs.append(log("X" + g["game_id"][-1], g, g["away_team_id"], fp_stats(5)))
    data = ds.build_dataset(extract([e, a, b, c, d], logs))
    rate = m.participation_rate(data, "Q", C)
    # e: Q played AGAINST T1 (for T2) -> not a T1 appearance, unknown; b: Q still with T2 -> unknown;
    # c appeared; d after the last log -> last known team -> DNP
    assert rate.team_id == "T1" and rate.team_games == 2 and rate.appearances == 1 and rate.rate == pytest.approx(0.5)
    assert rate.unknown_membership == 2


# ------------------------------------------------------------------ DQ C2/F2: input_version / source as-of

def _games(status="Final"):
    return [dict(game(500, GD, "T1", "T2", status=status), game_id="0022600500")]


def test_c2_results_record_and_compare_input_version_and_source_as_of():
    logs = [log("P1", _games()[0], "T1", fp_stats(20)), log("P8", _games()[0], "T2", fp_stats(5))]
    shot = _snapshot(source_imported_at="2026-12-28T11:54:00+00:00")
    (same,) = res.match_results([shot], _games(), logs, FIELDS, input_version="sha256:abc")
    assert same.status == "MATCHED" and same.cross_extract is False
    assert same.prediction_input_version == "sha256:abc" and same.result_input_version == "sha256:abc"
    assert same.result_source_as_of == logs[0]["imported_at"]
    assert same.prediction_source_imported_at == "2026-12-28T11:54:00+00:00"
    (other,) = res.match_results([shot], _games(), logs, FIELDS, input_version="sha256:def")
    assert other.status == "MATCHED" and other.cross_extract is True and "cross-extract" in other.detail
    (unknown,) = res.match_results([shot], _games(), logs, FIELDS)
    assert unknown.cross_extract is None
    summary = res.summarize([same, other, unknown])
    assert summary["source_identity"] == {"cross_extract": 1, "same_extract": 1, "unknown": 1}


# ------------------------------------------------------------------ DQ C3/F3: no team -> IDENTITY_MISMATCH

def test_c3_snapshot_without_team_is_identity_mismatch_never_dnp():
    logs = [log("P8", _games()[0], "T1", fp_stats(5)), log("P9", _games()[0], "T2", fp_stats(5))]
    record = _snapshot(team=None).to_record()
    (row,) = res.match_results([record], _games(), logs, FIELDS)
    assert row.status == "IDENTITY_MISMATCH" and row.participated is None and row.error is None
    assert res.summarize([row])["participation"]["dnp"] == 0
    (control,) = res.match_results([_snapshot(team="T1")], _games(), logs, FIELDS)
    assert control.status == "DNP"


# ------------------------------------------------------------------ DQ C4/F4: replay lineage fields

def test_c4_replay_lineage_fields_and_exclusive_cutoff():
    record = _snapshot().to_record()
    assert record["replay_created_at"] == REPLAYED
    assert record["evidence_through"] == "2026-12-28"  # cutoff 2026-12-29 is exclusive
    snap.validate(_snapshot())
    with pytest.raises(snap.SnapshotError, match="replay_created_at"):
        snap.validate(_snapshot(replay_created_at=None))
    with pytest.raises(snap.SnapshotError, match="evidence_through"):
        snap.validate(_snapshot(evidence_through="2026-12-29"))
    with pytest.raises(snap.SnapshotError, match="replay_created_at"):
        snap.validate(_genuine(replay_created_at=REPLAYED))


def test_c4_data_quality_state_is_derived_not_hard_coded():
    derive = snap.derive_quality_state
    assert derive(None, "2026-12-29", "2026-12-20T00:00:00+00:00") == "NO_PREDICTION"
    assert derive(20.0, "2026-12-29", None) == "SOURCE_AS_OF_UNKNOWN"
    assert derive(20.0, "2026-12-29", "2026-12-28T11:54:00+00:00") == "AS_OF_CONSISTENT"
    assert derive(20.0, "2026-12-29", "2026-12-29T09:00:00+00:00") == "REPLAY_USES_LATER_IMPORT"


def test_c4_replay_snapshot_builder_derives_lineage_from_inputs():
    prediction = {"model": "E", "player_id": "P1", "game_id": "0022600500", "cutoff": "2026-12-29",
        "game_date": GD.isoformat(), "prediction": 21.5, "opponent_factor": 1.02, "team_id": "T1",
        "interval80": [-5.0, 6.0], "current_games": 9, "window": 8}
    one = snap.replay_snapshot(prediction, params={"base": "C"}, input_version="sha256:abc",
        replay_created_at=REPLAYED, source_imported_at="2026-12-29T09:00:00+00:00")
    snap.validate(one)
    assert one.kind == snap.BACKTEST_REPLAY and one.prediction_created_at == "2026-12-29T00:00:00-08:00"
    assert one.evidence_through == "2026-12-28" and one.replay_created_at == REPLAYED
    assert one.data_quality["state"] == "REPLAY_USES_LATER_IMPORT" and one.matchup_adjustment == 1.02
    two = snap.replay_snapshot(prediction, params={"base": "C"}, input_version="sha256:abc",
        replay_created_at=REPLAYED, source_imported_at="2026-12-20T00:00:00+00:00")
    assert two.data_quality["state"] == "AS_OF_CONSISTENT"
    assert one.prediction_id == two.prediction_id  # lineage fields are not part of the prediction identity


# ------------------------------------------------------------------ DQ F9: pool players without an NBA id

def test_f9_pool_players_without_nba_id_are_counted_not_silently_dropped():
    pool, excluded = dec.pool_with_nba_ids({"unrostered_pool": [{"nba_player_id": "1"}, {"nba_player_id": None},
        {"nba_player_id": ""}, {"nba_player_id": "2"}, {}]})
    assert [r["nba_player_id"] for r in pool] == ["1", "2"] and excluded == 3
