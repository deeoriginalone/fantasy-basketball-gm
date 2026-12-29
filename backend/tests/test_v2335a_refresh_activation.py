"""V2.3.3.5A refresh activation: owner-only authorization, hardened backup gate, structured provider errors and the
preview-only synthetic providers. No Yahoo, NBA, Fantrax or production database is ever contacted: HTTP tests use
in-process apps; DB tests use the disposable TEST_DATABASE_URL harness reused from test_waiver_refresh.
"""
import asyncio
import hashlib
import inspect
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.database import get_session
from app.services.nba.client import NbaDataSourceError
from app.services.yahoo.client import YahooFantasyClient, YahooTransientError
from owner_support import (
    OWNER_COOKIE, OWNER_FIELDS, OWNER_ORIGIN, OWNER_SECRET, authorize_owner, owner_cookie_value, write_ready_backup,
)

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not TEST_DATABASE_URL, reason="Set TEST_DATABASE_URL for refresh activation DB tests")
PROTECTED = [
    ("/api/v1/matchup/refresh", {"scope": "YAHOO_ONLY", "client_request_id": "owner-req-01", "confirm": True}),
    ("/api/v1/waivers/refresh", None),
    ("/api/v1/nba/import", None),
    ("/api/v1/leagues/import", None),
    ("/api/v1/players/import", None),
]
CREDENTIALS = ("yahoo_client_id", "yahoo_client_secret", "token_encryption_key", "oauth_state_secret")


def owner_auth():
    from app.core import owner_auth as module
    return module


def mr():
    from app.features.waivers import matchup_refresh
    return matchup_refresh


def synthetic():
    from app.features.waivers import synthetic_providers
    return synthetic_providers


# ---- owner session endpoints (no database) ------------------------------------------------------------------------
@pytest.fixture
def owner_app():
    config = {"settings": Settings(**OWNER_FIELDS)}
    app = FastAPI()
    app.include_router(owner_auth().router)

    @app.post("/api/v1/probe", dependencies=[__import__("fastapi").Depends(owner_auth().require_owner)])
    async def probe() -> dict:
        return {"ok": True}

    app.dependency_overrides[get_settings] = lambda: config["settings"]
    with TestClient(app, base_url="https://testserver") as client:  # https: the jar must send the Secure cookie
        yield client, config


def login(client, secret=OWNER_SECRET, origin=OWNER_ORIGIN):
    headers = {"Origin": origin} if origin is not None else {}
    return client.post("/api/v1/owner/session", json={"secret": secret}, headers=headers)


def test_owner_session_login_sets_a_strict_httponly_cookie_and_never_echoes_the_secret(owner_app, caplog):
    client, config = owner_app
    caplog.set_level(logging.DEBUG)
    assert client.get("/api/v1/owner/session").json() == {"configured": True, "authorized": False, "insecure_preview": False,
        "access_mode": "OWNER_SESSION"}
    response = login(client)
    assert response.status_code == 200, response.text
    assert response.json() == {"configured": True, "authorized": True, "insecure_preview": False,
        "access_mode": "OWNER_SESSION"}
    cookie = response.headers["set-cookie"]
    lowered = cookie.lower()
    assert cookie.startswith(f"{OWNER_COOKIE}=")
    assert "httponly" in lowered and "samesite=strict" in lowered and "secure" in lowered and "path=/api" in lowered
    assert "max-age=2592000" in lowered
    assert OWNER_SECRET not in response.text and OWNER_SECRET not in cookie
    assert OWNER_SECRET not in caplog.text
    assert client.get("/api/v1/owner/session").json()["authorized"] is True
    assert client.post("/api/v1/probe", headers={"Origin": OWNER_ORIGIN}).status_code == 200
    logout = client.delete("/api/v1/owner/session", headers={"Origin": OWNER_ORIGIN})
    assert logout.status_code == 200 and f"{OWNER_COOKIE}=" in logout.headers["set-cookie"]
    assert client.get("/api/v1/owner/session").json()["authorized"] is False
    assert client.post("/api/v1/probe", headers={"Origin": OWNER_ORIGIN}).json()["detail"] == {"code": "OWNER_AUTH_REQUIRED"}


def test_owner_login_wrong_secret_is_401_and_rate_limited_after_five_failures(owner_app, caplog):
    client, config = owner_app
    caplog.set_level(logging.DEBUG)
    for attempt in range(5):
        response = login(client, secret=f"wrong-secret-{attempt}")
        assert response.status_code == 401 and response.json()["detail"] == {"code": "OWNER_AUTH_INVALID"}
        assert "set-cookie" not in response.headers
    limited = login(client)
    assert limited.status_code == 429 and limited.json()["detail"] == {"code": "OWNER_AUTH_RATE_LIMITED"}
    assert "set-cookie" not in limited.headers, "even the right secret is refused while rate limited"
    assert "wrong-secret-" not in caplog.text and OWNER_SECRET not in caplog.text


def test_owner_login_rate_limit_window_expires(owner_app, monkeypatch):
    client, config = owner_app
    clock = {"now": 1000.0}
    monkeypatch.setattr(owner_auth(), "monotonic", lambda: clock["now"])
    for _ in range(5):
        assert login(client, secret="nope").status_code == 401
    assert login(client).status_code == 429
    clock["now"] += 15 * 60 + 1
    assert login(client).status_code == 200


@pytest.mark.parametrize("origin, extra, code", [
    (None, {}, 403), ("https://evil.example", {}, 403), (OWNER_ORIGIN + "/", {}, 403),
    ("http://owner.fbgm.test", {}, 403), (OWNER_ORIGIN, {"Sec-Fetch-Site": "cross-site"}, 403),
    (OWNER_ORIGIN, {"Sec-Fetch-Site": "same-site"}, 403),
])
def test_owner_login_and_logout_require_the_exact_origin(owner_app, origin, extra, code):
    client, config = owner_app
    headers = {**({"Origin": origin} if origin is not None else {}), **extra}
    response = client.post("/api/v1/owner/session", json={"secret": OWNER_SECRET}, headers=headers)
    assert response.status_code == code and response.json()["detail"] == {"code": "OWNER_ORIGIN_REJECTED"}
    assert "set-cookie" not in response.headers
    assert client.delete("/api/v1/owner/session", headers=headers).status_code == 403


@pytest.mark.parametrize("payload", [{"secret": OWNER_SECRET, "extra": 1}, {"secret": "x" * 513}, {}, {"secret": 5}])
def test_owner_login_body_is_strict(owner_app, payload):
    client, config = owner_app
    assert client.post("/api/v1/owner/session", json=payload, headers={"Origin": OWNER_ORIGIN}).status_code == 422


def test_session_get_is_read_only_and_needs_no_origin(owner_app):
    client, config = owner_app
    client.cookies.set(OWNER_COOKIE, owner_cookie_value())
    assert client.get("/api/v1/owner/session").json()["authorized"] is True


