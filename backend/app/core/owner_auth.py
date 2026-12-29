"""V2.3.3.5A owner-only authorization for provider-calling writes (scheme A: shared secret -> signed session cookie).

* One owner secret (FBGM_OWNER_SECRET, >= 43 chars) and one exact origin (FBGM_OWNER_ORIGIN, https scheme://host[:port]).
  Insecure http preview (FBGM_OWNER_ALLOW_INSECURE_PREVIEW) is honoured only while no Yahoo/OAuth/token credential is
  configured; otherwise the whole feature reports NOT configured and every protected write fails closed (503).
* The cookie is ``<unix stamp>.<hex HMAC-SHA256(secret, "fbgm-owner-session:<stamp>")>``: HttpOnly, SameSite=Strict,
  Secure (unless insecure preview), Path=/api, 30 days. Rotating the secret revokes every session.
* CSRF: every state-changing request must carry ``Origin`` exactly equal to the configured origin, and a present
  ``Sec-Fetch-Site`` must be ``same-origin``. Unlike the draft observer the Host header is not compared: the frontend
  nginx proxy rewrites Host to ``$host`` (port dropped) while passing Origin through unchanged.
* The secret is never logged, echoed, or placed in the cookie; comparisons are constant-time.
* Personal-use access (FBGM_ACCESS_MODE=PERSONAL_PRIVATE): no login, secret or cookie. A write is accepted only from
  a client derived from the socket peer (or a fixed number of trusted-proxy X-Forwarded-For hops) inside the
  validated private client CIDRs, with the same exact-Origin / Sec-Fetch-Site CSRF control. See require_access.
"""
import hashlib
import hmac
import ipaddress
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings, get_settings

logger = logging.getLogger("uvicorn.error")
COOKIE = "fbgm_owner"
COOKIE_PATH = "/api"
MAX_AGE_SECONDS = 30 * 24 * 3600
FUTURE_SKEW_SECONDS = 300
MIN_SECRET_LENGTH = 43
RATE_LIMIT_FAILURES = 5
RATE_LIMIT_WINDOW_SECONDS = 15 * 60
CREDENTIAL_FIELDS = ("yahoo_client_id", "yahoo_client_secret", "token_encryption_key", "oauth_state_secret")
_CONTEXT = "fbgm-owner-session:"


def credentials_present(settings: Settings) -> list[str]:
    return [name for name in CREDENTIAL_FIELDS if str(getattr(settings, name, "") or "").strip()]


def _origin_ok(origin: str, insecure_preview: bool) -> bool:
    try:
        parts = urlsplit(origin)
        parts.port  # noqa: B018 - raises on an invalid port
    except ValueError:
        return False
    allowed = {"https", "http"} if insecure_preview else {"https"}
    return (parts.scheme in allowed and bool(parts.hostname) and not parts.path and not parts.query
        and not parts.fragment and not parts.username and not parts.password and origin == origin.strip()
        and origin == f"{parts.scheme}://{parts.netloc}")


def insecure_preview(settings: Settings) -> bool:
    return bool(settings.owner_allow_insecure_preview) and not credentials_present(settings)


def owner_origins(settings: Settings) -> list[str]:
    """FBGM_OWNER_ORIGIN as an exact comma list. A single value (no comma) is used verbatim, exactly as before."""
    raw = settings.owner_origin or ""
    if not raw:
        return []
    return [entry.strip() for entry in raw.split(",")] if "," in raw else [raw]


def origins_configured(settings: Settings) -> bool:
    """Every listed origin is valid (https, or http only under the insecure-preview rule without credentials)."""
    origins = owner_origins(settings)
    if not origins:
        return False
    if settings.owner_allow_insecure_preview and credentials_present(settings):
        return False
    return all(_origin_ok(origin, insecure_preview(settings)) for origin in origins)


def configured(settings: Settings) -> bool:
    """Fail closed: a short secret, a malformed origin, or insecure preview beside real credentials = not configured."""
    if len(settings.owner_secret or "") < MIN_SECRET_LENGTH:
        return False
    return origins_configured(settings)


def _signature(secret: str, stamp: str) -> str:
    return hmac.new(secret.encode(), f"{_CONTEXT}{stamp}".encode(), hashlib.sha256).hexdigest()


