from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.features.lineup.service import (
    PACIFIC,
    build_plan,
    fantasy_date,
    get_lineup_analysis,
    validate_analysis_date,
)
from app.services.nba.game_eligibility import counts_for_fantasy_regular_season


def _schedule_row(nba_id, game_id, status, imported_at, *, code=1, postponed="N", game_date=None):
    """A player_schedule row joined to its nba_games source status (code, postponedStatus, text, date)."""
    day = game_date or datetime.now(PACIFIC).date()
    return (nba_id, game_id, day, status, imported_at, code, postponed, status, day)


def _empty_context():
    return SimpleNamespace(
        league=SimpleNamespace(league_key="478.l.50505", season=2026),
        players={},
        roster_ids=[],
        slots=["PG"],
        quality={},
        roster_capacity=None,
    )


def test_service_keeps_future_plan_conditional_and_does_not_invent_current_lineup():
    context = _empty_context()
    plan = build_plan(
        context,
        team_key="478.l.50505.t.9",
        target_date=date(2026, 12, 27),
        now=datetime(2026, 12, 26, 16, tzinfo=timezone.utc),
        current_lineup=None,
    )

    assert plan.plan_kind == "CONDITIONAL"
    assert plan.executable is False
    assert plan.current_lineup is None
    assert plan.fantasy_date == date(2026, 12, 27)
    assert any("lineup-lock" in item.lower() for item in plan.limitations)


def test_service_exposes_schedule_unknown_instead_of_zero_games():
    context = _empty_context()
    plan = build_plan(
        context,
        team_key="478.l.50505.t.9",
        target_date=date(2026, 12, 27),
        now=datetime(2026, 12, 26, 16, tzinfo=timezone.utc),
        current_lineup=None,
    )
    assert plan.schedule_coverage == "UNKNOWN"
    assert plan.known_playable_starts == 0


def test_partial_schedule_absence_is_not_reported_as_zero_games():
    context = _empty_context()
    candidate = SimpleNamespace(
        player_id=1,
        player_name="Partial Schedule Player",
        position="PG",
        identity_mapping_state="EXACT_ID",
        yahoo_status=None,
        decision_status_state="UNKNOWN",
        ranking_value=SimpleNamespace(value=10.0, label="Historical season blend"),
        schedule=SimpleNamespace(freshness="fresh", source_row_count=3),
    )
    context.roster_ids = [1]
    context.players = {1: candidate}
    context.roster_capacity = SimpleNamespace(assignments=[
        SimpleNamespace(player_id=1, roster_slot="BN", slot_kind="bench", eligible_positions_known=True)
    ])
    plan = build_plan(
        context,
        team_key="478.l.50505.t.9",
        target_date=date(2026, 12, 27),
        now=datetime(2026, 12, 26, 16, tzinfo=timezone.utc),
    )
    assert plan.schedule_coverage == "PARTIAL"
    assert plan.recommended_bench[0].known_scheduled_games is None


def test_stale_schedule_rows_are_not_used_as_playable_opportunity():
    context = _empty_context()
    candidate = SimpleNamespace(
        player_id=1,
        player_name="Stale Schedule Player",
        position="PG",
        identity_mapping_state="EXACT_ID",
        yahoo_status=None,
        decision_status_state="UNKNOWN",
        ranking_value=SimpleNamespace(value=10.0, label="Historical season blend"),
        schedule=SimpleNamespace(freshness="stale", source_row_count=2),
    )
    context.roster_ids = [1]
    context.players = {1: candidate}
    context.roster_capacity = SimpleNamespace(assignments=[
        SimpleNamespace(player_id=1, roster_slot="BN", slot_kind="bench", eligible_positions_known=True)
    ])
    plan = build_plan(
        context,
        team_key="478.l.50505.t.9",
        target_date=date(2026, 12, 27),
        now=datetime(2026, 12, 26, 16, tzinfo=timezone.utc),
        date_games={1: (1, 0)},
    )
    assert plan.schedule_coverage == "STALE"
    assert plan.recommended_bench[0].known_scheduled_games is None


