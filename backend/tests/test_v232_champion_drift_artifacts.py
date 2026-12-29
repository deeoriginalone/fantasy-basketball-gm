"""V2.3.2 champion/challenger (Z, AA), drift (AB), artifacts + rollback (AC, AI)."""

import json

import pytest

from app.learning import artifacts as art
from app.learning import champion as ch
from app.learning import drift as dr


def _summary(**over):
    base = {"model": "C", "pooled_mae_a": 10.0, "pooled_mae": 9.7, "delta_mae": -0.3, "delta_mae_ci95": [-0.5, -0.15],
        "window_mae_a": {"4": 10, "5": 10, "6": 10, "7": 10, "8": 10},
        "window_mae": {"4": 9.6, "5": 9.7, "6": 9.8, "7": 9.9, "8": 10.2},
        "delta_pairwise_ci95": [-0.004, 0.01], "bias": 0.2, "coverage_pooled": 0.80,
        "coverage_by_window": {"4": 0.79, "5": 0.80, "6": 0.81, "7": 0.78, "8": 0.82},
        "n": 5000, "players": 300}
    base.update(over)
    return base


GOOD = dict(leakage_passed=True, performance={"wall_seconds": 100.0, "peak_rss_bytes": 400 * 2 ** 20,
    "single_process": True}, reproducible=True)


def test_z_all_gates_but_decision_validation_gives_pending():
    result = ch.evaluate(_summary(), **GOOD)
    assert result["status"] == ch.PENDING
    by_id = {c["id"]: c for c in result["criteria"]}
    assert all(by_id[i]["passed"] for i in (1, 2, 3, 4, 5, 6, 8, 9, 10))
    assert by_id[7]["passed"] is False and "UNAVAILABLE" in by_id[7]["evidence"]


def test_z_eligible_only_with_decision_validation_evidence():
    result = ch.evaluate(_summary(), **GOOD, decision_validation={"lineup_not_worse": True, "add_drop_not_worse": True,
        "historical": True})
    assert result["status"] == ch.ELIGIBLE
    counterfactual = ch.evaluate(_summary(), **GOOD, decision_validation={"lineup_not_worse": True,
        "add_drop_not_worse": True, "historical": False})
    assert counterfactual["status"] == ch.PENDING  # counterfactual fixtures cannot satisfy criterion 7


@pytest.mark.parametrize("over", [
    {"delta_mae_ci95": [-0.5, -0.05]},                       # 1: CI upper > -0.10
    {"delta_mae": -0.05, "delta_mae_ci95": [-0.3, -0.11]},  # 1: point > -1% of 10 = -0.10
    {"window_mae": {"4": 9.6, "5": 9.7, "6": 10.1, "7": 10.0, "8": 10.2}},  # 2: only 2 of 5
    {"delta_pairwise_ci95": [-0.006, 0.01]},               # 3
    {"bias": -0.8},                                        # 4
    {"coverage_pooled": 0.74},                             # 5 pooled
    {"coverage_by_window": {"4": 0.69, "5": 0.8, "6": 0.8, "7": 0.8, "8": 0.8}},  # 5 per window
    {"n": 2999}, {"players": 199},                         # 6
])
def test_z_any_failed_gate_keeps_champion(over):
    assert ch.evaluate(_summary(**over), **GOOD)["status"] == ch.KEEP


def test_z_leakage_performance_and_reproducibility_gates():
    assert ch.evaluate(_summary(), **{**GOOD, "leakage_passed": False})["status"] == ch.KEEP
    slow = {**GOOD, "performance": {"wall_seconds": 601.0, "peak_rss_bytes": 1, "single_process": True}}
    assert ch.evaluate(_summary(), **slow)["status"] == ch.KEEP
    big = {**GOOD, "performance": {"wall_seconds": 1.0, "peak_rss_bytes": int(1.5 * 2 ** 30) + 1, "single_process": True}}
    assert ch.evaluate(_summary(), **big)["status"] == ch.KEEP
    assert ch.evaluate(_summary(), **{**GOOD, "reproducible": False})["status"] == ch.KEEP


def test_aa_significantly_worse_challenger_is_rejected():
    worse = _summary(pooled_mae=10.5, delta_mae=0.5, delta_mae_ci95=[0.2, 0.8])
    assert ch.evaluate(worse, **GOOD)["status"] == ch.REJECT


def test_overall_verdict_picks_lowest_pooled_mae_among_qualifying():
    evals = [ch.evaluate(_summary(model="C", pooled_mae=9.7), **GOOD),
        ch.evaluate(_summary(model="D", pooled_mae=9.6), **GOOD),
        ch.evaluate(_summary(model="E", pooled_mae=10.4, delta_mae=0.4, delta_mae_ci95=[0.1, 0.7]), **GOOD)]
    overall = ch.overall_verdict(evals)
    assert overall["verdict"] == ch.PENDING and overall["challenger"] == "D"
    assert {row["model"]: row["status"] for row in overall["challengers"]}["E"] == ch.REJECT
    none = ch.overall_verdict([ch.evaluate(_summary(model="B", delta_mae_ci95=[-0.2, 0.1]), **GOOD)])
    assert none["verdict"] == ch.KEEP and none["champion"] == "A"


