"""V2.3.3.5A personal-use access (PERSONAL_PRIVATE): no login, no cookie; provider-calling writes are accepted only
from an allowed private client, derived from the socket peer (and, behind trusted proxies, a fixed number of
X-Forwarded-For hops). OWNER_SESSION stays byte-for-byte compatible. In-process apps only: no database, provider,
preview or production container is contacted.
"""
import ipaddress
import logging
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.core.config import Settings, get_settings
from app.core.database import get_session
from owner_support import OWNER_COOKIE, OWNER_FIELDS, OWNER_ORIGIN, owner_cookie_value, write_ready_backup

ORIGIN = "https://gm.tailnet.test"
ALLOWED = "100.101.1.2"
PROXY = "172.18.0.3"
PRIVATE = {"access_mode": "PERSONAL_PRIVATE", "private_client_cidrs": "100.101.0.0/16,192.168.1.0/24",
    "owner_origin": ORIGIN}
BEHIND_PROXY = {**PRIVATE, "trusted_proxy_cidrs": f"{PROXY}/32", "trusted_proxy_hops": "1"}  # exact host (V2.3.3.5C)
DRAFT_SYNC = "/api/v2/draft/sessions/{session_id}/sync"
GUARDED = [
    ("/api/v1/matchup/refresh", {"scope": "YAHOO_ONLY", "client_request_id": "private-req-01", "confirm": True}),
    ("/api/v1/waivers/refresh", None),
    ("/api/v1/nba/import", None),
    ("/api/v1/leagues/import", None),
    ("/api/v1/players/import", None),
    ("/api/v2/draft/sessions/draft-session-1/sync", None),
]
BACKUP_GATED = ["/api/v1/waivers/refresh", "/api/v1/nba/import", "/api/v1/leagues/import", "/api/v1/players/import"]


def access():
    from app.core import owner_auth
    return owner_auth


def nets(raw):
    return access().parse_private_networks(raw)


# ---- settings + CIDR validation -------------------------------------------------------------------------------------
@pytest.mark.parametrize("raw", ["100.101.0.0/16", "100.101.1.2/32", "100.101.1.2", "192.168.1.0/24", "10.20.0.0/16",
    "172.20.0.0/16", "127.0.0.1/32", "::1/128", "fd7a:115c:a1e0::/48", "100.101.0.0/16, 192.168.1.0/24"])
def test_private_cidrs_inside_private_ranges_are_accepted(raw):
    parsed = nets(raw)
    assert parsed and all(isinstance(net, (ipaddress.IPv4Network, ipaddress.IPv6Network)) for net in parsed)


@pytest.mark.parametrize("raw", ["", " ", "0.0.0.0/0", "::/0", "8.8.8.0/24", "1.1.1.1/32", "10.0.0.0/8",
    "172.16.0.0/12", "192.168.0.0/15", "100.64.0.0/10", "100.63.0.0/16", "fc00::/7", "fd00::/40", "2001:db8::/48",
    "not-a-network", "10.0.0.1/16", "100.101.0.0/16,8.8.8.8/32", "100.101.0.0/16,", "100.101.0.0/16,,10.1.0.0/16"])
def test_public_broad_or_malformed_cidrs_fail_closed(raw):
    assert nets(raw) is None, raw


def mode_configured(**fields):
    settings = Settings(**fields)
    return access().access_mode(settings), access().access_configured(settings)


def test_unset_mode_is_owner_session_and_explicit_owner_session_is_identical():
    assert mode_configured() == ("OWNER_SESSION", False)
    assert mode_configured(**OWNER_FIELDS) == ("OWNER_SESSION", True)
    assert mode_configured(access_mode="OWNER_SESSION", **OWNER_FIELDS) == ("OWNER_SESSION", True)


@pytest.mark.parametrize("value", ["ADMIN", "personal_private", "PUBLIC", "OWNER_SESSION,PERSONAL_PRIVATE", "none"])
def test_any_other_mode_value_is_invalid_and_not_configured(value):
    assert mode_configured(access_mode=value, **OWNER_FIELDS) == ("INVALID", False)


def test_private_mode_does_not_need_the_owner_secret():
    assert mode_configured(**PRIVATE) == ("PERSONAL_PRIVATE", True)
    assert mode_configured(**BEHIND_PROXY) == ("PERSONAL_PRIVATE", True)
    # The owner secret is required (and only meaningful) in OWNER_SESSION.
    assert mode_configured(owner_origin=OWNER_ORIGIN) == ("OWNER_SESSION", False)


