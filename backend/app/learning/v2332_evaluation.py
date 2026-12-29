"""V2.3.3.2 Phases D-J - first genuine prediction evaluation (owner prompt sections 9-15).

Wraps the V2.3.3.1 workflow (`genuine_evaluation.evaluate`: store-label guard, pregame pre-checks, outcomes.observe,
own-team result timing) with the V2.3.3.2 gates, in this order:

  1. league identity: only the approved league (dataset.LEAGUE_KEY) is evaluated; a record carrying a league key must
     carry the same one;
  2. store integrity: genuine-labelled stores are re-verified against the registry (V2.3.3.1 `_guard_label`); duplicate
     prediction ids or the same model/player/game twice refuse the whole evaluation;
  3. pregame pre-checks (V2.3.3.1, unchanged): leakage, late/invalid predictions, unconfirmed membership;
  4. player identity: exactly one Yahoo identity row for the NBA player id, else EXCLUDED (UNRESOLVED PLAYER IDENTITY);
  5. result completeness (v2332_completeness): only RESULT COMPLETE games are scored or give a DNP; an unverified game
     keeps its rows PENDING with the RESULT COMPLETENESS UNVERIFIED reason (missing is never zero, a missing log is
     never a DNP); postponed / cancelled / non-counting games are EXCLUDED with that state;
  6. team membership at result time: a log on a different team than the captured team is EXCLUDED (UNKNOWN TEAM
     MEMBERSHIP); Fix Round 1 (DQ L1 / Guardian G-L2): a DNP additionally needs exactly one result-time NBA player
     directory row (players_nba, imported after the tipoff and no later than the observation) on the captured team -
     NULL, a different team, no row or no directory is EXCLUDED (UNKNOWN TEAM MEMBERSHIP); and (DQ M1) a DNP needs
     the own side's minutes to reconcile EXACTLY - any non-zero deviation is DNP UNVERIFIED (PENDING, not scored);
  7. actual Yahoo FP recomputed from the raw components with the league's own scoring fields (no second formula: the
     fields come from league_settings via dataset.scoring_fields_from_settings).

Metrics, paired champion/challenger comparison (identical rows only, player-cluster bootstrap with the pre-registered
error-intelligence bootstrap), champion protection (the unchanged 04a `champion.evaluate`), the pattern re-test (the
unchanged V2.3.3 framework: minimum sample, BH-FDR, bootstrap, seed stability) and per-error diagnostic records are
labels only: nothing here changes a model, a weight, a recommendation or the champion. Read-only and offline.
"""

from __future__ import annotations

import math
import statistics
from typing import Any, Iterable, Mapping, Sequence

from app.learning import capture as cap
from app.learning import champion as champ
from app.learning import dataset as ds
from app.learning import error_intelligence as ei
from app.learning import genuine_evaluation as ge
from app.learning import store_selection as sel
from app.learning import v2332_completeness as comp

EVALUATION_VERSION = "v2332-genuine-evaluation-2"
SYNTHETIC_LABEL = sel.SYNTHETIC_TEST
GENUINE_LABEL = sel.GENUINE_PREGAME
HISTORICAL_LABEL = "HISTORICAL BACKTEST"
SHADOW_LABEL = "SHADOW PREDICTION"
CHAMPION = ge.CHAMPION

EX_COMPLETENESS = comp.UNVERIFIED                      # "RESULT COMPLETENESS UNVERIFIED"
EX_IDENTITY = "UNRESOLVED PLAYER IDENTITY"
EX_MEMBERSHIP = ge.EX_MEMBERSHIP
EX_NO_GAME = "GAME NOT IN THE PERSISTED SCHEDULE"
INSUFFICIENT_GENUINE = "INSUFFICIENT GENUINE EVIDENCE"
DNP_UNVERIFIED = "DNP UNVERIFIED"
PROMOTION_NOT_JUSTIFIED = "PROMOTION NOT JUSTIFIED"
CRITERIA_SOURCE = "app.learning.champion.evaluate (04a, unchanged)"
PAIRED_SEED = 20261229

