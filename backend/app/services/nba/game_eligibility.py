"""Which NBA games count toward the fantasy regular season: the one backend definition.

Source contract (2026-11-28, from persisted NBA evidence; see docs/project-memory.md). An NBA stats game ID has ten
digits: the league ("00", the schedule payload's `leagueId`), one season-type digit, the season's start year (its
`seasonYear`) and a five-digit game number. The season-type digit leads the NBA's own `SEASON_ID` and matches the
season type requested for every persisted game log (Pre Season 1, Regular Season 2). ScheduleLeagueV2 rows carry no
season-type field, and their labels are display text: the NBA Cup Championship shares `gameLabel` and `gameSubtype`
with the Cup semifinals. The game ID is therefore the discriminator.

Only regular-season games count, including every Emirates NBA Cup group-stage and knockout game (the NBA plays them as
regular-season games). Everything else fails closed: the NBA Cup Championship (season type 6; it does not count toward
regular-season statistics or Yahoo fantasy), preseason, All-Star, play-in and playoff games, an unrecognized
season-type digit, and anything that is not a ten-digit NBA game ID.
"""

import re

from sqlalchemy import ColumnElement

# League "00", season-type digit 2 (regular season), season year and game number.
REGULAR_SEASON_GAME_ID = "002[0-9]{7}"
_REGULAR_SEASON_GAME_ID = re.compile(REGULAR_SEASON_GAME_ID)
_NBA_GAME_ID = re.compile("00([0-9])[0-9]{7}")
# Season-type digits the NBA uses: preseason 1 and the NBA Cup Championship 6 are in the persisted schedule; All-Star 3,
# playoffs 4 and play-in 5 follow the same published convention. Only 2 counts.
NBA_SEASON_TYPE_DIGITS = frozenset("123456")


def counts_for_fantasy_regular_season(game_id: str | None) -> bool:
    """COUNTS_FOR_FANTASY_REGULAR_SEASON: may this game add fantasy schedule opportunity (player schedules, window games,
    window Yahoo FP and remaining games)?"""
    return game_id is not None and _REGULAR_SEASON_GAME_ID.fullmatch(game_id) is not None


def fantasy_regular_season_game(game_id: ColumnElement[str]) -> ColumnElement[bool]:
    """The same rule as a SQL condition for schedule queries."""
    return game_id.regexp_match(f"^{REGULAR_SEASON_GAME_ID}$")


def unrecognized_game_type(game_id: str | None) -> bool:
    """Not a ten-digit NBA game ID, or a season-type digit the NBA does not use (excluded, and worth reporting)."""
    match = _NBA_GAME_ID.fullmatch(game_id or "")
    return match is None or match.group(1) not in NBA_SEASON_TYPE_DIGITS
