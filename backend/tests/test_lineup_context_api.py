"""Daily Matchup Command Center backend additions (read-only, additive).

Test IDs: CX (GET /api/v1/lineup/context), GC (display-only game context on lineup assignments),
NC (no change to existing lineup decisions/outputs), DB (PostgreSQL loaders).
"""

import asyncio
import os
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.engine import make_url

import test_lineup_plan as plan_fixture
from app.core.database import get_session
from app.features.lineup import service
from app.features.lineup.contracts import LineupAssignment, LineupContextResponse, LineupGame
from app.features.lineup.router import context_router

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
LEAGUE = plan_fixture.LEAGUE
TEAM = plan_fixture.TEAM
NOW = plan_fixture.NOW
D = plan_fixture.D
NOTE = "Configured analysis team; Yahoo authenticated ownership is not verified."
ADDITIVE_FIELDS = {"nba_team", "games"}


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def first(self):
        return self.rows[0] if self.rows else None

    def all(self):
        return self.rows


class ContextSession:
    def __init__(self, rows):
        self.rows = rows
        self.statements = []

    async def execute(self, statement):
        assert statement.is_select
        self.statements.append(statement)
        return _Result(self.rows)

    def add(self, *_args, **_kwargs):  # pragma: no cover - must never be called
        raise AssertionError("lineup context must not write")


# ---------------------------------------------------------------------------------------------------------------- CX


def test_cx01_context_router_is_get_only_with_versioned_contract():
    methods = {method for route in context_router.routes for method in getattr(route, "methods", set())}
    assert methods == {"GET"}
    route = next(route for route in context_router.routes if route.path == "/api/v1/lineup/context")
    assert route.response_model is LineupContextResponse
    assert LineupContextResponse.model_fields["ownership_verified"].default is False
    assert LineupContextResponse.model_fields["timezone"].default == "America/Los_Angeles"


@pytest.mark.parametrize(
    ("team_key", "league_key"),
    [("478.l.50505.t.9", "478.l.50505"), ("478.l.50505.t.12", "478.l.50505"), ("1.l.2.t.3.t.4", "1.l.2.t.3")],
)
def test_cx02_league_key_is_the_configured_team_prefix(team_key, league_key):
    assert service.configured_league_key(team_key) == league_key


@pytest.mark.parametrize("team_key", ["478.l.50505", ".t.9", "garbage"])
def test_cx03_malformed_configured_team_key_fails_closed(team_key):
    with pytest.raises(HTTPException) as raised:
        service.configured_league_key(team_key)
    assert raised.value.status_code == 409


def test_cx04_context_reads_persisted_names_in_one_select_without_writes():
    session = ContextSession([("Driveway Dudes", "Box Score Bully", "Team Fallback")])
    result = asyncio.run(service.get_lineup_context(session, TEAM, now=NOW))
    assert len(session.statements) == 1 and session.statements[0].is_select
    sql = str(session.statements[0].compile())
    assert "leagues" in sql and "fantasy_teams" in sql and "teams" in sql
    assert result.model_dump() == {
        "league_key": LEAGUE,
        "team_key": TEAM,
        "team_name": "Box Score Bully",
        "league_name": "Driveway Dudes",
        "timezone": "America/Los_Angeles",
        "pacific_today": date(2026, 12, 26),
        "ownership_verified": False,
        "ownership_note": NOTE,
    }


def test_cx05_team_name_falls_back_to_teams_then_null():
    fallback = asyncio.run(service.get_lineup_context(ContextSession([("L", None, "Teams Name")]), TEAM, now=NOW))
    assert fallback.team_name == "Teams Name"
    none = asyncio.run(service.get_lineup_context(ContextSession([("L", None, None)]), TEAM, now=NOW))
    assert none.team_name is None and none.league_name == "L"


def test_cx06_missing_league_returns_null_names_not_an_invented_value():
    result = asyncio.run(service.get_lineup_context(ContextSession([]), TEAM, now=NOW))
    assert (result.league_key, result.team_key, result.team_name, result.league_name) == (LEAGUE, TEAM, None, None)
    assert result.ownership_verified is False