@pytest.mark.parametrize("overrides", [
    {"private_client_cidrs": ""},
    {"private_client_cidrs": "0.0.0.0/0"},
    {"private_client_cidrs": "8.8.8.0/24"},
    {"private_client_cidrs": "10.0.0.0/8"},
    {"owner_origin": ""},
    {"owner_origin": "http://gm.tailnet.test"},  # http only under the insecure-preview rule
    {"owner_origin": f"{ORIGIN}/path"},
    {"trusted_proxy_hops": "1"},  # hops > 0 requires trusted proxies
    {"trusted_proxy_hops": "4"},
    {"trusted_proxy_hops": "-1"},
    {"trusted_proxy_hops": "one"},
    {"trusted_proxy_hops": "1", "trusted_proxy_cidrs": "0.0.0.0/0"},
    {"trusted_proxy_hops": "1", "trusted_proxy_cidrs": "52.0.0.0/16"},
])
def test_private_mode_with_any_invalid_setting_is_not_configured(overrides):
    assert mode_configured(**{**PRIVATE, **overrides}) == ("PERSONAL_PRIVATE", False)


def test_insecure_preview_http_origin_is_allowed_only_without_credentials():
    fields = {**PRIVATE, "owner_origin": "http://100.101.1.2:5173", "owner_allow_insecure_preview": True}
    assert mode_configured(**fields) == ("PERSONAL_PRIVATE", True)
    assert mode_configured(**fields, yahoo_client_id="configured") == ("PERSONAL_PRIVATE", False)


def test_owner_origin_is_an_exact_comma_list_and_a_single_value_is_unchanged():
    settings = Settings(**{**PRIVATE, "owner_origin": f"{ORIGIN},https://gm2.tailnet.test"})
    assert access().owner_origins(settings) == [ORIGIN, "https://gm2.tailnet.test"]
    assert access().owner_origins(Settings(**OWNER_FIELDS)) == [OWNER_ORIGIN]
    assert access().configured(Settings(**{**OWNER_FIELDS, "owner_origin": f"{OWNER_ORIGIN},https://x.test"}))
    assert not access().configured(Settings(**{**OWNER_FIELDS, "owner_origin": f"{OWNER_ORIGIN},not-an-origin"}))


def test_settings_load_from_fbgm_environment_variables(monkeypatch):
    monkeypatch.setenv("FBGM_ACCESS_MODE", "PERSONAL_PRIVATE")
    monkeypatch.setenv("FBGM_PRIVATE_CLIENT_CIDRS", "100.101.0.0/16")
    monkeypatch.setenv("FBGM_TRUSTED_PROXY_CIDRS", "172.18.0.3/32")
    monkeypatch.setenv("FBGM_TRUSTED_PROXY_HOPS", "1")
    monkeypatch.setenv("FBGM_OWNER_ORIGIN", ORIGIN)
    loaded = Settings()
    assert (loaded.access_mode, loaded.private_client_cidrs, loaded.trusted_proxy_cidrs, loaded.trusted_proxy_hops) == (
        "PERSONAL_PRIVATE", "100.101.0.0/16", "172.18.0.3/32", "1")
    assert access().access_configured(loaded)


# ---- pure client derivation -----------------------------------------------------------------------------------------
def derive(peer, xff, hops):
    return access().derive_client(peer, xff, hops, nets(f"{PROXY}/32,172.18.0.9/32") if hops else [])  # exact hosts


def test_hops_zero_uses_the_peer_and_ignores_any_forwarded_for():
    assert derive(ALLOWED, [], 0) == (ALLOWED, None)
    assert derive("8.8.8.8", [ALLOWED], 0) == ("8.8.8.8", None), "a client-supplied XFF never upgrades a peer"
    assert derive("testclient", [], 0) == (None, "PRIVATE_ACCESS_UNVERIFIED")
    assert derive(None, [], 0) == (None, "PRIVATE_ACCESS_UNVERIFIED")


def test_trusted_proxy_hop_takes_the_right_most_untrusted_entry():
    assert derive(PROXY, [ALLOWED], 1) == (ALLOWED, None)
    assert derive(PROXY, [" 10.9.9.9 , 8.8.8.8 "], 1) == ("8.8.8.8", None), "left-of-client entries are ignored"
    assert derive(PROXY, ["8.8.8.8", ALLOWED], 1) == (ALLOWED, None), "multiple headers are joined in order"
    assert derive(PROXY, [f"1.2.3.4, {ALLOWED}, 172.18.0.9"], 2) == (ALLOWED, None)


@pytest.mark.parametrize("peer, xff, hops", [
    ("8.8.8.8", [ALLOWED], 1),                    # peer is not a trusted proxy
    (ALLOWED, [ALLOWED], 1),                      # an allowed client directly is still not a trusted proxy
    (PROXY, [], 1),                               # no forwarded-for at all
    (PROXY, [ALLOWED], 2),                        # too few entries for the configured hops
    (PROXY, [f"unknown, {ALLOWED}"], 1),          # every entry must parse as an IP (even left of the client)
    (PROXY, [f"{ALLOWED}, "], 1),                 # empty entry
    (PROXY, [f"{ALLOWED}:443"], 1),               # ip:port is not an IP
    (PROXY, [f"{ALLOWED}, 8.8.8.8"], 2),          # untrusted intermediate hop
    ("testclient", [ALLOWED], 1),                 # non-IP peer
])
def test_forged_or_unverifiable_forwarding_is_unverified(peer, xff, hops):
    assert derive(peer, xff, hops) == (None, "PRIVATE_ACCESS_UNVERIFIED")


