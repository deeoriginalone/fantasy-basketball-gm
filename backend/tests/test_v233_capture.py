"""V2.3.3 Phase B - genuine pregame capture (owner prompt section 8; tests A, B, C, D, AC, AB)."""

import json
from datetime import date

import pytest

from v233_fixtures import (CREATED_AT, EXTRACT_READ_AT, IMPORTED, TIPOFF_UTC, daily_league, schedule_row,
    tipoff_payload, yahoo_membership)

from app.learning import capture as cap
from app.learning import dataset as ds
from app.learning import snapshots as snap

SOURCES = {"player_game_logs": IMPORTED, "nba_games": IMPORTED}
# Fix Round 1 (DQ C2): captures carry Yahoo team membership; this synthetic membership agrees with every last log
MEMBERSHIP = yahoo_membership(daily_league(date(2026, 11, 20), 38))


def _cap(*args, **kwargs):
    kwargs.setdefault("membership", MEMBERSHIP)
    return cap.capture_predictions(*args, **kwargs)


# ---------------------------------------------------------------- AC tipoff / source freshness

def test_ac_tipoff_verified_only_when_est_and_utc_agree():
    ok = cap.verify_tipoff(tipoff_payload(), "2026-12-28")
    assert ok["status"] == cap.VERIFIED and ok["tipoff_utc"] == TIPOFF_UTC
    # 19:00 ET on 2026-12-29 (EST, UTC-5) is 00:00Z on 2026-12-30 (independent arithmetic)
    late = cap.verify_tipoff(tipoff_payload("2026-12-29", "19:00", "00:00", "2026-12-30T00:00:00Z"), "2026-12-29")
    assert late["tipoff_utc"] == "2026-12-30T00:00:00+00:00"


@pytest.mark.parametrize("payload,reason", [
    (tipoff_payload(time_utc="01:30"), "gameTimeUTC"),
    (tipoff_payload(datetime_utc="2026-12-29T01:30:00Z"), "gameDateTimeUTC"),
    (tipoff_payload(date_est="2026-12-27"), "gameDateEst"),
    (tipoff_payload(time_est=None), "missing"),
    (tipoff_payload(time_utc=None), "missing"),
    (None, "missing"),
    (tipoff_payload(status_text="TBD"), "TBD"),
])
def test_ac_unverified_tipoff_on_disagreement_or_missing(payload, reason):
    result = cap.verify_tipoff(payload, "2026-12-28")
    assert result["status"] == cap.UNVERIFIED and result["tipoff_utc"] is None
    assert any(reason in r for r in result["reasons"]), result


def test_ac_source_freshness_is_reported_with_a_predeclared_limit():
    fresh = cap.source_freshness(SOURCES, CREATED_AT)
    assert fresh["state"] == "FRESH" and fresh["max_age_hours"] == cap.FRESHNESS_HOURS == 36
    assert fresh["oldest_age_hours"] == pytest.approx(10 + 51 / 60)  # 11:54Z -> 22:45Z
    stale = cap.source_freshness({"player_game_logs": "2026-12-26T10:00:00+00:00"}, CREATED_AT)
    assert stale["state"] == "STALE"
    assert cap.source_freshness({}, CREATED_AT)["state"] == "UNKNOWN"


# ---------------------------------------------------------------- A timestamps

def _classify(**overrides):
    values = dict(role=cap.CHAMPION_ROLE, model_id="A", created_at=CREATED_AT, evidence_cutoff=EXTRACT_READ_AT,
        source_import_timestamps=SOURCES, tipoff=cap.verify_tipoff(tipoff_payload(), "2026-12-28"))
    values.update(overrides)
    return cap.classify(**values)


def test_a_genuine_pregame_requires_ordered_timestamps():
    kind, reasons = _classify()
    assert kind == cap.GENUINE_PREGAME and reasons == []


