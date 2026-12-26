"""Slice 3 NBA game-status contract: only source representations verified in persisted evidence are playable."""

import asyncio
import os
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.features.nba.models import NbaGame, NbaPlayer, NbaTeam, PlayerSchedule
from app.services.nba.game_status import classify_game_status
from schema_support import create_test_schema, nba_game_ids

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@pytest.mark.parametrize("text", ["7:00 pm ET", "10:30 am ET", "12:00 pm ET", "1:00 pm ET", "11:00 pm ET"])
def test_verified_upcoming_representation_is_scheduled(text):
    evidence = classify_game_status(1, text, "N")
    assert evidence.state == "SCHEDULED"
    assert evidence.playable is True


@pytest.mark.parametrize("text", ["Final", "Final/OT", "Final/OT2"])
def test_verified_completed_representation_is_final(text):
    evidence = classify_game_status(3, text, "N")
    assert evidence.state == "FINAL"
    assert evidence.playable is False


@pytest.mark.parametrize("text", ["Scheduled", "sChEdUlEd", "7:00 pm ET", "Final", "fInAl"])
def test_text_without_source_status_code_is_never_trusted(text):
    evidence = classify_game_status(None, text, "N")
    assert evidence.state == "UNKNOWN"
    assert evidence.playable is False


@pytest.mark.parametrize("text", ["7:00 pm ET", "Q2 5:12", "Halftime", "End of 3rd", "Final"])
def test_in_progress_code_has_no_verified_representation_and_is_unknown(text):
    evidence = classify_game_status(2, text, "N")
    assert evidence.state == "UNKNOWN"
    assert evidence.playable is False
    assert "not verified" in evidence.reason


@pytest.mark.parametrize("postponed", ["Y", "P", "", None, 1, "n"])
def test_unverified_postponement_flags_fail_closed(postponed):
    assert classify_game_status(1, "7:00 pm ET", postponed).state == "UNKNOWN"
    assert classify_game_status(3, "Final", postponed).state == "UNKNOWN"


@pytest.mark.parametrize(
    ("code", "text"),
    [(1, "Final"), (1, "Final/OT"), (3, "7:00 pm ET"), (3, "Scheduled"), (1, "Postponed"), (3, "Cancelled")],
)
def test_contradictory_code_and_text_fail_closed(code, text):
    evidence = classify_game_status(code, text, "N")
    assert evidence.playable is False
    assert evidence.state in {"UNKNOWN", "POSTPONED", "CANCELLED"}
    assert evidence.state != "FINAL"


@pytest.mark.parametrize(
    "text",
    [None, "", "   ", "TBD", "Not Final", "Final OT", "Final/2OT", "7:00 PM ET", "7:00pm ET", "7 pm ET",
     "13:00 pm ET", "7:60 pm ET", "07:00 pm ET", "7:00 pm PT", "7:00 pm ET (TBD)"],
)
def test_unverified_or_malformed_text_with_scheduled_code_is_unknown(text):
    evidence = classify_game_status(1, text, "N")
    assert evidence.state == "UNKNOWN"
    assert evidence.playable is False


@pytest.mark.parametrize("code", ["1", "3", True, False, 1.0, 3.0, 0, 4, -1, [], {}])
def test_status_code_must_be_the_verified_json_integer(code):
    assert classify_game_status(code, "7:00 pm ET", "N").state == "UNKNOWN"
    assert classify_game_status(code, "Final", "N").state == "UNKNOWN"


@pytest.mark.parametrize(
    ("text", "state"),
    [("Postponed", "POSTPONED"), ("postponed", "POSTPONED"), ("Cancelled", "CANCELLED"), ("Canceled", "CANCELLED"),
     ("Not Cancelled", "UNKNOWN"), ("PPD", "UNKNOWN")],
)
def test_explicit_non_playing_labels_are_never_playable_or_zero_games(text, state):
    evidence = classify_game_status(1, text, "N")
    assert evidence.state == state
    assert evidence.playable is False


def test_original_source_representation_is_preserved_for_diagnostics():
    evidence = classify_game_status(2, " Q3 1:02 ", "N")
    assert evidence.source_code == 2
    assert evidence.source_text == " Q3 1:02 "
    assert evidence.source_postponed_status == "N"
    assert evidence.reason


