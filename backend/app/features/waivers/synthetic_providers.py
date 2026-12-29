"""V2.3.3.5A preview-only synthetic providers for the refresh coordinator (no network, deterministic).

Enabled only by ``FBGM_SYNTHETIC_PROVIDERS=1`` at application startup, and refused (RuntimeError: the app does not
start) when any Yahoo/OAuth/token credential setting is non-empty, the scenario is unknown or (Fix Round 1, B3) the
database holds any ``yahoo_credentials`` row (a database a real Yahoo account was ever connected to is not a preview
database). GET /api/v1/matchup/refresh reports ``controls.synthetic_providers`` while active. When installed:

* ``SyntheticYahooClient`` answers the exact read paths the existing importers request (game discovery, user leagues,
  league settings/teams, paged league players, team rosters) by replaying the rows already persisted for the
  configured league (League / LeagueSettings / Team / LeaguePlayer / RosterEntry ``source_payload``). Nothing is
  invented: an unknown path or league is a 502. It is still wrapped by ``GuardedYahooClient`` (practice league and
  transaction paths refused) and exposes only ``get_json``.
* ``SyntheticNbaSource`` replays persisted NbaTeam / NbaPlayer / NbaGame / PlayerGameLog / NbaPlayerSeasonStats rows
  through the same method contract as the real NBA client.
* The coordinator's ``access_token_provider`` returns a constant placeholder, so the stored OAuth token is never read,
  refreshed or decrypted, and the placeholder is never sent anywhere (no request leaves the process).

Scenarios: ``ok`` | ``yahoo_429`` (single 429, no retry) | ``nba_504`` | ``yahoo_malformed``.
The manual import routes are refused while this is active (owner_auth.refuse_while_synthetic).
"""
from __future__ import annotations

import asyncio
import copy
import logging
import re
from datetime import date
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.owner_auth import credentials_present
from app.features.leagues.models import League, LeagueSettings, Team
from app.features.nba.models import NbaGame, NbaPlayer, NbaPlayerSeasonStats, NbaTeam, PlayerGameLog
from app.features.players.models import LeaguePlayer, RosterEntry
from app.services.nba.client import NbaDataSourceError
from app.services.yahoo.client import YahooTransientError
from app.services.yahoo.players import ROSTER_PLAYER_SUBRESOURCES

logger = logging.getLogger("uvicorn.error")
SCENARIOS = ("ok", "yahoo_429", "nba_504", "yahoo_malformed")
SYNTHETIC_TOKEN = "synthetic-preview-placeholder"
_PLAYERS_PATH = re.compile(r"^league/(?P<league>[^/]+)/players;start=(?P<start>\d+);count=(?P<count>\d+)$")
_NO_RECORD = "Synthetic provider has no recorded response for this request"


class SyntheticProviderStatus(Exception):
    """The simulated provider status carried as the cause of a provider error (mapped like a real one)."""

    def __init__(self, status_code: int):
        self.status_code = status_code
        super().__init__(f"synthetic provider status {status_code}")


def _validated_scenario(settings: Settings) -> str:
    """Settings-only refusal (no I/O): real credential settings or an unknown scenario."""
    present = credentials_present(settings)
    if present:
        raise RuntimeError("FBGM_SYNTHETIC_PROVIDERS refused: real credential settings are configured ("
            + ", ".join(name.upper() for name in present) + "); synthetic providers are preview-only.")
    scenario = (settings.synthetic_scenario or "").strip()
    if scenario not in SCENARIOS:
        raise RuntimeError(f"FBGM_SYNTHETIC_SCENARIO must be one of {', '.join(SCENARIOS)}.")
    return scenario


async def stored_yahoo_credentials(engine: Any) -> int:
    """Rows in yahoo_credentials (0 when the table does not exist yet). Never reads the token columns."""
    async with engine.connect() as connection:
        if await connection.scalar(text("SELECT to_regclass('public.yahoo_credentials') IS NULL")):
            return 0
        return int(await connection.scalar(text("SELECT count(*) FROM public.yahoo_credentials")) or 0)


async def activate_synthetic_providers(settings: Settings, coordinator: Any, engine: Any) -> bool:
    """Startup entry point: settings checks, then the stored-credential database check, then install.
    False (nothing changed, no database access) when disabled; RuntimeError (nothing installed) when refused."""
    if not settings.synthetic_providers:
        return False
    _validated_scenario(settings)
    if await stored_yahoo_credentials(engine):
        raise RuntimeError("FBGM_SYNTHETIC_PROVIDERS refused: the database holds stored Yahoo credentials "
            "(yahoo_credentials is not empty); synthetic providers run only against a preview database.")
    return install_synthetic_providers(settings, coordinator)


