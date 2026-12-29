"""V2.3.3 Fix Round 1 - regression tests for the independent QA (20), data-quality (21) and repository (22) findings.

Each test names its finding. Synthetic fixtures only; answers are computed independently in the test.
"""

import copy
import fcntl
import inspect
import json
import os
from datetime import date, datetime, timezone

import pytest

from v233_fixtures import (CREATED_AT, EXTRACT_READ_AT, IMPORTED, daily_league, error_rows, schedule_row,
    tipoff_payload, yahoo_membership)

from app.learning import capture as cap
from app.learning import dataset as ds
from app.learning import decision_history as dh
from app.learning import error_intelligence as ei
from app.learning import experiments as ex
from app.learning import learning_summary as ls
from app.learning import root_cause as rc
from app.learning import taxonomy as tx

CREATED = "2026-12-28T23:00:00+00:00"


def _league():
    extract = daily_league(date(2026, 11, 20), 38)
    return extract, ds.build_dataset(extract)


def _capture(schedule, membership, models=("A",), **kw):
    _extract, data = _league()
    return cap.capture_predictions(data, schedule, created_at=CREATED_AT, evidence_cutoff=EXTRACT_READ_AT,
        models=models, membership=membership, **kw)


# ---------------------------------------------------------------- DQ #1 (C1): regular season + scheduled status

@pytest.mark.parametrize("game_id,status,payload_status,reason", [
    ("0062600001", "7:30 pm ET", "7:30 pm ET", "regular-season"),      # NBA Cup final / other non-002 games
    ("0052600001", "7:30 pm ET", "7:30 pm ET", "regular-season"),      # play-in
    ("0022600900", "PPD", "PPD", "status"),
    ("0022600900", "Postponed", "7:30 pm ET", "status"),
    ("0022600900", "7:30 pm ET", "Cancelled", "status"),
    ("0022600900", "Final", "Final", "status"),
])
def test_dq1_non_regular_season_or_not_scheduled_is_unverified(game_id, status, payload_status, reason):
    result = cap.verify_tipoff(tipoff_payload(status_text=payload_status), "2026-12-28", game_id=game_id,
        game_status=status)
    assert result["status"] == cap.UNVERIFIED and result["tipoff_utc"] is None
    assert any(reason in r for r in result["reasons"]), result
    ok = cap.verify_tipoff(tipoff_payload(), "2026-12-28", game_id="0022600900", game_status="7:30 pm ET")
    assert ok["status"] == cap.VERIFIED


def test_dq1_capture_never_makes_a_006_or_ppd_game_genuine():
    extract, _data = _league()
    schedule = [schedule_row(900, date(2026, 12, 28), "T1", "T2", tipoff_payload()),
        schedule_row(901, date(2026, 12, 28), "T3", "T4", tipoff_payload(status_text="PPD"), status="PPD")]
    schedule.append({**schedule_row(902, date(2026, 12, 28), "T1", "T3", tipoff_payload()),
        "game_id": "0062600902"})
    records = _capture(schedule, yahoo_membership(extract))
    by_game = {}
    for r in records:
        by_game.setdefault(r["nba_game_id"], set()).add(r["classification"])
    assert by_game[schedule[0]["game_id"]] == {cap.GENUINE_PREGAME}
    assert by_game[schedule[1]["game_id"]] == {cap.LATE_OR_INVALID}
    assert by_game["0062600902"] == {cap.LATE_OR_INVALID}


# ---------------------------------------------------------------- DQ #2/#3/#8 (C2): membership, availability, schedule hash

