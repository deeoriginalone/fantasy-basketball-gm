"""Weekly Points Maximizer V2: read-only roster - drop + add lineup scenario over a rolling window.

Synthetic fixtures only (no production data). The scenario reuses the existing per-date exact assignment; these
tests pin that it never zero-fills unknown evidence, never writes, and stays a bounded number of SELECTs.
"""

import asyncio
import re
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.database import get_session
from app.features.lineup.contracts import LineupScenarioResponse
from app.features.lineup.router import router
from app.features.waivers.admission import heavy_read_slot

LEAGUE = "478.l.50505"
TEAM = "478.l.50505.t.9"
NOW = datetime(2026, 12, 26, 20, 0, tzinfo=timezone.utc)  # 12:00 PST, Saturday
TODAY = date(2026, 12, 26)
D = [TODAY + timedelta(days=offset) for offset in range(14)]
IMPORTED = datetime(2026, 12, 26, 15, 17, 30, tzinfo=timezone.utc)
ADD, DROP = 9, 5
ADD2 = 10


def _player(internal_id, name, position, value, *, status="NO_CURRENT_YAHOO_DESIGNATION", yahoo_status=None,
            availability="UNROSTERED_FROM_COMPLETE_ROSTER_SNAPSHOT"):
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
        availability_classification=availability,
    )


def _roster():
    return {
        1: ("nba-1", _player(1, "Synthetic Guard A", "PG", 30.0, availability="ROSTERED_BY_MANAGER"), "BN"),
        2: ("nba-2", _player(2, "Synthetic Guard B", "PG", 20.0, availability="ROSTERED_BY_MANAGER"), "BN"),
        3: ("nba-3", _player(3, "Synthetic Center C", "C", 25.0, availability="ROSTERED_BY_MANAGER"), "BN"),
        4: ("nba-4", _player(4, "Synthetic Injured D", "C", 40.0, yahoo_status="INJ",
                             availability="ROSTERED_BY_MANAGER"), "IL"),
        5: ("nba-5", _player(5, "Synthetic Wing E", "SF", 10.0, availability="ROSTERED_BY_MANAGER"), "BN"),
    }


def _context(*, add_value=15.0, add_position="SF", extra=None):
    roster = _roster()
    players = {internal_id: row[1] for internal_id, row in roster.items()}
    players[ADD] = _player(ADD, "Synthetic Free Agent F", add_position, add_value)
    players[ADD2] = _player(ADD2, "Synthetic Free Agent H", "PG", 18.0)
    players[77] = _player(77, "Synthetic Other Team G", "PG", 50.0, availability="ROSTERED_BY_OTHER_TEAM")
    players.update(extra or {})
    return SimpleNamespace(
        league=SimpleNamespace(league_key=LEAGUE, season=2026),
        players=players,
        roster_ids=list(roster),
        slots=["PG", "C", "UTIL"],
        quality={"schedule": SimpleNamespace(as_of=IMPORTED)},
        roster_capacity=SimpleNamespace(assignments=[
            SimpleNamespace(
                player_id=internal_id,
                roster_slot=slot,
                slot_kind="injury" if slot == "IL" else "bench",
                eligible_positions_known=True,
            )
            for internal_id, (_nba, _row, slot) in roster.items()
        ]),
    )


# Per-date games (None = unknown, never zero). Player 4 is on IL with no games.
GAMES = {
    1: [D[0], D[1], D[3]],
    2: [D[0], D[1], D[2]],
    3: [D[0], D[2]],
    4: [],
    5: [D[0]],
    ADD: [D[0], D[1], D[3], D[4]],
    ADD2: [D[2], D[5]],
}


def _evidence(ids, dates, *, unknown=None):
    """Explicit per-date evidence: a verified zero is (0, 0); `unknown` maps id -> dates with unknown games."""
    from app.features.lineup.service import DateScheduleEvidence

    unknown = unknown or {}
    evidence = {}
    for day in dates:
        row = DateScheduleEvidence()
        for internal_id in ids:
            if day in unknown.get(internal_id, ()):
                continue
            row.date_games[internal_id] = (1 if day in GAMES[internal_id] else 0, 0)
            row.verified_ids.add(internal_id)
        evidence[day] = row
    return evidence


def _inputs(context=None, *, add_positions=("SF",)):
    from app.features.lineup.service import LineupInputs

    context = context or _context()
    eligible = {internal_id: (row[1].position,) for internal_id, row in _roster().items()}
    eligible[ADD] = add_positions
    return LineupInputs(
        context=context,
        eligible_positions=eligible,
        nba_id_to_internal={f"nba-{i}": i for i in [*context.roster_ids, ADD]},
        schedule_collision_ids=set(),
        query_nba_ids={f"nba-{i}" for i in [*context.roster_ids, ADD]},
        season="2026-27",
    )


