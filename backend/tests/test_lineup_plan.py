"""Slice 3 conditional 14-day lineup plan: one batched read, per-date exact assignment, daily parity."""

import asyncio
import threading
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient

from app.core.database import get_session
from app.features.lineup.contracts import (
    LINEUP_MODEL_VERSION,
    LINEUP_PLAN_MODEL_VERSION,
    SCHEDULE_STATUS_VERSION,
    VALUATION_MODEL_VERSION,
    LineupPlanResponse,
)
from app.features.lineup.router import router
from app.features.waivers.admission import CLIENT_CLOSED_REQUEST, heavy_read_slot
from app.features.waivers.contracts import MODEL_VERSION as WAIVER_MODEL_VERSION

LEAGUE = "478.l.50505"
TEAM = "478.l.50505.t.9"
NOW = datetime(2026, 12, 26, 20, 0, tzinfo=timezone.utc)  # 12:00 PST
TODAY = date(2026, 12, 26)
IMPORTED = datetime(2026, 12, 26, 15, 17, 30, tzinfo=timezone.utc)
D = [TODAY + timedelta(days=offset) for offset in range(14)]


def _player(internal_id, name, position, value, *, status="NO_CURRENT_YAHOO_DESIGNATION", yahoo_status=None):
    return SimpleNamespace(
        player_id=internal_id,
        player_name=name,
        position=position,
        identity_mapping_state="EXACT_ID",
        mapping_diagnostic=None,
        yahoo_status=yahoo_status,
        decision_status_state=status,
        ranking_value=SimpleNamespace(value=value, label="Historical season blend"),
        schedule=SimpleNamespace(freshness="fresh", source_row_count=5),
        data_quality={},
    )


ROSTER = {
    1: ("nba-1", _player(1, "Guard A", "PG", 30.0), "BN"),
    2: ("nba-2", _player(2, "Guard B", "PG", 20.0), "BN"),
    3: ("nba-3", _player(3, "Center C", "C", 25.0), "BN"),
    4: ("nba-4", _player(4, "Injured D", "C", 40.0, yahoo_status="INJ"), "IL"),
    5: ("nba-5", _player(5, "Wing E", "SF", 10.0), "BN"),
}


def _context():
    return SimpleNamespace(
        league=SimpleNamespace(league_key=LEAGUE, season=2026),
        players={internal_id: row[1] for internal_id, row in ROSTER.items()},
        roster_ids=list(ROSTER),
        slots=["PG", "C", "UTIL"],
        quality={"schedule": SimpleNamespace(as_of=IMPORTED)},
        roster_capacity=SimpleNamespace(assignments=[
            SimpleNamespace(
                player_id=internal_id,
                roster_slot=slot,
                slot_kind="injury" if slot == "IL" else "bench",
                eligible_positions_known=True,
            )
            for internal_id, (_nba, _player_row, slot) in ROSTER.items()
        ]),
    )


def _identity_rows():
    return [
        (internal_id, nba_id, {"eligible_positions": [{"position": player.position}]})
        for internal_id, (nba_id, player, _slot) in ROSTER.items()
    ]


def _game(nba_id, game_id, day, *, code=1, text="7:00 pm ET", postponed="N", imported=IMPORTED):
    return (nba_id, game_id, day, text, imported, code, postponed, text, day)