def test_service_preserves_status_and_historical_value_provenance():
    context = _empty_context()
    candidate = SimpleNamespace(
        player_id=1,
        player_name="Test Guard",
        position="PG",
        identity_mapping_state="EXACT_ID",
        yahoo_status="Q",
        decision_status_state="UNCERTAIN",
        status_label="Q · Questionable",
        status_detail="Yahoo lists the player as Questionable; status remains uncertain.",
        ranking_value=SimpleNamespace(value=18.25, label="Historical season blend; not a projection"),
        ros=SimpleNamespace(value=16.5),
        data_quality={
            "recent": SimpleNamespace(state="available", as_of=datetime(2026, 12, 26, tzinfo=timezone.utc)),
            "ros": SimpleNamespace(state="available", as_of=datetime(2026, 12, 26, tzinfo=timezone.utc)),
        },
        schedule=SimpleNamespace(freshness="fresh", source_row_count=1),
    )
    context.roster_ids = [1]
    context.players = {1: candidate}
    context.roster_capacity = SimpleNamespace(assignments=[
        SimpleNamespace(
            player_id=1,
            roster_slot="BN",
            slot_kind="bench",
            eligible_positions_known=True,
        )
    ])
    plan = build_plan(
        context,
        team_key="478.l.50505.t.9",
        target_date=date(2026, 12, 27),
        now=datetime(2026, 12, 26, 16, tzinfo=timezone.utc),
        date_games={1: (1, 0)},
    )

    starter = plan.recommended_starters[0]
    assert starter.yahoo_status == "Q"
    assert starter.status_detail and "Questionable" in starter.status_detail
    assert starter.historical_fp_g == 16.5
    assert starter.historical_fp_g_state == "available"
    assert starter.model_production_value == 18.25
    assert starter.historical_value_detail == "Historical season blend; not a projection"
    assert starter.scheduled_opportunity_games == 1
    assert starter.actual_recorded_points is None
    assert starter.projection_status == "UNAVAILABLE_PROJECTION"
    assert starter.valuation_label == "HISTORICAL_FP_G"


def test_missing_ranking_value_does_not_inherit_recent_quality_provenance():
    context = _empty_context()
    recent_as_of = datetime(2026, 12, 24, tzinfo=timezone.utc)
    ros_as_of = datetime(2026, 12, 20, tzinfo=timezone.utc)
    candidate = SimpleNamespace(
        player_id=1,
        player_name="Recent-only value",
        position="PG",
        identity_mapping_state="EXACT_ID",
        yahoo_status=None,
        decision_status_state="UNKNOWN",
        ranking_value=None,
        ros=SimpleNamespace(value=14.25),
        data_quality={
            "recent": SimpleNamespace(state="available", as_of=recent_as_of),
            "ros": SimpleNamespace(state="available", as_of=ros_as_of),
        },
        schedule=SimpleNamespace(freshness="fresh", source_row_count=1),
    )
    context.roster_ids = [1]
    context.players = {1: candidate}
    context.roster_capacity = SimpleNamespace(assignments=[
        SimpleNamespace(
            player_id=1,
            roster_slot="BN",
            slot_kind="bench",
            eligible_positions_known=True,
        )
    ])
    plan = build_plan(
        context,
        team_key="478.l.50505.t.9",
        target_date=date(2026, 12, 27),
        now=datetime(2026, 12, 26, 16, tzinfo=timezone.utc),
        date_games={1: (1, 0)},
    )

    player = plan.recommended_starters[0]
    assert player.model_production_value is None
    assert player.historical_value_state == "unavailable"
    assert player.historical_value_as_of is None
    assert player.historical_fp_g == 14.25
    assert player.historical_fp_g_state == "available"
    assert player.historical_fp_g_as_of == ros_as_of
    assert recent_as_of != player.historical_value_as_of