def test_dq2_record_carries_membership_availability_and_schedule_hash():
    extract, _data = _league()
    membership = yahoo_membership(extract)
    first = sorted(membership)[0]
    membership[first] = {**membership[first], "status": "O", "status_as_of": IMPORTED}
    schedule = [schedule_row(900, date(2026, 12, 28), "T1", "T2", tipoff_payload())]
    records = _capture(schedule, membership)
    assert records and all(r["schema_version"] == cap.SCHEMA_VERSION == "v233-pregame-capture-2" for r in records)
    for r in records:
        tm = r["team_membership"]
        assert tm["status"] == cap.MEMBERSHIP_CONFIRMED and tm["yahoo_team"] == r["team_id"]
        assert tm["yahoo_team_as_of"] == IMPORTED and tm["last_log_team_id"] == r["team_id"]
        assert r["availability"]["as_of"] == IMPORTED and "source" in r["availability"]
        assert r["schedule_input_version"].startswith("sha256:")
        assert r["classification"] == cap.GENUINE_PREGAME
    flagged = [r for r in records if r["player_id"] == first]
    if flagged:
        assert flagged[0]["availability"]["yahoo_status"] == "O"
    # the schedule hash changes when the schedule input changes
    other = _capture([schedule_row(900, date(2026, 12, 28), "T1", "T2", tipoff_payload(),
        imported_at="2026-12-28T11:00:00+00:00")], membership)
    assert other[0]["schedule_input_version"] != records[0]["schedule_input_version"]


def test_dq2_team_mismatch_or_missing_identity_is_unknown_team_membership_not_genuine():
    extract, _data = _league()
    membership = yahoo_membership(extract)
    schedule = [schedule_row(900, date(2026, 12, 28), "T1", "T2", tipoff_payload())]
    baseline = _capture(schedule, membership)
    traded, missing = baseline[0]["player_id"], baseline[1]["player_id"]
    membership[traded] = {**membership[traded], "team": "T4"}  # Yahoo says he was traded after his last log
    del membership[missing]
    records = {r["player_id"]: r for r in _capture(schedule, membership)}
    for pid in (traded, missing):
        r = records[pid]
        assert r["team_membership"]["status"] == cap.UNKNOWN_TEAM_MEMBERSHIP
        assert r["classification"] == cap.LATE_OR_INVALID
        assert any("UNKNOWN TEAM MEMBERSHIP" in reason for reason in r["classification_reasons"])
        cap.validate_record(r)  # stored honestly as LATE OR INVALID
    later = yahoo_membership(extract)
    later[traded] = {**later[traded], "as_of": "2026-12-28T22:41:00+00:00"}  # identity read after the cutoff
    assert {r["player_id"]: r for r in _capture(schedule, later)}[traded]["classification"] == cap.LATE_OR_INVALID
    # a genuine record cannot be relabelled after its membership is changed to unknown
    good = dict(baseline[2])
    good["team_membership"] = {**good["team_membership"], "status": cap.UNKNOWN_TEAM_MEMBERSHIP}
    with pytest.raises(cap.CaptureError):
        cap.validate_record(good)


def test_dq2_legacy_v1_records_keep_validating_unchanged():
    extract, _data = _league()
    schedule = [schedule_row(900, date(2026, 12, 28), "T1", "T2", tipoff_payload())]
    record = dict(_capture(schedule, yahoo_membership(extract))[0])
    for key in ("team_membership", "availability", "schedule_input_version"):
        record.pop(key)
    record["schema_version"] = "v233-pregame-capture-1"
    assert "v233-pregame-capture-1" in cap.LEGACY_SCHEMA_VERSIONS
    cap.validate_record(record)
    assert cap.classify_existing(record) == cap.GENUINE_PREGAME


# ---------------------------------------------------------------- QA F7: genuine only for champion model id A

def test_qa_f7_genuine_is_bound_to_model_a_not_to_a_role_string():
    tip = cap.verify_tipoff(tipoff_payload(), "2026-12-28")
    common = dict(created_at=CREATED_AT, evidence_cutoff=EXTRACT_READ_AT,
        source_import_timestamps={"player_game_logs": IMPORTED}, tipoff=tip)
    assert cap.classify(role=cap.CHAMPION_ROLE, model_id="A", **common)[0] == cap.GENUINE_PREGAME
    assert cap.classify(role=cap.CHAMPION_ROLE, model_id="B", **common)[0] == cap.SHADOW_PREDICTION
    assert cap.classify(role=cap.CHALLENGER_ROLE, model_id="A", **common)[0] == cap.SHADOW_PREDICTION
    extract, _data = _league()
    records = _capture([schedule_row(900, date(2026, 12, 28), "T1", "T2", tipoff_payload())],
        yahoo_membership(extract))
    forged = {**records[0], "model_id": "B", "role": cap.CHAMPION_ROLE}
    forged["prediction_id"] = cap.prediction_identity(forged)
    forged["idempotency_key"] = cap.idempotency_key(forged)
    with pytest.raises(cap.CaptureError):
        cap.validate_record(forged)


