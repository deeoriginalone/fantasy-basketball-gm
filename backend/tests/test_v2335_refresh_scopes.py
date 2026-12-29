"""V2.3.3.5: Daily Matchup scoped refresh (Yahoo only / NBA only / Yahoo then NBA) and its backup gate.

Synthetic providers only (reused from test_waiver_refresh): no Yahoo, NBA or production database is ever contacted.
"""
import asyncio
import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings
from app.core.database import get_session
from app.core.provider_lock import ProviderImportLock
from app.features.players.contracts import PlayerImportResult
from app.features.waivers import context_cache
from app.features.waivers import refresh as refresh_module
from app.features.waivers.contracts import EvidenceStatus, RefreshJob, RefreshStage
from app.features.waivers.refresh import (
    STAGES, GuardedYahooClient, PracticeLeagueRequestBlocked, RefreshCoordinator, refresh_coordinator,
)
from app.services.yahoo.client import YahooFantasyClient
from owner_support import OWNER_FIELDS, authorize_owner
from test_waiver_refresh import FixtureNba, FixtureYahoo, harness, roster_rows, stages  # noqa: F401 - fixture reuse

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="Set TEST_DATABASE_URL for refresh scope tests")
YAHOO = ("LEAGUE_SETTINGS", "PLAYER_POOL", "LEAGUE_ROSTERS", "ROSTER_SLOTS", "YAHOO_AVAILABILITY_STATUS")
NBA = ("NBA_TEAMS_PLAYERS", "NBA_SCHEDULE", "NBA_GAME_LOGS", "NBA_SEASON_STATS")
# V2.3.3.5A: the gate re-verifies the dump itself, so fixtures write a real (tiny) custom-format-magic dump.
DUMP_BYTES = b"PGDMP" + bytes(range(256)) * 4 + b"fixture-dump-tail"
SHA = hashlib.sha256(DUMP_BYTES).hexdigest()
DB_NAME = "secret_prod_db_name"
DUMP_FILE = "fbgm-20261229T100212Z.dump"


def mr():
    from app.features.waivers import matchup_refresh
    return matchup_refresh


def run_scope(coordinator: RefreshCoordinator, scope: str, client_request_id: str | None = None):
    async def go():
        job, already = await coordinator.start(scope=scope, client_request_id=client_request_id)
        await coordinator.wait()
        return job, already, coordinator.snapshot()
    return asyncio.run(go())


# ---- coordinator scopes -------------------------------------------------------------------------------------------
def test_yahoo_only_runs_yahoo_and_never_constructs_the_nba_client(harness):
    world, sequence, make, engine, sessions = harness
    yahoo = FixtureYahoo(world, sequence)
    coordinator = make(yahoo, FixtureNba(world, sequence))
    constructed = []
    coordinator.nba_source_factory = lambda: constructed.append(1) or FixtureNba(world, sequence)
    job, already, done = run_scope(coordinator, "YAHOO_ONLY", "yahoo-only-1")
    assert not already and job.scope == "YAHOO_ONLY" and job.client_request_id == "yahoo-only-1"
    by = stages(done)
    assert done.state == "SUCCEEDED", done.message
    assert all(by[name].state == "SUCCEEDED" for name in YAHOO)
    assert all(by[name].state == "SKIPPED" and by[name].message == "Not in this refresh's scope (Yahoo only)." for name in NBA)
    assert by["POST_REFRESH_VERIFICATION"].state == "SUCCEEDED", by["POST_REFRESH_VERIFICATION"].message
    assert constructed == [] and not any(source == "nba" for source, _ in sequence)
    assert yahoo.paths and done.yahoo_requests == len(yahoo.paths)
    # Scoped jobs never count as a complete refresh; the per-source success is tracked instead.
    assert coordinator._last_success is None
    assert set(coordinator.source_success()) == {"YAHOO"}


def test_nba_only_makes_zero_yahoo_requests(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence), FixtureNba(world, sequence))
    assert run_scope(coordinator, "YAHOO_ONLY")[2].state == "SUCCEEDED"
    yahoo, nba = FixtureYahoo(world, sequence), FixtureNba(world, sequence)
    make(yahoo, nba, coordinator)
    _, _, done = run_scope(coordinator, "NBA_ONLY")
    by = stages(done)
    assert done.state == "SUCCEEDED", done.message
    assert yahoo.paths == [] and done.yahoo_requests == 0
    assert nba.calls[0] == "teams"
    assert all(by[name].state == "SKIPPED" and by[name].message == "Not in this refresh's scope (NBA only)." for name in YAHOO)
    assert all(by[name].state == "SUCCEEDED" for name in NBA)
    assert coordinator._last_success is None and set(coordinator.source_success()) == {"YAHOO", "NBA"}