def test_cx07_pacific_today_uses_los_angeles_calendar():
    late = datetime(2026, 12, 27, 7, 59, tzinfo=timezone.utc)  # 23:59 PST on Dec 26
    result = asyncio.run(service.get_lineup_context(ContextSession([]), TEAM, now=late))
    assert result.pacific_today == date(2026, 12, 26)


def test_cx08_endpoint_uses_configured_team_in_one_select(monkeypatch):
    from app.main import app

    monkeypatch.setattr(
        "app.features.lineup.router.get_settings",
        lambda: SimpleNamespace(waiver_manager_team_key="478.l.777.t.3"),
    )
    session = ContextSession([("League 777", "My Team", None)])

    async def fake_session():
        yield session

    app.dependency_overrides[get_session] = fake_session
    try:
        with TestClient(app) as client:
            response = client.get("/api/v1/lineup/context")
            post = client.post("/api/v1/lineup/context")
    finally:
        app.dependency_overrides.pop(get_session, None)
    assert response.status_code == 200
    assert len(session.statements) == 1  # the POST is rejected before any read
    body = response.json()
    assert (body["league_key"], body["team_key"], body["team_name"], body["league_name"]) == (
        "478.l.777", "478.l.777.t.3", "My Team", "League 777",
    )
    assert body["ownership_verified"] is False and body["ownership_note"] == NOTE
    assert body["timezone"] == "America/Los_Angeles"
    date.fromisoformat(body["pacific_today"])
    assert post.status_code == 405


# ---------------------------------------------------------------------------------------------------------------- GC


def _row(nba_id, game_id, day, *, team="T1", home="T1", away="T2", home_abbr="AAA", away_abbr="BBB",
         text="7:00 pm ET", code=1):
    return (nba_id, game_id, day, text, plan_fixture.IMPORTED, code, "N", text, day,
            team, home, away, home_abbr, away_abbr)


def test_gc01_home_and_away_opponent_from_persisted_sides():
    home = service.game_context(service.ScheduleRow(*_row("n", "0022600001", D[0], team="T1")))
    away = service.game_context(service.ScheduleRow(*_row("n", "0022600001", D[0], team="T2")))
    assert (home.home_away, home.opponent, home.home_team, home.away_team) == ("HOME", "BBB", "AAA", "BBB")
    assert (away.home_away, away.opponent) == ("AWAY", "AAA")
    assert home.status_label == "7:00 pm ET" and home.game_date == D[0]


@pytest.mark.parametrize("team", ["T9", None])
def test_gc02_player_team_matching_neither_side_has_no_opponent(team):
    game = service.game_context(service.ScheduleRow(*_row("n", "0022600001", D[0], team=team)))
    assert (game.opponent, game.home_away) == (None, None)
    assert (game.home_team, game.away_team) == ("AAA", "BBB")


def test_gc03_missing_team_abbreviations_stay_null():
    game = service.game_context(service.ScheduleRow(*_row(
        "n", "0022600001", D[0], team="T2", home=None, home_abbr=None, away_abbr=None,
    )))
    assert (game.home_team, game.away_team, game.opponent, game.home_away) == (None, None, None, "AWAY")


def test_gc04_legacy_nine_column_rows_have_no_invented_context():
    game = service.game_context(service.ScheduleRow(*plan_fixture.SCHEDULE[0]))
    assert (game.home_team, game.away_team, game.opponent, game.home_away) == (None, None, None, None)
    assert game.status_label == "7:00 pm ET"


def test_gc05_date_context_filters_window_season_type_collisions_and_duplicates():
    rows = [service.ScheduleRow(*row) for row in [
        _row("nba-1", "0022600002", D[0]),
        _row("nba-1", "0022600001", D[0]),
        _row("nba-1", "0022600001", D[0]),  # duplicate row
        _row("nba-1", "0062600003", D[0]),  # NBA Cup championship / non-regular season
        _row("nba-2", "0022600004", D[0]),  # collision
        _row("nba-x", "0022600005", D[0]),  # not on roster
        _row("nba-1", "0022600006", D[0] - timedelta(days=1)),  # outside window
    ]]
    result = service.date_game_context(
        rows, dates=[D[0]], nba_id_to_internal={"nba-1": 1, "nba-2": 2}, schedule_collision_ids={2},
    )
    assert list(result) == [D[0]]
    assert [game.game_id for game in result[D[0]][1]] == ["0022600001", "0022600002"]
    assert 2 not in result[D[0]]


