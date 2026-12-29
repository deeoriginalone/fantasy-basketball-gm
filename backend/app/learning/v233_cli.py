"""V2.3.3 offline commands, dispatched from `app.learning.cli` (same bounded runner: RLIMIT_AS, wall time,
cancellation, atomic never-overwrite outputs, --out confined to LEARNING_OUT_ROOT). No database, network or scheduler.

    capture-pregame       Phase B: champion GENUINE PREGAME + challenger SHADOW records into an append-only store
    error-intelligence    Phase D/E/K: errors, segments, recurring patterns, root-cause and mistake records
    experiments           Phase L: the pre-registered experiments (14a), chronological, held-out W4-W8
    learning-cycle-v233   Phase F: steps 1-10 as one explicit offline run (never promotes)
    decision-diagnostics  Phase J: the two diagnostic cases from preserved scenario responses
    learning-summary      Phase M: one checksummed learning-summary.json for MODEL PERFORMANCE
"""

from __future__ import annotations

import hashlib
import json
import signal
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _inputs(args) -> dict[str, str]:
    out = {}
    for item in args.inputs or []:
        name, _, path = item.partition("=")
        if not name or not path:
            raise ValueError(f"--inputs entries are name=path, got {item!r}")
        out[name] = path
    return out


def _sha(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _residuals(predictions: list[dict[str, Any]]) -> dict[str, list[float]]:
    from app.learning import models as m
    out: dict[str, list[float]] = {}
    for p in predictions:
        if p.get("actual") is None or p.get("prediction") is None:
            continue
        r = p["actual"] - p["prediction"]
        out.setdefault(f"{p['model']}:{m.games_bucket(p['current_games'])}", []).append(r)
        out.setdefault(f"{p['model']}:*", []).append(r)
    return out


def membership_from_extract(extract: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """Fix Round 1 (DQ C2): Yahoo identity team + league availability status per NBA player id, with as-of times,
    from the read-only `player_identity_status` extract table. Ambiguous ids (more than one identity row) are left
    out, so those players are UNKNOWN TEAM MEMBERSHIP (never guessed)."""
    rows: dict[str, list[dict[str, Any]]] = {}
    for row in extract.get("player_identity_status") or []:
        if row.get("nba_player_id"):
            rows.setdefault(str(row["nba_player_id"]), []).append(row)
    membership = {}
    for player, found in rows.items():
        if len(found) != 1:
            continue
        row = found[0]
        membership[player] = {"team": row.get("team"), "as_of": row.get("identity_updated_at"),
            "status": row.get("yahoo_status"), "status_as_of": row.get("yahoo_status_imported_at"),
            "identity_status": row.get("identity_status"),
            "source": "player_identity.team/updated_at + players.source_payload status/imported_at (league "
                "478.l.50505), read-only extract"}
    abbrev = {str(t["nba_team_id"]): str(t["abbreviation"]) for t in extract.get("nba_teams") or []
        if t.get("nba_team_id") and t.get("abbreviation")}
    return membership, abbrev


def capture_pregame(args, *, json_bytes, load, resolve_out, dataset, created_at, refused) -> dict[str, bytes]:
    from app.learning import artifacts as art
    from app.learning import backtest as bt
    from app.learning import capture as cap
    if args.created_at:
        raise refused("capture-pregame always uses the real clock: --created-at is not accepted")
    if not args.store or not args.evidence_cutoff or not args.backtest:
        raise refused("capture-pregame needs --store, --evidence-cutoff and --backtest")
    store_path = resolve_out(args.store, "--store")
    extract, data = dataset(args)
    result = load(args.backtest)
    selected = bt.selected_from_json(result["windows"][-1]["selected"])
    versions = {}
    if args.artifacts_dir:
        for path in sorted(Path(args.artifacts_dir).glob("*_*.json")):
            if path.name.startswith(("artifact-build", "perf-")):
                continue
            doc = art.load_artifact(path)
            versions[doc["name"]] = f"{doc['version']}@sha256:{doc['sha256'][:16]}"
    residuals = _residuals(load(args.predictions_file)) if args.predictions_file else None
    dates = set(args.game_dates or [])
    schedule = [row for row in extract.get("schedule_tipoff", []) if str(row["game_date"])[:10] in dates
        and not str(row.get("game_status") or "").lower().startswith("final")]
    settings = extract.get("league_settings") or [{}]
    if "player_identity_status" not in extract:
        raise refused("capture-pregame (schema v233-pregame-capture-2) needs the player_identity_status extract table "
            "(Fix Round 1 extract)")
    membership, abbrev = membership_from_extract(extract)
    now = datetime.now(timezone.utc).isoformat()
    records = cap.capture_predictions(data, schedule, created_at=now, evidence_cutoff=args.evidence_cutoff,
        models=tuple(args.models), selected=selected, residuals=residuals,
        global_sources={"league_settings": str(settings[0].get("imported_at"))} if settings[0].get("imported_at")
            else None, artifact_versions=versions, membership=membership, team_abbrev=abbrev)
    blocked = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM, signal.SIGALRM})
    try:
        written = cap.CaptureStore(store_path).append_many(records)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, blocked)
    verified = sum(1 for _ in cap.CaptureStore(store_path).records())
    summary = cap.summarize_capture(written)
    late = sorted({reason for r in written for reason in r["classification_reasons"]})
    return {"capture-summary.json": json_bytes({**summary, "store": store_path.name, "store_records_verified":
        verified, "evidence_cutoff": args.evidence_cutoff, "capture_clock": "real UTC clock at run time",
        "input_version": data.input_version, "backtest_input_version": result["input_version"],
        "challenger_parameters": "V2.3.2 W8 selections (frozen; no tuning at capture time)",
        "artifact_versions": versions, "schedule_games": len(schedule), "game_dates": sorted(dates),
        "late_or_invalid_reasons": late, "schema_version": cap.SCHEMA_VERSION,
        "membership": {"players_with_identity": len(membership), "by_status": _count(
            r["team_membership"]["status"] for r in written)},
        "outcomes": "not observed: an NBA refresh is required and not authorized"})}


