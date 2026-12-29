"""V2.3.3 Phase G - champion vs challenger, re-using the V2.3.2 04a rules UNCHANGED.

`evaluate` and `overall_verdict` are the V2.3.2 functions themselves (no copy, no edit). This module only adds
descriptive metrics that 04a does not score (RMSE, interval calibration, minutes/participation accuracy where the
models support them). Model A stays champion; nothing here promotes.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping, Sequence

from app.learning.champion import CHAMPION, evaluate, overall_verdict

PREREGISTRATION_04A_SHA256 = "9bc822dc2fef9a88ffc33a429c68b3f8bca6fd5330620b13ddd769b5cbcff125"
UNAVAILABLE = "UNAVAILABLE"
MINUTES_REASON = ("no model A-E outputs expected minutes; minutes accuracy cannot be scored without inventing a "
    "minutes prediction")
PARTICIPATION_REASON = ("the replay predicts conditional production for games the player appeared in; no model emits "
    "a participation probability, so participation accuracy is not scored")


def extended_metrics(rows: Iterable[Mapping[str, Any]], evaluation_windows: Sequence[int]) -> dict[str, Any]:
    wanted = set(evaluation_windows)
    acc: dict[str, dict[str, Any]] = {}
    for r in rows:
        if r.get("window") not in wanted or r.get("actual") is None or r.get("prediction") is None:
            continue
        a = acc.setdefault(r["model"], {"n": 0, "abs": 0.0, "sq": 0.0, "err": 0.0, "cov_n": 0, "cov_in": 0})
        e = float(r["actual"]) - float(r["prediction"])
        a["n"] += 1
        a["abs"] += abs(e)
        a["sq"] += e * e
        a["err"] += e
        interval = r.get("interval80")
        if interval:
            a["cov_n"] += 1
            a["cov_in"] += 1 if interval[0] <= e <= interval[1] else 0
    out = {}
    for model, a in sorted(acc.items()):
        n = a["n"]
        out[model] = {"n": n, "mae": a["abs"] / n, "rmse": math.sqrt(a["sq"] / n), "bias": a["err"] / n,
            "interval80_coverage": (a["cov_in"] / a["cov_n"]) if a["cov_n"] else None,
            "interval80_status": "SCORED" if a["cov_n"] else "UNAVAILABLE - model emits no interval",
            "minutes_accuracy": {"status": UNAVAILABLE, "reason": MINUTES_REASON},
            "participation_accuracy": {"status": UNAVAILABLE, "reason": PARTICIPATION_REASON}}
    return out


def report(backtest: Mapping[str, Any], predictions: Iterable[Mapping[str, Any]], *, performance: Mapping[str, Any],
        reproducibility_hashes: Sequence[str], experiments: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """04a verdict recomputed with the unchanged V2.3.2 functions on the unchanged V2.3.2 backtest, plus extended
    metrics; experiment verdicts are listed separately (they are challengers, never champions)."""
    reproducible = len(reproducibility_hashes) >= 2 and len(set(reproducibility_hashes)) == 1
    perf = {"wall_seconds": performance["wall_seconds"], "peak_rss_bytes": performance["peak_rss_bytes"],
        "single_process": performance.get("single_process", False)}
    evaluations = [evaluate(backtest["comparisons"][name], leakage_passed=backtest["leakage_audit"]["passed"],
        performance=perf, reproducible=reproducible, decision_validation=None) for name in ("B", "C", "D", "E")]
    overall = overall_verdict(evaluations)
    experiments_out = [{"id": e["id"], "promotion_verdict": e["promotion_verdict"],
        "mae_difference": e["result"]["mae_difference"], "mae_difference_ci": e["result"]["mae_difference_ci"]}
        for e in (experiments or {}).get("experiments", [])]
    return {"champion": CHAMPION, "rules": "04a (sha256 " + PREREGISTRATION_04A_SHA256 + ") applied unchanged",
        "overall": overall, "evaluations": evaluations,
        "extended_metrics": extended_metrics(predictions, backtest["config"]["evaluation_windows"]),
        "experiments": experiments_out, "reproducibility": {"sha256": list(reproducibility_hashes),
            "byte_identical": reproducible}, "performance": perf, "champion_changed": False,
        "promotion": "NONE - promotion is an explicit owner action and was not requested"}


__all__ = ["evaluate", "overall_verdict", "extended_metrics", "report", "PREREGISTRATION_04A_SHA256"]