def issue_cookie_value(secret: str, now: float | None = None) -> str:
    stamp = str(int(time.time() if now is None else now))
    return f"{stamp}.{_signature(secret, stamp)}"


def cookie_valid(settings: Settings, value: str | None, now: float | None = None) -> bool:
    if not value or not configured(settings) or value.count(".") != 1:
        return False
    stamp, signature = value.split(".")
    if not stamp.isdigit() or len(stamp) > 12 or len(signature) != 64:
        return False
    now = time.time() if now is None else now
    issued = int(stamp)
    if issued > now + FUTURE_SKEW_SECONDS or now - issued > MAX_AGE_SECONDS:
        return False
    return hmac.compare_digest(_signature(settings.owner_secret, stamp).encode(), signature.encode())


def origin_allowed(settings: Settings, request: Request) -> bool:
    origin = request.headers.get("origin")
    fetch_site = request.headers.get("sec-fetch-site")
    if origin is None:
        return False
    matched = False
    for allowed in owner_origins(settings):  # no early exit: every entry is compared in constant time
        matched |= hmac.compare_digest(origin.encode(), allowed.encode())
    return matched and (fetch_site is None or fetch_site == "same-origin")


def is_authorized(settings: Settings, request: Request) -> bool:
    """Read-only view for GET surfaces (cookie only; a GET never needs an Origin)."""
    return configured(settings) and cookie_valid(settings, request.cookies.get(COOKIE))


def require_owner(request: Request, settings: Settings = Depends(get_settings)) -> None:
    """Route dependency for provider-calling writes. Order: 503 not configured -> 403 origin -> 401 cookie."""
    if not configured(settings):
        raise HTTPException(503, {"code": "OWNER_AUTH_NOT_CONFIGURED"})
    if not origin_allowed(settings, request):
        raise HTTPException(403, {"code": "OWNER_ORIGIN_REJECTED"})
    if not cookie_valid(settings, request.cookies.get(COOKIE)):
        raise HTTPException(401, {"code": "OWNER_AUTH_REQUIRED"})



# ---- V2.3.3.5A personal-use access (PERSONAL_PRIVATE) ---------------------------------------------------------------
OWNER_SESSION = "OWNER_SESSION"
PERSONAL_PRIVATE = "PERSONAL_PRIVATE"
INVALID_MODE = "INVALID"
ACCESS_MODE_INVALID = "ACCESS_MODE_INVALID"
PRIVATE_NOT_CONFIGURED = "PRIVATE_ACCESS_NOT_CONFIGURED"
PRIVATE_UNVERIFIED = "PRIVATE_ACCESS_UNVERIFIED"
PRIVATE_DENIED = "PRIVATE_ACCESS_DENIED"
OWNER_REQUIRED = "OWNER_AUTH_REQUIRED"
MAX_PROXY_HOPS = 3
# Networks a private client or trusted proxy must lie wholly inside (RFC 1918, tailnet CGNAT, loopback, ULA).
PRIVATE_RANGES = tuple(ipaddress.ip_network(net) for net in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "127.0.0.0/8", "::1/128", "fc00::/7"))
MIN_PREFIX = {4: 16, 6: 48}
# Docker's 172.x default bridge pools (every network and gateway on the production host lies inside). Server-local,
# hairpin and userland-proxy traffic reaches the proxies from a bridge gateway, so such an address is never an end user.
# Not covered: Docker's 192.168.0.0/16 spill-over pools, custom daemon pools and IPv6 bridges (checked at activation).
DOCKER_BRIDGE_RANGES = (ipaddress.ip_network("172.16.0.0/12"),)
Network = ipaddress.IPv4Network | ipaddress.IPv6Network
Address = ipaddress.IPv4Address | ipaddress.IPv6Address


def access_mode(settings: Settings) -> str:
    """OWNER_SESSION when unset; PERSONAL_PRIVATE; anything else is INVALID (fail closed). Settings only: never a
    query parameter, header or cookie."""
    raw = (settings.access_mode or "").strip()
    if raw in ("", OWNER_SESSION):
        return OWNER_SESSION
    return PERSONAL_PRIVATE if raw == PERSONAL_PRIVATE else INVALID_MODE