def test_yahoo_then_nba_runs_in_order_and_counts_as_complete(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence), FixtureNba(world, sequence))
    _, _, done = run_scope(coordinator, "YAHOO_THEN_NBA")
    assert done.state == "SUCCEEDED", done.message
    first_nba = next(index for index, (source, _) in enumerate(sequence) if source == "nba")
    assert first_nba > 0 and all(source == "yahoo" for source, _ in sequence[:first_nba])
    assert all(source == "nba" for source, _ in sequence[first_nba:]), "no Yahoo call after NBA started"
    assert coordinator._last_success is not None and coordinator._last_success.job_id == done.job_id


def test_yahoo_then_nba_stops_when_yahoo_fails(harness):
    world, sequence, make, engine, sessions = harness
    nba = FixtureNba(world, sequence)
    coordinator = make(FixtureYahoo(world, sequence, fail_on=f"team/{world.rival}/roster"), nba)
    _, _, done = run_scope(coordinator, "YAHOO_THEN_NBA")
    by = stages(done)
    assert by["LEAGUE_ROSTERS"].state == "FAILED"
    assert nba.calls == [] and not any(source == "nba" for source, _ in sequence)
    for name in NBA:
        assert by[name].state == "SKIPPED"
        assert by[name].message == "Skipped because the Yahoo refresh failed; the combined refresh stopped."
    assert done.state in {"PARTIAL_FAILURE", "FAILED"} and coordinator._last_success is None
    assert "YAHOO" not in coordinator.source_success()


def test_yahoo_then_nba_nba_failure_is_partial_failure(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence), FixtureNba(world, sequence, fail_at="logs"))
    _, _, done = run_scope(coordinator, "YAHOO_THEN_NBA")
    by = stages(done)
    assert done.state == "PARTIAL_FAILURE"
    assert all(by[name].state == "SUCCEEDED" for name in YAHOO)
    assert by["NBA_GAME_LOGS"].state == "FAILED"
    assert coordinator._last_success is None and set(coordinator.source_success()) == {"YAHOO"}


def test_duplicate_starts_share_one_job_and_client_request_id_is_idempotent(harness):
    world, sequence, make, engine, sessions = harness
    yahoo = FixtureYahoo(world, sequence, delay=0.03)
    coordinator = make(yahoo, FixtureNba(world, sequence))

    async def go():
        first = await coordinator.start_detailed(scope="YAHOO_ONLY", client_request_id="click-0001")
        second = await coordinator.start_detailed(scope="NBA_ONLY", client_request_id="click-0002")
        same = await coordinator.start_detailed(scope="YAHOO_ONLY", client_request_id="click-0001")
        await coordinator.wait()
        calls = len(yahoo.paths)
        after = await coordinator.start_detailed(scope="YAHOO_ONLY", client_request_id="click-0001")
        assert coordinator._task is None or coordinator._task.done()
        return first, second, same, after, calls
    first, second, same, after, calls = asyncio.run(go())
    assert first[1] is False and first[2] is False
    assert second[0].job_id == first[0].job_id and second[1] is True and second[2] is False
    assert same[0].job_id == first[0].job_id and same[1] is True and same[2] is True
    assert after[0].job_id == first[0].job_id and after[1] is False and after[2] is True
    assert after[0].state == "SUCCEEDED" and not after[0].active
    assert len(yahoo.paths) == calls, "an idempotent repeat makes no provider request"


def test_client_timeout_does_not_cancel_the_job(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence, delay=0.02), FixtureNba(world, sequence))

    async def go():
        await coordinator.start(scope="YAHOO_ONLY", client_request_id="timeout-01")
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(coordinator.wait(), timeout=0.01)
        assert coordinator.snapshot().active
        await coordinator.wait()
        async with sessions() as session:
            return await coordinator.status(session)
    status = asyncio.run(go())
    assert status.job.state == "SUCCEEDED" and not status.job.active


def mock_yahoo(handler):
    return lambda: YahooFantasyClient(transport=httpx.MockTransport(handler), max_attempts=2, base_retry_delay=0.001)


@pytest.mark.parametrize("response, code", [
    # V2.3.3.5A: distinct structured codes (401 keeps its existing name; the rest were the generic YAHOO_REQUEST_FAILED).
    (httpx.Response(401, text="secret provider body"), "YAHOO_AUTH_REQUIRED"),
    (httpx.Response(429, text="secret provider body"), "PROVIDER_RATE_LIMITED"),
    (httpx.Response(502, text="secret provider body"), "PROVIDER_UNAVAILABLE"),
    (httpx.Response(200, text="{not json secret provider body"), "PROVIDER_MALFORMED"),
])
def test_yahoo_http_failures_are_structured_and_stop_the_combined_refresh(harness, response, code):
    world, sequence, make, engine, sessions = harness
    nba = FixtureNba(world, sequence)
    coordinator = make(FixtureYahoo(world, sequence), nba)
    coordinator.yahoo_client_factory = mock_yahoo(lambda request: response)
    _, _, done = run_scope(coordinator, "YAHOO_THEN_NBA")
    by = stages(done)
    assert done.state == "FAILED" and by["LEAGUE_SETTINGS"].state == "FAILED"
    assert by["LEAGUE_SETTINGS"].error_code == code
    assert nba.calls == []
    assert "secret provider body" not in done.model_dump_json()


