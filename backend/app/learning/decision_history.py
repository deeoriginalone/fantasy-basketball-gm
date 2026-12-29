"""V2.3.3 Phases H, I and O: decision history, decision learning and IL holdover (owner prompt §15, §16, §21).
Local and disposable only.

Every state of a decision is its own record, with its own source:
- MODEL RECOMMENDED
- OWNER SAVED / OWNER EXECUTED
- YAHOO OBSERVED / YAHOO CONFIRMED
- ACTUAL OUTCOME

States are never inferred from one another. A recommendation is not an owner action. A later roster change is not
an execution. An owner action is not a Yahoo confirmation.

Records are content-addressed (record_id = sha256 of the canonical content) and appended to a ledger that rejects
duplicates and tampered records.

Decision learning evaluates a decision only with historical evidence that is dated at or before the decision. It
never uses today's roster or pool. Hypothetical (counterfactual) results are never called a success.

This module does not write to any database or call Yahoo.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

from app.learning import decisions as dec

PACIFIC = ZoneInfo("America/Los_Angeles")

MODEL_LINEUP = "MODEL RECOMMENDED LINEUP"
OWNER_LINEUP = "OWNER SAVED LINEUP"
YAHOO_LINEUP = "YAHOO OBSERVED LINEUP"
ACTUAL_LINEUP = "ACTUAL STARTING OUTCOME"
MODEL_TRANSACTION = "MODEL RECOMMENDED TRANSACTION"
OWNER_TRANSACTION = "OWNER EXECUTED TRANSACTION"
YAHOO_TRANSACTION = "YAHOO CONFIRMED TRANSACTION"
ACTUAL_TRANSACTION = "ACTUAL TRANSACTION OUTCOME"
LINEUP_KINDS = (MODEL_LINEUP, OWNER_LINEUP, YAHOO_LINEUP, ACTUAL_LINEUP)
TRANSACTION_KINDS = (MODEL_TRANSACTION, OWNER_TRANSACTION, YAHOO_TRANSACTION, ACTUAL_TRANSACTION)
SOURCE_OF = {MODEL_LINEUP: "model", OWNER_LINEUP: "owner", YAHOO_LINEUP: "yahoo", ACTUAL_LINEUP: "observed",
    MODEL_TRANSACTION: "model", OWNER_TRANSACTION: "owner", YAHOO_TRANSACTION: "yahoo",
    ACTUAL_TRANSACTION: "observed"}

RECORDED = "RECORDED"
NOT_RECORDED = "NOT RECORDED"
UNKNOWN = "UNKNOWN"
CONFIRMED = "CONFIRMED"
NOT_CONFIRMED = "NOT CONFIRMED"
YAHOO_MISMATCH = "NOT CONFIRMED - YAHOO RECORD DOES NOT MATCH THE OWNER-EXECUTED MOVE"
NOT_VERIFIABLE = dec.NOT_VERIFIABLE
EVALUATED = "EVALUATED"
YAHOO_CHECK_REQUIRED = "YAHOO CHECK REQUIRED"
SWAP_VERDICT = "SWAP PREFERRED BY MODEL (COUNTERFACTUAL)"
GATE_VERDICT = "HOLD (PERMANENT-DROP GATE)"
HOLD_VERDICT = "HOLD (NO EXPECTED GAIN)"


class DecisionError(ValueError):
    pass


def _utc(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise DecisionError(f"{field} is not ISO-8601") from exc
    if parsed.tzinfo is None:
        raise DecisionError(f"{field} must carry a UTC offset (naive timestamps are rejected)")
    return parsed


def _canonical(record: Mapping[str, Any]) -> bytes:
    return json.dumps({k: v for k, v in record.items() if k != "record_id"}, sort_keys=True,
        separators=(",", ":"), default=str).encode()


def _record_id(record: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical(record)).hexdigest()[:32]


def decision_record(kind: str, *, decision_id: str, team_key: str, fantasy_date: str, recorded_at: str,
        evidence_cutoff: str, model_version: str | None, roster_state: Sequence[Mapping[str, Any]],
        payload: Mapping[str, Any], source: str, source_reference: str | None,
        context: Mapping[str, Any]) -> dict[str, Any]:
    if kind not in SOURCE_OF:
        raise DecisionError(f"unknown decision record kind {kind!r}")
    if source != SOURCE_OF[kind]:
        raise DecisionError(f"{kind} must come from source {SOURCE_OF[kind]!r}, not {source!r}")
    if SOURCE_OF[kind] == "yahoo" and not source_reference:
        raise DecisionError("a Yahoo-observed/confirmed record needs the Yahoo reference it was read from")
    at = _utc(recorded_at, "recorded_at")
    cutoff = _utc(evidence_cutoff, "evidence_cutoff")
    if cutoff > at:
        raise DecisionError("evidence_cutoff cannot be after recorded_at")
    record = {"kind": kind, "decision_id": decision_id, "team_key": team_key, "fantasy_date": fantasy_date,
        "recorded_at": at.astimezone(ZoneInfo("UTC")).isoformat().replace("Z", "+00:00"),
        "recorded_pacific_date": at.astimezone(PACIFIC).date().isoformat(),
        "evidence_cutoff": cutoff.astimezone(ZoneInfo("UTC")).isoformat(), "model_version": model_version,
        "roster_state": [dict(r) for r in roster_state], "payload": dict(payload), "source": source,
        "source_reference": source_reference, "context": dict(context)}
    record["record_id"] = _record_id(record)
    return record


class DecisionLedger:
    """Append-only JSONL. Duplicate record_ids and records whose id no longer matches their content are rejected
    as a whole batch (nothing partial is written)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def records(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        out = []
        for line in self.path.read_text().splitlines():
            if line.strip():
                rec = json.loads(line)
                if _record_id(rec) != rec.get("record_id"):
                    raise DecisionError("ledger record does not match its record_id (tampered)")
                out.append(rec)
        return out

    def append_many(self, records: Iterable[Mapping[str, Any]]) -> int:
        existing = {r["record_id"] for r in self.records()}
        batch = []
        for rec in records:
            if _record_id(rec) != rec.get("record_id"):
                raise DecisionError("record content does not match its record_id")
            if rec["record_id"] in existing:
                raise DecisionError(f"duplicate decision record {rec['record_id']}")
            existing.add(rec["record_id"])
            batch.append(json.dumps(rec, sort_keys=True, separators=(",", ":"), default=str))
        if batch:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as handle:
                handle.write("\n".join(batch) + "\n")
        return len(batch)


def _same_action(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _family(record: Mapping[str, Any]) -> str:
    return "transaction" if record["kind"] in TRANSACTION_KINDS else "lineup"


def decision_state(records: Iterable[Mapping[str, Any]], decision_id: str) -> dict[str, Any]:
    mine = [r for r in records if r["decision_id"] == decision_id]
    model = [r for r in mine if r["kind"] in (MODEL_TRANSACTION, MODEL_LINEUP)]
    owner = [r for r in mine if r["kind"] in (OWNER_TRANSACTION, OWNER_LINEUP)]
    yahoo = [r for r in mine if r["kind"] in (YAHOO_TRANSACTION, YAHOO_LINEUP)]
    actual = [r for r in mine if r["kind"] in (ACTUAL_TRANSACTION, ACTUAL_LINEUP)]
    followed = UNKNOWN
    if owner and model:
        pairs = [(m, o) for m in model for o in owner if _family(m) == _family(o)]
        if pairs:
            # Fix Round 1 (QA F4): followed = the owner executed the SAME move at or after the recommendation
            followed = "YES" if any(_same_action(m["payload"], o["payload"])
                and _utc(o["recorded_at"], "recorded_at") >= _utc(m["recorded_at"], "recorded_at")
                for m, o in pairs) else "NO"
    # Fix Round 1 (QA F5): Yahoo confirms only the same move the owner executed (same family, same payload)
    if not yahoo:
        confirmed = NOT_CONFIRMED
    elif any(_family(y) == _family(o) and _same_action(y["payload"], o["payload"]) for y in yahoo for o in owner):
        confirmed = CONFIRMED
    else:
        confirmed = YAHOO_MISMATCH
    return {"decision_id": decision_id, "model_recommended": RECORDED if model else NOT_RECORDED,
        "owner_executed": RECORDED if owner else NOT_RECORDED, "followed": followed,
        "yahoo_confirmed": confirmed,
        "actual_outcome": RECORDED if actual else NOT_RECORDED,
        "note": "each state needs its own record; none is inferred from a recommendation or a roster change"}


def hold_vs_swap(slots, roster, add, drop_id, dates, values, playing, actual, *, model_values, rest_games,
        replacement, protected=frozenset()) -> dict[str, Any]:
    """HOLD (current roster) is always the baseline. Re-uses decisions.transaction_scenarios (existing optimizer
    and the Phase 10 permanent-drop gate); protected players are never dropped."""
    target = [p for p in roster if p.player_id == drop_id]
    if not target:
        raise DecisionError(f"{drop_id} is not on the roster")
    if drop_id in protected or target[0].injury_slot:
        raise DecisionError(f"{drop_id} is protected (or an IL holdover) and is never a drop candidate")
    scenarios = dec.transaction_scenarios(slots, roster, [add], dates, values, playing, actual,
        model_values=model_values, rest_games=rest_games, replacement=replacement, protected=frozenset(protected))
    [s] = [s for s in scenarios if s["drop"] == drop_id]
    verdict = GATE_VERDICT if s["blocked"] else SWAP_VERDICT if s["net_expected_gain"] > 0 else HOLD_VERDICT
    return {"label": s["label"], "hold": {"expected": s["before_expected"], "realized": s["before_realized"]},
        "swap": {"expected": s["after_expected"], "realized": s["after_realized"]},
        "net_expected_gain": s["net_expected_gain"], "counterfactual_realized_gain": s["realized_gain"],
        "extra_usable_starts_expected": s["extra_usable_starts_expected"],
        "permanent_drop": s["permanent_drop"], "blocked": s["blocked"], "verdict": verdict}


def _evidence_gate(record: Mapping[str, Any], evidence: Mapping[str, Any] | None, keys: Sequence[str]
        ) -> dict[str, Any] | None:
    if evidence is None:
        return {"status": NOT_VERIFIABLE, "reason": "no historical roster/availability/pool evidence was recorded "
            "at decision time"}
    at = _utc(record["recorded_at"], "recorded_at")
    for key in keys:
        if not evidence.get(key):
            return {"status": NOT_VERIFIABLE, "reason": f"historical evidence {key} missing"}
        if _utc(evidence[key], key) > at:
            return {"status": NOT_VERIFIABLE, "reason": f"{key} {evidence[key]} is later than the decision "
                f"({record['recorded_at']}); today's roster/pool is never used as historical evidence"}
    return None


def evaluate_transaction_decision(record: Mapping[str, Any], evidence: Mapping[str, Any] | None) -> dict[str, Any]:
    gate = _evidence_gate(record, evidence, ("roster_as_of", "pool_as_of"))
    if gate:
        return gate
    if evidence.get("yahoo_confirmed") is not True:  # Fix Round 1 (QA F6): a real boolean True only ("false" != True)
        return {"status": NOT_VERIFIABLE, "reason": "no Yahoo confirmation (boolean true) that the move was executed; "
            "a hypothetical move is never scored as a success or a failure"}
    if evidence.get("points_with_move") is None or evidence.get("points_hold_counterfactual") is None:
        return {"status": NOT_VERIFIABLE, "reason": "realized points with the move or the hold baseline missing"}
    gain = float(evidence["points_with_move"]) - float(evidence["points_hold_counterfactual"])
    return {"status": EVALUATED, "realized_gain_vs_hold": gain,
        "outcome": "GOOD OUTCOME" if gain > 0 else "POOR OUTCOME" if gain < 0 else "NEUTRAL OUTCOME",
        "note": "an outcome, not a judgement of the decision: see the mistake taxonomy (poor outcome != wrong "
            "decision)"}


def evaluate_lineup_decision(record: Mapping[str, Any], evidence: Mapping[str, Any] | None) -> dict[str, Any]:
    gate = _evidence_gate(record, evidence, ("roster_as_of",))
    if gate:
        return gate
    if not evidence.get("yahoo_observed_lineup") or evidence.get("actual_points_started") is None:
        return {"status": NOT_VERIFIABLE, "reason": "the Yahoo-observed lineup or actual started points are missing"}
    best = evidence.get("best_legal_points_in_hindsight")
    return {"status": EVALUATED, "actual_points_started": evidence["actual_points_started"],
        "hindsight_gap": (best - evidence["actual_points_started"]) if best is not None else None,
        "note": "hindsight gap is an outcome measure, not a decision error"}


def il_holdover_review(roster_state: Sequence[Mapping[str, Any]], *, as_of: str) -> list[dict[str, Any]]:
    """Section 21: an IL-slotted player whose status no longer shows an injury is an IL holdover. ROSTER STATE,
    LINEUP ANALYSIS and TRANSACTION ELIGIBILITY are kept separate; nothing is activated."""
    _utc(as_of, "as_of")
    out = []
    for r in roster_state:
        if str(r.get("slot", "")).upper() not in ("IL", "IL+", "INJ"):
            continue
        status = r.get("status")
        out.append({"player_id": r["player_id"], "as_of": as_of, "yahoo_status": status,
            "holdover": status in (None, "", "HEALTHY"),
            "roster_state": "IL SLOT (PRESERVED)",
            "lineup_analysis": "NOT A STARTER - occupies an IL slot; the optimizer never starts IL players",
            "transaction_eligibility": YAHOO_CHECK_REQUIRED,
            "activation": "NOT ACTIVATED - OWNER DECISION",
            "effects": {
                "available_roster_capacity": "an activation needs an open active slot (a drop or an empty bench)",
                "future_lineup_opportunities": "the player's remaining games count only after an owner activation",
                "add_drop_restrictions": "Yahoo may block adds while an eligible-to-activate player sits on IL; "
                    "legality is unverified here -> YAHOO CHECK REQUIRED",
                "activation_timing": "activation timing is an owner decision; no lineup is changed by this system",
                "long_term_roster_value": "the player is never a drop candidate while on IL (protected)"}})
    return out


__all__ = ["decision_record", "DecisionLedger", "decision_state", "hold_vs_swap", "evaluate_transaction_decision",
    "evaluate_lineup_decision", "il_holdover_review", "DecisionError"]