SCHEDULE = [
    _game("nba-1", "0022600101", D[0]), _game("nba-2", "0022600102", D[0]), _game("nba-3", "0022600103", D[0]),
    _game("nba-4", "0022600104", D[0]), _game("nba-5", "0022600105", D[0]),
    _game("nba-1", "0022600111", D[1]), _game("nba-2", "0022600112", D[1]),
    _game("nba-2", "0022600122", D[2]), _game("nba-3", "0022600123", D[2]),
    _game("nba-1", "0022600131", D[3]),
    _game("nba-3", "0022600143", D[4], code=2, text="Q2 5:12"),
    _game("nba-1", "0062600151", D[5]),
]


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class RecordingSession:
    """Select-only fake: the first statement is the identity read, later ones are schedule reads.

    Slice 4 team-schedule manifest and NBA team-assignment reads return no rows, so these Slice 3 expectations hold.
    """

    def __init__(self, schedule=None):
        self.statements = []
        self.schedule = SCHEDULE if schedule is None else schedule

    async def execute(self, statement):
        self.statements.append(statement)
        assert statement.is_select
        if len(self.statements) == 1:
            return _Result(_identity_rows())
        if "player_schedule" not in str(statement.compile()):
            return _Result([])
        params = statement.compile().params
        bounds = sorted(value for value in params.values() if isinstance(value, date))
        start, end = bounds[0], bounds[-1]
        return _Result([row for row in self.schedule if start <= row[2] <= end])


@pytest.fixture
def patched_context(monkeypatch):
    from app.features.lineup import service

    calls = []

    async def loaded_context(*args):
        calls.append(args)
        return _context()

    monkeypatch.setattr(service, "load_context", loaded_context)
    return calls


def _plan(session=None):
    from app.features.lineup.service import get_lineup_plan

    return asyncio.run(get_lineup_plan(session or RecordingSession(), LEAGUE, TEAM, now=NOW))


def test_planning_window_is_fourteen_pacific_dates_across_dst():
    from app.features.lineup.service import fantasy_date, planning_window

    assert planning_window(TODAY) == D
    spring = planning_window(date(2027, 3, 8))
    assert len(spring) == 14 and spring[-1] == date(2027, 3, 21)
    assert all(later - earlier == timedelta(days=1) for earlier, later in zip(spring, spring[1:]))
    fall = planning_window(date(2027, 10, 30))
    assert len(fall) == 14 and fall[-1] == date(2027, 11, 12)
    # 07:59 UTC is still the previous Pacific day in winter; the window starts on the LA date.
    assert fantasy_date(datetime(2026, 12, 27, 7, 59, tzinfo=timezone.utc)) == TODAY


def test_plan_contract_is_versioned_conditional_and_not_executable(patched_context):
    plan = _plan()
    assert isinstance(plan, LineupPlanResponse)
    assert plan.model_version == LINEUP_PLAN_MODEL_VERSION
    assert plan.lineup_model_version == LINEUP_MODEL_VERSION == "daily-lineup-exact-assignment-v1"
    assert plan.valuation_model_version == VALUATION_MODEL_VERSION == "waiver-season-blend-phase8"
    assert plan.schedule_status_version == SCHEDULE_STATUS_VERSION
    assert WAIVER_MODEL_VERSION == "waiver-exact-pair-delta-phase10"
    assert plan.plan_kind == "CONDITIONAL" and plan.executable is False
    assert (plan.league_key, plan.team_key, plan.timezone) == (LEAGUE, TEAM, "America/Los_Angeles")
    assert (plan.window_start, plan.window_end) == (D[0], D[-1])
    assert [day.fantasy_date for day in plan.days] == D
    assert plan.generated_at == NOW


def test_plan_loads_context_once_and_batches_schedule_in_one_select(patched_context, monkeypatch):
    import httpx

    def reject_outbound(*args, **kwargs):
        raise AssertionError("the lineup plan must not contact a provider")

    monkeypatch.setattr(httpx.Client, "request", reject_outbound)
    monkeypatch.setattr(httpx.AsyncClient, "request", reject_outbound)
    session = RecordingSession()
    _plan(session)
    assert len(patched_context) == 1
    assert len(session.statements) == 4, (
        "one identity read, one batched 14-day schedule read, one team-schedule manifest read and one "
        "NBA team-assignment read"
    )
    assert all(statement.is_select for statement in session.statements)
    schedule_sql = str(session.statements[1].compile())
    assert "nba_games" in schedule_sql and "player_schedule" in schedule_sql
    bounds = sorted(v for v in session.statements[1].compile().params.values() if isinstance(v, date))
    assert (bounds[0], bounds[-1]) == (D[0], D[-1])