def parse_private_networks(raw: str | None) -> list[Network] | None:
    """Comma list of networks, each wholly inside PRIVATE_RANGES with a prefix of at least /16 (IPv4) or /48 (IPv6).
    Host bits must be zero. Any empty, malformed, public or too-broad entry rejects the whole list (None)."""
    if not raw or not raw.strip():
        return None
    networks: list[Network] = []
    for entry in raw.split(","):
        try:
            network = ipaddress.ip_network(entry.strip(), strict=True)
        except ValueError:
            return None
        if network.prefixlen < MIN_PREFIX[network.version]:
            return None
        if not any(network.version == allowed.version and network.subnet_of(allowed) for allowed in PRIVATE_RANGES):
            return None
        networks.append(network)
    return networks


def parse_hops(raw: str | int | None) -> int | None:
    text = str(raw if raw is not None else "").strip()
    if not text.isdigit():
        return None
    hops = int(text)
    return hops if 0 <= hops <= MAX_PROXY_HOPS else None


def parse_client_networks(raw: str | None) -> list[Network] | None:
    """parse_private_networks, and no entry may overlap a Docker bridge range (fail closed: None)."""
    networks = parse_private_networks(raw)
    if networks is None or any(_overlaps(network, DOCKER_BRIDGE_RANGES) for network in networks):
        return None
    return networks


def parse_trusted_proxies(raw: str | None) -> list[Network] | None:
    """parse_private_networks, and every entry must be one exact host (/32 or /128): never a whole Docker subnet."""
    networks = parse_private_networks(raw)
    if networks is None or any(network.prefixlen != network.max_prefixlen for network in networks):
        return None
    return networks


def _overlaps(network: Network, others) -> bool:
    return any(network.version == other.version and network.overlaps(other) for other in others)


@dataclass(frozen=True)
class PrivateConfig:
    clients: list[Network]
    trusted: list[Network]
    hops: int


def private_config(settings: Settings) -> PrivateConfig | None:
    """The validated PERSONAL_PRIVATE configuration, or None (not configured). The owner secret is not used.
    Clients exclude Docker bridge ranges; trusted proxies are exact hosts; the two lists never overlap."""
    clients = parse_client_networks(settings.private_client_cidrs)
    hops = parse_hops(settings.trusted_proxy_hops)
    if clients is None or hops is None or not origins_configured(settings):
        return None
    raw_trusted = settings.trusted_proxy_cidrs or ""
    trusted = parse_trusted_proxies(raw_trusted) if raw_trusted.strip() else []
    if trusted is None or (hops > 0 and not trusted):
        return None
    if any(_overlaps(client, trusted) for client in clients):  # a proxy is never an end user
        return None
    return PrivateConfig(clients=clients, trusted=trusted, hops=hops)


def access_configured(settings: Settings) -> bool:
    mode = access_mode(settings)
    if mode == OWNER_SESSION:
        return configured(settings)
    return mode == PERSONAL_PRIVATE and private_config(settings) is not None


def _address(value: str | None) -> Address | None:
    try:
        address = ipaddress.ip_address((value or "").strip())
    except ValueError:
        return None
    mapped = getattr(address, "ipv4_mapped", None)
    return mapped or address


def _inside(address: Address, networks: list[Network]) -> bool:
    return any(address.version == network.version and address in network for network in networks)


def derive_client(peer: str | None, forwarded_for: list[str], hops: int,
        trusted: list[Network]) -> tuple[str | None, str | None]:
    """Pure: (client, None) or (None, PRIVATE_ACCESS_UNVERIFIED).

    hops == 0: the socket peer is the client and X-Forwarded-For is ignored. hops > 0: the peer must be a trusted
    proxy; all X-Forwarded-For values are joined, every entry must be an IP, the client is entries[-hops] and every
    entry to its right must be a trusted proxy. Entries left of the client are client-supplied and ignored."""
    peer_address = _address(peer)
    if peer_address is None:
        return None, PRIVATE_UNVERIFIED
    if hops == 0:
        return str(peer_address), None
    if not _inside(peer_address, trusted) or not forwarded_for:
        return None, PRIVATE_UNVERIFIED
    entries = [_address(entry) for entry in ",".join(forwarded_for).split(",")]
    if any(entry is None for entry in entries) or len(entries) < hops:
        return None, PRIVATE_UNVERIFIED
    client = entries[-hops]
    if not all(_inside(entry, trusted) for entry in entries[len(entries) - hops + 1:]):
        return None, PRIVATE_UNVERIFIED
    return str(client), None