def _assemble(inputs=None, *, window="next_7_days", unknown=None):
    from app.features.lineup.service import assemble_scenario, scenario_dates

    inputs = inputs or _inputs()
    dates = scenario_dates(TODAY, 2026, window)
    roster = list(inputs.context.roster_ids)
    scenario_ids = [pid for pid in roster if pid != DROP] + [ADD]
    return assemble_scenario(
        inputs,
        team_key=TEAM,
        add_id=ADD,
        drop_id=DROP,
        window=window,
        dates=dates,
        now=NOW,
        baseline_evidence=_evidence(roster, dates, unknown=unknown),
        scenario_evidence=_evidence(scenario_ids, dates, unknown=unknown),
    )


# ---- window -------------------------------------------------------------------------------------------------

def test_scenario_windows_are_rolling_pacific_dates_clipped_to_the_planning_window():
    from app.features.lineup.service import scenario_dates

    # 2026-12-26 is a Saturday: rest of week is Saturday + Sunday.
    assert scenario_dates(TODAY, 2026, "this_week") == D[:2]
    assert scenario_dates(TODAY, 2026, "next_7_days") == D[:7]
    assert scenario_dates(TODAY, 2026, "next_14_days") == D
    assert scenario_dates(date(2026, 12, 21), 2026, "this_week")[-1] == date(2026, 12, 27)


# ---- usable starts ------------------------------------------------------------------------------------------

def test_add_gains_usable_starts_on_dates_the_drop_has_no_game():
    response = _assemble()
    assert isinstance(response, LineupScenarioResponse)
    assert response.executable is False
    assert response.label == "ROLLING WINDOW (not the Yahoo matchup week)"
    assert (response.window_start, response.window_end) == (D[0], D[6])
    by_date = {row.date: row for row in response.days}
    # Drop has no game on D3/D4; the add fills the open UTIL slot there.
    assert (by_date[D[3]].baseline_usable_starts, by_date[D[3]].scenario_usable_starts) == (1, 2)
    assert (by_date[D[4]].baseline_usable_starts, by_date[D[4]].scenario_usable_starts) == (0, 1)
    assert response.totals.usable_starts_delta == 2
    assert response.totals.add_usable_starts == 2
    assert response.totals.drop_usable_starts == 0
    assert response.totals.state == "COMPLETE"


def test_slot_contention_makes_scheduled_game_gain_larger_than_usable_start_gain():
    response = _assemble()
    by_date = {row.date: row for row in response.days}
    # D0 and D1: the add has a game but the only slot he fits (UTIL) is taken by a higher-value guard.
    assert by_date[D[1]].scenario_scheduled_games == by_date[D[1]].baseline_scheduled_games + 1
    assert by_date[D[1]].scenario_usable_starts == by_date[D[1]].baseline_usable_starts
    assert response.totals.scheduled_games_delta == 3
    assert response.totals.usable_starts_delta == 2
    assert response.totals.scheduled_games_delta > response.totals.usable_starts_delta


def test_historical_rate_estimate_is_available_only_when_every_date_is_value_complete():
    response = _assemble()
    estimate = response.historical_rate_estimate
    assert estimate.state == "AVAILABLE"
    assert estimate.label == "HISTORICAL-RATE SCENARIO ESTIMATE"
    assert estimate.baseline == pytest.approx(sum(row.baseline_value_total for row in response.days))
    assert estimate.scenario == pytest.approx(sum(row.scenario_value_total for row in response.days))
    # Gains: D3 and D4 add starts at 15.0 each.
    assert estimate.delta == pytest.approx(30.0)
    assert "not a projection" in estimate.basis


def test_unknown_add_eligibility_is_incomplete_and_not_estimable_never_zero_filled():
    response = _assemble(_inputs(add_positions=None))
    by_date = {row.date: row for row in response.days}
    assert by_date[D[3]].scenario_status == "INCOMPLETE"
    assert response.totals.state == "INCOMPLETE"
    assert D[3] in response.totals.incomplete_dates
    estimate = response.historical_rate_estimate
    assert estimate.state == "NOT_ESTIMABLE"
    assert (estimate.baseline, estimate.scenario, estimate.delta) == (None, None, None)
    assert estimate.reasons


def test_unknown_add_value_is_not_estimable():
    response = _assemble(_inputs(_context(add_value=None)))
    estimate = response.historical_rate_estimate
    assert estimate.state == "NOT_ESTIMABLE"
    assert estimate.delta is None
    assert any("value" in reason.lower() for reason in estimate.reasons)


