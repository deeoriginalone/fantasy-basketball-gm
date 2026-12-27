"""Slice 4: NBA team-schedule completeness manifest and verified zero-game dates.

Test IDs: SC (manifest), TA (team assignment), ZG (date classification), SV (service/plan), DB (loader on PostgreSQL).
The implementation module is imported lazily so each test reports its own result.
"""

import asyncio
import importlib
import os
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.engine import make_url

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
LEAGUE = "478.l.50505"
TEAM = "478.l.50505.t.9"
NOW = datetime(2026, 12, 26, 20, 0, tzinfo=timezone.utc)  # 12:00 PST
TODAY = date(2026, 12, 26)
IMPORTED = datetime(2026, 12, 26, 15, 17, 30, tzinfo=timezone.utc)
SEASON = "2026-27"
SEASON_START = date(2026, 10, 20)
TEAMS = [f"16106127{index:02d}" for index in range(30)]
D = [TODAY + timedelta(days=offset) for offset in range(14)]


def _sc():
    return importlib.import_module("app.services.nba.schedule_completeness")


def _service():
    return importlib.import_module("app.features.lineup.service")


def season_games(*, yy=26, start=SEASON_START, imported=IMPORTED, teams=TEAMS):
    """A synthetic complete season: 82 circle-method rounds of 15 games, each round split over two dates."""
    ManifestGame = _sc().ManifestGame
    games = []
    number = 0
    others = teams[1:]
    for round_index in range(82):
        shift = round_index % 29
        order = [teams[0], *others[shift:], *others[:shift]]
        for index in range(15):
            first, second = order[index], order[29 - index]
            home, away = (first, second) if (round_index + index) % 2 == 0 else (second, first)
            number += 1
            day = start + timedelta(days=2 * round_index + (0 if index < 8 else 1))
            games.append(ManifestGame(f"002{yy:02d}{number:05d}", day, home, away, imported))
    return games


def complete_manifest(**kwargs):
    return _sc().build_team_schedule_manifest(SEASON, season_games(**kwargs))


# ---------------------------------------------------------------------------------------------------------------- SC


def test_sc01_synthetic_complete_season_is_complete_with_team_game_ids():
    sc = _sc()
    games = season_games()
    manifest = sc.build_team_schedule_manifest(SEASON, games)
    assert sc.SCHEDULE_COMPLETENESS_VERSION == "nba-team-schedule-completeness-v1"
    assert (sc.EXPECTED_TEAMS, sc.EXPECTED_GAMES_PER_TEAM, sc.EXPECTED_REGULAR_SEASON_GAMES) == (30, 82, 1230)
    assert manifest.state == "COMPLETE" and manifest.complete is True
    assert manifest.reasons == ()
    assert (manifest.regular_season_games, manifest.teams) == (1230, 30)
    assert manifest.season == SEASON
    assert manifest.snapshot_imported_at == IMPORTED
    first = games[0]
    assert manifest.team_game_ids(first.home_team_id, first.game_date) == frozenset({first.game_id})
    assert manifest.team_game_ids(first.away_team_id, first.game_date) == frozenset({first.game_id})
    # Every team has off-days: a date where it does not play is an empty set, not a missing key error.
    for team in TEAMS:
        played = sum(len(manifest.team_game_ids(team, SEASON_START + timedelta(days=n))) for n in range(164))
        assert played == 82
        assert any(not manifest.team_game_ids(team, SEASON_START + timedelta(days=n)) for n in range(164))
    assert manifest.team_game_ids("unknown-team", first.game_date) == frozenset()


def _assert_incomplete(manifest, fragment):
    assert manifest.state == "INCOMPLETE" and manifest.complete is False
    assert manifest.reasons, "an incomplete manifest explains itself"
    assert any(fragment.lower() in reason.lower() for reason in manifest.reasons), manifest.reasons
    some_team = TEAMS[0]
    assert all(
        manifest.team_game_ids(some_team, SEASON_START + timedelta(days=n)) == frozenset() for n in range(164)
    ), "an incomplete manifest never provides trusted team games"


def test_sc02_missing_game_is_incomplete():
    manifest = _sc().build_team_schedule_manifest(SEASON, season_games()[:-1])
    _assert_incomplete(manifest, "1229")
    assert manifest.regular_season_games == 1229


def test_sc03_duplicate_row_is_incomplete():
    games = season_games()
    _assert_incomplete(_sc().build_team_schedule_manifest(SEASON, [*games, games[0]]), "duplicate")


def test_sc04_null_team_is_incomplete():
    games = season_games()
    games[5] = replace(games[5], home_team_id=None)
    _assert_incomplete(_sc().build_team_schedule_manifest(SEASON, games), "home")


