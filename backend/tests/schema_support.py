from itertools import count
from secrets import randbelow

from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.database import Base
from app.core.migrations import MIGRATED_TABLES, upgrade
from app.main import app

# Fixture games use the NBA's ten-digit game ID shape: league "00", season-type digit, two-digit season year and a
# five-digit game number. Only season-type digit 2 (regular season) counts toward fantasy schedules.
_GAME_NUMBERS = count(randbelow(10_000_000 - 1_000_000))


def nba_game_ids(total: int, season_type: int = 2) -> list[str]:
    """Distinct source-shaped NBA game IDs of one season type, unique within the test process."""
    return [f"00{season_type}{next(_GAME_NUMBERS):07d}" for _ in range(total)]


async def create_test_schema(connection: AsyncConnection) -> None:
    legacy_tables = [
        table for table in Base.metadata.sorted_tables
        if table.name not in MIGRATED_TABLES
    ]
    await connection.run_sync(lambda sync: Base.metadata.create_all(
        sync,
        tables=legacy_tables,
    ))
    await upgrade(connection)