def _private_decision(config: PrivateConfig, request: Request) -> str | None:
    """None when the derived client is allowed, otherwise the decision code (never the address or the header)."""
    peer = request.client.host if request.client else None
    client, code = derive_client(peer, request.headers.getlist("x-forwarded-for"), config.hops, config.trusted)
    if code is not None:
        return code
    return None if _inside(_address(client), config.clients) else PRIVATE_DENIED


@dataclass(frozen=True)
class AccessState:
    mode: str
    configured: bool
    authorized: bool
    code: str | None


def access_state(settings: Settings, request: Request) -> AccessState:
    """Read-only view for GET surfaces (no Origin needed on a GET). OWNER_SESSION: the cookie check, as before."""
    mode = access_mode(settings)
    if mode == OWNER_SESSION:
        authorized = is_authorized(settings, request)
        return AccessState(mode, configured(settings), authorized, None if authorized else OWNER_REQUIRED)
    if mode == INVALID_MODE:
        return AccessState(mode, False, False, ACCESS_MODE_INVALID)
    config = private_config(settings)
    if config is None:
        return AccessState(mode, False, False, PRIVATE_NOT_CONFIGURED)
    code = _private_decision(config, request)
    return AccessState(mode, True, code is None, code)


def require_access(request: Request, settings: Settings = Depends(get_settings)) -> None:
    """Route dependency for provider-calling writes.

    OWNER_SESSION: exactly require_owner (503 not configured -> 403 origin -> 401 cookie).
    PERSONAL_PRIVATE: 503 not configured -> 403 OWNER_ORIGIN_REJECTED -> 403 PRIVATE_ACCESS_UNVERIFIED ->
    403 PRIVATE_ACCESS_DENIED. No cookie is consulted. Any other mode: 503 ACCESS_MODE_INVALID."""
    mode = access_mode(settings)
    if mode == OWNER_SESSION:
        require_owner(request, settings)
        return
    if mode == INVALID_MODE:
        logger.warning("private_access rejected: %s", ACCESS_MODE_INVALID)
        raise HTTPException(503, {"code": ACCESS_MODE_INVALID})
    config = private_config(settings)
    if config is None:
        logger.warning("private_access rejected: %s", PRIVATE_NOT_CONFIGURED)
        raise HTTPException(503, {"code": PRIVATE_NOT_CONFIGURED})
    if not origin_allowed(settings, request):
        raise HTTPException(403, {"code": "OWNER_ORIGIN_REJECTED"})
    code = _private_decision(config, request)
    if code is not None:
        logger.warning("private_access rejected: %s", code)  # the decision code only: never XFF or an address
        raise HTTPException(403, {"code": code})

# ---- login rate limiter (per process / per app) ---------------------------------------------------------------------
class _FailureWindow:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failures: deque[float] = deque()

    def _trim(self, now: float) -> None:
        while self._failures and now - self._failures[0] >= RATE_LIMIT_WINDOW_SECONDS:
            self._failures.popleft()

    def limited(self) -> bool:
        with self._lock:
            now = monotonic()
            self._trim(now)
            return len(self._failures) >= RATE_LIMIT_FAILURES

    def record_failure(self) -> None:
        with self._lock:
            now = monotonic()
            self._trim(now)
            self._failures.append(now)


def _window(request: Request) -> _FailureWindow:
    state = request.app.state
    window = getattr(state, "owner_login_failures", None)
    if window is None:
        window = state.owner_login_failures = _FailureWindow()
    return window


