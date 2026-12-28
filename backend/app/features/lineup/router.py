import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_session
from app.features.lineup.contracts import (
    LineupContextResponse,
    LineupPlanResponse,
    LineupResponse,
    LineupScenarioBatchResponse,
    LineupScenarioResponse,
    SCENARIO_BATCH_MAX_PAIRS,
    ScenarioWindow,
)
from app.features.lineup.service import (
    get_lineup_analysis,
    get_lineup_context,
    get_lineup_plan,
    get_lineup_scenario,
    get_lineup_scenarios,
    parse_scenario_activations,
    parse_scenario_pairs,
)
from app.features.waivers.admission import heavy_read_slot, until_client_leaves

router = APIRouter(prefix="/api/v1/leagues", tags=["Daily Lineup"])
context_router = APIRouter(prefix="/api/v1/lineup", tags=["Daily Lineup"])
HEAVY_READ = [Depends(heavy_read_slot)]


@router.get(
    "/{league_key}/teams/{team_key}/lineup",
    response_model=LineupResponse,
    dependencies=HEAVY_READ,
)
async def read_lineup(
    league_key: str,
    team_key: str,
    request: Request,
    date: date = Query(...),
    session: AsyncSession = Depends(get_session),
) -> LineupResponse:
    """Conditional read-only plan for the configured team; no authenticated ownership is implied."""
    configured_team_key = get_settings().waiver_manager_team_key
    if team_key != configured_team_key:
        raise HTTPException(422, "Daily Lineup analyzes only the configured analysis team")
    response = await until_client_leaves(
        request,
        get_lineup_analysis(session, league_key, team_key, date),
    )
    return response