@pytest.mark.parametrize("override,why", [
    ({"created_at": TIPOFF_UTC}, "tipoff"),                            # created == tipoff is not before the game
    ({"created_at": "2026-12-29T01:00:00+00:00"}, "tipoff"),           # after tipoff
    ({"evidence_cutoff": "2026-12-28T22:50:00+00:00"}, "evidence_cutoff"),  # cutoff later than creation
    ({"created_at": "2026-12-28T22:45:00"}, "timezone"),               # naive timestamp is invalid
    ({"source_import_timestamps": {}}, "source"),                      # no source timing -> unverified
])
def test_a_timestamp_violations_are_late_or_invalid(override, why):
    kind, reasons = _classify(**override)
    assert kind == cap.LATE_OR_INVALID
    assert any(why in r for r in reasons), reasons


# ---------------------------------------------------------------- B leakage

def test_b_source_imported_after_the_evidence_cutoff_is_rejected():
    kind, reasons = _classify(source_import_timestamps={**SOURCES, "player_game_logs": "2026-12-28T22:41:00+00:00"})
    assert kind == cap.LATE_OR_INVALID and any("after the evidence cutoff" in r for r in reasons)


def _league_and_schedule():
    extract = daily_league(date(2026, 11, 20), 38)  # Final games through 2026-12-27
    data = ds.build_dataset(extract)
    schedule = [schedule_row(900, date(2026, 12, 28), "T1", "T2", tipoff_payload()),
        schedule_row(901, date(2026, 12, 28), "T3", "T4", tipoff_payload(time_utc="02:00"))]  # disagreement
    return extract, data, schedule


def test_b_capture_uses_only_evidence_before_the_evidence_date_and_is_leakage_free():
    extract, data, schedule = _league_and_schedule()
    records = _cap(data, schedule, created_at=CREATED_AT, evidence_cutoff=EXTRACT_READ_AT,
        models=("A",), global_sources={"league_settings": IMPORTED})
    assert records, "players of T1..T4 have Model A values"
    truncated = data.truncated(date(2026, 12, 28))
    for record in records:
        from app.learning import models as m
        assert record["expected_fantasy_points"] == m.model_a(truncated, record["player_id"], date(2026, 12, 28)).value
        assert record["evidence_through"] == "2026-12-27"
    by_game = {r["nba_game_id"]: r["classification"] for r in records}
    assert by_game[schedule[0]["game_id"]] == cap.GENUINE_PREGAME
    assert by_game[schedule[1]["game_id"]] == cap.LATE_OR_INVALID  # tipoff not verified


def test_b_a_log_reimported_after_the_cutoff_makes_the_record_invalid():
    extract, _data, schedule = _league_and_schedule()
    for row in extract["logs"]:
        if row["nba_player_id"] == "T1P0":
            row["imported_at"] = "2026-12-28T23:00:00+00:00"
    data = ds.build_dataset(extract)
    records = _cap(data, schedule[:1], created_at=CREATED_AT, evidence_cutoff=EXTRACT_READ_AT,
        models=("A",))
    mine = [r for r in records if r["player_id"] == "T1P0"]
    others = [r for r in records if r["player_id"] != "T1P0"]
    assert mine and mine[0]["classification"] == cap.LATE_OR_INVALID
    assert others and all(r["classification"] == cap.GENUINE_PREGAME for r in others)


def test_b_target_game_inside_the_evidence_period_is_refused():
    _extract, data, schedule = _league_and_schedule()
    with pytest.raises(cap.CaptureError):
        _cap(data, [schedule_row(950, date(2026, 12, 27), "T1", "T2", tipoff_payload())],
            created_at=CREATED_AT, evidence_cutoff=EXTRACT_READ_AT, models=("A",))


def test_b_record_fields_section8_and_pending_outcome():
    _extract, data, schedule = _league_and_schedule()
    record = _cap(data, schedule[:1], created_at=CREATED_AT, evidence_cutoff=EXTRACT_READ_AT,
        models=("A",))[0]
    for key in cap.SECTION8_FIELDS:
        assert key in record, key
    assert record["expected_minutes"] is None and "Model A" in record["expected_minutes_reason"]
    assert record["outcome_status"] == cap.OUTCOME_PENDING
    assert record["scheduled_tipoff"] == TIPOFF_UTC and record["nba_game_date"] == "2026-12-28"
    assert record["participation_assumption"]["included_in_expected_points"] is False


# ---------------------------------------------------------------- D replay vs genuine vs shadow

