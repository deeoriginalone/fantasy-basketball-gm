"""V2.3.2 Phase O — MODEL PERFORMANCE summary (offline builder) and read-only report endpoint.

Synthetic fixtures with independently known answers. Categories: summary periods and evidence labels (PO-1..PO-6),
endpoint states (PO-7..PO-12), no DB / provider access (PO-13, PO-14).
"""

import json
import pathlib
import socket
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.learning import performance_summary as ps

LABELS = {"HISTORICAL BACKTEST", "LIVE FROZEN PREDICTION", "UNVALIDATED ESTIMATE", "INSUFFICIENT EVIDENCE"}
LAST = date(2026, 12, 27)


def _windows():
    # W1 tuning 12-07..12-13, W2 and W3 evaluation 12-14..12-27
    cut = [date(2026, 12, 7), date(2026, 12, 14), date(2026, 12, 21)]
    out = []
    for i, c in enumerate(cut, start=1):
        out.append({"index": i, "cutoff": c.isoformat(), "start": c.isoformat(),
            "end_exclusive": (c + timedelta(days=7)).isoformat(), "role": "tuning" if i == 1 else "evaluation",
            "selected": {"C": {"k": 1, "lambda": 0.03},
                "E": {"base": "C", "base_parameters": {"k": 1, "lambda": 0.03}, "s": 0.5}}})
    return out


def _predictions(per_day=50):
    """A errs by +2 (actual - pred) on every game; C errs by 3 in absolute value; E by 2.5. Days 12-07..12-27."""
    rows = []
    for w in _windows():
        start = date.fromisoformat(w["start"])
        for d in range(7):
            day = start + timedelta(days=d)
            if day > LAST:
                continue
            for p in range(per_day):
                base = {"window": w["index"], "game_date": day.isoformat(), "player_id": str(p),
                    "game_id": f"g{day.isoformat()}-{p}", "actual": 20.0, "cutoff": w["cutoff"]}
                rows.append({**base, "model": "A", "prediction": 18.0})
                rows.append({**base, "model": "C", "prediction": 23.0})
                rows.append({**base, "model": "E", "prediction": 22.5})
    return rows


def _inputs(per_day=50):
    backtest = {"input_version": "sha256:test", "config": {"evaluation_windows": [2, 3], "tuning_windows": [1]},
        "windows": _windows(), "dataset": {"rows": 999, "games": 99, "players": 50}}
    drift = {"report": [{"window": 2, "status": "HEALTHY", "n": 350}, {"window": 3, "status": "WATCH", "n": 350}]}
    verdict = {"overall": {"verdict": "KEEP CHAMPION", "challenger": None, "champion": "A",
        "challengers": [{"model": "E", "status": "KEEP CHAMPION", "pooled_mae": 2.5}]},
        "matchup_model": "MATCHUP MODEL NOT VALIDATED"}
    decisions = {"label": "COUNTERFACTUAL — current roster held constant; not a historical decision outcome",
        "models": ["A", "E"], "team_weeks": 60, "challenger_minus_a_realized_fp": -387.1,
        "totals": {"A": {"realized_fp": 100.0}, "E": {"realized_fp": 90.0}}}
    extract_check = {"rows": 10505, "final_counting_games": 477, "fp_missing": 0, "players": 506,
        "prior_players": 582, "data_as_of": "2026-12-28T11:54:43+00:00"}
    return dict(backtest=backtest, predictions=_predictions(per_day), drift=drift, verdict=verdict,
        decisions=decisions, transactions=None, extract_check=extract_check, created_at="2026-12-28T12:00:00+00:00")


def _walk_items(summary):
    for period in summary["periods"]:
        for key, item in period["metrics"].items():
            yield period["period"], key, item


def test_po1_periods_relative_to_latest_evaluated_game_date_with_known_answers():
    s = ps.build_summary(**_inputs())
    assert s["latest_evaluated_game_date"] == "2026-12-27"
    names = [p["period"] for p in s["periods"]]
    assert names == ["LAST 7 DAYS", "LAST 14 DAYS", "LAST 30 DAYS", "SEASON TO DATE"]
    last7 = s["periods"][0]
    assert (last7["start"], last7["end"]) == ("2026-12-21", "2026-12-27")
    m = last7["metrics"]
    assert m["predictions_evaluated"]["value"] == 350  # 7 days x 50
    assert m["game_level_mae"]["value"] == pytest.approx(2.0)
    assert m["recent_bias"]["value"] == pytest.approx(2.0)  # actual - predicted
    assert m["game_level_mae"]["label"] == "HISTORICAL BACKTEST"
    # matchup effect = E MAE - base (C) MAE on evaluation windows only: 2.5 - 3.0
    assert m["matchup_adjustment_effect"]["value"] == pytest.approx(-0.5)
    assert m["matchup_adjustment_effect"]["status"] == "MATCHUP MODEL NOT VALIDATED"
    season = s["periods"][3]
    assert season["metrics"]["predictions_evaluated"]["value"] == 21 * 50
    # evaluation-window-only effect excludes tuning window 1 (12-07..12-13)
    assert season["metrics"]["matchup_adjustment_effect"]["n"] == 14 * 50


