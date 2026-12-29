"""V2.3.3.1 Phases D-H - genuine evaluation workflow over an explicitly selected prediction store.

Pipeline (owner prompt sections 9-13):
  selected store (store_selection.select_store: verified, approved, provenance recorded)
  -> per-record pre-checks: counting regular-season game (002), valid pregame record (no future-data leakage,
     confirmed team membership)
  -> outcomes.observe (V2.3.3; wraps the V2.3.2 results tracker): only Final games give an outcome; DNP, POSTPONED,
     CANCELLED, MISSING RESULT, UNKNOWN TEAM MEMBERSHIP, LATE STAT CORRECTION; nothing before tipoff
  -> result-timing check: a result row imported before the scheduled tipoff cannot be the outcome
  -> buckets EVALUATED / PARTICIPATION ONLY (DNP) / PENDING / EXCLUDED (with the reason)
  -> metrics per model (MAE, RMSE, bias; minutes error and 80% interval calibration only when supported)
  -> champion vs challenger only on identical evaluated rows; no promotion, ever.

Frozen predictions are never modified (rows carry the prediction value as stored). A store whose label is GENUINE
PREGAME must be the approved registry store with the registered checksum - anything else is refused. Pattern
persistence re-tests Model A's four historical SUPPORTED patterns out of sample with the V2.3.3 Fix Round 1 rules
(minimum sample, player-cluster bootstrap, 20-seed stability); it never creates a corrective weight.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any, Iterable, Mapping, Sequence

from app.learning import capture as cap
from app.learning import error_intelligence as ei
from app.learning import outcomes as oc
from app.learning import store_selection as sel

POLICY_VERSION = "v2331-genuine-evaluation-1"
CHAMPION = "A"
NO_PROMOTION = "NONE - promotion is an explicit owner action"
PROMOTION_PENDING = "PROMOTION PENDING DECISION VALIDATION"
KEEP_CHAMPION = "KEEP CHAMPION"

EVALUATED = "EVALUATED"
PARTICIPATION = "PARTICIPATION ONLY"
PENDING = "PENDING"
EXCLUDED = "EXCLUDED"

EX_LEAKAGE = "FUTURE DATA LEAKAGE"
EX_RESULT_BEFORE_TIPOFF = "RESULT IMPORTED BEFORE TIPOFF"
EX_NOT_COUNTING = "NOT A COUNTING REGULAR-SEASON GAME"
EX_INVALID = "LATE OR INVALID PREDICTION"
EX_MEMBERSHIP = oc.UNKNOWN_TEAM            # "UNKNOWN TEAM MEMBERSHIP"
# V2.3.3.2 Fix Round 1 (Guardian G-L2 / DQ L1): a DNP whose recorded team has no box-score logs in the game is a
# team-membership question (e.g. a trade), not a result-timing one.
EX_NO_OWN_TEAM_LOGS = f"{EX_MEMBERSHIP}: no box-score logs for the recorded team in this game (team change?)"

UNAVAILABLE = "UNAVAILABLE"
AVAILABLE = "AVAILABLE"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT EVIDENCE"

# Pre-declared minimums (not tuned): calibration/minutes need 30 rows; a champion/challenger comparison needs the
# error-intelligence minimum of 100 identical rows from 20 players.
MIN_CALIBRATION_ROWS = 30
MIN_COMPARISON_ROWS = ei.MIN_ROWS
MIN_COMPARISON_PLAYERS = ei.MIN_PLAYERS
NOMINAL_COVERAGE = 0.8

ZERO_GENUINE = "0 GENUINE PREDICTIONS EVALUATED"
REFRESH_REQUIRED = "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED"

# Model A's four SUPPORTED CONTRIBUTING FACTOR segments (V2.3.3 Fix Round 1, runs/error-intelligence-2,
# error-intelligence.json sha256 4075d308...839db; HISTORICAL BACKTEST W4-W8).
PATTERNS: tuple[dict[str, Any], ...] = (
    {"id": "A-rest-back-to-back", "dimension": "rest", "value": "back-to-back", "historical_bias": 1.678968,
        "historical_n": 644},
    {"id": "A-recent-hot", "dimension": "recent_performance", "value": "hot (recent 4+ above season)",
        "historical_bias": 1.703614, "historical_n": 752},
    {"id": "A-opponent-1610612749", "dimension": "opponent", "value": "1610612749", "historical_bias": 2.933174,
        "historical_n": 155},
    {"id": "A-opponent-1610612738", "dimension": "opponent", "value": "1610612738", "historical_bias": -2.161326,
        "historical_n": 149},
)
SUPPORTED_PATTERN = "PATTERN PERSISTS OUT OF SAMPLE"
NO_PATTERN = "NO PATTERN"
UNVERIFIED_HYPOTHESIS = ei.UNVERIFIED_HYPOTHESIS
PATTERN_SEED = 20261229


def _instant(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def headline(*, label: str, genuine_evaluated: int, genuine_pending: int) -> str:
    if label != sel.GENUINE_PREGAME:
        return f"{label} - not genuine evidence - {ZERO_GENUINE}"
    if genuine_evaluated <= 0:
        return f"{REFRESH_REQUIRED} - {ZERO_GENUINE}"
    return f"{genuine_evaluated} GENUINE PREDICTIONS EVALUATED; {genuine_pending} PENDING"


def _guard_label(selected: Any) -> str:
    label = getattr(selected, "evidence_label", None)
    provenance = getattr(selected, "provenance", None) or {}
    if label == sel.GENUINE_PREGAME:
        entry = sel.REGISTRY.get(provenance.get("store_id"))
        if entry is None or not entry.approved or entry.evidence_label != sel.GENUINE_PREGAME \
                or provenance.get("sha256") != entry.sha256 or provenance.get("count") != entry.count:
            raise sel.StoreSelectionError("only the approved registry store with its registered checksum can be "
                "evaluated as genuine")
        sel.verify_records(getattr(selected, "records", None), entry)   # QA-L3: re-verify count + chain + head
        return label
    if label != sel.SYNTHETIC_TEST:
        raise sel.StoreSelectionError(f"unknown evidence label {label!r}")
    return label


def _precheck(record: Mapping[str, Any]) -> str | None:
    """Exclusion reason known before looking at any result, or None."""
    if not str(record.get("nba_game_id", "")).startswith("002"):
        return EX_NOT_COUNTING
    cutoff = _instant(record.get("evidence_cutoff"))
    created = _instant(record.get("prediction_created_at"))
    stamps = [_instant(v) for v in (record.get("source_import_timestamps") or {}).values()]
    if cutoff is None or created is None or any(s is None or s > cutoff or s > created for s in stamps):
        return EX_LEAKAGE
    if record.get("schema_version") not in cap.LEGACY_SCHEMA_VERSIONS and \
            (record.get("team_membership") or {}).get("status") != cap.MEMBERSHIP_CONFIRMED:
        return EX_MEMBERSHIP
    try:
        derived = cap.classify_existing(record)
    except Exception:  # noqa: BLE001 - any malformed record is invalid, never evaluated
        return EX_INVALID
    if derived != record.get("classification") or derived not in (cap.GENUINE_PREGAME, cap.SHADOW_PREDICTION):
        return EX_INVALID
    return None


def _interval(record: Mapping[str, Any]) -> list[float] | None:
    interval = (record.get("uncertainty") or {}).get("interval80_residual")
    if isinstance(interval, list) and len(interval) == 2 and all(isinstance(v, (int, float)) and math.isfinite(v)
            for v in interval) and interval[0] <= interval[1]:
        return [float(interval[0]), float(interval[1])]
    return None


def metrics(rows: Sequence[Mapping[str, Any]], participation: Mapping[str, int] | None = None) -> dict[str, Any]:
    """Conditional-production metrics over EVALUATED rows (error = actual - predicted)."""
    scored = [r for r in rows if r.get("error") is not None]
    n = len(scored)
    out: dict[str, Any] = {"n": n, "mae": None, "rmse": None, "bias": None}
    if n:
        out["mae"] = sum(abs(r["error"]) for r in scored) / n
        out["rmse"] = math.sqrt(sum(r["error"] ** 2 for r in scored) / n)
        out["bias"] = sum(r["error"] for r in scored) / n
    minutes = [r for r in scored if r.get("expected_minutes") is not None and r.get("actual_minutes") is not None]
    if not minutes:
        out["minutes_error"] = {"state": UNAVAILABLE, "n": 0, "mae": None,
            "reason": "the model records no minutes forecast (expected_minutes is null) or no actual minutes"}
    elif len(minutes) < MIN_CALIBRATION_ROWS:
        out["minutes_error"] = {"state": INSUFFICIENT_EVIDENCE, "n": len(minutes), "mae": None,
            "reason": f"fewer than {MIN_CALIBRATION_ROWS} rows"}
    else:
        out["minutes_error"] = {"state": AVAILABLE, "n": len(minutes),
            "mae": sum(abs(r["actual_minutes"] - r["expected_minutes"]) for r in minutes) / len(minutes)}
    intervals = [r for r in scored if r.get("interval80")]
    if n < MIN_CALIBRATION_ROWS:
        out["calibration"] = {"state": INSUFFICIENT_EVIDENCE, "n": len(intervals), "coverage": None,
            "nominal": NOMINAL_COVERAGE, "reason": f"fewer than {MIN_CALIBRATION_ROWS} evaluated rows"}
    elif len(intervals) < MIN_CALIBRATION_ROWS:
        out["calibration"] = {"state": UNAVAILABLE, "n": len(intervals), "coverage": None,
            "nominal": NOMINAL_COVERAGE, "reason": "no recorded 80% residual interval on enough rows"}
    else:
        inside = sum(1 for r in intervals if r["interval80"][0] <= r["error"] <= r["interval80"][1])
        out["calibration"] = {"state": AVAILABLE, "n": len(intervals), "coverage": inside / len(intervals),
            "nominal": NOMINAL_COVERAGE}
    p = dict(participation or {})
    out["participation"] = {"state": UNAVAILABLE, "appeared": int(p.get("appeared", 0)),
        "did_not_play": int(p.get("did_not_play", 0)),
        "reason": "no model forecasts participation (predictions are conditional on appearing); counts only"}
    return out


def _compare(rows: list[dict[str, Any]], challenger: str) -> dict[str, Any]:
    champ = {(r["player_id"], r["game_id"]): r for r in rows if r["model_id"] == CHAMPION and r["bucket"] == EVALUATED}
    other = {(r["player_id"], r["game_id"]): r for r in rows if r["model_id"] == challenger and r["bucket"] == EVALUATED}
    keys = sorted(set(champ) & set(other))
    n = len(keys)
    players = len({k[0] for k in keys})
    out: dict[str, Any] = {"challenger": challenger, "n_identical_rows": n, "players": players,
        "champion_mae": None, "challenger_mae": None, "mae_difference": None, "promotion": NO_PROMOTION}
    if n:
        out["champion_mae"] = sum(abs(champ[k]["error"]) for k in keys) / n
        out["challenger_mae"] = sum(abs(other[k]["error"]) for k in keys) / n
        out["mae_difference"] = out["challenger_mae"] - out["champion_mae"]
    if n < MIN_COMPARISON_ROWS or players < MIN_COMPARISON_PLAYERS:
        out["status"] = INSUFFICIENT_EVIDENCE
        out["verdict"] = KEEP_CHAMPION
        out["reason"] = (f"{n} identical evaluated rows from {players} players; pre-declared minimum "
            f"{MIN_COMPARISON_ROWS} rows from {MIN_COMPARISON_PLAYERS} players")
    else:
        out["status"] = AVAILABLE
        better = out["mae_difference"] < 0
        out["verdict"] = PROMOTION_PENDING if better else KEEP_CHAMPION
        out["reason"] = ("challenger MAE lower on identical rows; promotion still requires decision validation and "
            "the 04a rules - never automatic" if better else "champion MAE not beaten on identical rows")
    return out


def evaluate(selected: Any, games: list[dict[str, Any]], logs: list[dict[str, Any]], fields: dict[str, float], *,
        observed_at: str, result_input_version: str, previous: Iterable[Mapping[str, Any]] | None = None
        ) -> dict[str, Any]:
    label = _guard_label(selected)
    if _instant(observed_at) is None:
        raise ValueError("observed_at must be a timezone-aware instant")
    records = list(selected.records)
    observations = oc.observe(records, games, logs, fields, observed_at=observed_at, previous=previous,
        input_version=result_input_version)
    # V2.3.3.2 (QA-N1): DNP timing is judged on the player's OWN team's logs (game id + team id), never on the
    # opponent's later import.
    logs_import: dict[tuple[str, str], list[datetime]] = {}
    for row in logs:
        stamp = _instant(str(row.get("imported_at"))) if row.get("imported_at") else None
        if stamp is not None:
            logs_import.setdefault((str(row["game_id"]), str(row.get("team_id"))), []).append(stamp)
    rows: list[dict[str, Any]] = []
    for record, obs in zip(records, observations):
        status = obs["status"]
        reason = _precheck(record)
        tipoff = _instant(record.get("scheduled_tipoff"))
        if reason is None:
            if status == oc.PENDING:
                bucket = PENDING
            elif status in (oc.OBSERVED, oc.LATE_STAT_CORRECTION, oc.DNP):
                source = _instant(obs.get("result_source_imported_at") or "")
                team_stamps = logs_import.get((str(record["nba_game_id"]), str(record.get("team_id"))), []) \
                    if status == oc.DNP else []
                if status == oc.DNP:
                    source = max(team_stamps) if team_stamps else None
                if status == oc.DNP and not team_stamps:
                    bucket, reason = EXCLUDED, EX_NO_OWN_TEAM_LOGS
                elif tipoff is None or source is None or source <= tipoff:
                    bucket, reason = EXCLUDED, EX_RESULT_BEFORE_TIPOFF
                elif status == oc.DNP:
                    bucket = PARTICIPATION
                elif obs.get("error") is None:
                    bucket, reason = EXCLUDED, oc.MISSING_RESULT
                else:
                    bucket = EVALUATED
            else:
                bucket, reason = EXCLUDED, status
        else:
            bucket = EXCLUDED
        evaluated = bucket == EVALUATED
        rows.append({"prediction_id": record["prediction_id"], "model_id": str(record["model_id"]),
            "classification": record.get("classification"), "player_id": str(record["player_id"]),
            "game_id": str(record["nba_game_id"]), "scheduled_tipoff": record.get("scheduled_tipoff"),
            "bucket": bucket, "status": status, "reason": reason,
            "predicted_fp": record.get("expected_fantasy_points"),
            "actual_fp": obs["actual_fp"] if evaluated else None,
            "previous_actual_fp": obs["previous_actual_fp"] if evaluated else None,
            "error": obs["error"] if evaluated else None, "abs_error": obs["abs_error"] if evaluated else None,
            "squared_error": obs["squared_error"] if evaluated else None,
            "actual_minutes": obs["actual_minutes"] if evaluated else None,
            "expected_minutes": record.get("expected_minutes"), "interval80": _interval(record),
            "participation": obs["participation"] if bucket in (EVALUATED, PARTICIPATION) else None,
            "result_source_imported_at": obs.get("result_source_imported_at")})
    counts = {"recorded": len(rows), "evaluated": 0, "participation_only": 0, "pending": 0, "excluded": 0}
    key = {EVALUATED: "evaluated", PARTICIPATION: "participation_only", PENDING: "pending", EXCLUDED: "excluded"}
    for row in rows:
        counts[key[row["bucket"]]] += 1
    by_model: dict[str, Any] = {}
    for model in sorted({r["model_id"] for r in rows}):
        mine = [r for r in rows if r["model_id"] == model]
        reasons: dict[str, int] = {}
        for r in mine:
            if r["bucket"] == EXCLUDED:
                reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
        model_counts = {name: sum(1 for r in mine if key[r["bucket"]] == name) for name in key.values()}
        by_model[model] = {"counts": {"recorded": len(mine), **model_counts},
            "metrics": metrics([r for r in mine if r["bucket"] == EVALUATED],
                participation={"appeared": sum(1 for r in mine if r["participation"] == oc.APPEARED),
                    "did_not_play": sum(1 for r in mine if r["participation"] == oc.DID_NOT_PLAY)}),
            "exclusion_reasons": dict(sorted(reasons.items()))}
    genuine = [r for r in rows if r["model_id"] == CHAMPION and r["classification"] == cap.GENUINE_PREGAME]
    genuine_evaluated = sum(1 for r in genuine if r["bucket"] == EVALUATED) if label == sel.GENUINE_PREGAME else 0
    genuine_pending = sum(1 for r in genuine if r["bucket"] == PENDING)
    comparisons = [_compare(rows, m) for m in sorted(by_model) if m != CHAMPION]
    return {"policy_version": POLICY_VERSION, "label": label, "store": dict(getattr(selected, "provenance", {})),
        "observed_at": observed_at, "result_input_version": result_input_version,
        "headline": headline(label=label, genuine_evaluated=genuine_evaluated, genuine_pending=genuine_pending),
        "genuine_recorded": len(genuine) if label == sel.GENUINE_PREGAME else 0,
        "genuine_evaluated": genuine_evaluated,
        "genuine_pending": genuine_pending if label == sel.GENUINE_PREGAME else 0,
        "genuine_excluded": sum(1 for r in genuine if r["bucket"] == EXCLUDED) if label == sel.GENUINE_PREGAME else 0,
        "genuine_participation_only": sum(1 for r in genuine if r["bucket"] == PARTICIPATION)
            if label == sel.GENUINE_PREGAME else 0,
        "champion": CHAMPION, "promotion": NO_PROMOTION, "counts": counts, "by_model": by_model,
        "comparisons": comparisons, "rows": rows, "observations": observations}


def rest_days(games: Iterable[Mapping[str, Any]], team: Any, on: str) -> int | None:
    """Days of rest before `on` for `team` from the schedule (0 = back-to-back); None when no earlier game."""
    day = date.fromisoformat(str(on)[:10])
    earlier = [date.fromisoformat(str(g["game_date"])[:10]) for g in games
        if team in (g.get("home_team_id"), g.get("away_team_id")) and str(g["game_date"])[:10] < day.isoformat()]
    if not earlier:
        return None
    return (day - max(earlier)).days - 1


def pattern_persistence(rows: Sequence[Mapping[str, Any]], seed: int = PATTERN_SEED,
        patterns: Sequence[Mapping[str, Any]] = PATTERNS) -> dict[str, Any]:
    """Out-of-sample re-test of historical patterns on evaluated rows (fields: player_id, error and the segment
    inputs rest_days / recent_delta / opponent_id). Labels only - corrective weights are never produced."""
    out = []
    for pattern in patterns:
        value_of = ei.DIMENSIONS[pattern["dimension"]][0]
        seg, rest = [], []
        for r in rows:
            if r.get("error") is None:
                continue
            value = value_of(r)
            (seg if value is not None and str(value) == pattern["value"] else rest).append(r)
        n = len(seg)
        players = len({r["player_id"] for r in seg})
        entry: dict[str, Any] = {"id": pattern["id"], "dimension": pattern["dimension"], "value": pattern["value"],
            "historical_bias": pattern.get("historical_bias"), "n": n, "players": players, "bias": None,
            "bias_ci": None, "delta_ci": None, "stable_seeds": None}
        if n < ei.MIN_ROWS or players < ei.MIN_PLAYERS or len(rest) < ei.MIN_ROWS:
            entry["label"] = INSUFFICIENT_EVIDENCE
            entry["reason"] = (f"{n} evaluated rows from {players} players in the segment ({len(rest)} outside); "
                f"pre-declared minimum {ei.MIN_ROWS} rows from {ei.MIN_PLAYERS} players")
            out.append(entry)
            continue
        bias = sum(r["error"] for r in seg) / n
        clusters: dict[str, list[float]] = {}
        for r in seg:
            c = clusters.setdefault(str(r["player_id"]), [0.0, 0, 0.0, 0])
            c[0] += r["error"]
            c[1] += 1
        for r in rest:
            c = clusters.setdefault(str(r["player_id"]), [0.0, 0, 0.0, 0])
            c[2] += r["error"]
            c[3] += 1
        ordered = [tuple(clusters[k]) for k in sorted(clusters)]
        seed_text = f"{seed}:{pattern['id']}"
        mean_ci, delta_ci = ei._cluster_ci(ordered, seed_text, True)
        entry.update({"bias": bias, "bias_ci": mean_ci, "delta_ci": delta_ci})
        if not ei._supports(mean_ci, delta_ci, bias):
            entry["label"], entry["reason"] = NO_PATTERN, "segment error interval includes 0 or does not differ from the rest"
        elif bias * float(pattern.get("historical_bias") or 0.0) <= 0:
            entry["label"] = UNVERIFIED_HYPOTHESIS
            entry["reason"] = "a segment error exists but in the opposite direction to the historical pattern"
        else:
            stable = ei._stable_seed_count(ordered, seed_text, bias)
            entry["stable_seeds"] = stable
            if stable >= math.ceil(ei.STABILITY_MIN_SHARE * ei.STABILITY_SEEDS):
                entry["label"], entry["reason"] = SUPPORTED_PATTERN, "same direction, intervals exclude 0, stable seeds"
            else:
                entry["label"], entry["reason"] = UNVERIFIED_HYPOTHESIS, "not stable across the pre-declared seeds"
        out.append(entry)
    return {"policy_version": POLICY_VERSION, "seed": seed, "patterns": out, "corrective_weights_applied": False,
        "rule": "V2.3.3 Fix Round 1 rule: >= 100 rows from >= 20 players, player-cluster bootstrap (2000), 95% "
            "intervals of the segment mean and of segment-minus-rest exclude 0, >= 18 of 20 seeds stable; same "
            "direction as the historical pattern. No weight is changed by any result."}