def test_d_replay_is_never_genuine_and_cannot_be_reclassified():
    kind, reasons = _classify(replay=True)
    assert kind == cap.BACKTEST_REPLAY
    replay = snap.replay_snapshot({"model": "A", "cutoff": "2026-12-22", "player_id": "1", "game_id": "0022600001",
        "game_date": "2026-12-23", "prediction": 10.0, "team_id": "T", "interval80": None, "current_games": 3,
        "opponent_factor": 1.0, "window": 8}, params={}, input_version="x", replay_created_at=CREATED_AT,
        source_imported_at=IMPORTED).to_record()
    assert cap.classify_existing(replay) == cap.BACKTEST_REPLAY
    with pytest.raises(cap.CaptureError):
        cap.reclassify(replay, cap.GENUINE_PREGAME)


def test_d_challengers_are_shadow_predictions_with_minutes_from_d():
    _extract, data, schedule = _league_and_schedule()
    sel = {"B": ("B", 0.05), "C": ("C", 0.05, 5), "D": ("D", 0.05, 5, 0.05, 100), "E_base_key": ("C", 0.05, 5),
        "E_s": 0.5}
    records = _cap(data, schedule[:1], created_at=CREATED_AT, evidence_cutoff=EXTRACT_READ_AT,
        models=("A", "B", "C", "D", "E"), selected=sel)
    kinds = {(r["model_id"], r["classification"]) for r in records}
    assert ("A", cap.GENUINE_PREGAME) in kinds
    assert {k for m_, k in kinds if m_ != "A"} == {cap.SHADOW_PREDICTION}
    d = [r for r in records if r["model_id"] == "D"]
    assert d and all(isinstance(r["expected_minutes"], float) for r in d)


# ---------------------------------------------------------------- C immutability, AB duplicates

def test_c_store_is_append_only_hash_chained_and_refuses_duplicates(tmp_path):
    _extract, data, schedule = _league_and_schedule()
    records = _cap(data, schedule[:1], created_at=CREATED_AT, evidence_cutoff=EXTRACT_READ_AT,
        models=("A",))
    store = cap.CaptureStore(tmp_path / "pregame.jsonl")
    written = store.append_many(records)
    assert [r["sequence"] for r in written] == list(range(1, len(records) + 1))
    assert len(list(store.records())) == len(records)
    with pytest.raises(cap.CaptureError):
        store.append_many(records[:1])  # same prediction id
    again = _cap(data, schedule[:1], created_at="2026-12-28T22:46:00+00:00",
        evidence_cutoff=EXTRACT_READ_AT, models=("A",))
    with pytest.raises(cap.CaptureError):
        store.append_many(again[:1])  # same evidence, later re-run: idempotency key refuses a duplicate
    lines = (tmp_path / "pregame.jsonl").read_text().splitlines()
    doc = json.loads(lines[0])
    doc["record"]["expected_fantasy_points"] = 99.0
    lines[0] = json.dumps(doc)
    (tmp_path / "pregame.jsonl").write_text("\n".join(lines) + "\n")
    with pytest.raises(snap.SnapshotError):
        list(store.records())


def test_c_store_rejects_a_record_missing_section8_fields(tmp_path):
    _extract, data, schedule = _league_and_schedule()
    record = dict(_cap(data, schedule[:1], created_at=CREATED_AT,
        evidence_cutoff=EXTRACT_READ_AT, models=("A",))[0])
    record.pop("scheduled_tipoff")
    with pytest.raises(cap.CaptureError):
        cap.CaptureStore(tmp_path / "s.jsonl").append_many([record])


def test_c_store_refuses_a_genuine_record_whose_rules_do_not_hold(tmp_path):
    _extract, data, schedule = _league_and_schedule()
    record = dict(_cap(data, schedule[:1], created_at=CREATED_AT,
        evidence_cutoff=EXTRACT_READ_AT, models=("A",))[0])
    record["prediction_created_at"] = "2026-12-29T02:00:00+00:00"  # after tipoff but still labelled genuine
    with pytest.raises(cap.CaptureError):
        cap.CaptureStore(tmp_path / "s.jsonl").append_many([record])