def test_sc05_home_equals_away_is_incomplete():
    games = season_games()
    games[5] = replace(games[5], away_team_id=games[5].home_team_id)
    _assert_incomplete(_sc().build_team_schedule_manifest(SEASON, games), "home")


def test_sc06_team_with_81_and_83_games_is_incomplete():
    games = season_games()
    # Round 0, game 0 is on the first date; game 14 is on the second date, so its team gains a game
    # without a same-date double while the replaced opponent loses one.
    replacement = games[14].home_team_id
    assert replacement not in {games[0].home_team_id, games[0].away_team_id}
    games[0] = replace(games[0], away_team_id=replacement)
    manifest = _sc().build_team_schedule_manifest(SEASON, games)
    _assert_incomplete(manifest, "82")
    assert not any("same date" in reason.lower() for reason in manifest.reasons)


def test_sc07_same_team_twice_on_a_date_is_incomplete():
    games = season_games()
    first_date = SEASON_START
    first_date_teams = {
        team for game in games if game.game_date == first_date for team in (game.home_team_id, game.away_team_id)
    }
    moved_index = next(
        index for index, game in enumerate(games[15:30], start=15)
        if game.home_team_id in first_date_teams or game.away_team_id in first_date_teams
    )
    games[moved_index] = replace(games[moved_index], game_date=first_date)
    _assert_incomplete(_sc().build_team_schedule_manifest(SEASON, games), "date")


def test_sc08_two_import_timestamps_are_incomplete():
    games = season_games()
    games[10] = replace(games[10], imported_at=IMPORTED + timedelta(seconds=1))
    _assert_incomplete(_sc().build_team_schedule_manifest(SEASON, games), "import")


def test_sc09_missing_import_timestamp_is_incomplete():
    games = [replace(game, imported_at=None) for game in season_games()]
    manifest = _sc().build_team_schedule_manifest(SEASON, games)
    _assert_incomplete(manifest, "import")
    assert manifest.snapshot_imported_at is None


def test_sc10_wrong_season_digits_are_incomplete():
    _assert_incomplete(_sc().build_team_schedule_manifest(SEASON, season_games(yy=25)), "season")


def test_sc11_non_contiguous_game_number_is_incomplete():
    games = season_games()
    games[-1] = replace(games[-1], game_id="0022601231")
    manifest = _sc().build_team_schedule_manifest(SEASON, games)
    _assert_incomplete(manifest, "number")


def test_sc12_empty_input_is_incomplete():
    manifest = _sc().build_team_schedule_manifest(SEASON, [])
    _assert_incomplete(manifest, "1230")
    assert (manifest.regular_season_games, manifest.teams, manifest.snapshot_imported_at) == (0, 0, None)


def test_sc13_preseason_and_cup_championship_rows_are_ignored():
    ManifestGame = _sc().ManifestGame
    later = IMPORTED + timedelta(days=3)
    extra = [
        ManifestGame("0012600001", date(2026, 10, 2), TEAMS[0], TEAMS[0], later),
        ManifestGame("0012600002", SEASON_START, TEAMS[0], None, None),
        ManifestGame("0062600001", date(2026, 12, 16), TEAMS[1], TEAMS[2], later),
        ManifestGame("not-a-game", SEASON_START, TEAMS[1], TEAMS[2], later),
    ]
    manifest = _sc().build_team_schedule_manifest(SEASON, [*season_games(), *extra])
    assert manifest.state == "COMPLETE", manifest.reasons
    assert manifest.regular_season_games == 1230
    assert "0062600001" not in manifest.team_game_ids(TEAMS[1], date(2026, 12, 16))


@pytest.mark.parametrize("season", ["2026/27", "2026-28", "abc", "", "26-27", "2026-2027", None])
def test_sc14_malformed_season_string_is_incomplete_without_exception(season):
    manifest = _sc().build_team_schedule_manifest(season, season_games())
    _assert_incomplete(manifest, "season")


def test_sc15_malformed_row_values_are_incomplete_without_exception():
    ManifestGame = _sc().ManifestGame
    games = season_games()
    games[3] = ManifestGame(games[3].game_id, "2026-10-20", 1610612700, games[3].away_team_id, "yesterday")
    manifest = _sc().build_team_schedule_manifest(SEASON, games)
    assert manifest.state == "INCOMPLETE" and manifest.reasons


