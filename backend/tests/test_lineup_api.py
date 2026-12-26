import asyncio
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient

from app.core.database import get_session
from app.features.waivers.admission import CLIENT_CLOSED_REQUEST, heavy_read_slot
from app.features.waivers.contracts import MODEL_VERSION
from app.features.lineup.contracts import VALUATION_MODEL_VERSION
from app.features.lineup.router import router


def test_lineup_router_is_get_only_and_has_versioned_response_contract():
    methods = {
        method
        for route in router.routes
        for method in getattr(route, "methods", set())
    }
    assert methods == {"GET"}
    route = next(route for route in router.routes if route.path.endswith("/lineup"))
    assert route.response_model is not None
    assert route.response_model.model_fields["model_version"]
    assert route.response_model.model_fields["executable"]
    assert route.response_model.model_fields["model_version"].default == "daily-lineup-exact-assignment-v1"
    assert route.response_model.model_fields["executable"].default is False
    assert VALUATION_MODEL_VERSION == "waiver-season-blend-phase8"
    assert MODEL_VERSION == "waiver-exact-pair-delta-phase10"


def test_endpoint_rejects_bad_date_and_foreign_team_before_analysis(monkeypatch):
    from app.main import app

    analysis_calls = []
    session_calls = []

    async def forbidden_session():
        session_calls.append("session")
        yield SimpleNamespace()

    async def forbidden_analysis(*args, **kwargs):
        analysis_calls.append((args, kwargs))
        raise AssertionError("invalid requests must not reach lineup analysis")

    monkeypatch.setattr("app.features.lineup.router.get_lineup_analysis", forbidden_analysis)

    app.dependency_overrides[get_session] = forbidden_session
    try:
        with TestClient(app) as client:
            malformed = client.get(
                "/api/v1/leagues/478.l.50505/teams/478.l.50505.t.9/lineup?date=not-a-date"
            )
            foreign_team = client.get(
                f"/api/v1/leagues/478.l.50505/teams/other/lineup?date={date.today().isoformat()}"
            )
        assert malformed.status_code == 422
        assert foreign_team.status_code == 422
        assert session_calls
        assert not analysis_calls
    finally:
        app.dependency_overrides.pop(get_session, None)


def test_admission_dependency_is_route_level_before_database_dependency():
    route = next(route for route in router.routes if route.path.endswith("/lineup"))
    assert route.dependencies[0].dependency is heavy_read_slot
    dependency_order = [item.call for item in route.dependant.dependencies]
    assert dependency_order.index(heavy_read_slot) < dependency_order.index(get_session)


def test_disconnect_cancels_lineup_analysis_and_releases_heavy_read_slot(monkeypatch):
    import app.features.lineup.router as lineup_router
    from app.features.waivers import admission

    async def exercise_disconnect():
        disconnect = asyncio.Event()
        work_entered = asyncio.Event()
        work_cleaned_up = asyncio.Event()

        async def receive():
            await disconnect.wait()
            return {"type": "http.disconnect"}

        request = Request(
            {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": "/api/v1/leagues/478.l.50505/teams/478.l.50505.t.9/lineup",
                "raw_path": b"/api/v1/leagues/478.l.50505/teams/478.l.50505.t.9/lineup",
                "query_string": b"",
                "headers": [],
                "client": ("testclient", 50000),
                "server": ("testserver", 80),
            },
            receive=receive,
        )

        async def blocking_analysis(*args, **kwargs):
            work_entered.set()
            try:
                await asyncio.Future()
            finally:
                work_cleaned_up.set()

        monkeypatch.setattr(
            lineup_router,
            "get_settings",
            lambda: SimpleNamespace(waiver_manager_team_key="478.l.50505.t.9"),
        )
        monkeypatch.setattr(lineup_router, "get_lineup_analysis", blocking_analysis)

        admission_scope = heavy_read_slot(request)
        await admission_scope.__anext__()
        try:
            route_task = asyncio.create_task(
                lineup_router.read_lineup(
                    league_key="478.l.50505",
                    team_key="478.l.50505.t.9",
                    request=request,
                    date=date.today(),
                    session=SimpleNamespace(),
                )
            )
            await asyncio.wait_for(work_entered.wait(), timeout=1)
            disconnect.set()
            with pytest.raises(HTTPException) as error:
                await asyncio.wait_for(route_task, timeout=1)
            assert error.value.status_code == CLIENT_CLOSED_REQUEST
            assert work_cleaned_up.is_set()
        finally:
            await admission_scope.aclose()

        slot = admission._slot()
        await asyncio.wait_for(slot.acquire(), timeout=0.1)
        slot.release()

    asyncio.run(exercise_disconnect())
