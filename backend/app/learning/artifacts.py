"""Local JSON model artifacts with sha256 integrity, no overwrite, an owner-approved champion pointer and rollback.

Artifacts are plain JSON parameter documents (no code, no binary serialization); loading verifies the checksum and
the compatibility version. Writing never replaces an existing file (temp file + hard link); a SET of artifacts is
written all-or-nothing (every target is pre-checked; on a failure the files this call created are removed).

The registry (`champion-registry.json`) is the ONE file that is intentionally replaced: it is a small pointer whose
content is an append-only history of owner promotions/rollbacks. Every save (a) refuses any history that does not
extend the recorded history unchanged (no deletion or rewrite of past entries), (b) writes a temp file, fsyncs it and
atomically os.replace()s it, so a reader sees either the old or the new complete history, and (c) removes the temp
file on any failure. A promoted artifact must resolve inside the registry directory (the champion is always loaded
from there). Rollback re-points to the previous approved artifact and never deletes.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

COMPATIBILITY_VERSION = "v232-artifact-1"
REGISTRY_FILE = "champion-registry.json"


class ArtifactError(ValueError):
    pass


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()


def checksum(doc: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical({k: v for k, v in doc.items() if k != "sha256"})).hexdigest()


def build_artifact(*, name: str, version: str, training_cutoff: str, training_sample: dict[str, Any],
        features: list[str], parameters: dict[str, Any], validation_metrics: dict[str, Any], created_at: str,
        notes: str = "") -> dict[str, Any]:
    doc = {"name": name, "version": version, "training_cutoff": training_cutoff, "training_sample": training_sample,
        "features": list(features), "parameters": parameters, "validation_metrics": validation_metrics,
        "created_at": created_at, "compatibility_version": COMPATIBILITY_VERSION, "notes": notes}
    doc["sha256"] = checksum(doc)
    return doc


def _write_new(path: Path, data: bytes) -> None:
    """Create `path` with `data`; fail if it exists. Temp file then hard link: never a partial or replaced file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            raise ArtifactError(f"{path.name} exists: artifacts are never overwritten") from None
    finally:
        os.unlink(tmp)


def artifact_filename(doc: dict[str, Any]) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in f"{doc['name']}@{doc['version']}")
    return f"{safe}.json"


def write_artifacts(directory: str | Path, docs: list[dict[str, Any]]) -> list[Path]:
    """All-or-nothing: verify every checksum and that no target exists (or repeats) BEFORE writing any file; if a
    write still fails (race, disk full, cancellation), remove only the files created by this call and re-raise."""
    paths = []
    for doc in docs:
        if doc.get("sha256") != checksum(doc):
            raise ArtifactError("artifact checksum does not match its content")
        path = Path(directory) / artifact_filename(doc)
        if path in paths:
            raise ArtifactError(f"{path.name}: duplicate artifact in one build")
        if path.exists():
            raise ArtifactError(f"{path.name} exists: artifacts are never overwritten (nothing was written)")
        paths.append(path)
    created: list[Path] = []
    try:
        for doc, path in zip(docs, paths):
            _write_new(path, json.dumps(doc, sort_keys=True, indent=2).encode() + b"\n")
            created.append(path)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return paths


def write_artifact(directory: str | Path, doc: dict[str, Any]) -> Path:
    if doc.get("sha256") != checksum(doc):
        raise ArtifactError("artifact checksum does not match its content")
    path = Path(directory) / artifact_filename(doc)
    if path.exists():
        raise ArtifactError(f"{path.name} exists: artifacts are never overwritten")
    _write_new(path, json.dumps(doc, sort_keys=True, indent=2).encode() + b"\n")
    return path


def load_artifact(path: str | Path) -> dict[str, Any]:
    raw = Path(path).read_bytes()
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ArtifactError(f"{Path(path).name} is not a JSON artifact") from exc
    if not isinstance(doc, dict):
        raise ArtifactError("artifact must be a JSON object")
    if doc.get("compatibility_version") != COMPATIBILITY_VERSION:
        raise ArtifactError(f"incompatible artifact version {doc.get('compatibility_version')!r}")
    if doc.get("sha256") != checksum(doc):
        raise ArtifactError("artifact checksum mismatch: content changed after it was written")
    return doc


class Registry:
    def __init__(self, directory: str | Path):
        self.directory = Path(directory)
        self.path = self.directory / REGISTRY_FILE

    def _history(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return json.loads(self.path.read_text())["history"]

    def _save(self, history: list[dict[str, Any]]) -> None:
        recorded = self._history()
        if len(history) <= len(recorded) or history[:len(recorded)] != recorded:
            raise ArtifactError("registry history is append-only: a save must extend the recorded history unchanged")
        self.directory.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.directory, prefix=".tmp-", suffix=".part")
        try:
            with os.fdopen(fd, "w") as handle:
                json.dump({"history": history}, handle, sort_keys=True, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def _inside(self, path: str | Path) -> Path:
        resolved = Path(path).resolve()
        if resolved.parent != self.directory.resolve():
            raise ArtifactError(f"artifact {resolved} must be inside the registry directory "
                f"{self.directory.resolve()}")
        return resolved

    def promote(self, path: str | Path, *, approved_by: str, at: str | None = None) -> dict[str, Any]:
        if not approved_by or not approved_by.strip():
            raise ArtifactError("promotion requires an explicit owner approval")
        path = self._inside(path)
        doc = load_artifact(path)
        history = self._history()
        entry = {"action": "promote", "artifact": Path(path).name, "name": doc["name"], "version": doc["version"],
            "sha256": doc["sha256"], "approved_by": approved_by, "at": at}
        history.append(entry)
        self._save(history)
        return entry

    def _pointer(self) -> list[dict[str, Any]]:
        """Stack of approved artifacts currently in effect (rollbacks pop)."""
        stack: list[dict[str, Any]] = []
        for entry in self._history():
            if entry["action"] == "promote":
                stack.append(entry)
            elif entry["action"] == "rollback" and stack:
                stack.pop()
        return stack

    def champion(self) -> dict[str, Any] | None:
        stack = self._pointer()
        if not stack:
            return None
        doc = load_artifact(self.directory / stack[-1]["artifact"])
        if doc["sha256"] != stack[-1]["sha256"]:
            raise ArtifactError("champion artifact differs from the approved checksum")
        return doc

    def rollback(self, *, at: str | None = None) -> dict[str, Any]:
        stack = self._pointer()
        if len(stack) < 2:
            raise ArtifactError("no prior approved artifact to roll back to")
        target = stack[-2]
        doc = load_artifact(self.directory / target["artifact"])
        history = self._history()
        history.append({"action": "rollback", "from": stack[-1]["artifact"], "to": target["artifact"], "at": at})
        self._save(history)
        return doc