def test_malformed_yahoo_payload_fails_without_writing(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence), FixtureNba(world, sequence))
    coordinator.yahoo_client_factory = mock_yahoo(lambda request: httpx.Response(200, json={"unexpected": [1, 2]}))
    _, _, done = run_scope(coordinator, "YAHOO_ONLY")
    assert done.state == "FAILED" and stages(done)["LEAGUE_SETTINGS"].state == "FAILED"
    assert asyncio.run(roster_rows(sessions, world.league_key)) == []


def test_partial_persistence_failure_keeps_previous_rosters_and_reports_error(harness, monkeypatch):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence), FixtureNba(world, sequence))
    assert run_scope(coordinator, "YAHOO_ONLY")[2].state == "SUCCEEDED"
    before = asyncio.run(roster_rows(sessions, world.league_key))

    async def fake_players(session, fetched):
        return PlayerImportResult(league_count=1, players_seen=len(fetched.global_players), created_count=0,
            updated_count=0, unchanged_count=0, roster_entry_count=fetched.roster_entry_count, changes=[],
            imported_at=datetime.now(timezone.utc))
    monkeypatch.setattr(refresh_module, "persist_yahoo_players", fake_players)
    make(FixtureYahoo(world, sequence), FixtureNba(world, sequence), coordinator)
    _, _, done = run_scope(coordinator, "YAHOO_ONLY")
    by = stages(done)
    assert done.state == "PARTIAL_FAILURE"
    assert by["PLAYER_POOL"].state == "FAILED" and by["PLAYER_POOL"].error_code == "PERSISTENCE_NOT_VERIFIED"
    assert asyncio.run(roster_rows(sessions, world.league_key)) == before

    async def status():
        async with sessions() as session:
            return await coordinator.status(session)
    sources = {row.source: row for row in mr().source_readiness(asyncio.run(status()), coordinator.source_success())}
    assert sources["YAHOO"].readiness == "ERROR"


def test_wrong_league_and_practice_league_are_refused(harness):
    world, sequence, make, engine, sessions = harness
    nba = FixtureNba(world, sequence)
    yahoo = FixtureYahoo(world, sequence)
    coordinator = make(yahoo, nba)
    coordinator.settings_provider = lambda: Settings(database_url=TEST_DATABASE_URL,
        waiver_manager_team_key=f"{world.game_key}.l.999999.t.1")
    _, _, done = run_scope(coordinator, "YAHOO_THEN_NBA")
    by = stages(done)
    assert by["LEAGUE_SETTINGS"].state == "FAILED" and nba.calls == []
    assert not any(world.practice_key in path or "yahoo-mock-practice" in path for path in yahoo.paths)
    assert not any("transaction" in path.lower() for path in yahoo.paths)

    async def guarded():
        client = GuardedYahooClient(yahoo, {world.practice_key})
        for path in (f"league/{world.practice_key}/settings", "league/yahoo-mock-practice.x/teams",
                f"league/{world.league_key}/transactions"):
            with pytest.raises(PracticeLeagueRequestBlocked):
                await client.get_json(path, "token")
        return client
    client = asyncio.run(guarded())
    assert client.paths == [] and client.blocked_attempts == 3


def test_cache_is_cleared_after_a_job_persists(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence), FixtureNba(world, sequence))
    now = datetime.now(timezone.utc)
    context_cache.CACHE.put(("probe",), b"x", stored_at=now, valid_until=None)
    assert len(context_cache.CACHE) >= 1
    assert run_scope(coordinator, "YAHOO_ONLY")[2].state == "SUCCEEDED"
    assert len(context_cache.CACHE) == 0


# ---- per-source readiness (pure) ----------------------------------------------------------------------------------
def evidence(states: dict[str, str], as_of: datetime | None):
    return [EvidenceStatus(stage=name, label=label, state=states.get(name, "current"),
        as_of=None if states.get(name) == "missing" else as_of, summary="", detail="")
        for name, label, _, _ in STAGES if name != "POST_REFRESH_VERIFICATION"]


def status_of(items, job=None):
    from app.features.waivers.contracts import RefreshStatus
    return RefreshStatus(job=job, evidence=items, needs_refresh=False, checked_at=datetime.now(timezone.utc))


def failed_job(stage_name: str) -> RefreshJob:
    now = datetime.now(timezone.utc)
    rows = [RefreshStage(stage=name, label=label, source=source,
        state="FAILED" if name == stage_name else "SUCCEEDED", error_code="X" if name == stage_name else None)
        for name, label, source, _ in STAGES]
    return RefreshJob(job_id="j1", state="PARTIAL_FAILURE", active=False, league_key="l", team_key="t",
        requested_at=now - timedelta(minutes=1), completed_at=now, stages=rows)


