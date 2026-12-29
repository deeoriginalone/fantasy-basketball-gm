"""V2.3.3 Phase K - reusable mistake taxonomy (owner prompt section 17).

Prediction mistakes are built only from root-cause records (repeated, sample-qualified evidence). Decision mistakes
judge the decision on the information available when it was made: a poor outcome alone is never a wrong decision,
and a decision whose outcome was not observed is UNVERIFIED_OUTCOME.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

CATEGORIES = ("PREDICTION_ERROR", "PARTICIPATION_ERROR", "MINUTES_ERROR", "LINEUP_DECISION_ERROR",
    "TRANSACTION_DECISION_ERROR", "SCHEDULE_EVIDENCE_ERROR", "SOURCE_QUALITY_ERROR", "MODEL_CALIBRATION_ERROR",
    "UNVERIFIED_OUTCOME")
FIELDS = ("category", "model_version", "prediction_or_decision_id", "date", "expected_outcome", "actual_outcome",
    "error_magnitude", "evidence_quality", "suspected_cause", "supported_cause", "recommended_corrective_experiment",
    "evaluation_status")
REASONABLE_POOR_OUTCOME = "REASONABLE DECISION - POOR OUTCOME"
_DIMENSION_CATEGORY = {"overall": "MODEL_CALIBRATION_ERROR", "prediction_level": "MODEL_CALIBRATION_ERROR",
    "uncertainty": "MODEL_CALIBRATION_ERROR", "pre_cutoff_mean_minutes": "MINUTES_ERROR",
    "actual_minutes": "MINUTES_ERROR", "minutes_change": "MINUTES_ERROR",
    # Fix Round 1 (DQ #11): rest is a model-side calibration (rest adjustment) issue, not a schedule-evidence error
    "rest": "MODEL_CALIBRATION_ERROR"}


def _experiment_links(experiments: Mapping[str, Any] | None, model: str, dimension: str, value: str
        ) -> list[dict[str, Any]]:
    """Fix Round 1 (QA F3): experiments whose registered target is this segment, with their actual verdict."""
    from app.learning.experiments import TARGET_SEGMENTS
    links = []
    for exp in (experiments or {}).get("experiments") or []:
        if (model, dimension, value) in TARGET_SEGMENTS.get(exp.get("id"), ()):
            result = exp.get("result") or {}
            links.append({"id": exp["id"], "promotion_verdict": exp.get("promotion_verdict"),
                "mae_difference": result.get("mae_difference"), "mae_difference_ci": result.get("mae_difference_ci")})
    return links


def prediction_mistakes(report: Mapping[str, Any], causes: Iterable[Mapping[str, Any]],
        experiments: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    span = f"{report.get('first_game_date')}..{report.get('latest_game_date')}"
    out = []
    for c in causes:
        pattern = c["observed_pattern"]
        supported = c["root_cause_confidence_status"].startswith("SUPPORTED")
        model = ((c.get("affected_predictions") or {}).get("filter") or {}).get("model", "")
        links = _experiment_links(experiments, model, pattern["dimension"], pattern["value"])
        if links:
            verdicts = ", ".join(f"{link['id']} {link['promotion_verdict']}" for link in links)
            status = (f"CLOSED - {verdicts} (champion kept; corrective experiment did not beat Model A on held-out "
                "W4-W8)" if all(link["promotion_verdict"] == "REJECTED" for link in links)
                else f"EXPERIMENT RESULT - {verdicts} (no promotion without owner approval)")
        else:
            status = "OPEN - experiment evaluation pending" if supported else "OPEN - hypothesis only"
        out.append({"category": _DIMENSION_CATEGORY.get(pattern["dimension"], "PREDICTION_ERROR"),
            "model_version": c["model_version"], "prediction_or_decision_id": c["error_id"], "date": span,
            "expected_outcome": "mean error 0 (unbiased) for the segment",
            "actual_outcome": f"mean error {pattern['mean_error']:+.2f} FP ({pattern['pattern']}) in "
                f"{pattern['dimension']}={pattern['value']}",
            "error_magnitude": {"mean_error": pattern["mean_error"], "interval95": pattern["mean_error_interval95"]},
            "evidence_quality": f"HISTORICAL BACKTEST replay; {c['sample_size']['rows']} predictions, "
                f"{c['sample_size']['players']} players, recurs in {c['sample_size']['windows']} windows",
            "suspected_cause": c["possible_causes"],
            "supported_cause": (f"{pattern['dimension']}={pattern['value']} (repeated association, not proven "
                "causation)") if supported else None,
            "recommended_corrective_experiment": c["recommended_investigation"],
            "linked_experiments": links, "evaluation_status": status})
    return out


def classify_decision(decision: Mapping[str, Any]) -> dict[str, Any]:
    """`decision`: kind (lineup/transaction), expected_gain_at_decision, better_option_known_at_decision (bool: a
    better legal option was visible with the evidence of that time), realized_gain (None = not observed)."""
    kind = decision["kind"]
    if decision.get("realized_gain") is None:
        return {"category": "UNVERIFIED_OUTCOME", "verdict": "OUTCOME NOT VERIFIABLE"}
    if decision.get("better_option_known_at_decision"):
        return {"category": f"{kind.upper()}_DECISION_ERROR",
            "verdict": "a better option was visible with the evidence available at the time"}
    if decision["realized_gain"] < 0:
        return {"category": REASONABLE_POOR_OUTCOME, "verdict": "the decision was reasonable on the information "
            "available; the outcome was poor (not a mistake)"}
    return {"category": None, "verdict": "REASONABLE DECISION"}


def summarize(mistakes: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    by: dict[str, int] = {}
    for m in mistakes:
        by[m["category"]] = by.get(m["category"], 0) + 1
    return {"by_category": dict(sorted(by.items())), "total": sum(by.values())}


__all__ = ["prediction_mistakes", "classify_decision", "summarize", "CATEGORIES", "FIELDS"]