def test_gc06_schedule_select_is_one_statement_with_outer_joined_team_abbreviations():
    class Capture:
        def __init__(self):
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)
            return _Result([])

    session = Capture()
    asyncio.run(service.load_schedule_rows(session, ["nba-1"], "2026-27", D[0], D[-1]))
    assert len(session.statements) == 1
    sql = str(session.statements[0].compile())
    assert sql.count("LEFT OUTER JOIN nba_teams") == 2
    assert "JOIN nba_games" in sql


def _fixture_rows_with_context():
    teams = {"nba-1": "T1", "nba-2": "T2", "nba-3": "T3", "nba-4": "T4", "nba-5": "T5"}
    rows = []
    for row in plan_fixture.SCHEDULE:
        team = teams[row[0]]
        rows.append((*row, team, team, "TX", f"{team}A", "OPP"))
    return rows


def _context_with_nba_teams():
    context = plan_fixture._context()
    # Copies: the shared plan fixture players must not be mutated.
    context.players = {
        internal_id: SimpleNamespace(**vars(player), nba_team=None if internal_id == 5 else f"T{internal_id}A")
        for internal_id, player in context.players.items()
    }
    return context


def _strip(model):
    data = model.model_dump(mode="json")

    def walk(value):
        if isinstance(value, dict):
            return {key: walk(item) for key, item in value.items() if key not in ADDITIVE_FIELDS}
        if isinstance(value, list):
            return [walk(item) for item in value]
        return value

    return walk(data)


def _run_plan(monkeypatch, schedule, context_factory):
    async def loaded_context(*args):
        return context_factory()

    monkeypatch.setattr(service, "load_context", loaded_context)
    session = plan_fixture.RecordingSession(schedule)
    plan = asyncio.run(service.get_lineup_plan(session, LEAGUE, TEAM, now=NOW))
    daily = asyncio.run(service.get_lineup_analysis(plan_fixture.RecordingSession(schedule), LEAGUE, TEAM, D[0], now=NOW))
    return plan, daily, session


def test_gc07_daily_and_plan_assignments_carry_nba_team_and_games(monkeypatch):
    plan, daily, _session = _run_plan(monkeypatch, _fixture_rows_with_context(), _context_with_nba_teams)
    rows = {row.player_id: row for row in [*daily.recommended_starters, *daily.recommended_bench]}
    assert rows["1"].nba_team == "T1A"
    assert rows["5"].nba_team is None
    game = rows["1"].games[0]
    assert (game.game_id, game.opponent, game.home_away, game.status_label) == (
        "0022600101", "OPP", "HOME", "7:00 pm ET",
    )
    assert all(isinstance(item, LineupGame) for row in rows.values() for item in row.games)
    day0 = {row.player_id: row for row in [*plan.days[0].recommended_starters, *plan.days[0].recommended_bench]}
    assert [g.model_dump() for g in day0["1"].games] == [g.model_dump() for g in rows["1"].games]
    # D[5] only has a non-regular-season row for nba-1: no game is displayed.
    day5 = {row.player_id: row for row in [*plan.days[5].recommended_starters, *plan.days[5].recommended_bench]}
    assert day5["1"].games == []
    # D[4] keeps the in-progress source label verbatim.
    day4 = {row.player_id: row for row in [*plan.days[4].recommended_starters, *plan.days[4].recommended_bench]}
    assert [g.status_label for g in day4["3"].games] == ["Q2 5:12"]


