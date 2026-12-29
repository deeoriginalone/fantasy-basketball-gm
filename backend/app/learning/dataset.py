"""Frozen game-level dataset built from a read-only JSON extract.

Every Yahoo fantasy point comes from the one canonical formula, `app.features.waivers.production.production`, with
the saved league modifiers mapped exactly as the Waiver Center maps them (`waivers.service.scoring_fields`). Only
counting regular-season games (`services.nba.game_eligibility`) that are Final count. Duplicate (player, game) logs
and duplicate game records are rejected; every other excluded row is counted by reason, never dropped silently.
"""

from __future__ import annotations

import gzip
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any

from app.core.numeric import numeric_value
from app.features.waivers import production as _production
from app.services.nba.game_eligibility import counts_for_fantasy_regular_season

LEAGUE_KEY = "478.l.50505"
SEASON = "2026-27"
PRIOR_SEASON = "2025-26"
REGULAR_SEASON = "Regular Season"
EXTRACT_TABLES = ("games", "logs", "prior_stats", "league_settings", "rosters", "unrostered_pool", "teams",
    "nba_teams", "current_gp_leakage_check_only")
# Only these tables feed models; `current_gp_leakage_check_only` (2026-27 aggregates) is never a model input.
MODEL_INPUT_TABLES = ("games", "logs", "prior_stats", "league_settings")


class DatasetError(ValueError):
    """The extract cannot produce a trustworthy dataset (duplicate identity, unsupported scoring)."""


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str).encode()