# ---- HTTP: the real application with session/provider sentinels ---------------------------------------------------
@pytest.fixture
def private_app(monkeypatch):
    from app.main import app
    from app.features.waivers.refresh import refresh_coordinator
    config = {"settings": Settings(**PRIVATE)}
    calls: list[str] = []

    async def no_session():
        calls.append("session")
        raise AssertionError("reached the database session: every access gate passed")
        yield  # pragma: no cover

    def forbidden(*args, **kwargs):
        calls.append("provider")
        raise AssertionError("no provider may be called")
    monkeypatch.setattr(refresh_coordinator, "start_detailed", forbidden)
    monkeypatch.setattr(refresh_coordinator, "start", forbidden)
    app.dependency_overrides[get_settings] = lambda: config["settings"]
    app.dependency_overrides[get_session] = no_session

    def client_for(ip, port=50000):
        return TestClient(app, client=(ip, port))  # no lifespan: schema init and workers never run
    try:
        yield client_for, config, calls
    finally:
        app.dependency_overrides.pop(get_settings, None)
        app.dependency_overrides.pop(get_session, None)


def post(client, path, payload, **kwargs):
    """(status, detail) or ("REACHED", None) when every gate passed and the request reached the session sentinel."""
    if payload is not None:
        kwargs["json"] = payload
    try:
        response = client.post(path, **kwargs)
    except AssertionError:
        return "REACHED", None
    return response.status_code, response.json().get("detail")


@pytest.mark.parametrize("path, payload", GUARDED)
def test_private_allowed_client_needs_no_login_or_cookie(private_app, path, payload, tmp_path):
    client_for, config, calls = private_app
    config["settings"] = Settings(**PRIVATE, refresh_backup_manifest_path=write_ready_backup(tmp_path),
        matchup_refresh_enabled=True)
    client = client_for(ALLOWED)
    assert not client.cookies
    assert post(client, path, payload, headers={"Origin": ORIGIN}) == ("REACHED", None), path
    assert calls


@pytest.mark.parametrize("path, payload", GUARDED)
def test_private_public_or_unlisted_client_is_denied_before_any_work(private_app, path, payload):
    client_for, config, calls = private_app
    for ip in ("8.8.8.8", "10.1.2.3", "192.168.2.9", "100.102.0.1"):
        assert post(client_for(ip), path, payload, headers={"Origin": ORIGIN}) == (
            403, {"code": "PRIVATE_ACCESS_DENIED"}), (path, ip)
    assert calls == []


@pytest.mark.parametrize("path, payload", GUARDED)
def test_private_forged_forwarded_for_is_ignored_or_unverified(private_app, path, payload):
    client_for, config, calls = private_app
    # hops 0: a public peer cannot borrow an allowed address through X-Forwarded-For.
    assert post(client_for("8.8.8.8"), path, payload, headers={"Origin": ORIGIN, "X-Forwarded-For": ALLOWED}) == (
        403, {"code": "PRIVATE_ACCESS_DENIED"})
    config["settings"] = Settings(**BEHIND_PROXY)
    # hops 1: the peer must be a trusted proxy, and the forged left-most entry is not the client.
    assert post(client_for("8.8.8.8"), path, payload, headers={"Origin": ORIGIN, "X-Forwarded-For": ALLOWED}) == (
        403, {"code": "PRIVATE_ACCESS_UNVERIFIED"})
    assert post(client_for(PROXY), path, payload, headers={"Origin": ORIGIN,
        "X-Forwarded-For": f"{ALLOWED}, 8.8.8.8"}) == (403, {"code": "PRIVATE_ACCESS_DENIED"})
    assert post(client_for(PROXY), path, payload, headers={"Origin": ORIGIN}) == (
        403, {"code": "PRIVATE_ACCESS_UNVERIFIED"})
    assert post(client_for(PROXY), path, payload, headers={"Origin": ORIGIN, "X-Forwarded-For": "garbage"}) == (
        403, {"code": "PRIVATE_ACCESS_UNVERIFIED"})
    assert calls == []


def test_private_trusted_proxy_forwarding_an_allowed_client_passes(private_app, tmp_path):
    client_for, config, calls = private_app
    config["settings"] = Settings(**BEHIND_PROXY, refresh_backup_manifest_path=write_ready_backup(tmp_path))
    assert post(client_for(PROXY), "/api/v1/waivers/refresh", None,
        headers={"Origin": ORIGIN, "X-Forwarded-For": f"8.8.8.8, {ALLOWED}"}) == ("REACHED", None)