def test_source_readiness_labels():
    module = mr()
    t1 = datetime(2026, 12, 1, tzinfo=timezone.utc)
    t2 = t1 + timedelta(hours=3)

    def labels(items, job=None, success=None):
        return {row.source: row for row in module.source_readiness(status_of(items, job), success or {})}

    current = labels(evidence({}, t1))
    assert current["YAHOO"].readiness == current["NBA"].readiness == "CURRENT"
    assert current["YAHOO"].last_success_at == t1 and current["YAHOO"].last_success_source == "persisted_evidence"
    partial = labels(evidence({"PLAYER_POOL": "stale"}, t1))
    assert partial["YAHOO"].readiness == "PARTIAL" and partial["NBA"].readiness == "CURRENT"
    all_stale = labels(evidence({name: "stale" for name in NBA}, t1))
    assert all_stale["NBA"].readiness == "REFRESH_REQUIRED"
    missing = labels(evidence({"NBA_SCHEDULE": "missing"}, t1))
    assert missing["NBA"].readiness == "REFRESH_REQUIRED" and missing["NBA"].last_success_at is None
    assert missing["NBA"].last_success_source is None
    error = labels(evidence({}, t1), failed_job("NBA_GAME_LOGS"))
    assert error["NBA"].readiness == "ERROR" and error["YAHOO"].readiness == "CURRENT"
    newer = labels(evidence({}, t1), failed_job("NBA_GAME_LOGS"), {"NBA": datetime.now(timezone.utc) + timedelta(seconds=5)})
    assert newer["NBA"].readiness == "CURRENT" and newer["NBA"].last_success_source == "refresh_job"
    # Oldest as_of across the source's stages.
    mixed = evidence({}, t2)
    mixed[0] = mixed[0].model_copy(update={"as_of": t1})
    assert labels(mixed)["YAHOO"].last_success_at == t1


# ---- backup gate --------------------------------------------------------------------------------------------------
def manifest(**overrides) -> dict:
    now = datetime.now(timezone.utc)
    body = {"format": "custom", "sha256": SHA, "size_bytes": len(DUMP_BYTES),
        "created_at": (now - timedelta(hours=1)).isoformat(),
        "restore_validated": True, "restore_validated_at": (now - timedelta(minutes=50)).isoformat(),
        "database": DB_NAME, "table_inventory": {"leagues": 3, "rosters": 40}, "file_mode": "0600",
        "dump_file": DUMP_FILE, "pg_restore_list_ok": True, "pg_restore_list_entries": 42,
        "restore_validation": {"method": "disposable_container", "tables_compared": 2, "row_counts_match": True}}
    body.update(overrides)
    return {key: value for key, value in body.items() if value is not ...}


def write_manifest(tmp_path, body, mode=0o600, raw: str | None = None, dump: bool = True):
    if dump:
        dump_path = tmp_path / DUMP_FILE
        if dump_path.exists():
            os.chmod(dump_path, 0o600)
        dump_path.write_bytes(DUMP_BYTES)
        os.chmod(dump_path, 0o600)
    path = tmp_path / "manifest.json"
    path.write_text(raw if raw is not None else json.dumps(body))
    os.chmod(path, mode)
    return path


def gate(path, hours=12.0):
    settings = Settings(refresh_backup_manifest_path=str(path), refresh_backup_max_age_hours=hours)
    return mr().backup_readiness(settings, datetime.now(timezone.utc))


def test_backup_gate_ready_and_not_configured(tmp_path):
    ready = gate(write_manifest(tmp_path, manifest()))
    assert ready.state == "READY" and ready.code is None and 0.9 < ready.age_hours < 1.1
    blank = mr().backup_readiness(Settings(refresh_backup_manifest_path=""), datetime.now(timezone.utc))
    assert blank.state == "NOT_CONFIGURED"