def test_unknown_add_schedule_is_incomplete_not_counted_as_zero():
    response = _assemble(unknown={ADD: [D[2]]})
    by_date = {row.date: row for row in response.days}
    assert by_date[D[2]].scenario_status == "INCOMPLETE"
    assert by_date[D[2]].scenario_unknown_schedule_players == 1
    assert response.totals.state == "INCOMPLETE"
    assert response.historical_rate_estimate.state == "NOT_ESTIMABLE"


def test_dropped_injured_player_frees_the_injury_slot_without_becoming_a_starter():
    from app.features.lineup.service import assemble_scenario, scenario_dates

    inputs = _inputs()
    dates = scenario_dates(TODAY, 2026, "next_7_days")
    roster = list(inputs.context.roster_ids)
    scenario_ids = [pid for pid in roster if pid != 4] + [ADD]
    response = assemble_scenario(
        inputs, team_key=TEAM, add_id=ADD, drop_id=4, window="next_7_days", dates=dates, now=NOW,
        baseline_evidence=_evidence(roster, dates), scenario_evidence=_evidence(scenario_ids, dates),
    )
    assert response.drop_player_id == 4
    assert response.totals.drop_usable_starts == 0
    assert response.totals.add_usable_starts >= 2


# ---- validation ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("add_id", "drop_id", "status"),
    [
        (ADD, ADD, 422),      # add == drop
        (ADD, 12345, 422),    # drop not on the configured roster
        (424242, DROP, 404),  # unknown add identity
        (1, DROP, 422),       # add already on the configured roster
        (77, DROP, 422),      # add rostered by another team in the persisted snapshot
    ],
)
def test_scenario_player_validation(add_id, drop_id, status):
    from app.features.lineup.service import validate_scenario_players

    with pytest.raises(HTTPException) as error:
        validate_scenario_players(_context(), add_id, drop_id)
    assert error.value.status_code == status


def test_valid_scenario_players_pass_validation():
    from app.features.lineup.service import validate_scenario_players

    validate_scenario_players(_context(), ADD, DROP)


# ---- session level: bounded SELECTs, no writes, plan parity ------------------------------------------------

def _game(nba_id, game_id, day, *, code=1, text="7:00 pm ET", postponed="N", imported=IMPORTED):
    return (nba_id, game_id, day, text, imported, code, postponed, text, day)


SCHEDULE = [
    _game(f"nba-{pid}", f"00226{pid:03d}{index:02d}", day)
    for pid, days in GAMES.items() for index, day in enumerate(days)
]


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class ScenarioSession:
    """Select-only fake dispatching by table: roster identity, add identity, schedule; others return no rows."""

    def __init__(self, *, add_payload=None, add_nba=None):
        self.statements = []
        self.add_payload = {"eligible_positions": [{"position": "SF"}]} if add_payload is None else add_payload
        # Synthetic identity overrides: add id -> NBA id (e.g. an add sharing a roster player's NBA id).
        self.add_nba = add_nba or {}

    async def execute(self, statement):
        self.statements.append(statement)
        assert statement.is_select
        sql = str(statement.compile())
        if "player_schedule" in sql:
            bounds = sorted(v for v in statement.compile().params.values() if isinstance(v, date))
            return _Result([row for row in SCHEDULE if bounds[0] <= row[2] <= bounds[-1]])
        if re.search(r"FROM rosters\b", sql):
            return _Result([
                (pid, nba_id, {"eligible_positions": [{"position": row.position}]})
                for pid, (nba_id, row, _slot) in _roster().items()
            ])
        if re.search(r"FROM players\b", sql):
            wanted = set()
            for value in statement.compile().params.values():
                wanted.update(value if isinstance(value, (list, tuple)) else [value])
            payloads = {ADD: self.add_payload, ADD2: {"eligible_positions": [{"position": "PG"}]}}
            return _Result([
                (pid, self.add_nba.get(pid, f"nba-{pid}"), payload)
                for pid, payload in payloads.items() if pid in wanted
            ])
        return _Result([])

    def add(self, *_args, **_kwargs):
        raise AssertionError("scenario must not write")

    async def commit(self):
        raise AssertionError("scenario must not commit")

    async def flush(self):
        raise AssertionError("scenario must not flush")


@pytest.fixture
def patched_context(monkeypatch):
    from app.features.lineup import service

    calls = []

    async def loaded_context(*args):
        calls.append(args)
        return _context()

    monkeypatch.setattr(service, "load_context", loaded_context)
    return calls


def _scenario(session, *, add_id=ADD, drop_id=DROP, window="next_7_days"):
    from app.features.lineup.service import get_lineup_scenario

    return asyncio.run(get_lineup_scenario(
        session, LEAGUE, TEAM, add_player_id=add_id, drop_player_id=drop_id, window=window, now=NOW,
    ))