def test_each_plan_day_matches_the_single_day_endpoint_for_identical_evidence(patched_context):
    from app.features.lineup.service import get_lineup_analysis

    plan = _plan()
    for day in plan.days:
        daily = asyncio.run(get_lineup_analysis(RecordingSession(), LEAGUE, TEAM, day.fantasy_date, now=NOW))
        assert [(row.player_id, row.slot) for row in day.recommended_starters] == [
            (row.player_id, row.slot) for row in daily.recommended_starters
        ], day.fantasy_date
        assert [(row.player_id, row.slot, row.known_scheduled_games) for row in day.recommended_bench] == [
            (row.player_id, row.slot, row.known_scheduled_games) for row in daily.recommended_bench
        ]
        assert [slot.slot for slot in day.open_starting_slots] == [slot.slot for slot in daily.open_starting_slots]
        assert (day.confirmed_open_slot_count, day.unresolved_open_slot_count) == (
            daily.confirmed_open_slot_count, daily.unresolved_open_slot_count,
        )
        assert day.optimization_status == daily.optimization_status
        assert day.known_value_total == daily.known_value_total
        assert day.schedule_coverage == daily.schedule_coverage
        assert day.game_status_uncertainty == daily.game_status_uncertainty
        assert day.blockers == daily.blockers


def test_plan_days_report_exact_starts_open_slots_and_benched_games(patched_context):
    plan = _plan()
    first, second, third, fourth = plan.days[:4]

    assert {(row.slot, row.player_name) for row in first.recommended_starters} == {
        ("PG", "Guard A"), ("C", "Center C"), ("UTIL", "Guard B"),
    }
    assert [row.player_name for row in first.benched_players_with_games] == ["Wing E"]
    assert first.known_unstarted_games == 1
    assert first.unfilled_starting_opportunities == 0
    assert first.known_scheduled_games == 5, "includes the IL player's known game"
    assert first.known_playable_starts == 3
    assert all(row.player_name != "Injured D" for row in first.recommended_starters)
    assert all(row.player_name != "Injured D" for row in first.benched_players_with_games)

    assert [slot.slot for slot in second.open_starting_slots] == ["C"]
    assert second.unfilled_starting_opportunities == 1
    assert {(row.slot, row.player_name) for row in third.recommended_starters} == {
        ("PG", "Guard B"), ("C", "Center C"),
    }
    assert [slot.slot for slot in fourth.open_starting_slots] == ["C", "UTIL"]


def test_plan_window_starts_on_the_pacific_date_not_the_utc_date(patched_context):
    from app.features.lineup.service import get_lineup_plan

    late_evening = datetime(2026, 12, 27, 7, 59, tzinfo=timezone.utc)  # 23:59 PST on 2026-12-26
    plan = asyncio.run(get_lineup_plan(RecordingSession(), LEAGUE, TEAM, now=late_evening))
    assert (plan.window_start, plan.window_end) == (date(2026, 12, 26), date(2027, 1, 8))
    assert plan.days[0].fantasy_date == TODAY


def test_final_status_on_a_future_date_is_contradictory_and_stays_unknown(patched_context):
    plan = _plan(RecordingSession([
        _game("nba-3", "0022600401", D[0], code=3, text="Final"),
        _game("nba-3", "0022600402", D[2], code=3, text="Final"),
    ]))
    today_center = next(row for row in plan.days[0].recommended_bench if row.player_name == "Center C")
    assert today_center.known_scheduled_games == 0
    future_center = next(row for row in plan.days[2].recommended_bench if row.player_name == "Center C")
    assert future_center.known_scheduled_games is None
    assert any("0022600402" in item and "future" in item for item in plan.days[2].game_status_uncertainty)