@pytest.mark.parametrize("bad_stamp", [[], {}, set(), bytearray(b"x")])
def test_sc16_unhashable_import_timestamp_is_incomplete_without_exception(bad_stamp):
    games = season_games()
    games[7] = replace(games[7], imported_at=bad_stamp)
    manifest = _sc().build_team_schedule_manifest(SEASON, games)
    _assert_incomplete(manifest, "import")
    assert manifest.snapshot_imported_at is None
    assert manifest.team_game_ids(games[0].home_team_id, games[0].game_date) == frozenset()
    every = [replace(game, imported_at=[]) for game in season_games()]
    _assert_incomplete(_sc().build_team_schedule_manifest(SEASON, every), "import")


# ---------------------------------------------------------------------------------------------------------------- TA


def test_ta01_status_one_team_in_manifest_same_snapshot_is_verified():
    team, reason = _sc().verify_current_team(complete_manifest(), TEAMS[3], 1, IMPORTED)
    assert (team, reason) == (TEAMS[3], None)


@pytest.mark.parametrize("roster_status", [0, None, True, "1", 1.0, 2])
def test_ta02_roster_status_must_be_integer_one(roster_status):
    team, reason = _sc().verify_current_team(complete_manifest(), TEAMS[3], roster_status, IMPORTED)
    assert team is None and reason


def test_ta03_older_player_import_is_unverified():
    team, reason = _sc().verify_current_team(
        complete_manifest(), TEAMS[3], 1, IMPORTED - timedelta(days=1),
    )
    assert team is None and reason


@pytest.mark.parametrize("team_id", [None, "", "1610612799"])
def test_ta04_team_missing_or_not_in_manifest_is_unverified(team_id):
    team, reason = _sc().verify_current_team(complete_manifest(), team_id, 1, IMPORTED)
    assert team is None and reason


def test_ta05_incomplete_manifest_never_verifies_a_team():
    manifest = _sc().build_team_schedule_manifest(SEASON, season_games()[:-1])
    team, reason = _sc().verify_current_team(manifest, TEAMS[3], 1, IMPORTED)
    assert team is None and reason
    team, reason = _sc().verify_current_team(None, TEAMS[3], 1, IMPORTED)
    assert team is None and reason


def test_ta06_naive_utc_and_aware_equal_timestamps_match():
    naive = IMPORTED.replace(tzinfo=None)
    assert _sc().verify_current_team(complete_manifest(), TEAMS[3], 1, naive)[0] == TEAMS[3]
    pacific = IMPORTED.astimezone(_service().PACIFIC)
    assert _sc().verify_current_team(complete_manifest(), TEAMS[3], 1, pacific)[0] == TEAMS[3]
    naive_manifest = complete_manifest(imported=naive)
    assert _sc().verify_current_team(naive_manifest, TEAMS[3], 1, IMPORTED)[0] == TEAMS[3]
    assert _sc().verify_current_team(complete_manifest(), TEAMS[3], 1, None)[0] is None


# ---------------------------------------------------------------------------------------------------------------- ZG

TARGET = date(2027, 1, 5)


def _teams_on(manifest, day):
    return sorted(team for team in TEAMS if manifest.team_game_ids(team, day))


def _teams_off(manifest, day):
    return sorted(team for team in TEAMS if not manifest.team_game_ids(team, day))


def _row(nba_id, game_id, day, *, code=1, text="7:00 pm ET", postponed="N", imported=IMPORTED):
    ScheduleRow = _service().ScheduleRow
    return ScheduleRow(nba_id, game_id, day, text, imported, code, postponed, text, day)


def _classify(rows, *, manifest=None, teams=None, today=TARGET - timedelta(days=1), dates=(TARGET,),
              roster=(1,), mapping=None, collisions=frozenset(), defaults=False):
    kwargs = dict(
        dates=list(dates),
        today=today,
        nba_id_to_internal=mapping or {f"p{internal}": internal for internal in roster},
        roster_ids=list(roster),
        schedule_collision_ids=set(collisions),
        player_names={internal: f"Player {internal}" for internal in roster},
    )
    if defaults:
        return _service().classify_date_schedules(rows, **kwargs)
    return _service().classify_date_schedules(rows, manifest=manifest, current_team_ids=teams, **kwargs)


def _only_game(manifest, team, day):
    (game_id,) = manifest.team_game_ids(team, day)
    return game_id


def test_zg01_verified_player_on_team_off_day_without_row_is_verified_zero():
    manifest = complete_manifest()
    team = _teams_off(manifest, TARGET)[0]
    day = _classify([], manifest=manifest, teams={1: team})[TARGET]
    assert day.date_games[1] == (0, 0)
    assert day.verified_ids == {1}
    assert day.completeness_notes == []


def test_zg02_team_game_with_matching_scheduled_row_is_verified():
    manifest = complete_manifest()
    team = _teams_on(manifest, TARGET)[0]
    rows = [_row("p1", _only_game(manifest, team, TARGET), TARGET)]
    day = _classify(rows, manifest=manifest, teams={1: team})[TARGET]
    assert day.date_games[1] == (1, 0)
    assert day.verified_ids == {1}


