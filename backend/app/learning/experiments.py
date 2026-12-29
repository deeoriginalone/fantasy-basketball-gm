"""V2.3.3 Phase L - small, pre-registered, chronological model experiments (owner prompt section 18).

Framework rules (fixed in code, recorded in 14a before any real run):
* a transform maps (params, history, row) -> new prediction, where `history` holds ONLY the same base model's
  evaluated rows from windows strictly earlier than the row's window (chronological; no future actual is visible);
* the parameter combination is selected on the tuning windows only (lowest MAE, ties -> first in the grid) and is
  then frozen for the held-out evaluation windows;
* the comparison is paired against champion A on exactly the same player-games, with a deterministic player-cluster
  bootstrap interval for the MAE difference (experiment minus champion; negative = better);
* verdicts are only REJECTED or CHALLENGER PENDING VALIDATION: decision validation (04a criterion 7) is unavailable,
  so no experiment can become eligible, and promotion is always an owner decision. Failed experiments are kept;
* at most MAX_COMBINATIONS parameter combinations across a registry run.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from typing import Any, Callable, Iterable, Mapping, Sequence

from app.learning import error_intelligence as ei

REJECTED = "REJECTED"
PENDING_VALIDATION = "CHALLENGER PENDING VALIDATION"
VERDICTS = (REJECTED, PENDING_VALIDATION)
CHAMPION = "A"
MAX_COMBINATIONS = 200
BOOTSTRAP = 1000
SECTION18_FIELDS = ("hypothesis", "model_change", "training_data", "evaluation_period", "primary_metric",
    "secondary_metrics", "acceptance_threshold", "regression_limits", "result", "promotion_verdict")

# sha256 of qa-work/v233-learning-from-mistakes/14a-experiment-preregistration.md, recorded before the real run
PREREGISTRATION_SHA256 = "348f1d65ec0105261285b3f844ede2c76dae63d2652cc7dd4556e65efd69a411"

_CACHE: dict[tuple, float] = {}


def _residual(r: Mapping[str, Any]) -> float:
    return float(r["actual"]) - float(r["prediction"])


def _shrunk_mean(history: Sequence[Mapping[str, Any]], k: float, key: Callable[[Mapping[str, Any]], Any],
        value: Any) -> float:
    cache_key = (id(history), len(history), k, getattr(key, "__name__", repr(key)), value)
    if cache_key not in _CACHE:
        sel = [_residual(h) for h in history if key(h) == value]
        _CACHE[cache_key] = sum(sel) / (len(sel) + k) if sel else 0.0
    return _CACHE[cache_key]


def _all(_row: Mapping[str, Any]) -> str:
    return "*"


def _low_minutes(row: Mapping[str, Any]) -> bool:
    # Fix Round 1 (DQ #5): the row key is pre_cutoff_mean_minutes (same value as the former "expected_minutes" key:
    # the mean of the player's pre-cutoff minutes). The frozen REGISTERED text below keeps the old wording.
    return ei._minutes(row.get("pre_cutoff_mean_minutes")) == "<15"


def _back_to_back(row: Mapping[str, Any]) -> bool:
    return ei._rest(row) == "back-to-back"


def bias_shift(params, history, row):
    return row["prediction"] + _shrunk_mean(history, params["k"], _all, "*")


def constant_shift(params, history, row):
    return row["prediction"] + params["c"]


def low_minutes_shift(params, history, row):
    if not _low_minutes(row):
        return row["prediction"]
    return row["prediction"] + _shrunk_mean(history, params["k"], _low_minutes, True)


def back_to_back_shift(params, history, row):
    if not _back_to_back(row):
        return row["prediction"]
    return row["prediction"] + _shrunk_mean(history, params["k"], _back_to_back, True)


def recency_weight(params, history, row):
    delta = row.get("recent_delta")
    return row["prediction"] + (params["w"] * delta if delta is not None else 0.0)


TRANSFORMS: dict[str, Callable[[Mapping[str, Any], Sequence[Mapping[str, Any]], Mapping[str, Any]], float]] = {
    "bias_shift": bias_shift, "constant_shift": constant_shift, "low_minutes_shift": low_minutes_shift,
    "back_to_back_shift": back_to_back_shift, "recency_weight": recency_weight}

_K_GRID = [{"k": k} for k in (0, 25, 50, 100, 200, 400, 800, 1600)]
_ACCEPT = {"min_relative_improvement": 0.01, "ci_upper_below": -0.10, "min_windows_better": 4}
_LIMITS = {"max_abs_bias": 0.75, "max_window_mae_worsening": 0.10}
REGISTERED: list[dict[str, Any]] = [
    {"id": "V233-EXP-1-RECENCY", "base_model": "A", "transform": "recency_weight",
     "targets_finding": "A recent_performance: hot +1.70 / cold -0.96 FP mean error (SUPPORTED, W4-W8 replay)",
     "hypothesis": "Model A under-weights the last 5 games: adding a share of (last-5 mean - season mean) "
         "reduces held-out MAE.",
     "model_change": "prediction + w * (mean FP of the last 5 pre-cutoff games - pre-cutoff season mean)",
     "grid": [{"w": round(w * 0.05, 2)} for w in range(0, 11)],
     "primary_metric": "mae", "secondary_metrics": ["rmse", "bias", "window_mae"],
     "acceptance": _ACCEPT, "regression_limits": _LIMITS},
    {"id": "V233-EXP-2-LOW-MINUTES", "base_model": "A", "transform": "low_minutes_shift",
     "targets_finding": "A expected_minutes <15: +0.96 FP mean error (SUPPORTED, W4-W8 replay)",
     "hypothesis": "Players averaging <15 pre-cutoff minutes are systematically under-predicted; a chronologically "
         "fitted, shrunk residual for that group reduces held-out MAE.",
     "model_change": "for expected minutes <15: prediction + sum(earlier residuals of the group)/(n + k)",
     "grid": _K_GRID, "primary_metric": "mae", "secondary_metrics": ["rmse", "bias", "window_mae"],
     "acceptance": _ACCEPT, "regression_limits": _LIMITS},
    {"id": "V233-EXP-3-BACK-TO-BACK", "base_model": "A", "transform": "back_to_back_shift",
     "targets_finding": "A rest back-to-back: +1.68 FP mean error (SUPPORTED, W4-W8 replay)",
     "hypothesis": "Second games of back-to-backs are under-predicted; a chronologically fitted, shrunk residual for "
         "that group reduces held-out MAE.",
     "model_change": "for rest 0 days: prediction + sum(earlier residuals of the group)/(n + k)",
     "grid": _K_GRID, "primary_metric": "mae", "secondary_metrics": ["rmse", "bias", "window_mae"],
     "acceptance": _ACCEPT, "regression_limits": _LIMITS},
    {"id": "V233-EXP-4-GLOBAL-BIAS", "base_model": "A", "transform": "bias_shift",
     "targets_finding": "V2.3.2 drift watch: A W8 bias +0.62 (D label for A overall: NO PATTERN, +0.32 CI incl. 0)",
     "hypothesis": "A small positive model-wide bias is growing; a chronologically fitted, shrunk global residual "
         "reduces held-out MAE.",
     "model_change": "prediction + sum(earlier residuals)/(n + k)",
     "grid": _K_GRID, "primary_metric": "mae", "secondary_metrics": ["rmse", "bias", "window_mae"],
     "acceptance": _ACCEPT, "regression_limits": _LIMITS},
]


# Fix Round 1 (QA F3): the error-intelligence segments each registered experiment targets (model, dimension, value),
# used only to link mistake records to the experiment outcome. Not part of the frozen REGISTERED specs.
TARGET_SEGMENTS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "V233-EXP-1-RECENCY": (("A", "recent_performance", "hot (recent 4+ above season)"),
        ("A", "recent_performance", "cold (recent 4+ below season)")),
    "V233-EXP-2-LOW-MINUTES": (("A", "pre_cutoff_mean_minutes", "<15"),),
    "V233-EXP-3-BACK-TO-BACK": (("A", "rest", "back-to-back"),),
    "V233-EXP-4-GLOBAL-BIAS": (("A", "overall", "*"),),
}


def spec_sha256(spec: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _apply(spec, params, rows_by_window, windows):
    transform = TRANSFORMS[spec["transform"]]
    out = {}
    for w in windows:
        history = tuple(r for hw, rs in rows_by_window.items() if hw < w for r in rs)
        out[w] = [(r, float(transform(params, history, r))) for r in rows_by_window.get(w, [])]
    return out


def _mae(pairs) -> float | None:
    return sum(abs(float(r["actual"]) - p) for r, p in pairs) / len(pairs) if pairs else None


def _paired_ci(pairs, champion, seed: str) -> list[float]:
    clusters: dict[str, list[float]] = {}
    for r, p in pairs:
        key = (r["window"], r["player_id"], r.get("game_id"))
        c = clusters.setdefault(str(r["player_id"]), [0.0, 0])
        c[0] += abs(float(r["actual"]) - p) - abs(float(r["actual"]) - champion[key])
        c[1] += 1
    ordered = [tuple(clusters[k]) for k in sorted(clusters)]
    rng = random.Random(seed)
    stats = []
    for _ in range(BOOTSTRAP):
        s = n = 0.0
        for _ in range(len(ordered)):
            c = ordered[rng.randrange(len(ordered))]
            s += c[0]
            n += c[1]
        stats.append(s / n if n else 0.0)
    return [round(ei._q(stats, 0.025), 6), round(ei._q(stats, 0.975), 6)]


def run_experiment(spec: Mapping[str, Any], rows: Iterable[Mapping[str, Any]], *, tuning_windows: Sequence[int],
        evaluation_windows: Sequence[int], seed: int, champion_rows: Iterable[Mapping[str, Any]] | None = None
        ) -> dict[str, Any]:
    _CACHE.clear()
    base = [dict(r) for r in rows if r["model"] == spec["base_model"] and r.get("actual") is not None
        and r.get("prediction") is not None]
    by_window: dict[int, list[dict]] = {}
    for r in sorted(base, key=lambda r: (r["window"], str(r["player_id"]), str(r.get("game_id")))):
        by_window.setdefault(r["window"], []).append(r)
    champ_src = champion_rows if champion_rows is not None else [r for r in base if r["model"] == CHAMPION]
    champion = {(r["window"], r["player_id"], r.get("game_id")): float(r["prediction"]) for r in champ_src}
    tuning, evaluation = list(tuning_windows), list(evaluation_windows)
    # selection on tuning windows only
    scores = []
    for i, params in enumerate(spec["grid"]):
        applied = _apply(spec, params, by_window, tuning)
        pairs = [p for w in tuning for p in applied[w]]
        scores.append((_mae(pairs) if pairs else math.inf, i))
    best = min(scores)[1] if scores else 0
    params = spec["grid"][best]
    applied = _apply(spec, params, by_window, evaluation)
    pairs = [(r, p) for w in evaluation for r, p in applied[w]
        if (r["window"], r["player_id"], r.get("game_id")) in champion]
    windows_out, better = {}, 0
    for w in evaluation:
        wp = [(r, p) for r, p in pairs if r["window"] == w]
        exp_mae = _mae(wp)
        champ_mae = _mae([(r, champion[(r["window"], r["player_id"], r.get("game_id"))]) for r, _ in wp])
        windows_out[str(w)] = {"n": len(wp), "experiment_mae": exp_mae, "champion_mae": champ_mae}
        if exp_mae is not None and champ_mae is not None and exp_mae < champ_mae:
            better += 1
    exp_mae = _mae(pairs)
    champ_pairs = [(r, champion[(r["window"], r["player_id"], r.get("game_id"))]) for r, _ in pairs]
    champ_mae = _mae(champ_pairs)
    exp_bias = sum(float(r["actual"]) - p for r, p in pairs) / len(pairs) if pairs else None
    champ_bias = sum(float(r["actual"]) - p for r, p in champ_pairs) / len(champ_pairs) if pairs else None
    exp_rmse = math.sqrt(sum((float(r["actual"]) - p) ** 2 for r, p in pairs) / len(pairs)) if pairs else None
    champ_rmse = (math.sqrt(sum((float(r["actual"]) - p) ** 2 for r, p in champ_pairs) / len(champ_pairs))
        if pairs else None)
    diff = (exp_mae - champ_mae) if pairs else None
    ci = _paired_ci(pairs, champion, f"{seed}:{spec['id']}") if pairs else [None, None]
    acc, lim = spec.get("acceptance", {}), spec.get("regression_limits", {})
    checks = {}
    if pairs:
        if "min_mae_improvement" in acc:
            checks["min_mae_improvement"] = diff <= -acc["min_mae_improvement"]
        if "min_relative_improvement" in acc:
            checks["min_relative_improvement"] = diff <= -acc["min_relative_improvement"] * champ_mae
        if "ci_upper_below" in acc:
            checks["ci_upper_below"] = ci[1] < acc["ci_upper_below"]
        if "min_windows_better" in acc:
            checks["min_windows_better"] = better >= acc["min_windows_better"]
    limits = {}
    if pairs:
        if "max_abs_bias" in lim:
            limits["max_abs_bias"] = abs(exp_bias) <= lim["max_abs_bias"]
        if "max_abs_bias_increase" in lim:
            limits["max_abs_bias_increase"] = abs(exp_bias) - abs(champ_bias) <= lim["max_abs_bias_increase"]
        if "max_window_mae_worsening" in lim:
            limits["max_window_mae_worsening"] = all(v["experiment_mae"] - v["champion_mae"]
                <= lim["max_window_mae_worsening"] for v in windows_out.values() if v["n"])
    if not pairs:
        verdict, reason = REJECTED, "no held-out predictions to evaluate"
    elif ci[0] > 0:
        verdict, reason = REJECTED, "significantly worse than champion A on held-out windows (CI lower bound > 0)"
    elif not all(limits.values()):
        verdict, reason = REJECTED, f"regression limit breached: {[k for k, v in limits.items() if not v]}"
    elif not all(checks.values()):
        verdict, reason = REJECTED, f"acceptance threshold not met: {[k for k, v in checks.items() if not v]}"
    else:
        verdict, reason = PENDING_VALIDATION, ("held-out acceptance met, but historical decision validation (04a "
            "criterion 7) is unavailable and promotion is an owner decision; champion A is unchanged")
    return {"id": spec["id"], "spec_sha256": spec_sha256(spec), "base_model": spec["base_model"],
        "targets_finding": spec.get("targets_finding"), "hypothesis": spec["hypothesis"],
        "model_change": spec["model_change"], "transform": spec["transform"], "grid": list(spec["grid"]),
        "selected": {"index": best, "params": params, "tuning_mae": [s for s, _ in scores]},
        "training_data": {"tuning_windows": tuning, "rule": "selection on tuning windows only; history strictly "
            "earlier windows; parameters frozen for evaluation"},
        "evaluation_period": {"windows": evaluation, "player_games": len(pairs)},
        "primary_metric": spec["primary_metric"], "secondary_metrics": list(spec["secondary_metrics"]),
        "acceptance_threshold": acc, "regression_limits": lim,
        "result": {"experiment_mae": exp_mae, "champion_mae": champ_mae, "mae_difference": diff,
            "mae_difference_ci": ci, "experiment_bias": exp_bias, "champion_bias": champ_bias,
            "experiment_rmse": exp_rmse, "champion_rmse": champ_rmse, "windows_better": better,
            "acceptance_checks": checks, "regression_checks": limits},
        "by_window": windows_out, "promotion_verdict": verdict, "promotion_reason": reason, "champion": CHAMPION}


def run_registry(specs: Sequence[Mapping[str, Any]], rows: Sequence[Mapping[str, Any]], *,
        tuning_windows: Sequence[int], evaluation_windows: Sequence[int], seed: int) -> dict[str, Any]:
    combos = sum(len(s["grid"]) for s in specs)
    if combos > MAX_COMBINATIONS:
        raise ValueError(f"{combos} parameter combinations exceed the bound of {MAX_COMBINATIONS}")
    rows = list(rows)
    champion_rows = [r for r in rows if r["model"] == CHAMPION]
    results = [run_experiment(s, rows, tuning_windows=tuning_windows, evaluation_windows=evaluation_windows,
        seed=seed, champion_rows=champion_rows) for s in specs]
    return {"experiments": results, "parameter_combinations": combos, "max_combinations": MAX_COMBINATIONS,
        "champion": CHAMPION, "promoted": [], "failed_preserved": [r["id"] for r in results
            if r["promotion_verdict"] == REJECTED]}


def run_all(data, backtest: Mapping[str, Any], predictions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    config = backtest["config"]
    windows = sorted(set(config["tuning_windows"]) | set(config["evaluation_windows"]))
    base_models = {s["base_model"] for s in REGISTERED} | {CHAMPION}
    rows = ei.rows_from_backtest([p for p in predictions if p.get("model") in base_models], data, windows)
    for r in rows:
        r["prediction"] = r["predicted"]
    report = run_registry(REGISTERED, rows, tuning_windows=config["tuning_windows"],
        evaluation_windows=config["evaluation_windows"], seed=config["seed"])
    return {**report, "label": "HISTORICAL BACKTEST experiments (chronological; tuning W1-W3, held-out W4-W8)",
        "seed": config["seed"], "input_version": backtest.get("input_version")}


__all__ = ["run_experiment", "run_registry", "run_all", "spec_sha256", "REGISTERED", "TRANSFORMS", "VERDICTS",
    "REJECTED", "PENDING_VALIDATION", "MAX_COMBINATIONS", "SECTION18_FIELDS", "PREREGISTRATION_SHA256"]