def test_po2_every_value_carries_an_allowed_evidence_label_and_sha256_verifies():
    s = ps.build_summary(**_inputs())
    for _period, _key, item in _walk_items(s):
        assert item["label"] in LABELS
    assert s["live_frozen_predictions"]["label"] == "LIVE FROZEN PREDICTION"
    assert s["live_frozen_predictions"]["value"] is None
    assert ps.checksum(s) == s["sha256"]
    ps.validate_summary(s)


def test_po3_below_minimum_sample_is_insufficient_evidence_without_numbers():
    s = ps.build_summary(**_inputs(per_day=10))  # 70 player-games in the last 7 days < 300
    m = s["periods"][0]["metrics"]
    for key in ("game_level_mae", "recent_bias", "matchup_adjustment_effect"):
        assert m[key]["label"] == "INSUFFICIENT EVIDENCE"
        assert m[key]["value"] is None
    assert ps.MIN_PLAYER_GAMES == 300


def test_po4_minutes_and_decision_outcomes_never_show_numbers():
    s = ps.build_summary(**_inputs())
    for _period, key, item in _walk_items(s):
        if key == "minutes_accuracy":
            assert item["label"] == "INSUFFICIENT EVIDENCE" and item["value"] is None
        if key in ("lineup_decision_quality", "add_drop_outcome_quality"):
            assert item["status"] == "OUTCOME NOT VERIFIABLE" and item["value"] is None
            assert item["label"] == "INSUFFICIENT EVIDENCE"
    cf = s["counterfactual"]["lineup"]
    assert cf["label"].startswith("COUNTERFACTUAL")
    assert cf["challenger_minus_a_realized_fp"] == -387.1


def test_po5_champion_challenger_and_promotion_status():
    s = ps.build_summary(**_inputs())
    assert s["active_model"]["name"] == "A"
    assert s["active_model"]["version"] == "waiver-season-blend-phase8"
    assert s["current_challenger"]["challenger"] is None
    assert s["current_challenger"]["verdict"] == "KEEP CHAMPION"
    assert s["promotion_status"] == "No automatic promotion; owner review required"
    completeness = {row["item"]: row for row in s["data_completeness"]}
    assert completeness["Game-level FP"]["status"] == "READY"
    assert completeness["Saved lineups / rosters by date, waiver pools, transactions"]["status"] == "UNAVAILABLE"


def test_po6_summary_bytes_are_deterministic_and_tampering_is_detected():
    a, b = ps.build_summary(**_inputs()), ps.build_summary(**_inputs())
    assert ps.summary_bytes(a) == ps.summary_bytes(b)
    tampered = json.loads(ps.summary_bytes(a))
    tampered["periods"][0]["metrics"]["game_level_mae"]["value"] = 0.1
    with pytest.raises(ValueError):
        ps.validate_summary(tampered)
    # a number under an INSUFFICIENT EVIDENCE label is rejected even with a recomputed checksum
    forged = json.loads(ps.summary_bytes(ps.build_summary(**_inputs(per_day=10))))
    forged["periods"][0]["metrics"]["game_level_mae"]["value"] = 1.0
    forged["sha256"] = ps.checksum(forged)
    with pytest.raises(ValueError):
        ps.validate_summary(forged)
    # a number with too few player-games is rejected even when labelled as a backtest
    forged["periods"][0]["metrics"]["game_level_mae"]["label"] = "HISTORICAL BACKTEST"
    forged["sha256"] = ps.checksum(forged)
    with pytest.raises(ValueError):
        ps.validate_summary(forged)


# ---------------------------------------------------------------- endpoint

def _client(report_dir):
    from app.features.learning_report import router as mod
    app = FastAPI()
    app.include_router(mod.router)
    app.dependency_overrides[mod.report_dir] = lambda: report_dir
    return TestClient(app)


def _numbers(value):
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [value]
    if isinstance(value, dict):
        return [n for v in value.values() for n in _numbers(v)]
    if isinstance(value, list):
        return [n for v in value for n in _numbers(v)]
    return []


def test_po7_unconfigured_returns_not_configured_without_numbers():
    r = _client(None).get("/api/v1/learning/model-performance")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "NOT CONFIGURED" and body["summary"] is None
    assert _numbers(body) == []


def test_po8_missing_file_is_insufficient_evidence(tmp_path):
    body = _client(str(tmp_path)).get("/api/v1/learning/model-performance").json()
    assert body["status"] == "INSUFFICIENT EVIDENCE" and body["summary"] is None
    assert _numbers(body) == []


def test_po9_bad_checksum_is_insufficient_evidence(tmp_path):
    s = json.loads(ps.summary_bytes(ps.build_summary(**_inputs())))
    s["periods"][0]["metrics"]["game_level_mae"]["value"] = 0.5
    (tmp_path / ps.SUMMARY_FILE).write_text(json.dumps(s))
    body = _client(str(tmp_path)).get("/api/v1/learning/model-performance").json()
    assert body["status"] == "INSUFFICIENT EVIDENCE" and body["summary"] is None
    assert "checksum" in body["reason"]
    assert _numbers(body) == []