# ---------------------------------------------------------------- Guardian F5: single writer + cancel after append

def test_g_f5_store_has_a_single_writer_lock(tmp_path):
    extract, _data = _league()
    records = _capture([schedule_row(900, date(2026, 12, 28), "T1", "T2", tipoff_payload())],
        yahoo_membership(extract))
    store = cap.CaptureStore(tmp_path / "pregame.jsonl")
    assert store.lock_path == tmp_path / "pregame.jsonl.lock"
    with open(store.lock_path, "a") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(cap.CaptureError, match="lock"):
            store.append_many(records)
    assert not (tmp_path / "pregame.jsonl").exists() or not list(store.records())
    store.append_many(records)  # lock released: the single writer proceeds
    assert len(list(store.records())) == len(records)


def test_g_f5_cancel_after_append_leaves_a_verifiable_store_and_rerun_is_a_duplicate(tmp_path):
    extract, _data = _league()
    schedule = [schedule_row(900, date(2026, 12, 28), "T1", "T2", tipoff_payload())]
    records = _capture(schedule, yahoo_membership(extract))
    store = cap.CaptureStore(tmp_path / "pregame.jsonl")

    def cancelled_run():
        store.append_many(records)
        raise KeyboardInterrupt("cancelled during the output step")

    with pytest.raises(KeyboardInterrupt):
        cancelled_run()
    assert len(list(cap.CaptureStore(tmp_path / "pregame.jsonl").records())) == len(records)
    rerun = _capture(schedule, yahoo_membership(extract))
    with pytest.raises(cap.CaptureError, match="already exists|duplicate"):
        store.append_many(rerun)
    assert len(list(store.records())) == len(records)


# ---------------------------------------------------------------- Guardian F6: disposable host only

def test_g_f6_persistence_tests_only_run_on_the_disposable_harness_host(monkeypatch):
    import test_v233_persistence as tp
    assert tp.DISPOSABLE_HOST == "fbgm-v221-db"
    monkeypatch.setattr(tp, "TEST_DATABASE_URL", "postgresql+asyncpg://test:test@db:5432/fbgm_test")

    async def never(_engine):
        raise AssertionError("must not connect")
    with pytest.raises(RuntimeError, match="disposable"):
        tp._with_database(never)


# ---------------------------------------------------------------- DQ #5 / #6 / #11 + QA F1: error intelligence

def test_dq5_minutes_dimension_is_named_pre_cutoff_mean_minutes():
    assert "pre_cutoff_mean_minutes" in ei.DIMENSIONS and "expected_minutes" not in ei.DIMENSIONS
    assert "expected_minutes" not in tx._DIMENSION_CATEGORY and "expected_minutes" not in rc._CAUSES
    assert tx._DIMENSION_CATEGORY["pre_cutoff_mean_minutes"] == "MINUTES_ERROR"
    rows = error_rows(10)
    assert all("pre_cutoff_mean_minutes" in r and "expected_minutes" not in r for r in rows)
    assert "pre_cutoff_mean_minutes" in inspect.getsource(ex._low_minutes)


def test_dq11_rest_maps_to_a_model_side_category():
    assert tx._DIMENSION_CATEGORY["rest"] == "MODEL_CALIBRATION_ERROR"
    assert "SCHEDULE ERROR" not in rc._CAUSES["rest"] and "MODEL CALIBRATION" in rc._CAUSES["rest"]


