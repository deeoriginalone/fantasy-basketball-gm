"""V2.3.3.2 synthetic fixtures (no test functions here; shared by the test_v2332_* modules).

Every game/box score here is SYNTHETIC TEST data. Answers used by the tests are computed by hand in the tests, never
by the code under test. Final games carry the persisted ScheduleLeagueV2 shape that matters (gameStatus 3, "Final",
postponedStatus "N", the two team ids and scores, the Eastern date/time pair and gameDateTimeUTC).
"""

from __future__ import annotations

import copy
from typing import Any

from test_v2331_store_selection import _identity, _select, build
from v232_fixtures import SCORING

from app.learning import dataset as ds

FIELDS = ds.scoring_fields_from_settings(SCORING)
DAY = "2026-12-28"
TIPOFF = "2026-12-29T00:30:00+00:00"
RESULT_IMPORTED = "2026-12-29T06:30:00+00:00"     # after tipoff
OBSERVED = "2026-12-29T07:00:00+00:00"            # extract read after the import
LEAGUE = ds.LEAGUE_KEY


def box(pts=0, reb=0, ast=0, blk=0, stl=0, tov=0, minutes=30, **extra) -> dict[str, Any]:
    payload = {"PTS": pts, "REB": reb, "AST": ast, "BLK": blk, "STL": stl, "TOV": tov, "MIN": minutes}
    payload.update(extra)
    return payload


def final_payload(game_id: str, home: str, away: str, home_score, away_score, *, text="Final", code=3,
        postponed="N") -> dict[str, Any]:
    return {"gameId": game_id, "gameStatus": code, "gameStatusText": text, "postponedStatus": postponed,
        "homeTeam_teamId": home, "awayTeam_teamId": away, "homeTeam_score": home_score, "awayTeam_score": away_score,
        "gameDateEst": f"{DAY}T00:00:00Z", "gameTimeEst": "1900-01-01T19:30:00Z",
        "gameTimeUTC": "1900-01-01T00:30:00Z", "gameDateTimeUTC": "2026-12-29T00:30:00Z"}


def log_row(player: str, game_id: str, team: str, payload: dict[str, Any], *, imported_at=RESULT_IMPORTED,
        game_date=DAY) -> dict[str, Any]:
    return {"nba_player_id": player, "game_id": game_id, "season": "2026-27", "season_type": "Regular Season",
        "game_date": game_date, "team_id": team, "stats_payload": dict(payload), "imported_at": imported_at}


def complete_game(game_id: str, home: str, away: str, players: dict[str, tuple[str, dict[str, Any]]], *,
        text="Final", ot=0) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """A Final game whose box score is complete by construction: each side gets the given player rows plus one bench
    row that brings the side's minutes to 5 x (48 + 5 x OT) and adds 2 points; the score is the side's PTS sum."""
    logs, score = [], {home: 0, away: 0}
    minutes = {home: 0, away: 0}
    for player, (team, payload) in players.items():
        logs.append(log_row(player, game_id, team, payload))
        score[team] += payload["PTS"]
        minutes[team] += payload["MIN"]
    for team in (home, away):
        rest = 5 * (48 + 5 * ot) - minutes[team]
        logs.append(log_row(f"BENCH-{team}", game_id, team, box(pts=2, minutes=rest)))
        score[team] += 2
    game = {"game_id": game_id, "season": "2026-27", "game_date": DAY, "game_status": text,
        "home_team_id": home, "away_team_id": away, "imported_at": RESULT_IMPORTED,
        "source_payload": final_payload(game_id, home, away, score[home], score[away], text=text)}
    return game, logs


def scheduled_game(game_id: str, home: str, away: str) -> dict[str, Any]:
    payload = final_payload(game_id, home, away, 0, 0, text="7:30 pm ET", code=1)
    return {"game_id": game_id, "season": "2026-27", "game_date": DAY, "game_status": "7:30 pm ET",
        "home_team_id": home, "away_team_id": away, "imported_at": RESULT_IMPORTED, "source_payload": payload}


def store(tmp_path, *, shadow=True):
    root, registry, _ = build(tmp_path, games=1, shadow=shadow)
    return _select(root, registry)


def champion(chosen) -> list[dict[str, Any]]:
    return sorted((r for r in chosen.records if r["model_id"] == "A"), key=lambda r: r["player_id"])


def teams_of(chosen) -> tuple[str, str, str]:
    rec = champion(chosen)[0]
    home = rec["team_id"] if rec["home"] else rec["opponent_id"]
    away = rec["opponent_id"] if rec["home"] else rec["team_id"]
    return rec["nba_game_id"], home, away


def game_for(chosen, boxes: dict[str, dict[str, Any]], **kw):
    """Complete Final game for the store's one game; `boxes` = player -> box score (players absent = no log)."""
    gid, home, away = teams_of(chosen)
    team = {r["player_id"]: r["team_id"] for r in champion(chosen)}
    return complete_game(gid, home, away, {p: (team[p], b) for p, b in boxes.items()}, **kw)


def with_records(chosen, records):
    return type(chosen)(records=records, provenance=chosen.provenance, evidence_label=chosen.evidence_label)


def identities_for(chosen) -> list[dict[str, Any]]:
    return [{"id": i + 1, "nba_player_id": p} for i, p in enumerate(sorted({r["player_id"] for r in chosen.records}))]


__all__ = ["FIELDS", "DAY", "TIPOFF", "RESULT_IMPORTED", "OBSERVED", "LEAGUE", "box", "final_payload", "log_row",
    "complete_game", "scheduled_game", "store", "champion", "teams_of", "game_for", "with_records", "identities_for",
    "copy", "_identity"]