def install_synthetic_providers(settings: Settings, coordinator: Any) -> bool:
    """Install the synthetic providers on ``coordinator`` when enabled. False (nothing changed) when disabled.
    Settings checks only; the application starts through activate_synthetic_providers (adds the database check)."""
    if not settings.synthetic_providers:
        return False
    scenario = _validated_scenario(settings)
    database_url = settings.database_url
    coordinator.yahoo_client_factory = lambda: SyntheticYahooClient(coordinator, scenario)
    coordinator.nba_source_factory = lambda: SyntheticNbaSource(database_url, scenario)
    coordinator.access_token_provider = lambda: SYNTHETIC_TOKEN
    logger.warning("synthetic providers ACTIVE (preview only) scenario=%s; no provider network calls will be made", scenario)
    return True


def _copy(value: Any) -> Any:
    return copy.deepcopy(value)


class SyntheticYahooClient:
    """Read-only replay of the persisted Yahoo snapshot of the configured league."""

    def __init__(self, coordinator: Any, scenario: str) -> None:
        self._coordinator = coordinator
        self._scenario = scenario
        self._snapshot: dict[str, Any] | None = None

    async def get_json(self, path: str, access_token: str) -> dict:
        if self._scenario == "yahoo_429":
            raise HTTPException(status_code=502, detail="Yahoo Fantasy API is temporarily unavailable") \
                from YahooTransientError(429)
        if self._scenario == "yahoo_malformed":
            return {"fantasy_content": {"unexpected": []}}
        snap = await self._load()
        league_key, game_key = snap["league_key"], snap["game_key"]
        if path == "games;game_codes=nba":
            return {"fantasy_content": {"games": {"0": {"game": [{"game_key": game_key, "game_code": "nba",
                "season": str(snap["season"] or ""), "is_current_game": 1}]}, "count": 1}}}
        if path == f"users;use_login=1/games;game_keys={game_key}/leagues":
            return {"fantasy_content": {"users": {"0": {"user": [{"games": {"0": {"game": [{"game_key": game_key},
                {"leagues": {"0": {"league": [_copy(snap["league"])]}, "count": 1}}]}, "count": 1}}]}, "count": 1}}}
        if path == f"league/{league_key}/settings":
            return _copy(snap["settings"])
        if path == f"league/{league_key}/teams":
            teams = {str(index): {"team": _copy(team)} for index, team in enumerate(snap["teams"])}
            return {"fantasy_content": {"league": [_copy(snap["league"]), {"teams": {**teams, "count": len(teams)}}]}}
        match = _PLAYERS_PATH.match(path)
        if match and match["league"] == league_key:
            start, count = int(match["start"]), int(match["count"])
            page = snap["players"][start:start + count]
            players = {str(index): {"player": _copy(player)} for index, player in enumerate(page)}
            return {"fantasy_content": {"league": [_copy(snap["league"]), {"players": {**players, "count": len(page)}}]}}
        if path.startswith("team/") and path.endswith("/roster"):
            team_key = path[len("team/"):-len("/roster")]
            if team_key in snap["rosters"]:
                entries = snap["rosters"][team_key]
                players = {str(index): {"player": _copy(entry)} for index, entry in enumerate(entries)}
                return {"fantasy_content": {"team": [[{"team_key": team_key}], {"roster": {"0": {
                    "players": {**players, "count": len(entries)}}}}]}}
        raise HTTPException(status_code=502, detail=_NO_RECORD)

    async def _load(self) -> dict[str, Any]:
        if self._snapshot is not None:
            return self._snapshot
        team_key = self._coordinator.settings_provider().waiver_manager_team_key
        league_key = team_key.rsplit(".t.", 1)[0]
        async with self._coordinator.session_factory() as session:
            league = await session.get(League, league_key)
            settings_row = await session.get(LeagueSettings, league_key)
            if league is None or settings_row is None:
                raise HTTPException(status_code=502, detail=_NO_RECORD)
            teams = (await session.scalars(select(Team).where(Team.league_key == league_key)
                .order_by(Team.team_key))).all()
            pool = (await session.scalars(select(LeaguePlayer).where(LeaguePlayer.league_key == league_key)
                .order_by(LeaguePlayer.yahoo_player_id))).all()
            roster = (await session.scalars(select(RosterEntry).where(RosterEntry.league_key == league_key)
                .order_by(RosterEntry.team_key, RosterEntry.id))).all()
            rosters: dict[str, list] = {team.team_key: [] for team in teams}
            for entry in roster:
                payload = _copy(entry.source_payload)
                selected = payload.pop("selected_position", None)
                for key in ROSTER_PLAYER_SUBRESOURCES:
                    payload.pop(key, None)
                if selected is None and entry.roster_position:
                    selected = {"position": entry.roster_position}
                rosters.setdefault(entry.team_key, []).append(
                    [payload] + ([{"selected_position": selected}] if selected is not None else []))
            players = []
            for row in pool:
                payload = _copy(row.source_payload)
                for key in ROSTER_PLAYER_SUBRESOURCES:
                    payload.pop(key, None)
                players.append(payload)
            self._snapshot = {
                "league_key": league_key, "game_key": league.game_key, "season": league.season,
                "league": _copy(league.source_payload), "settings": _copy(settings_row.source_payload),
                "teams": [_copy(team.source_payload) for team in teams], "players": players, "rosters": rosters,
            }
            await session.commit()
        return self._snapshot


