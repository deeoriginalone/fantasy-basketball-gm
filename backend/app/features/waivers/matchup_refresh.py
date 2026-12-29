"""V2.3.3.5 Daily Matchup refresh controls: a thin gate in front of the existing RefreshCoordinator.

GET  /api/v1/matchup/refresh  database-only status: the coordinator's RefreshStatus + controls + per-source readiness.
POST /api/v1/matchup/refresh  V2.3.3.5A access (require_access: owner session or personal private) -> validated (422) ->
                              enabled (403) -> fresh restore-validated, re-verified backup (412) -> coordinator start
                              (409 when another provider import holds the lock) -> 202.

The backup gate reads an operator-written manifest (scripts/refresh-backup-readiness.sh) and, V2.3.3.5A, re-verifies the
dump beside it (regular file, not a symlink, mode 0600, PGDMP custom-format magic, exact size, SHA-256; the hash is
cached per file identity + size + mtime/ctime so polling never rehashes an unchanged dump). It fails closed on every
problem and never returns or logs the manifest/dump path, checksum, database name or table inventory.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import math
import os
import re
import stat
import threading
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_session
from app.core.owner_auth import (
    MANUAL_PROVIDER_IMPORT, OWNER_ONLY, OWNER_SESSION, AccessState, access_state, configured as owner_configured,
)
from app.features.waivers.contracts import RefreshStatus
from app.features.waivers.refresh import NBA_STAGES, YAHOO_STAGES, refresh_coordinator

logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/v1/matchup", tags=["Daily Matchup"])

MatchupScope = Literal["YAHOO_THEN_NBA", "YAHOO_ONLY", "NBA_ONLY"]
SCOPES: list[str] = ["YAHOO_THEN_NBA", "YAHOO_ONLY", "NBA_ONLY"]
DISABLED_CODE = "REFRESH_CONTROLS_DISABLED"
NOT_CONFIGURED_CODE = "BACKUP_NOT_CONFIGURED"
MANIFEST_MAX_BYTES = 1 << 20
MAX_AGE_LIMIT_HOURS = 168.0
# Fix Round 1 (F2): allowed clock skew, applied identically to created_at and restore_validated_at.
CLOCK_SKEW = timedelta(minutes=5)
SHA_PATTERN = re.compile(r"^[0-9a-fA-F]{64}$")
SOURCE_LABEL = {"YAHOO": "Yahoo", "NBA": "NBA"}
OWNER_REQUIRED_CODE = "OWNER_AUTH_REQUIRED"
DUMP_MAGIC = b"PGDMP"
HASH_CHUNK = 1 << 20
# V2.3.3.5A: sha256 by (path, device, inode, size, mtime_ns, ctime_ns); any change to the file forces a rehash.
_HASH_CACHE: dict[tuple, str] = {}
_HASH_LOCK = threading.Lock()
_HASH_CACHE_LIMIT = 16


class BackupReadiness(BaseModel):
    state: Literal["READY", "NOT_READY", "NOT_CONFIGURED"]
    code: str | None = None
    created_at: datetime | None = None
    age_hours: float | None = None


class RefreshControls(BaseModel):
    enabled: bool
    backup: BackupReadiness
    # V2.3.3.5A: owner authorization (never the secret): configured on the server / this browser holds a session.
    owner_configured: bool = False
    owner_authorized: bool = False
    # Personal-use access: OWNER_SESSION | PERSONAL_PRIVATE | INVALID. In PERSONAL_PRIVATE owner_configured /
    # owner_authorized mean "the private mode is configured" / "this client passes the private check".
    access_mode: str = OWNER_SESSION
    # Fix Round 1 (B3): the preview-only synthetic providers are installed (data is a replay, not live Yahoo/NBA).
    synthetic_providers: bool = False
    available: bool
    blocked_code: str | None = None
    scopes: list[str] = Field(default_factory=lambda: list(SCOPES))


class SourceReadiness(BaseModel):
    source: Literal["YAHOO", "NBA"]
    readiness: Literal["CURRENT", "PARTIAL", "REFRESH_REQUIRED", "ERROR"]
    last_success_at: datetime | None = None
    last_success_source: Literal["refresh_job", "persisted_evidence"] | None = None
    detail: str


class MatchupRefreshStatus(RefreshStatus):
    controls: RefreshControls
    sources: list[SourceReadiness]


class MatchupRefreshRequest(BaseModel):
    scope: MatchupScope
    client_request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    confirm: Literal[True]


# ---- backup gate --------------------------------------------------------------------------------------------------
class _Invalid(Exception):
    pass


def _not_ready(code: str, created_at: datetime | None = None, age_hours: float | None = None) -> BackupReadiness:
    return BackupReadiness(state="NOT_READY", code=code, created_at=created_at, age_hours=age_hours)


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str) or not value:
        raise _Invalid
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise _Invalid
    return parsed.astimezone(timezone.utc)


def _strict_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _basename(value: object) -> bool:
    """Fix Round 1 (F3): the dump is identified by a bare file name (never a path); it is never sent to clients."""
    return (isinstance(value, str) and value.strip() == value and value not in {"", ".", ".."}
        and not any(char in value for char in ("/", "\\", "\x00")))


def _validate(manifest: object) -> tuple[datetime, datetime, bool]:
    """(created_at, restore_validated_at, restore_validated) or _Invalid for any missing or wrong field."""
    if not isinstance(manifest, dict):
        raise _Invalid
    inventory = manifest.get("table_inventory")
    restore = manifest.get("restore_validated")
    if (manifest.get("format") != "custom"
            or not isinstance(manifest.get("sha256"), str) or not SHA_PATTERN.match(manifest["sha256"])
            or not _strict_int(manifest.get("size_bytes")) or manifest["size_bytes"] <= 0
            or not isinstance(manifest.get("database"), str) or not manifest["database"].strip()
            or manifest.get("file_mode") != "0600"
            or not isinstance(inventory, dict) or not inventory
            or not all(isinstance(table, str) and table and _strict_int(rows) and rows >= 0 for table, rows in inventory.items())
            or not isinstance(restore, bool)
            or not _basename(manifest.get("dump_file"))):
        raise _Invalid
    created_at = _timestamp(manifest.get("created_at"))
    validated_at = _timestamp(manifest.get("restore_validated_at"))
    if validated_at < created_at:
        raise _Invalid
    return created_at, validated_at, restore


def _restore_verified(manifest: dict) -> bool:
    """V2.3.3.5A: the script recorded a successful pg_restore --list and a restore into a disposable container whose
    table inventory and row counts matched."""
    validation = manifest.get("restore_validation")
    entries = manifest.get("pg_restore_list_entries")
    return (manifest.get("pg_restore_list_ok") is True and _strict_int(entries) and entries > 0
        and isinstance(validation, dict) and validation.get("method") == "disposable_container"
        and _strict_int(validation.get("tables_compared")) and validation["tables_compared"] > 0
        and validation.get("row_counts_match") is True)


def _sha256_file(fd: int) -> str:
    digest, offset = hashlib.sha256(), 0
    while True:
        chunk = os.pread(fd, HASH_CHUNK, offset)
        if not chunk:
            return digest.hexdigest()
        digest.update(chunk)
        offset += len(chunk)


def _verify_dump(manifest_path: str, manifest: dict) -> str | None:
    """None when the dump beside the manifest is the one the manifest describes; otherwise a fail-closed code."""
    dump = os.path.join(os.path.dirname(os.path.abspath(manifest_path)), manifest["dump_file"])
    try:
        link = os.lstat(dump)
    except FileNotFoundError:
        return "BACKUP_DUMP_MISSING"
    if stat.S_ISLNK(link.st_mode):
        return "BACKUP_DUMP_PERMISSIONS"
    if not stat.S_ISREG(link.st_mode):
        return "BACKUP_DUMP_MISSING"
    if link.st_mode & 0o077:
        return "BACKUP_DUMP_PERMISSIONS"
    try:
        fd = os.open(dump, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0))
    except FileNotFoundError:
        return "BACKUP_DUMP_MISSING"
    except OSError:
        return "BACKUP_DUMP_PERMISSIONS"
    try:
        info = os.fstat(fd)
        if ((info.st_dev, info.st_ino) != (link.st_dev, link.st_ino) or not stat.S_ISREG(info.st_mode)
                or info.st_mode & 0o077):
            return "BACKUP_DUMP_PERMISSIONS"
        if os.pread(fd, len(DUMP_MAGIC), 0) != DUMP_MAGIC:
            return "BACKUP_NOT_CUSTOM_FORMAT"
        if info.st_size != manifest["size_bytes"]:
            return "BACKUP_CHECKSUM_MISMATCH"
        key = (dump, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        with _HASH_LOCK:
            digest = _HASH_CACHE.get(key)
        if digest is None:
            digest = _sha256_file(fd)
            with _HASH_LOCK:
                if len(_HASH_CACHE) >= _HASH_CACHE_LIMIT:
                    _HASH_CACHE.clear()
                _HASH_CACHE[key] = digest
        if not hmac.compare_digest(digest, manifest["sha256"].lower()):
            return "BACKUP_CHECKSUM_MISMATCH"
        return None
    finally:
        os.close(fd)


def backup_readiness(settings: Settings, now: datetime) -> BackupReadiness:
    """READY only for a fresh, restore-validated custom-format backup whose manifest is private (mode 0600)."""
    try:
        path = (settings.refresh_backup_manifest_path or "").strip()
        if not path:
            return BackupReadiness(state="NOT_CONFIGURED", code=NOT_CONFIGURED_CODE)
        max_age = settings.refresh_backup_max_age_hours
        # Fix Round 1 (F1), defence in depth: Settings validates this too, but a bypassed value fails closed here.
        if (not isinstance(max_age, (int, float)) or isinstance(max_age, bool) or not math.isfinite(max_age)
                or not 0 < max_age <= MAX_AGE_LIMIT_HOURS):
            return _not_ready("BACKUP_GATE_MISCONFIGURED")
        try:
            info = os.stat(path)
        except FileNotFoundError:
            return _not_ready("MANIFEST_MISSING")
        if not stat.S_ISREG(info.st_mode) or info.st_size > MANIFEST_MAX_BYTES:
            return _not_ready("MANIFEST_UNREADABLE")
        if info.st_mode & 0o077:
            return _not_ready("MANIFEST_PERMISSIONS")
        try:
            with open(path, "rb") as handle:
                raw = handle.read(MANIFEST_MAX_BYTES + 1)
            manifest = json.loads(raw.decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError):
            return _not_ready("MANIFEST_UNREADABLE")
        try:
            created_at, validated_at, restore_validated = _validate(manifest)
        except (_Invalid, ValueError, TypeError, OverflowError):
            return _not_ready("MANIFEST_INVALID")
        age_hours = (now - created_at).total_seconds() / 3600
        if not restore_validated:
            return _not_ready("RESTORE_NOT_VALIDATED", created_at, age_hours)
        if created_at > now + CLOCK_SKEW or validated_at > now + CLOCK_SKEW:
            return _not_ready("BACKUP_IN_FUTURE", created_at, age_hours)
        if not age_hours <= max_age:
            return _not_ready("BACKUP_TOO_OLD", created_at, age_hours)
        if not _restore_verified(manifest):
            return _not_ready("BACKUP_RESTORE_UNVERIFIED", created_at, age_hours)
        dump_problem = _verify_dump(path, manifest)
        if dump_problem is not None:
            return _not_ready(dump_problem, created_at, age_hours)
        return BackupReadiness(state="READY", created_at=created_at, age_hours=age_hours)
    except Exception as error:  # noqa: BLE001 - fail closed; never log the path or manifest content
        logger.warning("matchup_refresh backup gate failed closed: %s", type(error).__name__)
        return _not_ready("MANIFEST_UNREADABLE")


def controls(settings: Settings, now: datetime, owner_authorized: bool = False,
        synthetic_providers: bool = False, access: AccessState | None = None) -> RefreshControls:
    """blocked_code precedence: disabled -> backup -> access. Available only when all three pass. ``access`` (from
    owner_auth.access_state) carries the mode; without it the OWNER_SESSION cookie result ``owner_authorized`` is used."""
    backup = backup_readiness(settings, now)
    enabled = bool(settings.matchup_refresh_enabled)
    if access is None:
        configured = owner_configured(settings)
        access = AccessState(OWNER_SESSION, configured, configured and owner_authorized, None)
    configured = access.configured
    authorized = configured and access.authorized
    blocked = (DISABLED_CODE if not enabled else backup.code if backup.state != "READY"
        else None if authorized else access.code or OWNER_REQUIRED_CODE)
    return RefreshControls(enabled=enabled, backup=backup, owner_configured=configured, owner_authorized=authorized,
        access_mode=access.mode, synthetic_providers=bool(synthetic_providers),
        available=enabled and backup.state == "READY" and authorized, blocked_code=blocked)


async def require_backup_ready(settings: Settings = Depends(get_settings)) -> None:
    """Fix Round 1 (B1): route dependency for the other provider-calling writes (/waivers/refresh and the manual
    imports). Runs after require_owner and before the handler (no session, lock or provider work): the same 412
    {"code": <backup code>} as the matchup POST, never a path. MATCHUP_REFRESH_ENABLED does not apply here."""
    backup = await asyncio.to_thread(backup_readiness, settings, refresh_coordinator.clock())
    if backup.state != "READY":
        raise HTTPException(412, {"code": backup.code or NOT_CONFIGURED_CODE})


# Dependency order = evaluation order: access (require_access 503/403/401) -> [synthetic refusal 503] -> backup (412).
OWNER_AND_BACKUP = [*OWNER_ONLY, Depends(require_backup_ready)]
MANUAL_IMPORT_GATES = [*MANUAL_PROVIDER_IMPORT, Depends(require_backup_ready)]


# ---- per-source data readiness ------------------------------------------------------------------------------------
def source_readiness(status: RefreshStatus, source_success: dict[str, datetime]) -> list[SourceReadiness]:
    """Data readiness only (not control availability). ERROR when the latest job failed a stage of the source and
    no newer per-source success exists; otherwise from persisted evidence freshness."""
    rows: list[SourceReadiness] = []
    job = status.job
    for source, names in (("YAHOO", YAHOO_STAGES), ("NBA", NBA_STAGES)):
        label = SOURCE_LABEL[source]
        items = [item for item in status.evidence if item.stage in names]
        success = source_success.get(source)
        failed = [stage for stage in (job.stages if job else []) if stage.stage in names and stage.state == "FAILED"]
        if success is not None:
            last_at, last_source = success, "refresh_job"
        elif len(items) == len(names) and all(item.as_of for item in items):
            last_at, last_source = min(item.as_of for item in items), "persisted_evidence"
        else:
            last_at, last_source = None, None
        current = sum(item.state == "current" for item in items)
        missing = len(names) - len(items) + sum(item.state == "missing" for item in items)
        if failed and not (success is not None and success > job.requested_at):
            readiness = "ERROR"
            detail = f"The latest refresh failed at {failed[0].label}" + (
                f" ({failed[0].error_code})." if failed[0].error_code else ".") + " The previous data was kept."
        elif missing or current == 0:
            readiness = "REFRESH_REQUIRED"
            detail = (f"{label} data is missing for {missing} of {len(names)} stages." if missing
                else f"All {len(names)} {label} stages are stale.")
        elif current < len(names):
            readiness = "PARTIAL"
            detail = f"{current} of {len(names)} {label} stages are current; the rest are stale."
        else:
            readiness = "CURRENT"
            detail = f"All {len(names)} {label} stages are current."
        rows.append(SourceReadiness(source=source, readiness=readiness, last_success_at=last_at,
            last_success_source=last_source, detail=detail))
    return rows


async def _status(session: AsyncSession, settings: Settings, request: Request) -> MatchupRefreshStatus:
    status = await refresh_coordinator.status(session)
    # Off the event loop: the first read after a new dump hashes it (cached afterwards).
    gate = await asyncio.to_thread(controls, settings, refresh_coordinator.clock(), False,
        bool(getattr(request.app.state, "synthetic_providers_active", False)), access_state(settings, request))
    return MatchupRefreshStatus(**status.model_dump(),
        controls=gate,
        sources=source_readiness(status, refresh_coordinator.source_success()))


@router.get("/refresh", response_model=MatchupRefreshStatus)
async def read_matchup_refresh(
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MatchupRefreshStatus:
    """Database-only and safe to poll (and to re-read after a page reload): never contacts a provider."""
    return await _status(session, settings, request)


@router.post("/refresh", response_model=MatchupRefreshStatus, status_code=202, dependencies=OWNER_ONLY)
async def start_matchup_refresh(
    body: MatchupRefreshRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> MatchupRefreshStatus:
    if not settings.matchup_refresh_enabled:
        raise HTTPException(403, {"code": DISABLED_CODE})
    backup = await asyncio.to_thread(backup_readiness, settings, refresh_coordinator.clock())
    if backup.state != "READY":
        raise HTTPException(412, {"code": backup.code or NOT_CONFIGURED_CODE})
    job, already_running, duplicate = await refresh_coordinator.start_detailed(
        scope=body.scope, client_request_id=body.client_request_id)
    status = await _status(session, settings, request)
    status.job, status.already_running, status.duplicate_request = job, already_running, duplicate
    return status