def test_ab_drift_classification():
    assert dr.classify(n=299, ratio=2.0, ratio_ci=(1.5, 2.5), bias=0, bias_ci=(-1, 1), previous_degraded=True) == dr.INSUFFICIENT
    assert dr.classify(n=500, ratio=1.05, ratio_ci=(0.9, 1.2), bias=0.2, bias_ci=(-0.1, 0.5), previous_degraded=False) == dr.HEALTHY
    assert dr.classify(n=500, ratio=1.11, ratio_ci=(0.95, 1.3), bias=0.2, bias_ci=(-0.1, 0.5), previous_degraded=False) == dr.WATCH
    assert dr.classify(n=500, ratio=1.0, ratio_ci=(0.9, 1.1), bias=1.2, bias_ci=(0.4, 2.0), previous_degraded=False) == dr.WATCH
    assert dr.classify(n=500, ratio=1.0, ratio_ci=(0.9, 1.1), bias=1.2, bias_ci=(-0.1, 2.0), previous_degraded=False) == dr.HEALTHY
    # one window above 1.20 is WATCH; two consecutive -> DEGRADED
    assert dr.classify(n=500, ratio=1.3, ratio_ci=(1.1, 1.5), bias=0, bias_ci=(-1, 1), previous_degraded=False) == dr.WATCH
    assert dr.classify(n=500, ratio=1.3, ratio_ci=(1.1, 1.5), bias=0, bias_ci=(-1, 1), previous_degraded=True) == dr.DEGRADED
    assert dr.classify(n=500, ratio=1.3, ratio_ci=(0.98, 1.5), bias=0, bias_ci=(-1, 1), previous_degraded=True) == dr.WATCH
    assert dr.degraded_signal(ratio=1.3, ratio_ci=(1.01, 1.4)) is True


def test_ab_degraded_never_changes_champion(tmp_path):
    registry = art.Registry(tmp_path)
    path = art.write_artifact(tmp_path, _artifact("A", "1"))
    registry.promote(path, approved_by="owner")
    report = dr.drift_report([{"window": 4, "n": 500, "mae": 13.0, "bias": 0.0, "ratio_ci": [1.1, 1.5],
        "bias_ci": [-1, 1], "baseline_mae": 10.0, "previous_degraded": True}])
    assert report[0]["status"] == dr.DEGRADED and report[0]["champion_changed"] is False
    assert registry.champion()["version"] == "1"


def _artifact(name, version, params=None):
    return art.build_artifact(name=name, version=version, training_cutoff="2026-12-22", training_sample={"rows": 10},
        features=["fp"], parameters=params or {"lambda": 0.05}, validation_metrics={"mae": 8.1},
        created_at="2026-12-28T00:00:00+00:00")


def test_ai_artifact_checksum_integrity_and_no_overwrite(tmp_path):
    a = _artifact("C", "1")
    assert a["sha256"] == _artifact("C", "1")["sha256"]  # deterministic
    path = art.write_artifact(tmp_path, a)
    assert art.load_artifact(path)["parameters"] == {"lambda": 0.05}
    with pytest.raises(art.ArtifactError, match="exists"):
        art.write_artifact(tmp_path, _artifact("C", "1", {"lambda": 0.2}))
    assert art.load_artifact(path)["parameters"] == {"lambda": 0.05}
    doc = json.loads(path.read_text())
    doc["parameters"]["lambda"] = 0.2
    path.write_text(json.dumps(doc))
    with pytest.raises(art.ArtifactError, match="checksum"):
        art.load_artifact(path)


def test_ai_untrusted_formats_and_incompatible_versions_rejected(tmp_path):
    import pickle
    bad = tmp_path / "x.json"
    bad.write_bytes(pickle.dumps({"a": 1}))
    with pytest.raises(art.ArtifactError):
        art.load_artifact(bad)
    doc = _artifact("C", "2")
    doc = {**doc, "compatibility_version": "v0"}
    doc["sha256"] = art.checksum(doc)
    (tmp_path / "old.json").write_text(json.dumps(doc))
    with pytest.raises(art.ArtifactError, match="compatib"):
        art.load_artifact(tmp_path / "old.json")
    import app.learning.artifacts as module
    source = open(module.__file__).read()
    assert "pickle" not in source and "eval(" not in source and "yaml" not in source


def test_ac_local_rollback_to_prior_approved_artifact(tmp_path):
    registry = art.Registry(tmp_path)
    v1 = art.write_artifact(tmp_path, _artifact("A", "1"))
    v2 = art.write_artifact(tmp_path, _artifact("C", "2"))
    with pytest.raises(art.ArtifactError):
        registry.rollback()
    registry.promote(v1, approved_by="owner")
    registry.promote(v2, approved_by="owner")
    assert registry.champion()["name"] == "C"
    assert registry.rollback()["name"] == "A"
    assert registry.champion()["version"] == "1"
    assert v2.exists() and art.load_artifact(v2)["name"] == "C"  # rollback never deletes artifacts
    with pytest.raises(art.ArtifactError):
        registry.promote(v1, approved_by="")
    v1.write_text(v1.read_text().replace('"A"', '"Z"'))
    with pytest.raises(art.ArtifactError):
        registry.champion()
