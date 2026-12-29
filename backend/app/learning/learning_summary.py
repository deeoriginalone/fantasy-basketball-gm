"""V2.3.3 Phase M - the compact learning summary behind MODEL PERFORMANCE (owner prompt section 19).

Built offline from verified artefacts and served read-only by a fixed-path GET route. Every item carries one of five
labels. Genuine pregame predictions whose outcomes are pending are "recorded, pending" - never "evaluated". Decision
learning is not verifiable while no decision outcomes exist. The validator rejects fabricated or inconsistent claims,
and the checksum detects tampering.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping, Sequence

SUMMARY_FILE = "learning-summary.json"
MAX_SUMMARY_BYTES = 1024 * 1024
SCHEMA = "v233-learning-summary-1"
BACKTEST = "HISTORICAL BACKTEST"
GENUINE = "GENUINE PREGAME"
SHADOW = "SHADOW PREDICTION"
SYNTHETIC = "SYNTHETIC TEST"
INSUFFICIENT = "INSUFFICIENT EVIDENCE"
LABELS = (BACKTEST, GENUINE, SHADOW, SYNTHETIC, INSUFFICIENT)
NO_LIVE = "NO LIVE PREDICTIONS RECORDED"
LIVE_PENDING = "GENUINE PREGAME PREDICTIONS RECORDED - OUTCOMES PENDING"
LIVE_EVALUATED = "GENUINE PREGAME PREDICTIONS EVALUATED"
DECISION_NOT_VERIFIABLE = "DECISION LEARNING NOT YET VERIFIABLE"
SYNTHETIC_BANNER = "SYNTHETIC TEST DATA - NOT NBA OUTCOMES"
CHAMPION = "A"
COMPACT_KEYS = ("active_champion", "last_evaluation", "predictions_evaluated", "recent_prediction_error",
    "recurring_error_patterns", "challenger_status", "learning_experiments", "decision_outcome_coverage")
_ALLOWED_VERDICTS = ("REJECTED", "CHALLENGER PENDING VALIDATION")
CLOCK_SKEW = timedelta(seconds=300)  # Fix Round 1 (DQ #10): tolerance of the "not in the future" check
# V2.3.3.1 Phase J: genuine evaluation block. Only an approved prediction store (registered id + checksum + genuine
# count, mirrored from app.learning.store_selection.REGISTRY - a test keeps them equal) can feed the live counts.
REGISTERED_STORES = {"v233-pregame-store-2": {
    "sha256": "b3d77198fb414aa3727f62676dd3d33fbcbcec84aa5de7944c9bd13d70bb4b9b", "genuine": 359}}
OUTCOMES_PENDING = "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED"
OUTCOMES_EVALUATED = "GENUINE OUTCOMES EVALUATED"
PROMOTION_PENDING = "PROMOTION PENDING DECISION VALIDATION"
# V2.3.3.2 Fix Round 1 (Guardian G-L1): EXACT allowlists, mirrored from the engine constants
# (genuine_evaluation.KEEP_CHAMPION / NO_PROMOTION / PROMOTION_PENDING, v2332_evaluation.PROMOTION_NOT_JUSTIFIED;
# a test keeps them equal - the engine modules are not imported on the API route path).
NO_PROMOTION = "NONE - promotion is an explicit owner action"
CHAMPION_STATUSES = ("KEEP CHAMPION - PROMOTION NOT JUSTIFIED", "KEEP CHAMPION - PROMOTION PENDING DECISION VALIDATION")
SHADOW_PROMOTIONS = (NO_PROMOTION,)
# Fix Round 1 (DQ L4 / Guardian G-M2): the genuine source-freshness block is a SYNC statement valid as assessed at
# assessed_at until expires_at - never a bare FRESH.
FRESHNESS_FIELDS = ("state", "as_of", "assessed_at", "expires_at", "outcome_data_predates_tipoffs", "label")
FRESHNESS_STATES = ("FRESH", "STALE", "SOURCE FRESHNESS UNVERIFIED")
FRESHNESS_LABEL_PREFIX = "SYNC FRESHNESS"
_EVALUATION_KEYS = ("store_id", "store_path", "store_sha256", "label", "evaluation_cutoff")
_COUNT_KEYS = ("genuine_evaluated", "genuine_pending", "genuine_excluded", "genuine_participation_only")


GENUINE_TEXT_PREFIX = "genuine pregame: "


def _genuine_text(counts: Mapping[str, Any]) -> str:
    """Compact genuine wording from the evaluation counts (Guardian M1). Zero excluded / participation-only parts are
    omitted, so the published 0 evaluated / 359 pending text is unchanged."""
    text = f"{counts.get('genuine_evaluated')} evaluated, {counts.get('genuine_pending')} pending"
    if counts.get("genuine_excluded"):
        text += f", {counts.get('genuine_excluded')} excluded"
    if counts.get("genuine_participation_only"):
        text += f", {counts.get('genuine_participation_only')} participation only"
    return text


def checksum(doc: Mapping[str, Any]) -> str:
    body = {k: v for k, v in doc.items() if k != "sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def summary_bytes(doc: Mapping[str, Any]) -> bytes:
    data = (json.dumps(doc, sort_keys=True, indent=1) + "\n").encode()
    if len(data) > MAX_SUMMARY_BYTES:
        raise ValueError("learning summary exceeds the size limit")
    return data


def _item(label: str, value: Any, text: str) -> dict[str, Any]:
    return {"label": label, "value": value, "text": text}


def _overall(ei: Mapping[str, Any], model: str) -> Mapping[str, Any] | None:
    return next((s for s in ei.get("segments", []) if s["model"] == model and s["dimension"] == "overall"), None)


def build_learning_summary(loaded: Mapping[str, Any], store: Sequence[Mapping[str, Any]] | None, *, created_at: str,
        sources: Mapping[str, Any], synthetic: bool = False, now: datetime | None = None,
        evaluation: Mapping[str, Any] | None = None,
        evaluation_detail: Mapping[str, Any] | None = None) -> dict[str, Any]:
    ei = loaded.get("error-intelligence") or {}
    ex = loaded.get("experiments") or {}
    cc = loaded.get("champion-challenger") or {}
    store = list(store or [])
    genuine = [r for r in store if r.get("classification") == GENUINE]
    shadow = [r for r in store if r.get("classification") == SHADOW]
    n_evaluated = sum(1 for r in genuine if str(r.get("outcome_status", "")).startswith("OBSERVED"))
    # Without an evaluation block (V2.3.3 summaries) everything not observed is pending, as before.
    genuine_text = f"{n_evaluated} evaluated, {len(genuine) - n_evaluated} pending"
    if synthetic and evaluation is not None:
        # Fix Round 1 (QA-L2): a synthetic (demonstration) summary never carries a genuine evaluation block.
        raise ValueError("a synthetic summary cannot carry a genuine evaluation block")
    if evaluation is not None:
        if not isinstance(evaluation, Mapping):
            raise ValueError("evaluation must be an object")
        if evaluation.get("genuine_recorded") != len(genuine):
            raise ValueError("evaluation genuine_recorded disagrees with the prediction store")
        # Fix Round 1 (Guardian M1/L1): counts only, taken from the evaluation block itself (no row slicing; the
        # excluded and participation-only rows are never counted as pending).
        n_eval = evaluation.get("genuine_evaluated")
        if _int(n_eval) and n_eval <= len(genuine):
            n_evaluated = n_eval
        genuine_text = _genuine_text(evaluation)
    evaluated = n_evaluated
    if not genuine:
        live_status, live_label = NO_LIVE, INSUFFICIENT
    elif evaluated:
        live_status, live_label = LIVE_EVALUATED, GENUINE
    else:
        live_status, live_label = LIVE_PENDING, GENUINE
    if synthetic:
        live_label = SYNTHETIC                                   # QA-L2: never GENUINE PREGAME in a synthetic summary
    tipoffs = sorted(str(r.get("scheduled_tipoff")) for r in genuine if r.get("scheduled_tipoff"))
    live = {"status": live_status, "label": live_label, "genuine_recorded": len(genuine),
        "genuine_evaluated": n_evaluated, "shadow_recorded": len(shadow),
        "first_tipoff": tipoffs[0] if tipoffs else None, "last_tipoff": tipoffs[-1] if tipoffs else None,
        "captured_at": max((str(r.get("prediction_created_at")) for r in genuine), default=None)}
    if evaluation is not None:
        live.update({key: evaluation.get(key) for key in _COUNT_KEYS})
        n_eval = evaluation.get("genuine_evaluated")
        live["evaluated_text"] = f"{n_eval} GENUINE PREDICTIONS EVALUATED"
        live["headline"] = OUTCOMES_PENDING if n_eval == 0 else OUTCOMES_EVALUATED
        live["evaluation"] = {key: evaluation.get(key) for key in _EVALUATION_KEYS}
    a = _overall(ei, CHAMPION) if ei else None
    findings = [f for f in ei.get("findings", []) if f.get("label") in ("OBSERVED ERROR",
        "SUPPORTED CONTRIBUTING FACTOR")] if ei else []
    pre_game = [f for f in findings if f.get("model") == CHAMPION and f.get("label") == "SUPPORTED CONTRIBUTING FACTOR"]
    experiments = list(ex.get("experiments", []))
    verdict = (cc.get("overall") or cc.get("verdict") or {}).get("verdict")
    by_verdict: dict[str, int] = {}
    for e in experiments:
        by_verdict[e["promotion_verdict"]] = by_verdict.get(e["promotion_verdict"], 0) + 1
    windows = ei.get("evaluation_windows") or []
    compact = {
        "active_champion": _item(BACKTEST, CHAMPION, "Model A (waiver-season-blend-phase8) - unchanged"),
        "last_evaluation": _item(BACKTEST if ei else INSUFFICIENT, ei.get("latest_game_date"),
            f"replay through {ei.get('latest_game_date')} (W{windows[0]}-W{windows[-1]})" if ei and windows else
            "no evaluation"),
        "predictions_evaluated": _item(BACKTEST if a else INSUFFICIENT, a["n"] if a else 0,
            f"{a['n']} Model A replay predictions; {GENUINE_TEXT_PREFIX}{genuine_text}" if a else
            f"no replay evaluation; {GENUINE_TEXT_PREFIX}{genuine_text}" if evaluation is not None else "none"),
        "recent_prediction_error": _item(BACKTEST if a else INSUFFICIENT,
            round(a["mae"], 2) if a else None,
            f"MAE {a['mae']:.2f} FP, mean error {a['bias']:+.2f} FP (Model A replay)" if a else "not available"),
        "recurring_error_patterns": _item(BACKTEST if ei else INSUFFICIENT, len(findings),
            f"{len(findings)} recurring segment errors across models; {len(pre_game)} pre-game factors for A "
            "(associations, not proven causes)" if ei else "not analysed"),
        "challenger_status": _item(BACKTEST if verdict else INSUFFICIENT, verdict,
            f"{verdict} - {PROMOTION_PENDING}; no challenger promoted" if verdict else "no verdict"),
        "learning_experiments": _item(BACKTEST if experiments else INSUFFICIENT, len(experiments),
            ", ".join(f"{n} {v}" for v, n in sorted(by_verdict.items())) or "none run"),
        "decision_outcome_coverage": _item(INSUFFICIENT, 0, DECISION_NOT_VERIFIABLE),
    }
    if synthetic:
        compact = {k: {**v, "label": SYNTHETIC} for k, v in compact.items()}
    details = {
        "experiment_results": [{"id": e["id"], "hypothesis": e.get("hypothesis"),
            "promotion_verdict": e["promotion_verdict"], "mae_difference": e.get("result", {}).get("mae_difference"),
            "mae_difference_ci": e.get("result", {}).get("mae_difference_ci"),
            "reason": e.get("promotion_reason")} for e in experiments],
        "error_patterns": [{"model": f["model"], "dimension": f["dimension"], "value": f["value"], "n": f["n"],
            "bias": f.get("bias"), "label": f["label"]} for f in pre_game][:12],
        "model_errors": [{"model": s["model"], "n": s["n"], "mae": s["mae"], "rmse": s.get("rmse"),
            "bias": s["bias"]} for s in ei.get("segments", []) if s["dimension"] == "overall"] if ei else [],
        "unavailable_dimensions": [u["dimension"] for u in ei.get("unavailable", [])] if ei else [],
    }
    doc = {"schema": SCHEMA, "created_at": created_at, "champion": CHAMPION, "compact": compact,
        "live_predictions": live, "details": details, "banner": SYNTHETIC_BANNER if synthetic else None,
        "synthetic": bool(synthetic), "labels": list(LABELS), "sources": dict(sources),
        "promotion": NO_PROMOTION}
    if evaluation_detail is not None:
        # V2.3.3.2 Phase K: optional three-section block (validated below, inside the checksum).
        if synthetic or evaluation is None:
            raise ValueError("an evaluation detail block needs the genuine evaluation block and a non-synthetic "
                "summary")
        doc["evaluation_detail"] = copy.deepcopy(dict(evaluation_detail))
    doc["sha256"] = checksum(doc)
    validate(doc, now=now)
    return doc


# ---------------------------------------------------------------- Fix Round 1 (Guardian F2, DQ #10) type checks

def _finite(value: Any, *, optional: bool = False) -> bool:
    if value is None:
        return optional
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _str(value: Any, *, optional: bool = False) -> bool:
    return isinstance(value, str) or (optional and value is None)


def _rows(details: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    rows = details.get(key)
    if not isinstance(rows, list) or not all(isinstance(r, Mapping) for r in rows):
        raise ValueError(f"details.{key} must be a list of objects")
    return rows


def _validate_details(details: Any) -> None:
    if not isinstance(details, Mapping):
        raise ValueError("details must be an object")
    for row in _rows(details, "model_errors"):
        if not (_str(row.get("model")) and _int(row.get("n")) and _finite(row.get("mae"))
                and _finite(row.get("rmse"), optional=True) and _finite(row.get("bias"))):
            raise ValueError("details.model_errors has a malformed row")
    for row in _rows(details, "error_patterns"):
        if not (all(_str(row.get(k)) for k in ("model", "dimension", "value", "label")) and _int(row.get("n"))
                and _finite(row.get("bias"), optional=True)):
            raise ValueError("details.error_patterns has a malformed row")
    for row in _rows(details, "experiment_results"):
        ci = row.get("mae_difference_ci")
        if not (_str(row.get("id")) and _str(row.get("hypothesis"), optional=True)
                and _str(row.get("reason"), optional=True) and _finite(row.get("mae_difference"), optional=True)
                and (ci is None or (isinstance(ci, list) and len(ci) == 2 and all(_finite(v) for v in ci)))):
            raise ValueError("details.experiment_results has a malformed row")
    unavailable = details.get("unavailable_dimensions")
    if not isinstance(unavailable, list) or not all(isinstance(v, str) for v in unavailable):
        raise ValueError("details.unavailable_dimensions must be a list of strings")


def _instant(value: Any, what: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{what} is not a timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{what} is not an ISO timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{what} has no timezone")
    return parsed


def _validate_times(doc: Mapping[str, Any], now: datetime | None) -> None:
    created = _instant(doc.get("created_at"), "created_at")
    current = now or datetime.now(timezone.utc)
    if created > current + CLOCK_SKEW:
        raise ValueError("created_at is in the future")
    stamps: list[tuple[str, Any]] = []
    for name, source in (doc.get("sources") or {}).items():
        if isinstance(source, Mapping) and source.get("modified_at") is not None:
            stamps.append((f"source {name}", source["modified_at"]))
    live = doc.get("live_predictions") or {}
    if live.get("captured_at") is not None:
        stamps.append(("live_predictions.captured_at", live["captured_at"]))
    for what, value in stamps:
        if created < _instant(value, what):
            raise ValueError(f"created_at is earlier than {what} ({value})")


def _validate_evaluation(live: Mapping[str, Any], created_at: Any, compact: Mapping[str, Any] | None = None) -> None:
    """V2.3.3.1 Phase J: the genuine evaluation block must come from the approved store and add up exactly."""
    block = live.get("evaluation")
    if not isinstance(block, Mapping) or set(block) != set(_EVALUATION_KEYS):
        raise ValueError("evaluation block is malformed")
    registered = REGISTERED_STORES.get(block.get("store_id"))
    if registered is None or block.get("store_sha256") != registered["sha256"]:
        raise ValueError("evaluation store is not the approved store with its registered checksum")
    if not _str(block.get("store_path")) or block.get("label") != GENUINE:
        raise ValueError("evaluation must be labelled GENUINE PREGAME")
    if _instant(block.get("evaluation_cutoff"), "evaluation_cutoff") > _instant(created_at, "created_at"):
        raise ValueError("evaluation cutoff is later than the summary")
    recorded = live.get("genuine_recorded")
    if recorded != registered["genuine"]:
        raise ValueError("recorded genuine predictions disagree with the approved store")
    counts = [live.get(key) for key in _COUNT_KEYS]
    if not all(_int(v) for v in counts) or sum(counts) != recorded:
        raise ValueError("evaluated + pending + excluded + participation-only must equal recorded")
    evaluated = live["genuine_evaluated"]
    if live.get("evaluated_text") != f"{evaluated} GENUINE PREDICTIONS EVALUATED":
        raise ValueError("evaluated text inconsistent with the counts")
    if live.get("headline") != (OUTCOMES_PENDING if evaluated == 0 else OUTCOMES_EVALUATED):
        raise ValueError("headline inconsistent with the counts")
    item = compact.get("predictions_evaluated") if isinstance(compact, Mapping) else None
    text = item.get("text") if isinstance(item, Mapping) else None
    if not isinstance(text, str) or not text.endswith("; " + GENUINE_TEXT_PREFIX + _genuine_text(live)):
        raise ValueError("compact PREDICTIONS EVALUATED text disagrees with the genuine evaluation counts")


def validate(doc: Mapping[str, Any], now: datetime | None = None) -> None:
    if not isinstance(doc, Mapping):
        raise ValueError("summary is not an object")
    if doc.get("sha256") != checksum(doc):
        raise ValueError("summary checksum mismatch")
    if doc.get("schema") != SCHEMA or doc.get("champion") != CHAMPION:
        raise ValueError("unexpected schema or champion")
    compact = doc.get("compact") or {}
    if not isinstance(compact, Mapping) or set(compact) != set(COMPACT_KEYS):
        raise ValueError("compact summary keys differ")
    for item in compact.values():
        if not isinstance(item, Mapping) or not isinstance(item.get("text"), str):
            raise ValueError("compact item is malformed")
        if item.get("label") not in LABELS:
            raise ValueError(f"label {item.get('label')!r} is not allowed")
        if doc.get("synthetic") and item.get("label") != SYNTHETIC:
            raise ValueError("synthetic summaries must label every item SYNTHETIC TEST")
    if compact["active_champion"].get("value") != CHAMPION:
        raise ValueError("the active champion must be A")
    live = doc.get("live_predictions") or {}
    if not isinstance(live, Mapping):
        raise ValueError("live prediction status is malformed")
    rec, ev = live.get("genuine_recorded", 0), live.get("genuine_evaluated", 0)
    if not _int(rec) or not _int(ev) or not _int(live.get("shadow_recorded", 0)) or ev > rec:
        raise ValueError("evaluated genuine predictions exceed recorded ones")
    expected = NO_LIVE if rec == 0 else LIVE_EVALUATED if ev > 0 else LIVE_PENDING
    if live.get("status") != expected:
        raise ValueError("live prediction status inconsistent with counts")
    if live.get("label") not in LABELS:
        raise ValueError("live label not allowed")
    if doc.get("synthetic") and ("evaluation" in live or live.get("label") == GENUINE):
        raise ValueError("a synthetic summary cannot carry GENUINE PREGAME live counts or an evaluation block")
    if "evaluation" in live:
        _validate_evaluation(live, doc.get("created_at"), compact)
    coverage = compact["decision_outcome_coverage"]
    if coverage.get("value") in (0, None) and coverage.get("text") != DECISION_NOT_VERIFIABLE:
        raise ValueError("decision learning claims without decision outcomes")
    _validate_details(doc.get("details"))
    for e in doc["details"]["experiment_results"]:
        if e.get("promotion_verdict") not in _ALLOWED_VERDICTS:
            raise ValueError(f"experiment verdict {e.get('promotion_verdict')!r} not allowed")
    _validate_times(doc, now)
    if "evaluation_detail" in doc:
        _validate_evaluation_detail(doc)


# ---------------------------------------------------------------- V2.3.3.2 Phase K: evaluation sections

_DETAIL_KEYS = ("evaluation_version", "historical_backtest", "genuine", "shadow")
_DETAIL_COUNTS = ("recorded", "evaluated", "pending", "excluded", "participation_only")
_LIVE_COUNT = {"recorded": "genuine_recorded", "evaluated": "genuine_evaluated", "pending": "genuine_pending",
    "excluded": "genuine_excluded", "participation_only": "genuine_participation_only"}
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _validate_evaluation_detail(doc: Mapping[str, Any]) -> None:
    """HISTORICAL BACKTEST / GENUINE PREGAME EVALUATION / SHADOW MODEL COMPARISON stay separately labelled; genuine
    counts equal the live evaluation block; no accuracy without evaluated rows; no promotion claim."""
    block = doc.get("evaluation_detail")
    live = doc.get("live_predictions") or {}
    if doc.get("synthetic") or "evaluation" not in live:
        raise ValueError("evaluation detail requires a non-synthetic summary with the genuine evaluation block")
    if not isinstance(block, Mapping) or set(block) != set(_DETAIL_KEYS):
        raise ValueError("evaluation detail is malformed")
    if not isinstance(block["evaluation_version"], str) or not block["evaluation_version"].strip():
        raise ValueError("evaluation_version missing")
    hist, genuine, shadow = block["historical_backtest"], block["genuine"], block["shadow"]
    if not all(isinstance(s, Mapping) for s in (hist, genuine, shadow)):
        raise ValueError("evaluation detail sections must be objects")
    if hist.get("label") != BACKTEST or not _finite(hist.get("champion_mae")) or not _str(hist.get("note")):
        raise ValueError("historical backtest section is malformed or not labelled HISTORICAL BACKTEST")
    if genuine.get("label") != GENUINE:
        raise ValueError("genuine section must be labelled GENUINE PREGAME")
    for key in _DETAIL_COUNTS:
        if not _int(genuine.get(key)) or genuine.get(key) != live.get(_LIVE_COUNT[key]):
            raise ValueError(f"genuine {key} disagrees with the live evaluation counts")
    if genuine["evaluated"] == 0:
        if any(genuine.get(k) is not None for k in ("mae", "bias", "last_evaluated_game_date")):
            raise ValueError("no accuracy can be shown before any genuine prediction is evaluated")
    elif not (_finite(genuine.get("mae")) and _finite(genuine.get("bias"))
            and isinstance(genuine.get("last_evaluated_game_date"), str)
            and _DATE.fullmatch(genuine["last_evaluated_game_date"])):
        raise ValueError("evaluated genuine predictions need MAE, bias and the last evaluated game date")
    _validate_freshness(genuine.get("source_freshness"), doc.get("created_at"))
    if genuine.get("champion_status") not in CHAMPION_STATUSES:
        raise ValueError("champion status must be an exact KEEP CHAMPION status (no promotion is ever shown)")
    if shadow.get("label") != SHADOW:
        raise ValueError("shadow section must be labelled SHADOW PREDICTION")
    if not all(_int(shadow.get(k)) for k in _DETAIL_COUNTS) or shadow["recorded"] != live.get("shadow_recorded") \
            or sum(shadow[k] for k in _DETAIL_COUNTS[1:]) != shadow["recorded"]:
        raise ValueError("shadow counts disagree with the recorded shadow predictions")
    if not _str(shadow.get("comparison_status")) or shadow.get("promotion") not in SHADOW_PROMOTIONS:
        raise ValueError("shadow comparison must not promote a challenger")


def _validate_freshness(freshness: Any, created_at: Any) -> None:
    """Sync freshness: state from the policy, as assessed at assessed_at (as_of <= assessed_at <= created_at + skew),
    with its expiry; the label is a SYNC FRESHNESS statement, never a bare FRESH."""
    if not isinstance(freshness, Mapping) or set(freshness) != set(FRESHNESS_FIELDS):
        raise ValueError("genuine source freshness is malformed (state, as_of, assessed_at, expires_at, "
            "outcome_data_predates_tipoffs, label)")
    if freshness["state"] not in FRESHNESS_STATES:
        raise ValueError(f"genuine source freshness state {freshness['state']!r} is not a policy state")
    label = freshness["label"]
    if not _str(label) or not label.startswith(FRESHNESS_LABEL_PREFIX):
        raise ValueError("genuine source freshness label must be a SYNC FRESHNESS statement")
    predates = freshness["outcome_data_predates_tipoffs"]
    if not isinstance(predates, bool) or predates != ("predates" in label):
        raise ValueError("outcome_data_predates_tipoffs disagrees with the freshness label")
    assessed = _instant(freshness["assessed_at"], "source freshness assessed_at")
    if assessed > _instant(created_at, "created_at") + CLOCK_SKEW:
        raise ValueError("source freshness assessed after the summary was created")
    as_of = freshness["as_of"]
    if as_of is not None and _instant(as_of, "source freshness as_of") > assessed:
        raise ValueError("source freshness as_of is after its assessment instant")
    if freshness["expires_at"] is None:
        if freshness["state"] == "FRESH":
            raise ValueError("a FRESH sync statement needs its expiry")
        return
    expires = _instant(freshness["expires_at"], "source freshness expires_at")
    if as_of is not None and expires <= _instant(as_of, "source freshness as_of"):
        raise ValueError("source freshness expires before its sync time")
    if freshness["state"] == "FRESH" and assessed >= expires:
        raise ValueError("source freshness claims FRESH at or after its expiry")


__all__ = ["build_learning_summary", "validate", "checksum", "summary_bytes", "SUMMARY_FILE", "LABELS"]