# HISTORICAL BACKTEST reference (V2.3.2 03b-baseline-replay.md / 04-projection-models.md: Model A pooled W4-W8,
# 4,428 replay player-games). Shown only under the HISTORICAL BACKTEST label.
HISTORICAL_CHAMPION_MAE = 7.4432
HISTORICAL_SOURCE = "qa-work/v232-predictive-learning/04-projection-models.md (Model A pooled W4-W8, n=4428)"


class ScoringInputError(ValueError):
    """A Yahoo scoring component is missing, negative, non-finite or not a number."""


class UnequalSampleError(ValueError):
    """Champion and challenger rows are not the identical eligible sample."""


class WrongLeagueError(ValueError):
    """The evaluation was asked for a league other than the approved one."""


class EvaluationIntegrityError(ValueError):
    """Duplicate predictions or another store-level integrity failure; the whole evaluation is refused."""


# ---------------------------------------------------------------- Phase E: Yahoo FP from raw components

def actual_fp_from_components(payload: Mapping[str, Any], fields: Mapping[str, float]) -> tuple[float, dict[str, Any]]:
    """Yahoo FP = sum(league weight x raw component) over every component with a non-zero league weight."""
    if not isinstance(payload, Mapping):
        raise ScoringInputError("stats payload missing")
    try:
        required = comp.required_components(fields)
    except ValueError as exc:
        raise ScoringInputError(str(exc)) from exc
    components: dict[str, Any] = {}
    total = 0.0
    for key in required:
        if key not in payload:
            raise ScoringInputError(f"{key} missing (missing is never zero)")
        value = payload[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) \
                or value < 0:
            raise ScoringInputError(f"{key} invalid: {value!r}")
        if float(value) != int(value):
            # Fix Round 1 (QA-F3): Yahoo scoring components are counting stats - a fractional count is corrupt input.
            raise ScoringInputError(f"{key} invalid: {value!r} is not a whole number")
        components[key] = value
        total += float(fields[key]) * float(value)
    return total, components


# ---------------------------------------------------------------- Phase F: metrics

def metrics(rows: Sequence[Mapping[str, Any]], *, recorded: int, excluded: int, pending: int) -> dict[str, Any]:
    scored = [float(r["error"]) for r in rows if r.get("error") is not None]
    n = len(scored)
    out: dict[str, Any] = {"n": n, "recorded": recorded, "pending": pending, "excluded": excluded,
        "mae": None, "rmse": None, "bias": None, "median_abs_error": None,
        "coverage": (n / recorded) if recorded else 0.0, "exclusion_rate": (excluded / recorded) if recorded else 0.0,
        "participation_accuracy": {"state": ge.UNAVAILABLE,
            "reason": "no model forecasts participation (predictions are conditional on appearing)"}}
    if n:
        out["mae"] = sum(abs(e) for e in scored) / n
        out["rmse"] = math.sqrt(sum(e * e for e in scored) / n)
        out["bias"] = sum(scored) / n
        out["median_abs_error"] = statistics.median(abs(e) for e in scored)
    base = ge.metrics(rows)
    out["minutes_error"] = base["minutes_error"]
    out["calibration"] = base["calibration"]
    return out


# ---------------------------------------------------------------- Phase D: evaluation

def _directory_membership(player: str, team: Any, directory: Sequence[Mapping[str, Any]] | None, *,
        tipoff: Any, observed_at: str) -> str | None:
    """None when the result-time NBA player directory proves membership of the captured team, else the reason."""
    if directory is None:
        return "no result-time NBA player directory (players_nba) supplied"
    rows = [d for d in directory if str(d.get("nba_player_id")) == str(player)]
    if len(rows) != 1:
        return f"{len(rows)} players_nba rows for the player (exactly one required)"
    row = rows[0]
    if row.get("team_id") is None:
        return "players_nba team is NULL at result time"
    if str(row["team_id"]) != str(team):
        return f"players_nba team {row['team_id']} differs from the captured team {team}"
    stamp, tip, seen = (ge._instant(str(v)) if v else None for v in (row.get("imported_at"), tipoff, observed_at))
    if stamp is None or tip is None or seen is None:
        return "players_nba imported_at (or the tipoff) is missing: result-time membership unverified"
    if stamp <= tip:
        return f"players_nba imported {row['imported_at']} at or before the tipoff (pregame membership only)"
    if stamp > seen:
        return f"players_nba imported {row['imported_at']} after the observation instant"
    return None