def test_dq6_benjamini_hochberg_independent_answer():
    # sorted p: 0.01 (k=1, 0.025), 0.03 (k=2, 0.05), 0.04 (k=3, 0.075), 0.20 (k=4, 0.10) -> largest k = 3
    assert ei.benjamini_hochberg([0.01, 0.04, 0.03, 0.2], 0.10) == [True, True, True, False]
    assert ei.benjamini_hochberg([0.5, 0.6], 0.10) == [False, False]
    assert ei.benjamini_hochberg([], 0.10) == []
    assert ei.FDR_Q == 0.10


def _factor_report(**patches):
    rows = []
    for i in range(6):
        rows += error_rows(160, bias=0.0, player_prefix=f"N{i}")
    hit = error_rows(400, bias=4.0, player_prefix="H")
    for r in hit:
        r["rest_days"] = 0
    for r in rows:
        r["rest_days"] = 2
    return ei.analyze(rows + hit, seed=20261228)


def _b2b(report):
    return next(s for s in report["segments"] if s["dimension"] == "rest" and s["value"] == "back-to-back")


def test_qa_f1_supported_needs_2000_resamples_and_seed_stability(monkeypatch):
    assert ei.BOOTSTRAP >= 2000 and ei.STABILITY_SEEDS == 20 and ei.STABILITY_MIN_SHARE == 0.9
    report = _factor_report()
    seg = _b2b(report)
    assert seg["label"] == ei.SUPPORTED
    assert seg["robustness"]["seeds"] == 20 and seg["robustness"]["stable"] >= 18
    assert seg["fdr"]["survives"] is True and seg["p_delta"] is not None
    pre = report["predeclared"]
    assert pre["fdr_q"] == 0.10 and pre["stability_seeds"] == 20 and pre["bootstrap"] >= 2000
    assert "appearance" in pre["appearance_conditioning"].lower()
    monkeypatch.setattr(ei, "_stable_seed_count", lambda *a, **k: 17)
    weak = _b2b(_factor_report())
    assert weak["label"] == ei.UNVERIFIED_HYPOTHESIS and "stab" in weak["note"].lower()


def test_dq6_fdr_non_survivor_is_not_supported(monkeypatch):
    monkeypatch.setattr(ei, "FDR_Q", 1e-12)
    seg = _b2b(_factor_report())
    assert seg["fdr"]["survives"] is False
    assert seg["label"] == ei.UNVERIFIED_HYPOTHESIS and "FDR" in seg["note"]


# ---------------------------------------------------------------- QA F3: mistakes reflect experiment outcomes

def test_qa_f3_mistake_records_link_the_rejected_experiment():
    report = _factor_report()
    causes = rc.root_causes(report)
    experiments = {"experiments": [{"id": "V233-EXP-3-BACK-TO-BACK", "promotion_verdict": "REJECTED",
        "result": {"mae_difference": 0.0027, "mae_difference_ci": [-0.01, 0.02]}}]}
    assert ("A", "rest", "back-to-back") in ex.TARGET_SEGMENTS["V233-EXP-3-BACK-TO-BACK"]
    mistakes = tx.prediction_mistakes(report, causes, experiments=experiments)
    [b2b] = [m for m in mistakes if "rest=back-to-back" in m["actual_outcome"]]
    assert b2b["linked_experiments"][0]["id"] == "V233-EXP-3-BACK-TO-BACK"
    assert "REJECTED" in b2b["evaluation_status"] and "pending" not in b2b["evaluation_status"].lower()
    others = [m for m in mistakes if m is not b2b]
    assert all(not m["linked_experiments"] for m in others)


# ---------------------------------------------------------------- QA F4/F5/F6: decision history

AT = "2026-12-01T18:00:00+00:00"
CUTOFF = "2026-12-01T17:30:00+00:00"


def _rec(kind, payload=None, *, recorded_at=AT, reference=None):
    return dh.decision_record(kind, decision_id="dec-1", team_key="t", fantasy_date="2026-12-01",
        recorded_at=recorded_at, evidence_cutoff=CUTOFF, model_version="m", roster_state=[],
        payload=payload or {"add": "h", "drop": "b"}, source=dh.SOURCE_OF[kind], source_reference=reference,
        context={})


