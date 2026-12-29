"""Synthetic V2.3.2 extract fixtures with independently known answers (no database, no provider)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

SCORING = {"scoring_type": "headpoint", "categories": [
    {"name": "PTS", "value": 1, "stat_id": "12"}, {"name": "REB", "value": 1.2, "stat_id": "15"},
    {"name": "AST", "value": 1.5, "stat_id": "16"}, {"name": "BLK", "value": 3, "stat_id": "18"},
    {"name": "ST", "value": 3, "stat_id": "17"}, {"name": "TO", "value": -1, "stat_id": "19"}]}
ROSTER_POSITIONS = [{"count": 1, "position": "PG", "is_starting_position": 1},
    {"count": 1, "position": "SG", "is_starting_position": 1}, {"count": 1, "position": "G", "is_starting_position": 1},
    {"count": 1, "position": "SF", "is_starting_position": 1}, {"count": 1, "position": "PF", "is_starting_position": 1},
    {"count": 1, "position": "F", "is_starting_position": 1}, {"count": 2, "position": "C", "is_starting_position": 1},
    {"count": 2, "position": "Util", "is_starting_position": 1}, {"count": 3, "position": "BN", "is_starting_position": 0},
    {"count": 3, "position": "IL", "is_starting_position": 0}]
IMPORTED = "2026-12-28T11:54:00+00:00"


def stats(pts: float = 0, reb: float = 0, ast: float = 0, stl: float = 0, blk: float = 0, tov: float = 0,
        minutes: float = 30, **extra: Any) -> dict[str, Any]:
    payload = {"PTS": pts, "REB": reb, "AST": ast, "STL": stl, "BLK": blk, "TOV": tov, "MIN": minutes}
    payload.update(extra)
    return payload


def fp_stats(fp: float, minutes: float = 30) -> dict[str, Any]:
    """A box score whose Yahoo FP is exactly `fp` (all points)."""
    return stats(pts=fp, minutes=minutes)


def game_id(number: int, season_type_digit: str = "2") -> str:
    return f"00{season_type_digit}26{number:05d}"


def game(number: int, day: date, home: str, away: str, status: str = "Final", digit: str = "2") -> dict[str, Any]:
    return {"game_id": game_id(number, digit), "season": "2026-27", "game_date": day.isoformat(), "game_status": status,
        "home_team_id": home, "away_team_id": away, "imported_at": IMPORTED}


def log(player: str, game_row: dict[str, Any], team: str, payload: dict[str, Any],
        season_type: str = "Regular Season", game_date: str | None = None) -> dict[str, Any]:
    return {"nba_player_id": player, "game_id": game_row["game_id"], "season": "2026-27", "season_type": season_type,
        "game_date": game_date or game_row["game_date"], "team_id": team, "stats_payload": payload,
        "imported_at": IMPORTED}


def prior(player: str, fpg_points: float, games: int = 60, mpg: float = 30.0) -> dict[str, Any]:
    return {"nba_player_id": player, "season": "2025-26", "season_type": "Regular Season", "games_played": games,
        "minutes_per_game": mpg, "base_stats": {"PTS": fpg_points, "REB": 0, "AST": 0, "STL": 0, "BLK": 0, "TOV": 0,
            "MIN": mpg, "GP": games}, "imported_at": IMPORTED}


def extract(games: list[dict], logs: list[dict], priors: list[dict] | None = None,
        rosters: list[dict] | None = None, pool: list[dict] | None = None,
        scoring: dict[str, Any] | None = None) -> dict[str, list[dict[str, Any]]]:
    return {"games": games, "logs": logs, "prior_stats": priors or [],
        "league_settings": [{"league_key": "478.l.50505", "scoring_settings": scoring or SCORING,
            "roster_positions": ROSTER_POSITIONS, "imported_at": IMPORTED}],
        "rosters": rosters or [], "unrostered_pool": pool or [], "teams": [], "nba_teams": [],
        "current_gp_leakage_check_only": []}


def daily_league(start: date, days: int, teams: tuple[str, ...] = ("T1", "T2", "T3", "T4"),
        players_per_team: int = 3, base_fp: float = 20.0, seed: int = 7) -> dict[str, list[dict[str, Any]]]:
    """A deterministic league: every team plays every day (pairs rotate), each player has a stable level with a
    deterministic pattern, so every model has evidence and the answer of any metric is reproducible."""
    import random
    rng = random.Random(seed)
    games_rows, logs_rows, priors = [], [], []
    number = 1
    levels = {f"{team}P{index}": base_fp + 6 * index + rng.random() * 4 for team in teams
        for index in range(players_per_team)}
    for player, level in levels.items():
        if not player.endswith("P2"):
            priors.append(prior(player, round(level - 2, 1)))
    for offset in range(days):
        day = start + timedelta(days=offset)
        order = list(teams[offset % len(teams):] + teams[:offset % len(teams)])
        for home, away in zip(order[0::2], order[1::2]):
            row = game(number, day, home, away)
            number += 1
            games_rows.append(row)
            for team in (home, away):
                for index in range(players_per_team):
                    player = f"{team}P{index}"
                    if (offset + index) % 5 == 4:
                        continue  # deterministic DNP
                    value = round(levels[player] + rng.uniform(-8, 8), 1)
                    minutes = round(24 + 3 * index + rng.uniform(-4, 4), 1)
                    logs_rows.append(log(player, row, team, fp_stats(value, minutes)))
    return extract(games_rows, logs_rows, priors)
