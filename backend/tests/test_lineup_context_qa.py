"""Independent QA (basketball-qa-test-engineer) for the Daily Matchup Command Center game-context joins.

QA-DMCC-01: on PostgreSQL, a persisted game whose team ids are absent from nba_teams (FK bypassed only inside a
rolled-back transaction) and a player whose schedule team matches neither side yield exactly one row per
player_schedule row, null abbreviations/opponent, and unchanged classification columns. Nothing is committed.
"""

import asyncio
import os
from datetime import date, datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url

from app.features.lineup import service

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database")
def test_qa_dmcc_01_dangling_team_ids_and_foreign_team_never_duplicate_or_invent_opponents():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.features.nba.models import NbaGame, NbaPlayer, NbaTeam, PlayerSchedule
    from schema_support import create_test_schema, nba_game_ids

    assert "test" in (make_url(TEST_DATABASE_URL).database or "").lower()
    suffix = uuid4().hex[:8]
    real_a, real_b, ghost_h, ghost_a, foreign = (f"qa-{suffix}-{tag}" for tag in ("ra", "rb", "gh", "ga", "fx"))
    player = f"qap-{suffix}"
    season, day = "2997-98", date(2997, 11, 1)
    imported = datetime(2997, 10, 1, tzinfo=timezone.utc)
    dangling_id, foreign_id, normal_id = nba_game_ids(3)
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def scenario():
        async with engine.begin() as connection:
            await create_test_schema(connection)
        try:
            async with factory() as session:
                transaction = await session.begin()
                try:
                    # Disposable superuser test DB only: FK triggers off for this transaction, then rolled back.
                    await session.execute(text("SET LOCAL session_replication_role = replica"))
                    session.add_all([
                        NbaTeam(nba_team_id=real_a, abbreviation=f"A{suffix[:6]}", full_name="A", source_payload={}),
                        NbaTeam(nba_team_id=real_b, abbreviation=f"B{suffix[:6]}", full_name="B", source_payload={}),
                        NbaTeam(nba_team_id=foreign, abbreviation=f"F{suffix[:6]}", full_name="F", source_payload={}),
                    ])
                    await session.flush()
                    session.add(NbaPlayer(nba_player_id=player, player_name="P", team_id=real_a, roster_status=1,
                                          source_payload={}))
                    games = [
                        (dangling_id, ghost_h, ghost_a, real_a),   # both sides missing from nba_teams
                        (foreign_id, real_a, real_b, foreign),     # player team matches neither side
                        (normal_id, real_b, real_a, real_a),       # normal away game
                    ]
                    for offset, (game_id, home, away, _team) in enumerate(games):
                        session.add(NbaGame(
                            game_id=game_id, season=season, game_date=date.fromordinal(day.toordinal() + offset),
                            game_status="7:00 pm ET", home_team_id=home, away_team_id=away,
                            source_payload={"gameStatus": 1, "postponedStatus": "N"}, imported_at=imported,
                        ))
                    await session.flush()
                    for offset, (game_id, home, away, team) in enumerate(games):
                        session.add(PlayerSchedule(
                            nba_player_id=player, game_id=game_id, season=season,
                            game_date=date.fromordinal(day.toordinal() + offset), team_id=team,
                            opponent_team_id=home if team != home else away, is_home=team == home,
                            game_status="7:00 pm ET", source_payload={}, imported_at=imported,
                        ))
                    await session.flush()
                    schedule_rows = (await session.execute(
                        select(func.count()).select_from(PlayerSchedule).where(PlayerSchedule.nba_player_id == player)
                    )).scalar_one()
                    rows = await service.load_schedule_rows(
                        session, [player], season, day, date.fromordinal(day.toordinal() + 2),
                    )
                    return schedule_rows, rows
                finally:
                    await transaction.rollback()
        finally:
            await engine.dispose()

    schedule_rows, rows = asyncio.run(scenario())
    assert schedule_rows == 3
    assert len(rows) == 3 and len({row.game_id for row in rows}) == 3  # no join multiplication
    by_id = {row.game_id: row for row in rows}

    dangling = service.game_context(by_id[dangling_id])
    assert (dangling.home_team, dangling.away_team, dangling.opponent, dangling.home_away) == (None, None, None, None)
    assert (by_id[dangling_id].status_code, by_id[dangling_id].postponed_status) == (1, "N")

    foreign_game = service.game_context(by_id[foreign_id])
    assert (foreign_game.opponent, foreign_game.home_away) == (None, None)
    assert (foreign_game.home_team, foreign_game.away_team) == (f"A{suffix[:6]}", f"B{suffix[:6]}")

    normal = service.game_context(by_id[normal_id])
    assert (normal.opponent, normal.home_away) == (f"B{suffix[:6]}", "AWAY")


def test_qa_dmcc_02_final_game_today_is_verified_with_zero_remaining_and_one_completed():
    """Contract the frontend must honour: on the Pacific day a verified team game is already Final, the backend
    reports a verified date with 0 remaining playable games and 1 completed game (schedule_state COMPLETE,
    known_scheduled_games 0, completed_games 1). That is NOT a zero-game day."""
    import test_lineup_schedule_completeness as sc

    manifest = sc.complete_manifest(imported=datetime(2027, 1, 5, 16, 0, tzinfo=timezone.utc))
    team = sc._teams_on(manifest, sc.TARGET)[0]
    game_id = sc._only_game(manifest, team, sc.TARGET)
    row = sc._row("p1", game_id, sc.TARGET, code=3, text="Final",
                  imported=datetime(2027, 1, 6, 8, 0, tzinfo=timezone.utc))
    day = sc._classify([row], manifest=manifest, teams={1: team}, today=sc.TARGET)[sc.TARGET]
    assert day.verified_ids == {1}
    assert day.date_games[1] == (0, 1)