def test_scenario_loads_context_once_with_a_bounded_number_of_selects_and_no_provider(patched_context, monkeypatch):
    import httpx

    def reject_outbound(*args, **kwargs):
        raise AssertionError("the scenario must not contact a provider")

    monkeypatch.setattr(httpx.Client, "request", reject_outbound)
    monkeypatch.setattr(httpx.AsyncClient, "request", reject_outbound)
    session = ScenarioSession()
    response = _scenario(session)
    assert len(patched_context) == 1
    # roster identity, add identity, one batched schedule read, team-schedule manifest, NBA team assignments.
    assert len(session.statements) == 5
    assert all(statement.is_select for statement in session.statements)
    assert response.add_player_name == "Synthetic Free Agent F"
    assert response.drop_player_name == "Synthetic Wing E"
    assert [row.date for row in response.days] == D[:7]
    # Fourteen days of a fourteen-day window do not add statements.
    session_14 = ScenarioSession()
    _scenario(session_14, window="next_14_days")
    assert len(session_14.statements) == 5


def test_scenario_without_manifest_keeps_missing_rows_unknown(patched_context):
    response = _scenario(ScenarioSession())
    # No complete team-schedule manifest in this fake: absent rows stay unknown, so dates are INCOMPLETE.
    assert response.totals.state == "INCOMPLETE"
    assert response.historical_rate_estimate.state == "NOT_ESTIMABLE"


def test_scenario_add_without_persisted_eligibility_is_incomplete(patched_context):
    response = _scenario(ScenarioSession(add_payload={"display_position": "SF"}))
    by_date = {row.date: row for row in response.days}
    assert by_date[D[3]].scenario_status == "INCOMPLETE"
    assert response.historical_rate_estimate.state == "NOT_ESTIMABLE"


def test_scenario_baseline_matches_the_existing_plan_for_the_same_inputs(patched_context):
    from app.features.lineup.service import get_lineup_plan

    plan_session = ScenarioSession()
    plan = asyncio.run(get_lineup_plan(plan_session, LEAGUE, TEAM, now=NOW))
    assert len(plan_session.statements) == 4, "the existing plan statement budget is unchanged"
    scenario = _scenario(ScenarioSession(), window="next_14_days")
    for plan_day, scenario_day in zip(plan.days, scenario.days):
        assert plan_day.fantasy_date == scenario_day.date
        assert plan_day.known_playable_starts == scenario_day.baseline_usable_starts
        assert plan_day.known_scheduled_games == scenario_day.baseline_scheduled_games
        assert plan_day.optimization_status == scenario_day.baseline_status
        assert plan_day.known_value_total == scenario_day.baseline_value_total
        assert len(plan_day.open_starting_slots) == scenario_day.baseline_open_slots


@pytest.mark.parametrize(
    ("add_id", "drop_id", "status"),
    [(ADD, ADD, 422), (ADD, 12345, 422), (424242, DROP, 404), (1, DROP, 422), (77, DROP, 422)],
)
def test_scenario_service_rejects_invalid_players_before_schedule_reads(patched_context, add_id, drop_id, status):
    session = ScenarioSession()
    with pytest.raises(HTTPException) as error:
        _scenario(session, add_id=add_id, drop_id=drop_id)
    assert error.value.status_code == status
    assert not any("player_schedule" in str(statement.compile()) for statement in session.statements)


# ---- route --------------------------------------------------------------------------------------------------

def _route():
    return next(route for route in router.routes if route.path.endswith("/lineup/scenario"))


def test_scenario_route_is_get_only_with_admission_before_session():
    route = _route()
    assert route.methods == {"GET"}
    assert route.path == "/api/v1/leagues/{league_key}/teams/{team_key}/lineup/scenario"
    assert route.response_model is LineupScenarioResponse
    assert route.dependencies[0].dependency is heavy_read_slot
    order = [item.call for item in route.dependant.dependencies]
    assert order.index(heavy_read_slot) < order.index(get_session)


