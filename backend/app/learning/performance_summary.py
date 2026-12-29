"""V2.3.2 Phase O — MODEL PERFORMANCE summary for the existing /matchup page.

Builds ONE checksummed JSON summary from already-produced offline artifacts (backtest, per-prediction replay file,
drift, champion/challenger verdict, counterfactual decisions/transactions, extract check). It never recomputes a
model, never reads a database and never calls a provider. The read-only API endpoint serves the file verbatim after
:func:`validate_summary` succeeds.

Evidence rules (owner prompt section 18; 04a minimum sample):
* every metric carries one label from :data:`EVIDENCE_LABELS`;
* an accuracy value is shown only with at least :data:`MIN_PLAYER_GAMES` evaluated player-games, otherwise the
  label is INSUFFICIENT EVIDENCE and the value is null;
* live frozen predictions do not exist yet -> LIVE FROZEN PREDICTION, value null, NONE RECORDED;
* lineup decision quality and add/drop outcome quality are OUTCOME NOT VERIFIABLE (no historical decisions are
  persisted); counterfactual numbers are kept apart under ``counterfactual`` and labelled COUNTERFACTUAL.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime, timedelta
from typing import Any, Iterable

SCHEMA_VERSION = "v232-model-performance-2"
SUMMARY_FILE = "model-performance.json"
MAX_SUMMARY_BYTES = 1024 * 1024
MIN_PLAYER_GAMES = 300
EVIDENCE_LABELS = ("HISTORICAL BACKTEST", "LIVE FROZEN PREDICTION", "UNVALIDATED ESTIMATE", "INSUFFICIENT EVIDENCE")
INSUFFICIENT = "INSUFFICIENT EVIDENCE"
BACKTEST = "HISTORICAL BACKTEST"
NOT_VERIFIABLE = "OUTCOME NOT VERIFIABLE"
MATCHUP_STATUS = "MATCHUP MODEL NOT VALIDATED"
PROMOTION_STATUS = "No automatic promotion; owner review required"
PERIODS = (("LAST 7 DAYS", 7), ("LAST 14 DAYS", 14), ("LAST 30 DAYS", 30), ("SEASON TO DATE", None))
METRIC_KEYS = ("predictions_evaluated", "game_level_mae", "recent_bias", "minutes_accuracy",
    "matchup_adjustment_effect", "lineup_decision_quality", "add_drop_outcome_quality")
COUNT_METRICS = frozenset({"predictions_evaluated"})
COUNTERFACTUAL_LABEL = "COUNTERFACTUAL — current roster held constant; not a historical decision outcome"
AS_OF_PREFIX = "Historical backtest as of latest evaluated game "
DRIFT_STATUSES = ("HEALTHY", "WATCH", "DEGRADED", "INSUFFICIENT DATA", INSUFFICIENT)
COMPLETENESS_BASES = ("derived", "02-data-readiness.md")


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()


def checksum(doc: dict[str, Any]) -> str:
    return hashlib.sha256(canonical({k: v for k, v in doc.items() if k != "sha256"})).hexdigest()


def summary_bytes(doc: dict[str, Any]) -> bytes:
    return json.dumps(doc, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False).encode() + b"\n"


def _insufficient(**extra: Any) -> dict[str, Any]:
    return {"label": INSUFFICIENT, "value": None, **extra}


def _mean(values: list[float]) -> float:
    return math.fsum(values) / len(values)


def _instant(text: Any, what: str) -> datetime:
    """Parse an ISO-8601 timestamp WITH a UTC offset; anything else is a contract error."""
    if not isinstance(text, str):
        raise ValueError(f"{what} must be an ISO-8601 timestamp")
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{what} {text!r} is not an ISO-8601 timestamp") from None
    if value.tzinfo is None:
        raise ValueError(f"{what} {text!r} has no UTC offset")
    return value


def _check_created_after_data(created_at: Any, data_as_of: Any) -> None:
    created = _instant(created_at, "created_at")
    if data_as_of in (None, "unknown"):
        return
    if created < _instant(data_as_of, "data_as_of"):
        raise ValueError(f"summary created_at {created_at} is earlier than its data_as_of {data_as_of}")


def window_span(windows: list[int]) -> str:
    """'W4–W8' for a contiguous run, 'W3' for one window, 'W1, W3' otherwise, '' for none."""
    ws = sorted(windows)
    if not ws:
        return ""
    if len(ws) == 1:
        return f"W{ws[0]}"
    if ws == list(range(ws[0], ws[-1] + 1)):
        return f"W{ws[0]}–W{ws[-1]}"
    return ", ".join(f"W{w}" for w in ws)


def _period_bounds(latest: date, first: date, days: int | None) -> tuple[date, date]:
    return (first if days is None else max(first, latest - timedelta(days=days - 1))), latest


def _accuracy(rows: list[dict[str, Any]], kind: str) -> dict[str, Any]:
    n = len(rows)
    if n < MIN_PLAYER_GAMES:
        return _insufficient(n=n, note=f"fewer than {MIN_PLAYER_GAMES} evaluated player-games")
    errors = [float(r["actual"]) - float(r["prediction"]) for r in rows]
    value = _mean([abs(e) for e in errors]) if kind == "mae" else _mean(errors)
    return {"label": BACKTEST, "value": value, "n": n, "unit": "FP"}


def _matchup_effect(pairs: list[tuple[float, float, float]], excluded: int, bases: set[str]) -> dict[str, Any]:
    n = len(pairs)
    names = sorted(bases)
    base_text = "/".join(names) if names else "none recorded"
    extra = {"status": MATCHUP_STATUS, "base_models": names,
        "base": f"{base_text} (the recorded base model E adjusts, same window parameters)",
        "windows": "evaluation windows only", "excluded_without_base": excluded}
    if n < MIN_PLAYER_GAMES:
        return _insufficient(n=n, note=f"fewer than {MIN_PLAYER_GAMES} paired evaluation player-games", **extra)
    mae_e = _mean([abs(actual - e) for actual, e, _ in pairs])
    mae_base = _mean([abs(actual - b) for actual, _, b in pairs])
    return {"label": BACKTEST, "value": mae_e - mae_base, "n": n, "unit": "FP", "mae_e": mae_e,
        "mae_base": mae_base, **extra}


def _transaction_totals(transactions: dict[str, Any] | None) -> dict[str, Any] | None:
    if not transactions:
        return None
    totals: dict[str, float] = {}
    windows = 0
    for window in transactions.get("windows", []):
        windows += 1
        for model, block in (window.get("models") or {}).items():
            gain = ((block or {}).get("recommendation") or {}).get("counterfactual_realized_gain_vs_hold")
            if isinstance(gain, (int, float)):
                totals[model] = totals.get(model, 0.0) + float(gain)
    return {"label": COUNTERFACTUAL_LABEL, "team_key": transactions.get("team_key"), "windows": windows,
        "realized_gain_vs_hold_by_model": totals, "pool_note": transactions.get("pool_note"),
        "historical_outcome": (transactions.get("historical_outcome") or {}).get("status", NOT_VERIFIABLE)}


def _lineup_counterfactual(decisions: dict[str, Any] | None, common: dict[str, Any] | None) -> dict[str, Any] | None:
    if not decisions:
        return None
    models = decisions.get("models") or []
    challenger = models[1] if len(models) > 1 else None
    out = {"label": COUNTERFACTUAL_LABEL, "challenger": challenger, "team_weeks": decisions.get("team_weeks"),
        "windows": decisions.get("windows"),
        "realized_fp": {m: (decisions.get("totals") or {}).get(m, {}).get("realized_fp") for m in models},
        "usable_starts": {m: (decisions.get("totals") or {}).get(m, {}).get("usable_starts") for m in models},
        "challenger_minus_a_realized_fp": decisions.get("challenger_minus_a_realized_fp"),
        "historical_outcome": (decisions.get("historical_outcome") or {}).get("status", NOT_VERIFIABLE)}
    if common:
        out["common_coverage_challenger_minus_a_realized_fp"] = common.get("challenger_minus_a_realized_fp")
        out["common_coverage_note"] = common.get("coverage")
    return out


def _derived_status(ok: bool | None) -> str:
    return "UNAVAILABLE" if ok is None else ("READY" if ok else "PARTIAL")


def _data_completeness(extract: dict[str, Any], backtest: dict[str, Any]) -> list[dict[str, str]]:
    """Statuses derived from the extract check / backtest where the evidence exists ("basis": "derived"); the
    three items that no extract can show are attributed to 02-data-readiness.md."""
    rows, missing = extract.get("rows"), extract.get("fp_missing")
    games, with_logs = extract.get("final_counting_games"), extract.get("games_with_logs")
    players = extract.get("players")
    prior = (((backtest.get("models") or {}).get("A") or {}).get("segments") or {}).get("prior_available") or {}
    with_prior = (prior.get("yes") or {}).get("n")
    without_prior = (prior.get("no") or {}).get("n")
    if isinstance(with_prior, int) and isinstance(without_prior, int):
        prior_row = {"status": _derived_status(without_prior == 0), "detail": f"{with_prior} of "
            f"{with_prior + without_prior} evaluated Model A player-games had a 2025-26 prior (backtest segments)"}
    else:
        prior_row = {"status": "UNAVAILABLE", "detail": "prior coverage not reported by the backtest"}
    return [
        {"item": "Game-level FP", "basis": "derived",
            "status": _derived_status(None if not isinstance(missing, int) else missing == 0),
            "detail": f"{rows} player-game rows; FP not computable for {missing}"},
        {"item": "Final counting games with box scores", "basis": "derived",
            "status": _derived_status(None if not isinstance(games, int) else games == with_logs),
            "detail": f"{with_logs} of {games} Final counting games have player logs"},
        {"item": "Player identities", "basis": "derived",
            "status": _derived_status(None if not isinstance(players, int) else players > 0),
            "detail": f"{players} players in the extract"},
        {"item": "Prior season (2025-26 regular season)", "basis": "derived", **prior_row},
        {"item": "Saved lineups / rosters by date, waiver pools, transactions", "status": "UNAVAILABLE",
            "basis": "02-data-readiness.md", "detail": "not persisted historically; decision outcomes are not "
            "verifiable (from 02-data-readiness.md)"},
        {"item": "Injury / availability history", "status": "UNAVAILABLE", "basis": "02-data-readiness.md",
            "detail": "not persisted historically (from 02-data-readiness.md)"},
        {"item": "Live frozen predictions", "status": "UNAVAILABLE", "basis": "02-data-readiness.md",
            "detail": "none recorded yet (from 02-data-readiness.md)"},
    ]


FORMULAS = {
    "model_a": "Model A = Waiver Center player_value (production code): (sum of current-season FP + 2 x 2025-26 "
        "FP/G) / (games + 2), evaluated on logs strictly before each weekly cutoff",
    "game_level_mae": "mean of |actual FP - predicted FP| over evaluated player-games (Model A)",
    "recent_bias": "mean of (actual FP - predicted FP); positive = the model under-predicted",
    "predictions_evaluated": "Model A player-game predictions whose game date falls in the period (Final games, "
        "player appeared)",
    "matchup_adjustment_effect": "MAE(Model E) - MAE(the base model recorded for E in each window) on the same "
        "player-games in evaluation windows only; negative = E had lower error. Not a validated matchup model.",
    "periods": "relative to the latest evaluated game date (historical backtest, not today); each period states its "
        "backtest window span. SEASON TO DATE = all backtest windows, including the tuning windows; the "
        "pre-registered champion comparison pools the evaluation windows only",
    "minimum_sample": f"accuracy values require at least {MIN_PLAYER_GAMES} player-games (04a), otherwise "
        "INSUFFICIENT EVIDENCE",
}


def build_summary(*, backtest: dict[str, Any], predictions: Iterable[dict[str, Any]], drift: dict[str, Any],
        verdict: dict[str, Any], decisions: dict[str, Any] | None, transactions: dict[str, Any] | None,
        extract_check: dict[str, Any], created_at: str, decisions_common: dict[str, Any] | None = None,
        sources: dict[str, Any] | None = None) -> dict[str, Any]:
    from app.learning.models import MODEL_A_VERSION

    _check_created_after_data(created_at, extract_check.get("data_as_of"))
    rows = list(predictions)
    a_rows = [r for r in rows if r.get("model") == "A"]
    if not a_rows:
        raise ValueError("no Model A predictions in the replay file")
    windows = {int(w["index"]): w for w in backtest.get("windows", [])}
    evaluation = {int(i) for i in (backtest.get("config") or {}).get("evaluation_windows", [])}
    by_key = {(r["model"], int(r["window"]), str(r["player_id"]), str(r["game_id"])): r for r in rows}
    latest = max(date.fromisoformat(r["game_date"]) for r in a_rows)
    first = min(date.fromisoformat(r["game_date"]) for r in a_rows)

    periods = []
    for name, days in PERIODS:
        start, end = _period_bounds(latest, first, days)
        inside = [r for r in a_rows if start <= date.fromisoformat(r["game_date"]) <= end]
        pairs, excluded, bases = [], 0, set()
        for r in rows:
            if r.get("model") != "E" or int(r["window"]) not in evaluation:
                continue
            if not start <= date.fromisoformat(r["game_date"]) <= end:
                continue
            window = windows.get(int(r["window"]), {})
            selected = (window.get("selected") or {})
            spec = selected.get("E") or {}
            base_name = spec.get("base")
            base = by_key.get((base_name, int(r["window"]), str(r["player_id"]), str(r["game_id"])))
            # the persisted base-model prediction must use exactly the parameters E was built on
            if base is None or selected.get(base_name) != spec.get("base_parameters"):
                excluded += 1
                continue
            pairs.append((float(r["actual"]), float(r["prediction"]), float(base["prediction"])))
            bases.add(str(base_name))
        metrics = {
            "predictions_evaluated": {"label": BACKTEST, "value": len(inside), "n": len(inside), "kind": "count"},
            "game_level_mae": _accuracy(inside, "mae"),
            "recent_bias": _accuracy(inside, "bias"),
            "minutes_accuracy": _insufficient(note="Model D minutes component is not persisted or evaluated as a "
                "minutes prediction in the V2.3.2 backtest"),
            "matchup_adjustment_effect": _matchup_effect(pairs, excluded, bases),
            "lineup_decision_quality": _insufficient(status=NOT_VERIFIABLE, note="historical saved lineups by date "
                "are not persisted; see the COUNTERFACTUAL details"),
            "add_drop_outcome_quality": _insufficient(status=NOT_VERIFIABLE, note="historical waiver pools and "
                "owner transactions are not persisted; see the COUNTERFACTUAL details"),
        }
        used = sorted({int(r["window"]) for r in inside})
        tuning = sorted(set(used) - evaluation)
        periods.append({"period": name, "start": start.isoformat(), "end": end.isoformat(), "windows": used,
            "window_span": window_span(used), "includes_tuning_windows": bool(tuning),
            "tuning_window_span": window_span(tuning), "metrics": metrics})

    overall = verdict.get("overall") or {}
    report = drift.get("report") or []
    last_drift = report[-1] if report else {}
    doc: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "kind": "MODEL PERFORMANCE",
        "created_at": created_at,
        "evidence_labels": list(EVIDENCE_LABELS),
        "min_player_games": MIN_PLAYER_GAMES,
        "latest_evaluated_game_date": latest.isoformat(),
        "as_of_label": AS_OF_PREFIX + latest.isoformat(),
        "evaluation_window_span": window_span(sorted(evaluation)),
        "first_evaluated_game_date": first.isoformat(),
        "active_model": {"name": overall.get("champion", "A"), "version": MODEL_A_VERSION,
            "description": "Waiver Center weekly production value (season blend with 2025-26 prior)",
            "label": BACKTEST},
        "last_evaluation": {"latest_game_date": latest.isoformat(), "data_as_of": extract_check.get("data_as_of"),
            "summary_created_at": created_at, "backtest_input_version": backtest.get("input_version")},
        "current_challenger": {"challenger": overall.get("challenger"), "verdict": overall.get("verdict"),
            "matchup_model": verdict.get("matchup_model", MATCHUP_STATUS),
            "challengers": [{"model": c.get("model"), "status": c.get("status")}
                for c in overall.get("challengers", [])]},
        "promotion_status": PROMOTION_STATUS,
        "drift": {"label": BACKTEST, "status": last_drift.get("status", INSUFFICIENT),
            "window": last_drift.get("window"), "rule": drift.get("rule")},
        "live_frozen_predictions": {"label": "LIVE FROZEN PREDICTION", "value": None, "status": "NONE RECORDED",
            "note": "no genuine forecast has been frozen before tipoff and matched to a result yet"},
        "periods": periods,
        "counterfactual": {"lineup": _lineup_counterfactual(decisions, decisions_common),
            "add_drop": _transaction_totals(transactions)},
        "data_completeness": _data_completeness(extract_check, backtest),
        "formulas": FORMULAS,
        "validation": {"leakage_audit_passed": (backtest.get("leakage_audit") or {}).get("passed"),
            "bootstrap": (backtest.get("config") or {}).get("bootstrap"),
            "seed": (backtest.get("config") or {}).get("seed"),
            "tuning_windows": (backtest.get("config") or {}).get("tuning_windows"),
            "evaluation_windows": sorted(evaluation),
            "dataset": backtest.get("dataset")},
        "sources": sources or {},
    }
    doc["sha256"] = checksum(doc)
    validate_summary(doc)
    return doc


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_summary(doc: Any) -> None:
    """Raise ValueError (only ValueError) unless ``doc`` is an intact summary that never shows an unsupported number."""
    try:
        _validate_summary(doc)
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001 - malformed shapes must be a contract error, never a crash
        raise ValueError(f"malformed summary ({type(exc).__name__})") from None


def _require_dict(where: str, value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{where} must be an object")
    return value


def _validate_summary(doc: Any) -> None:
    if not isinstance(doc, dict):
        raise ValueError("summary is not a JSON object")
    if doc.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported summary schema version")
    if not isinstance(doc.get("sha256"), str) or checksum(doc) != doc["sha256"]:
        raise ValueError("summary checksum mismatch")
    if doc.get("min_player_games") != MIN_PLAYER_GAMES:
        raise ValueError("minimum sample size differs from the pre-registered 300 player-games")
    last = _require_dict("last_evaluation", doc.get("last_evaluation"))
    _check_created_after_data(doc.get("created_at"), last.get("data_as_of"))
    latest = doc.get("latest_evaluated_game_date")
    if not isinstance(latest, str) or doc.get("as_of_label") != AS_OF_PREFIX + latest:
        raise ValueError("as_of_label must state the latest evaluated game date of the historical backtest")
    periods = doc.get("periods")
    if not isinstance(periods, list) or not all(isinstance(p, dict) for p in periods) \
            or [p.get("period") for p in periods] != [name for name, _ in PERIODS]:
        raise ValueError("periods must be LAST 7 / LAST 14 / LAST 30 DAYS / SEASON TO DATE")
    for period in periods:
        name = period["period"]
        windows = period.get("windows")
        if not isinstance(windows, list) or not all(isinstance(w, int) and not isinstance(w, bool) for w in windows):
            raise ValueError(f"{name}: windows must be a list of window numbers")
        if period.get("window_span") != window_span(windows):
            raise ValueError(f"{name}: window_span does not match its windows")
        if not isinstance(period.get("includes_tuning_windows"), bool):
            raise ValueError(f"{name}: includes_tuning_windows must be stated")
        metrics = _require_dict(f"{name}.metrics", period.get("metrics"))
        if set(metrics) != set(METRIC_KEYS):
            raise ValueError(f"{name}: unexpected metric set")
        for key, item in metrics.items():
            _validate_item(f"{name}.{key}", item, count=key in COUNT_METRICS)
            if key in ("lineup_decision_quality", "add_drop_outcome_quality") and item.get("value") is not None:
                raise ValueError(f"{key}: historical decision outcomes are not verifiable")
            if key == "minutes_accuracy" and item.get("value") is not None:
                raise ValueError("minutes accuracy was not evaluated")
            if key == "matchup_adjustment_effect" and item.get("status") != MATCHUP_STATUS:
                raise ValueError("matchup adjustment effect must say MATCHUP MODEL NOT VALIDATED")
    live = doc.get("live_frozen_predictions") or {}
    _validate_item("live_frozen_predictions", live, count=False)
    if live.get("value") is not None:
        raise ValueError("no live frozen prediction has been evaluated")
    if doc.get("promotion_status") != PROMOTION_STATUS:
        raise ValueError("promotion status must state owner review")
    drift = _require_dict("drift", doc.get("drift"))
    if drift.get("label") not in (BACKTEST, INSUFFICIENT) or drift.get("status") not in DRIFT_STATUSES:
        raise ValueError("drift must be a HISTORICAL BACKTEST status from 04a")
    counterfactual = _require_dict("counterfactual", doc.get("counterfactual") or {})
    for key in ("lineup", "add_drop"):
        block = counterfactual.get(key)
        if block is None:
            continue
        block = _require_dict(f"counterfactual.{key}", block)
        if block.get("label") != COUNTERFACTUAL_LABEL:
            raise ValueError(f"counterfactual.{key} must carry the COUNTERFACTUAL label")
        if block.get("historical_outcome") != NOT_VERIFIABLE:
            raise ValueError(f"counterfactual.{key}: historical outcome must be OUTCOME NOT VERIFIABLE")
    completeness = doc.get("data_completeness")
    if not isinstance(completeness, list):
        raise ValueError("data_completeness must be a list")
    for row in completeness:
        row = _require_dict("data_completeness row", row)
        if row.get("basis") not in COMPLETENESS_BASES:
            raise ValueError("every data completeness status must be derived or attributed to 02")


def _validate_item(where: str, item: Any, *, count: bool) -> None:
    if not isinstance(item, dict):
        raise ValueError(f"{where}: metric is not an object")
    label, value = item.get("label"), item.get("value")
    if label not in EVIDENCE_LABELS:
        raise ValueError(f"{where}: unknown evidence label {label!r}")
    if value is None:
        return
    if label == INSUFFICIENT:
        raise ValueError(f"{where}: a number is not allowed under INSUFFICIENT EVIDENCE")
    if not _number(value):
        raise ValueError(f"{where}: value must be a finite number or null")
    if not count and not (_number(item.get("n")) and item["n"] >= MIN_PLAYER_GAMES):
        raise ValueError(f"{where}: a value needs at least {MIN_PLAYER_GAMES} player-games")