def test_gc08_unknown_schedule_players_have_empty_games_and_null_team(monkeypatch):
    plan, daily, _session = _run_plan(monkeypatch, [], plan_fixture._context)
    for row in [*daily.recommended_starters, *daily.recommended_bench]:
        assert row.games == [] and row.nba_team is None
        assert row.known_scheduled_games is None  # still unknown, never a zero inferred from empty games
    assert all(
        row.games == [] for day in plan.days for row in [*day.recommended_starters, *day.recommended_bench]
    )


def test_gc09_assignment_defaults_keep_older_payloads_valid():
    row = LineupAssignment(player_id="1", player_name="X", slot="BN", status_state="UNKNOWN", schedule_state="UNKNOWN")
    assert row.nba_team is None and row.games == []


# ---------------------------------------------------------------------------------------------------------------- NC


def test_nc01_existing_outputs_are_unchanged_by_game_context(monkeypatch):
    legacy_plan, legacy_daily, legacy_session = _run_plan(monkeypatch, plan_fixture.SCHEDULE, plan_fixture._context)
    plan, daily, session = _run_plan(monkeypatch, _fixture_rows_with_context(), _context_with_nba_teams)
    assert _strip(plan) == _strip(legacy_plan)
    assert _strip(daily) == _strip(legacy_daily)
    assert len(session.statements) == len(legacy_session.statements) == 4
    assert plan.model_version == legacy_plan.model_version
    assert [day.optimization_status for day in plan.days] == [day.optimization_status for day in legacy_plan.days]


def test_nc02_lineup_player_id_is_the_roster_identity_id():
    """The lineup player_id is str(PlayerIdentity.id), the same identity as /api/v1/rosters players[].id."""
    from app.features.players.contracts import RosterPlayerResponse

    assert RosterPlayerResponse.model_fields["id"].annotation is int
    plan_context = plan_fixture._context()
    daily = service.build_plan(plan_context, team_key=TEAM, target_date=D[0], now=NOW)
    ids = {row.player_id for row in [*daily.recommended_starters, *daily.recommended_bench]}
    assert ids == {str(player.player_id) for player in plan_context.players.values()}


# ---------------------------------------------------------------------------------------------------------------- DB