def test_scenario_endpoint_rejects_foreign_team_bad_window_and_post(monkeypatch):
    from app.main import app

    calls = []

    async def session_override():
        yield SimpleNamespace()

    async def forbidden(*args, **kwargs):
        calls.append(args)
        raise AssertionError("invalid requests must not reach the scenario")

    monkeypatch.setattr("app.features.lineup.router.get_lineup_scenario", forbidden)
    monkeypatch.setattr(
        "app.features.lineup.router.get_settings", lambda: SimpleNamespace(waiver_manager_team_key=TEAM),
    )
    app.dependency_overrides[get_session] = session_override
    base = f"/api/v1/leagues/{LEAGUE}/teams"
    try:
        with TestClient(app) as client:
            foreign = client.get(f"{base}/other/lineup/scenario?add_player_id=9&drop_player_id=5")
            bad_window = client.get(f"{base}/{TEAM}/lineup/scenario?add_player_id=9&drop_player_id=5&window=ros")
            missing = client.get(f"{base}/{TEAM}/lineup/scenario?add_player_id=9")
            same = client.get(f"{base}/{TEAM}/lineup/scenario?add_player_id=5&drop_player_id=5")
            posted = client.post(f"{base}/{TEAM}/lineup/scenario?add_player_id=9&drop_player_id=5")
        assert foreign.status_code == 422
        assert bad_window.status_code == 422
        assert missing.status_code == 422
        assert same.status_code == 422
        assert posted.status_code == 405
        assert not calls
    finally:
        app.dependency_overrides.pop(get_session, None)


# ---- batch: <=5 pairs share ONE context/input load ----------------------------------------------------------

def _batch(session, pairs, *, window="next_7_days"):
    from app.features.lineup.service import get_lineup_scenarios

    return asyncio.run(get_lineup_scenarios(session, LEAGUE, TEAM, pairs=pairs, window=window, now=NOW))


def _comparable(scenario):
    return scenario.model_dump(exclude={"generated_at"})


def test_batch_results_equal_individual_scenarios_in_request_order(patched_context):
    pairs = [(ADD2, 2), (ADD, DROP), (ADD, 3)]
    batch = _batch(ScenarioSession(), pairs, window="next_14_days")
    assert [(item.add_player_id, item.drop_player_id) for item in batch.results] == pairs
    assert all(item.status == "OK" and item.error is None for item in batch.results)
    for item, (add_id, drop_id) in zip(batch.results, pairs):
        single = _scenario(ScenarioSession(), add_id=add_id, drop_id=drop_id, window="next_14_days")
        assert _comparable(item.scenario) == _comparable(single)
    assert batch.window == "next_14_days"
    assert batch.window_start == D[0] and batch.window_end == D[13]
    assert batch.executable is False


@pytest.mark.parametrize("count", [1, 3, 5])
def test_batch_loads_context_once_with_the_same_bounded_selects_for_any_pair_count(patched_context, count):
    pairs = [(ADD, DROP), (ADD2, DROP), (ADD, 2), (ADD2, 3), (ADD, 1)][:count]
    session = ScenarioSession()
    batch = _batch(session, pairs)
    assert len(patched_context) == 1
    # roster identity, ONE add-identity read for every add, one schedule read, manifest, NBA team assignments.
    assert len(session.statements) == 5
    assert all(statement.is_select for statement in session.statements)
    assert len(batch.results) == count


@pytest.mark.parametrize("pairs", [[], [(ADD, DROP)] * 1 + [(ADD2, DROP), (ADD, 2), (ADD2, 3), (ADD, 1), (ADD2, 2)]])
def test_batch_rejects_empty_or_more_than_five_pairs_before_any_read(patched_context, pairs):
    session = ScenarioSession()
    with pytest.raises(HTTPException) as error:
        _batch(session, pairs)
    assert error.value.status_code == 422
    assert not session.statements and not patched_context


def test_batch_rejects_duplicate_pairs(patched_context):
    with pytest.raises(HTTPException) as error:
        _batch(ScenarioSession(), [(ADD, DROP), (ADD, DROP)])
    assert error.value.status_code == 422


def test_batch_returns_per_pair_validation_errors_inline_without_failing_valid_pairs(patched_context):
    pairs = [(77, DROP), (ADD, DROP), (424242, DROP), (ADD, ADD), (ADD2, 12345)]
    batch = _batch(ScenarioSession(), pairs)
    by_pair = {(item.add_player_id, item.drop_player_id): item for item in batch.results}
    assert [(item.add_player_id, item.drop_player_id) for item in batch.results] == pairs
    assert by_pair[(ADD, DROP)].status == "OK" and by_pair[(ADD, DROP)].scenario is not None
    assert _comparable(by_pair[(ADD, DROP)].scenario) == _comparable(_scenario(ScenarioSession()))
    for pair, status in {(77, DROP): 422, (424242, DROP): 404, (ADD, ADD): 422, (ADD2, 12345): 422}.items():
        item = by_pair[pair]
        assert item.status == "ERROR" and item.scenario is None
        assert item.error.status_code == status and item.error.detail


def test_batch_with_only_invalid_pairs_reads_no_schedule(patched_context):
    session = ScenarioSession()
    batch = _batch(session, [(77, DROP), (424242, DROP)])
    assert [item.status for item in batch.results] == ["ERROR", "ERROR"]
    assert not any("player_schedule" in str(statement.compile()) for statement in session.statements)