def test_zg03_team_game_without_player_row_is_unknown_with_note():
    manifest = complete_manifest()
    team = _teams_on(manifest, TARGET)[0]
    day = _classify([], manifest=manifest, teams={1: team})[TARGET]
    assert day.date_games[1] == (None, 0)
    assert day.verified_ids == set()
    assert any("Player 1" in note and "disagrees" in note and "unknown" in note for note in day.completeness_notes)


def test_zg04_player_row_for_a_game_that_is_not_the_teams_is_unknown_with_note():
    manifest = complete_manifest()
    off_team = _teams_off(manifest, TARGET)[0]
    other_game = _only_game(manifest, _teams_on(manifest, TARGET)[0], TARGET)
    day = _classify([_row("p1", other_game, TARGET)], manifest=manifest, teams={1: off_team})[TARGET]
    assert day.date_games[1] == (None, 0)
    assert day.verified_ids == set()
    assert any("disagrees" in note for note in day.completeness_notes)


def test_zg05_incomplete_manifest_output_is_identical_to_slice3():
    games = season_games()
    manifest = _sc().build_team_schedule_manifest(SEASON, games[:-1])
    team_on = _teams_on(complete_manifest(), TARGET)[0]
    team_off = _teams_off(complete_manifest(), TARGET)[0]
    rows = [_row("p1", _only_game(complete_manifest(), team_on, TARGET), TARGET)]
    dates = [TARGET - timedelta(days=1), TARGET, TARGET + timedelta(days=1)]
    with_manifest = _classify(rows, manifest=manifest, teams={1: team_on, 2: team_off}, roster=(1, 2), dates=dates)
    slice3 = _classify(rows, roster=(1, 2), dates=dates, defaults=True)
    assert with_manifest == slice3
    assert all(day.verified_ids == set() and day.completeness_notes == [] for day in with_manifest.values())


def test_zg06_unverified_team_stays_absent_not_zero():
    manifest = complete_manifest()
    day = _classify([], manifest=manifest, teams={})[TARGET]
    assert 1 not in day.date_games
    assert day.verified_ids == set()
    day = _classify([], manifest=manifest, teams=None)[TARGET]
    assert 1 not in day.date_games


def test_zg07_today_with_snapshot_imported_before_pacific_today_is_not_verified():
    early = datetime(2027, 1, 4, 18, tzinfo=timezone.utc)  # 10:00 PST on the previous Pacific date
    manifest = complete_manifest(imported=early)
    team = _teams_off(manifest, TARGET)[0]
    day = _classify([], manifest=manifest, teams={1: team, 2: team}, roster=(1, 2), today=TARGET)[TARGET]
    assert 1 not in day.date_games and 2 not in day.date_games
    assert day.verified_ids == set()
    assert len(day.completeness_notes) == 1, "one note per date, not per player"
    # The same snapshot still verifies a later date.
    later = TARGET + timedelta(days=1)
    team_later = _teams_off(manifest, later)[0]
    later_day = _classify([], manifest=manifest, teams={1: team_later}, today=TARGET, dates=(later,))[later]
    assert later_day.date_games[1] == (0, 0) and later_day.verified_ids == {1}


def test_zg08_unknown_status_row_on_team_game_is_unknown_not_verified():
    manifest = complete_manifest()
    team = _teams_on(manifest, TARGET)[0]
    rows = [_row("p1", _only_game(manifest, team, TARGET), TARGET, code=2, text="Q2 5:12")]
    day = _classify(rows, manifest=manifest, teams={1: team})[TARGET]
    assert day.date_games[1] == (None, 0)
    assert day.verified_ids == set()
    assert day.game_status_uncertainty


def test_zg09_postponed_only_team_date_is_not_zero():
    manifest = complete_manifest()
    team = _teams_on(manifest, TARGET)[0]
    rows = [_row("p1", _only_game(manifest, team, TARGET), TARGET, text="Postponed")]
    day = _classify(rows, manifest=manifest, teams={1: team})[TARGET]
    assert 1 not in day.date_games
    assert day.date_games.get(1, (None, 0))[0] != 0
    assert day.verified_ids == set()
    notes = [note for note in day.completeness_notes if "Player 1" in note]
    assert len(notes) == 1, day.completeness_notes
    assert str(TARGET) in notes[0]
    assert "postponed or cancelled" in notes[0] and "unknown" in notes[0]
    cancelled = [_row("p1", _only_game(manifest, team, TARGET), TARGET, code=None, text="Cancelled")]
    cancelled_day = _classify(cancelled, manifest=manifest, teams={1: team})[TARGET]
    assert 1 not in cancelled_day.date_games
    assert cancelled_day.verified_ids == set()
    assert any("Player 1" in note and "postponed or cancelled" in note for note in cancelled_day.completeness_notes)


