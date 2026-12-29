"""V2.3.3.2 Phase M - next-capture schema `v2332-pregame-capture-3` (owner prompt section 18; DQ F5/F7, Guardian L5).

Additive to `v233-pregame-capture-2` (store-2's schema, still read and verified unchanged):

  * `league_key` - the Yahoo league the prediction is for (store-2 records carry none);
  * `availability.status_evidence` - the canonical Yahoo status evidence class AT CAPTURE, in the shape of the
    V2.3.3.1 interpreter (`status_semantics.assess_status`): class, policy_version, status, as_of, source,
    health_claim (always False: missing evidence is never "healthy") and reason;
  * `source_freshness` - the V2.3.3.1 import-run freshness policy (`freshness.assess`), not the V2.3.3 oldest-stamp
    rule, with `field_semantics` naming the policy.

Fix Round 1 (DQ 17 L2, Guardian 18 G-M1):

  * the status class is never caller-supplied: `upgrade` computes it from the raw Yahoo observation, identity row and
    NBA directory rows through `status_semantics.assess_status` at the record's evidence cutoff, and stores those raw
    inputs (`availability.status_raw`) next to the class; `validate_record3` re-runs the interpreter on them and
    refuses any record whose stored class, status, as_of or canonical reason disagree;
  * every record carries `yahoo_player_key` (`<game>.p.<id>`, the league's game prefix + the identity's Yahoo id,
    cross-checked against the observation's own player_key);
  * `CaptureStore3` refuses (before taking the lock, leaving file, head and directory untouched) any path that is or
    ends with a registered store path, whose bytes equal a registered store, whose head or records are not v3, or
    that has records but no head.

Prediction identity is unchanged (the identity fields are the same), so no store-2 record is reinterpreted. Only
disposable stores are written in V2.3.3.2 tests; there is no capture entry point and nothing is triggered on a timer.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
from datetime import datetime
from typing import Any, Mapping

from app.learning import capture as cap
from app.learning import freshness as fr
from app.learning import snapshots as snap
from app.learning import status_semantics as ss

SCHEMA_VERSION = "v2332-pregame-capture-3"
PREVIOUS_SCHEMA_VERSIONS = ("v233-pregame-capture-1", "v233-pregame-capture-2")
STATUS_POLICY_VERSION = ss.POLICY_VERSION
STATUS_EVIDENCE_FIELDS = ("class", "policy_version", "status", "as_of", "source", "health_claim", "reason")
STATUS_RAW_FIELDS = ("yahoo_player_key", "observation", "observation_imported_at", "raw_status", "identity",
    "nba_players", "abbreviations", "rosters_complete", "league_key", "assessed_at")
_LEAGUE = re.compile(r"([0-9]+)\.l\.[0-9]+")
_PLAYER_KEY = re.compile(r"([0-9]+)\.p\.([0-9]+)")
_IDENTITY_FIELDS = ("yahoo_player_id", "status", "team", "player_name", "nba_player_id")
# Classes whose evidence must carry the Yahoo import instant it was read from.
_NEEDS_AS_OF = (ss.EXPLICIT_STATUS, ss.VERIFIED_NO_DESIGNATION, ss.STALE_STATUS_EVIDENCE, ss.UNRECOGNIZED_STATUS)

FIELD_SEMANTICS = {
    "league_key": "Yahoo league key the prediction is for; evaluation refuses any other league",
    "availability.status_evidence": f"{STATUS_POLICY_VERSION}: canonical Yahoo status evidence class at capture "
        "(EXPLICIT STATUS / VERIFIED NO DESIGNATION / MISSING STATUS EVIDENCE / STALE STATUS EVIDENCE / "
        "UNRECOGNIZED STATUS / UNVERIFIED IDENTITY); missing evidence is never a health claim",
    "source_freshness": f"{fr.POLICY_VERSION}: registered import-run times only (row-change times rejected); "
        "Yahoo 24 h / NBA 7 days",
    "availability.status_raw": "raw inputs of the status class (Yahoo observation, identity row, NBA directory rows "
        "the canonical identity mapping can see, roster completeness, league, assessment instant = evidence cutoff); "
        "the validator re-derives the class from them",
    "yahoo_player_key": "Yahoo player key <game>.p.<id> of the predicted player (null only without a Yahoo id)",
}


def _instant(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _status_evidence(evidence: Any) -> dict[str, Any]:
    if not isinstance(evidence, Mapping):
        raise cap.CaptureError("status evidence block missing (availability.status_evidence)")
    return {name: evidence.get(name) for name in STATUS_EVIDENCE_FIELDS}


def _check_status_evidence(evidence: Any, cutoff: datetime | None) -> None:
    if not isinstance(evidence, Mapping):
        raise cap.CaptureError("status evidence block missing (availability.status_evidence)")
    missing = [name for name in STATUS_EVIDENCE_FIELDS if name not in evidence]
    if missing:
        raise cap.CaptureError(f"status evidence fields missing: {missing}")
    klass = evidence["class"]
    if klass not in ss.CLASSES:
        raise cap.CaptureError(f"status evidence class {klass!r} is not a canonical class")
    if evidence["policy_version"] != STATUS_POLICY_VERSION:
        raise cap.CaptureError(f"status evidence policy {evidence['policy_version']!r} != {STATUS_POLICY_VERSION}")
    if evidence["health_claim"] is not False:
        raise cap.CaptureError("status evidence never claims health (health_claim must be False)")
    if not isinstance(evidence["source"], str) or not evidence["source"].strip():
        raise cap.CaptureError("status evidence source missing")
    as_of = evidence["as_of"]
    if as_of is not None:
        stamp = _instant(as_of)
        if stamp is None:
            raise cap.CaptureError(f"status evidence as_of {as_of!r} is not a timezone-aware instant")
        if cutoff is None or stamp > cutoff:
            raise cap.CaptureError("status evidence as_of is after the evidence cutoff (future data)")
    if klass in _NEEDS_AS_OF and as_of is None:
        raise cap.CaptureError(f"{klass} requires the Yahoo import instant (as_of)")
    if klass == ss.EXPLICIT_STATUS and not (isinstance(evidence["status"], str) and evidence["status"].strip()):
        raise cap.CaptureError("EXPLICIT STATUS requires the Yahoo status code")
    if klass in (ss.MISSING_STATUS_EVIDENCE, ss.VERIFIED_NO_DESIGNATION) and evidence["status"] is not None:
        raise cap.CaptureError(f"{klass} cannot carry a status code")


def _iso(value: Any) -> Any:
    stamp = _instant(value)
    return stamp.isoformat() if stamp is not None else value


def _player_key(league_key: str, identity: Mapping[str, Any]) -> str | None:
    yahoo_id = ss._text(identity.get("yahoo_player_id"))
    if yahoo_id is None:
        return None
    if not yahoo_id.isdigit():
        raise cap.CaptureError(f"identity Yahoo player id {yahoo_id!r} is not numeric")
    match = _LEAGUE.fullmatch(league_key)
    return f"{match.group(1)}.p.{yahoo_id}"


def _status_inputs(*, league_key: str, observation: Mapping[str, Any] | None, identity: Mapping[str, Any],
        nba_players: Any, abbreviations: Mapping[str, str], rosters_complete: Any, assessed_at: Any) -> dict[str, Any]:
    """The raw inputs, reduced to what the canonical interpreter and identity mapping can depend on."""
    if not isinstance(identity, Mapping):
        raise cap.CaptureError("raw identity row missing: the status class is computed from raw inputs only")
    if observation is not None and (not isinstance(observation, Mapping)
            or not isinstance(observation.get("payload"), Mapping)):
        raise cap.CaptureError("raw Yahoo observation must be null or carry its payload")
    if not isinstance(rosters_complete, bool):
        raise cap.CaptureError("rosters_complete must be a boolean")
    ident = {name: identity.get(name) for name in _IDENTITY_FIELDS}
    nba_id = ss._text(ident["nba_player_id"])
    name_key = ss._name_key(str(ident.get("player_name") or ""))
    rows = sorted(({k: row.get(k) for k in ("nba_player_id", "player_name", "team_id", "team_abbreviation")}
        for row in nba_players or [] if (nba_id and ss._text(row.get("nba_player_id")) == nba_id)
        or ss._name_key(str(row.get("player_name") or "")) == name_key), key=lambda r: str(r["nba_player_id"]))
    teams = {str(r["team_id"]) for r in rows if r["team_id"] is not None}
    abbr = {str(k): v for k, v in dict(abbreviations or {}).items() if str(k) in teams}
    obs = None if observation is None else {"payload": copy.deepcopy(dict(observation["payload"])),
        "imported_at": observation.get("imported_at"), "league_key": observation.get("league_key")}
    payload = obs["payload"] if obs else {}
    key = _player_key(league_key, ident)
    observed_key = payload.get("player_key")
    if observed_key is not None and observed_key != key:
        raise cap.CaptureError(f"observation player key {observed_key!r} does not match the identity's {key!r}")
    return {"yahoo_player_key": key, "observation": obs,
        "observation_imported_at": _iso(obs.get("imported_at")) if obs else None,
        "raw_status": payload.get("status") if obs else None, "identity": ident, "nba_players": rows,
        "abbreviations": abbr, "rosters_complete": rosters_complete, "league_key": league_key,
        "assessed_at": _iso(assessed_at)}


def _assess(raw: Mapping[str, Any]) -> dict[str, Any]:
    return ss.assess_status(raw["observation"], identity=raw["identity"], nba_players=raw["nba_players"],
        abbreviations=raw["abbreviations"], assessed_at=raw["assessed_at"], rosters_complete=raw["rosters_complete"],
        league_key=raw["league_key"])


def _check_status_raw(record: Mapping[str, Any], evidence: Mapping[str, Any]) -> None:
    """DQ L2: re-derive the class from the stored raw fields and cross-check the denormalised ones."""
    raw = (record.get("availability") or {}).get("status_raw")
    if not isinstance(raw, Mapping) or set(raw) != set(STATUS_RAW_FIELDS):
        raise cap.CaptureError("availability.status_raw (raw status inputs) missing or malformed")
    if raw["league_key"] != record.get("league_key"):
        raise cap.CaptureError("status_raw league differs from the record league")
    if _instant(raw["assessed_at"]) is None or _instant(raw["assessed_at"]) != _instant(record.get("evidence_cutoff")):
        raise cap.CaptureError("status_raw assessed_at must be the record's evidence cutoff")
    obs = raw["observation"]
    if obs is not None and not (isinstance(obs, Mapping) and isinstance(obs.get("payload"), Mapping)):
        raise cap.CaptureError("status_raw observation malformed")
    if raw["observation_imported_at"] != (_iso(obs.get("imported_at")) if obs else None):
        raise cap.CaptureError("status_raw observation_imported_at differs from the raw observation")
    if raw["raw_status"] != ((obs or {}).get("payload") or {}).get("status"):
        raise cap.CaptureError("status_raw raw_status differs from the raw observation's status field")
    identity = raw["identity"]
    if not isinstance(identity, Mapping) or set(identity) != set(_IDENTITY_FIELDS):
        raise cap.CaptureError("status_raw identity malformed")
    if str(identity.get("nba_player_id")) != str(record.get("player_id")):
        raise cap.CaptureError("status_raw identity is not the predicted NBA player")
    expected_key = _player_key(str(record.get("league_key")), identity)
    if record.get("yahoo_player_key", ...) != expected_key or raw["yahoo_player_key"] != expected_key:
        raise cap.CaptureError(f"yahoo_player_key must be {expected_key!r} (league game + identity Yahoo id)")
    if expected_key is not None and not _PLAYER_KEY.fullmatch(expected_key):
        raise cap.CaptureError(f"yahoo_player_key {expected_key!r} malformed")
    observed_key = ((obs or {}).get("payload") or {}).get("player_key")
    if observed_key is not None and observed_key != expected_key:
        raise cap.CaptureError("observation player key differs from yahoo_player_key")
    try:
        derived = _assess(raw)
    except (ValueError, TypeError, AttributeError) as exc:
        raise cap.CaptureError(f"status class cannot be re-derived from the raw inputs: {exc}") from exc
    for name in STATUS_EVIDENCE_FIELDS + ("canonical", "identity_mapping"):
        if evidence.get(name) != derived.get(name):
            raise cap.CaptureError(f"status evidence {name} {evidence.get(name)!r} disagrees with the class "
                f"re-derived from the raw fields ({derived.get(name)!r})")


def validate_record3(record: Mapping[str, Any]) -> None:
    if not isinstance(record, Mapping) or record.get("schema_version") != SCHEMA_VERSION:
        found = record.get("schema_version") if isinstance(record, Mapping) else None
        raise cap.CaptureError(f"not a {SCHEMA_VERSION} record (schema {found!r})")
    league = record.get("league_key")
    if not isinstance(league, str) or not _LEAGUE.fullmatch(league):
        raise cap.CaptureError(f"league_key missing or malformed: {league!r}")
    base = copy.deepcopy(dict(record))
    base["schema_version"] = cap.SCHEMA_VERSION
    cap.validate_record(base)          # section-8 fields, identity, idempotency, classification, outcome pending
    if record.get("model_id") != cap.CHAMPION_MODEL and record.get("classification") == cap.GENUINE_PREGAME:
        raise cap.CaptureError("only the champion Model A can be GENUINE PREGAME")
    availability = record.get("availability")
    evidence = (availability or {}).get("status_evidence") if isinstance(availability, Mapping) else None
    _check_status_evidence(evidence, _instant(record.get("evidence_cutoff")))
    _check_status_raw(record, evidence)
    freshness = record.get("source_freshness")
    if not isinstance(freshness, Mapping) or freshness.get("policy_version") != fr.POLICY_VERSION:
        raise cap.CaptureError(f"source_freshness must be assessed with {fr.POLICY_VERSION}")
    semantics = record.get("field_semantics")
    if not isinstance(semantics, Mapping) or not str(semantics.get("source_freshness", "")).startswith(
            fr.POLICY_VERSION):
        raise cap.CaptureError("field_semantics.source_freshness must name the freshness policy")


def upgrade(record: Mapping[str, Any], *, league_key: Any, observation: Mapping[str, Any] | None = None,
        identity: Mapping[str, Any] | None = None, nba_players: Any = None,
        abbreviations: Mapping[str, str] | None = None, rosters_complete: Any = None,
        **refused: Any) -> dict[str, Any]:
    """A v3 record built from a v2 capture record plus the capture-time league and the RAW status inputs; the class
    is computed here through the canonical interpreter (DQ L2: never caller-supplied). The input is not modified;
    the result is validated."""
    if refused:
        raise cap.CaptureError(f"unsupported arguments {sorted(refused)}: the status class is computed from the raw "
            "Yahoo observation, identity and NBA directory rows - caller-supplied evidence is refused")
    if not isinstance(record, Mapping) or record.get("schema_version") != cap.SCHEMA_VERSION:
        raise cap.CaptureError(f"only {cap.SCHEMA_VERSION} records can be upgraded")
    if not isinstance(league_key, str) or not _LEAGUE.fullmatch(league_key):
        raise cap.CaptureError(f"league_key missing or malformed: {league_key!r}")
    raw = _status_inputs(league_key=league_key, observation=observation, identity=identity, nba_players=nba_players,
        abbreviations=abbreviations or {}, rosters_complete=rosters_complete, assessed_at=record.get("evidence_cutoff"))
    if str(raw["identity"].get("nba_player_id")) != str(record.get("player_id")):
        raise cap.CaptureError("raw identity row is not the predicted NBA player")
    try:
        evidence = _assess(raw)
    except ValueError as exc:
        raise cap.CaptureError(f"status class cannot be computed from the raw inputs: {exc}") from exc
    out = copy.deepcopy(dict(record))
    for name in ("sequence", "prev_record_sha256"):
        out.pop(name, None)
    out["schema_version"] = SCHEMA_VERSION
    out["league_key"] = league_key
    out["yahoo_player_key"] = raw["yahoo_player_key"]
    availability = dict(out.get("availability") or {})
    availability["status_evidence"] = {**_status_evidence(evidence), "canonical": evidence["canonical"],
        "identity_mapping": evidence["identity_mapping"]}
    availability["status_raw"] = raw
    out["availability"] = availability
    out["source_freshness"] = fr.assess(out.get("source_import_timestamps"), out.get("prediction_created_at"))
    out["field_semantics"] = {**dict(out.get("field_semantics") or {}), **FIELD_SEMANTICS}
    validate_record3(out)
    return out


def _refuse_foreign_store(path: Any) -> None:
    """Guardian G-M1: never append to (or re-head) a registered store or a store of another schema. Read-only check."""
    from pathlib import Path

    from app.learning import store_selection as sel
    target = Path(path)
    absolute = target.absolute().as_posix()
    for store_id, entry in sel.REGISTRY.items():
        registered = Path(entry.relative_path).as_posix()
        if absolute == registered or absolute.endswith("/" + registered):
            raise cap.CaptureError(f"{target} is the registered store {store_id}: a v3 writer never appends to it")
    head = target.with_name(target.name + ".head.json")
    if head.is_symlink() or target.is_symlink():
        raise cap.CaptureError(f"{target}: symlinked store or head refused")
    data = target.read_bytes() if target.is_file() else b""
    if data:
        digest = hashlib.sha256(data).hexdigest()
        for store_id, entry in sel.REGISTRY.items():
            if digest == entry.sha256:
                raise cap.CaptureError(f"{target} has the bytes of the registered store {store_id}: refused")
    if head.exists():
        try:
            head_doc = json.loads(head.read_text())
        except (OSError, ValueError) as exc:
            raise cap.CaptureError(f"{head}: unreadable head refused ({type(exc).__name__})") from exc
        if not isinstance(head_doc, Mapping) or head_doc.get("schema_version") != SCHEMA_VERSION:
            raise cap.CaptureError(f"{head}: head schema {head_doc.get('schema_version') if isinstance(head_doc, Mapping) else None!r} "
                f"is not {SCHEMA_VERSION}: refused")
    elif data:
        raise cap.CaptureError(f"{target} has records but no head: refused")
    for line in data.decode("utf-8", errors="replace").splitlines():
        try:
            version = (json.loads(line).get("record") or {}).get("schema_version")
        except (ValueError, AttributeError):
            version = None
        if version != SCHEMA_VERSION:
            raise cap.CaptureError(f"{target} holds a {version!r} record, not {SCHEMA_VERSION}: refused")


class CaptureStore3(cap.CaptureStore):
    """Same append-only hash chain, single-writer lock and duplicate refusal as CaptureStore; v3 records only, and
    never a registered or foreign-schema store (checked before the lock and again under it)."""

    def append_many(self, records):  # type: ignore[override]
        _refuse_foreign_store(self.path)
        return super().append_many(records)

    def _append_locked(self, records: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
        _refuse_foreign_store(self.path)
        ids: set[str] = set()
        keys: set[str] = set()
        count, previous = 0, snap.GENESIS
        for existing in self.records():
            ids.add(existing["prediction_id"])
            keys.add(existing.get("idempotency_key", ""))
            count += 1
            previous = hashlib.sha256(snap._canonical(existing)).hexdigest()
        written, lines = [], []
        for record in records:
            validate_record3(record)
            if record["prediction_id"] in ids:
                raise cap.CaptureError(f"prediction {record['prediction_id']} already exists: records are immutable")
            if record["idempotency_key"] in keys:
                raise cap.CaptureError(f"duplicate forecast {record['idempotency_key']}")
            ids.add(record["prediction_id"])
            keys.add(record["idempotency_key"])
            count += 1
            row = {**record, "sequence": count, "prev_record_sha256": previous}
            previous = hashlib.sha256(snap._canonical(row)).hexdigest()
            written.append(row)
            lines.append(json.dumps({"record": row, "sha256": previous}, sort_keys=True,
                separators=(",", ":")) + "\n")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as handle:
            handle.write("".join(lines))
            handle.flush()
            os.fsync(handle.fileno())
        tmp = self.head_path.with_name(self.head_path.name + ".tmp")
        tmp.write_text(json.dumps({"schema_version": SCHEMA_VERSION, "count": count, "last_sha256": previous},
            sort_keys=True) + "\n")
        os.replace(tmp, self.head_path)
        return written


__all__ = ["SCHEMA_VERSION", "PREVIOUS_SCHEMA_VERSIONS", "STATUS_POLICY_VERSION", "STATUS_EVIDENCE_FIELDS",
    "STATUS_RAW_FIELDS",
    "FIELD_SEMANTICS", "validate_record3", "upgrade", "CaptureStore3"]