def test_unresolved_nba_identity_preserves_unavailable_schedule_state():
    context = _empty_context()
    candidate = SimpleNamespace(
        player_id=1,
        player_name="Unmapped Guard",
        position="PG",
        identity_mapping_state="NO_MATCH",
        yahoo_status=None,
        decision_status_state="UNKNOWN",
        mapping_diagnostic="NBA_ID_UNMAPPED",
        ranking_value=SimpleNamespace(value=2.0, label="Historical production"),
        schedule=SimpleNamespace(freshness="unknown", source_row_count=0),
    )
    context.roster_ids = [1]
    context.players = {1: candidate}
    context.roster_capacity = SimpleNamespace(assignments=[
        SimpleNamespace(player_id=1, roster_slot="BN", slot_kind="bench", eligible_positions_known=True)
    ])
    plan = build_plan(
        context,
        team_key="478.l.50505.t.9",
        target_date=date(2026, 12, 27),
        now=datetime(2026, 12, 26, 16, tzinfo=timezone.utc),
    )
    assert plan.schedule_coverage == "UNAVAILABLE"
    assert plan.recommended_bench[0].schedule_state == "UNAVAILABLE"
    assert plan.recommended_bench[0].known_scheduled_games is None


def test_ambiguous_identity_with_nba_id_is_not_attributed_to_scheduled_game(monkeypatch):
    from app.features.lineup import service
    import asyncio

    today = datetime.now(PACIFIC).date()
    context = _empty_context()
    context.roster_ids = [1]
    context.players = {
        1: SimpleNamespace(
            player_id=1,
            player_name="Ambiguous guard",
            position="PG",
            yahoo_status=None,
            decision_status_state="UNKNOWN",
            identity_mapping_state="AMBIGUOUS",
            mapping_diagnostic="COMPLETE_MAPPING",
            ranking_value=SimpleNamespace(value=10.0, label="Historical blend"),
            schedule=SimpleNamespace(freshness="fresh", source_row_count=1),
        )
    }
    context.roster_capacity = SimpleNamespace(assignments=[
        SimpleNamespace(player_id=1, roster_slot="BN", slot_kind="bench", eligible_positions_known=True)
    ])

    async def loaded_context(*args):
        return context

    monkeypatch.setattr(service, "load_context", loaded_context)

    class Result:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

    class ReadOnlySession:
        def __init__(self):
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)
            assert statement.is_select
            if len(self.statements) == 1:
                return Result([(1, "nba-ambiguous", {"eligible_positions": [{"position": "PG"}]})])
            return Result([
                _schedule_row("nba-ambiguous", "0022600001", "7:00 pm ET", datetime.now(timezone.utc))
            ])

    session = ReadOnlySession()
    plan = asyncio.run(get_lineup_analysis(
        session,
        "478.l.50505",
        "478.l.50505.t.9",
        today,
    ))

    assert len(session.statements) == 1, "unresolved identity must not trigger a schedule read"
    assert plan.recommended_starters == []
    assert plan.schedule_coverage == "UNAVAILABLE"
    assert plan.recommended_bench[0].schedule_state == "UNAVAILABLE"
    assert plan.recommended_bench[0].known_scheduled_games is None
    assert plan.optimization_status == "INCOMPLETE"
    assert any("identity" in blocker.lower() and "ambiguous" in blocker.lower() for blocker in plan.blockers)


