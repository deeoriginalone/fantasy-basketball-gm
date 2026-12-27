"""Versioned completeness verdict for the persisted NBA regular-season team schedule.

A missing player_schedule row can only mean "no game" when the whole regular-season schedule is proven complete from
persisted data and the player's current NBA team comes from the same import snapshot. The manifest is strict and fails
closed: any anomaly makes it INCOMPLETE with a human-readable reason, and an incomplete manifest never supplies team
games. Pure functions never raise on malformed input; the two loaders issue one SELECT each and never write.
"""

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from types import MappingProxyType
from typing import Any, Iterable, Literal, Mapping

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.features.nba.models import NbaGame, NbaPlayer
from app.services.nba.game_eligibility import counts_for_fantasy_regular_season, fantasy_regular_season_game

SCHEDULE_COMPLETENESS_VERSION = "nba-team-schedule-completeness-v1"
EXPECTED_TEAMS = 30
EXPECTED_GAMES_PER_TEAM = 82
EXPECTED_REGULAR_SEASON_GAMES = 1230

ManifestState = Literal["COMPLETE", "INCOMPLETE"]
_SEASON = re.compile(r"([0-9]{4})-([0-9]{2})")
_EMPTY: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ManifestGame:
    """One persisted nba_games row; values are validated by the manifest, not trusted on construction."""

    game_id: str
    game_date: date
    home_team_id: str | None
    away_team_id: str | None
    imported_at: datetime | None


@dataclass(frozen=True)
class TeamScheduleManifest:
    season: str
    state: ManifestState
    reasons: tuple[str, ...]
    regular_season_games: int
    teams: int
    snapshot_imported_at: datetime | None
    team_games: Mapping[str, Mapping[date, frozenset[str]]] = field(
        default_factory=lambda: MappingProxyType({}), compare=False,
    )

    @property
    def complete(self) -> bool:
        return self.state == "COMPLETE"

    def team_game_ids(self, team_id: Any, day: Any) -> frozenset[str]:
        """The team's regular-season game IDs on `day`; always empty unless the manifest is COMPLETE."""
        if not self.complete:
            return _EMPTY
        try:
            return self.team_games.get(team_id, {}).get(day, _EMPTY)
        except TypeError:
            return _EMPTY


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _season_start_year(season: Any) -> int | None:
    if not isinstance(season, str):
        return None
    match = _SEASON.fullmatch(season)
    if match is None:
        return None
    start, end = int(match.group(1)), int(match.group(2))
    return start if (start + 1) % 100 == end else None