def _engine():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    assert TEST_DATABASE_URL
    assert "test" in (make_url(TEST_DATABASE_URL).database or "").lower()
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database")
def test_db01_schedule_rows_include_team_sides_and_abbreviations_on_postgresql():
    from app.features.nba.models import NbaGame, NbaPlayer, NbaTeam, PlayerSchedule
    from schema_support import create_test_schema, nba_game_ids

    suffix = uuid4().hex[:8]
    home, away = f"dm-{suffix}-h", f"dm-{suffix}-a"
    player = f"dmp-{suffix}"
    season = "2998-99"
    day = date(2998, 11, 1)
    known_id, one_sided_id = nba_game_ids(2)
    imported = datetime(2998, 10, 1, tzinfo=timezone.utc)
    engine, factory = _engine()

    async def scenario():
        async with engine.begin() as connection:
            await create_test_schema(connection)
        try:
            async with factory() as session, session.begin():
                session.add_all([
                    NbaTeam(nba_team_id=home, abbreviation=f"H{suffix[:6]}", full_name="Home", source_payload={}),
                    NbaTeam(nba_team_id=away, abbreviation=f"A{suffix[:6]}", full_name="Away", source_payload={}),
                ])
                await session.flush()
                session.add(NbaPlayer(nba_player_id=player, player_name="P", team_id=away, roster_status=1,
                                      source_payload={}))
                session.add_all([
                    NbaGame(game_id=known_id, season=season, game_date=day, game_status="7:00 pm ET",
                            home_team_id=home, away_team_id=away,
                            source_payload={"gameStatus": 1, "postponedStatus": "N"}, imported_at=imported),
                    NbaGame(game_id=one_sided_id, season=season, game_date=day + timedelta(days=1),
                            game_status="PPD", home_team_id=None, away_team_id=away,
                            source_payload={"gameStatus": 1, "postponedStatus": "Y"}, imported_at=imported),
                ])
                await session.flush()
                session.add_all([
                    PlayerSchedule(nba_player_id=player, game_id=known_id, season=season, game_date=day,
                                   team_id=away, opponent_team_id=home, is_home=False, game_status="7:00 pm ET",
                                   source_payload={}, imported_at=imported),
                    PlayerSchedule(nba_player_id=player, game_id=one_sided_id, season=season,
                                   game_date=day + timedelta(days=1), team_id=away, opponent_team_id=home,
                                   is_home=False, game_status="PPD", source_payload={}, imported_at=imported),
                ])
            async with factory() as session:
                rows = await service.load_schedule_rows(session, [player], season, day, day + timedelta(days=1))
                dirty = bool(session.new or session.dirty or session.deleted)
            return rows, dirty
        finally:
            async with factory() as session, session.begin():
                await session.execute(delete(PlayerSchedule).where(PlayerSchedule.nba_player_id == player))
                await session.execute(delete(NbaPlayer).where(NbaPlayer.nba_player_id == player))
                await session.execute(delete(NbaGame).where(NbaGame.game_id.in_([known_id, one_sided_id])))
                await session.execute(delete(NbaTeam).where(NbaTeam.nba_team_id.in_([home, away])))
            await engine.dispose()

    rows, dirty = asyncio.run(scenario())
    assert not dirty
    by_id = {row.game_id: row for row in rows}
    assert set(by_id) == {known_id, one_sided_id}
    known = service.game_context(by_id[known_id])
    assert (known.home_team, known.away_team, known.opponent, known.home_away) == (
        f"H{suffix[:6]}", f"A{suffix[:6]}", f"H{suffix[:6]}", "AWAY",
    )
    assert known.status_label == "7:00 pm ET"
    # Original columns keep their positions and values.
    assert (by_id[known_id].status_code, by_id[known_id].postponed_status) == (1, "N")
    one_sided = service.game_context(by_id[one_sided_id])
    assert (one_sided.home_team, one_sided.opponent, one_sided.home_away) == (None, None, "AWAY")
    assert one_sided.status_label == "PPD"


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database")
def test_db02_context_reads_persisted_league_and_team_names_on_postgresql():
    from app.features.leagues.models import League, Team
    from app.features.players.models import FantasyTeam
    from schema_support import create_test_schema

    suffix = uuid4().hex[:8]
    league_key = f"999.l.{suffix}"
    team_key = f"{league_key}.t.9"
    missing_team = f"{league_key}.t.10"
    engine, factory = _engine()

    async def scenario():
        async with engine.begin() as connection:
            await create_test_schema(connection)
        try:
            async with factory() as session, session.begin():
                session.add(League(league_key=league_key, game_key="999", league_name="DMCC League", season=2026,
                                   source_payload={}))
                await session.flush()
                session.add(Team(team_key=team_key, league_key=league_key, team_name="Yahoo Team Name",
                                 source_payload={}))
                await session.flush()
                session.add(FantasyTeam(team_key=team_key, league_key=league_key, team_name="Fantasy Team Name",
                                        source_payload={}))
            async with factory() as session:
                found = await service.get_lineup_context(session, team_key, now=NOW)
                absent = await service.get_lineup_context(session, missing_team, now=NOW)
                unknown_league = await service.get_lineup_context(session, f"999.l.none{suffix}.t.1", now=NOW)
                dirty = bool(session.new or session.dirty or session.deleted)
            return found, absent, unknown_league, dirty
        finally:
            async with factory() as session, session.begin():
                await session.execute(delete(FantasyTeam).where(FantasyTeam.league_key == league_key))
                await session.execute(delete(Team).where(Team.league_key == league_key))
                await session.execute(delete(League).where(League.league_key == league_key))
            await engine.dispose()

    found, absent, unknown_league, dirty = asyncio.run(scenario())
    assert not dirty
    assert (found.league_key, found.team_name, found.league_name) == (league_key, "Fantasy Team Name", "DMCC League")
    assert (absent.team_name, absent.league_name) == (None, "DMCC League")
    assert (unknown_league.team_name, unknown_league.league_name) == (None, None)
    assert found.ownership_verified is False
