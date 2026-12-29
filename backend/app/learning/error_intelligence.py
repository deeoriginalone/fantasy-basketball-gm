"""V2.3.3 Phase D - error intelligence over evaluated predictions (owner prompt section 10).

ERROR = ACTUAL FP - PREDICTED FP (positive = the model under-predicted), ABSOLUTE ERROR and SQUARED ERROR per
prediction; error segmented by every dimension of section 10 that the evidence supports. A dimension whose inputs are
absent is reported UNAVAILABLE with its reason, never silently skipped.

Pre-declared rules (fixed before any V2.3.3 result was looked at; see 06-error-intelligence.md):

* a segment is analysed only with at least MIN_ROWS evaluated predictions from at least MIN_PLAYERS players,
  otherwise it is INSUFFICIENT EVIDENCE (single games and single players never make a finding);
* the 95% interval of the mean error comes from a deterministic player-cluster bootstrap (seeded per segment);
* "recurring" means the mean error has the same sign, with at least half the overall magnitude, in at least
  MIN_WINDOWS distinct evaluation windows;
* OBSERVED ERROR: interval excludes 0 and the error recurs;
* SUPPORTED CONTRIBUTING FACTOR: an OBSERVED ERROR on a dimension that is known BEFORE the game, whose mean error
  also differs from the rest of the same model's predictions (interval of the difference excludes 0). It is an
  association that repeats, not a proven cause;
* UNVERIFIED HYPOTHESIS: enough sample, |mean error| >= HYPOTHESIS_BIAS, but the interval or the repetition rule
  fails;
* otherwise NO PATTERN.

Post-game dimensions (actual minutes, minutes change) can describe where errors happened, never why: they are at
most OBSERVED ERROR. Correlation alone is never labelled a cause (owner prompt section 10).

Fix Round 1 (2026-12-29, after the independent reviews; every change is MORE conservative and was added after the
first results had been seen - disclosed as such in 06-error-intelligence.md):

* DQ #5: the minutes dimension is `pre_cutoff_mean_minutes` (the player's mean minutes over his games before the
  prediction cutoff, appearances only). It is not a model output and not an expected-minutes forecast.
* DQ #6: appearance conditioning - every evaluated row is a game the player appeared in (V2.3.2 replay predictions
  are scored only on appearances; DNPs are participation, not production). Segment findings describe conditional
  production error only.
* DQ #6: multiple testing - for each model, the bootstrap p-value of "segment mean - rest mean = 0" of every
  pre-game segment that has a delta interval is adjusted with Benjamini-Hochberg at the pre-declared FDR_Q = 0.10;
  only survivors can be SUPPORTED CONTRIBUTING FACTOR (otherwise UNVERIFIED HYPOTHESIS).
* QA F1: BOOTSTRAP >= 2000 resamples and robustness - a SUPPORTED candidate must also exclude 0 (mean and
  delta, in the bias direction) for at least STABILITY_MIN_SHARE of STABILITY_SEEDS pre-declared seeds
  (`<seed>:<model>:<dimension>:<value>:s1..s20`); otherwise UNVERIFIED HYPOTHESIS.
"""

from __future__ import annotations

import hashlib
import math
import random
from datetime import date
from typing import Any, Callable, Iterable, Mapping, Sequence

from app.learning.dataset import Dataset
from app.learning.models import games_bucket

MIN_ROWS = 100
MIN_PLAYERS = 20
MIN_WINDOWS = 3
HYPOTHESIS_BIAS = 1.0
BOOTSTRAP = 2000          # Fix Round 1 (QA F1): was 400
FDR_Q = 0.10              # Fix Round 1 (DQ #6): Benjamini-Hochberg false discovery rate per model
STABILITY_SEEDS = 20      # Fix Round 1 (QA F1): seeds of the robustness check
STABILITY_MIN_SHARE = 0.9  # at least 18 of 20 seeds must agree
APPEARANCE_CONDITIONING = ("rows are appearances only: a player who did not play has no production error row "
    "(participation is evaluated separately), so every segment error is conditional on appearing")