def test_zg10_collision_ids_are_never_verified():
    manifest = complete_manifest()
    team = _teams_off(manifest, TARGET)[0]
    day = _classify([], manifest=manifest, teams={1: team}, collisions={1})[TARGET]
    assert 1 not in day.date_games
    assert day.verified_ids == set()


def test_zg11_defaults_keep_slice3_output_for_the_plan_schedule_fixture():
    import test_lineup_plan as plan_fixture

    ScheduleRow = _service().ScheduleRow
    rows = [ScheduleRow(*row) for row in plan_fixture.SCHEDULE]
    kwargs = dict(
        dates=plan_fixture.D,
        today=plan_fixture.TODAY,
        nba_id_to_internal={nba_id: internal for internal, (nba_id, _p, _s) in plan_fixture.ROSTER.items()},
        roster_ids=list(plan_fixture.ROSTER),
        schedule_collision_ids=set(),
        player_names={internal: row[1].player_name for internal, row in plan_fixture.ROSTER.items()},
    )
    defaults = _service().classify_date_schedules(rows, **kwargs)
    explicit = _service().classify_date_schedules(rows, manifest=None, current_team_ids=None, **kwargs)
    assert defaults == explicit
    expected = {offset: {} for offset in range(14)}
    expected[0] = {internal: (1, 0) for internal in range(1, 6)}
    expected[1] = {1: (1, 0), 2: (1, 0)}
    expected[2] = {2: (1, 0), 3: (1, 0)}
    expected[3] = {1: (1, 0)}
    expected[4] = {3: (None, 0)}
    for offset, day in enumerate(plan_fixture.D):
        assert defaults[day].date_games == expected[offset], day
        assert defaults[day].stale_ids == set()
        assert defaults[day].verified_ids == set()
        assert defaults[day].completeness_notes == []
        assert bool(defaults[day].game_status_uncertainty) is (offset == 4)


# ---------------------------------------------------------------------------------------------------------------- SV

SV_TARGET = D[3]


def _sv_player(internal_id, name, position, value):
    return SimpleNamespace(
        player_id=internal_id,
        player_name=name,
        position=position,
        identity_mapping_state="EXACT_ID",
        mapping_diagnostic=None,
        yahoo_status=None,
        decision_status_state="NO_CURRENT_YAHOO_DESIGNATION",
        ranking_value=SimpleNamespace(value=value, label="Historical season blend"),
        schedule=SimpleNamespace(freshness="fresh", source_row_count=5),
        data_quality={},
    )


def _sv_roster(manifest):
    on = _teams_on(manifest, SV_TARGET)
    off = _teams_off(manifest, SV_TARGET)
    return {
        1: ("nba-1", _sv_player(1, "Guard A", "PG", 30.0), "BN", on[0]),
        2: ("nba-2", _sv_player(2, "Guard B", "PG", 20.0), "BN", on[1]),
        3: ("nba-3", _sv_player(3, "Center C", "C", 25.0), "BN", off[0]),
    }


def _sv_context(roster):
    return SimpleNamespace(
        league=SimpleNamespace(league_key=LEAGUE, season=2026),
        players={internal_id: row[1] for internal_id, row in roster.items()},
        roster_ids=list(roster),
        slots=["PG", "C", "UTIL"],
        quality={"schedule": SimpleNamespace(as_of=IMPORTED)},
        roster_capacity=SimpleNamespace(assignments=[
            SimpleNamespace(player_id=internal_id, roster_slot=slot, slot_kind="bench", eligible_positions_known=True)
            for internal_id, (_nba, _player, slot, _team) in roster.items()
        ]),
    )


class _Result:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class RoutingSession:
    """Select-only fake routed by compiled SQL text."""

    def __init__(self, *, identity, schedule, manifest_rows, assignments):
        self.statements = []
        self.kinds = []
        self.identity, self.schedule = identity, schedule
        self.manifest_rows, self.assignments = manifest_rows, assignments

    async def execute(self, statement):
        assert statement.is_select
        self.statements.append(statement)
        sql = str(statement.compile())
        if "player_schedule" in sql:
            self.kinds.append("schedule")
            bounds = sorted(value for value in statement.compile().params.values() if isinstance(value, date))
            return _Result([row for row in self.schedule if bounds[0] <= row[2] <= bounds[-1]])
        if "nba_games" in sql:
            self.kinds.append("manifest")
            return _Result(list(self.manifest_rows))
        if "players_nba" in sql:
            self.kinds.append("assignments")
            return _Result(list(self.assignments))
        self.kinds.append("identity")
        return _Result(list(self.identity))


