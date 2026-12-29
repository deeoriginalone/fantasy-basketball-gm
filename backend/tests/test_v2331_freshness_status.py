"""V2.3.3.1 Phase A (source freshness) and Phase B (Yahoo status semantics) - owner tests A, B, C, D, K, L, M, N, O.

Synthetic fixtures only; every expected answer is computed in the test from the fixture times.
"""

import inspect
from datetime import date, datetime, timedelta, timezone

import pytest

from v233_fixtures import CREATED_AT, EXTRACT_READ_AT, IMPORTED, daily_league, schedule_row, tipoff_payload, \
    yahoo_membership

from app.learning import capture as cap
from app.learning import dataset as ds
from app.learning import freshness as fr
from app.learning import status_semantics as st
from app.services.draft.player_status import interpret_yahoo_status

UTC = timezone.utc
CREATED = "2026-12-28T23:59:38+00:00"
YAHOO_RUN = "2026-12-28T11:35:41+00:00"
SETTINGS_RUN = "2026-12-28T11:35:12+00:00"
NBA_RUN = "2026-12-28T11:54:43+00:00"
ROW_CHANGE = "2026-10-09T08:00:00+00:00"   # identity row last changed 80 days earlier


def _sources(**over):
    base = {"league_settings": SETTINGS_RUN, "yahoo_player_status": YAHOO_RUN, "nba_games": NBA_RUN,
        "player_game_logs": NBA_RUN, "player_identity": ROW_CHANGE}
    base.update(over)
    return {k: v for k, v in base.items() if v is not None}


def _hours(later, earlier):
    return (datetime.fromisoformat(later) - datetime.fromisoformat(earlier)).total_seconds() / 3600


# ---------------------------------------------------------------- A. correct Yahoo sync timestamp

def test_a_yahoo_freshness_uses_the_player_pool_import_run_time():
    out = fr.assess(_sources(), CREATED)
    assert out["policy_version"] == fr.POLICY_VERSION
    assert out["state"] == fr.FRESH
    yahoo = out["sources"]["yahoo_player_status"]
    assert yahoo["kind"] == fr.IMPORT_RUN and yahoo["state"] == fr.FRESH and yahoo["threshold_hours"] == 24
    assert yahoo["as_of"] == YAHOO_RUN
    assert yahoo["age_hours"] == pytest.approx(_hours(CREATED, YAHOO_RUN))   # 12.3992 h
    nba = out["sources"]["nba_games"]
    assert nba["threshold_hours"] == 168 and nba["age_hours"] == pytest.approx(_hours(CREATED, NBA_RUN))


# ---------------------------------------------------------------- B. row-change timestamp rejection

def test_b_row_change_time_is_rejected_and_never_makes_a_capture_stale():
    out = fr.assess(_sources(), CREATED)
    identity = out["sources"]["player_identity"]
    assert identity["kind"] == fr.ROW_CHANGE and identity["state"] == fr.REJECTED
    assert identity["age_hours"] is None
    assert out["rejected"] == ["player_identity"]
    assert out["state"] == fr.FRESH       # the 80-day-old row change is not a sync time
    # the V2.3.3 rule (kept for the records already written) reproduces the defect: oldest stamp wins
    assert cap.source_freshness(_sources(), CREATED)["state"] == "STALE"
    # a row-change time alone never establishes freshness
    only = fr.assess({"player_identity": ROW_CHANGE}, CREATED)
    assert only["state"] == fr.UNVERIFIED
    assert set(only["missing_required"]) == set(fr.REQUIRED_SOURCES)


# ---------------------------------------------------------------- C. missing sync timestamp

@pytest.mark.parametrize("name", fr.REQUIRED_SOURCES)
def test_c_a_required_source_without_sync_time_is_unverified(name):
    out = fr.assess(_sources(**{name: None}), CREATED)
    assert out["state"] == fr.UNVERIFIED == "SOURCE FRESHNESS UNVERIFIED"
    assert out["missing_required"] == [name]
    assert name not in out["sources"]          # nothing is substituted