def test_open_slots_separate_confirmed_openings_from_unknown_schedule(patched_context):
    schedule = [
        _game("nba-1", "0022600301", D[0]),
        _game("nba-2", "0022600302", D[0], code=3, text="Final"),
        _game("nba-3", "0022600303", D[0], code=3, text="Final"),
        _game("nba-5", "0022600305", D[0], code=3, text="Final"),
        _game("nba-1", "0022600311", D[2]),
    ]
    plan = _plan(RecordingSession(schedule))
    known_day, unknown_day = plan.days[0], plan.days[2]
    assert [slot.slot for slot in known_day.open_starting_slots] == ["C", "UTIL"]
    assert (known_day.confirmed_open_slot_count, known_day.unresolved_open_slot_count) == (2, 0)
    assert [slot.slot for slot in unknown_day.open_starting_slots] == ["C", "UTIL"]
    assert (unknown_day.confirmed_open_slot_count, unknown_day.unresolved_open_slot_count) == (0, 2)
    summary = plan.summary
    assert summary.total_confirmed_open_slots == sum(day.confirmed_open_slot_count for day in plan.days)
    assert summary.total_unresolved_open_slots == sum(day.unresolved_open_slot_count for day in plan.days)
    assert summary.total_confirmed_open_slots + summary.total_unresolved_open_slots == summary.total_open_starting_slots
    assert D[0] in summary.days_with_confirmed_open_slots
    assert D[2] not in summary.days_with_confirmed_open_slots
    assert any("not confirmed opportunities" in item for item in plan.uncertainty)
    assert any("not confirmed opportunities" in item for item in unknown_day.uncertainty)
    assert not any("not confirmed opportunities" in item for item in known_day.uncertainty)
    assert any("current persisted Yahoo designation" in item for item in plan.limitations)


def test_missing_rows_and_unknown_status_stay_unknown_not_zero(patched_context):
    plan = _plan()
    unknown_status_day = plan.days[4]
    assert unknown_status_day.optimization_status == "INCOMPLETE"
    assert any("0022600143" in item for item in unknown_status_day.game_status_uncertainty)
    center = next(row for row in unknown_status_day.recommended_bench if row.player_name == "Center C")
    assert center.known_scheduled_games is None
    non_regular_day = plan.days[5]
    guard = next(row for row in non_regular_day.recommended_bench if row.player_name == "Guard A")
    assert guard.known_scheduled_games is None, "a non-regular-season game is not a regular-season start"
    for day in plan.days[5:]:
        assert day.recommended_starters == []
        assert day.optimization_status == "INCOMPLETE"
        assert day.players_with_unknown_schedule >= 4
        assert all(row.known_scheduled_games is None for row in day.recommended_bench)


def test_today_schedule_imported_before_pacific_date_is_stale_only_for_today(patched_context):
    yesterday = datetime(2026, 12, 25, 18, tzinfo=timezone.utc)
    stale_schedule = [
        _game("nba-1", "0022600201", D[0], imported=yesterday),
        _game("nba-1", "0022600202", D[1], imported=yesterday),
    ]
    plan = _plan(RecordingSession(stale_schedule))
    assert plan.days[0].schedule_coverage == "STALE"
    assert plan.days[0].recommended_starters == []
    assert [row.player_name for row in plan.days[1].recommended_starters] == ["Guard A"]


def test_summary_counts_without_summing_points(patched_context):
    plan = _plan()
    summary = plan.summary
    assert summary.days == 14
    assert sum(summary.days_by_optimization_status.values()) == 14
    assert set(summary.days_by_optimization_status) == {"EXACT", "QUALIFIED", "INCOMPLETE"}
    assert sum(summary.days_by_schedule_coverage.values()) == 14
    assert summary.total_known_playable_starts == sum(day.known_playable_starts for day in plan.days)
    assert summary.total_open_starting_slots == sum(day.unfilled_starting_opportunities for day in plan.days)
    assert summary.total_known_unstarted_games == sum(day.known_unstarted_games for day in plan.days)
    assert summary.days_with_unknown_game_status == [D[4]]
    dumped = plan.model_dump()
    assert "known_value_total" not in dumped and "known_value_total" not in dumped["summary"]
    assert not any("point" in key for key in dumped["summary"])
    assert plan.overall_status == "INCOMPLETE"
    assert any("not a future" in item.lower() or "not a projection" in item.lower() for item in plan.limitations)
    assert any("matchup" in item.lower() for item in plan.limitations)