def _session_mode_guard(settings: Settings) -> None:
    """The owner-session routes exist only in OWNER_SESSION; PERSONAL_PRIVATE has no login and sets no cookie."""
    mode = access_mode(settings)
    if mode == PERSONAL_PRIVATE:
        raise HTTPException(409, {"code": "OWNER_SESSION_DISABLED"})
    if mode == INVALID_MODE:
        raise HTTPException(503, {"code": ACCESS_MODE_INVALID})


def _login_guard(request: Request, settings: Settings = Depends(get_settings)) -> None:
    """Runs before body validation: mode -> configured -> exact origin -> rate limit."""
    _session_mode_guard(settings)
    if not configured(settings):
        raise HTTPException(503, {"code": "OWNER_AUTH_NOT_CONFIGURED"})
    if not origin_allowed(settings, request):
        raise HTTPException(403, {"code": "OWNER_ORIGIN_REJECTED"})
    if _window(request).limited():
        raise HTTPException(429, {"code": "OWNER_AUTH_RATE_LIMITED"})


def _origin_guard(request: Request, settings: Settings = Depends(get_settings)) -> None:
    _session_mode_guard(settings)
    if not configured(settings):
        raise HTTPException(503, {"code": "OWNER_AUTH_NOT_CONFIGURED"})
    if not origin_allowed(settings, request):
        raise HTTPException(403, {"code": "OWNER_ORIGIN_REJECTED"})


class OwnerLogin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    secret: str = Field(min_length=1, max_length=512, repr=False)


class OwnerSessionState(BaseModel):
    configured: bool
    authorized: bool
    insecure_preview: bool
    access_mode: str = OWNER_SESSION


router = APIRouter(prefix="/api/v1/owner", tags=["owner"])


def _state(settings: Settings, authorized: bool) -> OwnerSessionState:
    ok = configured(settings)
    return OwnerSessionState(configured=ok, authorized=ok and authorized, insecure_preview=ok and insecure_preview(settings))


@router.get("/session", response_model=OwnerSessionState)
def session_state(request: Request, settings: Settings = Depends(get_settings)) -> OwnerSessionState:
    if access_mode(settings) == OWNER_SESSION:
        return _state(settings, is_authorized(settings, request))
    state = access_state(settings, request)
    return OwnerSessionState(configured=state.configured, authorized=state.authorized,
        insecure_preview=state.configured and insecure_preview(settings), access_mode=state.mode)


@router.post("/session", response_model=OwnerSessionState, dependencies=[Depends(_login_guard)])
def login(payload: OwnerLogin, request: Request, response: Response,
        settings: Settings = Depends(get_settings)) -> OwnerSessionState:
    supplied = hashlib.sha256(payload.secret.encode()).digest()
    expected = hashlib.sha256(settings.owner_secret.encode()).digest()
    if not hmac.compare_digest(supplied, expected):
        _window(request).record_failure()
        logger.warning("owner_session login rejected")
        raise HTTPException(401, {"code": "OWNER_AUTH_INVALID"})
    response.set_cookie(COOKIE, issue_cookie_value(settings.owner_secret), max_age=MAX_AGE_SECONDS, path=COOKIE_PATH,
        httponly=True, samesite="strict", secure=not insecure_preview(settings))
    response.headers["Cache-Control"] = "no-store"
    logger.info("owner_session login accepted")
    return _state(settings, True)


@router.delete("/session", response_model=OwnerSessionState, dependencies=[Depends(_origin_guard)])
def logout(response: Response, settings: Settings = Depends(get_settings)) -> OwnerSessionState:
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite="strict",
        secure=not insecure_preview(settings))
    return _state(settings, False)


def refuse_while_synthetic(request: Request) -> None:
    """V2.3.3.5A: the manual import routes build real network clients directly; while the preview-only synthetic
    providers are installed they are refused so no live provider can be reached from a synthetic preview."""
    if getattr(request.app.state, "synthetic_providers_active", False):
        raise HTTPException(503, {"code": "SYNTHETIC_PROVIDERS_ACTIVE"})


# Route-level dependencies run before parameter/body validation and before the database session dependency.
# require_access dispatches on FBGM_ACCESS_MODE (OWNER_SESSION = exactly require_owner).
OWNER_ONLY = [Depends(require_access)]
MANUAL_PROVIDER_IMPORT = [Depends(require_access), Depends(refuse_while_synthetic)]