CI = (0.025, 0.975)
RECENT_GAMES = 5

OBSERVED_ERROR = "OBSERVED ERROR"
SUPPORTED = "SUPPORTED CONTRIBUTING FACTOR"
UNVERIFIED_HYPOTHESIS = "UNVERIFIED HYPOTHESIS"
INSUFFICIENT = "INSUFFICIENT EVIDENCE"
NO_PATTERN = "NO PATTERN"
FINDING_LABELS = (OBSERVED_ERROR, SUPPORTED, UNVERIFIED_HYPOTHESIS)
LABELS = FINDING_LABELS + (INSUFFICIENT, NO_PATTERN)
UNDERPREDICTION = "CONSISTENT UNDERPREDICTION"
OVERPREDICTION = "CONSISTENT OVERPREDICTION"
UNAVAILABLE = "UNAVAILABLE"


def error_terms(predicted: float | None, actual: float | None) -> dict[str, float] | None:
    if predicted is None or actual is None:
        return None
    error = actual - predicted
    return {"error": error, "abs_error": abs(error), "squared_error": error * error}


# ---------------------------------------------------------------- dimensions

def _bucket(value: float | None, edges: Sequence[tuple[float, str]], top: str) -> str | None:
    if value is None:
        return None
    for edge, label in edges:
        if value < edge:
            return label
    return top


def _minutes(value: float | None) -> str | None:
    return _bucket(value, ((15, "<15"), (25, "15-25"), (32, "25-32")), "32+")


def _minutes_change(row: Mapping[str, Any]) -> str | None:
    if row.get("pre_cutoff_mean_minutes") is None or row.get("actual_minutes") is None:
        return None
    return _bucket(row["actual_minutes"] - row["pre_cutoff_mean_minutes"], ((-8, "down 8+"), (8, "within 8")),
        "up 8+")


def _recent(row: Mapping[str, Any]) -> str | None:
    delta = row.get("recent_delta")
    return _bucket(delta, ((-4, "cold (recent 4+ below season)"), (4, "steady")), "hot (recent 4+ above season)")


def _rest(row: Mapping[str, Any]) -> str | None:
    rest = row.get("rest_days")
    if rest is None:
        return None
    return "back-to-back" if rest <= 0 else "1 day" if rest == 1 else "2+ days"


def _uncertainty(row: Mapping[str, Any]) -> str | None:
    interval = row.get("interval80")
    if not interval:
        return None
    return _bucket(interval[1] - interval[0], ((15, "narrow (<15)"), (25, "medium (15-25)")), "wide (25+)")


# name -> (value function, known before the game?, reason when unavailable)
DIMENSIONS: dict[str, tuple[Callable[[Mapping[str, Any]], str | None], bool, str]] = {
    "overall": (lambda r: "*", True, ""),
    "model": (lambda r: r["model"], True, ""),
    "player": (lambda r: str(r["player_id"]), True, ""),
    "date": (lambda r: f"W{r['window']}" if r.get("window") is not None else None, True,
        "no evaluation window on the rows"),
    "position": (lambda r: r.get("position"), True,
        "no dated NBA position per player-game in the extract (Yahoo eligibility is a roster attribute, not "
        "historical per game)"),
    "pre_cutoff_mean_minutes": (lambda r: _minutes(r.get("pre_cutoff_mean_minutes")), True,
        "no pre-cutoff minutes history on the rows (this is a historical mean, not a model minutes forecast)"),
    "actual_minutes": (lambda r: _minutes(r.get("actual_minutes")), False, "no actual minutes on the rows"),
    "minutes_change": (_minutes_change, False, "needs both pre-cutoff mean minutes and actual minutes"),
    "recent_performance": (_recent, True, "no pre-cutoff recent-form evidence on the rows"),
    "sample_size": (lambda r: games_bucket(r["current_games"]) if r.get("current_games") is not None else None,
        True, "no current-season game count on the rows"),
    "opponent": (lambda r: r.get("opponent_id"), True, "no opponent on the rows"),
    "home_away": (lambda r: None if r.get("home") is None else "home" if r["home"] else "away", True,
        "no home/away flag on the rows"),
    "rest": (_rest, True, "no rest-day evidence on the rows"),
    "availability_evidence": (lambda r: r.get("availability_evidence"), True,
        "no dated injury/availability snapshots exist for past games (only current Yahoo status is stored)"),
    "source_freshness": (lambda r: r.get("source_freshness"), True,
        "replay predictions share one import instant; historical source freshness was never recorded"),
    "uncertainty": (_uncertainty, True, "no prediction interval on the rows"),
    "prediction_level": (lambda r: _bucket(r["predicted"], ((15, "<15"), (25, "15-25"), (35, "25-35")), "35+"),
        True, ""),
}