@router.get(
    "/{league_key}/teams/{team_key}/lineup/plan",
    response_model=LineupPlanResponse,
    dependencies=HEAVY_READ,
)
async def read_lineup_plan(
    league_key: str,
    team_key: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> LineupPlanResponse:
    """Conditional read-only 14-day plan for the configured team; nothing is saved or executed."""
    configured_team_key = get_settings().waiver_manager_team_key
    if team_key != configured_team_key:
        raise HTTPException(422, "Daily Lineup analyzes only the configured analysis team")
    return await until_client_leaves(
        request,
        get_lineup_plan(session, league_key, team_key),
    )


@router.get(
    "/{league_key}/teams/{team_key}/lineup/scenario",
    response_model=LineupScenarioResponse,
    dependencies=HEAVY_READ,
)
async def read_lineup_scenario(
    league_key: str,
    team_key: str,
    request: Request,
    add_player_id: int = Query(...),
    drop_player_id: int = Query(...),
    window: ScenarioWindow = Query("this_week"),
    session: AsyncSession = Depends(get_session),
) -> LineupScenarioResponse:
    """Read-only roster - drop + add usable-start comparison; nothing is saved or executed.

    `window` is a rolling window (this_week / next_7_days / next_14_days) or one Pacific date (today / tomorrow).
    """
    configured_team_key = get_settings().waiver_manager_team_key
    if team_key != configured_team_key:
        raise HTTPException(422, "Daily Lineup analyzes only the configured analysis team")
    if add_player_id == drop_player_id:
        raise HTTPException(422, "add_player_id and drop_player_id must differ")
    return await until_client_leaves(
        request,
        get_lineup_scenario(
            session, league_key, team_key,
            add_player_id=add_player_id, drop_player_id=drop_player_id, window=window,
        ),
    )


_PAIR_PATTERN = re.compile(r"([0-9]{1,18}):([0-9]{1,18})", re.ASCII)


def _parse_pairs_query(pairs: str) -> list[tuple[int, int]]:
    """`ADD:DROP,ADD:DROP` (integers); malformed, duplicate, empty or more than five pairs are a 422."""
    parsed: list[tuple[int, int]] = []
    for item in pairs.split(","):
        # ASCII digits only: str.isdigit() also accepts superscripts and non-Latin digits (D-09).
        match = _PAIR_PATTERN.fullmatch(item)
        if match is None:
            raise HTTPException(422, "pairs must be ADD:DROP integer player ids separated by commas")
        parsed.append((int(match.group(1)), int(match.group(2))))
    return parse_scenario_pairs(parsed)


_ACTIVATE_PATTERN = re.compile(r"([0-9]{1,18})(?::([0-9]{1,18}))?", re.ASCII)


def _parse_activate_query(activate: str) -> list[tuple[int, int | None]]:
    """V2.2 `ACTIVATE[:DROP],...` (ASCII integers); malformed or empty entries are a 422. V2.2.1 (MINOR-7): identical
    entries are de-duplicated in order."""
    parsed: list[tuple[int, int | None]] = []
    for item in activate.split(","):
        match = _ACTIVATE_PATTERN.fullmatch(item)
        if match is None:
            raise HTTPException(422, "activate must be ACTIVATE or ACTIVATE:DROP integer player ids separated by commas")
        parsed.append((int(match.group(1)), int(match.group(2)) if match.group(2) is not None else None))
    return parse_scenario_activations(parsed)


@router.get(
    "/{league_key}/teams/{team_key}/lineup/scenarios",
    response_model=LineupScenarioBatchResponse,
    dependencies=HEAVY_READ,
)
async def read_lineup_scenarios(
    league_key: str,
    team_key: str,
    request: Request,
    pairs: str | None = Query(None, description=f"Up to {SCENARIO_BATCH_MAX_PAIRS} ADD:DROP pairs, comma separated."),
    activate: str | None = Query(
        None,
        description=(
            "V2.2: IL activations ACTIVATE[:DROP], comma separated; a DROP only when every non-injury spot is "
            f"full. Pairs plus activations are at most {SCENARIO_BATCH_MAX_PAIRS}."
        ),
    ),
    window: ScenarioWindow = Query("this_week"),
    session: AsyncSession = Depends(get_session),
) -> LineupScenarioBatchResponse:
    """Read-only batch of roster - drop + add comparisons sharing one input load; per-pair errors are inline.

    `window` accepts today / tomorrow (one Pacific date) in addition to the rolling windows.
    """
    configured_team_key = get_settings().waiver_manager_team_key
    if team_key != configured_team_key:
        raise HTTPException(422, "Daily Lineup analyzes only the configured analysis team")
    if activate is None:
        if pairs is None:
            raise HTTPException(422, "At least one ADD:DROP pair or activation is required")
        parsed = _parse_pairs_query(pairs)
        return await until_client_leaves(
            request,
            get_lineup_scenarios(session, league_key, team_key, pairs=parsed, window=window),
        )
    activations = _parse_activate_query(activate)
    parsed_pairs: list[tuple[int, int]] = []
    if pairs is not None:
        for item in pairs.split(","):
            match = _PAIR_PATTERN.fullmatch(item)
            if match is None:
                raise HTTPException(422, "pairs must be ADD:DROP integer player ids separated by commas")
            parsed_pairs.append((int(match.group(1)), int(match.group(2))))
    if len(parsed_pairs) + len(activations) > SCENARIO_BATCH_MAX_PAIRS:
        raise HTTPException(422, f"At most {SCENARIO_BATCH_MAX_PAIRS} pairs and activations are accepted in total per request")
    if len(set(parsed_pairs)) != len(parsed_pairs):
        raise HTTPException(422, "Duplicate ADD:DROP pairs are rejected; list each pair once")
    return await until_client_leaves(
        request,
        get_lineup_scenarios(session, league_key, team_key, pairs=parsed_pairs, activations=activations, window=window),
    )


@context_router.get("/context", response_model=LineupContextResponse)
async def read_lineup_context(session: AsyncSession = Depends(get_session)) -> LineupContextResponse:
    """The configured analysis team and Pacific date; read-only, no provider call, ownership not verified."""
    return await get_lineup_context(session, get_settings().waiver_manager_team_key)
