"""V2.3.1 Fix Round 1 (DQ MINOR-2): the structured lineup/plan HTTP 409 through the REAL load_context.

The earlier V2.3.1 tests stub load_context. These cases seed the shared disposable PostgreSQL fixture world
(test_waivers.persisted) and only mutate the persisted league settings row, so the 409 code is derived by the real
waiver context (freshness of league_settings.imported_at, persisted roster_positions). No gate or policy changes:
fresh valid settings -> 200; stale valid -> 409 SLOT_SETTINGS_STALE; fresh empty roster_positions -> 409
SLOT_SETTINGS_INVALID; no settings row -> 409 SLOT_SETTINGS_MISSING.
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, update

from app.features.waivers.service import WAIVER_TIMEZONE

from app.features.leagues.models import LeagueSettings
from test_waivers import SessionFactory, engine, persisted  # noqa: F401  (shared fixture world)


def _mutate(statement):
    async def run():
        async with SessionFactory() as session, session.begin():
            await session.execute(statement)
        await engine.dispose()
    asyncio.run(run())


def _reads(f):
    base = f"/api/v1/leagues/{f.league}/teams/{f.team1}"
    today = datetime.now(timezone.utc).astimezone(WAIVER_TIMEZONE).date().isoformat()
    return f.client.get(f"{base}/lineup/plan"), f.client.get(f"{base}/lineup", params={"date": today})


def _assert_409(response, code, field):
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert isinstance(detail, dict)
    assert detail["code"] == code
    assert detail["field"] == field
    assert "unavailable or invalid" not in detail["message"]
    assert detail["freshness_policy"] == "24 hours"
    return detail


def test_real_context_fresh_valid_settings_return_200(persisted):
    plan, daily = _reads(persisted)
    assert plan.status_code == 200, plan.text
    assert daily.status_code == 200, daily.text


def test_real_context_stale_valid_settings_return_409_stale(persisted):
    stale_at = datetime.now(timezone.utc) - timedelta(days=2)
    _mutate(update(LeagueSettings).where(LeagueSettings.league_key == persisted.league).values(imported_at=stale_at))
    for response in _reads(persisted):
        detail = _assert_409(response, "SLOT_SETTINGS_STALE", "league_settings.imported_at")
        assert detail["settings_state"] == "stale"
        assert detail["settings_imported_at"] == stale_at.isoformat()
        # DQ NIT-2: the adjective form of the policy reads "24-hour freshness policy".
        assert "older than the 24-hour freshness policy" in detail["message"]
        assert "24 hours freshness" not in detail["message"]
        assert "Refresh" in detail["message"]


def test_real_context_fresh_empty_roster_positions_return_409_invalid(persisted):
    _mutate(update(LeagueSettings).where(LeagueSettings.league_key == persisted.league).values(roster_positions=[]))
    for response in _reads(persisted):
        detail = _assert_409(response, "SLOT_SETTINGS_INVALID", "league_settings.roster_positions")
        assert detail["settings_state"] == "available"


def test_real_context_missing_settings_row_returns_409_missing(persisted):
    _mutate(delete(LeagueSettings).where(LeagueSettings.league_key == persisted.league))
    for response in _reads(persisted):
        detail = _assert_409(response, "SLOT_SETTINGS_MISSING", "league_settings")
        assert detail["settings_imported_at"] is None
        assert "Import" in detail["message"]


@pytest.mark.parametrize("invalid", [[{"position": "BN", "count": "3"}], [{"position": "IL", "count": "2"}]])
def test_real_context_fresh_non_starting_positions_return_409_invalid(persisted, invalid):
    _mutate(update(LeagueSettings).where(LeagueSettings.league_key == persisted.league).values(roster_positions=invalid))
    for response in _reads(persisted):
        _assert_409(response, "SLOT_SETTINGS_INVALID", "league_settings.roster_positions")
