"""V2.3.3 Phase D/E/K - error intelligence, root-cause records, mistake taxonomy (tests I, J, K, L, M, AH)."""

import hashlib
import json
from datetime import date, timedelta

import pytest

from v232_fixtures import daily_league
from v233_fixtures import error_rows

from app.learning import dataset as ds
from app.learning import error_intelligence as ei
from app.learning import root_cause as rc
from app.learning import taxonomy as tx

SEED = 20261228


def _find(report, model="A", dimension="overall", value="*"):
    [hit] = [s for s in report["segments"] if s["model"] == model and s["dimension"] == dimension
        and s["value"] == value]
    return hit


# ---------------------------------------------------------------- I arithmetic

def test_i_error_terms():
    assert ei.error_terms(20.0, 26.5) == {"error": 6.5, "abs_error": 6.5, "squared_error": 42.25}
    assert ei.error_terms(30.0, 18.0) == {"error": -12.0, "abs_error": 12.0, "squared_error": 144.0}
    assert ei.error_terms(None, 18.0) is None and ei.error_terms(18.0, None) is None


def test_i_overall_metrics_are_independently_reproducible():
    rows = error_rows(500, bias=0.0)
    report = ei.analyze(rows, seed=SEED)
    overall = _find(report)
    errors = [r["actual"] - r["predicted"] for r in rows]
    assert overall["n"] == 500 and overall["players"] == 40
    assert overall["bias"] == pytest.approx(sum(errors) / 500, abs=1e-9)
    assert overall["mae"] == pytest.approx(sum(abs(e) for e in errors) / 500)
    assert overall["rmse"] == pytest.approx((sum(e * e for e in errors) / 500) ** 0.5)


# ---------------------------------------------------------------- J bias detection

@pytest.mark.parametrize("bias,pattern", [(3.0, ei.UNDERPREDICTION), (-3.0, ei.OVERPREDICTION)])
def test_j_consistent_bias_is_an_observed_error(bias, pattern):
    report = ei.analyze(error_rows(500, bias=bias), seed=SEED)
    overall = _find(report)
    assert overall["bias"] == pytest.approx(bias, abs=1e-9)
    assert overall["label"] == ei.OBSERVED_ERROR and overall["pattern"] == pattern
    low, high = overall["bias_ci"]
    assert (low > 0 or high < 0) and overall["windows_same_sign"] >= ei.MIN_WINDOWS


def test_j_no_bias_is_not_a_finding():
    overall = _find(ei.analyze(error_rows(500, bias=0.0), seed=SEED))
    assert overall["bias_ci"][0] < 0 < overall["bias_ci"][1]
    assert overall["label"] == ei.NO_PATTERN


def test_j_bias_in_one_window_only_is_not_recurring():
    rows = error_rows(500, bias=0.0)
    for r in rows:
        if r["window"] == 4:
            r["actual"] += 10.0
    overall = _find(ei.analyze(rows, seed=SEED))
    assert overall["windows_same_sign"] < ei.MIN_WINDOWS
    assert overall["label"] == ei.UNVERIFIED_HYPOTHESIS


# ---------------------------------------------------------------- K small samples

def test_k_small_samples_are_insufficient_evidence_never_findings():
    report = ei.analyze(error_rows(30, bias=8.0), seed=SEED)
    assert _find(report)["label"] == ei.INSUFFICIENT
    assert all(s["label"] == ei.INSUFFICIENT for s in report["segments"] if s["dimension"] == "player")
    assert not [s for s in report["segments"] if s["label"] in (ei.OBSERVED_ERROR, ei.SUPPORTED)]
    assert ei.MIN_ROWS >= 100 and ei.MIN_PLAYERS >= 20 and ei.MIN_WINDOWS >= 3


def _factor_rows():
    rows = error_rows(1000, bias=0.0, players=37)
    for i, r in enumerate(rows):
        # 300 rows; each affected window (W4, W5, W6) holds both noise signs, so the injected +4 is the mean error
        if i % 20 in (0, 1, 2, 5, 6, 7):
            r["current_games"] = 2
            r["actual_minutes"] = 10.0
            r["actual"] += 4.0
        else:
            r["current_games"] = max(r["current_games"], 5)
    return rows


def test_supported_factor_requires_pregame_dimension_difference_and_repetition():
    report = ei.analyze(_factor_rows(), seed=SEED)
    small = _find(report, dimension="sample_size", value="1-4")
    rows = _factor_rows()
    subset = [r["actual"] - r["predicted"] for r in rows if r["current_games"] == 2]
    assert small["n"] == 300 and small["bias"] == pytest.approx(sum(subset) / len(subset), abs=1e-6)
    assert small["bias"] == pytest.approx(4.0, abs=0.3)
    assert small["label"] == ei.SUPPORTED and small["delta_ci"][0] > 0
    post = _find(report, dimension="actual_minutes", value="<15")
    assert post["label"] == ei.OBSERVED_ERROR  # post-game dimension: never a supported contributing factor
    assert "post-game" in post["note"]


def test_unavailable_dimensions_are_reported_not_silently_skipped():
    report = ei.analyze(error_rows(200), seed=SEED)
    unavailable = {u["dimension"]: u["reason"] for u in report["unavailable"]}
    for dim in ("position", "availability_evidence", "source_freshness", "recent_performance"):
        assert dim in unavailable and unavailable[dim]
    assert set(report["dimensions"]) >= {"player", "model", "date", "pre_cutoff_mean_minutes", "actual_minutes",
        "sample_size", "opponent", "home_away", "rest", "uncertainty"}


