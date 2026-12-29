"""V2.3.3.2 Phase C - immutable prediction-store audit before any genuine evaluation (owner prompt section 8).

Every required check is run and reported (never short-circuited) so the audit document shows all failures at once;
`require_passed` then stops the evaluation on any failure. Integrity reuses the V2.3.3.1 contract
(`store_selection.select_store` for the file, `store_selection.verify_records` for in-memory records) - there is no
second chain implementation. Read-only: nothing is written, no database or provider is touched.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from app.learning import capture as cap
from app.learning import dataset as ds
from app.learning import store_selection as sel

AUDIT_VERSION = "v2332-store-audit-1"
EVALUABLE_STORE_IDS = ("v233-pregame-store-2",)
REQUIRED_CHECKS = ("registered store checksum", "complete hash chain", "record count", "unique prediction identity",
    "model artifact identity", "league identity", "player identity", "nba game identity", "team membership",
    "prediction timestamp", "evidence cutoff", "source timestamps", "tipoff timestamp", "prediction classification",
    "no double-counted player-game")
MAX_EXAMPLES = 5


class AuditFailed(RuntimeError):
    """At least one required store check failed; the evaluation must not run."""


def _instant(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


class _Check:
    def __init__(self, name: str):
        self.name = name
        self.failures: list[str] = []
        self.checked = 0

    def fail(self, text: str) -> None:
        self.failures.append(text)

    def result(self, detail: str = "") -> dict[str, Any]:
        return {"check": self.name, "passed": not self.failures, "checked": self.checked,
            "failures": len(self.failures), "examples": self.failures[:MAX_EXAMPLES], "detail": detail}


def audit(selected: Any, *, games: Sequence[Mapping[str, Any]], identities: Iterable[Mapping[str, Any]],
        league_key: Any, registry: Mapping[str, sel.ApprovedStore] = sel.REGISTRY) -> dict[str, Any]:
    records = list(getattr(selected, "records", None) or [])
    provenance = dict(getattr(selected, "provenance", None) or {})
    checks = {name: _Check(name) for name in REQUIRED_CHECKS}
    entry = registry.get(provenance.get("store_id"))

    c = checks["registered store checksum"]
    c.checked = 1
    if entry is None or not entry.approved:
        c.fail(f"store {provenance.get('store_id')!r} is not an approved registry store")
    else:
        for name, want in (("sha256", entry.sha256), ("count", entry.count),
                ("head_last_sha256", entry.head_last_sha256), ("schema_version", entry.schema_version),
                ("path", entry.relative_path)):
            if provenance.get(name) != want:
                c.fail(f"provenance {name} {provenance.get(name)!r} != registered {want!r}")

    c = checks["complete hash chain"]
    c.checked = len(records)
    if entry is None:
        c.fail("no registry entry to verify the chain against")
    else:
        try:
            sel.verify_records(records, entry)
        except sel.StoreSelectionError as exc:
            c.fail(str(exc))

    c = checks["record count"]
    c.checked = 1
    if entry is None or len(records) != entry.count or provenance.get("count") != len(records):
        c.fail(f"{len(records)} records; registered {entry.count if entry else None}; provenance "
            f"{provenance.get('count')}")

    c = checks["unique prediction identity"]
    ids: set[str] = set()
    keys: set[str] = set()
    for record in records:
        c.checked += 1
        pid = record.get("prediction_id")
        if pid in ids or record.get("idempotency_key") in keys:
            c.fail(f"duplicate prediction id / idempotency key {pid}")
        try:
            if pid != cap.prediction_identity(record) or record.get("idempotency_key") != cap.idempotency_key(record):
                c.fail(f"{pid}: identity does not re-derive from the record content")
        except (KeyError, TypeError, ValueError) as exc:
            c.fail(f"{pid}: identity not derivable ({type(exc).__name__})")
        ids.add(pid)
        keys.add(record.get("idempotency_key"))

    c = checks["no double-counted player-game"]
    seen: set[tuple[str, str, str]] = set()
    for record in records:
        c.checked += 1
        key = (str(record.get("model_id")), str(record.get("player_id")), str(record.get("nba_game_id")))
        if key in seen:
            c.fail(f"model/player/game {key} recorded twice")
        seen.add(key)

    c = checks["model artifact identity"]
    artifacts = provenance.get("artifacts") or {}
    for record in records:
        c.checked += 1
        model = str(record.get("model_id"))
        version = (artifacts.get(model) or {}).get("version")
        if version is None or record.get("model_artifact_version") != version:
            c.fail(f"{record.get('prediction_id')}: artifact {record.get('model_artifact_version')!r} != verified "
                f"{version!r}")
        if record.get("model_version") != sel.expected_model_version(model):
            c.fail(f"{record.get('prediction_id')}: model_version {record.get('model_version')!r}")

    c = checks["league identity"]
    c.checked = 1 + len(records)
    if league_key != ds.LEAGUE_KEY:
        c.fail(f"league {league_key!r} is not the approved league {ds.LEAGUE_KEY}")
    for record in records:
        if "league_key" in record and record["league_key"] != ds.LEAGUE_KEY:
            c.fail(f"{record.get('prediction_id')}: league {record['league_key']!r}")

    c = checks["player identity"]
    identity_count: dict[str, int] = {}
    for row in identities:
        player = str(row.get("nba_player_id"))
        identity_count[player] = identity_count.get(player, 0) + 1
    for player in sorted({str(r.get("player_id")) for r in records}):
        c.checked += 1
        if identity_count.get(player, 0) != 1:
            c.fail(f"player {player}: {identity_count.get(player, 0)} identity rows (exactly 1 required)")

    games_by_id: dict[str, list[Mapping[str, Any]]] = {}
    for game in games:
        games_by_id.setdefault(str(game.get("game_id")), []).append(game)
    c = checks["nba game identity"]
    t = checks["tipoff timestamp"]
    tipoffs: dict[str, str | None] = {}
    for game_id in sorted({str(r.get("nba_game_id")) for r in records}):
        c.checked += 1
        rows = games_by_id.get(game_id, [])
        if len(rows) != 1:
            c.fail(f"game {game_id}: {len(rows)} persisted schedule rows (exactly 1 required)")
            tipoffs[game_id] = None
            continue
        if not game_id.startswith(cap.REGULAR_SEASON_PREFIX):
            c.fail(f"game {game_id} is not a counting regular-season game")
        payload = dict(rows[0].get("source_payload") or {})
        payload["gameStatusText"] = ""          # the status may have moved on; the tipoff clock must still agree
        tip = cap.verify_tipoff(payload, str(rows[0].get("game_date"))[:10])
        tipoffs[game_id] = tip["tipoff_utc"] if tip["status"] == cap.VERIFIED else None
    for record in records:
        game_id = str(record.get("nba_game_id"))
        rows = games_by_id.get(game_id, [])
        if len(rows) == 1:
            game = rows[0]
            home, away = str(game.get("home_team_id")), str(game.get("away_team_id"))
            team, opp = str(record.get("team_id")), str(record.get("opponent_id"))
            expected = (home, away) if record.get("home") else (away, home)
            if (team, opp) != expected:
                c.fail(f"{record.get('prediction_id')}: team/opponent {team}/{opp} (home={record.get('home')}) do "
                    f"not match game {game_id} home {home} / away {away}")
        t.checked += 1
        recorded, source = _instant(record.get("scheduled_tipoff")), _instant(tipoffs.get(game_id))
        if recorded is None or source is None or recorded != source:
            t.fail(f"{record.get('prediction_id')}: recorded tipoff {record.get('scheduled_tipoff')} vs verified "
                f"source tipoff {tipoffs.get(game_id)}")

    c = checks["team membership"]
    for record in records:
        c.checked += 1
        if record.get("schema_version") in cap.LEGACY_SCHEMA_VERSIONS:
            c.fail(f"{record.get('prediction_id')}: legacy record without team-membership evidence")
        elif (record.get("team_membership") or {}).get("status") != cap.MEMBERSHIP_CONFIRMED:
            c.fail(f"{record.get('prediction_id')}: team membership "
                f"{(record.get('team_membership') or {}).get('status')!r}")

    p, e, s = checks["prediction timestamp"], checks["evidence cutoff"], checks["source timestamps"]
    for record in records:
        p.checked += 1
        e.checked += 1
        s.checked += 1
        created, cutoff = _instant(record.get("prediction_created_at")), _instant(record.get("evidence_cutoff"))
        tipoff = _instant(record.get("scheduled_tipoff"))
        pid = record.get("prediction_id")
        if created is None or tipoff is None or not created < tipoff:
            p.fail(f"{pid}: created {record.get('prediction_created_at')} is not before tipoff "
                f"{record.get('scheduled_tipoff')}")
        if cutoff is None or created is None or cutoff > created:
            e.fail(f"{pid}: evidence cutoff {record.get('evidence_cutoff')} after creation")
        stamps = record.get("source_import_timestamps") or {}
        if not stamps:
            s.fail(f"{pid}: no source timestamps")
        for name, value in sorted(stamps.items()):
            stamp = _instant(value)
            if stamp is None or cutoff is None or stamp > cutoff:
                s.fail(f"{pid}: source {name} at {value} is not at or before the evidence cutoff")

    c = checks["prediction classification"]
    for record in records:
        c.checked += 1
        model, klass = str(record.get("model_id")), record.get("classification")
        try:
            derived = cap.classify_existing(record)
        except Exception as exc:  # noqa: BLE001 - malformed record fails the check
            c.fail(f"{record.get('prediction_id')}: classification not derivable ({type(exc).__name__})")
            continue
        want = cap.GENUINE_PREGAME if model == cap.CHAMPION_MODEL else cap.SHADOW_PREDICTION
        if klass != derived or klass != want:
            c.fail(f"{record.get('prediction_id')}: model {model} stored {klass!r}, derived {derived!r}, "
                f"required {want!r}")

    results = [checks[name].result() for name in REQUIRED_CHECKS]
    counts = {"records": len(records),
        "genuine": sum(1 for r in records if r.get("classification") == cap.GENUINE_PREGAME),
        "shadow": sum(1 for r in records if r.get("classification") == cap.SHADOW_PREDICTION)}
    counts["other"] = counts["records"] - counts["genuine"] - counts["shadow"]
    return {"audit_version": AUDIT_VERSION, "passed": all(r["passed"] for r in results), "checks": results,
        "counts": counts, "league_key": league_key,
        "store": {"store_id": provenance.get("store_id"), "path": provenance.get("path"),
            "sha256": provenance.get("sha256"), "count": provenance.get("count"),
            "head_last_sha256": provenance.get("head_last_sha256"), "schema_version": provenance.get("schema_version"),
            "evidence_label": getattr(selected, "evidence_label", None)}}


def require_passed(result: Mapping[str, Any]) -> None:
    if not result.get("passed"):
        failed = [c["check"] for c in result.get("checks", []) if not c.get("passed")]
        raise AuditFailed(f"store audit failed: {', '.join(failed) or 'unknown'} - evaluation stopped")


def select_and_audit(store_id: Any, path: str | Path, *, root: str | Path,
        registry: Mapping[str, sel.ApprovedStore] = sel.REGISTRY, games: Sequence[Mapping[str, Any]],
        identities: Iterable[Mapping[str, Any]], league_key: Any) -> tuple[sel.SelectedStore, dict[str, Any]]:
    """Explicit selection (no newest/default fallback) then the audit; raises on either failure."""
    if registry is sel.REGISTRY and store_id not in EVALUABLE_STORE_IDS:
        raise sel.StoreSelectionError(f"store {store_id!r} is not evaluable in V2.3.3.2 (only {EVALUABLE_STORE_IDS})")
    chosen = sel.select_store(store_id, path, root=root, registry=registry)
    result = audit(chosen, games=games, identities=identities, league_key=league_key, registry=registry)
    require_passed(result)
    return chosen, result


__all__ = ["AUDIT_VERSION", "EVALUABLE_STORE_IDS", "REQUIRED_CHECKS", "AuditFailed", "audit", "require_passed",
    "select_and_audit"]
