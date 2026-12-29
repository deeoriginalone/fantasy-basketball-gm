"""V2.3.3 Phase E - root-cause records for recurring errors (owner prompt section 11).

A record is created only for a segment that error intelligence labelled OBSERVED ERROR or SUPPORTED CONTRIBUTING
FACTOR, i.e. one that already met the pre-declared sample (MIN_ROWS from MIN_PLAYERS) and repetition (MIN_WINDOWS)
rules: a single bad game or one player beating a prediction never produces a record. Candidate causes are listed
per dimension; none is asserted. The status is a word, never an uncalibrated number.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

from app.learning import error_intelligence as ei

CATEGORIES = ("MINUTES ERROR", "ROLE CHANGE", "PARTICIPATION ERROR", "RECENCY WEIGHTING", "HISTORICAL SHRINKAGE",
    "MATCHUP ADJUSTMENT", "SCHEDULE ERROR", "SOURCE STALENESS", "IDENTITY ERROR", "MODEL CALIBRATION",
    "RANDOM VARIATION", "UNKNOWN")
SUPPORTED = "SUPPORTED CONTRIBUTING FACTOR"
HYPOTHESIS = "UNVERIFIED HYPOTHESIS"
UNKNOWN_STATUS = "UNKNOWN - CAUSE NOT ESTABLISHED"
CONFIDENCE_STATUSES = (SUPPORTED, HYPOTHESIS, UNKNOWN_STATUS)
FIELDS = ("error_id", "model_version", "affected_predictions", "observed_pattern", "sample_size", "possible_causes",
    "supporting_evidence", "root_cause_confidence_status", "recommended_investigation")

_CAUSES = {
    "overall": ("MODEL CALIBRATION", "RANDOM VARIATION"),
    "sample_size": ("HISTORICAL SHRINKAGE", "RECENCY WEIGHTING", "MODEL CALIBRATION"),
    "prediction_level": ("MODEL CALIBRATION", "HISTORICAL SHRINKAGE"),
    "pre_cutoff_mean_minutes": ("MINUTES ERROR", "ROLE CHANGE"),
    "actual_minutes": ("MINUTES ERROR", "ROLE CHANGE", "PARTICIPATION ERROR"),
    "minutes_change": ("MINUTES ERROR", "ROLE CHANGE"),
    "recent_performance": ("RECENCY WEIGHTING", "ROLE CHANGE"),
    "opponent": ("MATCHUP ADJUSTMENT", "RANDOM VARIATION"),
    "home_away": ("MATCHUP ADJUSTMENT", "RANDOM VARIATION"),
    # Fix Round 1 (DQ #11): the schedule itself is correct; an under-prediction on rest days is the model not
    # adjusting for rest (a calibration/rest-adjustment issue of the model), not a schedule-evidence error
    "rest": ("MODEL CALIBRATION", "RANDOM VARIATION"),
    "date": ("ROLE CHANGE", "SOURCE STALENESS", "RANDOM VARIATION"),
    "player": ("ROLE CHANGE", "IDENTITY ERROR", "RANDOM VARIATION"),
    "uncertainty": ("MODEL CALIBRATION",),
}
_INVESTIGATION = {
    "overall": "Test a chronologically fitted bias correction as a pre-registered challenger (tuning W1-W3, "
        "held-out W4-W8); keep observing genuine pregame predictions before any change.",
    "sample_size": "Test a sample-size-aware shrinkage/bias experiment on held-out windows; compare against the "
        "champion with the unchanged 04a rules.",
    "prediction_level": "Test a calibration (regression-to-the-mean) experiment on held-out windows.",
    "pre_cutoff_mean_minutes": "Collect pre-game minutes evidence; test a minutes-aware estimate as a challenger.",
    "actual_minutes": "Post-game minutes describe the error but cannot be used before games: test whether a "
        "pre-game minutes estimate predicts these games.",
    "minutes_change": "Post-game: investigate role-change detection inputs available before the game.",
    "recent_performance": "Test an alternative recency weighting as a challenger.",
}


def _error_id(finding: Mapping[str, Any]) -> str:
    key = json.dumps([finding["model"], finding["dimension"], finding["value"],
        finding["evidence"]["prediction_ids_sha256"]], separators=(",", ":"))
    return "ERR-" + hashlib.sha256(key.encode()).hexdigest()[:16]


def root_causes(report: Mapping[str, Any], model_versions: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    out = []
    for f in report.get("findings", []):
        if f["label"] not in (ei.OBSERVED_ERROR, ei.SUPPORTED):
            continue
        dimension = f["dimension"]
        causes = list(_CAUSES.get(dimension, ("RANDOM VARIATION",)))
        if "UNKNOWN" not in causes:
            causes.append("UNKNOWN")
        if f["label"] == ei.SUPPORTED:
            status = SUPPORTED
        elif dimension == "overall":
            status = UNKNOWN_STATUS
        else:
            status = HYPOTHESIS
        out.append({"error_id": _error_id(f),
            "model_version": (model_versions or {}).get(f["model"], f["model"]),
            "affected_predictions": {"n": f["n"], "prediction_ids_sha256": f["evidence"]["prediction_ids_sha256"],
                "filter": f["evidence"]["filter"]},
            "observed_pattern": {"dimension": dimension, "value": f["value"], "pattern": f["pattern"],
                "mean_error": f["bias"], "mean_error_interval95": f["bias_ci"], "delta_vs_rest": f["delta_vs_rest"],
                "delta_interval95": f["delta_ci"], "label": f["label"]},
            "sample_size": {"rows": f["n"], "players": f["players"], "windows": f["windows_same_sign"]},
            "possible_causes": causes,
            "supporting_evidence": [f["evidence"], {"by_window": f["by_window"]}],
            "root_cause_confidence_status": status,
            "recommended_investigation": _INVESTIGATION.get(dimension,
                "Keep observing; investigate only if the pattern persists in new held-out windows."),
            "note": "Candidate causes only: no model component is blamed and no parameter is changed from this "
                "record (owner prompt section 11)."})
    return out


def validate_root_cause(record: Mapping[str, Any]) -> None:
    missing = [k for k in FIELDS if k not in record]
    if missing:
        raise ValueError(f"root-cause record missing {missing}")
    if not record["supporting_evidence"]:
        raise ValueError("a root-cause record needs reproducible supporting evidence")
    if record["root_cause_confidence_status"] not in CONFIDENCE_STATUSES:
        raise ValueError("root-cause status must be a defined word, never an uncalibrated number")
    size = record["sample_size"]
    if size.get("rows", 0) < ei.MIN_ROWS or size.get("players", 0) < ei.MIN_PLAYERS:
        raise ValueError("a root-cause record needs the pre-declared minimum sample")
    if (size.get("windows") or 0) < ei.MIN_WINDOWS:
        raise ValueError("a root-cause record needs repeated evidence across windows")
    if not set(record["possible_causes"]) <= set(CATEGORIES):
        raise ValueError("unknown cause category")


__all__ = ["root_causes", "validate_root_cause", "CATEGORIES", "FIELDS", "CONFIDENCE_STATUSES"]