def test_plan_rejects_league_identity_mismatch(monkeypatch):
    from app.features.lineup import service

    context = _context()
    context.league.league_key = "foreign"

    async def loaded_context(*args):
        return context

    monkeypatch.setattr(service, "load_context", loaded_context)
    with pytest.raises(HTTPException) as error:
        asyncio.run(service.get_lineup_plan(object(), LEAGUE, TEAM, now=NOW))
    assert error.value.status_code == 404


def test_plan_cancellation_stops_between_dates(patched_context, monkeypatch):
    from app.features.lineup import service

    original = service._plan_one_day
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def blocking_day(*args, **kwargs):
        calls.append(args)
        entered.set()
        release.wait(timeout=5)
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "_plan_one_day", blocking_day)

    async def exercise():
        task = asyncio.create_task(service.get_lineup_plan(RecordingSession(), LEAGUE, TEAM, now=NOW))
        for _ in range(500):
            if entered.is_set():
                break
            await asyncio.sleep(0.01)
        assert entered.is_set()
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0.05)

    asyncio.run(exercise())
    assert len(calls) == 1, "no further date is computed after cancellation"


def _plan_route():
    return next(route for route in router.routes if route.path.endswith("/lineup/plan"))


def test_plan_route_is_get_only_with_admission_before_session():
    route = _plan_route()
    assert route.methods == {"GET"}
    assert route.path == "/api/v1/leagues/{league_key}/teams/{team_key}/lineup/plan"
    assert route.response_model is LineupPlanResponse
    assert route.dependencies[0].dependency is heavy_read_slot
    order = [item.call for item in route.dependant.dependencies]
    assert order.index(heavy_read_slot) < order.index(get_session)


def test_plan_endpoint_rejects_foreign_team_before_analysis(monkeypatch):
    from app.main import app

    analysis_calls = []

    async def session_override():
        yield SimpleNamespace()

    async def forbidden_plan(*args, **kwargs):
        analysis_calls.append(args)
        raise AssertionError("foreign team must not reach plan analysis")

    monkeypatch.setattr("app.features.lineup.router.get_lineup_plan", forbidden_plan)
    app.dependency_overrides[get_session] = session_override
    try:
        with TestClient(app) as client:
            foreign = client.get(f"/api/v1/leagues/{LEAGUE}/teams/other/lineup/plan")
            posted = client.post(f"/api/v1/leagues/{LEAGUE}/teams/{TEAM}/lineup/plan")
        assert foreign.status_code == 422
        assert posted.status_code == 405
        assert not analysis_calls
    finally:
        app.dependency_overrides.pop(get_session, None)


def test_plan_disconnect_cancels_analysis_and_releases_heavy_read_slot(monkeypatch):
    import app.features.lineup.router as lineup_router
    from app.features.waivers import admission

    async def exercise_disconnect():
        disconnect = asyncio.Event()
        entered = asyncio.Event()
        cleaned = asyncio.Event()

        async def receive():
            await disconnect.wait()
            return {"type": "http.disconnect"}

        path = f"/api/v1/leagues/{LEAGUE}/teams/{TEAM}/lineup/plan"
        request = Request(
            {
                "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
                "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"",
                "headers": [], "client": ("testclient", 50000), "server": ("testserver", 80),
            },
            receive=receive,
        )

        async def blocking_plan(*args, **kwargs):
            entered.set()
            try:
                await asyncio.Future()
            finally:
                cleaned.set()

        monkeypatch.setattr(lineup_router, "get_settings", lambda: SimpleNamespace(waiver_manager_team_key=TEAM))
        monkeypatch.setattr(lineup_router, "get_lineup_plan", blocking_plan)
        scope = heavy_read_slot(request)
        await scope.__anext__()
        try:
            task = asyncio.create_task(lineup_router.read_lineup_plan(
                league_key=LEAGUE, team_key=TEAM, request=request, session=SimpleNamespace(),
            ))
            await asyncio.wait_for(entered.wait(), timeout=1)
            disconnect.set()
            with pytest.raises(HTTPException) as error:
                await asyncio.wait_for(task, timeout=1)
            assert error.value.status_code == CLIENT_CLOSED_REQUEST
            assert cleaned.is_set()
        finally:
            await scope.aclose()
        slot = admission._slot()
        await asyncio.wait_for(slot.acquire(), timeout=0.1)
        slot.release()

    asyncio.run(exercise_disconnect())