def test_classifier_is_pure_and_deterministic():
    inputs = [(1, "7:00 pm ET", "N"), (3, "Final/OT", "N"), (None, "Scheduled", "N"), (2, "Halftime", "N")]
    first = [classify_game_status(*args) for args in inputs]
    second = [classify_game_status(*args) for args in reversed(inputs)][::-1]
    assert first == second


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database")
def test_schedule_loader_reads_source_status_from_persisted_game_payload():
    """The batched loader joins player_schedule to nba_games and returns the JSON status code as an integer."""
    from app.features.lineup.service import classify_date_schedules, load_schedule_rows

    assert TEST_DATABASE_URL
    assert "test" in (make_url(TEST_DATABASE_URL).database or "").lower()
    suffix = uuid4().hex[:8]
    year = 2400 + int(suffix, 16) % 500
    season, first_day = f"{year}-{(year + 1) % 100:02d}", date(year, 12, 1)
    home_id, away_id = f"lh-{suffix}", f"la-{suffix}"
    player_id = f"lp-{suffix}"
    scheduled_id, final_id, unverified_id, moved_id, mismatch_id, outside_id, future_id = nba_game_ids(7)
    games = [
        (scheduled_id, first_day, "7:00 pm ET", {"gameStatus": 1, "gameStatusText": "7:00 pm ET", "postponedStatus": "N"}),
        (final_id, first_day + timedelta(days=1), "Final/OT", {"gameStatus": 3, "gameStatusText": "Final/OT", "postponedStatus": "N"}),
        (unverified_id, first_day + timedelta(days=2), "7:00 pm ET", {"gameStatus": "1", "postponedStatus": "N"}),
        (moved_id, first_day + timedelta(days=4), "7:00 pm ET", {"gameStatus": 1, "postponedStatus": "N"}),
        (mismatch_id, first_day + timedelta(days=5), "7:30 pm ET", {"gameStatus": 1, "postponedStatus": "N"}),
        (outside_id, first_day + timedelta(days=20), "7:00 pm ET", {"gameStatus": 1, "postponedStatus": "N"}),
        (future_id, first_day + timedelta(days=7), "8:30 pm ET", {"gameStatus": 1, "postponedStatus": "N"}),
    ]
    # Player rows: the moved game still has its old player date; the mismatch row kept an older tip-off text.
    player_rows = [
        (scheduled_id, first_day, "7:00 pm ET"),
        (final_id, first_day + timedelta(days=1), "Final/OT"),
        (unverified_id, first_day + timedelta(days=2), "7:00 pm ET"),
        (moved_id, first_day + timedelta(days=3), "7:00 pm ET"),
        (mismatch_id, first_day + timedelta(days=5), "7:00 pm ET"),
        (outside_id, first_day + timedelta(days=20), "7:00 pm ET"),
        (future_id, first_day + timedelta(days=7), "8:30 pm ET"),
    ]
    imported = datetime(year, 11, 30, 18, tzinfo=timezone.utc)
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def scenario():
        async with engine.begin() as connection:
            await create_test_schema(connection)
        try:
            async with session_factory() as session, session.begin():
                session.add_all([
                    NbaTeam(nba_team_id=home_id, abbreviation=f"H{suffix[:6]}", full_name="Home", source_payload={}),
                    NbaTeam(nba_team_id=away_id, abbreviation=f"A{suffix[:6]}", full_name="Away", source_payload={}),
                ])
                await session.flush()
                session.add(NbaPlayer(nba_player_id=player_id, player_name="Status Player", team_id=home_id, source_payload={}))
                session.add_all([
                    NbaGame(game_id=game_id, season=season, game_date=game_date, game_status=text,
                            home_team_id=home_id, away_team_id=away_id, source_payload=payload)
                    for game_id, game_date, text, payload in games
                ])
                await session.flush()
                session.add_all([
                    PlayerSchedule(nba_player_id=player_id, game_id=game_id, season=season, game_date=game_date,
                                   team_id=home_id, opponent_team_id=away_id, is_home=True, game_status=text,
                                   source_payload={}, imported_at=imported)
                    for game_id, game_date, text in player_rows
                ])
            async with session_factory() as session:
                rows = await load_schedule_rows(
                    session, [player_id], season, first_day, first_day + timedelta(days=13),
                )
                dirty = bool(session.new or session.dirty or session.deleted)
            return rows, dirty
        finally:
            async with session_factory() as session, session.begin():
                await session.execute(delete(NbaPlayer).where(NbaPlayer.nba_player_id == player_id))
                await session.execute(delete(NbaGame).where(NbaGame.game_id.in_([row[0] for row in games])))
                await session.execute(delete(NbaTeam).where(NbaTeam.nba_team_id.in_([home_id, away_id])))
            await engine.dispose()

    rows, dirty = asyncio.run(scenario())
    assert not dirty
    by_game = {row.game_id: row for row in rows}
    assert set(by_game) == {scheduled_id, final_id, unverified_id, moved_id, mismatch_id, future_id}
    assert type(by_game[scheduled_id].status_code) is int and by_game[scheduled_id].status_code == 1
    assert by_game[scheduled_id].postponed_status == "N"
    assert by_game[unverified_id].status_code == "1"

    window = [first_day + timedelta(days=offset) for offset in range(14)]
    evidence = classify_date_schedules(
        rows,
        dates=window,
        today=first_day,
        nba_id_to_internal={player_id: 7},
        roster_ids=[7],
        schedule_collision_ids=set(),
        player_names={7: "Status Player"},
    )
    assert evidence[first_day].date_games[7] == (None, 0)
    assert evidence[first_day].stale_ids == {7}, "a today row imported before the LA date is stale"
    assert evidence[first_day + timedelta(days=1)].date_games[7] == (None, 0), "Final on a future date contradicts"
    assert any(final_id in item for item in evidence[first_day + timedelta(days=1)].game_status_uncertainty)
    assert evidence[first_day + timedelta(days=2)].date_games[7] == (None, 0)
    assert evidence[first_day + timedelta(days=3)].date_games[7] == (None, 0), "moved game must not count on its old date"
    assert evidence[first_day + timedelta(days=5)].date_games[7] == (None, 0), "disagreeing status text fails closed"
    assert any(
        "status text disagrees" in item for item in evidence[first_day + timedelta(days=5)].game_status_uncertainty
    )
    assert 7 not in evidence[first_day + timedelta(days=6)].date_games, "no row is not a zero-game finding"
    assert evidence[first_day + timedelta(days=7)].date_games[7] == (1, 0)
    assert evidence[first_day + timedelta(days=7)].stale_ids == set()
    assert any(unverified_id in item for item in evidence[first_day + timedelta(days=2)].game_status_uncertainty)
    final_day = first_day + timedelta(days=1)
    on_final_day = classify_date_schedules(
        rows,
        dates=[final_day],
        today=final_day,
        nba_id_to_internal={player_id: 7},
        roster_ids=[7],
        schedule_collision_ids=set(),
        player_names={7: "Status Player"},
    )
    assert on_final_day[final_day].date_games[7] == (0, 1), "Final on the current Pacific date is a completed game"