@pytest.mark.parametrize("cookie", [
    "", "garbage", "abc.def", f"{int(time.time())}.{'0' * 64}",
    owner_cookie_value(secret="another-secret-that-is-also-long-enough-000000"),
    owner_cookie_value(stamp=int(time.time()) - 31 * 86400),  # expired
    owner_cookie_value(stamp=int(time.time()) + 3600),  # future beyond skew
    "-5." + owner_cookie_value().split(".")[1],
])
def test_invalid_expired_future_or_forged_cookies_are_401(owner_app, cookie):
    client, config = owner_app
    client.cookies.set(OWNER_COOKIE, cookie)
    response = client.post("/api/v1/probe", headers={"Origin": OWNER_ORIGIN})
    assert response.status_code == 401 and response.json()["detail"] == {"code": "OWNER_AUTH_REQUIRED"}
    assert client.get("/api/v1/owner/session").json()["authorized"] is False


def test_cookie_within_clock_skew_is_accepted(owner_app):
    client, config = owner_app
    client.cookies.set(OWNER_COOKIE, owner_cookie_value(stamp=int(time.time()) + 120))
    assert client.post("/api/v1/probe", headers={"Origin": OWNER_ORIGIN}).status_code == 200


def test_valid_cookie_with_wrong_or_missing_origin_is_rejected_csrf(owner_app):
    client, config = owner_app
    client.cookies.set(OWNER_COOKIE, owner_cookie_value())
    for headers in ({}, {"Origin": "https://evil.example"}, {"Origin": "null"},
            {"Origin": OWNER_ORIGIN, "Sec-Fetch-Site": "cross-site"}):
        response = client.post("/api/v1/probe", headers=headers)
        assert response.status_code == 403 and response.json()["detail"] == {"code": "OWNER_ORIGIN_REJECTED"}, headers
    assert client.post("/api/v1/probe", headers={"Origin": OWNER_ORIGIN, "Sec-Fetch-Site": "same-origin"}).status_code == 200


@pytest.mark.parametrize("fields", [
    {},  # nothing configured
    {"owner_secret": "short", "owner_origin": OWNER_ORIGIN},
    {"owner_secret": OWNER_SECRET, "owner_origin": ""},
    {"owner_secret": OWNER_SECRET, "owner_origin": "http://192.168.1.5:5190"},  # http without the preview flag
    {"owner_secret": OWNER_SECRET, "owner_origin": OWNER_ORIGIN + "/app"},
    {"owner_secret": OWNER_SECRET, "owner_origin": "https://"},
])
def test_not_configured_fails_closed_with_503(owner_app, fields):
    client, config = owner_app
    config["settings"] = Settings(**fields)
    client.cookies.set(OWNER_COOKIE, owner_cookie_value())
    assert client.get("/api/v1/owner/session").json() == {"configured": False, "authorized": False, "insecure_preview": False,
        "access_mode": "OWNER_SESSION"}
    response = client.post("/api/v1/probe", headers={"Origin": fields.get("owner_origin") or OWNER_ORIGIN})
    assert response.status_code == 503 and response.json()["detail"] == {"code": "OWNER_AUTH_NOT_CONFIGURED"}
    assert login(client, origin=fields.get("owner_origin") or OWNER_ORIGIN).status_code == 503


def test_insecure_preview_allows_http_origin_and_non_secure_cookie_only_without_credentials(owner_app):
    client, config = owner_app
    preview = "http://192.168.1.5:5190"
    config["settings"] = Settings(owner_secret=OWNER_SECRET, owner_origin=preview, owner_allow_insecure_preview=True)
    assert client.get("/api/v1/owner/session").json() == {"configured": True, "authorized": False, "insecure_preview": True,
        "access_mode": "OWNER_SESSION"}
    response = login(client, origin=preview)
    assert response.status_code == 200 and response.json()["insecure_preview"] is True
    assert "secure" not in response.headers["set-cookie"].lower().replace("samesite", "")
    assert client.post("/api/v1/probe", headers={"Origin": preview}).status_code == 200
    for field in CREDENTIALS:
        config["settings"] = Settings(owner_secret=OWNER_SECRET, owner_origin=preview, owner_allow_insecure_preview=True,
            **{field: "present"})
        assert client.get("/api/v1/owner/session").json()["configured"] is False, field
        refused = client.post("/api/v1/probe", headers={"Origin": preview})
        assert refused.status_code == 503 and refused.json()["detail"] == {"code": "OWNER_AUTH_NOT_CONFIGURED"}, field


def test_owner_settings_default_off_and_read_from_fbgm_env(monkeypatch):
    defaults = Settings()
    assert defaults.owner_secret == "" and defaults.owner_origin == "" and defaults.owner_allow_insecure_preview is False
    assert defaults.synthetic_providers is False and defaults.synthetic_scenario == "ok"
    monkeypatch.setenv("FBGM_OWNER_SECRET", OWNER_SECRET)
    monkeypatch.setenv("FBGM_OWNER_ORIGIN", OWNER_ORIGIN)
    monkeypatch.setenv("FBGM_OWNER_ALLOW_INSECURE_PREVIEW", "true")
    monkeypatch.setenv("FBGM_SYNTHETIC_PROVIDERS", "1")
    monkeypatch.setenv("FBGM_SYNTHETIC_SCENARIO", "nba_504")
    loaded = Settings()
    assert loaded.owner_secret == OWNER_SECRET and loaded.owner_origin == OWNER_ORIGIN
    assert loaded.owner_allow_insecure_preview is True and loaded.synthetic_providers is True
    assert loaded.synthetic_scenario == "nba_504"
    assert OWNER_SECRET not in repr(loaded), "the secret is never in the settings repr"


# ---- every protected write route on the real application (no database is reached) ---------------------------------
@pytest.fixture
def main_client(monkeypatch):
    from app.main import app
    from app.features.waivers.refresh import refresh_coordinator
    config = {"settings": Settings(**OWNER_FIELDS)}
    calls: list[str] = []

    async def no_session():
        calls.append("session")
        raise AssertionError("auth must reject before any database session is opened")
        yield  # pragma: no cover

    def forbidden(*args, **kwargs):
        calls.append("provider")
        raise AssertionError("no provider may be called")
    monkeypatch.setattr(refresh_coordinator, "start_detailed", forbidden)
    monkeypatch.setattr(refresh_coordinator, "start", forbidden)
    app.dependency_overrides[get_settings] = lambda: config["settings"]
    app.dependency_overrides[get_session] = no_session
    try:
        client = TestClient(app)  # no context manager: the lifespan (schema init, workers) never runs
        yield client, config, calls
    finally:
        app.dependency_overrides.pop(get_settings, None)
        app.dependency_overrides.pop(get_session, None)