def test_batch_add_without_persisted_eligibility_is_incomplete_only_for_that_pair(patched_context):
    batch = _batch(ScenarioSession(add_payload={"display_position": "SF"}), [(ADD, DROP), (ADD2, DROP)])
    first, second = batch.results
    assert {row.date: row for row in first.scenario.days}[D[3]].scenario_status == "INCOMPLETE"
    assert first.scenario.historical_rate_estimate.state == "NOT_ESTIMABLE"
    assert _comparable(second.scenario) == _comparable(_scenario(ScenarioSession(), add_id=ADD2, drop_id=DROP))


def test_batch_route_is_get_only_with_admission_before_session():
    from app.features.lineup.contracts import LineupScenarioBatchResponse

    route = next(route for route in router.routes if route.path.endswith("/lineup/scenarios"))
    assert route.methods == {"GET"}
    assert route.path == "/api/v1/leagues/{league_key}/teams/{team_key}/lineup/scenarios"
    assert route.response_model is LineupScenarioBatchResponse
    assert route.dependencies[0].dependency is heavy_read_slot
    order = [item.call for item in route.dependant.dependencies]
    assert order.index(heavy_read_slot) < order.index(get_session)


def test_batch_endpoint_parses_pairs_and_rejects_malformed_requests(monkeypatch):
    from app.features.lineup.contracts import LineupScenarioBatchResponse
    from app.main import app

    calls = []

    async def session_override():
        yield SimpleNamespace()

    async def recorded(session, league_key, team_key, *, pairs, window):
        calls.append((pairs, window))
        return LineupScenarioBatchResponse(
            league_key=league_key, team_key=team_key, generated_at=NOW, window=window,
            window_start=TODAY, window_end=TODAY, results=[],
        )

    monkeypatch.setattr("app.features.lineup.router.get_lineup_scenarios", recorded)
    monkeypatch.setattr(
        "app.features.lineup.router.get_settings", lambda: SimpleNamespace(waiver_manager_team_key=TEAM),
    )
    app.dependency_overrides[get_session] = session_override
    base = f"/api/v1/leagues/{LEAGUE}/teams"
    try:
        with TestClient(app) as client:
            ok = client.get(f"{base}/{TEAM}/lineup/scenarios?pairs=9:5,10:2&window=next_7_days")
            rejected = [
                client.get(f"{base}/other/lineup/scenarios?pairs=9:5"),
                client.get(f"{base}/{TEAM}/lineup/scenarios"),
                client.get(f"{base}/{TEAM}/lineup/scenarios?pairs="),
                client.get(f"{base}/{TEAM}/lineup/scenarios?pairs=9-5"),
                client.get(f"{base}/{TEAM}/lineup/scenarios?pairs=a:5"),
                client.get(f"{base}/{TEAM}/lineup/scenarios?pairs=9:5,9:5"),
                client.get(f"{base}/{TEAM}/lineup/scenarios?pairs=1:2,3:4,5:6,7:8,9:10,11:12"),
                client.get(f"{base}/{TEAM}/lineup/scenarios?pairs=9:5&window=ros"),
            ]
            posted = client.post(f"{base}/{TEAM}/lineup/scenarios?pairs=9:5")
        assert ok.status_code == 200
        assert calls == [([(9, 5), (10, 2)], "next_7_days")]
        assert [response.status_code for response in rejected] == [422] * len(rejected)
        assert posted.status_code == 405
    finally:
        app.dependency_overrides.pop(get_session, None)


# ---- r3: pair isolation (collision detection and team verification are per scenario roster) -----------------

def _uncertainty_mentions(scenario, name):
    return [line for line in scenario.uncertainty if name in line and "collision" in line]