class SyntheticNbaSource:
    """Replay of the persisted NBA snapshot with the NBA client's method contract (synchronous; run in a thread)."""

    def __init__(self, database_url: str, scenario: str) -> None:
        self._database_url = database_url
        self._scenario = scenario

    def _fail(self, what: str) -> None:
        if self._scenario == "nba_504":
            raise NbaDataSourceError(f"NBA {what} fetch failed") from SyntheticProviderStatus(504)

    def _rows(self, statement: Any) -> list:
        async def go() -> list:
            engine = create_async_engine(self._database_url, poolclass=NullPool)
            try:
                async with async_sessionmaker(engine, expire_on_commit=False)() as session:
                    return list((await session.execute(statement)).all())
            finally:
                await engine.dispose()
        return asyncio.run(go())

    def fetch_teams(self) -> list[dict]:
        self._fail("team data")
        return [_copy(payload) for (payload,) in self._rows(select(NbaTeam.source_payload).order_by(NbaTeam.nba_team_id))]

    def fetch_players(self, season: str) -> list[dict]:
        self._fail("player data")
        rows = self._rows(select(NbaPlayer.source_payload).order_by(NbaPlayer.nba_player_id))
        return [_copy(payload) for (payload,) in rows if isinstance(payload, dict) and "PERSON_ID" in payload]

    def fetch_schedule(self, season: str) -> list[dict]:
        self._fail("schedule")
        rows = self._rows(select(NbaGame.source_payload).where(NbaGame.season == season).order_by(NbaGame.game_id))
        return [_copy(payload) for (payload,) in rows]

    def fetch_recent_game_logs(self, season: str, start: date, end: date) -> list[dict]:
        self._fail("game log")
        rows = self._rows(select(PlayerGameLog.source_payload).where(PlayerGameLog.season == season,
            PlayerGameLog.game_date >= start, PlayerGameLog.game_date <= end)
            .order_by(PlayerGameLog.game_date, PlayerGameLog.game_id, PlayerGameLog.nba_player_id))
        return [_copy(payload) for (payload,) in rows]

    def fetch_player_season_stats(self, season: str, season_type: str) -> list[dict]:
        self._fail("player season statistics")
        rows = self._rows(select(NbaPlayerSeasonStats, NbaPlayer.player_name, NbaPlayer.team_id,
            NbaPlayer.team_abbreviation).join(NbaPlayer, NbaPlayer.nba_player_id == NbaPlayerSeasonStats.nba_player_id)
            .where(NbaPlayerSeasonStats.season == season, NbaPlayerSeasonStats.season_type == season_type)
            .order_by(NbaPlayerSeasonStats.nba_player_id))
        return [{
            "nba_player_id": stats.nba_player_id, "player_name": name, "team_id": team_id,
            "team_abbreviation": abbreviation, "games_played": stats.games_played,
            "games_started": stats.games_started, "minutes_per_game": stats.minutes_per_game,
            "usage_pct": stats.usage_pct, "base_stats": _copy(stats.base_stats),
            "advanced_stats": _copy(stats.advanced_stats), "source_payload": _copy(stats.source_payload),
        } for stats, name, team_id, abbreviation in rows]