@pytest.mark.parametrize("path, payload", PROTECTED)
def test_all_five_protected_routes_reject_without_owner(main_client, path, payload):
    client, config, calls = main_client
    kwargs = {"json": payload} if payload is not None else {}
    missing = client.post(path, headers={"Origin": OWNER_ORIGIN}, **kwargs)
    assert missing.status_code == 401 and missing.json()["detail"] == {"code": "OWNER_AUTH_REQUIRED"}, path
    client.cookies.set(OWNER_COOKIE, owner_cookie_value())
    cross = client.post(path, headers={"Origin": "https://evil.example"}, **kwargs)
    assert cross.status_code == 403 and cross.json()["detail"] == {"code": "OWNER_ORIGIN_REJECTED"}, path
    no_origin = client.post(path, **kwargs)
    assert no_origin.status_code == 403, path
    config["settings"] = Settings()
    unconfigured = client.post(path, headers={"Origin": OWNER_ORIGIN}, **kwargs)
    assert unconfigured.status_code == 503 and unconfigured.json()["detail"] == {"code": "OWNER_AUTH_NOT_CONFIGURED"}
    assert calls == [], "rejected before any session or provider call"


def test_auth_is_evaluated_before_body_schema_validation(main_client):
    client, config, calls = main_client
    invalid = client.post("/api/v1/matchup/refresh", json={"scope": "ALL", "confirm": False},
        headers={"Origin": OWNER_ORIGIN})
    assert invalid.status_code == 401, "an unauthenticated caller learns nothing about the body schema"
    bad_query = client.post("/api/v1/nba/import", params={"season": "bad"}, headers={"Origin": OWNER_ORIGIN})
    assert bad_query.status_code == 401
    assert calls == []


def flat_routes(routes, inherited=()):
    """Yield (route, inherited include-level dependencies); FastAPI 0.165 wraps included routers lazily."""
    for route in routes:
        original = getattr(route, "original_router", None)
        if original is not None:
            context = getattr(route, "include_context", None)
            extra = tuple(getattr(context, "dependencies", None) or ())
            yield from flat_routes(original.routes, inherited + extra)
        elif hasattr(route, "routes") and not hasattr(route, "methods"):
            yield from flat_routes(route.routes, inherited)
        else:
            yield route, inherited


def route_dependency_names(route, inherited=()) -> set[str]:
    deps = list(inherited) + list(getattr(route, "dependencies", None) or [])
    return {getattr(dep.dependency, "__name__", "") for dep in deps}


def test_draft_observer_routes_are_not_owner_protected():
    from app.main import app
    draft = [(route, inh) for route, inh in flat_routes(app.routes)
        if getattr(route, "path", "").startswith("/api/v2/draft")]
    assert draft
    for route, inh in draft:
        names = route_dependency_names(route, inh)
        assert "require_owner" not in names, route.path
        # Personal-use access: only the draft Yahoo sync (it fetches Yahoo draft results) carries the access guard.
        if route.path != "/api/v2/draft/sessions/{session_id}/sync" or "POST" not in route.methods:
            assert "require_access" not in names, route.path


def test_exactly_the_five_write_routes_carry_require_owner():
    """Personal-use access: the guard is require_access (OWNER_SESSION = exactly require_owner); the draft Yahoo sync
    joins the five provider-calling writes."""
    from app.main import app
    protected = {(method, route.path) for route, inh in flat_routes(app.routes)
        if "require_access" in route_dependency_names(route, inh) for method in (getattr(route, "methods", None) or ())}
    assert protected == {("POST", path) for path, _ in PROTECTED} | {("POST", "/api/v2/draft/sessions/{session_id}/sync")}
    assert not any("require_owner" in route_dependency_names(route, inh) for route, inh in flat_routes(app.routes))


# ---- backup gate hardening (F, G, H) ------------------------------------------------------------------------------
DUMP = "fbgm-20261229T120000Z.dump"
DUMP_BYTES = b"PGDMP" + bytes(range(256)) * 8


def write_backup(tmp_path, data=DUMP_BYTES, dump_mode=0o600, **overrides):
    now = datetime.now(timezone.utc)
    dump_path = tmp_path / DUMP
    if data is not None:
        dump_path.write_bytes(data)
        os.chmod(dump_path, dump_mode)
    body = {"format": "custom", "sha256": hashlib.sha256(DUMP_BYTES).hexdigest(), "size_bytes": len(DUMP_BYTES),
        "created_at": (now - timedelta(hours=1)).isoformat(), "restore_validated": True,
        "restore_validated_at": (now - timedelta(minutes=50)).isoformat(), "database": "prod_db_secret_name",
        "table_inventory": {"leagues": 3}, "file_mode": "0600", "dump_file": DUMP,
        "pg_restore_list_ok": True, "pg_restore_list_entries": 12,
        "restore_validation": {"method": "disposable_container", "tables_compared": 1, "row_counts_match": True}}
    body.update(overrides)
    body = {key: value for key, value in body.items() if value is not ...}
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(body))
    os.chmod(manifest, 0o600)
    return manifest, dump_path


def readiness(manifest):
    return mr().backup_readiness(Settings(refresh_backup_manifest_path=str(manifest)), datetime.now(timezone.utc))


def test_h_backup_verification_passes_for_a_verified_dump(tmp_path):
    manifest, _ = write_backup(tmp_path)
    result = readiness(manifest)
    assert (result.state, result.code) == ("READY", None)
    assert DUMP not in result.model_dump_json() and str(tmp_path) not in result.model_dump_json()


def test_f_backup_dump_missing(tmp_path):
    manifest, _ = write_backup(tmp_path, data=None)
    assert (readiness(manifest).state, readiness(manifest).code) == ("NOT_READY", "BACKUP_DUMP_MISSING")


