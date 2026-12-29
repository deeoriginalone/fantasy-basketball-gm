"""Synthetic V2.3.3 fixtures with independently known answers (no database, no provider, no real player outcomes)."""

from __future__ import annotations

from datetime import date
from typing import Any

from v232_fixtures import IMPORTED, daily_league, game, game_id  # noqa: F401  (re-exported for V2.3.3 tests)

EXTRACT_READ_AT = "2026-12-28T22:40:00+00:00"   # after IMPORTED (11:54Z), the evidence cutoff of a capture
CREATED_AT = "2026-12-28T22:45:00+00:00"        # Monday 14:45 Pacific
TIPOFF_UTC = "2026-12-29T00:30:00+00:00"        # 7:30 pm ET (EST = UTC-5) on 2026-12-28 -> 00:30Z on 12-29


def tipoff_payload(date_est: str = "2026-12-28", time_est: str = "19:30", time_utc: str = "00:30",
        datetime_utc: str | None = "2026-12-29T00:30:00Z", status_text: str = "7:30 pm ET") -> dict[str, Any]:
    payload: dict[str, Any] = {"gameStatusText": status_text}
    if date_est is not None:
        payload["gameDateEst"] = f"{date_est}T00:00:00Z"
    if time_est is not None:
        payload["gameTimeEst"] = f"1900-01-01T{time_est}:00Z"
    if time_utc is not None:
        payload["gameTimeUTC"] = f"1900-01-01T{time_utc}:00Z"
    if datetime_utc is not None:
        payload["gameDateTimeUTC"] = datetime_utc
    return payload


def schedule_row(number: int, day: date, home: str, away: str, payload: dict[str, Any] | None,
        status: str = "7:30 pm ET", imported_at: str = IMPORTED) -> dict[str, Any]:
    row = game(number, day, home, away, status=status)
    row["imported_at"] = imported_at
    return {**row, "tipoff_payload": payload}


def error_rows(n: int, *, model: str = "A", bias: float = 0.0, spread: float = 4.0, player_prefix: str = "P",
        players: int = 40, start: date = date(2026, 12, 1), seed: int = 11) -> list[dict[str, Any]]:
    """Deterministic evaluated rows: actual = predicted + bias + symmetric noise of fixed magnitude (mean 0)."""
    import random
    rng = random.Random(seed)
    rows = []
    for i in range(n):
        predicted = 20.0 + (i % 7)
        noise = spread if i % 2 == 0 else -spread
        noise += rng.choice((-0.5, 0.5)) if i % 4 < 2 else 0.0
        rows.append({"prediction_id": f"{model}-{i}", "model": model, "player_id": f"{player_prefix}{i % players}",
            "game_id": game_id(i + 1), "game_date": start.isoformat(), "window": 4 + (i % 5),
            "predicted": predicted, "actual": predicted + bias + noise, "current_games": 3 + (i % 20),
            "team_id": "T1", "opponent_id": "T2", "home": (i // 2) % 2 == 0, "rest_days": i % 3,
            "actual_minutes": 20.0 + (i % 10), "pre_cutoff_mean_minutes": None, "interval80": [-8.0, 8.0]})
    # make the symmetric noise exactly mean-zero (independent answer: mean error == bias)
    total = sum(r["actual"] - r["predicted"] - bias for r in rows)
    rows[-1]["actual"] -= total
    return rows


def capture_record(player: str, game_row: dict[str, Any], *, predicted: float = 20.0, team: str | None = "T1",
        model: str = "A", classification: str = "GENUINE PREGAME", tipoff: str | None = TIPOFF_UTC,
        prediction_id: str | None = None) -> dict[str, Any]:
    """The fields of a V2.3.3 capture record that the outcome observer reads (synthetic)."""
    return {"prediction_id": prediction_id or f"{model}-{player}-{game_row['game_id']}", "model_id": model,
        "model_version": f"model-{model}", "classification": classification, "player_id": player,
        "nba_game_id": game_row["game_id"], "nba_game_date": game_row["game_date"], "scheduled_tipoff": tipoff,
        "expected_fantasy_points": predicted, "expected_minutes": None, "team_id": team,
        "input_version": "sha256:capture", "evidence_cutoff": EXTRACT_READ_AT,
        "participation_assumption": {"included_in_expected_points": False}}


def yahoo_membership(league: dict[str, list[dict[str, Any]]], *, as_of: str = IMPORTED,
        status_as_of: str = IMPORTED) -> dict[str, dict[str, Any]]:
    """Fix Round 1 (DQ C2): synthetic Yahoo identity/availability rows that agree with each player's last-log team."""
    last: dict[str, tuple[str, str]] = {}
    for row in league["logs"]:
        if row["nba_player_id"] not in last or row["game_date"] >= last[row["nba_player_id"]][0]:
            last[row["nba_player_id"]] = (row["game_date"], row["team_id"])
    return {player: {"team": team, "as_of": as_of, "status": None, "status_as_of": status_as_of,
        "source": "synthetic player_identity + league players"} for player, (_day, team) in sorted(last.items())}