def test_po10_valid_file_is_served_verbatim(tmp_path):
    s = ps.build_summary(**_inputs())
    (tmp_path / ps.SUMMARY_FILE).write_bytes(ps.summary_bytes(s))
    body = _client(str(tmp_path)).get("/api/v1/learning/model-performance").json()
    assert body["status"] == "AVAILABLE"
    assert body["summary"] == json.loads(ps.summary_bytes(s))
    assert body["source"] == {"file": ps.SUMMARY_FILE, "sha256": s["sha256"]}


def test_po11_non_json_oversized_or_non_object_files_are_rejected(tmp_path):
    for content in (b"not json", b"[1,2,3]", b"{\"x\": NaN}", b" " * (ps.MAX_SUMMARY_BYTES + 1)):
        (tmp_path / ps.SUMMARY_FILE).write_bytes(content)
        body = _client(str(tmp_path)).get("/api/v1/learning/model-performance").json()
        assert body["status"] == "INSUFFICIENT EVIDENCE" and body["summary"] is None


def test_po12_path_is_not_user_controllable(tmp_path):
    s = ps.build_summary(**_inputs())
    (tmp_path / ps.SUMMARY_FILE).write_bytes(ps.summary_bytes(s))
    client = _client(str(tmp_path))
    plain = client.get("/api/v1/learning/model-performance").json()
    probed = client.get("/api/v1/learning/model-performance", params={"file": "/etc/passwd", "dir": "/"}).json()
    assert probed == plain
    assert client.get("/api/v1/learning/model-performance/..%2F..%2Fetc%2Fpasswd").status_code == 404
    assert client.post("/api/v1/learning/model-performance").status_code == 405


def test_po13_endpoint_module_has_no_database_or_provider_access():
    from app.features.learning_report import router as mod
    text = pathlib.Path(mod.__file__).read_text()
    for token in ("get_session", "AsyncSession", "app.core.database", "sqlalchemy", "httpx", "requests",
            "app.services.yahoo", "app.services.nba", "pickle", "eval(", "open(\"w"):
        assert token not in text, token


def test_po14_endpoint_works_with_network_disabled(tmp_path, monkeypatch):
    def refuse(*_a, **_k):
        raise AssertionError("network access attempted")
    s = ps.build_summary(**_inputs())
    (tmp_path / ps.SUMMARY_FILE).write_bytes(ps.summary_bytes(s))
    client = _client(str(tmp_path))
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    assert client.get("/api/v1/learning/model-performance").json()["status"] == "AVAILABLE"


def test_po15_route_is_registered_in_the_application():
    from app.main import app
    operations = app.openapi()["paths"]["/api/v1/learning/model-performance"]
    assert set(operations) == {"get"}
    assert not operations["get"].get("parameters")  # no user-controllable input


def test_po16_matchup_effect_excludes_pairs_whose_base_parameters_were_not_persisted():
    inputs = _inputs()
    for w in inputs["backtest"]["windows"]:
        w["selected"]["C"] = {"k": 2, "lambda": 0.03}  # C predictions in the file differ from E's base
    s = ps.build_summary(**inputs)
    effect = s["periods"][3]["metrics"]["matchup_adjustment_effect"]
    assert effect["label"] == "INSUFFICIENT EVIDENCE" and effect["value"] is None
    assert effect["excluded_without_base"] == 14 * 50


def test_po17_cli_performance_summary_writes_one_verified_file_and_refuses_overwrite(tmp_path, monkeypatch):
    from app.learning import cli
    inputs = _inputs()
    src = tmp_path / "in"
    src.mkdir()
    for key in ("backtest", "drift", "verdict", "decisions", "extract_check"):
        (src / f"{key}.json").write_text(json.dumps(inputs[key]))
    (src / "predictions.json").write_text(json.dumps(inputs["predictions"]))
    monkeypatch.setenv("LEARNING_OUT_ROOT", str(tmp_path))
    argv = ["performance-summary", "--out", str(tmp_path / "out"), "--backtest", str(src / "backtest.json"),
        "--predictions-file", str(src / "predictions.json"), "--drift", str(src / "drift.json"),
        "--verdict", str(src / "verdict.json"), "--decisions", str(src / "decisions.json"),
        "--extract-check", str(src / "extract_check.json")]
    assert cli.main(argv) == 0
    doc = json.loads((tmp_path / "out" / ps.SUMMARY_FILE).read_text())
    ps.validate_summary(doc)
    assert doc["sources"]["backtest"]["file"] == "backtest.json"
    assert cli.main(argv) == 2  # never overwrites
    missing = ["performance-summary", "--out", str(tmp_path / "out2"), "--backtest", str(src / "backtest.json")]
    assert cli.main(missing) == 2