def _check_league(league_key: Any, records: Sequence[Mapping[str, Any]]) -> None:
    if league_key != ds.LEAGUE_KEY:
        raise WrongLeagueError(f"league {league_key!r} is not the approved league {ds.LEAGUE_KEY}")
    for record in records:
        if "league_key" in record and record["league_key"] != league_key:
            raise WrongLeagueError(f"prediction {record.get('prediction_id')} is for league {record['league_key']!r}")


def _check_integrity(records: Sequence[Mapping[str, Any]]) -> None:
    ids: set[str] = set()
    keys: set[tuple[str, str, str]] = set()
    for record in records:
        pid = str(record.get("prediction_id"))
        if pid in ids:
            raise EvaluationIntegrityError(f"duplicate prediction id {pid}")
        ids.add(pid)
        key = (str(record.get("model_id")), str(record.get("player_id")), str(record.get("nba_game_id")))
        if key in keys:
            raise EvaluationIntegrityError(f"duplicate prediction for model/player/game {key}")
        keys.add(key)


def _identity_ok(player: str, identities: Iterable[Mapping[str, Any]]) -> bool:
    return sum(1 for i in identities if str(i.get("nba_player_id")) == player) == 1


def evaluate(selected: Any, games: list[dict[str, Any]], logs: list[dict[str, Any]], fields: dict[str, float], *,
        observed_at: str, result_input_version: str, league_key: Any, identities: Iterable[Mapping[str, Any]],
        previous: Iterable[Mapping[str, Any]] | None = None,
        directory: Iterable[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """`directory`: result-time players_nba rows (nba_player_id, team_id, imported_at). None fails closed: no DNP."""
    records = list(getattr(selected, "records", None) or [])
    directory_rows = list(directory) if directory is not None else None
    _check_league(league_key, records)
    _check_integrity(records)
    identities = list(identities)
    base = ge.evaluate(selected, games, logs, fields, observed_at=observed_at,
        result_input_version=result_input_version, previous=previous)
    label = base["label"]
    games_state = comp.assess_games(games, logs, fields, observed_at=observed_at)
    logs_by_key: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for row in logs:
        logs_by_key.setdefault((str(row.get("game_id")), str(row.get("nba_player_id"))), []).append(row)
    rows: list[dict[str, Any]] = []
    for record, row, obs in zip(records, base["rows"], base["observations"]):
        out = dict(row)
        game = games_state.get(out["game_id"])
        out.update({"evidence_cutoff": record.get("evidence_cutoff"), "result_input_version": result_input_version,
            "opponent_id": record.get("opponent_id"), "home": record.get("home"),
            "payload_sha256": obs.get("payload_sha256"),
            "original_prediction_sha256": obs.get("original_prediction_sha256"),
            "completeness": game["state"] if game else None,
            "completeness_reasons": list(game["reasons"]) if game else [EX_NO_GAME],
            "result_sha256": game["result_sha256"] if game else None,
            "raw_components": None, "participation_evidence": None,
            "rest_days": ge.rest_days(games, record.get("team_id"), str(game["game_date"]))
                if game and game.get("game_date") not in (None, "None") else None,
            "recent_delta": None})
        precheck = ge._precheck(record)
        if precheck is not None:
            out.update(bucket=ge.EXCLUDED, reason=precheck)
        elif not _identity_ok(out["player_id"], identities):
            out.update(bucket=ge.EXCLUDED, reason=EX_IDENTITY)
        elif game is None:
            out.update(bucket=ge.PENDING, reason=EX_NO_GAME)
        elif game["state"] in (comp.POSTPONED, comp.CANCELLED, comp.NOT_COUNTING):
            out.update(bucket=ge.EXCLUDED, reason=game["state"])
        elif game["state"] == comp.NOT_FINAL:
            out.update(bucket=ge.PENDING, reason=comp.NOT_FINAL)
        elif game["state"] != comp.COMPLETE:
            out.update(bucket=ge.PENDING, reason=f"{EX_COMPLETENESS}: " + "; ".join(game["reasons"]))
        else:
            mine = logs_by_key.get((out["game_id"], out["player_id"]), [])
            if mine and str(mine[0].get("team_id")) != str(record.get("team_id")):
                out.update(bucket=ge.EXCLUDED, reason=EX_MEMBERSHIP)
            elif out["bucket"] == ge.EVALUATED:
                try:
                    actual, components = actual_fp_from_components(mine[0].get("stats_payload") or {}, fields)
                except ScoringInputError as exc:
                    out.update(bucket=ge.PENDING, reason=f"{EX_COMPLETENESS}: {exc}")
                else:
                    if abs(actual - float(out["actual_fp"])) > 1e-9:
                        raise EvaluationIntegrityError(f"scoring mismatch for {out['prediction_id']}: "
                            f"{actual} vs results tracker {out['actual_fp']}")
                    predicted = float(out["predicted_fp"])
                    error = actual - predicted
                    out.update(actual_fp=actual, raw_components=components, error=error, abs_error=abs(error),
                        squared_error=error * error,
                        participation_evidence="appeared: player's own log in a complete, reconciled box score")
            elif out["bucket"] == ge.PARTICIPATION:
                side = (game.get("sides") or {}).get(str(record.get("team_id"))) or {}
                membership = _directory_membership(out["player_id"], record.get("team_id"), directory_rows,
                    tipoff=out.get("scheduled_tipoff"), observed_at=observed_at)
                if membership is not None:
                    out.update(bucket=ge.EXCLUDED, reason=f"{EX_MEMBERSHIP}: {membership}")
                elif side.get("minutes_deviation") != 0:
                    out.update(bucket=ge.PENDING, reason=f"{DNP_UNVERIFIED}: own side minutes deviate by "
                        f"{side.get('minutes_deviation')} from {side.get('expected_minutes')} - a short appearance "
                        "may be missing, so non-participation is not proven")
                else:
                    out["participation_evidence"] = ("did not play: no log in the own team's complete box score "
                        "(team points and minutes reconciled exactly with the source) and the result-time NBA "
                        "player directory places him on the captured team")
        if out["bucket"] != ge.EVALUATED:
            for name in ("actual_fp", "error", "abs_error", "squared_error", "previous_actual_fp", "actual_minutes"):
                out[name] = None
            out["raw_components"] = None
        rows.append(out)
    return _assemble(label, selected, rows, games_state, observed_at=observed_at,
        result_input_version=result_input_version, league_key=league_key)


_BUCKET_KEY = {ge.EVALUATED: "evaluated", ge.PARTICIPATION: "participation_only", ge.PENDING: "pending",
    ge.EXCLUDED: "excluded"}


def _counts(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counts = {"recorded": len(rows), "evaluated": 0, "participation_only": 0, "pending": 0, "excluded": 0}
    for row in rows:
        counts[_BUCKET_KEY[row["bucket"]]] += 1
    return counts


def _reasons(rows: Sequence[Mapping[str, Any]], bucket: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for row in rows:
        if row["bucket"] == bucket and row.get("reason"):
            reason = str(row["reason"]).split(":")[0]
            out[reason] = out.get(reason, 0) + 1
    return dict(sorted(out.items()))


def _assemble(label: str, selected: Any, rows: list[dict[str, Any]], games_state: Mapping[str, Any], *,
        observed_at: str, result_input_version: str, league_key: str) -> dict[str, Any]:
    by_model: dict[str, Any] = {}
    for model in sorted({r["model_id"] for r in rows}):
        mine = [r for r in rows if r["model_id"] == model]
        c = _counts(mine)
        by_model[model] = {"counts": c, "metrics": metrics([r for r in mine if r["bucket"] == ge.EVALUATED],
            recorded=c["recorded"], excluded=c["excluded"], pending=c["pending"]),
            "exclusion_reasons": _reasons(mine, ge.EXCLUDED), "pending_reasons": _reasons(mine, ge.PENDING)}
    comparisons = []
    for model in sorted(m for m in by_model if m != CHAMPION):
        a = {(r["player_id"], r["game_id"]): r for r in rows if r["model_id"] == CHAMPION and r["bucket"] == ge.EVALUATED}
        b = {(r["player_id"], r["game_id"]): r for r in rows if r["model_id"] == model and r["bucket"] == ge.EVALUATED}
        keys = sorted(set(a) & set(b))
        result = paired_compare([a[k] for k in keys], [b[k] for k in keys], challenger=model, seed=PAIRED_SEED)
        result["challenger_id"] = model
        comparisons.append(result)
    genuine_store = label == sel.GENUINE_PREGAME
    genuine = [r for r in rows if r["model_id"] == CHAMPION and r["classification"] == cap.GENUINE_PREGAME] \
        if genuine_store else []
    g = _counts(genuine)
    evaluated_dates = sorted({str((games_state.get(r["game_id"]) or {}).get("game_date")) for r in genuine
        if r["bucket"] == ge.EVALUATED})
    shadow_label = SHADOW_LABEL if genuine_store else SYNTHETIC_LABEL
    champion_metrics = by_model.get(CHAMPION, {}).get("metrics")
    return {"evaluation_version": EVALUATION_VERSION, "completeness_policy": comp.POLICY_VERSION,
        "base_policy": ge.POLICY_VERSION, "label": label,
        "evidence_label": GENUINE_LABEL if genuine_store else SYNTHETIC_LABEL,
        "store": dict(getattr(selected, "provenance", {}) or {}), "league_key": league_key,
        "observed_at": observed_at, "result_input_version": result_input_version,
        "headline": ge.headline(label=label, genuine_evaluated=g["evaluated"], genuine_pending=g["pending"]),
        "genuine_recorded": g["recorded"], "genuine_evaluated": g["evaluated"], "genuine_pending": g["pending"],
        "genuine_excluded": g["excluded"], "genuine_participation_only": g["participation_only"],
        "last_evaluated_game_date": evaluated_dates[-1] if evaluated_dates else None,
        "champion": CHAMPION, "promotion": ge.NO_PROMOTION, "counts": _counts(rows), "by_model": by_model,
        "comparisons": comparisons,
        "sections": {
            "historical_backtest": historical_reference(),
            "genuine_pregame_evaluation": {"label": GENUINE_LABEL if genuine_store else SYNTHETIC_LABEL,
                "counts": g if genuine_store else _counts([r for r in rows if r["model_id"] == CHAMPION]),
                "metrics": champion_metrics},
            "shadow_model_comparison": {"label": shadow_label, "comparisons": comparisons,
                "counts": _counts([r for r in rows if r["model_id"] != CHAMPION])}},
        "games": {gid: {k: v for k, v in state.items() if k != "sides"} for gid, state in sorted(games_state.items())},
        "result_versions": {gid: state["result_sha256"] for gid, state in sorted(games_state.items())},
        "rows": rows}


# ---------------------------------------------------------------- Phase G: paired comparison

def _pair_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return (str(row["player_id"]), str(row["game_id"]))


def _side_metrics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    if not n:
        return {"mae": None, "rmse": None, "bias": None, "coverage80": None}
    errors = [float(r["error"]) for r in rows]
    intervals = [r for r in rows if r.get("interval80")]
    coverage = (sum(1 for r in intervals if r["interval80"][0] <= r["error"] <= r["interval80"][1]) / len(intervals)
        if intervals else None)
    return {"mae": sum(abs(e) for e in errors) / n, "rmse": math.sqrt(sum(e * e for e in errors) / n),
        "bias": sum(errors) / n, "coverage80": coverage}


def paired_compare(a_rows: Sequence[Mapping[str, Any]], b_rows: Sequence[Mapping[str, Any]], *, challenger: str,
        seed: int = PAIRED_SEED) -> dict[str, Any]:
    """Champion vs challenger on the identical eligible rows (same player, game, actual result, evidence cutoff and
    result version). Paired difference = challenger |error| - champion |error| (negative = challenger better)."""
    a = {_pair_key(r): r for r in a_rows}
    b = {_pair_key(r): r for r in b_rows}
    if len(a) != len(a_rows) or len(b) != len(b_rows):
        raise UnequalSampleError("duplicate player/game rows in a paired sample")
    if set(a) != set(b):
        raise UnequalSampleError(f"unequal samples: {len(set(a) - set(b))} champion-only, "
            f"{len(set(b) - set(a))} challenger-only rows")
    for key in a:
        for field in ("actual_fp", "evidence_cutoff", "result_input_version"):
            if a[key].get(field) != b[key].get(field):
                raise UnequalSampleError(f"{key}: {field} differs between champion and challenger")
    keys = sorted(a)
    n = len(keys)
    players = sorted({k[0] for k in keys})
    out: dict[str, Any] = {"challenger": challenger, "challenger_id": challenger, "n_identical_rows": n,
        "players": len(players), "champion": _side_metrics([a[k] for k in keys]),
        "challenger_metrics": None, "paired_abs_error_difference": None, "paired_difference_ci95": None,
        "method": "player-cluster bootstrap of the mean paired |error| difference (error-intelligence bootstrap, "
            f"{ei.BOOTSTRAP} resamples, 95% interval)", "bootstrap": ei.BOOTSTRAP, "seed": f"{seed}:{challenger}",
        "promotion": ge.NO_PROMOTION, "minimum": {"rows": ge.MIN_COMPARISON_ROWS, "players": ge.MIN_COMPARISON_PLAYERS}}
    out["challenger"] = _side_metrics([b[k] for k in keys])
    out["challenger_metrics"] = out["challenger"]
    if n:
        diffs = {k: abs(float(b[k]["error"])) - abs(float(a[k]["error"])) for k in keys}
        out["paired_abs_error_difference"] = sum(diffs.values()) / n
        clusters: dict[str, list[float]] = {}
        for (player, _), d in diffs.items():
            c = clusters.setdefault(player, [0.0, 0, 0.0, 0])
            c[0] += d
            c[1] += 1
        mean_ci, _ = ei._cluster_ci([tuple(clusters[p]) for p in players], out["seed"], False)
        out["paired_difference_ci95"] = mean_ci
    if n < ge.MIN_COMPARISON_ROWS or len(players) < ge.MIN_COMPARISON_PLAYERS:
        out.update(status=ge.INSUFFICIENT_EVIDENCE, verdict=ge.KEEP_CHAMPION,
            reason=f"{n} identical evaluated rows from {len(players)} players; pre-declared minimum "
                f"{ge.MIN_COMPARISON_ROWS} rows from {ge.MIN_COMPARISON_PLAYERS} players")
    else:
        better = out["paired_difference_ci95"][1] < 0
        out.update(status=ge.AVAILABLE, verdict=ge.PROMOTION_PENDING if better else ge.KEEP_CHAMPION,
            reason="challenger |error| lower on identical rows (interval below 0); promotion still needs the 04a "
                "rules and an explicit owner action" if better else "champion not beaten on identical rows")
    return out


# ---------------------------------------------------------------- Phase J: champion protection

def champion_protection(comparisons: Sequence[Mapping[str, Any]], *,
        decision_validation: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Runs the unchanged 04a `champion.evaluate` over each genuine paired comparison. Criteria that only a full
    historical backtest can establish (windows, pairwise ordering, coverage by window, performance, reproducibility)
    are not supplied by a genuine batch and therefore fail - a genuine batch alone can never promote."""
    evaluations = []
    for c in comparisons:
        champion_mae = (c.get("champion") or {}).get("mae")
        challenger_mae = (c.get("challenger") or {}).get("mae")
        summary = {"model": c.get("challenger_id"), "pooled_mae": challenger_mae, "pooled_mae_a": champion_mae,
            "delta_mae": c.get("paired_abs_error_difference"), "delta_mae_ci95": c.get("paired_difference_ci95"),
            "window_mae": {}, "window_mae_a": {}, "delta_pairwise_ci95": None,
            "bias": (c.get("challenger") or {}).get("bias"), "coverage_pooled": (c.get("challenger") or {}).get(
                "coverage80"), "coverage_by_window": {}, "n": c.get("n_identical_rows"), "players": c.get("players")}
        result = champ.evaluate(summary, leakage_passed=True, performance={}, reproducible=False,
            decision_validation=dict(decision_validation or {}))
        result["comparison_status"] = c.get("status")
        evaluations.append(result)
    overall = champ.overall_verdict(evaluations)
    pending = overall["verdict"] == champ.PENDING or overall["verdict"] == champ.ELIGIBLE
    return {"criteria_source": CRITERIA_SOURCE, "champion": CHAMPION, "champion_changed": False,
        "verdict": "KEEP CHAMPION", "promotion": ge.PROMOTION_PENDING if pending else PROMOTION_NOT_JUSTIFIED,
        "overall_04a": overall, "evaluations": evaluations,
        "note": "no automatic promotion: any change of champion is an explicit owner action after decision validation"}


# ---------------------------------------------------------------- Phase H: pattern re-test

def pattern_retest(rows: Sequence[Mapping[str, Any]], seed: int = ge.PATTERN_SEED) -> dict[str, Any]:
    """Model A's four historical associations re-tested on genuine evaluated rows with the unchanged framework:
    minimum sample, player-cluster bootstrap, BH-FDR (q = ei.FDR_Q) across the testable patterns, seed stability."""
    base = ge.pattern_persistence(rows, seed=seed)
    testable = []
    for entry in base["patterns"]:
        entry["p_value"] = None
        entry["fdr_survives"] = False
        if entry["label"] == ge.INSUFFICIENT_EVIDENCE:
            entry["label"] = INSUFFICIENT_GENUINE
            continue
        pattern = next(p for p in ge.PATTERNS if p["id"] == entry["id"])
        value_of = ei.DIMENSIONS[pattern["dimension"]][0]
        clusters: dict[str, list[float]] = {}
        for r in rows:
            if r.get("error") is None:
                continue
            value = value_of(r)
            c = clusters.setdefault(str(r["player_id"]), [0.0, 0, 0.0, 0])
            if value is not None and str(value) == pattern["value"]:
                c[0] += r["error"]
                c[1] += 1
            else:
                c[2] += r["error"]
                c[3] += 1
        _, deltas = ei._bootstrap([tuple(clusters[k]) for k in sorted(clusters)], f"{seed}:{entry['id']}", True)
        entry["p_value"] = ei._p_value(deltas)
        testable.append(entry)
    survives = ei.benjamini_hochberg([e["p_value"] if e["p_value"] is not None else 1.0 for e in testable], ei.FDR_Q) \
        if testable else []
    for entry, ok in zip(testable, survives):
        entry["fdr_survives"] = bool(ok)
        if entry["label"] == ge.SUPPORTED_PATTERN and not ok:
            entry["label"] = ge.UNVERIFIED_HYPOTHESIS
            entry["reason"] = "did not survive the Benjamini-Hochberg false discovery rate control"
    return {"policy_version": EVALUATION_VERSION, "framework": base["rule"], "seed": seed, "fdr_q": ei.FDR_Q,
        "min_rows": ei.MIN_ROWS, "min_players": ei.MIN_PLAYERS, "bootstrap": ei.BOOTSTRAP,
        "stability_seeds": ei.STABILITY_SEEDS, "patterns": base["patterns"], "corrective_weights_applied": False,
        "evaluated_rows": sum(1 for r in rows if r.get("error") is not None)}


# ---------------------------------------------------------------- Phase I: per-error diagnostic records

def diagnostic_records(out: Mapping[str, Any], records: Sequence[Mapping[str, Any]], *,
        games: Sequence[Mapping[str, Any]] | None = None, patterns: Mapping[str, Any] | None = None
        ) -> list[dict[str, Any]]:
    """One diagnostic record per EVALUATED row. A single error never yields a SUPPORTED factor: SUPPORTED needs a
    genuine pattern that survived the re-test (label PATTERN PERSISTS OUT OF SAMPLE) on a genuine evaluation."""
    by_id = {r["prediction_id"]: r for r in records}
    genuine = out.get("label") == sel.GENUINE_PREGAME
    persisted = {p["id"] for p in (patterns or {}).get("patterns", []) if p.get("label") == ge.SUPPORTED_PATTERN} \
        if genuine else set()
    result = []
    for row in out["rows"]:
        if row["bucket"] != ge.EVALUATED:
            continue
        record = by_id[row["prediction_id"]]
        rest = row.get("rest_days")
        rest_text = None if rest is None else ("back-to-back" if rest <= 0 else f"{rest} rest day(s)")
        explanations = []
        if rest_text == "back-to-back":
            cls = ei.SUPPORTED if "A-rest-back-to-back" in persisted and row["model_id"] == CHAMPION \
                else ei.UNVERIFIED_HYPOTHESIS
            explanations.append({"factor": "rest", "class": cls, "text": "back-to-back game: Model A has a historical "
                "under-prediction association on back-to-backs (HISTORICAL BACKTEST); not yet confirmed on genuine "
                "rows" if cls != ei.SUPPORTED else "back-to-back pattern persisted out of sample on genuine rows"})
        opponent = str(row.get("opponent_id"))
        for pid in ("A-opponent-1610612749", "A-opponent-1610612738"):
            if pid.endswith(opponent):
                cls = ei.SUPPORTED if pid in persisted and row["model_id"] == CHAMPION else ei.UNVERIFIED_HYPOTHESIS
                explanations.append({"factor": "opponent", "class": cls, "text": f"opponent {opponent}: historical "
                    "association only" if cls != ei.SUPPORTED else f"opponent {opponent} pattern persisted"})
        explanations.append({"factor": "minutes", "class": ei.INSUFFICIENT, "text": "no minutes forecast recorded "
            "(expected_minutes is null); the minutes contribution cannot be separated"})
        explanations.append({"factor": "single game", "class": ei.INSUFFICIENT, "text": "one game cannot establish "
            "a cause; repetition under the pre-registered rules is required"})
        freshness = record.get("source_freshness") or record.get("source_import_timestamps")
        result.append({"prediction_id": row["prediction_id"], "player_id": row["player_id"],
            "nba_game_id": row["game_id"], "model_id": row["model_id"], "model_version": record.get("model_version"),
            "model_artifact_version": record.get("model_artifact_version"),
            "prediction_created_at": record.get("prediction_created_at"),
            "actual_result_imported_at": row.get("result_source_imported_at"),
            "predicted_fp": row["predicted_fp"], "actual_fp": row["actual_fp"], "signed_error": row["error"],
            "absolute_error": row["abs_error"],
            "minutes_evidence": {"expected_minutes": record.get("expected_minutes"),
                "actual_minutes": row.get("actual_minutes"),
                "state": ge.UNAVAILABLE if record.get("expected_minutes") is None else ge.AVAILABLE},
            "participation_evidence": row.get("participation_evidence"),
            "recent_form": {"state": ge.UNAVAILABLE, "reason": "recent-form delta not recorded on the capture record"},
            "rest_context": {"rest_days": rest, "text": rest_text,
                "state": ge.UNAVAILABLE if rest is None else ge.AVAILABLE},
            "opponent": {"opponent_id": row.get("opponent_id"), "home": row.get("home")},
            "source_freshness": freshness, "data_completeness": row.get("completeness"),
            "known_limitations": ["predictions are conditional on appearing; participation is not forecast",
                "no minutes forecast", "explanations are associations, never proven causes"],
            "explanations": explanations, "label": out.get("evidence_label")})
    return result


def historical_reference() -> dict[str, Any]:
    return {"label": HISTORICAL_LABEL, "champion": CHAMPION, "champion_mae": HISTORICAL_CHAMPION_MAE,
        "source": HISTORICAL_SOURCE,
        "note": "Model A replay W4-W8 - historical backtest, not genuine pregame accuracy"}


__all__ = ["EVALUATION_VERSION", "SYNTHETIC_LABEL", "GENUINE_LABEL", "HISTORICAL_LABEL", "SHADOW_LABEL",
    "EX_COMPLETENESS", "EX_IDENTITY", "EX_MEMBERSHIP", "DNP_UNVERIFIED", "EX_NO_GAME", "INSUFFICIENT_GENUINE",
    "PROMOTION_NOT_JUSTIFIED", "CRITERIA_SOURCE", "ScoringInputError", "UnequalSampleError", "WrongLeagueError",
    "EvaluationIntegrityError", "actual_fp_from_components", "metrics", "evaluate", "paired_compare",
    "champion_protection", "pattern_retest", "diagnostic_records", "historical_reference"]