@pytest.mark.parametrize("body, code", [
    (manifest(format="plain"), "MANIFEST_INVALID"),
    (manifest(sha256="xyz"), "MANIFEST_INVALID"),
    (manifest(sha256=...), "MANIFEST_INVALID"),
    (manifest(size_bytes=0), "MANIFEST_INVALID"),
    (manifest(size_bytes="12"), "MANIFEST_INVALID"),
    (manifest(file_mode="0644"), "MANIFEST_INVALID"),
    (manifest(table_inventory={}), "MANIFEST_INVALID"),
    (manifest(table_inventory={"leagues": -1}), "MANIFEST_INVALID"),
    (manifest(database=""), "MANIFEST_INVALID"),
    (manifest(created_at="yesterday"), "MANIFEST_INVALID"),
    (manifest(created_at="2026-12-29T01:00:00"), "MANIFEST_INVALID"),
    (manifest(restore_validated_at=...), "MANIFEST_INVALID"),
    (manifest(restore_validated=False), "RESTORE_NOT_VALIDATED"),
    (manifest(created_at=(datetime.now(timezone.utc) - timedelta(hours=13)).isoformat(),
        restore_validated_at=(datetime.now(timezone.utc) - timedelta(hours=12.5)).isoformat()), "BACKUP_TOO_OLD"),
    (manifest(created_at=(datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
        restore_validated_at=(datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()), "BACKUP_IN_FUTURE"),
    ([1, 2], "MANIFEST_INVALID"),
])
def test_backup_gate_not_ready_codes(tmp_path, body, code):
    result = gate(write_manifest(tmp_path, body))
    assert (result.state, result.code) == ("NOT_READY", code)


def test_backup_gate_missing_unreadable_and_permissions(tmp_path):
    assert gate(tmp_path / "absent.json").code == "MANIFEST_MISSING"
    assert gate(write_manifest(tmp_path, None, raw="{not json")).code == "MANIFEST_UNREADABLE"
    assert gate(tmp_path).code == "MANIFEST_UNREADABLE", "a directory is not a manifest"
    loose = gate(write_manifest(tmp_path, manifest(), mode=0o644))
    assert (loose.state, loose.code) == ("NOT_READY", "MANIFEST_PERMISSIONS")


def test_backup_gate_fails_closed_on_unexpected_errors(tmp_path, monkeypatch):
    path = write_manifest(tmp_path, manifest())
    monkeypatch.setattr(mr().json, "loads", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    result = gate(path)
    assert result.state == "NOT_READY" and result.code == "MANIFEST_UNREADABLE"


# ---- HTTP surface -------------------------------------------------------------------------------------------------
@pytest.fixture
def api(harness, tmp_path, monkeypatch):
    world, sequence, make, engine, sessions = harness
    yahoo, nba = FixtureYahoo(world, sequence, delay=0.01), FixtureNba(world, sequence)
    refresh_coordinator.reset()
    make(yahoo, nba, refresh_coordinator)
    monkeypatch.setattr(get_settings(), "waiver_manager_team_key", world.manager)
    path = write_manifest(tmp_path, manifest())
    config = {"settings": Settings(database_url=TEST_DATABASE_URL, waiver_manager_team_key=world.manager,
        matchup_refresh_enabled=True, refresh_backup_manifest_path=str(path), **OWNER_FIELDS)}
    app = FastAPI()
    app.include_router(mr().router)
    from app.core.owner_auth import router as owner_router
    app.include_router(owner_router)

    async def session_override():
        async with sessions() as session:
            yield session
    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_settings] = lambda: config["settings"]
    try:
        with TestClient(app) as client:
            authorize_owner(client)  # V2.3.3.5A: refresh POSTs require the owner session (exact Origin + cookie)
            yield client, config, yahoo, nba, path, world, engine
    finally:
        refresh_coordinator.reset()


def wait_done(client):
    for _ in range(400):
        body = client.get("/api/v1/matchup/refresh").json()
        if body["job"] and not body["job"]["active"]:
            return body
        time.sleep(0.03)
    raise AssertionError("refresh did not finish")


def assert_no_secrets(text, path):
    for secret in (str(path), SHA, DB_NAME, DUMP_FILE, "table_inventory", "rosters\": 40"):
        assert secret not in text, secret


def body(scope="YAHOO_THEN_NBA", rid="req-000001", confirm=True):
    return {"scope": scope, "client_request_id": rid, "confirm": confirm}


def test_http_get_reports_controls_and_sources_without_secrets(api):
    client, config, yahoo, nba, path, world, engine = api
    response = client.get("/api/v1/matchup/refresh")
    assert response.status_code == 200
    data = response.json()
    assert data["controls"]["enabled"] is True and data["controls"]["available"] is True
    assert data["controls"]["backup"]["state"] == "READY" and data["controls"]["blocked_code"] is None
    assert data["controls"]["scopes"] == ["YAHOO_THEN_NBA", "YAHOO_ONLY", "NBA_ONLY"]
    assert [row["source"] for row in data["sources"]] == ["YAHOO", "NBA"]
    assert {row["readiness"] for row in data["sources"]} == {"REFRESH_REQUIRED"}
    assert data["job"] is None and data["duplicate_request"] is False
    assert_no_secrets(response.text, path)
    assert yahoo.paths == [] and nba.calls == []


def test_http_validation_order(api):
    client, config, yahoo, nba, path, world, engine = api
    for bad in (body(confirm=False), {"scope": "YAHOO_ONLY", "client_request_id": "req-000001"},
            body(rid="short"), body(rid="bad id with spaces"), body(scope="ALL"), body(scope="FAILED_STAGES")):
        assert client.post("/api/v1/matchup/refresh", json=bad).status_code == 422, bad
    config["settings"] = config["settings"].model_copy(update={"matchup_refresh_enabled": False})
    denied = client.post("/api/v1/matchup/refresh", json=body())
    assert denied.status_code == 403 and denied.json()["detail"] == {"code": "REFRESH_CONTROLS_DISABLED"}
    status = client.get("/api/v1/matchup/refresh").json()
    assert status["controls"]["available"] is False and status["controls"]["blocked_code"] == "REFRESH_CONTROLS_DISABLED"
    assert refresh_coordinator.snapshot() is None and yahoo.paths == [] and nba.calls == []


@pytest.mark.parametrize("setup, code", [
    ("missing", "MANIFEST_MISSING"), ("loose", "MANIFEST_PERMISSIONS"), ("old", "BACKUP_TOO_OLD"),
    ("unconfigured", "BACKUP_NOT_CONFIGURED"),
])
def test_http_backup_gate_blocks_with_412(api, setup, code):
    client, config, yahoo, nba, path, world, engine = api
    if setup == "missing":
        path.unlink()
    elif setup == "loose":
        os.chmod(path, 0o640)
    elif setup == "old":
        config["settings"] = config["settings"].model_copy(update={"refresh_backup_max_age_hours": 0.5})
    else:
        config["settings"] = config["settings"].model_copy(update={"refresh_backup_manifest_path": ""})
    response = client.post("/api/v1/matchup/refresh", json=body())
    assert response.status_code == 412 and response.json()["detail"] == {"code": code}
    assert_no_secrets(response.text, path)
    status = client.get("/api/v1/matchup/refresh")
    assert status.json()["controls"]["blocked_code"] == code and status.json()["controls"]["available"] is False
    assert_no_secrets(status.text, path)
    assert refresh_coordinator.snapshot() is None and yahoo.paths == []


def test_http_full_flow_duplicates_reload_and_idempotency(api):
    client, config, yahoo, nba, path, world, engine = api
    started = client.post("/api/v1/matchup/refresh", json=body("YAHOO_THEN_NBA", "flow-00001"))
    assert started.status_code == 202, started.text
    first = started.json()
    assert first["job"]["active"] and first["job"]["scope"] == "YAHOO_THEN_NBA"
    assert first["job"]["client_request_id"] == "flow-00001" and first["already_running"] is False
    again = client.post("/api/v1/matchup/refresh", json=body("NBA_ONLY", "flow-00002")).json()
    assert again["already_running"] is True and again["job"]["job_id"] == first["job"]["job_id"]
    reload = client.get("/api/v1/matchup/refresh").json()
    assert reload["job"]["job_id"] == first["job"]["job_id"]
    done = wait_done(client)
    assert done["job"]["state"] == "SUCCEEDED", done["job"]["message"]
    assert {row["source"]: row["readiness"] for row in done["sources"]} == {"YAHOO": "CURRENT", "NBA": "CURRENT"}
    assert {row["last_success_source"] for row in done["sources"]} == {"refresh_job"}
    assert done["last_complete_refresh_source"] == "refresh_job"
    calls = (len(yahoo.paths), len(nba.calls))
    repeat = client.post("/api/v1/matchup/refresh", json=body("YAHOO_THEN_NBA", "flow-00001"))
    assert repeat.status_code == 202 and repeat.json()["duplicate_request"] is True
    assert repeat.json()["job"]["job_id"] == first["job"]["job_id"] and not repeat.json()["job"]["active"]
    assert (len(yahoo.paths), len(nba.calls)) == calls
    assert not any("transaction" in p.lower() for p in yahoo.paths) and done["job"]["yahoo_transactions_executed"] == 0
    assert_no_secrets(repeat.text, path)


def test_http_provider_lock_contention_returns_409(api):
    client, config, yahoo, nba, path, world, engine = api
    other = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    lock = ProviderImportLock(other)
    client.portal.call(lock.acquire)
    try:
        response = client.post("/api/v1/matchup/refresh", json=body())
        assert response.status_code == 409 and response.json()["detail"]["code"] == "PROVIDER_IMPORT_IN_PROGRESS"
    finally:
        client.portal.call(lock.release)
        client.portal.call(other.dispose)
    assert yahoo.paths == []


def test_router_is_registered_in_the_application():
    from app.main import app
    paths = app.openapi()["paths"]
    assert {"get", "post"} <= set(paths["/api/v1/matchup/refresh"])
    assert {"get", "post"} <= set(paths["/api/v1/waivers/refresh"])
    defaults = Settings()
    assert defaults.matchup_refresh_enabled is False and defaults.refresh_backup_manifest_path == ""
    assert defaults.refresh_backup_max_age_hours == 12.0


# ---- Fix Round 1 (Automation Engineer review) ---------------------------------------------------------------------
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), 0, -1, 168.5, "nan"])
def test_f1_max_age_setting_rejects_non_finite_and_out_of_range(value):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        Settings(refresh_backup_max_age_hours=value)
    assert Settings(refresh_backup_max_age_hours=168).refresh_backup_max_age_hours == 168


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 0.0, -5.0, 1000.0])
def test_f1_gate_fails_closed_on_an_invalid_max_age_even_if_validation_was_bypassed(tmp_path, value):
    old = (datetime.now(timezone.utc) - timedelta(days=400))
    path = write_manifest(tmp_path, manifest(created_at=old.isoformat(),
        restore_validated_at=(old + timedelta(minutes=5)).isoformat()))
    settings = Settings.model_construct(**{**Settings().model_dump(), "refresh_backup_manifest_path": str(path),
        "refresh_backup_max_age_hours": value})
    result = mr().backup_readiness(settings, datetime.now(timezone.utc))
    assert result.state == "NOT_READY" and result.code == "BACKUP_GATE_MISCONFIGURED"
    fresh = write_manifest(tmp_path, manifest())
    settings = Settings.model_construct(**{**Settings().model_dump(), "refresh_backup_manifest_path": str(fresh),
        "refresh_backup_max_age_hours": value})
    assert mr().backup_readiness(settings, datetime.now(timezone.utc)).state == "NOT_READY"


