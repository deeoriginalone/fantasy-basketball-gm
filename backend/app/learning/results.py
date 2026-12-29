"""Actual-results tracker (owner prompt section 13).

Matches a prediction snapshot to the NBA record by player id + game id + game date, and records the source identity of
both sides: the prediction's input_version / source_imported_at and the result extract's input_version / the matched
row's imported_at. A match across two different extracts is flagged `cross_extract` (it still matches; the flag says
the actual comes from a different frozen extract than the evidence). A snapshot without a team is an
IDENTITY_MISMATCH: participation is never inferred for it. A team Final
game without the player's log is a DNP (participation), never a zero-FP production error; postponed, cancelled or
non-final games stay unscored; duplicate game or log records are rejected; a changed box-score payload against a
previous match is reported as a late stat correction (the earlier match object is never mutated).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable

from app.learning.dataset import fantasy_points, is_final, sha256_of

SOURCE = "nba player_game_logs + nba_games"


@dataclass(frozen=True)
class ResultRecord:
    prediction_id: str
    player_id: str
    game_id: str
    game_date: str
    status: str
    predicted_fp: float | None
    actual_fp: float | None = None
    error: float | None = None
    abs_error: float | None = None
    squared_error: float | None = None
    participated: bool | None = None
    team_changed: bool = False
    payload_sha256: str | None = None
    previous_actual_fp: float | None = None
    availability_included: bool = False
    source: str = SOURCE
    detail: str = ""
    prediction_input_version: str | None = None
    result_input_version: str | None = None
    cross_extract: bool | None = None
    prediction_source_imported_at: str | None = None
    result_source_as_of: str | None = None

    def to_json(self) -> dict[str, Any]:
        return dict(self.__dict__)


def _record(snapshot: dict[str, Any]) -> dict[str, Any]:
    return snapshot.to_record() if hasattr(snapshot, "to_record") else snapshot


def _status_of(game: dict[str, Any]) -> str | None:
    text = str(game.get("game_status") or "").lower()
    if "postpon" in text or text.startswith("ppd"):
        return "POSTPONED"
    if "cancel" in text:
        return "CANCELLED"
    if not is_final(game.get("game_status")):
        return "PENDING"
    return None


def match_results(snapshots: Iterable[Any], games: list[dict[str, Any]], logs: list[dict[str, Any]],
        fields: dict[str, float], previous: Iterable[ResultRecord] | None = None,
        input_version: str | None = None) -> list[ResultRecord]:
    games_by_id: dict[str, list[dict]] = {}
    for game in games:
        games_by_id.setdefault(str(game["game_id"]), []).append(game)
    logs_by_game: dict[str, list[dict]] = {}
    for row in logs:
        logs_by_game.setdefault(str(row["game_id"]), []).append(row)
    prior = {r.prediction_id: r for r in previous or () if r.actual_fp is not None}
    out = []
    for snapshot in snapshots:
        rec = _record(snapshot)
        base = dict(prediction_id=rec["prediction_id"], player_id=str(rec["player_id"]),
            game_id=str(rec["nba_game_id"]), game_date=rec["game_date"], predicted_fp=rec["expected_fantasy_points"],
            availability_included=bool((rec.get("availability_assumptions") or {}).get("included_in_expected_points")))
        predicted_version = rec.get("input_version")
        cross = None if not predicted_version or not input_version else predicted_version != input_version
        base.update(prediction_input_version=predicted_version, result_input_version=input_version,
            cross_extract=cross, prediction_source_imported_at=rec.get("source_imported_at"))
        cross_note = (f"; cross-extract match: prediction {predicted_version} vs result {input_version}"
            if cross else "")
        candidates = games_by_id.get(base["game_id"], [])
        if not candidates:
            out.append(ResultRecord(**base, status="PENDING", detail="game not in the NBA schedule extract"))
            continue
        if len(candidates) > 1:
            out.append(ResultRecord(**base, status="DUPLICATE_REJECTED", detail="duplicate game records"))
            continue
        game = candidates[0]
        if str(game["game_date"])[:10] != base["game_date"]:
            out.append(ResultRecord(**base, status="IDENTITY_MISMATCH", detail="game date differs from prediction"))
            continue
        status = _status_of(game)
        if status:
            out.append(ResultRecord(**base, status=status, detail=f"game status {game.get('game_status')!r}"))
            continue
        teams = {game.get("home_team_id"), game.get("away_team_id")}
        game_logs = logs_by_game.get(base["game_id"], [])
        mine = [row for row in game_logs if str(row["nba_player_id"]) == base["player_id"]]
        if len(mine) > 1:
            out.append(ResultRecord(**base, status="DUPLICATE_REJECTED", detail="duplicate player log records"))
            continue
        predicted_team = (rec.get("availability_assumptions") or {}).get("team_id")
        if mine:
            base["result_source_as_of"] = str(mine[0].get("imported_at")) if mine[0].get("imported_at") else None
            row = mine[0]
            if row.get("team_id") not in teams or str(row.get("game_date"))[:10] != base["game_date"]:
                out.append(ResultRecord(**base, status="IDENTITY_MISMATCH", detail="log team/date not in game"))
                continue
            payload = row.get("stats_payload") or {}
            actual = fantasy_points(payload, fields)
            digest = sha256_of(payload)
            team_changed = predicted_team is not None and row.get("team_id") != predicted_team
            if actual is None:
                out.append(ResultRecord(**base, status="MISSING_SCORING_INPUT", participated=True,
                    team_changed=team_changed, payload_sha256=digest))
                continue
            predicted = base["predicted_fp"]
            error = actual - predicted if predicted is not None else None
            earlier = prior.get(base["prediction_id"])
            status = "MATCHED"
            previous_fp = None
            if earlier is not None and earlier.payload_sha256 != digest:
                status, previous_fp = "STAT_CORRECTION_DETECTED", earlier.actual_fp
            out.append(ResultRecord(**base, status=status, actual_fp=actual, error=error,
                abs_error=abs(error) if error is not None else None,
                squared_error=error * error if error is not None else None, participated=True,
                team_changed=team_changed, payload_sha256=digest, previous_actual_fp=previous_fp,
                detail=cross_note.lstrip("; ")))
            continue
        if not predicted_team:
            out.append(ResultRecord(**base, status="IDENTITY_MISMATCH",
                detail="snapshot has no team: participation cannot be inferred (never DNP)"))
            continue
        if predicted_team not in teams:
            out.append(ResultRecord(**base, status="TEAM_CHANGE", detail="player's predicted team is not in this game"))
            continue
        team_logs = [row for row in game_logs if row.get("team_id") == predicted_team]
        if not team_logs:
            out.append(ResultRecord(**base, status="MISSING_BOX_SCORE", detail="no logs for the team in this game"))
            continue
        out.append(ResultRecord(**base, status="DNP", participated=False,
            detail="team Final game has logs but none for this player: participation, not a production error"))
    return out


def summarize(records: Iterable[ResultRecord]) -> dict[str, Any]:
    records = list(records)
    matched = [r for r in records if r.status in {"MATCHED", "STAT_CORRECTION_DETECTED"} and r.error is not None]
    dnp = [r for r in records if r.status == "DNP"]
    expected = [abs(r.error) for r in matched if r.availability_included]
    expected += [abs(0.0 - r.predicted_fp) for r in dnp if r.availability_included and r.predicted_fp is not None]
    counts: dict[str, int] = {}
    for r in records:
        counts[r.status] = counts.get(r.status, 0) + 1
    return {"records": len(records), "status_counts": dict(sorted(counts.items())),
        "conditional_production": {"n": len(matched),
            "mae": sum(r.abs_error for r in matched) / len(matched) if matched else None,
            "bias": sum(r.error for r in matched) / len(matched) if matched else None},
        "participation": {"appeared": sum(1 for r in records if r.participated is True), "dnp": len(dnp)},
        "expected_value": {"n": len(expected), "mae": sum(expected) / len(expected) if expected else None,
            "note": "only predictions whose availability assumption was included in expected points"},
        "stat_corrections": sum(1 for r in records if r.status == "STAT_CORRECTION_DETECTED"),
        "source_identity": {"cross_extract": sum(1 for r in records if r.cross_extract is True),
            "same_extract": sum(1 for r in records if r.cross_extract is False),
            "unknown": sum(1 for r in records if r.cross_extract is None)}}


__all__ = ["ResultRecord", "SOURCE", "match_results", "summarize", "date"]