@pytest.mark.parametrize("path, payload", GUARDED)
def test_private_mode_still_enforces_origin_and_sec_fetch_site(private_app, path, payload):
    client_for, config, calls = private_app
    client = client_for(ALLOWED)
    rejected = (403, {"code": "OWNER_ORIGIN_REJECTED"})
    assert post(client, path, payload) == rejected, "missing Origin"
    assert post(client, path, payload, headers={"Origin": "https://evil.example"}) == rejected
    assert post(client, path, payload, headers={"Origin": f"{ORIGIN}/"}) == rejected
    assert post(client, path, payload, headers={"Origin": ORIGIN, "Sec-Fetch-Site": "cross-site"}) == rejected
    assert post(client, path, payload, headers={"Origin": ORIGIN, "Sec-Fetch-Site": "same-site"}) == rejected
    # Origin is checked before the client address (a cross-site page learns nothing about the allow-list).
    assert post(client_for("8.8.8.8"), path, payload, headers={"Origin": "https://evil.example"}) == rejected
    assert calls == []


def test_private_mode_accepts_any_origin_in_the_exact_list(private_app, tmp_path):
    client_for, config, calls = private_app
    config["settings"] = Settings(**{**PRIVATE, "owner_origin": f"https://a.tailnet.test,{ORIGIN}"},
        refresh_backup_manifest_path=write_ready_backup(tmp_path))
    for origin in ("https://a.tailnet.test", ORIGIN):
        assert post(client_for(ALLOWED), "/api/v1/waivers/refresh", None, headers={"Origin": origin}) == (
            "REACHED", None)
    assert post(client_for(ALLOWED), "/api/v1/waivers/refresh", None, headers={"Origin": "https://b.tailnet.test"}) == (
        403, {"code": "OWNER_ORIGIN_REJECTED"})


@pytest.mark.parametrize("path, payload", GUARDED)
def test_private_unconfigured_fails_closed_with_503(private_app, path, payload):
    client_for, config, calls = private_app
    for overrides in ({"private_client_cidrs": ""}, {"private_client_cidrs": "0.0.0.0/0"},
            {"private_client_cidrs": "10.0.0.0/8"}, {"trusted_proxy_hops": "1"}):
        config["settings"] = Settings(**{**PRIVATE, **overrides})
        assert post(client_for(ALLOWED), path, payload, headers={"Origin": ORIGIN}) == (
            503, {"code": "PRIVATE_ACCESS_NOT_CONFIGURED"}), (path, overrides)
    assert calls == []


@pytest.mark.parametrize("path, payload", GUARDED)
def test_invalid_access_mode_fails_closed_with_503(private_app, path, payload):
    client_for, config, calls = private_app
    for value in ("ADMIN", "personal_private"):
        config["settings"] = Settings(**{**PRIVATE, **OWNER_FIELDS, "access_mode": value})
        client = client_for(ALLOWED)
        client.cookies.set(OWNER_COOKIE, owner_cookie_value())
        assert post(client, path, payload, headers={"Origin": OWNER_ORIGIN}) == (
            503, {"code": "ACCESS_MODE_INVALID"}), (path, value)
    assert calls == []


def test_private_mode_ignores_a_valid_owner_cookie(private_app):
    client_for, config, calls = private_app
    config["settings"] = Settings(**{**PRIVATE, **OWNER_FIELDS, "owner_origin": ORIGIN})
    client = client_for("8.8.8.8")
    client.cookies.set(OWNER_COOKIE, owner_cookie_value())
    assert post(client, "/api/v1/waivers/refresh", None, headers={"Origin": ORIGIN}) == (
        403, {"code": "PRIVATE_ACCESS_DENIED"})


@pytest.mark.parametrize("path", BACKUP_GATED)
def test_backup_412_is_still_enforced_after_private_access_passes(private_app, path):
    client_for, config, calls = private_app
    assert post(client_for(ALLOWED), path, None, headers={"Origin": ORIGIN}) == (
        412, {"code": "BACKUP_NOT_CONFIGURED"})
    assert calls == []


def test_private_matchup_post_keeps_its_in_handler_order(private_app, tmp_path):
    """After the access guard: 422 body -> 403 disabled -> 412 backup -> coordinator (sentinel). The session
    dependency itself is inert here (FastAPI resolves it before reporting 422; it does no work)."""
    from app.main import app
    client_for, config, calls = private_app

    async def inert_session():
        yield None
    app.dependency_overrides[get_session] = inert_session
    client = client_for(ALLOWED)
    headers = {"Origin": ORIGIN}
    path, body = GUARDED[0]
    assert post(client, path, {"scope": "ALL", "confirm": False}, headers=headers)[0] == 422
    assert post(client, path, body, headers=headers) == (403, {"code": "REFRESH_CONTROLS_DISABLED"})
    config["settings"] = Settings(**PRIVATE, matchup_refresh_enabled=True)
    assert post(client, path, body, headers=headers) == (412, {"code": "BACKUP_NOT_CONFIGURED"})
    assert calls == []
    config["settings"] = Settings(**PRIVATE, matchup_refresh_enabled=True,
        refresh_backup_manifest_path=write_ready_backup(tmp_path))
    assert post(client, path, body, headers=headers) == ("REACHED", None)
    assert calls == ["provider"], "the coordinator start is the first provider-facing call"
    # A denied client never gets past the guard, whatever the body.
    assert post(client_for("8.8.8.8"), path, {"scope": "ALL"}, headers=headers) == (
        403, {"code": "PRIVATE_ACCESS_DENIED"})