@pytest.mark.parametrize(
    ("game_id", "code", "status", "scheduled", "completed", "counts"),
    [
        ("0022600001", 3, "Final", 0, 1, True),
        ("0022600001", 3, "Final/OT", 0, 1, True),
        ("0022600001", 3, "Final/OT2", 0, 1, True),
        # Slice 3: unverified casing no longer counts as a completed game.
        ("0022600001", 3, "fInAl", None, 0, True),
        ("0022600001", 1, "Cancelled", None, 0, True),
        ("0022600001", 1, "Canceled", None, 0, True),
        ("0022600001", 1, "Postponed", None, 0, True),
        ("0022600001", 3, "Not Final", None, 0, True),
        ("0022600001", 1, "Not Cancelled", None, 0, True),
        ("0062600001", 1, "7:00 pm ET", None, 0, False),
    ],
)
def test_same_day_completed_and_unplayable_games_are_not_misreported(
    monkeypatch, game_id, code, status, scheduled, completed, counts,
):
    from app.features.lineup import service

    today = datetime.now(PACIFIC).date()
    context = _empty_context()
    candidate = SimpleNamespace(
        player_id=1,
        player_name="Test Center",
        position="C",
        identity_mapping_state="EXACT_ID",
        yahoo_status=None,
        decision_status_state="UNKNOWN",
        ranking_value=SimpleNamespace(value=12.5),
        schedule=SimpleNamespace(freshness="fresh", source_row_count=1),
    )
    context.roster_ids = [1]
    context.players = {1: candidate}
    context.slots = ["C"]

    async def loaded_context(*args):
        return context

    monkeypatch.setattr(service, "load_context", loaded_context)
    assert counts_for_fantasy_regular_season(game_id) is counts

    class Result:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

    class ReadOnlySession:
        def __init__(self):
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)
            assert statement.is_select
            if len(self.statements) == 1:
                return Result([(1, "nba-1", {"eligible_positions": [{"position": "C"}]})])
            if "player_schedule" not in str(statement.compile()):
                return Result([])  # Slice 4 manifest/assignment reads: no evidence
            return Result([_schedule_row("nba-1", game_id, status, datetime.now(timezone.utc), code=code)])

    session = ReadOnlySession()
    import asyncio

    plan = asyncio.run(get_lineup_analysis(
        session,
        "478.l.50505",
        "478.l.50505.t.9",
        today,
    ))
    player = plan.recommended_bench[0]
    assert player.completed_games == completed
    assert player.known_scheduled_games == scheduled
    assert all(statement.is_select for statement in session.statements)


@pytest.mark.parametrize(
    ("code", "status", "expected_games"),
    [
        (None, None, None),
        (1, "", None),
        (1, "TBD", None),
        (1, "Mystery status", None),
        (3, "Not Final", None),
        (1, "Not Cancelled", None),
        # Slice 3: the text label alone (never seen in persisted NBA data) is no longer trusted.
        (None, "Scheduled", None),
        (1, "Scheduled", None),
        ("1", "7:00 pm ET", None),
        (2, "In Progress", None),
        (None, "7:00 pm ET", None),
        (1, "7:00 pm ET", 1),
        (1, "10:30 am ET", 1),
    ],
)
def test_schedule_status_allowlist_fails_closed_for_unknown_labels(
    monkeypatch, code, status, expected_games,
):
    from app.features.lineup import service
    import asyncio

    today = datetime.now(PACIFIC).date()
    context = _empty_context()
    candidate = SimpleNamespace(
        player_id=1,
        player_name="Status test player",
        position="PG",
        identity_mapping_state="EXACT_ID",
        yahoo_status=None,
        decision_status_state="NO_CURRENT_YAHOO_DESIGNATION",
        ranking_value=SimpleNamespace(value=10.0, label="Historical blend"),
        schedule=SimpleNamespace(freshness="fresh", source_row_count=1),
    )
    context.roster_ids = [1]
    context.players = {1: candidate}

    async def loaded_context(*args):
        return context

    monkeypatch.setattr(service, "load_context", loaded_context)

    class Result:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

    class ReadOnlySession:
        def __init__(self):
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)
            assert statement.is_select
            if len(self.statements) == 1:
                return Result([(1, "nba-1", {"eligible_positions": [{"position": "PG"}]})])
            if "player_schedule" not in str(statement.compile()):
                return Result([])  # Slice 4 manifest/assignment reads: no evidence
            return Result([_schedule_row("nba-1", "0022600001", status, datetime.now(timezone.utc), code=code)])

    session = ReadOnlySession()
    plan = asyncio.run(get_lineup_analysis(
        session,
        "478.l.50505",
        "478.l.50505.t.9",
        today,
    ))

    if expected_games is None:
        assert plan.recommended_starters == []
        player = plan.recommended_bench[0]
        assert player.known_scheduled_games is None
        assert player.schedule_state == "PARTIAL"
        assert player.completed_games == 0
        assert plan.optimization_status == "INCOMPLETE"
    else:
        assert len(plan.recommended_starters) == 1
        assert plan.recommended_starters[0].known_scheduled_games == expected_games
    assert all(statement.is_select for statement in session.statements)