def test_qa_f4_followed_requires_owner_action_after_the_recommendation():
    model = _rec(dh.MODEL_TRANSACTION, recorded_at="2026-12-01T18:00:00+00:00")
    before = _rec(dh.OWNER_TRANSACTION, recorded_at="2026-12-01T17:50:00+00:00")
    after = _rec(dh.OWNER_TRANSACTION, recorded_at="2026-12-01T18:10:00+00:00")
    assert dh.decision_state([model, before], "dec-1")["followed"] == "NO"
    assert dh.decision_state([model, after], "dec-1")["followed"] == "YES"
    other = _rec(dh.OWNER_TRANSACTION, {"add": "x", "drop": "b"}, recorded_at="2026-12-01T18:10:00+00:00")
    assert dh.decision_state([model, other], "dec-1")["followed"] == "NO"


def test_qa_f5_yahoo_confirmation_must_be_the_same_move():
    owner = _rec(dh.OWNER_TRANSACTION, recorded_at="2026-12-01T18:10:00+00:00")
    same = _rec(dh.YAHOO_TRANSACTION, recorded_at="2026-12-01T18:20:00+00:00", reference="tr.1")
    different = _rec(dh.YAHOO_TRANSACTION, {"add": "z", "drop": "b"}, recorded_at="2026-12-01T18:20:00+00:00",
        reference="tr.2")
    assert dh.decision_state([owner, same], "dec-1")["yahoo_confirmed"] == dh.CONFIRMED
    assert dh.decision_state([owner, different], "dec-1")["yahoo_confirmed"] != dh.CONFIRMED
    assert dh.decision_state([different], "dec-1")["yahoo_confirmed"] != dh.CONFIRMED


@pytest.mark.parametrize("flag", ["false", "true", 1, "yes", None, False])
def test_qa_f6_yahoo_confirmed_must_be_a_real_boolean(flag):
    record = _rec(dh.MODEL_TRANSACTION)
    evidence = {"roster_as_of": CUTOFF, "pool_as_of": CUTOFF, "yahoo_confirmed": flag, "points_with_move": 30.0,
        "points_hold_counterfactual": 20.0}
    assert dh.evaluate_transaction_decision(record, evidence)["status"] == dh.NOT_VERIFIABLE
    evidence["yahoo_confirmed"] = True
    assert dh.evaluate_transaction_decision(record, evidence)["status"] == dh.EVALUATED


# ---------------------------------------------------------------- Guardian F2 + DQ #10: summary validation

def _inputs():
    return {"error-intelligence": {"segments": [{"model": "A", "dimension": "overall", "value": "*", "n": 5000,
            "bias": 0.4, "mae": 7.44, "rmse": 9.9, "label": "NO PATTERN"}], "findings": [],
            "latest_game_date": "2026-12-27", "evaluation_windows": [4, 5, 6, 7, 8]},
        "experiments": {"experiments": [{"id": "X1", "promotion_verdict": "REJECTED", "hypothesis": "h",
            "result": {"mae_difference": 0.1, "mae_difference_ci": [0.05, 0.2]}}]},
        "champion-challenger": {"verdict": {"verdict": "KEEP CHAMPION"}}}


def _resign(doc):
    doc["sha256"] = ls.checksum(doc)
    return doc


@pytest.mark.parametrize("path,value", [
    (("model_errors", 0, "mae"), None),
    (("model_errors", 0, "mae"), "7.4"),
    (("model_errors", 0, "n"), 1.5),
    (("experiment_results", 0, "mae_difference"), "x"),
    (("experiment_results", 0, "mae_difference_ci"), [0.1]),
    (("experiment_results", 0, "mae_difference_ci"), "[0,1]"),
    (("error_patterns",), "not a list"),
    (("unavailable_dimensions",), [1, 2]),
])
def test_g_f2_server_rejects_malformed_details(path, value):
    doc = ls.build_learning_summary(_inputs(), [], created_at=CREATED, sources={})
    target = doc["details"]
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValueError):
        ls.validate(_resign(doc))