def test_f2_future_timestamps_beyond_skew_are_rejected_within_skew_accepted(tmp_path):
    now = datetime.now(timezone.utc)
    future_validated = gate(write_manifest(tmp_path, manifest(restore_validated_at=(now + timedelta(minutes=30)).isoformat())))
    assert (future_validated.state, future_validated.code) == ("NOT_READY", "BACKUP_IN_FUTURE")
    future_created = gate(write_manifest(tmp_path, manifest(created_at=(now + timedelta(minutes=6)).isoformat(),
        restore_validated_at=(now + timedelta(minutes=7)).isoformat())))
    assert (future_created.state, future_created.code) == ("NOT_READY", "BACKUP_IN_FUTURE")
    skewed = gate(write_manifest(tmp_path, manifest(created_at=(now + timedelta(minutes=2)).isoformat(),
        restore_validated_at=(now + timedelta(minutes=4)).isoformat())))
    assert skewed.state == "READY", skewed


@pytest.mark.parametrize("dump_file", [..., "", "   ", "../x.dump", "/abs/x.dump", "dir/x.dump", "dir\\x.dump", ".", "..", 7])
def test_f3_manifest_must_name_the_dump_by_basename(tmp_path, dump_file):
    result = gate(write_manifest(tmp_path, manifest(dump_file=dump_file)))
    assert (result.state, result.code) == ("NOT_READY", "MANIFEST_INVALID")