def _count(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in values:
        out[str(v)] = out.get(str(v), 0) + 1
    return dict(sorted(out.items()))


def error_intelligence(args, *, json_bytes, load, resolve_out, dataset, created_at, refused) -> dict[str, bytes]:
    from app.learning import error_intelligence as ei
    from app.learning import root_cause as rc
    from app.learning import taxonomy as tx
    if not args.backtest or not args.predictions_file:
        raise refused("error-intelligence needs --backtest and --predictions-file")
    _extract, data = dataset(args)
    result = load(args.backtest)
    if data.input_version != result["input_version"]:
        raise refused("the extract is not the one the backtest was run on (input_version differs)")
    rows = ei.rows_from_backtest(load(args.predictions_file), data, result["config"]["evaluation_windows"])
    report = ei.analyze(rows, seed=result["config"]["seed"],
        source={"file": Path(args.predictions_file).name, "sha256": _sha(args.predictions_file)})
    causes = rc.root_causes(report)
    files = _inputs(args)
    experiments_doc = load(files["experiments"]) if "experiments" in files else None  # Fix Round 1 (QA F3) links
    mistakes = tx.prediction_mistakes(report, causes, experiments=experiments_doc)
    if experiments_doc is not None:
        report = {**report, "linked_experiments_source": {"file": Path(files["experiments"]).name,
            "sha256": _sha(files["experiments"])}}
    return {"error-intelligence.json": json_bytes({**report, "input_version": data.input_version,
        "label": "HISTORICAL BACKTEST (BACKTEST REPLAY predictions, W4-W8)"}),
        "root-causes.json": json_bytes({"records": causes}),
        "mistakes.json": json_bytes({"records": mistakes, "summary": tx.summarize(mistakes)})}


def experiments(args, *, json_bytes, load, resolve_out, dataset, created_at, refused) -> dict[str, bytes]:
    from app.learning import experiments as ex
    if not args.preregistration or not args.backtest or not args.predictions_file:
        raise refused("experiments needs --preregistration, --backtest and --predictions-file")
    prereg = Path(args.preregistration)
    expected = ex.PREREGISTRATION_SHA256
    if expected and _sha(prereg) != expected:
        raise refused(f"pre-registration {prereg.name} sha256 differs from the recorded value")
    _extract, data = dataset(args)
    result = load(args.backtest)
    if data.input_version != result["input_version"]:
        raise refused("the extract is not the one the backtest was run on (input_version differs)")
    report = ex.run_all(data, result, load(args.predictions_file))
    return {"experiments.json": json_bytes({**report, "preregistration_sha256": _sha(prereg)})}


def champion_challenger(args, *, json_bytes, load, resolve_out, dataset, created_at, refused) -> dict[str, bytes]:
    from app.learning import champion_challenger as cc
    if not args.backtest or not args.predictions_file or not args.perf or len(args.repro) < 2:
        raise refused("champion-challenger-v233 needs --backtest, --predictions-file, --perf and two --repro files")
    files = _inputs(args)
    report = cc.report(load(args.backtest), load(args.predictions_file), performance=load(args.perf),
        reproducibility_hashes=[_sha(p) for p in args.repro],
        experiments=load(files["experiments"]) if "experiments" in files else None)
    report["sources"] = {name: {"file": Path(path).name, "sha256": _sha(path)} for name, path in
        {"backtest": args.backtest, "predictions": args.predictions_file, "perf": args.perf, **files}.items()}
    return {"champion-challenger.json": json_bytes(report)}


def learning_cycle(args, *, json_bytes, load, resolve_out, dataset, created_at, refused) -> dict[str, bytes]:
    from app.learning import learning_cycle as lc
    files = _inputs(args)
    loaded = {name: load(path) for name, path in files.items()}
    sources = {name: {"file": Path(path).name, "sha256": _sha(path)} for name, path in files.items()}
    store = None
    if args.store:
        from app.learning import capture as cap
        store = list(cap.CaptureStore(resolve_out(args.store, "--store")).records())
    return {"learning-cycle-v233.json": json_bytes(lc.run_cycle(loaded, store, sources=sources))}


def decision_diagnostics(args, *, json_bytes, load, resolve_out, dataset, created_at, refused) -> dict[str, bytes]:
    from app.learning import diagnostics as dg
    files = _inputs(args)
    extract, data = dataset(args)
    store = None
    if args.store:
        from app.learning import capture as cap
        store = list(cap.CaptureStore(resolve_out(args.store, "--store")).records())
    report = dg.diagnose_cases(data, extract, {name: load(path) for name, path in files.items()},
        backtest=load(args.backtest) if args.backtest else None, store=store)
    report["sources"] = {name: {"file": Path(path).name, "sha256": _sha(path)} for name, path in files.items()}
    return {"decision-diagnostics.json": json_bytes(report)}


def learning_summary(args, *, json_bytes, load, resolve_out, dataset, created_at, refused) -> dict[str, bytes]:
    from app.learning import learning_summary as ls
    files = _inputs(args)
    loaded = {name: load(path) for name, path in files.items()}
    store = None
    if args.store:
        from app.learning import capture as cap
        store = list(cap.CaptureStore(resolve_out(args.store, "--store")).records())
    # Fix Round 1 (DQ #10): each source records its modification time; the validator requires created_at >= them
    sources = {name: {"file": Path(path).name, "sha256": _sha(path), "modified_at": datetime.fromtimestamp(
        Path(path).stat().st_mtime, timezone.utc).isoformat()} for name, path in files.items()}
    doc = ls.build_learning_summary(loaded, store, created_at=created_at(args), sources=sources)
    return {ls.SUMMARY_FILE: ls.summary_bytes(doc)}


__all__ = ["capture_pregame", "error_intelligence", "experiments", "champion_challenger", "learning_cycle", "decision_diagnostics",
    "learning_summary"]