def test_g_f2_route_degrades_malformed_details_and_reports_type_only(tmp_path):
    from app.features.learning_report import router as lr
    doc = ls.build_learning_summary(_inputs(), [], created_at=CREATED, sources={})
    doc["details"]["model_errors"][0]["mae"] = None
    (tmp_path / ls.SUMMARY_FILE).write_text(json.dumps(_resign(doc)))
    out = lr.load_learning_summary(str(tmp_path))
    assert out["status"] == ls.INSUFFICIENT and out["summary"] is None
    assert out["reason"] == "learning summary rejected: ValueError"  # F3: exception type only


def test_dq10_created_at_must_follow_sources_and_not_be_in_the_future():
    now = datetime(2026, 12, 28, 23, 30, tzinfo=timezone.utc)
    ok = ls.build_learning_summary(_inputs(), [], created_at=CREATED,
        sources={"e": {"file": "e.json", "sha256": "a" * 64, "modified_at": "2026-12-28T22:50:00+00:00"}})
    ls.validate(ok, now=now)
    future = ls.build_learning_summary(_inputs(), [], created_at=CREATED, sources={})
    with pytest.raises(ValueError, match="future"):
        ls.validate(future, now=datetime(2026, 12, 28, 22, 0, tzinfo=timezone.utc))
    with pytest.raises(ValueError, match="earlier"):
        ls.build_learning_summary(_inputs(), [], created_at=CREATED,
            sources={"e": {"file": "e.json", "sha256": "a" * 64, "modified_at": "2026-12-28T23:10:00+00:00"}})
    store = [{"classification": "GENUINE PREGAME", "model_id": "A", "outcome_status": "PENDING",
        "prediction_created_at": "2026-12-28T23:20:00+00:00", "scheduled_tipoff": "2026-12-29T00:30:00+00:00"}]
    with pytest.raises(ValueError, match="earlier"):
        ls.build_learning_summary(_inputs(), store, created_at=CREATED, sources={})
    naive = copy.deepcopy(ok)
    naive["created_at"] = "2026-12-28T23:00:00"
    with pytest.raises(ValueError):
        ls.validate(_resign(naive), now=now)


# ---------------------------------------------------------------- Guardian F1/F4: route file handling

def _publish(tmp_path):
    doc = ls.build_learning_summary(_inputs(), [], created_at=CREATED, sources={})
    target = tmp_path / "real.json"
    target.write_bytes(ls.summary_bytes(doc))
    return doc, target


def test_g_f1_f4_route_rejects_symlink_oversize_nan_and_non_regular(tmp_path):
    from app.features.learning_report import router as lr
    doc, target = _publish(tmp_path)
    link = tmp_path / ls.SUMMARY_FILE
    link.symlink_to(target)
    out = lr.load_learning_summary(str(tmp_path))
    assert out["status"] == ls.INSUFFICIENT and out["summary"] is None  # a symlink is never followed
    link.unlink()
    link.write_bytes(b" " * (ls.MAX_SUMMARY_BYTES + 1))
    assert lr.load_learning_summary(str(tmp_path))["status"] == ls.INSUFFICIENT
    link.write_text(json.dumps(doc).replace('"bias": 0.4', '"bias": NaN'))
    assert lr.load_learning_summary(str(tmp_path))["status"] == ls.INSUFFICIENT
    link.unlink()
    link.mkdir()
    assert lr.load_learning_summary(str(tmp_path))["status"] == ls.INSUFFICIENT
    link.rmdir()
    os.mkfifo(link)
    assert lr.load_learning_summary(str(tmp_path))["status"] == ls.INSUFFICIENT  # never blocks on a FIFO
    link.unlink()
    link.write_bytes(ls.summary_bytes(doc))
    assert lr.load_learning_summary(str(tmp_path))["status"] == "AVAILABLE"
    source = inspect.getsource(lr.load_learning_summary)
    assert "O_NOFOLLOW" in source and "fstat" in source