def _sv_session(games, roster, *, assignment_imported=None, drop_games=0):
    manifest = _sc().build_team_schedule_manifest(SEASON, games)
    identity = [
        (internal_id, nba_id, {"eligible_positions": [{"position": player.position}]})
        for internal_id, (nba_id, player, _slot, _team) in roster.items()
    ]
    schedule = []
    for _internal_id, (nba_id, _player, _slot, team) in roster.items():
        for day in D:
            for game_id in sorted(manifest.team_game_ids(team, day)):
                schedule.append((nba_id, game_id, day, "7:00 pm ET", IMPORTED, 1, "N", "7:00 pm ET", day))
    manifest_rows = [
        (game.game_id, game.game_date, game.home_team_id, game.away_team_id, game.imported_at)
        for game in (games[:-drop_games] if drop_games else games)
    ]
    assignment_imported = assignment_imported or {}
    assignments = [
        (nba_id, team, 1, assignment_imported.get(internal_id, IMPORTED))
        for internal_id, (nba_id, _player, _slot, team) in roster.items()
    ]
    return RoutingSession(identity=identity, schedule=schedule, manifest_rows=manifest_rows, assignments=assignments)


@pytest.fixture
def sv(monkeypatch):
    games = season_games()
    roster = _sv_roster(_sc().build_team_schedule_manifest(SEASON, games))
    service = _service()

    async def loaded_context(*args):
        return _sv_context(roster)

    monkeypatch.setattr(service, "load_context", loaded_context)
    return SimpleNamespace(games=games, roster=roster, service=service)


def _daily(sv, session, day=SV_TARGET):
    return asyncio.run(sv.service.get_lineup_analysis(session, LEAGUE, TEAM, day, now=NOW))


def test_sv01_all_verified_roster_has_complete_coverage_and_confirmed_open_slot(sv):
    session = _sv_session(sv.games, sv.roster)
    daily = _daily(sv, session)
    assert session.kinds == ["identity", "schedule", "manifest", "assignments"]
    assert daily.schedule_coverage == "COMPLETE"
    center = next(row for row in daily.recommended_bench if row.player_name == "Center C")
    assert center.known_scheduled_games == 0
    assert center.schedule_state == "COMPLETE"
    assert {row.schedule_state for row in [*daily.recommended_starters, *daily.recommended_bench]} == {"COMPLETE"}
    assert {(row.slot, row.player_name) for row in daily.recommended_starters} == {
        ("PG", "Guard A"), ("UTIL", "Guard B"),
    }
    assert [slot.slot for slot in daily.open_starting_slots] == ["C"]
    assert (daily.confirmed_open_slot_count, daily.unresolved_open_slot_count) == (1, 0)
    assert not any("source completeness is not verified" in item for item in daily.uncertainty)
    assert daily.optimization_status != "INCOMPLETE"
    summary = daily.schedule_completeness
    assert summary.state == "COMPLETE"
    assert summary.version == daily.schedule_completeness_version == "nba-team-schedule-completeness-v1"
    assert (summary.season, summary.regular_season_games, summary.teams) == (SEASON, 1230, 30)
    assert (summary.expected_regular_season_games, summary.expected_teams) == (1230, 30)
    assert summary.snapshot_imported_at == IMPORTED
    assert summary.reasons == []
    assert (summary.verified_team_assignments, summary.unverified_team_assignments) == (3, 0)


def test_sv02_mixed_verified_and_unverified_roster_is_partial(sv):
    session = _sv_session(sv.games, sv.roster, assignment_imported={3: IMPORTED - timedelta(days=2)})
    daily = _daily(sv, session)
    assert daily.schedule_coverage == "PARTIAL"
    center = next(row for row in daily.recommended_bench if row.player_name == "Center C")
    assert center.known_scheduled_games is None
    assert center.schedule_state == "PARTIAL"
    guard = next(row for row in daily.recommended_starters if row.player_name == "Guard A")
    assert guard.schedule_state == "COMPLETE"
    assert (daily.confirmed_open_slot_count, daily.unresolved_open_slot_count) == (0, 1)
    assert any("Schedule coverage is PARTIAL; source completeness is not verified." == item for item in daily.uncertainty)
    assert daily.optimization_status == "INCOMPLETE"
    summary = daily.schedule_completeness
    assert summary.state == "COMPLETE"
    assert (summary.verified_team_assignments, summary.unverified_team_assignments) == (2, 1)