def _team(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def build_team_schedule_manifest(season: Any, rows: Iterable[Any]) -> TeamScheduleManifest:
    """Strict COMPLETE/INCOMPLETE verdict over one season's persisted regular-season (002) games."""
    reasons: list[str] = []
    games: list[ManifestGame] = []
    try:
        candidates = list(rows or [])
    except TypeError:
        candidates = []
        reasons.append("Schedule rows could not be read.")
    for row in candidates:
        game_id = getattr(row, "game_id", None)
        if isinstance(game_id, str) and counts_for_fantasy_regular_season(game_id):
            games.append(ManifestGame(
                game_id, getattr(row, "game_date", None), getattr(row, "home_team_id", None),
                getattr(row, "away_team_id", None), getattr(row, "imported_at", None),
            ))

    distinct_ids = {game.game_id for game in games}
    if len(games) != EXPECTED_REGULAR_SEASON_GAMES or len(distinct_ids) != EXPECTED_REGULAR_SEASON_GAMES:
        reasons.append(
            f"Expected {EXPECTED_REGULAR_SEASON_GAMES} regular-season games; found {len(games)} rows with "
            f"{len(distinct_ids)} distinct game IDs."
        )
    if len(games) != len(distinct_ids):
        reasons.append(f"{len(games) - len(distinct_ids)} duplicate regular-season game row(s).")

    start_year = _season_start_year(season)
    if start_year is None:
        reasons.append(f"Season {season!r} is not a consistent 'YYYY-YY' season; season digits cannot be verified.")
    else:
        digits = f"{start_year % 100:02d}"
        wrong = sorted(game_id for game_id in distinct_ids if game_id[3:5] != digits)
        if wrong:
            reasons.append(f"{len(wrong)} game ID(s) carry season digits that do not match season {season}.")

    numbers = {int(game_id[5:]) for game_id in distinct_ids}
    if numbers != set(range(1, EXPECTED_REGULAR_SEASON_GAMES + 1)):
        missing = len(set(range(1, EXPECTED_REGULAR_SEASON_GAMES + 1)) - numbers)
        extra = len(numbers - set(range(1, EXPECTED_REGULAR_SEASON_GAMES + 1)))
        reasons.append(
            f"Game numbers are not exactly 1..{EXPECTED_REGULAR_SEASON_GAMES} "
            f"({missing} missing, {extra} out of range)."
        )

    invalid_teams = sum(
        1 for game in games
        if _team(game.home_team_id) is None or _team(game.away_team_id) is None
        or game.home_team_id == game.away_team_id
    )
    if invalid_teams:
        reasons.append(f"{invalid_teams} game(s) lack distinct, non-null home and away teams.")
    invalid_dates = sum(1 for game in games if not isinstance(game.game_date, date) or isinstance(game.game_date, datetime))
    if invalid_dates:
        reasons.append(f"{invalid_dates} game(s) lack a valid game date.")

    games_by_team: dict[str, set[str]] = defaultdict(set)
    by_team_date: dict[str, dict[Any, set[str]]] = defaultdict(lambda: defaultdict(set))
    for game in games:
        for team in (_team(game.home_team_id), _team(game.away_team_id)):
            if team is None:
                continue
            games_by_team[team].add(game.game_id)
            try:
                by_team_date[team][game.game_date].add(game.game_id)
            except TypeError:
                pass
    if len(games_by_team) != EXPECTED_TEAMS:
        reasons.append(f"Expected {EXPECTED_TEAMS} teams; found {len(games_by_team)}.")
    wrong_counts = sorted(team for team, ids in games_by_team.items() if len(ids) != EXPECTED_GAMES_PER_TEAM)
    if wrong_counts:
        reasons.append(f"{len(wrong_counts)} team(s) do not play exactly {EXPECTED_GAMES_PER_TEAM} games.")
    doubles = sorted(
        team for team, dates in by_team_date.items() if any(len(ids) > 1 for ids in dates.values())
    )
    if doubles:
        reasons.append(f"{len(doubles)} team(s) play more than once on the same date.")

    snapshot: datetime | None = None
    # Validate before hashing: an unhashable malformed value must become a reason, never a TypeError.
    if any(not isinstance(game.imported_at, datetime) for game in games):
        reasons.append("At least one game has a missing or invalid import timestamp.")
    else:
        utc_stamps = {_utc(game.imported_at) for game in games}
        if len(utc_stamps) != 1:
            reasons.append(f"Games come from {len(utc_stamps)} import timestamps, not one snapshot.")
        else:
            snapshot = games[0].imported_at

    complete = not reasons
    team_games: Mapping[str, Mapping[date, frozenset[str]]] = MappingProxyType({
        team: MappingProxyType({day: frozenset(ids) for day, ids in dates.items()})
        for team, dates in by_team_date.items()
    } if complete else {})
    return TeamScheduleManifest(
        season=season,
        state="COMPLETE" if complete else "INCOMPLETE",
        reasons=tuple(reasons),
        regular_season_games=len(distinct_ids),
        teams=len(games_by_team),
        snapshot_imported_at=snapshot,
        team_games=team_games,
    )


def verify_current_team(
    manifest: TeamScheduleManifest | None,
    team_id: Any,
    roster_status: Any,
    imported_at: Any,
) -> tuple[str | None, str | None]:
    """(verified team, None) only for a status-1 player on a manifest team from the manifest's own snapshot."""
    if manifest is None or not manifest.complete:
        return None, "The NBA team schedule is not verified complete."
    if type(roster_status) is not int or roster_status != 1:
        return None, "The NBA roster status is not the current-roster value 1."
    if _team(team_id) is None or team_id not in manifest.team_games:
        return None, "The NBA team assignment is missing or not a team in the complete schedule."
    snapshot = manifest.snapshot_imported_at
    if not isinstance(imported_at, datetime) or snapshot is None or _utc(imported_at) != _utc(snapshot):
        return None, "The NBA team assignment does not come from the complete schedule's import snapshot."
    return team_id, None


async def load_team_schedule_manifest(session: AsyncSession, season: str) -> TeamScheduleManifest:
    """One SELECT of the season's persisted regular-season games."""
    rows = (await session.execute(
        select(
            NbaGame.game_id,
            NbaGame.game_date,
            NbaGame.home_team_id,
            NbaGame.away_team_id,
            NbaGame.imported_at,
        ).where(NbaGame.season == season, fantasy_regular_season_game(NbaGame.game_id))
    )).all()
    return build_team_schedule_manifest(season, (ManifestGame(*row) for row in rows))


async def load_nba_team_assignments(
    session: AsyncSession,
    nba_ids: Iterable[str],
) -> dict[str, tuple[str | None, int | None, datetime | None]]:
    """One SELECT of current NBA team, roster status and import time; no query for an empty ID set."""
    ids = sorted(set(nba_ids))
    if not ids:
        return {}
    rows = (await session.execute(
        select(NbaPlayer.nba_player_id, NbaPlayer.team_id, NbaPlayer.roster_status, NbaPlayer.imported_at)
        .where(NbaPlayer.nba_player_id.in_(ids))
    )).all()
    return {nba_id: (team_id, roster_status, imported_at) for nba_id, team_id, roster_status, imported_at in rows}
