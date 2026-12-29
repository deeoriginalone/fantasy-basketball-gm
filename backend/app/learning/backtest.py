"""Rolling-origin chronological backtest exactly as pre-registered in 04a-preregistration.md.

At cutoff C_i every model sees only games with game_date < C_i; the test window W_i = [C_i, C_i + 7) (W_8 ends
12-27 inclusive). Parameters used for W_i are chosen by pooled MAE on windows W_j whose outcomes are known by C_i
(end_j <= C_i), ties broken by grid order; W_1 (no known outcomes) uses the first grid entry. Population (identical for
all models): player-games in W_i of players with a Model A value at C_i whose actual Yahoo FP is computable; a row any
model cannot predict is excluded for all models and counted against that model. Uncertainty: paired player-cluster
bootstrap with `random.Random(seed)`, the same resample draws for every challenger.
"""

from __future__ import annotations

import json
import math
import random
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from operator import mul
from typing import Any, Sequence

from app.learning import models as m
from app.learning.dataset import Dataset

MODELS = ("A", "B", "C", "D", "E")
CHALLENGERS = ("B", "C", "D", "E")


@dataclass(frozen=True)
class BacktestConfig:
    cutoffs: tuple[date, ...] = tuple(date(2026, 11, 3) + timedelta(days=7 * i) for i in range(8))
    window_days: int = 7
    final_window_end: date = date(2026, 12, 28)
    tuning_windows: tuple[int, ...] = (1, 2, 3)
    evaluation_windows: tuple[int, ...] = (4, 5, 6, 7, 8)
    grid_lambda: tuple[float, ...] = (0, 0.01, 0.02, 0.03, 0.05, 0.07, 0.10, 0.15, 0.20)
    grid_k: tuple[float, ...] = (1, 2, 3, 5, 8, 12, 20)
    grid_lambda_m: tuple[float, ...] = (0.02, 0.05, 0.10, 0.20)
    grid_k_m: tuple[float, ...] = (2, 5, 10)
    grid_k_r: tuple[float, ...] = (30, 100, 300)
    grid_s: tuple[float, ...] = (0, 0.25, 0.5, 0.75, 1.0)
    opponent_shrink_games: int = 10
    seed: int = 20261228
    bootstrap: int = 1000
    pair_gap: float = 3.0
    interval: tuple[float, float] = (0.10, 0.90)


PREREGISTERED = BacktestConfig()


def config_to_json(cfg: BacktestConfig) -> dict[str, Any]:
    doc = asdict(cfg)
    doc["cutoffs"] = [c.isoformat() for c in cfg.cutoffs]
    doc["final_window_end"] = cfg.final_window_end.isoformat()
    return {key: list(value) if isinstance(value, tuple) else value for key, value in doc.items()}


def config_from_json(doc: dict[str, Any]) -> BacktestConfig:
    values = dict(doc)
    values.pop("preregistered", None)
    values["cutoffs"] = tuple(date.fromisoformat(c) for c in values["cutoffs"])
    values["final_window_end"] = date.fromisoformat(values["final_window_end"])
    for key, value in list(values.items()):
        if isinstance(value, list):
            values[key] = tuple(value)
    return BacktestConfig(**values)


def parameter_combinations(cfg: BacktestConfig) -> int:
    b = len(cfg.grid_lambda)
    c = len(cfg.grid_lambda) * len(cfg.grid_k)
    d = len(cfg.grid_lambda_m) * len(cfg.grid_k_m) * len(cfg.grid_k_r)
    e = len(cfg.grid_s) * 2  # s x base model choice {C, D}
    return b + c + d + e


@dataclass(frozen=True)
class Window:
    index: int
    cutoff: date
    start: date
    end: date  # exclusive
    role: str


def windows(cfg: BacktestConfig) -> list[Window]:
    out = []
    for index, cutoff in enumerate(cfg.cutoffs, start=1):
        end = min(cutoff + timedelta(days=cfg.window_days), cfg.final_window_end)
        role = "evaluation" if index in cfg.evaluation_windows else "tuning" if index in cfg.tuning_windows else "unused"
        out.append(Window(index, cutoff, cutoff, end, role))
    return out


def selection_windows(cfg: BacktestConfig, index: int) -> tuple[int, ...]:
    wins = windows(cfg)
    cutoff = wins[index - 1].cutoff
    return tuple(w.index for w in wins if w.index < index and w.end <= cutoff)