@pytest.mark.parametrize("bad", ["2026-12-28T11:35:41", "not-a-time", "", "2026-12-29T00:00:00+00:00"])
def test_c_naive_unparseable_or_future_sync_time_is_unverified(bad):
    out = fr.assess(_sources(yahoo_player_status=bad), CREATED)
    assert out["state"] == fr.UNVERIFIED
    entry = out["sources"]["yahoo_player_status"]
    assert entry["state"] == fr.UNVERIFIED and entry["age_hours"] is None


def test_c_game_date_file_mtime_or_current_time_are_not_sources():
    for name in ("game_date", "file_mtime", "prediction_created_at", "now"):
        out = fr.assess(_sources(**{name: CREATED}), CREATED)
        assert out["sources"][name]["state"] == fr.UNVERIFIED and out["state"] == fr.UNVERIFIED
    assert fr.assess(_sources(), "2026-12-28T23:59:38")["state"] == fr.UNVERIFIED   # naive assessment instant
    assert fr.assess(_sources(), None)["state"] == fr.UNVERIFIED


# ---------------------------------------------------------------- D. freshness threshold boundaries

def test_d_threshold_boundaries_equal_is_fresh_one_microsecond_more_is_stale():
    at = datetime(2026, 12, 28, 23, 59, 38, tzinfo=UTC)
    created = at.isoformat()
    exact = (at - timedelta(hours=24)).isoformat()
    over = (at - timedelta(hours=24, microseconds=1)).isoformat()
    assert fr.assess(_sources(yahoo_player_status=exact), created)["state"] == fr.FRESH
    stale = fr.assess(_sources(yahoo_player_status=over), created)
    assert stale["state"] == fr.STALE and stale["sources"]["yahoo_player_status"]["state"] == fr.STALE
    nba_exact = (at - timedelta(days=7)).isoformat()
    nba_over = (at - timedelta(days=7, microseconds=1)).isoformat()
    assert fr.assess(_sources(nba_games=nba_exact, player_game_logs=nba_exact), created)["state"] == fr.FRESH
    assert fr.assess(_sources(nba_games=nba_over), created)["state"] == fr.STALE


def test_d_thresholds_are_the_canonical_waiver_thresholds():
    from app.features.waivers import refresh
    assert timedelta(days=fr.THRESHOLD_DAYS[fr.YAHOO]) == refresh.YAHOO_FRESH
    assert timedelta(days=fr.THRESHOLD_DAYS[fr.NBA]) == refresh.NBA_FRESH
    source = inspect.getsource(fr)
    assert "canonical_freshness(" in source and "import refresh" not in source


def test_d_future_captures_record_the_corrected_assessment_without_changing_identity_or_schema():
    extract = daily_league(date(2026, 11, 20), 38)
    data = ds.build_dataset(extract)
    schedule = [schedule_row(900, date(2026, 12, 28), "T1", "T2", tipoff_payload())]
    records = cap.capture_predictions(data, schedule, created_at=CREATED_AT, evidence_cutoff=EXTRACT_READ_AT,
        models=("A",), membership=yahoo_membership(extract), global_sources={"league_settings": IMPORTED})
    assert records and cap.SCHEMA_VERSION == "v233-pregame-capture-2"
    for record in records:
        assert record["classification"] == cap.GENUINE_PREGAME
        freshness = record["source_freshness"]
        assert freshness["policy_version"] == fr.POLICY_VERSION and freshness["state"] == fr.FRESH
        assert freshness["rejected"] == ["player_identity"]
        assert record["source_freshness_legacy"]["state"] == "FRESH"   # the V2.3.3 rule is kept for comparison
        cap.validate_record(record)
    # without the league settings sync time the capture cannot claim freshness
    unverified = cap.capture_predictions(data, schedule, created_at=CREATED_AT, evidence_cutoff=EXTRACT_READ_AT,
        models=("A",), membership=yahoo_membership(extract))
    assert {r["source_freshness"]["state"] for r in unverified} == {fr.UNVERIFIED}