def test_sv03_incomplete_manifest_keeps_slice3_coverage_and_reports_reasons(sv):
    incomplete = _daily(sv, _sv_session(sv.games, sv.roster, drop_games=1))
    no_assignment = _sv_session(sv.games, sv.roster)
    no_assignment.assignments = []
    no_assignment.manifest_rows = []
    baseline = _daily(sv, no_assignment)
    assert incomplete.schedule_coverage == baseline.schedule_coverage == "PARTIAL"
    for left, right in ((incomplete, baseline),):
        assert [(r.player_id, r.slot, r.known_scheduled_games, r.schedule_state) for r in left.recommended_starters] == [
            (r.player_id, r.slot, r.known_scheduled_games, r.schedule_state) for r in right.recommended_starters
        ]
        assert [(r.player_id, r.slot, r.known_scheduled_games, r.schedule_state) for r in left.recommended_bench] == [
            (r.player_id, r.slot, r.known_scheduled_games, r.schedule_state) for r in right.recommended_bench
        ]
        assert left.optimization_status == right.optimization_status == "INCOMPLETE"
        assert left.uncertainty == right.uncertainty
        assert (left.confirmed_open_slot_count, left.unresolved_open_slot_count) == (0, 1)
    center = next(row for row in incomplete.recommended_bench if row.player_name == "Center C")
    assert center.known_scheduled_games is None
    summary = incomplete.schedule_completeness
    assert summary.state == "INCOMPLETE"
    assert summary.reasons and any("1229" in reason for reason in summary.reasons)
    assert summary.regular_season_games == 1229
    assert (summary.verified_team_assignments, summary.unverified_team_assignments) == (0, 3)


def test_sv04_plan_reads_four_selects_no_provider_and_matches_daily(sv, monkeypatch):
    import httpx

    def reject_outbound(*args, **kwargs):
        raise AssertionError("the lineup plan must not contact a provider")

    monkeypatch.setattr(httpx.Client, "request", reject_outbound)
    monkeypatch.setattr(httpx.AsyncClient, "request", reject_outbound)
    session = _sv_session(sv.games, sv.roster)
    plan = asyncio.run(sv.service.get_lineup_plan(session, LEAGUE, TEAM, now=NOW))
    assert len(session.statements) == 4
    assert session.kinds == ["identity", "schedule", "manifest", "assignments"]
    assert all(statement.is_select for statement in session.statements)
    assert plan.schedule_completeness.state == "COMPLETE"
    assert plan.schedule_completeness_version == "nba-team-schedule-completeness-v1"
    assert plan.summary.days_by_schedule_coverage == {"COMPLETE": 14}
    for day in plan.days:
        daily = _daily(sv, _sv_session(sv.games, sv.roster), day.fantasy_date)
        assert [(r.player_id, r.slot) for r in day.recommended_starters] == [
            (r.player_id, r.slot) for r in daily.recommended_starters
        ], day.fantasy_date
        assert [(r.player_id, r.slot, r.known_scheduled_games, r.schedule_state) for r in day.recommended_bench] == [
            (r.player_id, r.slot, r.known_scheduled_games, r.schedule_state) for r in daily.recommended_bench
        ]
        assert [slot.slot for slot in day.open_starting_slots] == [slot.slot for slot in daily.open_starting_slots]
        assert (day.confirmed_open_slot_count, day.unresolved_open_slot_count) == (
            daily.confirmed_open_slot_count, daily.unresolved_open_slot_count,
        )
        assert day.optimization_status == daily.optimization_status
        assert day.schedule_coverage == daily.schedule_coverage == "COMPLETE"
        assert day.uncertainty == daily.uncertainty
        assert day.blockers == daily.blockers
        assert plan.schedule_completeness == daily.schedule_completeness
        assert day.players_with_unknown_schedule == 0