# ---------------------------------------------------------------- rows from a V2.3.2 backtest

def rows_from_backtest(predictions: Iterable[Mapping[str, Any]], ds: Dataset, eval_windows: Sequence[int]
        ) -> list[dict[str, Any]]:
    """Evaluated replay predictions of the evaluation windows with their segment inputs. Every pre-game input is
    taken from the player's games strictly before the prediction's cutoff (no leakage); actual minutes, home and
    rest come from the evaluated game row itself."""
    wanted = set(eval_windows)
    by_key = {(r.player_id, r.game_id): r for r in ds.rows}
    out = []
    for p in predictions:
        if p.get("window") not in wanted or p.get("actual") is None or p.get("prediction") is None:
            continue
        cutoff = date.fromisoformat(str(p["cutoff"])[:10])
        game = by_key.get((str(p["player_id"]), str(p["game_id"])))
        before = [r for r in ds.by_player.get(str(p["player_id"]), ()) if r.game_date < cutoff]
        minutes = [r.minutes for r in before if r.minutes is not None]
        fps = [r.fp for r in before if r.fp is not None]
        recent = fps[-RECENT_GAMES:]
        terms = error_terms(p["prediction"], p["actual"])
        out.append({"prediction_id": f"{p['model']}:{p['window']}:{p['player_id']}:{p['game_id']}",
            "model": p["model"], "window": p["window"], "player_id": str(p["player_id"]),
            "game_id": str(p["game_id"]), "game_date": str(p["game_date"])[:10], "cutoff": str(p["cutoff"])[:10],
            "predicted": p["prediction"], "actual": p["actual"], **terms,
            "current_games": p.get("current_games"), "opponent_id": p.get("opponent_id"),
            "team_id": p.get("team_id"), "interval80": p.get("interval80"),
            "home": game.home if game else None, "rest_days": game.rest_days if game else None,
            "actual_minutes": game.minutes if game else None,
            "pre_cutoff_mean_minutes": sum(minutes) / len(minutes) if minutes else None,
            "recent_delta": (sum(recent) / len(recent) - sum(fps) / len(fps)) if len(fps) >= RECENT_GAMES else None,
            "payload_sha256": p.get("payload_sha256")})
    return out


# ---------------------------------------------------------------- analysis

def _q(values: list[float], p: float) -> float:
    ordered = sorted(values)
    pos = p * (len(ordered) - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)


def _bootstrap(clusters: list[tuple[float, int, float, int]], seed: str, with_rest: bool
        ) -> tuple[list[float], list[float]]:
    """Bootstrap players (clusters of (segment error sum, segment n, rest error sum, rest n)): resampled segment
    means and, when asked, segment mean minus rest mean."""
    rng = random.Random(seed)
    n = len(clusters)
    population = range(n)
    seg_sum = [c[0] for c in clusters]
    seg_n = [c[1] for c in clusters]
    rest_sum = [c[2] for c in clusters]
    rest_n = [c[3] for c in clusters]
    means, deltas = [], []
    for _ in range(BOOTSTRAP):
        idx = rng.choices(population, k=n)
        s_n = sum(map(seg_n.__getitem__, idx))
        if not s_n:
            continue
        mean = sum(map(seg_sum.__getitem__, idx)) / s_n
        means.append(mean)
        if with_rest:
            r_n = sum(map(rest_n.__getitem__, idx))
            if r_n:
                deltas.append(mean - sum(map(rest_sum.__getitem__, idx)) / r_n)
    return means, deltas