def test_private_rejections_log_only_the_decision_code(private_app, caplog):
    client_for, config, calls = private_app
    config["settings"] = Settings(**BEHIND_PROXY)
    marker = "10.250.250.250"
    with caplog.at_level(logging.DEBUG):
        post(client_for(PROXY), "/api/v1/waivers/refresh", None,
            headers={"Origin": ORIGIN, "X-Forwarded-For": f"{marker}, 8.8.8.8"})
        post(client_for("9.9.9.9"), "/api/v1/waivers/refresh", None,
            headers={"Origin": ORIGIN, "X-Forwarded-For": f"{marker}, {ALLOWED}"})
    assert "PRIVATE_ACCESS_DENIED" in caplog.text and "PRIVATE_ACCESS_UNVERIFIED" in caplog.text
    assert marker not in caplog.text and "8.8.8.8" not in caplog.text and "9.9.9.9" not in caplog.text


# ---- OWNER_SESSION is unchanged (and now also guards the draft Yahoo sync) ------------------------------------------
def test_owner_session_mode_guards_draft_sync_with_the_existing_codes(private_app):
    client_for, config, calls = private_app
    path = GUARDED[-1][0]
    for mode in ({}, {"access_mode": "OWNER_SESSION"}):
        config["settings"] = Settings(**OWNER_FIELDS, **mode)
        client = client_for("8.8.8.8")
        assert post(client, path, None, headers={"Origin": OWNER_ORIGIN}) == (401, {"code": "OWNER_AUTH_REQUIRED"})
        client.cookies.set(OWNER_COOKIE, owner_cookie_value())
        assert post(client, path, None, headers={"Origin": "https://evil.example"}) == (
            403, {"code": "OWNER_ORIGIN_REJECTED"})
        assert post(client, path, None, headers={"Origin": OWNER_ORIGIN}) == ("REACHED", None)
    config["settings"] = Settings()
    assert post(client_for(ALLOWED), path, None, headers={"Origin": OWNER_ORIGIN}) == (
        503, {"code": "OWNER_AUTH_NOT_CONFIGURED"})


# ---- read surfaces -------------------------------------------------------------------------------------------------
def test_owner_session_endpoints_in_private_mode(private_app):
    client_for, config, calls = private_app
    allowed = client_for(ALLOWED)
    state = allowed.get("/api/v1/owner/session").json()
    assert state == {"configured": True, "authorized": True, "insecure_preview": False,
        "access_mode": "PERSONAL_PRIVATE"}
    denied = client_for("8.8.8.8").get("/api/v1/owner/session").json()
    assert denied["authorized"] is False and denied["configured"] is True
    for method in ("post", "delete"):
        kwargs = {"json": {"secret": "x" * 50}} if method == "post" else {}
        response = getattr(allowed, method)("/api/v1/owner/session", headers={"Origin": ORIGIN}, **kwargs)
        assert response.status_code == 409 and response.json()["detail"] == {"code": "OWNER_SESSION_DISABLED"}
        assert "set-cookie" not in response.headers
    config["settings"] = Settings(**OWNER_FIELDS)
    assert client_for(ALLOWED).get("/api/v1/owner/session").json() == {"configured": True, "authorized": False,
        "insecure_preview": False, "access_mode": "OWNER_SESSION"}


def fake_request(peer, headers=()):
    raw = [(key.lower().encode(), value.encode()) for key, value in headers]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": raw,
        "client": (peer, 1234) if peer else None, "query_string": b"", "app": None})


def test_read_access_state_for_get_surfaces_needs_no_origin():
    settings = Settings(**PRIVATE)
    ok = access().access_state(settings, fake_request(ALLOWED))
    assert (ok.mode, ok.configured, ok.authorized, ok.code) == ("PERSONAL_PRIVATE", True, True, None)
    denied = access().access_state(settings, fake_request("8.8.8.8"))
    assert (denied.authorized, denied.code) == (False, "PRIVATE_ACCESS_DENIED")
    unverified = access().access_state(Settings(**BEHIND_PROXY), fake_request("8.8.8.8", [("X-Forwarded-For", ALLOWED)]))
    assert (unverified.authorized, unverified.code) == (False, "PRIVATE_ACCESS_UNVERIFIED")
    unconfigured = access().access_state(Settings(**{**PRIVATE, "private_client_cidrs": ""}), fake_request(ALLOWED))
    assert (unconfigured.configured, unconfigured.authorized, unconfigured.code) == (
        False, False, "PRIVATE_ACCESS_NOT_CONFIGURED")
    invalid = access().access_state(Settings(access_mode="ADMIN"), fake_request(ALLOWED))
    assert (invalid.mode, invalid.configured, invalid.code) == ("INVALID", False, "ACCESS_MODE_INVALID")
    owner = access().access_state(Settings(**OWNER_FIELDS), fake_request(ALLOWED))
    assert (owner.mode, owner.configured, owner.authorized, owner.code) == (
        "OWNER_SESSION", True, False, "OWNER_AUTH_REQUIRED")


