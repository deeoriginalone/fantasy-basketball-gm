"""V2.3.3.2 Phase B - result completeness gate (owner prompt section 7; resolves V2.3.3.1 DQ F11).

A game's actual results may be scored only when the game's completeness is PROVEN from persisted evidence:

  * counting regular-season game (the canonical `game_eligibility.counts_for_fantasy_regular_season`, 002 only);
  * verified Final status from the canonical `services.nba.game_status.classify_game_status` over the persisted
    ScheduleLeagueV2 payload (gameStatus 3 + "Final"/"Final/OT[n]" + postponedStatus "N"); the nba_games.game_status
    column must agree with the payload text; postponed / cancelled are explicit states;
  * verified game identity: payload gameId and both team ids equal the row; verified tipoff (capture.verify_tipoff);
  * both teams' box scores present and reconciled with the source team scores (sum of PTS == team score) and with the
    regulation/overtime minutes (sum of MIN == 5 x (48 + 5 x OT) within a FIXED per-side bound of 3 minutes -
    Fix Round 1, DQ M1: the earlier 0.5 minute per log row let a whole short appearance vanish; 3 is the largest
    deviation DQ observed over 952 real reconciled sides (0:431, 1:415, 2:96, 3:10 - integer-rounded MIN per
    player), so the bound rejects no real side and accepts no missing appearance of 4+ minutes. The side's
    deviation is recorded; a DNP is only ever inferred from a side whose deviation is exactly 0);
  * every Yahoo scoring component with a non-zero league weight (plus MIN) present on every log row, a finite,
    non-boolean, non-negative number - missing is never zero, and a missing log is never a DNP;
  * no duplicate player rows, no log for a team outside the game, log dates equal to the game date, stats TEAM_ID
    (when present) equal to the log team, every log imported after the verified tipoff and no later than the
    observation instant.

Anything else is RESULT COMPLETENESS UNVERIFIED (or NOT FINAL / POSTPONED / CANCELLED / NOT A COUNTING GAME) and is
not scored. `result_sha256` versions the game's box score so a stat correction is a new result version - predictions
are never rewritten. Read-only: no database, network or provider access.
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Any, Iterable, Mapping

from app.learning import capture as cap
from app.learning import dataset as ds
from app.services.nba import game_eligibility
from app.services.nba.game_status import classify_game_status

POLICY_VERSION = "v2332-result-completeness-2"

COMPLETE = "RESULT COMPLETE"
UNVERIFIED = "RESULT COMPLETENESS UNVERIFIED"
NOT_FINAL = "NOT FINAL"
POSTPONED = "POSTPONED"
CANCELLED = "CANCELLED"
NOT_COUNTING = "NOT A COUNTING REGULAR-SEASON GAME"
STATES = (COMPLETE, UNVERIFIED, NOT_FINAL, POSTPONED, CANCELLED, NOT_COUNTING)

REGULATION_MINUTES = 48
OVERTIME_MINUTES = 5
PLAYERS_ON_COURT = 5
# DQ 17 M1 evidence: max |sum(MIN) - 5 x (48 + 5 x OT)| = 3 over 952 reconciled real sides.
MINUTES_TOLERANCE_PER_SIDE = 3
_FINAL_TEXT = re.compile(r"Final(?:/OT([0-9]*))?")


def _instant(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    return value if math.isfinite(value) and value >= 0 else None


def _score(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _overtimes(text: str) -> int:
    match = _FINAL_TEXT.fullmatch(text)
    if match is None or "/OT" not in text:
        return 0
    return int(match.group(1)) if match.group(1) else 1


def required_components(fields: Mapping[str, float]) -> list[str]:
    if not fields:
        raise ValueError("league scoring fields are required (no scoring formula without league settings)")
    return sorted(k for k, v in fields.items() if v)


def _result(game: Mapping[str, Any], state: str, reasons: list[str], **extra: Any) -> dict[str, Any]:
    out = {"policy_version": POLICY_VERSION, "game_id": str(game.get("game_id")),
        "game_date": str(game.get("game_date"))[:10], "state": state, "reasons": reasons, "status": None,
        "tipoff_utc": None, "required_components": [], "sides": {}, "result_sha256": None, "overtimes": None}
    out.update(extra)
    return out


def _side(team: str, score: int | None, rows: list[Mapping[str, Any]], required: list[str], game_date: str,
        expected_minutes: int, tipoff: datetime | None, observed: datetime) -> dict[str, Any]:
    reasons: list[str] = []
    if not rows:
        reasons.append(f"no box-score logs for team {team} (missing log is never a DNP or zero)")
    players: set[str] = set()
    points = 0.0
    minutes = 0.0
    for row in rows:
        player = str(row.get("nba_player_id"))
        if player in players:
            reasons.append(f"duplicate log rows for player {player}")
        players.add(player)
        if str(row.get("game_date"))[:10] != game_date:
            reasons.append(f"player {player}: log date {str(row.get('game_date'))[:10]} differs from {game_date}")
        stats = row.get("stats_payload")
        if not isinstance(stats, Mapping):
            reasons.append(f"player {player}: stats payload missing")
            continue
        if "TEAM_ID" in stats and stats.get("TEAM_ID") is not None and str(stats["TEAM_ID"]) != team:
            reasons.append(f"player {player}: stats TEAM_ID {stats['TEAM_ID']} differs from log team {team}")
        for component in required + ["MIN"]:
            if component not in stats:
                reasons.append(f"player {player}: {component} missing (missing is not zero)")
                continue
            value = _number(stats[component])
            if value is None:
                reasons.append(f"player {player}: {component} invalid ({stats[component]!r}: must be a finite "
                    "non-negative number)")
                continue
            if component == "PTS":
                points += value
            if component == "MIN":
                minutes += value
        if "PTS" not in required and _number(stats.get("PTS")) is not None:
            points += float(stats["PTS"])
        stamp = _instant(row.get("imported_at"))
        if stamp is None:
            reasons.append(f"player {player}: imported_at missing or not a timezone-aware instant")
        elif tipoff is not None and stamp <= tipoff:
            reasons.append(f"player {player}: imported {row.get('imported_at')} at or before the tipoff")
        elif stamp > observed:
            reasons.append(f"player {player}: imported {row.get('imported_at')} after the observation instant")
    if score is None:
        reasons.append(f"team {team}: source score missing or not a non-negative integer")
    elif rows and points != score:
        reasons.append(f"team {team}: sum of player points {points:g} != team score {score} (a scorer's log is "
            "missing or wrong)")
    deviation = abs(minutes - expected_minutes) if rows else None
    if rows and deviation > MINUTES_TOLERANCE_PER_SIDE:
        reasons.append(f"team {team}: sum of player minutes {minutes:g} != {expected_minutes} by {deviation:g} "
            f"(more than the {MINUTES_TOLERANCE_PER_SIDE}-minute per-side bound: an appearance is missing or extra)")
    return {"team_id": team, "score": score, "points_sum": points, "minutes_sum": minutes,
        "expected_minutes": expected_minutes, "minutes_deviation": deviation,
        "log_rows": len(rows), "complete": not reasons, "reasons": reasons}


def assess_game(game: Mapping[str, Any], logs: Iterable[Mapping[str, Any]], fields: Mapping[str, float], *,
        observed_at: str) -> dict[str, Any]:
    required = required_components(fields)
    observed = _instant(observed_at)
    if observed is None:
        raise ValueError("observed_at must be a timezone-aware instant")
    game_id = str(game.get("game_id"))
    game_date = str(game.get("game_date"))[:10]
    if not game_eligibility.counts_for_fantasy_regular_season(game_id):
        return _result(game, NOT_COUNTING, [f"game {game_id} is not a counting regular-season (002) game"])
    column = game.get("game_status")
    payload = game.get("source_payload")
    if not isinstance(payload, Mapping) or not payload:
        if ds.is_final(column):
            return _result(game, UNVERIFIED, ["nba_games.game_status says Final but the source payload is missing: "
                "the Final status cannot be verified"])
        return _result(game, NOT_FINAL, [f"no source payload; game_status {column!r}"])
    text = payload.get("gameStatusText")
    if not isinstance(column, str) or not isinstance(text, str) or column.strip() != text.strip():
        return _result(game, UNVERIFIED, [f"game_status column {column!r} disagrees with payload text {text!r}"])
    evidence = classify_game_status(payload.get("gameStatus"), text, payload.get("postponedStatus"))
    extra = {"status": evidence.state, "required_components": required}
    if evidence.state == "POSTPONED":
        return _result(game, POSTPONED, [evidence.reason], **extra)
    if evidence.state == "CANCELLED":
        return _result(game, CANCELLED, [evidence.reason], **extra)
    if evidence.state != "FINAL":
        return _result(game, NOT_FINAL, [evidence.reason], **extra)
    reasons: list[str] = []
    if str(payload.get("gameId")) != game_id:
        reasons.append(f"payload gameId {payload.get('gameId')!r} differs from the row {game_id}")
    home, away = str(game.get("home_team_id")), str(game.get("away_team_id"))
    if str(payload.get("homeTeam_teamId")) != home or str(payload.get("awayTeam_teamId")) != away:
        reasons.append("payload team ids differ from the row's home/away team ids")
    tip = cap.verify_tipoff({**payload, "gameStatusText": ""}, game_date)
    tipoff = _instant(tip.get("tipoff_utc")) if tip["status"] == cap.VERIFIED else None
    if tipoff is None:
        reasons.append("tipoff unverified: " + "; ".join(tip.get("reasons") or ["no tipoff"]))
    elif observed <= tipoff:
        reasons.append("observation instant is not after the tipoff")
    overtimes = _overtimes(text.strip())
    expected_minutes = PLAYERS_ON_COURT * (REGULATION_MINUTES + OVERTIME_MINUTES * overtimes)
    game_logs = [r for r in logs if str(r.get("game_id")) == game_id]
    foreign = sorted({str(r.get("team_id")) for r in game_logs} - {home, away})
    if foreign:
        reasons.append(f"logs for teams not in the game: {', '.join(foreign)}")
    sides = {}
    for team, key in ((home, "homeTeam_score"), (away, "awayTeam_score")):
        rows = [r for r in game_logs if str(r.get("team_id")) == team]
        sides[team] = _side(team, _score(payload.get(key)), rows, required, game_date, expected_minutes, tipoff,
            observed)
    for team, side in sides.items():
        if not side["complete"]:
            reasons.append(f"team {team} box score incomplete")
    digest = ds.sha256_of(sorted(([str(r.get("nba_player_id")), str(r.get("team_id")), r.get("stats_payload")]
        for r in game_logs), key=lambda x: (x[1], x[0], ds.sha256_of(x[2]))))
    return _result(game, UNVERIFIED if reasons else COMPLETE, reasons, status=evidence.state,
        tipoff_utc=tipoff.isoformat() if tipoff else None, required_components=required, sides=sides,
        result_sha256=digest, overtimes=overtimes)


def assess_games(games: Iterable[Mapping[str, Any]], logs: Iterable[Mapping[str, Any]],
        fields: Mapping[str, float], *, observed_at: str) -> dict[str, dict[str, Any]]:
    required_components(fields)
    logs = list(logs)
    by_id: dict[str, list[Mapping[str, Any]]] = {}
    for game in games:
        by_id.setdefault(str(game.get("game_id")), []).append(game)
    out = {}
    for game_id, rows in sorted(by_id.items()):
        if len(rows) > 1:
            out[game_id] = _result(rows[0], UNVERIFIED, [f"{len(rows)} duplicate game rows for {game_id}"])
            continue
        out[game_id] = assess_game(rows[0], logs, fields, observed_at=observed_at)
    return out


__all__ = ["POLICY_VERSION", "COMPLETE", "UNVERIFIED", "NOT_FINAL", "POSTPONED", "CANCELLED", "NOT_COUNTING", "STATES",
    "assess_game", "assess_games", "required_components"]
