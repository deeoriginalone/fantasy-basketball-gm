from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_session
from app.features.lineup.contracts import LineupPlanResponse, LineupResponse
from app.features.lineup.service import get_lineup_analysis, get_lineup_plan
from app.features.waivers.admission import heavy_read_slot, until_client_leaves

router = APIRouter(prefix="/api/v1/leagues", tags=["Daily Lineup"])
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