def test_matchup_controls_report_access_mode_and_private_codes(tmp_path):
    from app.features.waivers.matchup_refresh import controls
    now = datetime.now(timezone.utc)
    manifest = write_ready_backup(tmp_path)
    settings = Settings(**PRIVATE, matchup_refresh_enabled=True, refresh_backup_manifest_path=manifest)
    ok = controls(settings, now, access=access().access_state(settings, fake_request(ALLOWED)))
    assert (ok.access_mode, ok.owner_configured, ok.owner_authorized, ok.available, ok.blocked_code) == (
        "PERSONAL_PRIVATE", True, True, True, None)
    denied = controls(settings, now, access=access().access_state(settings, fake_request("8.8.8.8")))
    assert (denied.owner_authorized, denied.available, denied.blocked_code) == (False, False, "PRIVATE_ACCESS_DENIED")
    bare = Settings(**{**PRIVATE, "private_client_cidrs": ""}, matchup_refresh_enabled=True,
        refresh_backup_manifest_path=manifest)
    unconfigured = controls(bare, now, access=access().access_state(bare, fake_request(ALLOWED)))
    assert (unconfigured.owner_configured, unconfigured.blocked_code) == (False, "PRIVATE_ACCESS_NOT_CONFIGURED")
    # Precedence is unchanged: disabled -> backup -> access.
    off = Settings(**PRIVATE)
    assert controls(off, now, access=access().access_state(off, fake_request("8.8.8.8"))).blocked_code == (
        "REFRESH_CONTROLS_DISABLED")
    # OWNER_SESSION keeps its fields and codes.
    owner = Settings(**OWNER_FIELDS, matchup_refresh_enabled=True, refresh_backup_manifest_path=manifest)
    legacy = controls(owner, now, owner_authorized=False)
    assert (legacy.access_mode, legacy.owner_configured, legacy.blocked_code) == (
        "OWNER_SESSION", True, "OWNER_AUTH_REQUIRED")
    assert controls(owner, now, owner_authorized=True).available is True


# ---- route inventory: every non-GET route is classified --------------------------------------------------------------
ACCESS_GUARDED = {("POST", path) for path, _ in GUARDED[:-1]} | {("POST", DRAFT_SYNC)}
OWNER_SESSION_ROUTE = {("POST", "/api/v1/owner/session"), ("DELETE", "/api/v1/owner/session")}
LOCAL_ONLY = {
    ("POST", "/api/v1/draft/metrics"), ("POST", "/api/v1/draft/utility"),
    ("POST", "/api/v2/draft/sessions"), ("POST", "/api/v2/draft/live-sessions"),
    ("PUT", "/api/v2/draft/sessions/{session_id}/order"),
    ("POST", "/api/v2/draft/mock-sessions"), ("DELETE", "/api/v2/draft/mock-sessions/{session_id}"),
    ("POST", "/api/v2/draft/mock-order-preview"),
    ("POST", "/api/v2/draft/mock-batches"),
    *{("POST", f"/api/v2/draft/mock-batches/{{batch_id}}/{action}")
        for action in ("run", "pause", "resume", "cancel", "retry-failed")},
    ("POST", "/api/v2/draft/sessions/{session_id}/sync/pause"),
    ("POST", "/api/v2/draft/sessions/{session_id}/sync/resume"),
    ("POST", "/api/v2/draft/sessions/{session_id}/mock-rehearsal"),
    ("POST", "/api/v2/draft/sessions/{session_id}/mock-action"),
    *{("POST", f"/api/v2/draft/sessions/{{session_id}}/mock/{action}") for action in ("pause", "resume", "reset")},
    ("POST", "/api/v2/draft/sessions/{session_id}/picks/{overall_pick}"),
    ("PUT", "/api/v2/draft/sessions/{session_id}/picks/{overall_pick}"),
    ("POST", "/api/v2/draft/sessions/{session_id}/picks/{overall_pick}/undo"),
    ("PUT", "/api/v2/draft/sessions/{session_id}/targets/{player_id}"),
    ("DELETE", "/api/v2/draft/sessions/{session_id}/targets/{player_id}"),
}
OBSERVER_PREFIXES = ("/api/v2/draft/browser-observer", "/api/v2/draft/observer-connection")


def non_get_routes():
    from app.main import app
    from test_v2335a_refresh_activation import flat_routes, route_dependency_names
    for route, inherited in flat_routes(app.routes):
        for method in sorted(getattr(route, "methods", None) or ()):
            if method not in {"GET", "HEAD", "OPTIONS"}:
                yield method, route.path, route_dependency_names(route, inherited)