def test_findings_have_reproducible_evidence_pointers_and_are_deterministic():
    rows = _factor_rows()
    a = ei.analyze(rows, seed=SEED, source={"file": "x.json", "sha256": "abc"})
    b = ei.analyze(rows, seed=SEED, source={"file": "x.json", "sha256": "abc"})
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    small = _find(a, dimension="sample_size", value="1-4")
    ids = sorted(r["prediction_id"] for r in rows if r["current_games"] == 2)
    assert small["evidence"]["prediction_ids_sha256"] == hashlib.sha256("\n".join(ids).encode()).hexdigest()
    assert small["evidence"]["source"] == {"file": "x.json", "sha256": "abc"}
    assert small["evidence"]["filter"] == {"model": "A", "dimension": "sample_size", "value": "1-4"}
    for finding in a["findings"]:
        assert finding["label"] in ei.FINDING_LABELS and finding["evidence"]["n"] == finding["n"]


def test_rows_from_backtest_derive_pregame_segments_from_the_dataset_only():
    extract = daily_league(date(2026, 11, 1), 20)
    data = ds.build_dataset(extract)
    target = data.by_player["T1P0"][-1]
    cutoff = target.game_date - timedelta(days=1)
    pred = {"model": "A", "window": 4, "player_id": "T1P0", "game_id": target.game_id,
        "game_date": target.game_date.isoformat(), "cutoff": cutoff.isoformat(), "prediction": 25.0,
        "actual": target.fp, "current_games": 9, "interval80": None, "opponent_id": target.opponent_id,
        "team_id": target.team_id}
    other = {**pred, "window": 2}
    [row] = ei.rows_from_backtest([pred, other], data, [4, 5, 6, 7, 8])
    before = [r for r in data.by_player["T1P0"] if r.game_date < cutoff]
    assert row["pre_cutoff_mean_minutes"] == pytest.approx(sum(r.minutes for r in before) / len(before))
    assert row["actual_minutes"] == target.minutes and row["home"] == target.home
    assert row["rest_days"] == target.rest_days and row["predicted"] == 25.0
    last5 = before[-5:]
    assert row["recent_delta"] == pytest.approx(sum(r.fp for r in last5) / 5 - sum(r.fp for r in before) / len(before))


# ---------------------------------------------------------------- L/M root causes

def test_l_root_causes_only_for_repeated_evidence_with_pointers_and_no_numeric_confidence():
    report = ei.analyze(_factor_rows(), seed=SEED)
    causes = rc.root_causes(report)
    assert causes
    for record in causes:
        for field in rc.FIELDS:
            assert field in record
        assert record["supporting_evidence"] and record["sample_size"]["rows"] >= ei.MIN_ROWS
        assert record["sample_size"]["windows"] >= ei.MIN_WINDOWS
        assert record["root_cause_confidence_status"] in rc.CONFIDENCE_STATUSES
        assert not any(isinstance(v, (int, float)) and "confidence" in k for k, v in record.items())
        assert set(record["possible_causes"]) <= set(rc.CATEGORIES)
        rc.validate_root_cause(record)
    small = [c for c in causes if c["observed_pattern"]["dimension"] == "sample_size"]
    assert small and small[0]["root_cause_confidence_status"] == rc.SUPPORTED
    assert "HISTORICAL SHRINKAGE" in small[0]["possible_causes"]


def test_l_single_game_or_unrepeated_patterns_never_become_root_causes():
    assert rc.root_causes(ei.analyze(error_rows(30, bias=12.0), seed=SEED)) == []
    rows = error_rows(500)
    for r in rows:
        if r["window"] == 4:
            r["actual"] += 10.0
    assert rc.root_causes(ei.analyze(rows, seed=SEED)) == []
    good = rc.root_causes(ei.analyze(_factor_rows(), seed=SEED))[0]
    for broken in ({**good, "supporting_evidence": []}, {**good, "root_cause_confidence_status": 0.8},
            {**good, "sample_size": {**good["sample_size"], "rows": 1}},
            {**good, "sample_size": {**good["sample_size"], "windows": 1}}):
        with pytest.raises(ValueError):
            rc.validate_root_cause(broken)


def test_m_overall_bias_without_a_supported_factor_is_unknown_cause():
    report = ei.analyze(error_rows(500, bias=3.0), seed=SEED)
    causes = rc.root_causes(report)
    overall = [c for c in causes if c["observed_pattern"]["dimension"] == "overall"]
    assert overall and overall[0]["root_cause_confidence_status"] == rc.UNKNOWN_STATUS
    assert {"MODEL CALIBRATION", "RANDOM VARIATION", "UNKNOWN"} <= set(overall[0]["possible_causes"])


# ---------------------------------------------------------------- K taxonomy (section 17)

def test_taxonomy_records_carry_section17_fields():
    report = ei.analyze(_factor_rows(), seed=SEED)
    mistakes = tx.prediction_mistakes(report, rc.root_causes(report))
    assert mistakes
    for m in mistakes:
        for field in tx.FIELDS:
            assert field in m
        assert m["category"] in tx.CATEGORIES
    summary = tx.summarize(mistakes)
    assert sum(summary["by_category"].values()) == len(mistakes)


@pytest.mark.parametrize("decision,expected", [
    ({"kind": "transaction", "expected_gain_at_decision": 4.6, "better_option_known_at_decision": False,
      "realized_gain": -6.0}, tx.REASONABLE_POOR_OUTCOME),
    ({"kind": "lineup", "expected_gain_at_decision": 2.0, "better_option_known_at_decision": True,
      "realized_gain": -3.0}, "LINEUP_DECISION_ERROR"),
    ({"kind": "transaction", "expected_gain_at_decision": 1.9, "better_option_known_at_decision": False,
      "realized_gain": None}, "UNVERIFIED_OUTCOME"),
])
def test_poor_outcome_is_not_a_wrong_decision(decision, expected):
    assert tx.classify_decision(decision)["category"] == expected