def test_add_sharing_a_roster_nba_id_leaves_the_baseline_equal_to_the_plan_and_marks_only_that_pair(
    patched_context,
):
    from app.features.lineup.service import get_lineup_plan

    plan = asyncio.run(get_lineup_plan(ScenarioSession(), LEAGUE, TEAM, now=NOW))
    # Synthetic identity defect: the add carries roster player 2's NBA id.
    batch = _batch(ScenarioSession(add_nba={ADD: "nba-2"}), [(ADD, DROP), (ADD2, DROP)], window="next_14_days")
    collided, clean = batch.results
    for result in (collided, clean):
        for plan_day, day in zip(plan.days, result.scenario.days):
            assert day.baseline_usable_starts == plan_day.known_playable_starts
            assert day.baseline_scheduled_games == plan_day.known_scheduled_games
            assert day.baseline_status == plan_day.optimization_status
            assert day.baseline_value_total == plan_day.known_value_total
            assert day.baseline_open_slots == len(plan_day.open_starting_slots)
    # Only the pair whose scenario roster contains both identities is marked as a collision.
    assert _uncertainty_mentions(collided.scenario, "Synthetic Free Agent F")
    assert _uncertainty_mentions(collided.scenario, "Synthetic Guard B")
    assert not _uncertainty_mentions(clean.scenario, "Synthetic Guard B")
    assert collided.scenario.historical_rate_estimate.state == "NOT_ESTIMABLE"
    assert _comparable(clean.scenario) == _comparable(
        _scenario(ScenarioSession(add_nba={ADD: "nba-2"}), add_id=ADD2, drop_id=DROP, window="next_14_days")
    )
    assert _comparable(collided.scenario) == _comparable(
        _scenario(ScenarioSession(add_nba={ADD: "nba-2"}), add_id=ADD, drop_id=DROP, window="next_14_days")
    )


def test_two_adds_sharing_an_nba_id_each_equal_their_single_endpoint_result(patched_context):
    shared = {ADD2: "nba-9"}  # ADD2 carries ADD's NBA id; they are never in the same scenario roster.
    pairs = [(ADD, DROP), (ADD2, DROP), (ADD2, 3)]
    batch = _batch(ScenarioSession(add_nba=shared), pairs, window="next_14_days")
    for item, (add_id, drop_id) in zip(batch.results, pairs):
        single = _scenario(ScenarioSession(add_nba=shared), add_id=add_id, drop_id=drop_id, window="next_14_days")
        assert item.status == "OK"
        assert _comparable(item.scenario) == _comparable(single)
        assert not [line for line in item.scenario.uncertainty if "collision" in line]


def test_team_assignment_counts_are_per_scenario_roster_and_not_undercounted(patched_context, monkeypatch):
    from app.features.lineup import service

    roster_nba = {f"nba-{pid}" for pid in _roster()}

    async def assignments(_session, nba_ids):
        # Only roster players have a verified NBA team assignment; the adds do not.
        return {nba_id: ("T1", 1, IMPORTED) for nba_id in nba_ids if nba_id in roster_nba}

    monkeypatch.setattr(service, "load_nba_team_assignments", assignments)
    monkeypatch.setattr(
        service, "verify_current_team",
        lambda _manifest, team_id, *_rest: (team_id, None) if team_id else (None, "unverified"),
    )
    captured = []
    original = service.assemble_scenario

    def recording(inputs, **kwargs):
        captured.append((kwargs["add_id"], inputs, kwargs["scenario_inputs"]))
        return original(inputs, **kwargs)

    monkeypatch.setattr(service, "assemble_scenario", recording)
    plan = asyncio.run(service.get_lineup_plan(ScenarioSession(), LEAGUE, TEAM, now=NOW))
    _batch(ScenarioSession(), [(ADD, DROP), (ADD2, 3)])
    assert len(captured) == 2
    for add_id, baseline, scenario in captured:
        assert baseline.schedule_completeness == plan.schedule_completeness
        assert baseline.schedule_completeness.verified_team_assignments == 5
        assert baseline.schedule_completeness.unverified_team_assignments == 0
        assert add_id not in baseline.current_team_ids
        # Scenario roster = 4 verified roster players + 1 unverified add; the drop is not counted.
        assert scenario.schedule_completeness.verified_team_assignments == 4
        assert scenario.schedule_completeness.unverified_team_assignments == 1
        assert add_id not in scenario.current_team_ids
    (_a, _b, first), (_c, _d, second) = captured
    assert set(first.current_team_ids) == {1, 2, 3, 4}
    assert set(second.current_team_ids) == {1, 2, 4, 5}
    assert ADD2 not in first.nba_id_to_internal.values() and ADD not in second.nba_id_to_internal.values()


# ---- r3 D-09: pairs accept ASCII digits only ----------------------------------------------------------------

@pytest.mark.parametrize("query", [
    "9:\u00b2",          # superscript two: isdigit() but not int()-parsable (was a 500)
    "\u0669:5",          # Arabic-Indic nine: was silently parsed as 9:5
    "9:\uff15",          # fullwidth five
    " 9:5", "9 :5", "+9:5", "-9:5", "9:5,", "9:5:1", ":5", "9:",
])
def test_batch_pairs_query_rejects_non_ascii_digits_and_malformed_items_with_422(monkeypatch, query):
    from app.main import app

    async def session_override():
        yield SimpleNamespace()

    async def forbidden(*args, **kwargs):
        raise AssertionError("malformed pairs must not reach the service")

    monkeypatch.setattr("app.features.lineup.router.get_lineup_scenarios", forbidden)
    monkeypatch.setattr(
        "app.features.lineup.router.get_settings", lambda: SimpleNamespace(waiver_manager_team_key=TEAM),
    )
    app.dependency_overrides[get_session] = session_override
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.get(
                f"/api/v1/leagues/{LEAGUE}/teams/{TEAM}/lineup/scenarios", params={"pairs": query},
            )
        assert response.status_code == 422, (query, response.status_code)
    finally:
        app.dependency_overrides.pop(get_session, None)