def _cluster_ci(clusters: list[tuple[float, int, float, int]], seed: str, with_rest: bool
        ) -> tuple[list[float], list[float] | None]:
    """The 95% interval of the segment mean error and, when asked, of segment mean minus rest mean."""
    means, deltas = _bootstrap(clusters, seed, with_rest)
    mean_ci = [round(_q(means, CI[0]), 6), round(_q(means, CI[1]), 6)]
    delta_ci = [round(_q(deltas, CI[0]), 6), round(_q(deltas, CI[1]), 6)] if with_rest and deltas else None
    return mean_ci, delta_ci


def _p_value(deltas: Sequence[float]) -> float | None:
    """Two-sided bootstrap p-value of 'delta = 0': (2 * min(#<=0, #>=0) + 1) / (B + 1), capped at 1."""
    if not deltas:
        return None
    k_le = sum(1 for d in deltas if d <= 0)
    k_ge = sum(1 for d in deltas if d >= 0)
    return min(1.0, (2 * min(k_le, k_ge) + 1) / (len(deltas) + 1))


def benjamini_hochberg(p_values: Sequence[float], q: float) -> list[bool]:
    """Benjamini-Hochberg step-up: reject the k smallest p-values, k = max{i : p_(i) <= i * q / m}."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    k = 0
    for rank, i in enumerate(order, start=1):
        if p_values[i] <= rank * q / m:
            k = rank
    keep = set(order[:k])
    return [i in keep for i in range(m)]


def _supports(mean_ci: Sequence[float], delta_ci: Sequence[float] | None, bias: float) -> bool:
    excludes_zero = mean_ci[0] > 0 or mean_ci[1] < 0
    differs = delta_ci is not None and (delta_ci[0] > 0 or delta_ci[1] < 0) and (delta_ci[0] * bias > 0
        or delta_ci[1] * bias > 0)
    return excludes_zero and differs


def _stable_seed_count(clusters: list[tuple[float, int, float, int]], seed: str, bias: float) -> int:
    """How many of the STABILITY_SEEDS pre-declared seeds keep both intervals away from 0 (bias direction)."""
    stable = 0
    for k in range(1, STABILITY_SEEDS + 1):
        mean_ci, delta_ci = _cluster_ci(clusters, f"{seed}:s{k}", True)
        if _supports(mean_ci, delta_ci, bias):
            stable += 1
    return stable


def _ids_sha(rows: list[Mapping[str, Any]]) -> str:
    return hashlib.sha256("\n".join(sorted(str(r["prediction_id"]) for r in rows)).encode()).hexdigest()


def _error(row: Mapping[str, Any]) -> float:
    return row["actual"] - row["predicted"]


def _segment(model: str, dimension: str, value: str, seg: list[dict], rest_of: Callable[[], list[dict]],
        pregame: bool, seed: int, source: Mapping[str, Any] | None) -> dict[str, Any]:
    errors = [_error(r) for r in seg]
    n = len(errors)
    players = len({r["player_id"] for r in seg})
    bias = sum(errors) / n
    out: dict[str, Any] = {"model": model, "dimension": dimension, "value": value, "n": n, "players": players,
        "bias": round(bias, 6), "mae": round(sum(abs(e) for e in errors) / n, 6),
        "rmse": round(math.sqrt(sum(e * e for e in errors) / n), 6), "pregame_dimension": pregame,
        "bias_ci": None, "delta_vs_rest": None, "delta_ci": None, "p_delta": None, "fdr": None, "robustness": None,
        "windows_same_sign": None, "by_window": {},
        "pattern": UNDERPREDICTION if bias > 0 else OVERPREDICTION if bias < 0 else None, "note": ""}
    windows: dict[str, list[float]] = {}
    for r, e in zip(seg, errors):
        windows.setdefault(str(r.get("window")), []).append(e)
    out["by_window"] = {w: {"n": len(v), "bias": round(sum(v) / len(v), 6)} for w, v in sorted(windows.items())}
    out["evidence"] = {"source": dict(source) if source else None,
        "filter": {"model": model, "dimension": dimension, "value": value}, "n": n,
        "prediction_ids_sha256": _ids_sha(seg)}
    if n < MIN_ROWS or players < MIN_PLAYERS:
        out["label"] = INSUFFICIENT
        out["note"] = f"below the pre-declared minimum ({MIN_ROWS} predictions from {MIN_PLAYERS} players)"
        return out
    rest = rest_of()
    clusters: dict[str, list[float]] = {}
    for r, e in zip(seg, errors):
        c = clusters.setdefault(r["player_id"], [0.0, 0, 0.0, 0])
        c[0] += e
        c[1] += 1
    with_rest = dimension != "overall" and len(rest) >= MIN_ROWS
    if with_rest:
        for r in rest:
            c = clusters.setdefault(r["player_id"], [0.0, 0, 0.0, 0])
            c[2] += _error(r)
            c[3] += 1
        rest_bias = sum(_error(r) for r in rest) / len(rest)
        out["delta_vs_rest"] = round(bias - rest_bias, 6)
    ordered = [tuple(clusters[k]) for k in sorted(clusters)]
    seed_text = f"{seed}:{model}:{dimension}:{value}"
    means, deltas = _bootstrap(ordered, seed_text, with_rest)
    mean_ci = [round(_q(means, CI[0]), 6), round(_q(means, CI[1]), 6)]
    delta_ci = [round(_q(deltas, CI[0]), 6), round(_q(deltas, CI[1]), 6)] if with_rest and deltas else None
    out["bias_ci"], out["delta_ci"] = mean_ci, delta_ci
    if pregame and with_rest and deltas:
        out["p_delta"] = round(_p_value(deltas), 8)
    out["_clusters"], out["_seed"] = ordered, seed_text
    same = sum(1 for w in out["by_window"].values()
        if bias != 0 and w["bias"] * bias > 0 and abs(w["bias"]) >= abs(bias) / 2)
    out["windows_same_sign"] = same
    excludes_zero = mean_ci[0] > 0 or mean_ci[1] < 0
    recurring = same >= MIN_WINDOWS
    if excludes_zero and recurring:
        differs = delta_ci is not None and (delta_ci[0] > 0 or delta_ci[1] < 0) and (delta_ci[0] * bias > 0
            or delta_ci[1] * bias > 0)
        if pregame and differs:
            out["label"] = SUPPORTED  # candidate: analyze() still applies the FDR and robustness rules
            out["note"] = ("known before the game, recurs and differs from the rest of this model's predictions: a "
                "repeated association, not a proven cause")
        else:
            out["label"] = OBSERVED_ERROR
            out["note"] = ("post-game dimension: describes where errors happened, never why" if not pregame else
                "recurring error; not different from the rest of the model's predictions" if dimension != "overall"
                else "recurring model-wide error")
    elif abs(bias) >= HYPOTHESIS_BIAS:
        out["label"] = UNVERIFIED_HYPOTHESIS
        out["note"] = ("interval includes 0" if not excludes_zero else
            f"does not recur in {MIN_WINDOWS} windows")
    else:
        out["label"] = NO_PATTERN
    return out


def analyze(rows: Sequence[Mapping[str, Any]], *, seed: int, source: Mapping[str, Any] | None = None
        ) -> dict[str, Any]:
    rows = [dict(r) for r in rows if r.get("actual") is not None and r.get("predicted") is not None]
    segments, unavailable = [], []
    models = sorted({r["model"] for r in rows})
    for dimension, (fn, pregame, reason) in DIMENSIONS.items():
        values = [fn(r) for r in rows]
        if rows and all(v is None for v in values):
            unavailable.append({"dimension": dimension, "status": UNAVAILABLE, "reason": reason})
            continue
        if dimension == "model":
            continue  # every segment is already per model
        for model in models:
            idx = [i for i, r in enumerate(rows) if r["model"] == model]
            groups: dict[str, list[dict]] = {}
            for i in idx:
                if values[i] is not None:
                    groups.setdefault(values[i], []).append(rows[i])
            for value in sorted(groups):
                rest_of = (lambda value=value: [r for other, grp in groups.items() if other != value for r in grp])
                segments.append(_segment(model, dimension, value, groups[value], rest_of, pregame, seed, source))
    _apply_fdr_and_robustness(segments, models)
    findings = [s for s in segments if s["label"] in FINDING_LABELS]
    counts: dict[str, int] = {}
    for s in segments:
        counts[s["label"]] = counts.get(s["label"], 0) + 1
    dates = sorted({str(r.get("game_date")) for r in rows if r.get("game_date")})
    return {"predeclared": {"min_rows": MIN_ROWS, "min_players": MIN_PLAYERS, "min_windows": MIN_WINDOWS,
            "hypothesis_bias": HYPOTHESIS_BIAS, "bootstrap": BOOTSTRAP, "interval": list(CI),
            "cluster": "player", "seed": seed, "error_definition": "actual FP - predicted FP",
            "recurring_rule": f"same sign with at least half the overall magnitude in >= {MIN_WINDOWS} windows",
            "fdr_q": FDR_Q, "fdr_method": "Benjamini-Hochberg per model over pre-game segments with a delta interval",
            "p_value": "two-sided bootstrap: (2 * min(#delta<=0, #delta>=0) + 1) / (B + 1)",
            "stability_seeds": STABILITY_SEEDS, "stability_min_share": STABILITY_MIN_SHARE,
            "appearance_conditioning": APPEARANCE_CONDITIONING,
            "rule_history": "FDR, 2000 resamples and the 20-seed stability rule were added in Fix Round 1 "
                "(2026-12-29) after the first results were reviewed; they can only remove SUPPORTED labels"},
        "dimensions": list(DIMENSIONS), "unavailable": unavailable, "segments": segments,
        "findings": sorted(findings, key=lambda s: (s["model"], s["dimension"], s["value"])),
        "label_counts": dict(sorted(counts.items())), "rows": len(rows), "models": models,
        "first_game_date": dates[0] if dates else None, "latest_game_date": dates[-1] if dates else None,
        "evaluation_windows": sorted({r.get("window") for r in rows if r.get("window") is not None})}


def _apply_fdr_and_robustness(segments: list[dict[str, Any]], models: Sequence[str]) -> None:
    for model in models:
        family = [s for s in segments if s["model"] == model and s.get("p_delta") is not None]
        survives = benjamini_hochberg([s["p_delta"] for s in family], FDR_Q)
        for s, ok in zip(family, survives):
            s["fdr"] = {"q": FDR_Q, "family_size": len(family), "survives": ok}
    for s in segments:
        clusters, seed_text = s.pop("_clusters", None), s.pop("_seed", None)
        if s["label"] != SUPPORTED:
            continue
        if not (s.get("fdr") or {}).get("survives"):
            s["label"] = UNVERIFIED_HYPOTHESIS
            s["note"] = (f"does not survive the Benjamini-Hochberg FDR (q={FDR_Q}) across this model's pre-game "
                "segment tests")
            continue
        stable = _stable_seed_count(clusters, seed_text, s["bias"])
        needed = math.ceil(STABILITY_MIN_SHARE * STABILITY_SEEDS)
        s["robustness"] = {"seeds": STABILITY_SEEDS, "stable": stable, "required": needed,
            "resamples": BOOTSTRAP}
        if stable < needed:
            s["label"] = UNVERIFIED_HYPOTHESIS
            s["note"] = (f"not stable: both intervals exclude 0 for only {stable} of {STABILITY_SEEDS} pre-declared "
                f"seeds (>= {needed} required)")


__all__ = ["analyze", "benjamini_hochberg", "rows_from_backtest", "error_terms", "DIMENSIONS", "LABELS", "FINDING_LABELS"]