def classify(method, path):
    key = (method, path)
    if key in ACCESS_GUARDED:
        return "ACCESS_GUARDED"
    if key in OWNER_SESSION_ROUTE:
        return "OWNER_SESSION_ROUTE"
    if key in LOCAL_ONLY:
        return "LOCAL_ONLY"
    if path.startswith(OBSERVER_PREFIXES):
        return "OBSERVER_AUTH"
    return None


def test_every_non_get_route_is_classified_and_guarded_accordingly():
    routes = list(non_get_routes())
    assert routes
    unclassified = [(method, path) for method, path, _ in routes if classify(method, path) is None]
    assert unclassified == [], f"classify every new non-GET route: {unclassified}"
    seen = {(method, path) for method, path, _ in routes}
    assert ACCESS_GUARDED <= seen and OWNER_SESSION_ROUTE <= seen and LOCAL_ONLY <= seen, "stale inventory"
    for method, path, deps in routes:
        kind = classify(method, path)
        if kind == "ACCESS_GUARDED":
            assert "require_access" in deps and "require_owner" not in deps, (method, path)
        else:
            assert "require_access" not in deps and "require_owner" not in deps, (method, path, kind)


def test_observer_routes_keep_their_own_guards():
    observer = [(method, path, deps) for method, path, deps in non_get_routes() if path.startswith(OBSERVER_PREFIXES)]
    assert observer
    guards = {"require_practice_enabled", "authorize_observer", "same_origin", "paired", "desktop_lock"}
    unguarded = {(method, path) for method, path, deps in observer if not deps & guards}
    # /observe authenticates through its authorize_observer parameter dependency (not a route-level dependency).
    assert unguarded == {("POST", "/api/v2/draft/browser-observer/observe")}


# ---- V2.3.3.5C: Docker bridge clients and exact trusted proxies -------------------------------------------------------
# Production chain: client -> Caddy 172.21.0.5 -> nginx 172.21.0.4 -> api; bridge gateway 172.21.0.1.
LAN_DESKTOP = "192.168.0.119"
PROD_PROXIES = "172.21.0.4/32,172.21.0.5/32"
PROD_LIKE = {"access_mode": "PERSONAL_PRIVATE", "private_client_cidrs": f"{LAN_DESKTOP}/32",
    "trusted_proxy_cidrs": PROD_PROXIES, "trusted_proxy_hops": "2", "owner_origin": ORIGIN}


@pytest.mark.parametrize("clients", ["172.21.0.1/32", "172.21.0.1", "172.21.0.0/16", "172.17.0.0/16",
    "172.16.0.0/16", "172.31.255.254/32", "172.22.0.4/32", f"{LAN_DESKTOP}/32,172.21.0.1/32", "172.16.0.0/32",
    "172.31.255.255/32", "::ffff:172.21.0.1/128", "::ffff:192.168.0.119/128"])
def test_docker_bridge_or_gateway_client_networks_fail_closed(clients):
    assert mode_configured(**{**PROD_LIKE, "private_client_cidrs": clients}) == ("PERSONAL_PRIVATE", False), clients


@pytest.mark.parametrize("clients", [f"{LAN_DESKTOP}/32", "192.168.0.0/24", "100.101.0.0/16", "10.20.0.0/16",
    "fd7a:115c:a1e0::/48", f"{LAN_DESKTOP}/32,100.101.1.2/32"])
def test_lan_and_tailnet_client_networks_remain_valid(clients):
    assert mode_configured(**{**PROD_LIKE, "private_client_cidrs": clients}) == ("PERSONAL_PRIVATE", True), clients


@pytest.mark.parametrize("proxies", ["172.21.0.0/16", "172.21.0.4/31", "172.21.0.0/24", f"{PROD_PROXIES},172.21.0.0/16",
    "fd00:1::/64", "fd00:1::4/127"])
def test_trusted_proxies_must_be_exact_hosts(proxies):
    assert mode_configured(**{**PROD_LIKE, "trusted_proxy_cidrs": proxies}) == ("PERSONAL_PRIVATE", False), proxies


@pytest.mark.parametrize("proxies", [PROD_PROXIES, "172.21.0.4,172.21.0.5", "fd00:1::4/128,fd00:1::5/128",
    "fd00:1::4,fd00:1::5"])
def test_exact_host_trusted_proxies_are_valid(proxies):
    assert mode_configured(**{**PROD_LIKE, "trusted_proxy_cidrs": proxies}) == ("PERSONAL_PRIVATE", True), proxies


@pytest.mark.parametrize("clients, proxies", [(f"{LAN_DESKTOP}/32", f"{LAN_DESKTOP}/32,172.21.0.5/32"),
    ("192.168.0.0/24", "192.168.0.5/32,172.21.0.5/32"), ("fd00:1::/64", "fd00:1::4/128,172.21.0.5/32")])
def test_client_and_trusted_proxy_lists_must_not_overlap(clients, proxies):
    fields = {**PROD_LIKE, "private_client_cidrs": clients, "trusted_proxy_cidrs": proxies}
    assert mode_configured(**fields) == ("PERSONAL_PRIVATE", False)