# ---------------------------------------------------------------- B (Phase B). Yahoo status semantics

POOL_AT = YAHOO_RUN
IDENTITY = {"yahoo_player_id": "6001", "status": None, "team": "BOS", "player_name": "Synthetic Guard",
    "nba_player_id": "1001"}
NBA_PLAYERS = [{"nba_player_id": "1001", "player_name": "Synthetic Guard", "team_id": "T1",
    "team_abbreviation": "BOS"}]
ABBREVIATIONS = {"T1": "BOS", "T2": "LAL"}


def _observation(status=..., imported_at=POOL_AT, **extra):
    payload = {"player_id": "6001", "editorial_team_abbr": "BOS", **extra}
    if status is not ...:
        payload["status"] = status
    return {"payload": payload, "imported_at": imported_at, "league_key": "478.l.50505"}


def _assess(observation, identity=None, rosters_complete=True, nba_players=None, at=CREATED):
    return st.assess_status(observation, identity=identity or IDENTITY,
        nba_players=NBA_PLAYERS if nba_players is None else nba_players, abbreviations=ABBREVIATIONS,
        assessed_at=at, rosters_complete=rosters_complete)


def test_k_absent_status_field_is_verified_no_designation_only_with_every_canonical_condition():
    out = _assess(_observation())
    assert out["class"] == st.VERIFIED_NO_DESIGNATION == "VERIFIED NO DESIGNATION"
    assert out["canonical"]["reason"] == "NO_CURRENT_YAHOO_DESIGNATION"
    assert out["as_of"] == POOL_AT and "players" in out["source"]
    assert out["health_claim"] is False
    # identical to a direct call of the canonical interpreter (no second policy)
    direct = interpret_yahoo_status(_observation()["payload"], identity_yahoo_player_id="6001", identity_status=None,
        player_pool_observation=True, observation_fresh=True, identity_resolved=True, mapping_conflict=False,
        rosters_complete=True)
    assert out["canonical"]["field_state"] == direct.field_state and out["canonical"]["reason"] == direct.reason


@pytest.mark.parametrize("observation,kwargs,reason", [
    (None, {}, "PLAYER_OBSERVATION_MISSING"),
    ("absent", {"rosters_complete": False}, "ROSTER_SNAPSHOT_INCOMPLETE"),
    ("blank", {}, "YAHOO_SUPPLIED_BLANK"),
    ("companion", {}, "NORMALIZATION_DEFECT"),
])
def test_k_a_missing_field_never_implies_health(observation, kwargs, reason):
    obs = {None: None, "absent": _observation(), "blank": _observation(status="  "),
        "companion": _observation(status_full="Questionable")}[observation]
    out = _assess(obs, **kwargs)
    assert out["class"] == st.MISSING_STATUS_EVIDENCE == "MISSING STATUS EVIDENCE"
    assert out["canonical"]["reason"] == reason and out["health_claim"] is False


@pytest.mark.parametrize("status", ["O", "OFS", "NA", "Q", "P", " q "])
def test_l_explicit_yahoo_designation(status):
    out = _assess(_observation(status=status))
    assert out["class"] == st.EXPLICIT_STATUS == "EXPLICIT STATUS"
    assert out["status"] == status.strip().upper() and out["canonical"]["reason"] == "EXPLICIT_DESIGNATION"


@pytest.mark.parametrize("status", ["XYZ", "GTD", "DTD"])
def test_m_unknown_yahoo_status_is_unrecognized(status):
    out = _assess(_observation(status=status))
    assert out["class"] == st.UNRECOGNIZED_STATUS == "UNRECOGNIZED STATUS"
    assert out["canonical"]["reason"] == "UNRECOGNIZED_NONBLANK"


