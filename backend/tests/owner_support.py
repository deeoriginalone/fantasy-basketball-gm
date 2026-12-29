"""V2.3.3.5A shared owner-authorization helpers for tests (no real secret: a fixed test-only value)."""
import hashlib
import hmac
import time

OWNER_SECRET = "test-only-owner-secret-0123456789abcdefghijklmnop"  # >= 43 characters
OWNER_ORIGIN = "https://owner.fbgm.test"
OWNER_FIELDS = {"owner_secret": OWNER_SECRET, "owner_origin": OWNER_ORIGIN}
OWNER_COOKIE = "fbgm_owner"


def owner_cookie_value(secret: str = OWNER_SECRET, stamp: int | None = None) -> str:
    stamp = int(time.time()) if stamp is None else stamp
    signature = hmac.new(secret.encode(), f"fbgm-owner-session:{stamp}".encode(), hashlib.sha256).hexdigest()
    return f"{stamp}.{signature}"


def authorize_owner(client, origin: str = OWNER_ORIGIN) -> None:
    """Give a TestClient a valid owner cookie and the configured exact Origin (what a same-origin browser sends)."""
    client.cookies.set(OWNER_COOKIE, owner_cookie_value())
    client.headers["Origin"] = origin


def configure_owner(monkeypatch, settings) -> None:
    """Configure owner auth on a live (cached) Settings object for tests that use the real get_settings()."""
    for key, value in OWNER_FIELDS.items():
        monkeypatch.setattr(settings, key, value)


def write_ready_backup(directory) -> str:
    """V2.3.3.5A Fix Round 1 (B1): a READY backup (custom-format dump + v2 manifest, both 0600) in ``directory``;
    returns the manifest path for Settings.refresh_backup_manifest_path."""
    import json
    import os
    from datetime import datetime, timedelta, timezone
    from pathlib import Path
    directory = Path(directory)
    data = b"PGDMP" + bytes(range(256)) * 4
    dump = directory / "fbgm-20261229T120000Z-test.dump"
    dump.write_bytes(data)
    os.chmod(dump, 0o600)
    now = datetime.now(timezone.utc)
    manifest = directory / "refresh-backup-manifest.json"
    manifest.write_text(json.dumps({"manifest_version": 2, "format": "custom",
        "sha256": hashlib.sha256(data).hexdigest(), "size_bytes": len(data),
        "created_at": (now - timedelta(minutes=30)).isoformat(), "restore_validated": True,
        "restore_validated_at": (now - timedelta(minutes=20)).isoformat(), "database": "test",
        "table_inventory": {"leagues": 1}, "file_mode": "0600", "dump_file": dump.name,
        "pg_restore_list_ok": True, "pg_restore_list_entries": 3,
        "restore_validation": {"method": "disposable_container", "tables_compared": 1, "row_counts_match": True}}))
    os.chmod(manifest, 0o600)
    return str(manifest)