def test_production_chain_decisions(private_app, tmp_path):
    """Caddy -> nginx -> api with hops 2: only the Caddy-supplied client counts; the bridge gateway, the proxies and
    forged or mis-counted chains never pass."""
    client_for, config, calls = private_app
    path = "/api/v1/waivers/refresh"
    config["settings"] = Settings(**PROD_LIKE, refresh_backup_manifest_path=write_ready_backup(tmp_path))
    nginx, caddy = "172.21.0.4", "172.21.0.5"

    def decide(peer, xff, origin=ORIGIN):
        headers = {"X-Forwarded-For": xff} if xff is not None else {}
        if origin is not None:
            headers["Origin"] = origin
        return post(client_for(peer), path, None, headers=headers)
    denied, unverified = (403, {"code": "PRIVATE_ACCESS_DENIED"}), (403, {"code": "PRIVATE_ACCESS_UNVERIFIED"})
    assert decide(nginx, f"{LAN_DESKTOP}, {caddy}") == ("REACHED", None)
    calls.clear()
    assert decide(nginx, f"172.21.0.1, {caddy}") == denied, "hairpin / userland-proxy traffic from the gateway"
    assert decide(nginx, f"{LAN_DESKTOP}, 8.8.8.8, {caddy}") == denied, "spoofed left-most entry is ignored"
    assert decide(nginx, f"8.8.8.8, {caddy}") == denied, "public client"
    assert decide("172.21.0.6", f"{LAN_DESKTOP}, {caddy}") == unverified, "untrusted reverse proxy"
    assert decide("172.21.0.1", f"{LAN_DESKTOP}, {caddy}") == unverified, "gateway as the direct peer"
    assert decide(nginx, LAN_DESKTOP) == unverified, "too few hops"
    assert decide(nginx, f"{LAN_DESKTOP}, {LAN_DESKTOP}") == unverified, "last hop is not a trusted proxy"
    assert decide(nginx, None) == unverified, "missing X-Forwarded-For"
    assert decide(nginx, f"{LAN_DESKTOP}, {caddy}", origin="https://evil.example") == (
        403, {"code": "OWNER_ORIGIN_REJECTED"})
    assert decide(nginx, f"{LAN_DESKTOP}, {caddy}", origin=None) == (403, {"code": "OWNER_ORIGIN_REJECTED"})
    assert decide(nginx, f"{LAN_DESKTOP}, {caddy}", origin="null") == (403, {"code": "OWNER_ORIGIN_REJECTED"})
    assert decide(nginx, f"{LAN_DESKTOP}, ::ffff:172.21.0.1, {caddy}") == denied, "mapped gateway left of Caddy"
    assert decide(nginx, f"::ffff:172.21.0.1, {caddy}") == denied, "IPv4-mapped gateway is still the gateway"
    assert decide("::ffff:172.21.0.4", f"{LAN_DESKTOP}, ::ffff:{caddy}") == ("REACHED", None), "mapped proxies"
    calls.clear()
    config["settings"] = Settings(**{**PROD_LIKE, "trusted_proxy_hops": "1"},
        refresh_backup_manifest_path=write_ready_backup(tmp_path))
    assert decide(nginx, f"{LAN_DESKTOP}, {caddy}") == denied, "hops 1 makes Caddy the client: never allowed"
    config["settings"] = Settings(**{**PROD_LIKE, "trusted_proxy_hops": "3"},
        refresh_backup_manifest_path=write_ready_backup(tmp_path))
    assert decide(nginx, f"{LAN_DESKTOP}, {caddy}") == unverified, "hops 3 needs more entries"
    assert decide(nginx, f"{LAN_DESKTOP}, 8.8.8.8, {caddy}") == unverified, "hops 3: untrusted middle hop"
    config["settings"] = Settings(**{**PROD_LIKE, "trusted_proxy_cidrs": "", "trusted_proxy_hops": "0"},
        refresh_backup_manifest_path=write_ready_backup(tmp_path))
    assert decide("172.21.0.1", f"{LAN_DESKTOP}") == denied, "hops 0: the gateway peer is the client and is denied"
    assert calls == []


@pytest.mark.parametrize("path, payload", GUARDED)
@pytest.mark.parametrize("overrides", [{"private_client_cidrs": "172.21.0.1/32"},
    {"trusted_proxy_cidrs": "172.21.0.0/16"}, {"private_client_cidrs": f"{LAN_DESKTOP}/32,172.21.0.5/32"}])
def test_v2335c_invalid_private_configs_fail_closed_over_http(private_app, path, payload, overrides):
    client_for, config, calls = private_app
    config["settings"] = Settings(**{**PROD_LIKE, **overrides})
    assert post(client_for("172.21.0.4"), path, payload,
        headers={"Origin": ORIGIN, "X-Forwarded-For": f"{LAN_DESKTOP}, 172.21.0.5"}) == (
        503, {"code": "PRIVATE_ACCESS_NOT_CONFIGURED"}), (path, overrides)
    assert calls == []