def test_today_schedule_imported_before_la_target_date_is_stale_not_playable(monkeypatch):
    from app.features.lineup import service
    import asyncio

    today = datetime.now(PACIFIC).date()
    yesterday_import = datetime.combine(
        today - timedelta(days=1),
        datetime.min.time(),
        tzinfo=PACIFIC,
    )
    context = _empty_context()
    context.roster_ids = [1]
    context.players = {
        1: SimpleNamespace(
            player_id=1,
            player_name="Stale today schedule player",
            position="PG",
            identity_mapping_state="EXACT_ID",
            yahoo_status=None,
            decision_status_state="UNKNOWN",
            ranking_value=SimpleNamespace(value=10.0, label="Historical blend"),
            schedule=SimpleNamespace(freshness="fresh", source_row_count=1),
        )
    }

    async def loaded_context(*args):
        return context

    monkeypatch.setattr(service, "load_context", loaded_context)

    class Result:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

    class ReadOnlySession:
        def __init__(self):
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)
            assert statement.is_select
            if len(self.statements) == 1:
                return Result([(1, "nba-1", {"eligible_positions": [{"position": "PG"}]})])
            if "player_schedule" not in str(statement.compile()):
                return Result([])  # Slice 4 manifest/assignment reads: no evidence
            return Result([
                _schedule_row("nba-1", "0022600001", "7:00 pm ET", yesterday_import),
                _schedule_row("nba-1", "0022600002", "Final", yesterday_import, code=3),
            ])

    session = ReadOnlySession()
    plan = asyncio.run(get_lineup_analysis(
        session,
        "478.l.50505",
        "478.l.50505.t.9",
        today,
    ))

    assert plan.recommended_starters == []
    assert plan.recommended_bench[0].known_scheduled_games is None
    assert plan.recommended_bench[0].schedule_state == "STALE"
    assert plan.recommended_bench[0].completed_games == 1
    assert plan.schedule_coverage == "STALE"
    assert plan.optimization_status == "INCOMPLETE"


def test_duplicate_internal_roster_ids_for_nba_player_are_blocked_from_schedule_mapping(monkeypatch):
    from app.features.lineup import service
    import asyncio

    today = datetime.now(PACIFIC).date()
    context = _empty_context()
    context.roster_ids = [1, 2]
    context.players = {
        internal_id: SimpleNamespace(
            player_id=internal_id,
            player_name=f"Collision player {internal_id}",
            position="PG",
            identity_mapping_state="EXACT_ID",
            yahoo_status=None,
            decision_status_state="UNKNOWN",
            ranking_value=SimpleNamespace(value=10.0, label="Historical blend"),
            schedule=SimpleNamespace(freshness="fresh", source_row_count=1),
        )
        for internal_id in context.roster_ids
    }

    async def loaded_context(*args):
        return context

    monkeypatch.setattr(service, "load_context", loaded_context)

    class Result:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

    class ReadOnlySession:
        def __init__(self):
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)
            assert statement.is_select
            if len(self.statements) == 1:
                payload = {"eligible_positions": [{"position": "PG"}]}
                return Result([(1, "nba-1", payload), (2, "nba-1", payload)])
            if "player_schedule" not in str(statement.compile()):
                return Result([])  # Slice 4 manifest/assignment reads: no evidence
            return Result([_schedule_row("nba-1", "0022600001", "7:00 pm ET", datetime.now(timezone.utc))])

    session = ReadOnlySession()
    plan = asyncio.run(get_lineup_analysis(
        session,
        "478.l.50505",
        "478.l.50505.t.9",
        today,
    ))

    assert all(statement.is_select for statement in session.statements)
    assert plan.recommended_starters == []
    assert {row.player_id for row in plan.recommended_bench} == {"1", "2"}
    assert all(row.known_scheduled_games is None for row in plan.recommended_bench)
    assert plan.optimization_status == "INCOMPLETE"
    assert plan.schedule_coverage == "UNAVAILABLE"
    assert any("collision" in item.lower() for item in plan.uncertainty)
    assert any("collision" in item.lower() for item in plan.blockers)