def test_f8_lock_is_released_and_job_inactive_even_if_completion_raises(harness, monkeypatch):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence), FixtureNba(world, sequence))
    original = RefreshCoordinator._complete

    def broken(self, job, boundaries):
        raise RuntimeError("synthetic completion failure")
    monkeypatch.setattr(RefreshCoordinator, "_complete", broken)

    async def go():
        await coordinator.start(scope="YAHOO_ONLY", client_request_id="f8-complete")
        try:
            await coordinator.wait()
        except RuntimeError:
            pass
        lock = ProviderImportLock(engine)
        await lock.acquire()  # raises ProviderImportBusy if the refresh still held the advisory lock
        await lock.release()
        return coordinator.snapshot()
    job = asyncio.run(go())
    assert job.active is False and job.state == "FAILED" and job.completed_at is not None
    monkeypatch.setattr(RefreshCoordinator, "_complete", original)
    started, already = asyncio.run(coordinator.start(scope="YAHOO_ONLY", client_request_id="f8-after-01"))
    assert not already, "a new refresh can start after the failed completion"
    asyncio.run(engine.dispose())


# ---- Fix Round 2 (Repository Guardian) ----------------------------------------------------------------------------
NOT_RERUN = "Not rerun: this source succeeded in the previous refresh."


def retry(coordinator: RefreshCoordinator):
    async def go():
        job, already = await coordinator.start(retry_failed=True)
        await coordinator.wait()
        return coordinator.snapshot()
    return asyncio.run(go())


def assert_no_unrecorded_not_rerun_claim(job, recorded_sources: set[str]):
    for stage in job.stages:
        if stage.message == NOT_RERUN:
            assert stage.source in recorded_sources, (stage.stage, "claimed a previous success that was never recorded")


def test_m1_nba_only_failure_then_retry_reruns_yahoo_never_recorded(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence), FixtureNba(world, sequence, fail_at="logs"))
    _, _, failed = run_scope(coordinator, "NBA_ONLY")
    assert failed.state == "FAILED" and coordinator._last_success is None
    yahoo, nba = FixtureYahoo(world, sequence), FixtureNba(world, sequence)
    make(yahoo, nba, coordinator)
    retried = retry(coordinator)
    by = stages(retried)
    assert retried.scope == "FAILED_STAGES" and retried.retry_of == failed.job_id
    assert yahoo.paths, "Yahoo never succeeded in this process, so the retry must run it"
    assert all(by[name].state == "SUCCEEDED" for name in (*YAHOO, *NBA)), retried.message
    assert_no_unrecorded_not_rerun_claim(retried, set())
    assert retried.state == "SUCCEEDED" and coordinator._last_success.job_id == retried.job_id


def test_m1_yahoo_only_failure_then_retry_reruns_nba_never_recorded(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence, fail_on=f"team/{world.rival}/roster"), FixtureNba(world, sequence))
    _, _, failed = run_scope(coordinator, "YAHOO_ONLY")
    assert stages(failed)["LEAGUE_ROSTERS"].state == "FAILED" and stages(failed)["LEAGUE_SETTINGS"].state == "SUCCEEDED"
    yahoo, nba = FixtureYahoo(world, sequence), FixtureNba(world, sequence)
    make(yahoo, nba, coordinator)
    retried = retry(coordinator)
    by = stages(retried)
    assert nba.calls, "NBA never succeeded in this process, so the retry must run it"
    assert all(by[name].state == "SUCCEEDED" for name in (*YAHOO_STAGES_PLAYERS, *NBA)), retried.message
    # League/settings did succeed in this process (recorded), so not rerunning it is a true statement.
    assert by["LEAGUE_SETTINGS"].state == "SKIPPED" and by["LEAGUE_SETTINGS"].message == NOT_RERUN
    assert_no_unrecorded_not_rerun_claim(retried, {"YAHOO"})
    assert retried.state == "SUCCEEDED" and coordinator._last_success.job_id == retried.job_id