def sha256_of(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def load_extract(path: str | Path) -> dict[str, list[dict[str, Any]]]:
    """A directory of `<table>.json` files or a single `.json` / `.json.gz` bundle `{table: rows}`."""
    source = Path(path)
    if source.is_dir():
        return {item.stem: json.loads(item.read_text()) for item in sorted(source.glob("*.json"))}
    raw = source.read_bytes()
    if source.suffix == ".gz":
        raw = gzip.decompress(raw)
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise DatasetError("extract bundle must be a JSON object of tables")
    return data


def _date(value: Any) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def _instant(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace(" ", "T").replace("Z", "+00:00"))


def is_final(status: str | None) -> bool:
    return str(status or "").strip().lower().startswith("final")


def scoring_fields_from_settings(scoring_settings: dict[str, Any]) -> dict[str, float] | None:
    """The Waiver Center's own modifier-to-field mapping (imported lazily: it lives in the service module)."""
    from app.features.waivers.service import scoring_fields
    return scoring_fields(scoring_settings)


def fantasy_points(stats_payload: dict[str, Any], fields: dict[str, float]) -> float | None:
    return _production.production(_production.numeric_stats(stats_payload), fields)


@dataclass(frozen=True)
class GameInfo:
    game_id: str
    game_date: date
    status: str
    home_team_id: str | None
    away_team_id: str | None
    final: bool
    counts: bool


@dataclass(frozen=True)
class PlayerGame:
    player_id: str
    game_id: str
    game_date: date
    team_id: str
    opponent_id: str
    home: bool
    fp: float | None
    minutes: float | None
    stats_payload: dict[str, Any]
    payload_sha256: str
    imported_at: datetime | None
    rest_days: int | None
    back_to_back: bool


@dataclass(frozen=True)
class PriorSeason:
    player_id: str
    season: str
    games_played: int
    mpg: float | None
    fpg: float | None
    base_stats: dict[str, Any]
    imported_at: datetime | None

    @property
    def fp_per_minute(self) -> float | None:
        if self.fpg is None or not self.mpg:
            return None
        return self.fpg / self.mpg


@dataclass
class Dataset:
    rows: tuple[PlayerGame, ...]
    games: dict[str, GameInfo]
    prior: dict[str, PriorSeason]
    fields: dict[str, float]
    exclusions: Counter
    input_version: str
    by_player: dict[str, tuple[PlayerGame, ...]] = field(default_factory=dict)
    by_game: dict[str, tuple[PlayerGame, ...]] = field(default_factory=dict)
    team_games: dict[str, tuple[GameInfo, ...]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        players: dict[str, list[PlayerGame]] = defaultdict(list)
        games: dict[str, list[PlayerGame]] = defaultdict(list)
        for row in self.rows:
            players[row.player_id].append(row)
            games[row.game_id].append(row)
        self.by_player = {key: tuple(value) for key, value in sorted(players.items())}
        self.by_game = {key: tuple(value) for key, value in sorted(games.items())}
        teams: dict[str, list[GameInfo]] = defaultdict(list)
        for info in sorted(self.games.values(), key=lambda g: (g.game_date, g.game_id)):
            if not info.counts:
                continue
            for team in (info.home_team_id, info.away_team_id):
                if team:
                    teams[team].append(info)
        self.team_games = {key: tuple(value) for key, value in sorted(teams.items())}

    def truncated(self, cutoff: date) -> "Dataset":
        """The same dataset with every player-game on or after `cutoff` removed (leakage audit)."""
        return Dataset(rows=tuple(row for row in self.rows if row.game_date < cutoff), games=self.games,
            prior=self.prior, fields=self.fields, exclusions=Counter(self.exclusions), input_version=self.input_version)


def _prior_rows(rows: list[dict[str, Any]], fields: dict[str, float]) -> dict[str, PriorSeason]:
    prior: dict[str, PriorSeason] = {}
    for row in sorted(rows, key=lambda r: str(r.get("nba_player_id"))):
        if row.get("season") != PRIOR_SEASON or row.get("season_type") != REGULAR_SEASON:
            continue
        games = int(row.get("games_played") or 0)
        if games <= 0:
            continue
        player = str(row["nba_player_id"])
        if player in prior:
            raise DatasetError(f"duplicate prior-season row for player {player}")
        base = row.get("base_stats") or {}
        mpg = numeric_value(row.get("minutes_per_game"))
        if mpg is None:
            mpg = numeric_value(base.get("MIN"))
        prior[player] = PriorSeason(player_id=player, season=PRIOR_SEASON, games_played=games, mpg=mpg,
            fpg=fantasy_points(base, fields), base_stats=base, imported_at=_instant(row.get("imported_at")))
    return prior


def build_dataset(extract: dict[str, list[dict[str, Any]]], *, league_key: str = LEAGUE_KEY,
        season: str = SEASON) -> Dataset:
    settings = [row for row in extract.get("league_settings", []) if row.get("league_key") == league_key]
    if len(settings) != 1:
        raise DatasetError(f"expected one saved league_settings row for {league_key}, found {len(settings)}")
    fields = scoring_fields_from_settings(settings[0].get("scoring_settings") or {})
    if not fields:
        raise DatasetError("saved league scoring is not a supported Yahoo points format")
    exclusions: Counter = Counter()
    games: dict[str, GameInfo] = {}
    for row in extract.get("games", []):
        game_id = str(row["game_id"])
        if game_id in games:
            raise DatasetError(f"duplicate game record {game_id}")
        if row.get("season") not in (None, season):
            continue
        games[game_id] = GameInfo(game_id=game_id, game_date=_date(row["game_date"]),
            status=str(row.get("game_status") or ""), home_team_id=row.get("home_team_id"),
            away_team_id=row.get("away_team_id"), final=is_final(row.get("game_status")),
            counts=counts_for_fantasy_regular_season(game_id))
    team_dates: dict[str, list[date]] = defaultdict(list)
    for info in games.values():
        if info.counts:
            for team in (info.home_team_id, info.away_team_id):
                if team:
                    team_dates[team].append(info.game_date)
    for value in team_dates.values():
        value.sort()
    seen: set[tuple[str, str]] = set()
    rows: list[PlayerGame] = []
    for row in extract.get("logs", []):
        player, game_id = str(row["nba_player_id"]), str(row["game_id"])
        key = (player, game_id)
        if key in seen:
            raise DatasetError(f"duplicate player-game log {player} {game_id}")
        seen.add(key)
        if row.get("season") != season:
            exclusions["other_season"] += 1
            continue
        if row.get("season_type") != REGULAR_SEASON or not counts_for_fantasy_regular_season(game_id):
            exclusions["preseason_or_non_counting"] += 1
            continue
        info = games.get(game_id)
        if info is None:
            exclusions["unknown_game"] += 1
            continue
        if not info.final:
            exclusions["non_final_game"] += 1
            continue
        team = str(row.get("team_id") or "")
        if team not in (info.home_team_id, info.away_team_id):
            exclusions["team_not_in_game"] += 1
            continue
        if _date(row["game_date"]) != info.game_date:
            exclusions["game_date_mismatch"] += 1
            continue
        payload = row.get("stats_payload") or {}
        fp = fantasy_points(payload, fields)
        if fp is None:
            exclusions["missing_scoring_input"] += 1
        previous = [d for d in team_dates.get(team, []) if d < info.game_date]
        rest = (info.game_date - previous[-1]).days - 1 if previous else None
        home = team == info.home_team_id
        rows.append(PlayerGame(player_id=player, game_id=game_id, game_date=info.game_date, team_id=team,
            opponent_id=str(info.away_team_id if home else info.home_team_id), home=home, fp=fp,
            minutes=numeric_value(payload.get("MIN")), stats_payload=payload, payload_sha256=sha256_of(payload),
            imported_at=_instant(row.get("imported_at")), rest_days=rest, back_to_back=rest == 0))
    rows.sort(key=lambda r: (r.game_date, r.game_id, r.player_id))
    prior = _prior_rows(extract.get("prior_stats", []), fields)
    version = sha256_of({name: extract.get(name, []) for name in MODEL_INPUT_TABLES})
    return Dataset(rows=tuple(rows), games=games, prior=prior, fields=fields, exclusions=exclusions,
        input_version=f"sha256:{version}")


__all__ = ["Dataset", "DatasetError", "GameInfo", "PlayerGame", "PriorSeason", "build_dataset", "canonical_bytes",
    "fantasy_points", "is_final", "load_extract", "replace", "scoring_fields_from_settings", "sha256_of"]