def test_service_rejects_league_identity_mismatch(monkeypatch):
    from app.features.lineup import service
    import asyncio

    context = _empty_context()
    context.league.league_key = "foreign-league"

    async def loaded_context(*args):
        return context

    monkeypatch.setattr(service, "load_context", loaded_context)
    with pytest.raises(HTTPException) as error:
        asyncio.run(get_lineup_analysis(
            object(),
            "478.l.50505",
            "478.l.50505.t.9",
            datetime.now(PACIFIC).date(),
        ))
    assert error.value.status_code == 404


def test_database_only_analysis_uses_selects_and_makes_no_http_provider_calls(monkeypatch):
    import asyncio

    import httpx
    from app.features.lineup import service

    today = fantasy_date()
    context = _empty_context()
    context.roster_ids = [1]
    context.players = {
        1: SimpleNamespace(
            player_id=1,
            player_name="Persisted Lineup Player",
            identity_mapping_state="EXACT_ID",
            mapping_diagnostic=None,
            schedule=SimpleNamespace(freshness="fresh", source_row_count=1),
            ranking_value=SimpleNamespace(value=10.0, label="Persisted historical blend"),
            data_quality={},
            decision_status_state="UNKNOWN",
            yahoo_status=None,
        )
    }
    context.roster_capacity = SimpleNamespace(assignments=[
        SimpleNamespace(
            player_id=1,
            roster_slot="BN",
            slot_kind="bench",
            eligible_positions_known=True,
        )
    ])

    async def loaded_context(*args):
        return context

    monkeypatch.setattr(service, "load_context", loaded_context)

    outbound_attempts = []

    def reject_outbound(*args, **kwargs):
        outbound_attempts.append((args, kwargs))
        raise AssertionError("database-only lineup analysis must not make HTTP/provider requests")

    # The lineup call chain reaches only SQLAlchemy and the patched persisted context; HTTPX's
    # sync/async transport entry points are guarded against unexpected provider integration.
    monkeypatch.setattr(httpx.Client, "request", reject_outbound)
    monkeypatch.setattr(httpx.AsyncClient, "request", reject_outbound)

    class Result:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

    class SelectOnlySession:
        def __init__(self):
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)
            assert statement.is_select
            if len(self.statements) == 1:
                return Result([
                    (1, "nba-1", {"eligible_positions": [{"position": "PG"}]})
                ])
            return Result([])

    session = SelectOnlySession()
    plan = asyncio.run(get_lineup_analysis(
        session,
        "478.l.50505",
        "478.l.50505.t.9",
        today,
    ))

    assert plan.league_key == "478.l.50505"
    assert len(session.statements) == 4, "identity, schedule, team-schedule manifest and NBA team assignment reads"
    assert all(statement.is_select for statement in session.statements)
    assert not outbound_attempts


def test_analysis_window_uses_la_dates_and_dst_calendar_boundaries():
    from fastapi import HTTPException

    today = date(2027, 3, 14)
    validate_analysis_date(today, today)
    validate_analysis_date(today + timedelta(days=13), today)
    try:
        validate_analysis_date(today + timedelta(days=14), today)
    except HTTPException as error:
        assert error.status_code == 422
    else:
        raise AssertionError("day 14 must be rejected")

    before = datetime(2027, 3, 14, 9, 59, tzinfo=timezone.utc)
    after = datetime(2027, 3, 14, 10, 1, tzinfo=timezone.utc)
    assert fantasy_date(before) == fantasy_date(after) == date(2027, 3, 14)
    assert before.astimezone(PACIFIC).utcoffset() != after.astimezone(PACIFIC).utcoffset()