def test_n_stale_status_evidence_at_one_microsecond_past_24_hours():
    at = datetime.fromisoformat(CREATED)
    old = (at - timedelta(hours=24, microseconds=1)).isoformat()
    edge = (at - timedelta(hours=24)).isoformat()
    for obs in (_observation(imported_at=old), _observation(status="O", imported_at=old)):
        out = _assess(obs)
        assert out["class"] == st.STALE_STATUS_EVIDENCE == "STALE STATUS EVIDENCE"
        assert out["canonical"]["reason"] == "STALE_PLAYER_POOL_IMPORT"
    assert _assess(_observation(imported_at=edge))["class"] == st.VERIFIED_NO_DESIGNATION
    # evidence imported after the assessment instant cannot describe it; a missing import time is not evidence
    later = _assess(_observation(imported_at="2026-12-29T01:00:00+00:00"))
    assert later["class"] == st.MISSING_STATUS_EVIDENCE and "after" in later["reason"]
    assert _assess(_observation(imported_at=None))["class"] == st.STALE_STATUS_EVIDENCE


def test_o_source_identity_mismatch_is_unverified_identity():
    wrong_id = _assess(_observation(player_id="9999"))
    assert wrong_id["class"] == st.UNVERIFIED_IDENTITY == "UNVERIFIED IDENTITY"
    explicit_wrong_id = _assess(_observation(status="O", player_id="9999"))
    assert explicit_wrong_id["class"] == st.UNVERIFIED_IDENTITY and explicit_wrong_id["status"] == "O"
    team_conflict = _assess(_observation(editorial_team_abbr="LAL"), identity={**IDENTITY, "team": "LAL"})
    assert team_conflict["class"] == st.UNVERIFIED_IDENTITY
    assert team_conflict["identity_mapping"]["state"] == "AMBIGUOUS"
    no_nba = _assess(_observation(), nba_players=[])
    assert no_nba["class"] == st.UNVERIFIED_IDENTITY
    renamed = _assess(_observation(), identity={**IDENTITY, "player_name": "Other Name"})
    assert renamed["class"] == st.UNVERIFIED_IDENTITY


def test_status_module_reuses_the_canonical_interpreter_and_defines_no_status_policy():
    source = inspect.getsource(st)
    assert "interpret_yahoo_status(" in source and "identity_mapping(" in source
    for token in ('"OFS"', '"GTD"', "UNAVAILABLE_YAHOO_STATUSES =", "SUPPORTED_YAHOO_STATUSES ="):
        assert token not in source


def test_rosters_current_uses_the_canonical_roster_rule():
    teams = [{"team_key": "t.1", "imported_at": SETTINGS_RUN}, {"team_key": "t.2", "imported_at": SETTINGS_RUN}]
    ok, detail = st.rosters_current(league_imported_at=SETTINGS_RUN, settings_imported_at=SETTINGS_RUN, teams=teams,
        rosters={"t.1": YAHOO_RUN, "t.2": YAHOO_RUN}, at=CREATED)
    assert ok is True and detail["current"] == 2
    missing, _ = st.rosters_current(league_imported_at=SETTINGS_RUN, settings_imported_at=SETTINGS_RUN, teams=teams,
        rosters={"t.1": YAHOO_RUN}, at=CREATED)
    assert missing is False
    older, _ = st.rosters_current(league_imported_at=SETTINGS_RUN, settings_imported_at=YAHOO_RUN, teams=teams,
        rosters={"t.1": SETTINGS_RUN, "t.2": YAHOO_RUN}, at=CREATED)
    assert older is False     # a roster older than the settings import is stale (players.service rule)
    stale_at = (datetime.fromisoformat(YAHOO_RUN) + timedelta(hours=24, microseconds=1)).isoformat()
    stale, _ = st.rosters_current(league_imported_at=SETTINGS_RUN, settings_imported_at=SETTINGS_RUN, teams=teams,
        rosters={"t.1": YAHOO_RUN, "t.2": YAHOO_RUN}, at=stale_at)
    assert stale is False
    none, _ = st.rosters_current(league_imported_at=SETTINGS_RUN, settings_imported_at=SETTINGS_RUN, teams=[],
        rosters={}, at=CREATED)
    assert none is False