def test_sv05_contract_versions_and_limitations(sv):
    from app.features.lineup import contracts
    from app.features.lineup.service import PLAN_LIMITATIONS, build_plan

    assert contracts.LINEUP_MODEL_VERSION == "daily-lineup-exact-assignment-v1"
    assert contracts.LINEUP_PLAN_MODEL_VERSION == "lineup-14-day-conditional-plan-v1"
    assert contracts.SCHEDULE_STATUS_VERSION == "nba-schedule-status-code-v1"
    assert contracts.VALUATION_MODEL_VERSION == "waiver-season-blend-phase8"
    assert contracts.SCHEDULE_COMPLETENESS_VERSION == "nba-team-schedule-completeness-v1"
    for model in (contracts.LineupResponse, contracts.LineupPlanResponse):
        assert model.model_fields["schedule_completeness_version"].default == "nba-team-schedule-completeness-v1"
        assert "schedule_completeness" in model.model_fields
    direct = build_plan(_sv_context(sv.roster), team_key=TEAM, target_date=SV_TARGET, now=NOW)
    assert direct.schedule_completeness.state == "NOT_EVALUATED"
    assert direct.schedule_completeness.expected_regular_season_games == 1230
    assert direct.schedule_completeness.expected_teams == 30
    assert not any("has no verified completeness manifest" in item for item in PLAN_LIMITATIONS)
    rule = next(item for item in PLAN_LIMITATIONS if "nba-team-schedule-completeness-v1" in item)
    assert "1,230" in rule and "roster status 1" in rule
    assert "not a zero-game finding" in rule
    assert "trade" in rule.lower() and "not detected" in rule.lower()
    assert "postponement" in rule.lower() and "reschedul" in rule.lower()
    daily = _daily(sv, _sv_session(sv.games, sv.roster))
    assert rule in daily.limitations


# ---------------------------------------------------------------------------------------------------------------- DB


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="Set TEST_DATABASE_URL to an isolated PostgreSQL test database")
def test_db01_loaders_read_a_complete_persisted_season_and_current_team():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.features.nba.models import NbaGame, NbaPlayer, NbaTeam
    from schema_support import create_test_schema

    sc = _sc()
    assert TEST_DATABASE_URL
    assert "test" in (make_url(TEST_DATABASE_URL).database or "").lower()
    suffix = uuid4().hex[:8]
    # Season digits 99 keep these IDs (00299nnnnn) far from schema_support's randomized 7-digit counter.
    year = 2999
    season = f"{year}-{(year + 1) % 100:02d}"
    imported = datetime(year, 10, 1, 12, tzinfo=timezone.utc)
    teams = [f"sc-{suffix}-{index:02d}" for index in range(30)]
    games = season_games(yy=99, start=date(year, 10, 20), imported=imported, teams=teams)
    game_ids = [game.game_id for game in games]
    current_player, stale_player = f"scp-{suffix}-a", f"scp-{suffix}-b"
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def scenario():
        async with engine.begin() as connection:
            await create_test_schema(connection)
        inserted = False
        try:
            async with session_factory() as session, session.begin():
                session.add_all([
                    NbaTeam(nba_team_id=team, abbreviation=f"S{suffix[:6]}{index:02d}", full_name=f"Team {index}",
                            source_payload={}, imported_at=imported)
                    for index, team in enumerate(teams)
                ])
                await session.flush()
                inserted = True
                session.add_all([
                    NbaPlayer(nba_player_id=current_player, player_name="Current", team_id=teams[0], roster_status=1,
                              source_payload={}, imported_at=imported),
                    NbaPlayer(nba_player_id=stale_player, player_name="Stale", team_id=teams[1], roster_status=1,
                              source_payload={}, imported_at=imported - timedelta(days=1)),
                ])
                session.add_all([
                    NbaGame(game_id=game.game_id, season=season, game_date=game.game_date, game_status="7:00 pm ET",
                            home_team_id=game.home_team_id, away_team_id=game.away_team_id,
                            source_payload={"gameStatus": 1, "postponedStatus": "N"}, imported_at=imported)
                    for game in games
                ])
            async with session_factory() as session:
                manifest = await sc.load_team_schedule_manifest(session, season)
                assignments = await sc.load_nba_team_assignments(session, [current_player, stale_player])
                empty = await sc.load_nba_team_assignments(session, [])
                dirty = bool(session.new or session.dirty or session.deleted)
            return manifest, assignments, empty, dirty
        finally:
            if inserted:
                async with session_factory() as session, session.begin():
                    await session.execute(delete(NbaPlayer).where(NbaPlayer.nba_player_id.in_([current_player, stale_player])))
                    await session.execute(delete(NbaGame).where(NbaGame.game_id.in_(game_ids)))
                    await session.execute(delete(NbaTeam).where(NbaTeam.nba_team_id.in_(teams)))
            await engine.dispose()

    manifest, assignments, empty, dirty = asyncio.run(scenario())
    assert not dirty
    assert empty == {}
    assert manifest.state == "COMPLETE", manifest.reasons
    assert (manifest.regular_season_games, manifest.teams) == (1230, 30)
    assert manifest.snapshot_imported_at == imported
    assert set(assignments) == {current_player, stale_player}
    team, status, player_imported = assignments[current_player]
    assert (team, status) == (teams[0], 1)
    assert sc.verify_current_team(manifest, team, status, player_imported) == (teams[0], None)
    stale_team, stale_status, stale_imported = assignments[stale_player]
    assert sc.verify_current_team(manifest, stale_team, stale_status, stale_imported)[0] is None