@pytest.mark.parametrize("mutate, code", [
    ("flip_byte", "BACKUP_CHECKSUM_MISMATCH"),
    ("truncate", "BACKUP_CHECKSUM_MISMATCH"),
    ("append", "BACKUP_CHECKSUM_MISMATCH"),
    ("plain_sql", "BACKUP_NOT_CUSTOM_FORMAT"),
    ("perm_0640", "BACKUP_DUMP_PERMISSIONS"),
    ("perm_0604", "BACKUP_DUMP_PERMISSIONS"),
    ("symlink", "BACKUP_DUMP_PERMISSIONS"),
    ("directory", "BACKUP_DUMP_MISSING"),
])
def test_g_backup_corrupted_or_unsafe_dump_fails_closed(tmp_path, mutate, code):
    manifest, dump = write_backup(tmp_path)
    if mutate == "flip_byte":
        data = bytearray(DUMP_BYTES)
        data[100] ^= 0xFF
        dump.write_bytes(bytes(data))
    elif mutate == "truncate":
        dump.write_bytes(DUMP_BYTES[:-10])
    elif mutate == "append":
        dump.write_bytes(DUMP_BYTES + b"x")
    elif mutate == "plain_sql":
        data = b"-- PostgreSQL database dump" + DUMP_BYTES[27:]
        dump.write_bytes(data)
        manifest.write_text(json.dumps({**json.loads(manifest.read_text()),
            "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}))
    elif mutate == "perm_0640":
        os.chmod(dump, 0o640)
    elif mutate == "perm_0604":
        os.chmod(dump, 0o604)
    elif mutate == "symlink":
        real = tmp_path / "real.dump"
        dump.rename(real)
        os.symlink(real, dump)
    elif mutate == "directory":
        dump.unlink()
        dump.mkdir()
    result = readiness(manifest)
    assert (result.state, result.code) == ("NOT_READY", code)
    text = result.model_dump_json()
    assert DUMP not in text and str(tmp_path) not in text


@pytest.mark.parametrize("overrides", [
    {"pg_restore_list_ok": ...}, {"pg_restore_list_ok": False}, {"pg_restore_list_ok": "true"},
    {"restore_validation": ...}, {"restore_validation": {"method": "disposable_container", "tables_compared": 1}},
    {"restore_validation": {"method": "disposable_container", "tables_compared": 0, "row_counts_match": True}},
    {"restore_validation": {"method": "same_database", "tables_compared": 1, "row_counts_match": True}},
    {"restore_validation": {"method": "disposable_container", "tables_compared": 1, "row_counts_match": False}},
])
def test_g_restore_unverified_manifest_fails_closed(tmp_path, overrides):
    manifest, _ = write_backup(tmp_path, **overrides)
    assert (readiness(manifest).state, readiness(manifest).code) == ("NOT_READY", "BACKUP_RESTORE_UNVERIFIED")


def test_backup_hash_is_cached_by_stat_and_recomputed_on_any_change(tmp_path, monkeypatch):
    manifest, dump = write_backup(tmp_path)
    module = mr()
    module._HASH_CACHE.clear()
    hashed = []
    original = module._sha256_file
    monkeypatch.setattr(module, "_sha256_file", lambda fd: hashed.append(1) or original(fd))
    for _ in range(5):
        assert readiness(manifest).state == "READY"
    assert len(hashed) == 1, "GET polling must not rehash an unchanged dump"
    data = bytearray(DUMP_BYTES)
    data[200] ^= 0x01
    dump.write_bytes(bytes(data))  # same size, new content
    os.utime(dump, ns=(time.time_ns() + 5_000_000_000, time.time_ns() + 5_000_000_000))
    assert readiness(manifest).code == "BACKUP_CHECKSUM_MISMATCH"
    assert len(hashed) == 2


def test_backup_gate_order_keeps_existing_codes_before_dump_checks(tmp_path):
    manifest, _ = write_backup(tmp_path, data=None, restore_validated=False)
    assert readiness(manifest).code == "RESTORE_NOT_VALIDATED"
    old = datetime.now(timezone.utc) - timedelta(hours=30)
    manifest, _ = write_backup(tmp_path, data=None, created_at=old.isoformat(),
        restore_validated_at=(old + timedelta(minutes=5)).isoformat())
    assert readiness(manifest).code == "BACKUP_TOO_OLD"


# ---- provider error mapping (R, S, T, U) --------------------------------------------------------------------------
def chained(outer: BaseException, cause: BaseException) -> BaseException:
    outer.__cause__ = cause
    return outer


def yahoo_http(status: int) -> BaseException:
    from app.services.yahoo.client import YahooRejectedError
    if status in (429,) or status >= 500:
        return chained(HTTPException(502, "Yahoo Fantasy API is temporarily unavailable"), YahooTransientError(status))
    return chained(HTTPException(502, "Yahoo Fantasy API rejected the league request"), YahooRejectedError(status))


@pytest.mark.parametrize("error, default, code", [
    (HTTPException(401, "Yahoo rejected the access token; reconnect the account"), "YAHOO_REQUEST_FAILED", "YAHOO_AUTH_REQUIRED"),
    ("yahoo403", "YAHOO_REQUEST_FAILED", "PROVIDER_AUTH_FAILED"),
    ("yahoo429", "YAHOO_REQUEST_FAILED", "PROVIDER_RATE_LIMITED"),
    ("yahoo500", "YAHOO_REQUEST_FAILED", "PROVIDER_ERROR"),
    ("yahoo502", "YAHOO_REQUEST_FAILED", "PROVIDER_UNAVAILABLE"),
    ("yahoo503", "YAHOO_REQUEST_FAILED", "PROVIDER_UNAVAILABLE"),
    ("yahoo504", "YAHOO_REQUEST_FAILED", "PROVIDER_TIMEOUT"),
    ("yahoo_timeout", "YAHOO_REQUEST_FAILED", "PROVIDER_TIMEOUT"),
    (HTTPException(502, "Yahoo Fantasy API returned invalid JSON"), "YAHOO_REQUEST_FAILED", "PROVIDER_MALFORMED"),
    (HTTPException(502, "Yahoo did not return an active NBA game"), "YAHOO_REQUEST_FAILED", "PROVIDER_MALFORMED"),
    (HTTPException(502, "Yahoo returned a malformed roster response"), "YAHOO_REQUEST_FAILED", "PROVIDER_MALFORMED"),
    (HTTPException(502, "Yahoo Fantasy API rejected the league request"), "YAHOO_REQUEST_FAILED", "YAHOO_REQUEST_FAILED"),
    (HTTPException(502, "Yahoo league data could not be persisted"), "YAHOO_REQUEST_FAILED", "PERSISTENCE_FAILED"),
    ("nba504", "NBA_SOURCE_FAILED", "PROVIDER_TIMEOUT"),
    ("nba_timeout", "NBA_SOURCE_FAILED", "PROVIDER_TIMEOUT"),
    ("nba429", "NBA_SOURCE_FAILED", "PROVIDER_RATE_LIMITED"),
    ("nba_json", "NBA_SOURCE_FAILED", "PROVIDER_MALFORMED"),
    (NbaDataSourceError("NBA team data fetch failed"), "NBA_SOURCE_FAILED", "NBA_SOURCE_FAILED"),
    (HTTPException(502, "nba_api returned duplicate season rows for one player"), "NBA_SOURCE_FAILED", "NBA_DATA_INVALID"),
])
def test_provider_errors_map_to_distinct_structured_codes(error, default, code):
    import requests
    from app.features.waivers.refresh import safe_failure
    build = {
        "yahoo403": lambda: yahoo_http(403), "yahoo429": lambda: yahoo_http(429), "yahoo500": lambda: yahoo_http(500),
        "yahoo502": lambda: yahoo_http(502), "yahoo503": lambda: yahoo_http(503), "yahoo504": lambda: yahoo_http(504),
        "yahoo_timeout": lambda: chained(HTTPException(502, "Yahoo Fantasy API is temporarily unavailable"),
            httpx.ReadTimeout("timed out")),
        "nba504": lambda: chained(NbaDataSourceError("NBA team data fetch failed"),
            requests.HTTPError(response=type("R", (), {"status_code": 504})())),
        "nba_timeout": lambda: chained(NbaDataSourceError("NBA team data fetch failed"), requests.ReadTimeout("slow")),
        "nba429": lambda: chained(NbaDataSourceError("NBA team data fetch failed"),
            requests.HTTPError(response=type("R", (), {"status_code": 429})())),
        "nba_json": lambda: chained(NbaDataSourceError("NBA player data fetch failed"),
            json.JSONDecodeError("Expecting value", "<html>", 0)),
    }
    error = build[error]() if isinstance(error, str) else error
    got, message = safe_failure(error, default)
    assert got == code
    assert "secret" not in message.lower() and message.endswith(".")
    if code.startswith("PROVIDER_"):
        assert "kept" in message, "the previous snapshot is preserved and said so"


def test_yahoo_client_403_keeps_its_status_502_contract_but_records_the_provider_status():
    from app.services.yahoo.client import YahooRejectedError

    async def go():
        client = YahooFantasyClient(transport=httpx.MockTransport(lambda request: httpx.Response(403)), max_attempts=1)
        with pytest.raises(HTTPException) as caught:
            await client.get_json("league/x/settings", "token")
        return caught.value
    error = asyncio.run(go())
    assert error.status_code == 502 and error.detail == "Yahoo Fantasy API rejected the league request"
    assert isinstance(error.__cause__, YahooRejectedError) and error.__cause__.status_code == 403


# ---- AF: no Yahoo write capability ---------------------------------------------------------------------------------
def test_af_yahoo_clients_expose_only_read_methods():
    public = {name for name, _ in inspect.getmembers(YahooFantasyClient, inspect.isfunction) if not name.startswith("_")}
    assert public == {"get_json"}
    sp = synthetic()
    public = {name for name, _ in inspect.getmembers(sp.SyntheticYahooClient, inspect.isfunction) if not name.startswith("_")}
    assert public == {"get_json"}
    source = inspect.getsource(sp)
    for verb in (".post(", ".put(", ".patch(", "import httpx", "import requests", "import urllib", "import socket",
            "from httpx", "from requests", "from urllib", "from socket", "YahooFantasyClient(", "NbaApiClient("):
        assert verb not in source, verb


# ---- synthetic providers: startup gate ------------------------------------------------------------------------------
def fresh_coordinator():
    from app.features.waivers.refresh import RefreshCoordinator
    return RefreshCoordinator()


@pytest.mark.parametrize("field", CREDENTIALS)
def test_synthetic_startup_refuses_when_any_credential_is_present(field):
    coordinator = fresh_coordinator()
    original = coordinator.yahoo_client_factory, coordinator.nba_source_factory
    settings = Settings(synthetic_providers=True, **{field: "x"})
    with pytest.raises(RuntimeError) as caught:
        synthetic().install_synthetic_providers(settings, coordinator)
    assert field.upper() in str(caught.value) or field in str(caught.value)
    assert (coordinator.yahoo_client_factory, coordinator.nba_source_factory) == original
    assert coordinator.access_token_provider is None


def test_synthetic_startup_refuses_unknown_scenario_and_is_off_by_default():
    coordinator = fresh_coordinator()
    original = coordinator.yahoo_client_factory, coordinator.nba_source_factory
    assert synthetic().install_synthetic_providers(Settings(), coordinator) is False
    assert (coordinator.yahoo_client_factory, coordinator.nba_source_factory) == original
    with pytest.raises(RuntimeError):
        synthetic().install_synthetic_providers(Settings(synthetic_providers=True, synthetic_scenario="live"), coordinator)
    assert synthetic().install_synthetic_providers(Settings(synthetic_providers=True), coordinator) is True
    assert isinstance(coordinator.yahoo_client_factory(), synthetic().SyntheticYahooClient)
    assert isinstance(coordinator.nba_source_factory(), synthetic().SyntheticNbaSource)
    assert coordinator.access_token_provider is not None


def test_main_lifespan_installs_the_synthetic_hook_before_anything_else():
    import app.main as main
    source = inspect.getsource(main.lifespan)
    # Fix Round 1 (B3): activation = settings checks + stored-credential DB check + install, before the schema init.
    assert "activate_synthetic_providers" in source
    assert source.index("activate_synthetic_providers") < source.index("initialize_schema")


def test_manual_provider_imports_are_refused_while_synthetic_providers_are_active(main_client):
    from app.main import app
    client, config, calls = main_client
    authorize_owner(client)
    app.state.synthetic_providers_active = True
    try:
        for path in ("/api/v1/nba/import", "/api/v1/leagues/import", "/api/v1/players/import"):
            response = client.post(path)
            assert response.status_code == 503 and response.json()["detail"] == {"code": "SYNTHETIC_PROVIDERS_ACTIVE"}, path
    finally:
        app.state.synthetic_providers_active = False
    assert calls == []


# ---- synthetic providers: DB-backed scenarios ----------------------------------------------------------------------
if TEST_DATABASE_URL:
    from test_waiver_refresh import FixtureNba, FixtureYahoo, harness, roster_rows, stages  # noqa: F401


def no_network(monkeypatch):
    import requests

    def refuse(*args, **kwargs):
        raise AssertionError("synthetic providers must never touch the network")
    monkeypatch.setattr(httpx.AsyncClient, "send", refuse)
    monkeypatch.setattr(requests.Session, "request", refuse)


def slots(sessions, world):
    rows = asyncio.run(roster_rows(sessions, world.league_key))
    return sorted((team, player, slot) for team, player, slot, _ in rows)


def run_job(coordinator, scope):
    async def go():
        await coordinator.start(scope=scope)
        await coordinator.wait()
        return coordinator.snapshot()
    return asyncio.run(go())


def seeded(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence), FixtureNba(world, sequence))
    first = run_job(coordinator, "YAHOO_THEN_NBA")
    assert first.state == "SUCCEEDED", first.message
    return coordinator


def install(coordinator, scenario, world):
    settings = Settings(database_url=TEST_DATABASE_URL, waiver_manager_team_key=world.manager,
        synthetic_providers=True, synthetic_scenario=scenario)
    assert synthetic().install_synthetic_providers(settings, coordinator) is True


@needs_db
def test_synthetic_ok_replays_the_persisted_snapshot_without_network_or_invented_players(harness, monkeypatch):
    world, sequence, make, engine, sessions = harness
    coordinator = seeded(harness)
    before = slots(sessions, world)
    no_network(monkeypatch)

    async def unused_token(self, session):
        raise AssertionError("synthetic mode never reads the stored Yahoo token")
    from app.services.yahoo.auth import YahooAuthService
    monkeypatch.setattr(YahooAuthService, "access_token", unused_token)
    install(coordinator, "ok", world)
    done = run_job(coordinator, "YAHOO_THEN_NBA")
    by = stages(done)
    assert done.state == "SUCCEEDED", [(s.stage, s.state, s.message) for s in done.stages]
    assert all(stage.state == "SUCCEEDED" for stage in done.stages)
    assert slots(sessions, world) == before, "the same persisted players, teams and slots; nothing invented"
    assert done.yahoo_requests > 0 and done.practice_league_requests_blocked == 0
    assert by["POST_REFRESH_VERIFICATION"].verification == "PASSED"


@needs_db
@pytest.mark.parametrize("scenario, scope, stage, code", [
    ("yahoo_429", "YAHOO_THEN_NBA", "LEAGUE_SETTINGS", "PROVIDER_RATE_LIMITED"),
    ("yahoo_malformed", "YAHOO_ONLY", "LEAGUE_SETTINGS", "PROVIDER_MALFORMED"),
    ("nba_504", "NBA_ONLY", "NBA_TEAMS_PLAYERS", "PROVIDER_TIMEOUT"),
])
def test_synthetic_failure_scenarios_are_structured_single_attempt_and_keep_the_snapshot(
        harness, monkeypatch, scenario, scope, stage, code):
    world, sequence, make, engine, sessions = harness
    coordinator = seeded(harness)
    before = asyncio.run(roster_rows(sessions, world.league_key))  # including imported_at: nothing rewritten
    no_network(monkeypatch)
    install(coordinator, scenario, world)
    done = run_job(coordinator, scope)
    by = stages(done)
    assert by[stage].state == "FAILED" and by[stage].error_code == code, by[stage]
    assert done.state in {"FAILED", "PARTIAL_FAILURE"} and not done.active
    if scenario == "yahoo_429":
        assert all(by[name].state == "SKIPPED" for name in ("NBA_TEAMS_PLAYERS", "NBA_SCHEDULE"))
        assert done.yahoo_requests == 1, "exactly one attempt; nothing retried automatically"
    assert asyncio.run(roster_rows(sessions, world.league_key)) == before, "previous snapshot preserved"
    assert coordinator.snapshot().job_id == done.job_id, "no automatic second job"


@needs_db
def test_synthetic_yahoo_refuses_unknown_and_transaction_paths(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = seeded(harness)
    install(coordinator, "ok", world)
    from app.features.waivers.refresh import GuardedYahooClient, PracticeLeagueRequestBlocked
    client = GuardedYahooClient(coordinator.yahoo_client_factory(), {world.practice_key})

    async def go():
        with pytest.raises(PracticeLeagueRequestBlocked):
            await client.get_json(f"league/{world.league_key}/transactions", "t")
        with pytest.raises(HTTPException):
            await client.inner.get_json("league/999.l.1/settings", "t")
        return await client.inner.get_json(f"users;use_login=1/games;game_keys={world.game_key}/leagues", "t")
    users = asyncio.run(go())
    text = json.dumps(users)
    assert world.league_key in text and world.practice_key not in text


@needs_db
def test_ac_get_matchup_refresh_never_constructs_a_provider(harness, monkeypatch, tmp_path):
    world, sequence, make, engine, sessions = harness
    from app.features.waivers.refresh import refresh_coordinator
    refresh_coordinator.reset()
    make(FixtureYahoo(world, sequence), FixtureNba(world, sequence), refresh_coordinator)
    built = []
    refresh_coordinator.yahoo_client_factory = lambda: built.append("yahoo")
    refresh_coordinator.nba_source_factory = lambda: built.append("nba")
    app = FastAPI()
    app.include_router(mr().router)

    async def session_override():
        async with sessions() as session:
            yield session
    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_settings] = lambda: Settings(database_url=TEST_DATABASE_URL,
        waiver_manager_team_key=world.manager, matchup_refresh_enabled=True, **OWNER_FIELDS)
    try:
        with TestClient(app) as client:
            for _ in range(3):
                data = client.get("/api/v1/matchup/refresh").json()
                assert data["controls"]["owner_configured"] is True and data["controls"]["owner_authorized"] is False
            authorize_owner(client)
            data = client.get("/api/v1/matchup/refresh").json()
            assert data["controls"]["owner_authorized"] is True
    finally:
        refresh_coordinator.reset()
    assert built == [] and sequence == []


# ---- A/B/E through the real matchup flow (reusing the V2.3.3.5 api fixture) ----------------------------------------
if TEST_DATABASE_URL:
    from test_v2335_refresh_scopes import api, body, wait_done  # noqa: F401,E402


@needs_db
def test_a_controls_disabled_and_post_rejected_without_owner(api):
    client, config, yahoo, nba, path, world, engine = api
    client.cookies.clear()
    controls = client.get("/api/v1/matchup/refresh").json()["controls"]
    assert controls["enabled"] is True and controls["backup"]["state"] == "READY"
    assert controls["owner_configured"] is True and controls["owner_authorized"] is False
    assert controls["available"] is False and controls["blocked_code"] == "OWNER_AUTH_REQUIRED"
    denied = client.post("/api/v1/matchup/refresh", json=body())
    assert denied.status_code == 401 and denied.json()["detail"] == {"code": "OWNER_AUTH_REQUIRED"}
    from app.features.waivers.refresh import refresh_coordinator
    assert refresh_coordinator.snapshot() is None and yahoo.paths == [] and nba.calls == []
    config["settings"] = config["settings"].model_copy(update={"owner_secret": ""})
    controls = client.get("/api/v1/matchup/refresh").json()["controls"]
    assert controls["owner_configured"] is False and controls["blocked_code"] == "OWNER_AUTH_REQUIRED"


@needs_db
def test_b_authorized_owner_starts_refresh_202_and_disabled_flag_still_wins(api):
    client, config, yahoo, nba, path, world, engine = api
    controls = client.get("/api/v1/matchup/refresh").json()["controls"]
    assert controls["owner_authorized"] is True and controls["available"] is True and controls["blocked_code"] is None
    started = client.post("/api/v1/matchup/refresh", json=body("YAHOO_ONLY", "owner-b-0001"))
    assert started.status_code == 202, started.text
    assert wait_done(client)["job"]["state"] == "SUCCEEDED"
    config["settings"] = config["settings"].model_copy(update={"matchup_refresh_enabled": False})
    assert client.get("/api/v1/matchup/refresh").json()["controls"]["blocked_code"] == "REFRESH_CONTROLS_DISABLED"


@needs_db
def test_e_csrf_valid_cookie_wrong_origin_starts_nothing(api):
    client, config, yahoo, nba, path, world, engine = api
    response = client.post("/api/v1/matchup/refresh", json=body(), headers={"Origin": "https://evil.example"})
    assert response.status_code == 403 and response.json()["detail"] == {"code": "OWNER_ORIGIN_REJECTED"}
    from app.features.waivers.refresh import refresh_coordinator
    assert refresh_coordinator.snapshot() is None and yahoo.paths == []


@needs_db
def test_412_for_missing_dump_never_exposes_paths(api, tmp_path):
    client, config, yahoo, nba, path, world, engine = api
    for candidate in path.parent.glob("*.dump"):
        candidate.unlink()
    response = client.post("/api/v1/matchup/refresh", json=body())
    assert response.status_code == 412 and response.json()["detail"] == {"code": "BACKUP_DUMP_MISSING"}
    assert str(path.parent) not in response.text and ".dump" not in response.text


# =====================================================================================================================
# Fix Round 1 (B1-B4)
# =====================================================================================================================
BACKUP_GATED = ["/api/v1/waivers/refresh", "/api/v1/nba/import", "/api/v1/leagues/import", "/api/v1/players/import"]


# ---- B1: the backup gate on the four additional provider-calling writes ---------------------------------------------
def test_b1_four_routes_carry_the_backup_gate_after_require_owner():
    from app.main import app
    seen = {}
    for route, inh in flat_routes(app.routes):
        if "POST" in (getattr(route, "methods", None) or ()) and route.path in BACKUP_GATED + ["/api/v1/matchup/refresh"]:
            seen[route.path] = [getattr(dep.dependency, "__name__", "") for dep in [*inh, *(route.dependencies or [])]]
    for path in BACKUP_GATED:
        names = seen[path]
        assert "require_backup_ready" in names, path
        assert names.index("require_access") < names.index("require_backup_ready"), f"{path}: access first"
    # The matchup POST keeps its own in-handler order (owner -> 422 -> enabled 403 -> backup 412).
    assert "require_backup_ready" not in seen["/api/v1/matchup/refresh"]


@pytest.mark.parametrize("path", BACKUP_GATED)
def test_b1_authorized_owner_without_a_backup_gets_412_before_any_work(main_client, path):
    client, config, calls = main_client
    authorize_owner(client)
    response = client.post(path)
    assert response.status_code == 412 and response.json()["detail"] == {"code": "BACKUP_NOT_CONFIGURED"}, response.text
    assert calls == [], "no session, lock or provider before the backup gate"


@pytest.mark.parametrize("path", BACKUP_GATED)
def test_b1_unverified_dump_is_412_with_the_same_code_and_never_a_path(main_client, path, tmp_path):
    client, config, calls = main_client
    manifest, dump = write_backup(tmp_path)
    dump.unlink()
    config["settings"] = Settings(**OWNER_FIELDS, refresh_backup_manifest_path=str(manifest))
    authorize_owner(client)
    response = client.post(path)
    assert response.status_code == 412 and response.json()["detail"] == {"code": "BACKUP_DUMP_MISSING"}
    assert str(tmp_path) not in response.text and ".dump" not in response.text and "manifest" not in response.text
    assert calls == []


@pytest.mark.parametrize("path", BACKUP_GATED)
def test_b1_unauthorized_is_still_rejected_before_the_backup_gate(main_client, path):
    client, config, calls = main_client
    response = client.post(path, headers={"Origin": OWNER_ORIGIN})
    assert response.status_code == 401 and response.json()["detail"] == {"code": "OWNER_AUTH_REQUIRED"}


@pytest.mark.parametrize("path", BACKUP_GATED)
def test_b1_ready_backup_passes_the_gate_and_matchup_flag_does_not_apply(main_client, path, tmp_path):
    client, config, calls = main_client
    config["settings"] = Settings(**OWNER_FIELDS, refresh_backup_manifest_path=write_ready_backup(tmp_path),
        matchup_refresh_enabled=False)
    authorize_owner(client)
    with pytest.raises(AssertionError):  # the fixture's session/provider sentinels: the request got past every gate
        client.post(path)
    assert calls, "a READY backup lets the request reach its handler; MATCHUP_REFRESH_ENABLED is matchup-only"


# ---- B2: wording --------------------------------------------------------------------------------------------------
KEPT = " Nothing was saved by this stage; its previous snapshot was kept. The refresh was not restarted automatically."


def test_b2_provider_failure_wording_does_not_claim_no_retry():
    from app.features.waivers import refresh
    assert refresh._KEPT == KEPT
    from app.features.waivers.refresh import safe_failure
    code, message = safe_failure(yahoo_http(429), "YAHOO_REQUEST_FAILED")
    assert code == "PROVIDER_RATE_LIMITED" and message.endswith(KEPT.strip())
    assert "retried" not in message


@needs_db
def test_b2_failed_job_message_is_the_stage_message_without_no_data_changed(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = make(FixtureYahoo(world, sequence, fail_on=f"league/{world.league_key}/settings"),
        FixtureNba(world, sequence))
    done = run_job(coordinator, "YAHOO_ONLY")
    by = stages(done)
    failed = by["LEAGUE_SETTINGS"]
    assert done.state == "FAILED" and failed.state == "FAILED"
    assert done.message == f"Refresh failed at {failed.label}: {failed.message}"
    assert "No data was changed" not in done.message


class RateLimitedRosterYahoo(FixtureYahoo):
    """League/settings/teams succeed; the first team roster answers 429 (a later Yahoo stage)."""

    async def get_json(self, path: str, access_token: str) -> dict:
        if path.startswith("team/") and path.endswith("/roster"):
            self.paths.append(path)
            from app.services.yahoo.client import YahooTransientError
            raise HTTPException(502, "Yahoo Fantasy API is temporarily unavailable") from YahooTransientError(429)
        return await super().get_json(path, access_token)


@needs_db
def test_b4_later_yahoo_stage_fails_after_settings_saved_is_partial_failure_with_accurate_wording(harness):
    world, sequence, make, engine, sessions = harness
    coordinator = seeded(harness)
    before = asyncio.run(roster_rows(sessions, world.league_key))
    make(RateLimitedRosterYahoo(world, sequence), FixtureNba(world, sequence), coordinator)
    done = run_job(coordinator, "YAHOO_ONLY")
    by = stages(done)
    assert by["LEAGUE_SETTINGS"].state == "SUCCEEDED"
    roster = by["LEAGUE_ROSTERS"]
    assert (roster.state, roster.error_code) == ("FAILED", "PROVIDER_RATE_LIMITED")
    assert roster.message.lower().count("kept") == 1, roster.message
    assert "retried" not in roster.message and "not restarted automatically" in roster.message
    assert done.state == "PARTIAL_FAILURE"
    assert "Successful sources were saved" in done.message and "No data was changed" not in done.message
    assert by["PLAYER_POOL"].state == "SKIPPED"
    assert asyncio.run(roster_rows(sessions, world.league_key)) == before, "the previous rosters were kept"


# ---- B4 Y/Z: recomputation after a second refresh -----------------------------------------------------------------
def board(sessions, monkeypatch, world) -> dict:
    from app.features.waivers.router import router as waivers_router
    monkeypatch.setattr(get_settings(), "waiver_manager_team_key", world.manager)
    app = FastAPI()
    app.include_router(waivers_router)

    async def session_override():
        async with sessions() as session:
            yield session
    app.dependency_overrides[get_session] = session_override
    with TestClient(app) as client:
        response = client.get("/api/v1/waivers")
        assert response.status_code == 200, response.text
        return response.json()


def with_adds_used(world, used: str):
    original = world.team_payload.__func__ if hasattr(world.team_payload, "__func__") else None

    def payload(team_key, name):
        rows = original(world, team_key, name)
        for fragment in rows[0]:
            if "roster_adds" in fragment:
                fragment["roster_adds"] = {**fragment["roster_adds"], "value": used}
        return rows
    world.team_payload = payload


@needs_db
def test_y_weekly_acquisitions_change_between_refreshes_and_the_board_shows_the_new_count(harness, monkeypatch):
    world, sequence, make, engine, sessions = harness
    coordinator = seeded(harness)
    first = board(sessions, monkeypatch, world)["acquisition_context"]
    assert (first["weekly_adds_used"], first["weekly_adds_remaining"]) == (2, 2)
    with_adds_used(world, "3")
    make(FixtureYahoo(world, sequence), FixtureNba(world, sequence), coordinator)
    done = run_job(coordinator, "YAHOO_ONLY")
    assert done.state == "SUCCEEDED", done.message
    second = board(sessions, monkeypatch, world)["acquisition_context"]
    assert (second["weekly_adds_used"], second["weekly_add_limit"], second["weekly_adds_remaining"]) == (3, 4, 1)


def move_slot(world, key: str, slot: str, injured: bool) -> None:
    fragments = world.players[key]["fragments"]
    positions = fragments[2]["display_position"].split(",")
    fragments[3] = {"eligible_positions": [{"position": p} for p in [*positions, "Util", *(["IL"] if injured else [])]]}
    world.players[key]["fragments"] = [f for f in fragments if "status" not in f] + ([{"status": "O"}] if injured else [])
    world.rosters[world.manager] = [(k, slot if k == key else s) for k, s in world.rosters[world.manager]]


@needs_db
def test_z_player_moves_into_and_out_of_il_between_refreshes_and_the_capacity_view_follows(harness, monkeypatch):
    world, sequence, make, engine, sessions = harness
    coordinator = seeded(harness)

    def capacity():
        cap = board(sessions, monkeypatch, world)["roster_capacity"]
        return (cap["occupied_roster_spots"], cap["open_roster_spots"], cap["occupied_injury_slots"], cap["open_injury_slots"])

    def slot_of(key):
        rows = asyncio.run(roster_rows(sessions, world.league_key))
        return next(row.roster_position for row in rows if row.yahoo_player_id == world.yahoo_id(key))

    assert capacity() == (13, 0, 2, 1)
    move_slot(world, "mgr10", "IL", injured=True)  # a bench center gets hurt and is moved into the open IL slot
    make(FixtureYahoo(world, sequence), FixtureNba(world, sequence), coordinator)
    assert run_job(coordinator, "YAHOO_ONLY").state == "SUCCEEDED"
    assert slot_of("mgr10") == "IL"
    assert capacity() == (12, 1, 3, 0)
    move_slot(world, "mgr10", "BN", injured=False)  # ... and back out of IL
    make(FixtureYahoo(world, sequence), FixtureNba(world, sequence), coordinator)
    assert run_job(coordinator, "YAHOO_ONLY").state == "SUCCEEDED"
    assert slot_of("mgr10") == "BN"
    assert capacity() == (13, 0, 2, 1)


# ---- B3: synthetic mode guard and marker --------------------------------------------------------------------------
class _FakeEngine:
    pass


def test_b3_activation_refuses_when_the_database_stores_yahoo_credentials(monkeypatch):
    sp = synthetic()
    coordinator = fresh_coordinator()
    original = coordinator.yahoo_client_factory, coordinator.nba_source_factory

    async def one(engine):
        return 1
    monkeypatch.setattr(sp, "stored_yahoo_credentials", one)
    with pytest.raises(RuntimeError) as caught:
        asyncio.run(sp.activate_synthetic_providers(Settings(synthetic_providers=True), coordinator, _FakeEngine()))
    assert "yahoo_credentials" in str(caught.value)
    assert (coordinator.yahoo_client_factory, coordinator.nba_source_factory) == original
    assert coordinator.access_token_provider is None

    async def zero(engine):
        return 0
    monkeypatch.setattr(sp, "stored_yahoo_credentials", zero)
    assert asyncio.run(sp.activate_synthetic_providers(Settings(synthetic_providers=True), coordinator, _FakeEngine()))
    assert isinstance(coordinator.yahoo_client_factory(), sp.SyntheticYahooClient)


def test_b3_activation_is_a_noop_when_disabled_and_checks_settings_before_the_database(monkeypatch):
    sp = synthetic()
    touched = []

    async def spy(engine):
        touched.append(1)
        return 0
    monkeypatch.setattr(sp, "stored_yahoo_credentials", spy)
    assert asyncio.run(sp.activate_synthetic_providers(Settings(), fresh_coordinator(), _FakeEngine())) is False
    with pytest.raises(RuntimeError):
        asyncio.run(sp.activate_synthetic_providers(Settings(synthetic_providers=True, yahoo_client_id="x"),
            fresh_coordinator(), _FakeEngine()))
    assert touched == []


@needs_db
def test_b3_stored_credentials_count_reads_the_real_table(harness):
    world, sequence, make, engine, sessions = harness
    from sqlalchemy import text
    from app.features.yahoo.models import YahooCredential
    sp = synthetic()

    async def go():
        async with sessions() as session:
            existing = await session.get(YahooCredential, 1)
        inserted = False
        if existing is None:
            async with sessions() as session, session.begin():
                session.add(YahooCredential(id=1, access_token_encrypted="test-only-ciphertext",
                    expires_at=datetime.now(timezone.utc)))
            inserted = True
        try:
            count = await sp.stored_yahoo_credentials(engine)
            coordinator = fresh_coordinator()
            with pytest.raises(RuntimeError):
                await sp.activate_synthetic_providers(Settings(synthetic_providers=True), coordinator, engine)
            assert coordinator.access_token_provider is None
            return count
        finally:
            if inserted:
                async with engine.begin() as connection:
                    await connection.execute(text("DELETE FROM yahoo_credentials WHERE id = 1"))
            await engine.dispose()
    assert asyncio.run(go()) >= 1


def test_b3_controls_report_synthetic_providers():
    module = mr()
    now = datetime.now(timezone.utc)
    assert module.controls(Settings(), now).synthetic_providers is False
    assert module.controls(Settings(), now, synthetic_providers=True).synthetic_providers is True


@needs_db
def test_b3_get_matchup_refresh_exposes_controls_synthetic_providers(harness):
    world, sequence, make, engine, sessions = harness
    from app.features.waivers.refresh import refresh_coordinator
    refresh_coordinator.reset()
    make(FixtureYahoo(world, sequence), FixtureNba(world, sequence), refresh_coordinator)
    app = FastAPI()
    app.include_router(mr().router)

    async def session_override():
        async with sessions() as session:
            yield session
    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_settings] = lambda: Settings(database_url=TEST_DATABASE_URL,
        waiver_manager_team_key=world.manager, **OWNER_FIELDS)
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/matchup/refresh").json()["controls"]["synthetic_providers"] is False
            app.state.synthetic_providers_active = True
            assert client.get("/api/v1/matchup/refresh").json()["controls"]["synthetic_providers"] is True
    finally:
        refresh_coordinator.reset()
    assert sequence == []