YAHOO_STAGES_PLAYERS = ("PLAYER_POOL", "LEAGUE_ROSTERS", "ROSTER_SLOTS", "YAHOO_AVAILABILITY_STATUS")


def test_m1_yahoo_then_nba_stopped_then_retry_reruns_everything(harness):
    world, sequence, make, engine, sessions = harness
    nba = FixtureNba(world, sequence)
    coordinator = make(FixtureYahoo(world, sequence, fail_on=f"league/{world.league_key}/settings"), nba)
    _, _, failed = run_scope(coordinator, "YAHOO_THEN_NBA")
    assert failed.state == "FAILED" and nba.calls == []
    yahoo, nba = FixtureYahoo(world, sequence), FixtureNba(world, sequence)
    make(yahoo, nba, coordinator)
    retried = retry(coordinator)
    assert yahoo.paths and nba.calls
    assert all(stage.state == "SUCCEEDED" for stage in retried.stages), retried.message
    assert_no_unrecorded_not_rerun_claim(retried, set())
    assert coordinator._last_success.job_id == retried.job_id


def test_m1_all_partial_failure_then_retry_is_unchanged(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence), FixtureNba(world, sequence, fail_at="logs"))
    _, _, failed = run_scope(coordinator, "ALL")
    assert failed.state == "PARTIAL_FAILURE" and coordinator._last_success is None
    yahoo, nba = FixtureYahoo(world, sequence), FixtureNba(world, sequence)
    make(yahoo, nba, coordinator)
    retried = retry(coordinator)
    by = stages(retried)
    assert yahoo.paths == [] and nba.calls[0] == "teams"
    assert all(by[name].state == "SKIPPED" and by[name].message == NOT_RERUN for name in YAHOO)
    assert retried.state == "SUCCEEDED" and coordinator._last_success.job_id == retried.job_id


def test_m1_retry_never_counts_as_complete_without_every_source_recorded(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence), FixtureNba(world, sequence, fail_at="logs"))
    assert run_scope(coordinator, "NBA_ONLY")[2].state == "FAILED"
    assert coordinator._boundary_ok == {"NBA": False}, "Yahoo has no record in this process"
    # The retry must rerun the unrecorded Yahoo source; when Yahoo then fails it never counts as complete.
    make(FixtureYahoo(world, sequence, fail_on=f"team/{world.rival}/roster"), FixtureNba(world, sequence), coordinator)
    retried = retry(coordinator)
    assert retried.state != "SUCCEEDED" and coordinator._last_success is None


def test_l3_reused_request_id_with_a_different_scope_is_rejected(harness):
    world, sequence, make, engine, sessions = harness
    from fastapi import HTTPException as FastHTTPException
    yahoo = FixtureYahoo(world, sequence, delay=0.02)
    coordinator = make(yahoo, FixtureNba(world, sequence))

    async def go():
        await coordinator.start_detailed(scope="YAHOO_ONLY", client_request_id="scope-0001")
        with pytest.raises(FastHTTPException) as active:
            await coordinator.start_detailed(scope="NBA_ONLY", client_request_id="scope-0001")
        await coordinator.wait()
        with pytest.raises(FastHTTPException) as done:
            await coordinator.start_detailed(scope="YAHOO_THEN_NBA", client_request_id="scope-0001")
        same = await coordinator.start_detailed(scope="YAHOO_ONLY", client_request_id="scope-0001")
        return active.value, done.value, same
    active, done, same = asyncio.run(go())
    for error in (active, done):
        assert error.status_code == 409 and error.detail["code"] == "REQUEST_ID_SCOPE_MISMATCH"
    assert same[2] is True and same[0].scope == "YAHOO_ONLY"


def test_l3_http_scope_mismatch_returns_409(api):
    client, config, yahoo, nba, path, world, engine = api
    assert client.post("/api/v1/matchup/refresh", json=body("YAHOO_ONLY", "http-scope-1")).status_code == 202
    wait_done(client)
    mismatch = client.post("/api/v1/matchup/refresh", json=body("NBA_ONLY", "http-scope-1"))
    assert mismatch.status_code == 409 and mismatch.json()["detail"]["code"] == "REQUEST_ID_SCOPE_MISMATCH"
    assert_no_secrets(mismatch.text, path)
    same = client.post("/api/v1/matchup/refresh", json=body("YAHOO_ONLY", "http-scope-1"))
    assert same.status_code == 202 and same.json()["duplicate_request"] is True
    assert nba.calls == []