# --- V2.3.1: the slot-configuration HTTP 409 states its specific cause (still 409; freshness gate unchanged) ---
SETTINGS_IMPORTED = datetime(2026, 12, 25, 3, 34, 55, tzinfo=timezone.utc)
ROSTER_IMPORTED = datetime(2026, 12, 25, 3, 35, 14, tzinfo=timezone.utc)


def _slotless_context(settings_state, *, needs_slots=("PG", "C", "UTIL"), settings_as_of=SETTINGS_IMPORTED):
    context = _context()
    context.slots = []
    context.needs_slots = list(needs_slots)
    context.quality = {
        "schedule": SimpleNamespace(as_of=IMPORTED),
        "settings": SimpleNamespace(state=settings_state, as_of=settings_as_of, source="Yahoo settings", detail="x"),
        "roster": SimpleNamespace(state="stale", as_of=ROSTER_IMPORTED, source="Yahoo rosters", detail="x"),
    }
    return context


def _slot_error(monkeypatch, context, *, daily=False):
    from app.features.lineup import service

    async def loaded_context(*args):
        return context

    monkeypatch.setattr(service, "load_context", loaded_context)
    with pytest.raises(HTTPException) as error:
        if daily:
            asyncio.run(service.get_lineup_analysis(RecordingSession(), LEAGUE, TEAM, TODAY, now=NOW))
        else:
            asyncio.run(service.get_lineup_plan(RecordingSession(), LEAGUE, TEAM, now=NOW))
    return error.value


@pytest.mark.parametrize("daily", [False, True])
def test_stale_settings_409_detail_is_structured_and_specific(monkeypatch, daily):
    error = _slot_error(monkeypatch, _slotless_context("stale"), daily=daily)
    assert error.status_code == 409
    detail = error.detail
    assert isinstance(detail, dict)
    assert detail["code"] == "SLOT_SETTINGS_STALE"
    assert "older than the 24-hour freshness policy" in detail["message"]
    assert "unavailable or invalid" not in detail["message"]
    assert detail["field"] == "league_settings.imported_at"
    assert detail["settings_state"] == "stale"
    assert detail["settings_imported_at"] == SETTINGS_IMPORTED.isoformat()
    assert detail["roster_as_of"] == ROSTER_IMPORTED.isoformat()
    assert detail["freshness_policy"] == "24 hours"


def test_missing_settings_409_detail_is_specific(monkeypatch):
    error = _slot_error(monkeypatch, _slotless_context("missing", needs_slots=(), settings_as_of=None))
    assert error.status_code == 409
    assert error.detail["code"] == "SLOT_SETTINGS_MISSING"
    assert error.detail["settings_imported_at"] is None
    assert error.detail["field"] == "league_settings"


def test_invalid_slot_configuration_409_detail_is_specific_even_when_fresh(monkeypatch):
    error = _slot_error(monkeypatch, _slotless_context("available", needs_slots=()))
    assert error.status_code == 409
    assert error.detail["code"] == "SLOT_SETTINGS_INVALID"
    assert error.detail["field"] == "league_settings.roster_positions"
    # A stale import whose roster positions are themselves unusable is reported as invalid, not merely stale.
    stale_invalid = _slot_error(monkeypatch, _slotless_context("stale", needs_slots=()))
    assert stale_invalid.detail["code"] == "SLOT_SETTINGS_INVALID"


def test_valid_fresh_slot_configuration_is_not_rejected(patched_context):
    plan = _plan()
    assert isinstance(plan, LineupPlanResponse)
