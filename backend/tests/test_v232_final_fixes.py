"""V2.3.2 final review-fix batch (20-repository-review G1–G6, 19 round 2 D1–D3/C8, 18 R-F2/R-F3).

Synthetic fixtures with independently known answers; no network, no database.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from test_v232_performance_report import _inputs, _numbers

from app.learning import artifacts as art
from app.learning import cli
from app.learning import performance_summary as ps
from app.learning import snapshots as snap

URL = "/api/v1/learning/model-performance"


def _client(report_dir):
    from app.features.learning_report import router as mod
    app = FastAPI()
    app.include_router(mod.router)
    app.dependency_overrides[mod.report_dir] = lambda: report_dir
    return TestClient(app, raise_server_exceptions=False)


def _resealed(mutate) -> dict:
    """A checksum-VALID summary whose content was changed by `mutate` (the Guardian reproductions)."""
    doc = json.loads(ps.summary_bytes(ps.build_summary(**_inputs())))
    mutate(doc)
    doc["sha256"] = ps.checksum(doc)
    return doc


def _serve(tmp_path, raw: bytes):
    (tmp_path / ps.SUMMARY_FILE).write_bytes(raw)
    return _client(str(tmp_path)).get(URL)


# ---------------------------------------------------------------- G1: never a 500

def _string_periods(doc):
    doc["periods"] = ["x"]


def _list_metrics(doc):
    doc["periods"][0]["metrics"] = list(ps.METRIC_KEYS)


@pytest.mark.parametrize("mutate", [_string_periods, _list_metrics], ids=["periods-strings", "metrics-list"])
def test_g1_checksum_valid_malformed_summary_is_200_insufficient(tmp_path, mutate):
    doc = _resealed(mutate)
    with pytest.raises(ValueError):  # the validator itself reports a contract error, not AttributeError/TypeError
        ps.validate_summary(doc)
    r = _serve(tmp_path, json.dumps(doc).encode())
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "INSUFFICIENT EVIDENCE" and body["summary"] is None
    assert _numbers(body) == []


def test_g1_deeply_nested_json_is_200_insufficient(tmp_path):
    raw = b"[" * (ps.MAX_SUMMARY_BYTES - 16)
    r = _serve(tmp_path, raw)
    assert r.status_code == 200
    assert r.json()["status"] == "INSUFFICIENT EVIDENCE" and r.json()["summary"] is None


@pytest.mark.parametrize("error", [KeyError("x"), TypeError("x"), AttributeError("x"), RecursionError("x"),
    IndexError("x")])
def test_g1_any_validation_exception_type_is_200_insufficient(tmp_path, monkeypatch, error):
    s = ps.build_summary(**_inputs())
    (tmp_path / ps.SUMMARY_FILE).write_bytes(ps.summary_bytes(s))

    def boom(_doc):
        raise error
    monkeypatch.setattr(ps, "validate_summary", boom)
    r = _client(str(tmp_path)).get(URL)
    assert r.status_code == 200
    assert r.json()["status"] == "INSUFFICIENT EVIDENCE" and r.json()["summary"] is None


# ---------------------------------------------------------------- G2: registry confinement and no leaks

def _artifact(name, version):
    return art.build_artifact(name=name, version=version, training_cutoff="2026-12-22", training_sample={"rows": 10},
        features=["fp"], parameters={"lambda": 0.05}, validation_metrics={"mae": 8.1},
        created_at="2026-12-28T12:00:00+00:00")


def test_g2_cli_registry_must_be_inside_learning_out_root(tmp_path, monkeypatch):
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    path = art.write_artifact(outside, _artifact("A", "1"))
    monkeypatch.setenv("LEARNING_OUT_ROOT", str(root))
    code = cli.main(["artifact-promote", "--out", str(root / "o"), "--registry", str(outside),
        "--artifact", str(path), "--approved-by", "owner"])
    assert code == 2
    assert not (outside / art.REGISTRY_FILE).exists()
    with pytest.raises(cli.Refused, match=r"^--registry .* outside"):  # the refusal names the right flag
        cli._resolve_registry(str(outside))


def test_g2_artifact_must_resolve_inside_the_registry_directory(tmp_path):
    registry_dir, elsewhere = tmp_path / "reg", tmp_path / "elsewhere"
    path = art.write_artifact(elsewhere, _artifact("A", "1"))
    with pytest.raises(art.ArtifactError, match="inside the registry"):
        art.Registry(registry_dir).promote(path, approved_by="owner")
    assert not (registry_dir / art.REGISTRY_FILE).exists()
    # a path that only looks inside (..) is resolved first
    sneaky = registry_dir / ".." / "elsewhere" / path.name
    with pytest.raises(art.ArtifactError, match="inside the registry"):
        art.Registry(registry_dir).promote(sneaky, approved_by="owner")


def test_g2_cli_artifact_outside_registry_is_refused(tmp_path, monkeypatch):
    reg, other = tmp_path / "reg", tmp_path / "other"
    path = art.write_artifact(other, _artifact("A", "1"))
    monkeypatch.setenv("LEARNING_OUT_ROOT", str(tmp_path))
    code = cli.main(["artifact-promote", "--out", str(tmp_path / "o"), "--registry", str(reg), "--artifact",
        str(path), "--approved-by", "owner"])
    assert code == 2
    assert not (reg / art.REGISTRY_FILE).exists()


def test_g2_registry_save_failure_leaves_no_part_file_and_keeps_history(tmp_path, monkeypatch):
    registry = art.Registry(tmp_path)
    v1 = art.write_artifact(tmp_path, _artifact("A", "1"))
    v2 = art.write_artifact(tmp_path, _artifact("C", "2"))
    registry.promote(v1, approved_by="owner")
    before = (tmp_path / art.REGISTRY_FILE).read_bytes()

    def broken(*_a, **_k):
        raise OSError("disk full")
    monkeypatch.setattr(art.json, "dump", broken)
    with pytest.raises(OSError):
        registry.promote(v2, approved_by="owner")
    assert [p.name for p in tmp_path.iterdir() if p.name.endswith(".part")] == []
    assert (tmp_path / art.REGISTRY_FILE).read_bytes() == before


def test_g2_registry_history_is_append_only(tmp_path):
    registry = art.Registry(tmp_path)
    v1 = art.write_artifact(tmp_path, _artifact("A", "1"))
    registry.promote(v1, approved_by="owner")
    with pytest.raises(art.ArtifactError, match="append-only"):
        registry._save([])  # dropping recorded history is refused
    with pytest.raises(art.ArtifactError, match="append-only"):
        registry._save([{"action": "promote", "artifact": "forged.json"}])
    assert len(json.loads((tmp_path / art.REGISTRY_FILE).read_text())["history"]) == 1


# ---------------------------------------------------------------- G3: artifact-build all-or-nothing

def _backtest_doc():
    pooled = {"mae": 7.4, "n": 400}
    selected = {"selection_windows": [1, 2], "B": {"lambda": 0.03}, "C": {"k": 1, "lambda": 0.03},
        "D": {"k_m": 1, "lambda_m": 0.03}, "E": {"base": "C", "base_parameters": {"k": 1, "lambda": 0.03}, "s": 0.5}}
    return {"input_version": "sha256:test", "windows": [{"index": 8, "cutoff": "2026-12-22", "selected": selected}],
        "models": {m: {"pooled": pooled} for m in "ABCDE"},
        "comparisons": {m: {"pooled_mae": 7.5} for m in "BCDE"}}


def test_g3_artifact_build_prechecks_every_target_before_writing(tmp_path, monkeypatch):
    monkeypatch.setenv("LEARNING_OUT_ROOT", str(tmp_path))
    src = tmp_path / "backtest.json"
    src.write_text(json.dumps(_backtest_doc()))
    out = tmp_path / "artifacts"
    docs = cli._artifact_docs(_backtest_doc(), "2026-12-28T12:00:00+00:00")
    # the THIRD target already exists: nothing new may be written
    art.write_artifact(out, docs[2])
    code = cli.main(["artifact-build", "--out", str(out), "--backtest", str(src),
        "--created-at", "2026-12-28T12:00:00+00:00"])
    assert code == 2
    names = sorted(p.name for p in out.iterdir() if not p.name.startswith("perf-"))
    assert names == [art.artifact_filename(docs[2])]


def test_g3_write_artifacts_precheck_writes_nothing_when_a_later_target_exists(tmp_path, monkeypatch):
    docs = [_artifact(n, "1") for n in "ABC"]
    art.write_artifact(tmp_path, docs[2])
    calls = []
    monkeypatch.setattr(art, "_write_new", lambda path, data: calls.append(path.name))
    with pytest.raises(art.ArtifactError, match="nothing was written"):
        art.write_artifacts(tmp_path, docs)
    assert calls == []  # refused before the first write, not cleaned up afterwards


def test_g3_write_artifacts_failure_midway_removes_what_this_call_wrote(tmp_path, monkeypatch):
    docs = [_artifact(n, "1") for n in "ABC"]
    real = art._write_new
    calls = []

    def flaky(path, data):
        calls.append(path.name)
        if len(calls) == 3:
            raise OSError("disk full")
        real(path, data)
    monkeypatch.setattr(art, "_write_new", flaky)
    with pytest.raises(OSError):
        art.write_artifacts(tmp_path, docs)
    assert sorted(p.name for p in tmp_path.iterdir()) == []


def test_g3_write_artifacts_refuses_duplicate_targets_up_front(tmp_path):
    with pytest.raises(art.ArtifactError, match="duplicate"):
        art.write_artifacts(tmp_path, [_artifact("A", "1"), _artifact("A", "1")])
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------- G4: interrupted append is diagnosed, still refused

def test_g4_head_lagging_after_interrupted_append_is_refused_with_recovery_hint(tmp_path):
    from test_v232_review_fixes import _snapshot
    store = snap.SnapshotStore(tmp_path / "s.jsonl")
    store.append(_snapshot(player="1"))
    head_before = store.head_path.read_bytes()
    store.append(_snapshot(player="2"))
    store.head_path.write_bytes(head_before)  # simulate a crash after the data write, before the head write
    with pytest.raises(snap.SnapshotError, match="interrupted append"):
        list(store.records())
    with pytest.raises(snap.SnapshotError):
        store.append(_snapshot(player="3"))


# ---------------------------------------------------------------- G5 / D1 / R-F3: created_at

def test_g5_created_at_default_is_real_utc_now_not_a_fixed_date():
    args = cli.parser().parse_args(["performance-summary", "--out", "/out/x"])
    assert args.created_at is None
    stamp = cli._created_at(args)
    parsed = datetime.fromisoformat(stamp)
    assert parsed.tzinfo is not None
    assert abs((datetime.now(timezone.utc) - parsed).total_seconds()) < 60
    explicit = cli.parser().parse_args(["performance-summary", "--out", "/out/x", "--created-at",
        "2026-12-28T20:00:00+00:00"])
    assert cli._created_at(explicit) == "2026-12-28T20:00:00+00:00"


def test_g5_summary_created_before_its_data_is_rejected():
    inputs = _inputs()
    inputs["created_at"] = "2026-12-28T00:00:00+00:00"  # data_as_of is 11:54:43 the same day
    with pytest.raises(ValueError, match="earlier than"):
        ps.build_summary(**inputs)
    good = ps.build_summary(**{**inputs, "created_at": "2026-12-28T11:54:43+00:00"})  # equal is allowed
    forged = json.loads(ps.summary_bytes(good))
    forged["created_at"] = "2026-12-28T00:00:00+00:00"
    forged["last_evaluation"]["summary_created_at"] = forged["created_at"]
    forged["sha256"] = ps.checksum(forged)
    with pytest.raises(ValueError, match="earlier than"):
        ps.validate_summary(forged)


def test_g5_unparseable_created_at_is_rejected():
    with pytest.raises(ValueError):
        ps.build_summary(**{**_inputs(), "created_at": "yesterday"})


# ---------------------------------------------------------------- D2: recorded base model

def _with_base_d(inputs):
    for w in inputs["backtest"]["windows"]:
        w["selected"] = {"D": {"k_m": 1, "lambda_m": 0.03},
            "E": {"base": "D", "base_parameters": {"k_m": 1, "lambda_m": 0.03}, "s": 0.5}}
    for row in inputs["predictions"]:
        if row["model"] == "C":
            row["model"] = "D"
    return inputs


def test_d2_matchup_base_text_comes_from_the_recorded_base_model():
    s = ps.build_summary(**_with_base_d(_inputs()))
    effect = s["periods"][3]["metrics"]["matchup_adjustment_effect"]
    assert effect["base_models"] == ["D"]
    assert effect["base"].startswith("D ")
    assert "C" not in effect["base"].split(" ")[0]
    assert effect["value"] == pytest.approx(2.5 - 3.0)
    assert "Model C" not in s["formulas"]["matchup_adjustment_effect"]
    default = ps.build_summary(**_inputs())["periods"][3]["metrics"]["matchup_adjustment_effect"]
    assert default["base_models"] == ["C"] and default["base"].startswith("C ")


# ---------------------------------------------------------------- D3 / C8 / R-F2: as-of and window span

def test_d3_periods_state_window_span_and_tuning_inclusion():
    s = ps.build_summary(**_inputs())  # W1 tuning, W2-W3 evaluation; latest game 12-27
    assert s["as_of_label"] == "Historical backtest as of latest evaluated game 2026-12-27"
    spans = {p["period"]: (p["window_span"], p["includes_tuning_windows"]) for p in s["periods"]}
    assert spans["LAST 7 DAYS"] == ("W3", False)
    assert spans["LAST 14 DAYS"] == ("W2–W3", False)
    assert spans["SEASON TO DATE"] == ("W1–W3", True)
    assert s["evaluation_window_span"] == "W2–W3"


def test_d3_validator_checks_window_span_counterfactual_and_drift_labels():
    def reseal(mutate):
        doc = json.loads(ps.summary_bytes(ps.build_summary(**_inputs())))
        mutate(doc)
        doc["sha256"] = ps.checksum(doc)
        return doc

    ps.validate_summary(reseal(lambda d: None))
    bad = [
        lambda d: d["periods"][0].__setitem__("window_span", "W1–W8"),
        lambda d: d["counterfactual"]["lineup"].__setitem__("label", "HISTORICAL BACKTEST"),
        lambda d: d["counterfactual"]["lineup"].__setitem__("historical_outcome", "VERIFIED"),
        lambda d: d["drift"].__setitem__("label", "LIVE FROZEN PREDICTION"),
        lambda d: d["drift"].__setitem__("status", "GREAT"),
        lambda d: d.__setitem__("as_of_label", "Live accuracy"),
    ]
    for mutate in bad:
        with pytest.raises(ValueError):
            ps.validate_summary(reseal(mutate))


def test_d3_completeness_statuses_are_derived_or_attributed():
    inputs = _inputs()
    inputs["backtest"]["models"] = {"A": {"segments": {"prior_available": {"yes": {"n": 380}, "no": {"n": 20}}}}}
    rows = {r["item"]: r for r in ps.build_summary(**inputs)["data_completeness"]}
    prior = rows["Prior season (2025-26 regular season)"]
    assert prior["status"] == "PARTIAL" and prior["basis"] == "derived"
    assert "380 of 400" in prior["detail"]
    inputs["backtest"]["models"]["A"]["segments"]["prior_available"]["no"]["n"] = 0
    rows = {r["item"]: r for r in ps.build_summary(**inputs)["data_completeness"]}
    assert rows["Prior season (2025-26 regular season)"]["status"] == "READY"
    for row in rows.values():
        assert row["basis"] in ("derived", "02-data-readiness.md")
    assert rows["Injury / availability history"]["basis"] == "02-data-readiness.md"
    assert rows["Game-level FP"]["basis"] == "derived"


# ---------------------------------------------------------------- mutant-survivor kills (final_fix_mutants.py)

def test_g1_validate_summary_itself_converts_any_internal_error_to_valueerror(monkeypatch):
    """The router is one guard; validate_summary must also never leak a non-ValueError (defense in depth)."""
    doc = json.loads(ps.summary_bytes(ps.build_summary(**_inputs())))
    for error in (TypeError("x"), KeyError("x"), AttributeError("x"), RecursionError("x")):
        def boom(_doc, error=error):
            raise error
        monkeypatch.setattr(ps, "_validate_summary", boom)
        with pytest.raises(ValueError, match=type(error).__name__):
            ps.validate_summary(doc)


def test_g5_created_at_without_utc_offset_is_rejected_explicitly():
    with pytest.raises(ValueError, match="no UTC offset"):
        ps.build_summary(**{**_inputs(), "created_at": "2026-12-28T12:00:00"})
    doc = json.loads(ps.summary_bytes(ps.build_summary(**_inputs())))
    doc["created_at"] = "2026-12-28T12:00:00"
    doc["last_evaluation"]["summary_created_at"] = doc["created_at"]
    doc["sha256"] = ps.checksum(doc)
    with pytest.raises(ValueError, match="no UTC offset"):
        ps.validate_summary(doc)


@pytest.mark.parametrize("basis", [None, "hard-coded", ""])
def test_d3_validator_rejects_completeness_rows_without_a_recognised_basis(basis):
    doc = json.loads(ps.summary_bytes(ps.build_summary(**_inputs())))
    if basis is None:
        doc["data_completeness"][0].pop("basis")
    else:
        doc["data_completeness"][0]["basis"] = basis
    doc["sha256"] = ps.checksum(doc)
    with pytest.raises(ValueError, match="derived or attributed"):
        ps.validate_summary(doc)
