"""V2.3.3.1 Phase C - explicit prediction-store selection contract (owner prompt section 8, items 1-10).

An evaluation reads exactly one prediction store, named explicitly by its registered id and path:

 1. the store id must be in REGISTRY and approved (no "latest", no default, no newest-file choice);
 2. the path must be exactly the registered file (no directory scan, no other copy, no symlink - O_NOFOLLOW);
 3. the file bytes must match the registered sha256, then the hash chain and head are re-verified from those same
    bytes, and count + last record hash must match the registry;
 4. every record must pass the V2.3.3 capture validation (identity, idempotency, derived classification);
 5. duplicate prediction ids, idempotency keys or (model, player, game) forecasts are refused;
 6. Model A (champion) is never a SHADOW prediction and challengers are never GENUINE PREGAME;
 7. each record's model_version and model_artifact_version must match the verified artifact on disk;
 8. any failure raises StoreSelectionError naming the requested store only - there is no fallback;
 9. selection never writes (no lock file, no head rewrite) - it is read-only;
10. the returned provenance (store id, path, sha256, count, head, artifacts) is recorded by every evaluation.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from app.learning import artifacts as art
from app.learning import capture as cap
from app.learning import snapshots as snap

CONTRACT_VERSION = "v2331-store-selection-1"
GENUINE_PREGAME = "GENUINE PREGAME"
SYNTHETIC_TEST = "SYNTHETIC TEST"
MAX_STORE_BYTES = 64 * 1024 * 1024


class StoreSelectionError(ValueError):
    pass


@dataclass(frozen=True)
class ApprovedStore:
    store_id: str
    relative_path: str
    sha256: str
    count: int
    head_last_sha256: str
    schema_version: str
    artifacts_dir: str
    artifacts: Mapping[str, str]
    evidence_label: str
    approved: bool
    note: str


@dataclass
class SelectedStore:
    records: list[dict[str, Any]]
    provenance: dict[str, Any]
    evidence_label: str = field(default=SYNTHETIC_TEST)


_V232_ARTIFACTS = "qa-work/v232-predictive-learning/runs/artifacts"
REGISTRY: dict[str, ApprovedStore] = {
    "v233-pregame-store-2": ApprovedStore(
        store_id="v233-pregame-store-2",
        relative_path="qa-work/v233-learning-from-mistakes/runs/pregame-store-2/pregame.jsonl",
        sha256="b3d77198fb414aa3727f62676dd3d33fbcbcec84aa5de7944c9bd13d70bb4b9b", count=1795,
        head_last_sha256="b88c2536432ca225560acbb7b610b4bbf11a4b20ae19d815241a0c9d879ab3fc",
        schema_version="v233-pregame-capture-2", artifacts_dir=_V232_ARTIFACTS,
        artifacts={"A": "A_waiver-season-blend-phase8.json", "B": "B_v232-B-W8.json", "C": "C_v232-C-W8.json",
            "D": "D_v232-D-W8.json", "E": "E_v232-E-W8.json"},
        evidence_label=GENUINE_PREGAME, approved=True,
        note="V2.3.3 Fix Round 1 capture of 2026-12-28 (359 Model A GENUINE PREGAME + 1,436 SHADOW); approved by the "
            "owner for genuine evaluation in V2.3.3.1"),
    "v233-pregame-store-1": ApprovedStore(
        store_id="v233-pregame-store-1",
        relative_path="qa-work/v233-learning-from-mistakes/runs/pregame-store/pregame.jsonl",
        sha256="0d7b4456cde05dc6df57e9ecb4dd3d57f1fc60ac724d31d0bc2832406d3fce14", count=1795,
        head_last_sha256="6005138c10900dc595102d5f9f913ff9e78dcd92d455542b8a8067a246cd9b66",
        schema_version="v233-pregame-capture-1", artifacts_dir=_V232_ARTIFACTS,
        artifacts={"A": "A_waiver-season-blend-phase8.json", "B": "B_v232-B-W8.json", "C": "C_v232-C-W8.json",
            "D": "D_v232-D-W8.json", "E": "E_v232-E-W8.json"},
        evidence_label=GENUINE_PREGAME, approved=False,
        note="First V2.3.3 capture (legacy schema, no team-membership/status fields). Preserved byte-identical as "
            "history; superseded by store-2 and not approved for evaluation."),
}


def _read_no_follow(path: Path, what: str, store_id: str, limit: int = MAX_STORE_BYTES) -> bytes:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0))
    except FileNotFoundError:
        raise StoreSelectionError(f"{store_id}: {what} not found at the registered path (no fallback)") from None
    except OSError as exc:
        raise StoreSelectionError(f"{store_id}: {what} is not a regular file (symlink or unreadable: "
            f"{type(exc).__name__})") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise StoreSelectionError(f"{store_id}: {what} is not a regular file")
        if info.st_size > limit:
            raise StoreSelectionError(f"{store_id}: {what} exceeds {limit} bytes")
        chunks, total = [], 0
        while True:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise StoreSelectionError(f"{store_id}: {what} exceeds {limit} bytes")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _verify_chain(data: bytes, store_id: str) -> tuple[list[dict[str, Any]], str]:
    """The V2.3.2 SnapshotStore chain rule, applied to the bytes already checksum-verified (no second open)."""
    records, previous = [], snap.GENESIS
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise StoreSelectionError(f"{store_id}: store is not UTF-8 - chain cannot be verified") from None
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            doc = json.loads(line)
        except json.JSONDecodeError:
            raise StoreSelectionError(f"{store_id}: line {number} is not JSON - chain verify failed") from None
        record = doc.get("record") if isinstance(doc, dict) else None
        if not isinstance(record, dict):
            raise StoreSelectionError(f"{store_id}: line {number} has no record - chain verify failed")
        digest = hashlib.sha256(snap._canonical(record)).hexdigest()
        if digest != doc.get("sha256"):
            raise StoreSelectionError(f"{store_id}: checksum mismatch on line {number} - chain verify failed")
        if record.get("sequence") != len(records) + 1 or record.get("prev_record_sha256") != previous:
            raise StoreSelectionError(f"{store_id}: hash chain broken on line {number} - chain verify failed")
        previous = digest
        records.append(record)
    return records, previous


def verify_records(records: Any, entry: ApprovedStore) -> None:
    """Re-verify in-memory records against a registry entry (V2.3.3.1 Fix Round 1, QA-L3): the registered count,
    the hash chain (sequence + prev_record_sha256) and the registered head hash. Provenance alone is never trusted."""
    if not isinstance(records, list) or len(records) != entry.count:
        raise StoreSelectionError(f"{entry.store_id}: record count does not match the registered count "
            f"{entry.count} - provenance is not trusted on its own")
    previous = snap.GENESIS
    for number, record in enumerate(records, start=1):
        if not isinstance(record, dict) or record.get("sequence") != number \
                or record.get("prev_record_sha256") != previous:
            raise StoreSelectionError(f"{entry.store_id}: record {number} breaks the registered hash chain")
        previous = hashlib.sha256(snap._canonical(record)).hexdigest()
    if previous != entry.head_last_sha256:
        raise StoreSelectionError(f"{entry.store_id}: records do not end at the registered head hash")


def _artifact(root: Path, entry: ApprovedStore, model: str) -> dict[str, Any]:
    name = entry.artifacts.get(model)
    if not name or "/" in name or name.startswith("."):
        raise StoreSelectionError(f"{entry.store_id}: no registered artifact for model {model}")
    path = root / entry.artifacts_dir / name
    raw = _read_no_follow(path, f"artifact {name}", entry.store_id, limit=8 * 1024 * 1024)
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise StoreSelectionError(f"{entry.store_id}: artifact {name} is not JSON") from None
    if not isinstance(doc, dict) or doc.get("compatibility_version") != art.COMPATIBILITY_VERSION:
        raise StoreSelectionError(f"{entry.store_id}: artifact {name} has an incompatible format")
    if doc.get("sha256") != art.checksum(doc):
        raise StoreSelectionError(f"{entry.store_id}: artifact {name} checksum mismatch (content changed)")
    file_sha = hashlib.sha256(raw).hexdigest()
    return {"file": name, "path": f"{entry.artifacts_dir}/{name}", "file_sha256": file_sha,
        "content_sha256": doc["sha256"], "version": f"{doc['version']}@sha256:{doc['sha256'][:16]}"}


def expected_model_version(model: str) -> str:
    return cap.MODEL_VERSIONS.get(model, f"v232-model-{model}")


# V2.3.3.2 Phase M (additive): records of the next-capture schema are validated by their own validator; every
# earlier schema keeps the unchanged capture.validate_record path (store-2 reading is unchanged).
_V3_SCHEMA = "v2332-pregame-capture-3"


def _validator(schema_version: str) -> Any:
    if schema_version == _V3_SCHEMA:
        from app.learning import v2332_capture_schema as c3   # lazy: not loaded for store-1/store-2
        return c3.validate_record3
    return cap.validate_record


def select_store(store_id: Any, path: str | Path, *, root: str | Path,
        registry: Mapping[str, ApprovedStore] = REGISTRY) -> SelectedStore:
    """Select one registered, approved, verified store; raise StoreSelectionError otherwise (never a fallback)."""
    if not isinstance(store_id, str) or not store_id or store_id not in registry:
        raise StoreSelectionError(f"store id {store_id!r} is not a registered prediction store (explicit "
            "selection required; no latest/default store)")
    entry = registry[store_id]
    if not entry.approved:
        raise StoreSelectionError(f"{store_id} is not approved for evaluation ({entry.note})")
    root = Path(root)
    expected = Path(os.path.abspath(root / entry.relative_path))
    given = Path(os.path.abspath(path))
    if given != expected:
        raise StoreSelectionError(f"{store_id}: {given} is not the registered store file {entry.relative_path}")
    data = _read_no_follow(given, "store file", store_id)
    actual_sha = hashlib.sha256(data).hexdigest()
    if actual_sha != entry.sha256:
        raise StoreSelectionError(f"{store_id}: sha256 mismatch (registered {entry.sha256[:12]}, file "
            f"{actual_sha[:12]}) - the store was modified")
    records, last = _verify_chain(data, store_id)
    head_raw = _read_no_follow(given.with_name(given.name + ".head.json"), "head file", store_id, limit=65536)
    try:
        head = json.loads(head_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise StoreSelectionError(f"{store_id}: head file is not JSON - chain cannot be verified") from None
    if not isinstance(head, dict) or head.get("count") != len(records) or head.get("last_sha256") != last:
        raise StoreSelectionError(f"{store_id}: head file does not match the chain - chain verify failed")
    if len(records) != entry.count:
        raise StoreSelectionError(f"{store_id}: record count {len(records)} != registered count {entry.count}")
    if last != entry.head_last_sha256:
        raise StoreSelectionError(f"{store_id}: last record hash {last[:12]} != registered head "
            f"{entry.head_last_sha256[:12]}")
    if head.get("schema_version") != entry.schema_version:
        raise StoreSelectionError(f"{store_id}: head schema {head.get('schema_version')!r} != registered "
            f"{entry.schema_version!r}")
    ids: set[str] = set()
    keys: set[str] = set()
    forecasts: set[tuple[str, str, str]] = set()
    by_model: dict[str, dict[str, int]] = {}
    for index, record in enumerate(records, start=1):
        try:
            _validator(entry.schema_version)(record)
        except (cap.CaptureError, KeyError, TypeError, ValueError) as exc:
            raise StoreSelectionError(f"{store_id}: record {index} failed capture validation: {exc}") from None
        if record.get("schema_version") != entry.schema_version:
            raise StoreSelectionError(f"{store_id}: record {index} schema {record.get('schema_version')!r} != "
                f"registered {entry.schema_version!r}")
        forecast = (str(record["model_id"]), str(record["player_id"]), str(record["nba_game_id"]))
        if record["prediction_id"] in ids or record["idempotency_key"] in keys or forecast in forecasts:
            raise StoreSelectionError(f"{store_id}: record {index} is a duplicate forecast (prediction id, "
                "idempotency key or model/player/game already present)")
        ids.add(record["prediction_id"])
        keys.add(record["idempotency_key"])
        forecasts.add(forecast)
        model, klass = str(record["model_id"]), record["classification"]
        if model == cap.CHAMPION_MODEL and klass == cap.SHADOW_PREDICTION:
            raise StoreSelectionError(f"{store_id}: record {index}: Model A (champion) recorded as SHADOW PREDICTION")
        if model != cap.CHAMPION_MODEL and klass == cap.GENUINE_PREGAME:
            raise StoreSelectionError(f"{store_id}: record {index}: challenger {model} recorded as GENUINE PREGAME "
                "(only the champion Model A can be genuine)")
        if record.get("model_version") != expected_model_version(model):
            raise StoreSelectionError(f"{store_id}: record {index}: model_version {record.get('model_version')!r} "
                f"!= {expected_model_version(model)!r}")
        by_model.setdefault(model, {}).setdefault(klass, 0)
        by_model[model][klass] += 1
    artifacts = {model: _artifact(root, entry, model) for model in sorted(by_model)}
    for index, record in enumerate(records, start=1):
        if record.get("model_artifact_version") != artifacts[str(record["model_id"])]["version"]:
            raise StoreSelectionError(f"{store_id}: record {index}: model_artifact_version "
                f"{record.get('model_artifact_version')!r} does not match the verified artifact "
                f"{artifacts[str(record['model_id'])]['version']!r}")
    provenance = {"contract_version": CONTRACT_VERSION, "store_id": store_id,
        "path": entry.relative_path, "sha256": actual_sha, "count": len(records), "head_last_sha256": last,
        "schema_version": entry.schema_version, "evidence_label": entry.evidence_label,
        "artifacts": artifacts, "by_model": {m: dict(sorted(v.items())) for m, v in sorted(by_model.items())}}
    return SelectedStore(records=records, provenance=provenance, evidence_label=entry.evidence_label)
