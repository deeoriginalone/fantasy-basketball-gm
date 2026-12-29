"""V2.3.3.1 offline commands (explicit local runs only; no scheduler, network, database or provider refresh).

    python -m app.learning.v2331_cli <command> --out DIR --root REPO --extract DIR [...]

    select-store        Phase C: explicit selection + verification of one registered store; prints its provenance
    reassess-store      Phases A/B: versioned freshness + Yahoo status-semantics re-assessment of a selected store
                        (the store is read only; the assessment is a separate output that names the store checksum)
    evaluate            Phases D-H: genuine evaluation workflow + out-of-sample pattern persistence (no promotion)
    learning-summary    Phase J: the checksummed learning-summary.json with the genuine evaluation block

The bounded runner of `app.learning.cli` is reused unchanged (RLIMIT_AS, wall-time alarm, SIGINT/SIGTERM
cancellation, atomic never-overwrite outputs confined to LEARNING_OUT_ROOT, perf-<command>.json with peak RSS).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import resource
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.learning import cli as base

EXTRACT_FILES = ("games", "logs_from_2026_12_28", "league", "league_settings", "teams", "roster_imports",
    "yahoo_players", "player_identity", "players_nba", "nba_teams", "import_runs")
# Fix Round 1 (DQ F3): runs/store2-reassessment-1 (defective) and -2 both carry "v2331-store-reassessment-1";
# later re-assessments are distinguishable by version as well as by checksum.
ASSESSMENT_VERSION = "v2331-store-reassessment-2"


def _sha(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _extract(args) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    if not args.extract:
        raise base.Refused("--extract is required")
    root = Path(args.extract)
    tables, files = {}, {}
    for name in EXTRACT_FILES:
        path = root / f"{name}.json"
        if not path.is_file() or path.is_symlink():
            raise base.Refused(f"extract table {name}.json is missing")
        tables[name] = json.loads(path.read_text())
        files[f"{name}.json"] = _sha(path)
    finished = (root / "read-finished-at.txt").read_text().strip()
    started = (root / "read-started-at.txt").read_text().strip()
    snapshot = (root / "transaction-snapshot.txt").read_text().strip()
    return tables, {"directory": root.name, "files": files, "read_started_at": started,
        "read_finished_at": finished, "transaction": json.loads(snapshot),
        "source": "development-preview DB (fbgm_preview), one REPEATABLE READ READ ONLY transaction"}


def _select(args):
    from app.learning import store_selection as sel
    if not args.store_id or not args.store_path or not args.root:
        raise base.Refused("--store-id, --store-path and --root are required (explicit selection only)")
    return sel.select_store(args.store_id, args.store_path, root=args.root)


def cmd_select_store(args) -> dict[str, bytes]:
    chosen = _select(args)
    return {"store-selection.json": base._json_bytes({"provenance": chosen.provenance,
        "selected_at": datetime.now(timezone.utc).isoformat(), "fallback": "none - any failure refuses"})}


def _count(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in values:
        out[str(v)] = out.get(str(v), 0) + 1
    return dict(sorted(out.items()))


def cmd_reassess_store(args) -> dict[str, bytes]:
    from app.learning import freshness as fr
    from app.learning import status_semantics as ss
    chosen = _select(args)
    tables, manifest = _extract(args)
    identities: dict[str, list[dict[str, Any]]] = {}
    for row in tables["player_identity"]:
        identities.setdefault(str(row["nba_player_id"]), []).append(row)
    observations = {str(row["player_identity_id"]): {"payload": row.get("source_payload"),
        "imported_at": row.get("imported_at")} for row in tables["yahoo_players"]}
    abbreviations = {str(t["nba_team_id"]): str(t["abbreviation"]) for t in tables["nba_teams"]}
    league = (tables["league"] or [{}])[0]
    settings = (tables["league_settings"] or [{}])[0]
    rosters = {str(r["team_key"]): r["imported_at"] for r in tables["roster_imports"]}
    rows, cache = [], {}
    for record in chosen.records:
        created = record["prediction_created_at"]
        if created not in cache:
            cache[created] = ss.rosters_current(league_imported_at=league.get("imported_at"),
                settings_imported_at=settings.get("imported_at"), teams=tables["teams"], rosters=rosters, at=created)
        complete, roster_detail = cache[created]
        found = identities.get(str(record["player_id"]), [])
        if len(found) != 1:
            status = {"policy_version": ss.POLICY_VERSION, "class": ss.UNVERIFIED_IDENTITY, "status": None,
                "as_of": None, "source": ss.SOURCE, "health_claim": False,
                "reason": f"{len(found)} identity rows for NBA player {record['player_id']} (exactly one required)"}
        else:
            identity = found[0]
            status = ss.assess_status(observations.get(str(identity["id"])), identity=identity,
                nba_players=tables["players_nba"], abbreviations=abbreviations, assessed_at=created,
                rosters_complete=complete)
        fresh = fr.assess(record.get("source_import_timestamps"), created)
        rows.append({"prediction_id": record["prediction_id"], "model_id": record["model_id"],
            "classification": record["classification"], "player_id": record["player_id"],
            "stored_yahoo_status": (record.get("availability") or {}).get("yahoo_status"),
            "stored_source_freshness": (record.get("source_freshness") or {}).get("state"),
            "source_freshness": fresh, "status": status})
    a_rows = [r for r in rows if r["model_id"] == "A"]
    a_null = [r for r in a_rows if r["stored_yahoo_status"] is None]
    doc = {"assessment_version": ASSESSMENT_VERSION, "freshness_policy": fr.POLICY_VERSION,
        "status_policy": ss.POLICY_VERSION, "store": chosen.provenance, "extract": manifest,
        "store_modified": False, "note": "Separate versioned assessment. The prediction store is read only and "
            "unchanged; its records keep their original V2.3.3 fields.",
        "rosters_complete_at_capture": {k: {"complete": v[0], **v[1]} for k, v in cache.items()},
        "summary": {
            "records": len(rows),
            "freshness_by_model": {m: _count(r["source_freshness"]["state"] for r in rows if r["model_id"] == m)
                for m in sorted({r["model_id"] for r in rows})},
            "stored_freshness_A": _count(r["stored_source_freshness"] for r in a_rows),
            "status_class_A": _count(r["status"]["class"] for r in a_rows),
            "stored_null_status_A": len(a_null),
            "stored_null_status_A_reclassified": _count(r["status"]["class"] for r in a_null),
            "stored_explicit_status_A_reclassified": _count(f"{r['stored_yahoo_status']} -> {r['status']['class']}"
                for r in a_rows if r["stored_yahoo_status"] is not None)},
        "rows": rows}
    return {"store-reassessment.json": base._json_bytes(doc)}


def _evaluate(args):
    from app.learning import dataset as ds
    from app.learning import genuine_evaluation as ge
    chosen = _select(args)
    tables, manifest = _extract(args)
    fields = ds.scoring_fields_from_settings((tables["league_settings"] or [{}])[0].get("scoring_settings") or {})
    if not fields:
        raise base.Refused("league scoring settings missing from the extract")
    version = hashlib.sha256((manifest["files"]["games.json"] + manifest["files"]["logs_from_2026_12_28.json"])
        .encode()).hexdigest()
    result = ge.evaluate(chosen, tables["games"], tables["logs_from_2026_12_28"], fields,
        observed_at=manifest["read_finished_at"], result_input_version=version)
    games = tables["games"]
    pattern_rows = []
    for row in result["rows"]:
        if row["model_id"] == ge.CHAMPION and row["bucket"] == ge.EVALUATED:
            record = next(r for r in chosen.records if r["prediction_id"] == row["prediction_id"])
            pattern_rows.append({**row, "opponent_id": record.get("opponent_id"),
                "rest_days": ge.rest_days(games, record.get("team_id"), record["nba_game_date"]),
                "recent_delta": None})
    persistence = ge.pattern_persistence(pattern_rows)
    return chosen, manifest, result, persistence


def cmd_evaluate(args) -> dict[str, bytes]:
    from app.learning import genuine_evaluation as ge
    _chosen, manifest, result, persistence = _evaluate(args)
    result = {k: v for k, v in result.items() if k != "observations"}
    result["extract"] = manifest
    persistence["evidence"] = ("GENUINE PREGAME evaluated Model A rows only; recent-form input not recorded on "
        "store-2 records (recent_performance segment UNAVAILABLE until a future capture records it)")
    return {"genuine-evaluation.json": base._json_bytes(result),
        "pattern-persistence.json": base._json_bytes({**persistence, "store": result["store"],
            "rows_tested": result["genuine_evaluated"], "policy": ge.POLICY_VERSION})}


def cmd_learning_summary(args) -> dict[str, bytes]:
    from app.learning import learning_summary as ls
    if not args.evaluation:
        raise base.Refused("--evaluation (genuine-evaluation.json) is required")
    chosen = _select(args)
    evaluation = json.loads(Path(args.evaluation).read_text())
    if evaluation.get("store", {}).get("sha256") != chosen.provenance["sha256"]:
        raise base.Refused("the evaluation was not produced from the selected store")
    files = {}
    for item in args.inputs or []:
        name, _, path = item.partition("=")
        if not name or not path:
            raise base.Refused(f"--inputs entries are name=path, got {item!r}")
        files[name] = path
    loaded = {name: json.loads(Path(path).read_text()) for name, path in files.items()}
    sources = {name: {"file": Path(path).name, "sha256": _sha(path), "modified_at": datetime.fromtimestamp(
        Path(path).stat().st_mtime, timezone.utc).isoformat()} for name, path in files.items()}
    sources["genuine-evaluation"] = {"file": Path(args.evaluation).name, "sha256": _sha(args.evaluation),
        "modified_at": datetime.fromtimestamp(Path(args.evaluation).stat().st_mtime, timezone.utc).isoformat()}
    block = {"store_id": chosen.provenance["store_id"], "store_path": chosen.provenance["path"],
        "store_sha256": chosen.provenance["sha256"], "label": evaluation["label"],
        "evaluation_cutoff": evaluation["observed_at"], "genuine_recorded": evaluation["genuine_recorded"],
        "genuine_evaluated": evaluation["genuine_evaluated"], "genuine_pending": evaluation["genuine_pending"],
        "genuine_excluded": evaluation["genuine_excluded"],
        "genuine_participation_only": evaluation["genuine_participation_only"]}
    doc = ls.build_learning_summary(loaded, chosen.records, created_at=base._created_at(args), sources=sources,
        evaluation=block)
    return {ls.SUMMARY_FILE: ls.summary_bytes(doc)}


COMMANDS = {"select-store": cmd_select_store, "reassess-store": cmd_reassess_store, "evaluate": cmd_evaluate,
    "learning-summary": cmd_learning_summary}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.learning.v2331_cli")
    p.add_argument("command", choices=sorted(COMMANDS))
    p.add_argument("--out", required=True)
    p.add_argument("--root", help="repository root the store registry paths are relative to")
    p.add_argument("--store-id")
    p.add_argument("--store-path")
    p.add_argument("--extract")
    p.add_argument("--evaluation")
    p.add_argument("--inputs", nargs="*", default=[])
    p.add_argument("--created-at")
    p.add_argument("--wall-seconds", type=float, default=base.DEFAULT_WALL_SECONDS)
    p.add_argument("--address-space-bytes", type=int, default=base.ADDRESS_SPACE_LIMIT)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    start_wall, start_cpu = time.perf_counter(), time.process_time()
    try:
        out = base._resolve_out(args.out)
    except base.Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    perf_path = out / f"perf-{args.command}.json"
    if perf_path.exists():
        print(f"refused: {perf_path} already exists: outputs are never overwritten", file=sys.stderr)
        return 2
    _soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    limit = args.address_space_bytes if hard == resource.RLIM_INFINITY else min(args.address_space_bytes, hard)
    resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGALRM):
        signal.signal(sig, base._raise_cancel)
    signal.setitimer(signal.ITIMER_REAL, args.wall_seconds)
    status, code = "completed", 0
    try:
        outputs = COMMANDS[args.command](args)
        signal.setitimer(signal.ITIMER_REAL, 0)
        blocked = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM})
        try:
            existing = [name for name in outputs if (out / name).exists()]
            if existing:
                raise base.Refused(f"{existing} already exists: outputs are never overwritten")
            for name, data in outputs.items():
                base.atomic_write_bytes(out / name, lambda data=data: data)
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, blocked)
    except base.Cancelled as exc:
        status, code = f"cancelled: {exc}", 3
    except MemoryError:
        status, code = "cancelled: address-space limit reached", 4
    except (base.Refused, ValueError) as exc:
        status, code = f"refused: {type(exc).__name__}: {exc}", 2
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    if code:
        print(status, file=sys.stderr)
    perf = base._perf(start_wall, start_cpu, status, args.command)
    base.atomic_write_bytes(perf_path, lambda: base._json_bytes(perf))
    print(json.dumps({"status": status, "wall_seconds": perf["wall_seconds"], "peak_rss_bytes": perf["peak_rss_bytes"],
        "outputs": sorted(p.name for p in out.iterdir())}))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