# ---------------------------------------------------------------- metrics

def _ranks(values: Sequence[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for t in range(i, j + 1):
            ranks[order[t]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(x: Sequence[float], y: Sequence[float]) -> float | None:
    if len(x) < 3:
        return None
    rx, ry = _ranks(x), _ranks(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if not sxx or not syy:
        return None
    return sxy / math.sqrt(sxx * syy)


def _pair_score(pp: float, pq: float, ap: float, aq: float) -> float:
    if pp == pq:
        return 0.5
    return 1.0 if (pp > pq) == (ap > aq) else 0.0


def pairwise_accuracy(pred: dict[str, float], actual: dict[str, float], gap: float) -> tuple[float | None, int]:
    keys = sorted(actual)
    total, pairs = 0.0, 0
    for i, p in enumerate(keys):
        for q in keys[i + 1:]:
            if abs(actual[p] - actual[q]) >= gap:
                pairs += 1
                total += _pair_score(pred[p], pred[q], actual[p], actual[q])
    return (total / pairs if pairs else None), pairs


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False, default=str)


def _q(values: list[float], p: float) -> float:
    return m.quantile(sorted(values), p)


# ---------------------------------------------------------------- population and candidates

@dataclass
class Entry:
    player_id: str
    window: int
    cutoff: date
    a_value: float
    a_formula: float | None
    games: int
    bucket: str
    prior_available: bool
    minutes_tier: str
    team_id: str
    rows: list[tuple[Any, float]] = field(default_factory=list)  # (PlayerGame, actual fp)
    cands: dict[tuple, float] = field(default_factory=dict)
    factors: list[float] = field(default_factory=list)  # opponent factor per row


def _minutes_tier(hist) -> str:
    values = [r.minutes for r in hist if r.minutes is not None]
    if not values:
        return "unknown"
    avg = sum(values) / len(values)
    return "<20" if avg < 20 else "20-30" if avg < 30 else "30+"


def _candidates(cfg: BacktestConfig, hist, cutoff: date, prior) -> dict[tuple, float] | dict:
    out: dict[tuple, float] = {}
    prior_fpg = prior.fpg if prior is not None else None
    prior_mpg = prior.mpg if prior is not None and prior.fpg is not None else None
    prior_fpm = prior.fp_per_minute if prior is not None else None
    for lam in cfg.grid_lambda:
        value = m.model_b(hist, cutoff, lam)
        if value is not None:
            out[("B", lam)] = value
        for k in cfg.grid_k:
            value = m.model_c(hist, cutoff, lam, k, prior_fpg)
            if value is not None:
                out[("C", lam, k)] = value
    for lam_r in cfg.grid_lambda:
        for lam_m in cfg.grid_lambda_m:
            for k_m in cfg.grid_k_m:
                for k_r in cfg.grid_k_r:
                    value, _minutes, _rate = m.model_d(hist, cutoff, lam_m, k_m, lam_r, k_r, prior_mpg, prior_fpm)
                    if value is not None:
                        out[("D", lam_m, k_m, lam_r, k_r)] = value
    return out


def candidate_predictions(ds: Dataset, cfg: BacktestConfig, player_id: str, cutoff: date) -> dict[tuple, float]:
    return _candidates(cfg, m.history(ds, player_id, cutoff), cutoff, ds.prior.get(player_id))


def _population(ds: Dataset, cfg: BacktestConfig, win: Window, factors) -> tuple[list[Entry], Counter, dict]:
    exclusions: Counter = Counter()
    per_model = {name: 0 for name in MODELS}
    entries: list[Entry] = []
    window_rows: dict[str, list] = defaultdict(list)
    for row in ds.rows:
        if win.start <= row.game_date < win.end:
            window_rows[row.player_id].append(row)
    n_b, n_c, n_d = len(cfg.grid_lambda), len(cfg.grid_lambda) * len(cfg.grid_k), \
        len(cfg.grid_lambda) * len(cfg.grid_lambda_m) * len(cfg.grid_k_m) * len(cfg.grid_k_r)
    for player in sorted(window_rows):
        rows = window_rows[player]
        a = m.model_a(ds, player, win.cutoff)
        if a.value is None:
            exclusions["no_model_a_value_at_cutoff"] += len(rows)
            continue
        scored = [(row, row.fp) for row in rows if row.fp is not None]
        exclusions["actual_fp_not_computable"] += len(rows) - len(scored)
        if not scored:
            continue
        hist = m.history(ds, player, win.cutoff)
        prior = ds.prior.get(player)
        cands = _candidates(cfg, hist, win.cutoff, prior)
        counts = Counter(key[0] for key in cands)
        missing = [name for name, n in (("B", n_b), ("C", n_c), ("D", n_d)) if counts[name] != n]
        if missing:
            for name in missing:
                per_model[name] += len(scored)
            if "C" in missing or "D" in missing:
                per_model["E"] += len(scored)
            exclusions["model_cannot_predict"] += len(scored)
            continue
        entries.append(Entry(player_id=player, window=win.index, cutoff=win.cutoff, a_value=a.value,
            a_formula=a.formula_value, games=a.current_games, bucket=m.games_bucket(a.current_games),
            prior_available=prior is not None and prior.fpg is not None, minutes_tier=_minutes_tier(hist),
            team_id=hist[-1].team_id, rows=scored, cands=cands,
            factors=[m.opponent_factor(factors, row.opponent_id) for row, _ in scored]))
    return entries, exclusions, per_model


# ---------------------------------------------------------------- selection

def _keys(cfg: BacktestConfig, model: str, lam_r: float | None = None) -> list[tuple]:
    if model == "B":
        return [("B", lam) for lam in cfg.grid_lambda]
    if model == "C":
        return [("C", lam, k) for lam in cfg.grid_lambda for k in cfg.grid_k]
    return [("D", lam_m, k_m, lam_r, k_r) for lam_m in cfg.grid_lambda_m for k_m in cfg.grid_k_m for k_r in cfg.grid_k_r]


def _argmin(keys: list, errors: dict, sel: tuple[int, ...]):
    best, best_mae = keys[0], None
    for key in keys:
        n = sum(errors[j]["n"] for j in sel)
        if not n:
            return keys[0], None
        mae = sum(errors[j]["abs"][key] for j in sel) / n
        if best_mae is None or mae < best_mae:
            best, best_mae = key, mae
    return best, best_mae


def _e_preds(entry: Entry, base_key: tuple, s: float) -> list[float]:
    base = entry.cands[base_key]
    return [m.matchup_adjust(base, r, s) for r in entry.factors]


def _row_preds(entry: Entry, model: str, sel: dict) -> list[float]:
    if model == "A":
        return [entry.a_value] * len(entry.rows)
    if model == "E":
        return _e_preds(entry, sel["E_base_key"], sel["E_s"])
    return [entry.cands[sel[model]]] * len(entry.rows)


def _describe(key: tuple) -> dict[str, Any]:
    if key[0] == "B":
        return {"lambda": key[1]}
    if key[0] == "C":
        return {"lambda": key[1], "k": key[2]}
    return {"lambda_m": key[1], "k_m": key[2], "lambda_r": key[3], "k_r": key[4]}


def selected_to_json(sel: dict) -> dict[str, Any]:
    return {"B": _describe(sel["B"]), "C": _describe(sel["C"]), "D": _describe(sel["D"]),
        "E": {"base": sel["E_base_key"][0], "base_parameters": _describe(sel["E_base_key"]), "s": sel["E_s"]},
        "selection_windows": list(sel["windows"]), "selection_mae": sel["mae"]}


def selected_from_json(doc: dict[str, Any]) -> dict:
    def key(name: str, d: dict) -> tuple:
        if name == "B":
            return ("B", d["lambda"])
        if name == "C":
            return ("C", d["lambda"], d["k"])
        return ("D", d["lambda_m"], d["k_m"], d["lambda_r"], d["k_r"])
    return {"B": key("B", doc["B"]), "C": key("C", doc["C"]), "D": key("D", doc["D"]),
        "E_base_key": key(doc["E"]["base"], doc["E"]["base_parameters"]), "E_s": doc["E"]["s"],
        "windows": tuple(doc.get("selection_windows", ())), "mae": doc.get("selection_mae")}


# ---------------------------------------------------------------- metric blocks

def _metrics(entries: list[Entry], preds: dict[int, list[float]], intervals: dict[int, tuple | None],
        gap: float) -> dict[str, Any]:
    errors, covered, covered_n = [], 0, 0
    pred_mean: dict[str, float] = {}
    act_mean: dict[str, float] = {}
    for idx, entry in enumerate(entries):
        p = preds[idx]
        for (row, actual), value in zip(entry.rows, p):
            errors.append(actual - value)
        pred_mean[entry.player_id] = sum(p) / len(p)
        act_mean[entry.player_id] = sum(a for _, a in entry.rows) / len(entry.rows)
        interval = intervals.get(idx)
        if interval is not None:
            for (_, actual), value in zip(entry.rows, p):
                covered_n += 1
                covered += interval[0] <= actual - value <= interval[1]
    n = len(errors)
    if not n:
        return {"n": 0}
    keys = sorted(pred_mean)
    acc, pairs = pairwise_accuracy(pred_mean, act_mean, gap)
    return {"n": n, "players": len(entries), "mae": sum(abs(e) for e in errors) / n,
        "rmse": math.sqrt(sum(e * e for e in errors) / n), "bias": sum(errors) / n,
        "spearman": spearman([pred_mean[k] for k in keys], [act_mean[k] for k in keys]),
        "pairwise_accuracy": acc, "pairs": pairs,
        "coverage80": covered / covered_n if covered_n else None, "coverage_n": covered_n}


def _segment(entries_preds: list[tuple[Entry, list[float]]], attr: str) -> dict[str, Any]:
    groups: dict[str, list[float]] = defaultdict(list)
    for entry, preds in entries_preds:
        value = getattr(entry, attr)
        label = ("yes" if value else "no") if attr == "prior_available" else str(value)
        groups[label].extend(actual - p for (_, actual), p in zip(entry.rows, preds))
    return {label: {"n": len(errs), "mae": sum(abs(e) for e in errs) / len(errs), "bias": sum(errs) / len(errs)}
        for label, errs in sorted(groups.items())}


# ---------------------------------------------------------------- main

def run_backtest(ds: Dataset, cfg: BacktestConfig = PREREGISTERED, *, keep_predictions: bool = False) -> dict[str, Any]:
    wins = windows(cfg)
    pops: dict[int, list[Entry]] = {}
    win_meta: dict[int, dict] = {}
    factors_by_window: dict[int, dict] = {}
    errors: dict[int, dict] = {}
    for win in wins:
        factors = m.opponent_factors(ds, win.cutoff, cfg.opponent_shrink_games)
        factors_by_window[win.index] = factors
        entries, exclusions, per_model = _population(ds, cfg, win, factors)
        pops[win.index] = entries
        win_meta[win.index] = {"exclusions": per_model, "population_exclusions": dict(sorted(exclusions.items()))}
        abs_by_key: dict[tuple, float] = defaultdict(float)
        n = 0
        for entry in entries:
            actuals = [a for _, a in entry.rows]
            n += len(actuals)
            for key, value in entry.cands.items():
                abs_by_key[key] += sum(abs(a - value) for a in actuals)
        errors[win.index] = {"n": n, "abs": abs_by_key}

    selections: dict[int, dict] = {}
    for win in wins:
        sel_windows = selection_windows(cfg, win.index)
        b_key, b_mae = _argmin(_keys(cfg, "B"), errors, sel_windows)
        c_key, c_mae = _argmin(_keys(cfg, "C"), errors, sel_windows)
        d_key, d_mae = _argmin(_keys(cfg, "D", c_key[1]), errors, sel_windows)
        base_key = d_key if (c_mae is not None and d_mae is not None and d_mae < c_mae) else c_key
        s_best, s_mae = cfg.grid_s[0], None
        n_sel = sum(errors[j]["n"] for j in sel_windows)
        if n_sel:
            for s in cfg.grid_s:
                total = 0.0
                for j in sel_windows:
                    for entry in pops[j]:
                        total += sum(abs(a - p) for (_, a), p in zip(entry.rows, _e_preds(entry, base_key, s)))
                mae = total / n_sel
                if s_mae is None or mae < s_mae:
                    s_best, s_mae = s, mae
        selections[win.index] = {"B": b_key, "C": c_key, "D": d_key, "E_base_key": base_key, "E_s": s_best,
            "windows": sel_windows, "mae": {"B": b_mae, "C": c_mae, "D": d_mae, "E": s_mae}}

    lo_p, hi_p = cfg.interval
    window_results = []
    eval_rows: dict[str, list[tuple[Entry, list[float]]]] = {name: [] for name in MODELS}
    eval_intervals: dict[str, list[tuple | None]] = {name: [] for name in MODELS}
    predictions_out = []
    for win in wins:
        sel = selections[win.index]
        entries = pops[win.index]
        metrics = {}
        for model in MODELS:
            residuals: dict[str, list[float]] = defaultdict(list)
            pooled: list[float] = []
            for j in sel["windows"]:
                for entry in pops[j]:
                    for (_, actual), p in zip(entry.rows, _row_preds(entry, model, sel)):
                        residuals[entry.bucket].append(actual - p)
                        pooled.append(actual - p)
            preds, intervals = {}, {}
            for idx, entry in enumerate(entries):
                preds[idx] = _row_preds(entry, model, sel)
                source = residuals.get(entry.bucket) or pooled
                intervals[idx] = m.residual_interval(source, lo_p, hi_p) if source else None
            metrics[model] = _metrics(entries, preds, intervals, cfg.pair_gap)
            if win.role == "evaluation":
                for idx, entry in enumerate(entries):
                    eval_rows[model].append((entry, preds[idx]))
                    eval_intervals[model].append(intervals[idx])
            if keep_predictions:
                for idx, entry in enumerate(entries):
                    for r_i, ((row, actual), p) in enumerate(zip(entry.rows, preds[idx])):
                        predictions_out.append({"window": win.index, "model": model, "player_id": entry.player_id,
                            "game_id": row.game_id, "game_date": row.game_date.isoformat(), "team_id": row.team_id,
                            "opponent_id": row.opponent_id, "cutoff": win.cutoff.isoformat(), "prediction": p,
                            "actual": actual, "interval80": list(intervals[idx]) if intervals[idx] else None,
                            "current_games": entry.games, "opponent_factor": entry.factors[r_i],
                            "payload_sha256": row.payload_sha256})
        window_results.append({"index": win.index, "role": win.role, "cutoff": win.cutoff.isoformat(),
            "start": win.start.isoformat(), "end_exclusive": win.end.isoformat(),
            "games": len({row.game_id for e in entries for row, _ in e.rows}),
            "players": len(entries), "metrics": metrics, "selected": selected_to_json(sel), **win_meta[win.index]})

    models_out = {}
    for model in MODELS:
        idx_map = {i: p for i, (_, p) in enumerate(eval_rows[model])}
        ints = {i: v for i, v in enumerate(eval_intervals[model])}
        pooled = _metrics([e for e, _ in eval_rows[model]], idx_map, ints, cfg.pair_gap)
        # pooled pairwise / spearman across windows: pairs within each window, mean of window rho
        per_window = {str(w["index"]): w["metrics"][model] for w in window_results}
        evals = [per_window[str(i)] for i in cfg.evaluation_windows if per_window[str(i)].get("n")]
        pair_total = sum((w["pairwise_accuracy"] or 0) * w["pairs"] for w in evals)
        pairs = sum(w["pairs"] for w in evals)
        rhos = [w["spearman"] for w in evals if w.get("spearman") is not None]
        pooled["pairwise_accuracy"] = pair_total / pairs if pairs else None
        pooled["pairs"] = pairs
        pooled["spearman"] = sum(rhos) / len(rhos) if rhos else None
        pooled["players"] = len({e.player_id for e, _ in eval_rows[model]})
        models_out[model] = {"windows": per_window, "pooled": pooled, "segments": {
            "current_games": _segment(eval_rows[model], "bucket"),
            "minutes_tier": _segment(eval_rows[model], "minutes_tier"),
            "prior_available": _segment(eval_rows[model], "prior_available")}}

    comparisons = _bootstrap(cfg, eval_rows, models_out, window_results)
    drift_inputs = _drift_inputs(cfg, window_results, pops, selections)
    result = {"config": {**config_to_json(cfg), "preregistered": cfg == PREREGISTERED},
        "input_version": ds.input_version, "parameter_combinations": parameter_combinations(cfg),
        "dataset": {"rows": len(ds.rows), "exclusions": dict(sorted(ds.exclusions.items())),
            "players": len(ds.by_player), "games": len(ds.by_game)},
        "windows": window_results, "models": models_out, "comparisons": comparisons,
        "participation": _participation(ds, cfg, wins), "model_a_check": _a_check(pops),
        "leakage_audit": _leakage_audit(ds, cfg, wins, pops), "drift_inputs": drift_inputs}
    if keep_predictions:
        result["predictions"] = predictions_out
    return result


def _a_check(pops: dict[int, list[Entry]]) -> dict[str, Any]:
    entries = [e for entries in pops.values() for e in entries]
    equal = sum(1 for e in entries if e.a_formula is not None and e.a_value == e.a_formula)
    diffs = [abs(e.a_value - e.a_formula) for e in entries if e.a_formula is not None]
    return {"predictions": len(entries), "bitwise_equal": equal, "not_bitwise_equal": len(entries) - equal,
        "max_abs_difference": max(diffs, default=0.0),
        "formula": "(sum of current-season FP + 2 x 2025-26 FP/G) / (games + 2); without a fresh prior: mean FP"}


def _leakage_audit(ds: Dataset, cfg: BacktestConfig, wins: list[Window], pops) -> dict[str, Any]:
    failures = []
    for win in wins:
        truncated = ds.truncated(win.cutoff)
        factors = m.opponent_factors(truncated, win.cutoff, cfg.opponent_shrink_games)
        if factors != m.opponent_factors(ds, win.cutoff, cfg.opponent_shrink_games):
            failures.append(f"W{win.index}: opponent factors use games on/after the cutoff")
        for entry in pops[win.index]:
            if m.model_a(truncated, entry.player_id, win.cutoff).value != entry.a_value:
                failures.append(f"W{win.index} {entry.player_id}: model A differs without future games")
            if candidate_predictions(truncated, cfg, entry.player_id, win.cutoff) != entry.cands:
                failures.append(f"W{win.index} {entry.player_id}: challenger differs without future games")
        for j in selection_windows(cfg, win.index):
            if any(row.game_date >= win.cutoff for e in pops[j] for row, _ in e.rows):
                failures.append(f"W{win.index}: selection used an outcome on/after the cutoff")
    return {"passed": not failures, "cutoffs_checked": len(wins), "failures": failures[:50],
        "method": "every prediction recomputed on a dataset truncated at the cutoff must be identical; selection "
            "windows must end on or before the cutoff"}


def _participation(ds: Dataset, cfg: BacktestConfig, wins: list[Window]) -> dict[str, Any]:
    """Participation (separate from conditional production). A team Final game counts as an appearance only when the
    player logged it FOR the team he last appeared for before the cutoff; it is a DNP only when his own surrounding
    logs confirm he was on that team; otherwise UNKNOWN_MEMBERSHIP (19-data-quality-review C1/F1). The previous
    definition (appearance by game id, every other team game an inferred DNP) is kept as `legacy_last_team_by_game_id`
    for comparison only."""
    reasons = ("team_changed", "no_later_log", "not_yet_on_team")
    total = {"players": 0, "team_games": 0, "appearances": 0, "dnp": 0, **{r: 0 for r in reasons}}
    legacy = {"team_games": 0, "appearances": 0}
    abs_err, measured = 0.0, 0
    by_window = {}
    for win in wins:
        if win.role != "evaluation":
            continue
        w = {"players": 0, "team_games": 0, "appearances": 0, "dnp": 0, **{r: 0 for r in reasons}}
        w_legacy_app = 0
        for player in ds.by_player:
            hist = m.history(ds, player, win.cutoff)
            if not hist or m.model_a(ds, player, win.cutoff).value is None:
                continue
            team = hist[-1].team_id
            games = [g for g in ds.team_games.get(team, ()) if win.start <= g.game_date < win.end and g.final]
            if not games:
                continue
            ids = {g.game_id for g in games}
            w_legacy_app += sum(1 for row in ds.by_player[player] if row.game_id in ids)
            played = dnp = 0
            for g in games:
                outcome, reason = m.participation_outcome(ds, player, team, g)
                if outcome == "APPEARED":
                    played += 1
                elif outcome == "DNP":
                    dnp += 1
                else:
                    w[reason] += 1
            w["team_games"] += len(games)
            w["appearances"] += played
            w["dnp"] += dnp
            w["players"] += 1
            rate = m.participation_rate(ds, player, win.cutoff)
            if rate.rate is not None and played + dnp:
                abs_err += abs(rate.rate - played / (played + dnp))
                measured += 1
        known = w["appearances"] + w["dnp"]
        unknown = sum(w[r] for r in reasons)
        by_window[str(win.index)] = {"players": w["players"], "team_games": w["team_games"],
            "appearances": w["appearances"], "dnp": w["dnp"], "unknown_membership": unknown,
            "appearance_rate": w["appearances"] / known if known else None,
            "legacy_appearances": w_legacy_app, "legacy_inferred_dnp": w["team_games"] - w_legacy_app}
        for key in total:
            total[key] += w[key]
        legacy["team_games"] += w["team_games"]
        legacy["appearances"] += w_legacy_app
    known = total["appearances"] + total["dnp"]
    return {"definition": "Final counting games of the team the player last appeared for before the cutoff (players "
        "with a Model A value at the cutoff): APPEARED = a log in that game for that team; DNP = no such log while "
        "the player's previous and next logs are both for that team; otherwise UNKNOWN_MEMBERSHIP "
        "(team_changed / no_later_log / not_yet_on_team), excluded from the rate",
        "players": total["players"], "team_games": total["team_games"], "appearances": total["appearances"],
        "dnp": total["dnp"], "unknown_membership": {"total": sum(total[r] for r in reasons),
            **{r: total[r] for r in reasons}},
        "appearance_rate": total["appearances"] / known if known else None,
        "baseline_last14_rate_mae": abs_err / measured if measured else None, "baseline_measured": measured,
        "by_window": by_window, "dnp_scored_as_zero_fp": False,
        "legacy_last_team_by_game_id": {"team_games": legacy["team_games"], "appearances": legacy["appearances"],
            "inferred_dnp": legacy["team_games"] - legacy["appearances"],
            "note": "previous definition (no team check, every other team game a DNP); comparison only"}}


def _bootstrap(cfg: BacktestConfig, eval_rows, models_out, window_results) -> dict[str, Any]:
    players = sorted({e.player_id for e, _ in eval_rows["A"]})
    index = {p: i for i, p in enumerate(players)}
    n_players = len(players)
    a_abs = [0.0] * n_players
    count = [0] * n_players
    ch_abs = {name: [0.0] * n_players for name in CHALLENGERS}
    for model, target in [("A", a_abs)] + [(name, ch_abs[name]) for name in CHALLENGERS]:
        for entry, preds in eval_rows[model]:
            i = index[entry.player_id]
            target[i] += sum(abs(a - p) for (_, a), p in zip(entry.rows, preds))
            if model == "A":
                count[i] += len(entry.rows)
    # pairwise matrices per evaluation window (window-local player order), integer-coded: 2 x score difference
    pair_blocks = []
    for win_i in cfg.evaluation_windows:
        rows_by = {name: {e.player_id: (sum(p) / len(p), sum(a for _, a in e.rows) / len(e.rows))
            for e, p in eval_rows[name] if e.window == win_i} for name in MODELS}
        local = sorted(rows_by["A"])
        if not local:
            continue
        valid = [[0] * len(local) for _ in local]
        diff = {name: [[0] * len(local) for _ in local] for name in CHALLENGERS}
        for x, p in enumerate(local):
            for y, q in enumerate(local):
                if x == y:
                    continue
                ap, aq = rows_by["A"][p][1], rows_by["A"][q][1]
                if abs(ap - aq) < cfg.pair_gap:
                    continue
                valid[x][y] = 1
                base = _pair_score(rows_by["A"][p][0], rows_by["A"][q][0], ap, aq)
                for name in CHALLENGERS:
                    score = _pair_score(rows_by[name][p][0], rows_by[name][q][0], ap, aq)
                    diff[name][x][y] = int(round(2 * (score - base)))
        pair_blocks.append(([index[p] for p in local], valid, diff))
    rng = random.Random(cfg.seed)
    deltas = {name: [] for name in CHALLENGERS}
    pair_deltas = {name: [] for name in CHALLENGERS}
    bias = {name: [] for name in CHALLENGERS}
    for _ in range(cfg.bootstrap):
        draw = [0] * n_players
        for _k in range(n_players):
            draw[rng.randrange(n_players)] += 1
        n = sum(c * k for c, k in zip(draw, count))
        a_total = sum(c * v for c, v in zip(draw, a_abs))
        for name in CHALLENGERS:
            deltas[name].append((sum(c * v for c, v in zip(draw, ch_abs[name])) - a_total) / n if n else 0.0)
        den = 0
        nums = {name: 0 for name in CHALLENGERS}
        for global_idx, valid, diff in pair_blocks:
            c_local = [draw[g] for g in global_idx]
            for x, cx in enumerate(c_local):
                if not cx:
                    continue
                den += cx * sum(map(mul, valid[x], c_local))
                for name in CHALLENGERS:
                    nums[name] += cx * sum(map(mul, diff[name][x], c_local))
        for name in CHALLENGERS:
            pair_deltas[name].append(nums[name] / (2 * den) if den else 0.0)
    out = {}
    a_pooled = models_out["A"]["pooled"]
    for name in CHALLENGERS:
        pooled = models_out[name]["pooled"]
        d = deltas[name]
        pd = pair_deltas[name]
        out[name] = {"model": name, "n": pooled.get("n"), "players": pooled.get("players"),
            "pooled_mae_a": a_pooled.get("mae"), "pooled_mae": pooled.get("mae"),
            "delta_mae": pooled["mae"] - a_pooled["mae"] if pooled.get("n") else None,
            "delta_mae_ci95": [_q(d, 0.025), _q(d, 0.975)] if d else None,
            "delta_pairwise": (pooled["pairwise_accuracy"] - a_pooled["pairwise_accuracy"])
                if pooled.get("pairwise_accuracy") is not None and a_pooled.get("pairwise_accuracy") is not None else None,
            "delta_pairwise_ci95": [_q(pd, 0.025), _q(pd, 0.975)] if pd else None,
            "window_mae_a": {str(i): models_out["A"]["windows"][str(i)].get("mae") for i in cfg.evaluation_windows},
            "window_mae": {str(i): models_out[name]["windows"][str(i)].get("mae") for i in cfg.evaluation_windows},
            "bias": pooled.get("bias"), "coverage_pooled": pooled.get("coverage80"),
            "coverage_by_window": {str(i): models_out[name]["windows"][str(i)].get("coverage80")
                for i in cfg.evaluation_windows},
            "bootstrap_resamples": cfg.bootstrap, "seed": cfg.seed, "cluster": "player"}
    return out


def _drift_inputs(cfg: BacktestConfig, window_results, pops, selections) -> list[dict[str, Any]]:
    out = []
    a_mae = {w["index"]: w["metrics"]["A"].get("mae") for w in window_results}
    for w in window_results:
        i = w["index"]
        if w["role"] != "evaluation":
            continue
        previous = [a_mae[j] for j in a_mae if j < i and a_mae[j] is not None]
        baseline = sum(previous) / len(previous) if previous else None
        by_player: dict[str, list[float]] = defaultdict(list)
        for entry in pops[i]:
            by_player[entry.player_id].extend(actual - entry.a_value for _, actual in entry.rows)
        keys = sorted(by_player)
        rng = random.Random(f"{cfg.seed}:drift:W{i}")
        ratios, biases = [], []
        for _ in range(cfg.bootstrap if keys else 0):
            errs: list[float] = []
            for _k in keys:
                errs.extend(by_player[keys[rng.randrange(len(keys))]])
            if errs and baseline:
                ratios.append((sum(abs(e) for e in errs) / len(errs)) / baseline)
                biases.append(sum(errs) / len(errs))
        metrics = w["metrics"]["A"]
        out.append({"window": i, "n": metrics.get("n", 0), "mae": metrics.get("mae"), "bias": metrics.get("bias"),
            "baseline_mae": baseline, "baseline_windows": [j for j in a_mae if j < i],
            "ratio": metrics["mae"] / baseline if baseline and metrics.get("mae") is not None else None,
            "ratio_ci": [_q(ratios, 0.025), _q(ratios, 0.975)] if ratios else None,
            "bias_ci": [_q(biases, 0.025), _q(biases, 0.975)] if biases else None})
    return out


# ---------------------------------------------------------------- reuse by decisions / snapshots

def model_value(ds: Dataset, sel: dict, model: str, player_id: str, cutoff: date) -> float | None:
    """A player's per-game prediction at the cutoff with the parameters selected for that window (E: base only)."""
    if model == "A":
        return m.model_a(ds, player_id, cutoff).value
    hist = m.history(ds, player_id, cutoff)
    prior = ds.prior.get(player_id)
    key = sel["E_base_key"] if model == "E" else sel[model]
    prior_fpg = prior.fpg if prior is not None else None
    if key[0] == "B":
        return m.model_b(hist, cutoff, key[1])
    if key[0] == "C":
        return m.model_c(hist, cutoff, key[1], key[2], prior_fpg)
    prior_mpg = prior.mpg if prior is not None and prior.fpg is not None else None
    prior_fpm = prior.fp_per_minute if prior is not None else None
    return m.model_d(hist, cutoff, key[1], key[2], key[3], key[4], prior_mpg, prior_fpm)[0]


def game_prediction(model: str, base: float | None, factor: float, sel: dict) -> float | None:
    if base is None:
        return None
    return m.matchup_adjust(base, factor, sel["E_s"]) if model == "E" else base