def test_batch_pairs_parser_accepts_plain_ascii_pairs():
    from app.features.lineup.router import _parse_pairs_query

    assert _parse_pairs_query("9:5,10:2") == [(9, 5), (10, 2)]
    assert _parse_pairs_query("0009:5") == [(9, 5)]


# ---- V2.1: single-date TODAY / TOMORROW windows ------------------------------------------------------------

SINGLE_DATE = "SINGLE PACIFIC DATE — not the Yahoo matchup week"


def test_v21_today_and_tomorrow_are_single_pacific_dates():
    from app.features.lineup.service import scenario_dates

    assert scenario_dates(TODAY, 2026, "today") == [D[0]]
    assert scenario_dates(TODAY, 2026, "tomorrow") == [D[1]]
    # Across a month/year boundary.
    assert scenario_dates(date(2026, 12, 31), 2026, "tomorrow") == [date(2027, 1, 1)]


@pytest.mark.parametrize("window, index", [("today", 0), ("tomorrow", 1)])
def test_v21_single_date_scenario_is_labelled_and_spans_one_date(window, index):
    scenario = _assemble(window=window)
    assert scenario.window == window
    assert scenario.window_start == scenario.window_end == D[index]
    assert [day.date for day in scenario.days] == [D[index]]
    assert scenario.label == SINGLE_DATE
    # Rolling windows keep the rolling label.
    assert _assemble(window="next_7_days").label != SINGLE_DATE


@pytest.mark.parametrize("window, index", [("today", 0), ("tomorrow", 1)])
def test_v21_single_date_batch_uses_the_same_window_and_label(patched_context, window, index):
    batch = _batch(ScenarioSession(), [(ADD, DROP)], window=window)
    assert batch.window == window
    assert batch.window_start == batch.window_end == D[index]
    assert batch.label == SINGLE_DATE
    assert batch.results[0].status == "OK"
    assert batch.results[0].scenario.label == SINGLE_DATE
    assert [day.date for day in batch.results[0].scenario.days] == [D[index]]


def test_v21_endpoints_accept_today_and_tomorrow(monkeypatch):
    from app.features.lineup.contracts import LineupScenarioBatchResponse
    from app.main import app

    calls = []

    async def session_override():
        yield SimpleNamespace()

    async def recorded_batch(session, league_key, team_key, *, pairs, window):
        calls.append(("batch", pairs, window))
        return LineupScenarioBatchResponse(
            league_key=league_key, team_key=team_key, generated_at=NOW, window=window,
            window_start=TODAY, window_end=TODAY, results=[],
        )

    async def recorded_single(session, league_key, team_key, *, add_player_id, drop_player_id, window):
        calls.append(("single", (add_player_id, drop_player_id), window))
        return _assemble(window=window)

    monkeypatch.setattr("app.features.lineup.router.get_lineup_scenarios", recorded_batch)
    monkeypatch.setattr("app.features.lineup.router.get_lineup_scenario", recorded_single)
    monkeypatch.setattr(
        "app.features.lineup.router.get_settings", lambda: SimpleNamespace(waiver_manager_team_key=TEAM),
    )
    app.dependency_overrides[get_session] = session_override
    base = f"/api/v1/leagues/{LEAGUE}/teams/{TEAM}/lineup"
    try:
        with TestClient(app) as client:
            responses = [
                client.get(f"{base}/scenarios?pairs=9:5&window=today"),
                client.get(f"{base}/scenarios?pairs=9:5&window=tomorrow"),
                client.get(f"{base}/scenario?add_player_id=9&drop_player_id=5&window=today"),
                client.get(f"{base}/scenario?add_player_id=9&drop_player_id=5&window=tomorrow"),
                client.get(f"{base}/scenarios?pairs=9:5&window=yesterday"),
            ]
        assert [response.status_code for response in responses] == [200, 200, 200, 200, 422]
        assert calls == [
            ("batch", [(9, 5)], "today"), ("batch", [(9, 5)], "tomorrow"),
            ("single", (9, 5), "today"), ("single", (9, 5), "tomorrow"),
        ]
        assert responses[3].json()["label"] == SINGLE_DATE
    finally:
        app.dependency_overrides.pop(get_session, None)
