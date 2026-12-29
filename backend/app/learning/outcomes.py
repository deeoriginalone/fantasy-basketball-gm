"""V2.3.3 Phase C - observing actual results for captured predictions (owner prompt section 9).

Builds on the V2.3.2 tracker :func:`app.learning.results.match_results` (identity, DNP, postponed, cancelled,
duplicates, stat corrections) and adds the V2.3.3 vocabulary, actual minutes, result-source timestamps, the
observation instant and one extra guard: no outcome is claimed when the observation instant precedes the verified
scheduled tipoff, whatever the result extract says.

Participation (APPEARED / DID NOT PLAY) is kept apart from conditional production: a DNP never receives a zero-FP
production error. The captured prediction is never modified; its canonical sha256 is carried on every observation.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Mapping

from app.core.numeric import numeric_value
from app.learning import results as res
from app.learning.dataset import sha256_of

OBSERVED = "OBSERVED"
DNP = "DNP"
POSTPONED = "POSTPONED"
CANCELLED = "CANCELLED"
MISSING_RESULT = "MISSING RESULT"
LATE_STAT_CORRECTION = "LATE STAT CORRECTION"
UNKNOWN_TEAM = "UNKNOWN TEAM MEMBERSHIP"
DUPLICATE_REJECTED = "DUPLICATE REJECTED"
PENDING = "PENDING - OUTCOME NOT YET OBSERVED"
STATUSES = (OBSERVED, DNP, POSTPONED, CANCELLED, MISSING_RESULT, LATE_STAT_CORRECTION, UNKNOWN_TEAM,
    DUPLICATE_REJECTED, PENDING)
APPEARED = "APPEARED"
DID_NOT_PLAY = "DID NOT PLAY"

_MAP = {"MATCHED": OBSERVED, "STAT_CORRECTION_DETECTED": LATE_STAT_CORRECTION, "DNP": DNP, "POSTPONED": POSTPONED,
    "CANCELLED": CANCELLED, "PENDING": PENDING, "MISSING_BOX_SCORE": MISSING_RESULT,
    "MISSING_SCORING_INPUT": MISSING_RESULT, "IDENTITY_MISMATCH": UNKNOWN_TEAM, "TEAM_CHANGE": UNKNOWN_TEAM,
    "DUPLICATE_REJECTED": DUPLICATE_REJECTED}


def _instant(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _snapshot(record: Mapping[str, Any]) -> dict[str, Any]:
    """The V2.3.2 tracker's snapshot shape for a V2.3.3 capture record (read-only adapter)."""
    participation = record.get("participation_assumption") or {}
    return {"prediction_id": record["prediction_id"], "player_id": str(record["player_id"]),
        "nba_game_id": str(record["nba_game_id"]), "game_date": str(record["nba_game_date"])[:10],
        "expected_fantasy_points": record.get("expected_fantasy_points"), "input_version": record.get("input_version"),
        "availability_assumptions": {"team_id": record.get("team_id"),
            "included_in_expected_points": bool(participation.get("included_in_expected_points"))}}


def _previous_as_tracker(previous: Iterable[Mapping[str, Any]] | None) -> list[res.ResultRecord]:
    out = []
    for p in previous or ():
        if p.get("actual_fp") is None:
            continue
        out.append(res.ResultRecord(prediction_id=p["prediction_id"], player_id=str(p["player_id"]),
            game_id=str(p["game_id"]), game_date=str(p["game_date"]), status="MATCHED",
            predicted_fp=p.get("predicted_fp"), actual_fp=p["actual_fp"], payload_sha256=p.get("payload_sha256")))
    return out


def observe(records: Iterable[Mapping[str, Any]], games: list[dict[str, Any]], logs: list[dict[str, Any]],
        fields: dict[str, float], *, observed_at: str, previous: Iterable[Mapping[str, Any]] | None = None,
        input_version: str | None = None) -> list[dict[str, Any]]:
    """One observation per captured prediction, in input order. `observed_at` is the result extract's read instant."""
    records = list(records)
    seen = _instant(observed_at)
    if seen is None:
        raise ValueError("observed_at must be a timezone-aware instant")
    tracked = res.match_results([_snapshot(r) for r in records], games, logs, fields,
        previous=_previous_as_tracker(previous), input_version=input_version)
    logs_by_key: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in logs:
        logs_by_key.setdefault((str(row["game_id"]), str(row["nba_player_id"])), []).append(row)
    out = []
    for record, tr in zip(records, tracked):
        status = _MAP[tr.status]
        detail = tr.detail
        tipoff = _instant(record.get("scheduled_tipoff"))
        if tipoff is not None and seen < tipoff and status not in (PENDING, POSTPONED, CANCELLED):
            status, detail = PENDING, "observation time precedes the scheduled tipoff: no outcome can exist yet"
        scored = status in (OBSERVED, LATE_STAT_CORRECTION) and tr.actual_fp is not None
        mine = logs_by_key.get((str(record["nba_game_id"]), str(record["player_id"])), [])
        minutes = numeric_value((mine[0].get("stats_payload") or {}).get("MIN")) if len(mine) == 1 and scored else None
        participation = (APPEARED if scored or (status == MISSING_RESULT and tr.participated) else
            DID_NOT_PLAY if status == DNP else None)
        out.append({"prediction_id": record["prediction_id"], "model_id": record.get("model_id"),
            "model_version": record.get("model_version"), "classification": record.get("classification"),
            "player_id": str(record["player_id"]), "game_id": str(record["nba_game_id"]),
            "game_date": str(record["nba_game_date"])[:10], "scheduled_tipoff": record.get("scheduled_tipoff"),
            "status": status, "participation": participation, "production_scored": scored,
            "predicted_fp": record.get("expected_fantasy_points"),
            "actual_fp": tr.actual_fp if scored else None, "error": tr.error if scored else None,
            "abs_error": tr.abs_error if scored else None, "squared_error": tr.squared_error if scored else None,
            "previous_actual_fp": tr.previous_actual_fp if status == LATE_STAT_CORRECTION else None,
            "actual_minutes": minutes, "expected_minutes": record.get("expected_minutes"),
            "payload_sha256": tr.payload_sha256 if scored else None,
            "result_source_imported_at": tr.result_source_as_of, "result_input_version": input_version,
            "observed_at": observed_at, "original_prediction_sha256": sha256_of(dict(record)), "detail": detail})
    return out


def summarize(observations: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    observations = list(observations)
    scored = [o for o in observations if o["production_scored"] and o["error"] is not None]
    counts: dict[str, int] = {}
    for o in observations:
        counts[o["status"]] = counts.get(o["status"], 0) + 1
    return {"observations": len(observations), "status_counts": dict(sorted(counts.items())),
        "conditional_production": {"n": len(scored),
            "mae": sum(o["abs_error"] for o in scored) / len(scored) if scored else None,
            "bias": sum(o["error"] for o in scored) / len(scored) if scored else None},
        "participation": {"appeared": sum(1 for o in observations if o["participation"] == APPEARED),
            "did_not_play": sum(1 for o in observations if o["participation"] == DID_NOT_PLAY),
            "unknown": sum(1 for o in observations if o["participation"] is None)},
        "observed_genuine_pregame": sum(1 for o in scored if o["classification"] == "GENUINE PREGAME")}


__all__ = ["observe", "summarize", "STATUSES"]
