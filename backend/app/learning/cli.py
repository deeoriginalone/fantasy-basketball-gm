"""Offline command line for the V2.3.2 learning engine (explicit runs only; no scheduler, network or database).

    python -m app.learning.cli <command> --extract DIR --out DIR [...]

Bounded execution: RLIMIT_AS address-space cap (default 1.5 GiB), a wall-time limit (SIGALRM), SIGINT/SIGTERM
cancellation; every output is written to a temp file and atomically linked into place only when complete, so a
cancelled run leaves no partial artifact, and an existing output is never overwritten. `--out` must resolve inside
LEARNING_OUT_ROOT (default /out). Each run writes perf-<command>.json (wall, CPU, peak RSS).
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import signal
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ADDRESS_SPACE_LIMIT = int(1.5 * 2 ** 30)
DEFAULT_WALL_SECONDS = 600.0


class Cancelled(Exception):
    pass


class Refused(Exception):
    pass


def _raise_cancel(signum, _frame):
    raise Cancelled(f"cancelled by signal {signal.Signals(signum).name}")


def atomic_write_bytes(target: Path, producer: Callable[[], bytes]) -> Path:
    """Write producer() to target via a temp file + hard link: no partial file, never an overwrite."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".tmp-", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(producer())
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(tmp, target)
        except FileExistsError:
            raise Refused(f"{target} already exists: outputs are never overwritten") from None
    finally:
        os.unlink(tmp)
    return target


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, indent=1, ensure_ascii=True, allow_nan=False, default=str).encode() + b"\n"


def _resolve_out(out: str, flag: str = "--out") -> Path:
    root = Path(os.environ.get("LEARNING_OUT_ROOT", "/out")).resolve()
    path = Path(out).resolve()
    if path != root and root not in path.parents:
        raise Refused(f"{flag} {path} is outside the allowed local output root {root}")
    return path


def _resolve_registry(registry: str | None) -> Path:
    """--registry is confined to LEARNING_OUT_ROOT exactly like --out (G2)."""
    if not registry:
        raise Refused("--registry is required")
    return _resolve_out(registry, "--registry")


def _created_at(args) -> str:
    """--created-at defaults to the real UTC time of this run; reproducibility runs pass it explicitly (G5/D1)."""
    return args.created_at or datetime.now(timezone.utc).isoformat(timespec="seconds")


def _perf(start_wall: float, start_cpu: float, status: str, command: str) -> dict[str, Any]:
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return {"command": command, "status": status, "wall_seconds": round(time.perf_counter() - start_wall, 3),
        "cpu_seconds": round(time.process_time() - start_cpu, 3), "peak_rss_bytes": usage.ru_maxrss * 1024,
        "address_space_limit_bytes": resource.getrlimit(resource.RLIMIT_AS)[0], "single_process": True,
        "pid": os.getpid(), "python": sys.version.split()[0]}


# ---------------------------------------------------------------- commands

def _dataset(args):
    from app.learning import dataset as ds
    extract = ds.load_extract(args.extract)
    return extract, ds.build_dataset(extract)


def _config(args):
    from app.learning import backtest as bt
    if getattr(args, "config_json", None):
        return bt.config_from_json(json.loads(Path(args.config_json).read_text()))
    return bt.PREREGISTERED


def _as_of(extract) -> str:
    stamps = [str(r.get("imported_at")) for r in extract.get("logs", []) if r.get("imported_at")]
    return max(stamps) if stamps else "unknown"


def cmd_extract_check(args) -> dict[str, bytes]:
    import hashlib
    from collections import Counter
    extract, data = _dataset(args)
    files = {}
    source = Path(args.extract)
    if source.is_dir():
        files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(source.glob("*.json"))}
    counted = Counter(r.player_id for r in data.rows)
    leak_rows = extract.get("current_gp_leakage_check_only", [])
    more_logs = sorted(str(r["nba_player_id"]) for r in leak_rows
        if counted.get(str(r["nba_player_id"]), 0) > int(r.get("games_played") or 0))
    report = {"rows": len(data.rows), "players": len(data.by_player), "games_with_logs": len(data.by_game),
        "schedule_games": len(data.games), "final_counting_games": sum(1 for g in data.games.values() if g.final and g.counts),
        "exclusions": dict(sorted(data.exclusions.items())), "fp_missing": sum(1 for r in data.rows if r.fp is None),
        "prior_players": len(data.prior), "fields": data.fields, "input_version": data.input_version,
        "first_game": min((r.game_date for r in data.rows), default=None),
        "last_game": max((r.game_date for r in data.rows), default=None), "data_as_of": _as_of(extract),
        "table_rows": {k: len(v) for k, v in sorted(extract.items())}, "file_sha256": files,
        "leakage_reference": {"note": "2026-27 aggregates are read ONLY here, never as a model input",
            "players": len(leak_rows), "players_with_more_logs_than_aggregate_gp": len(more_logs)}}
    return {"extract-check.json": _json_bytes(report)}


def cmd_backtest(args) -> dict[str, bytes]:
    from app.learning import backtest as bt
    _extract, data = _dataset(args)
    result = bt.run_backtest(data, _config(args), keep_predictions=bool(args.predictions))
    predictions = result.pop("predictions", None)
    out = {"backtest.json": _json_bytes(result)}
    if predictions is not None:
        out["backtest-predictions.json"] = _json_bytes(predictions)
    return out


def _load(path) -> Any:
    return json.loads(Path(path).read_text())


def cmd_verdict(args) -> dict[str, bytes]:
    from app.learning import champion as ch
    result = _load(args.backtest)
    perf = _load(args.perf)
    hashes = [__import__("hashlib").sha256(Path(p).read_bytes()).hexdigest() for p in args.repro]
    reproducible = len(hashes) >= 2 and len(set(hashes)) == 1
    performance = {"wall_seconds": perf["wall_seconds"], "peak_rss_bytes": perf["peak_rss_bytes"],
        "single_process": perf.get("single_process", False)}
    evaluations = [ch.evaluate(result["comparisons"][name], leakage_passed=result["leakage_audit"]["passed"],
        performance=performance, reproducible=reproducible, decision_validation=None)
        for name in ("B", "C", "D", "E")]
    overall = ch.overall_verdict(evaluations)
    return {"verdict.json": _json_bytes({"overall": overall, "evaluations": evaluations,
        "reproducibility": {"sha256": hashes, "byte_identical": reproducible}, "performance": performance,
        "matchup_model": "MATCHUP MODEL NOT VALIDATED" if not any(e["model"] == "E" and e["status"] in
            (ch.PENDING, ch.ELIGIBLE) for e in evaluations) else "MATCHUP MODEL PENDING VALIDATION"})}


def cmd_drift(args) -> dict[str, bytes]:
    from app.learning import drift as dr
    result = _load(args.backtest)
    return {"drift.json": _json_bytes({"champion": "A", "report": dr.drift_report(result["drift_inputs"]),
        "rule": "vs mean MAE of all preceding windows; DEGRADED never changes the champion"})}


def _evidence_imported_at(data, cutoff_text: str, player_id: str, model: str, cache: dict) -> str | None:
    """Latest real imported_at among the rows a prediction at this cutoff could read: the player's logs before the
    cutoff and his 2025-26 prior; Model E also reads every team's pre-cutoff logs (opponent factors)."""
    from datetime import date as _date
    from app.learning import models as m
    cutoff = _date.fromisoformat(cutoff_text)
    key = (player_id, cutoff_text, model == "E")
    if key not in cache:
        stamps = [r.imported_at for r in m.history(data, player_id, cutoff) if r.imported_at is not None]
        prior = data.prior.get(player_id)
        if prior is not None and prior.imported_at is not None:
            stamps.append(prior.imported_at)
        if model == "E":
            glob = ("*", cutoff_text)
            if glob not in cache:
                cache[glob] = max((r.imported_at for r in data.rows if r.game_date < cutoff and r.imported_at),
                    default=None)
            if cache[glob] is not None:
                stamps.append(cache[glob])
        cache[key] = max(stamps).isoformat() if stamps else None
    return cache[key]


def cmd_replay_snapshots(args) -> dict[str, bytes]:
    from datetime import datetime, timezone
    from app.learning import snapshots as snap
    result = _load(args.backtest)
    if not args.predictions_file:
        raise Refused("--predictions-file is required")
    if not args.extract:
        raise Refused("--extract is required (real source imported_at of the replayed evidence)")
    _extract, data = _dataset(args)
    if data.input_version != result["input_version"]:
        raise Refused("the extract is not the one the backtest was run on (input_version differs)")
    predictions = _load(args.predictions_file)
    replay_created_at = args.replay_created_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    eval_windows = set(result["config"]["evaluation_windows"])
    records, cache = [], {}
    for p in predictions:
        if p["window"] not in eval_windows or p["model"] not in args.models:
            continue
        sel = result["windows"][p["window"] - 1]["selected"]
        params = sel.get(p["model"]) if p["model"] != "A" else {}
        record = snap.replay_snapshot(p, params=params, input_version=result["input_version"],
            replay_created_at=replay_created_at,
            source_imported_at=_evidence_imported_at(data, p["cutoff"], p["player_id"], p["model"], cache))
        snap.validate(record)
        records.append(record)
    out_path = Path(args.out) / "snapshots.jsonl"
    if out_path.exists():
        raise Refused(f"{out_path} exists")
    tmp_dir = Path(tempfile.mkdtemp(dir=args.out, prefix=".tmp-snap-"))
    try:
        store = snap.SnapshotStore(tmp_dir / "snapshots.jsonl")
        store.append_many(records)
        data_bytes = (tmp_dir / "snapshots.jsonl").read_bytes()
        head_bytes = store.head_path.read_bytes()
        verified = sum(1 for _ in store.records())
    finally:
        for p in tmp_dir.iterdir():
            p.unlink()
        tmp_dir.rmdir()
    states: dict[str, int] = {}
    for record in records:
        states[record.data_quality["state"]] = states.get(record.data_quality["state"], 0) + 1
    return {"snapshots.jsonl": data_bytes, "snapshots.jsonl.head.json": head_bytes,
        "snapshots-summary.json": _json_bytes({"records": len(records), "verified": verified,
            "chain_verified": True, "kind": snap.BACKTEST_REPLAY, "models": sorted(args.models),
            "schema_version": snap.SCHEMA_VERSION, "replay_created_at": replay_created_at,
            "data_quality_states": dict(sorted(states.items())),
            "evidence_cutoff_equals_game_date": sum(1 for r in records if r.evidence_cutoff == r.game_date)})}


def cmd_match_results(args) -> dict[str, bytes]:
    from collections import defaultdict
    from app.learning import results as res
    from app.learning import snapshots as snap
    extract, data = _dataset(args)
    records = list(snap.SnapshotStore(args.snapshots).records())
    games = [g for g in extract["games"] if g.get("season") == "2026-27"]
    logs = [r for r in extract["logs"] if r.get("season") == "2026-27"]
    matched = res.match_results(records, games, logs, data.fields, input_version=data.input_version)
    by_model = defaultdict(list)
    for rec, row in zip(records, matched):
        by_model[rec["model_artifact_version"].split("@")[0]].append(row)
    # correction drill: the same matches replayed against themselves must report no corrections
    again = res.match_results(records, games, logs, data.fields, previous=matched, input_version=data.input_version)
    return {"results-summary.json": _json_bytes({"by_model": {k: res.summarize(v) for k, v in sorted(by_model.items())},
        "rematch_stat_corrections": sum(1 for r in again if r.status == "STAT_CORRECTION_DETECTED"),
        "result_input_version": data.input_version,
        "correction_drill_note": "the same extract re-matched against itself: 0 is the only valid answer (prospective "
            "check only; a real correction needs a later extract)"})}


def _artifact_docs(result: dict[str, Any], created_at: str) -> list[dict[str, Any]]:
    from app.learning import artifacts as art
    last = result["windows"][-1]
    docs = [art.build_artifact(name="A", version="waiver-season-blend-phase8", training_cutoff=last["cutoff"],
        training_sample={"note": "canonical production.player_value; no fitted parameters"},
        features=["current-season Yahoo FP (all games)", "2025-26 FP/G as 2 games"],
        parameters={"prior_games": 2, "mode": "next_7_days"},
        validation_metrics=result["models"]["A"]["pooled"], created_at=created_at)]
    for name in ("B", "C", "D", "E"):
        docs.append(art.build_artifact(name=name, version=f"v232-{name}-W{last['index']}",
            training_cutoff=last["cutoff"], training_sample={"selection_windows": last["selected"]["selection_windows"],
                "input_version": result["input_version"]},
            features={"B": ["recency-weighted FP"], "C": ["recency-weighted FP", "2025-26 FP/G"],
                "D": ["recency-weighted MIN", "FP/min", "2025-26 MPG, FP/min"],
                "E": ["best of C/D", "opponent FP allowed per minute"]}[name],
            parameters=last["selected"][name], validation_metrics={"pooled": result["models"][name]["pooled"],
                "comparison": result["comparisons"][name]}, created_at=created_at))
    return docs


def cmd_artifact_build(args) -> dict[str, bytes]:
    """All-or-nothing (G3): every target (the artifacts AND artifact-build.json) is checked before any is written;
    cancellation signals are blocked while the set is linked into place; a failure removes this call's files."""
    from app.learning import artifacts as art
    result = _load(args.backtest)
    docs = _artifact_docs(result, _created_at(args))
    if (Path(args.out) / "artifact-build.json").exists():
        raise Refused("artifact-build.json already exists: outputs are never overwritten (nothing was written)")
    blocked = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM, signal.SIGALRM})
    try:
        paths = art.write_artifacts(args.out, docs)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, blocked)
    written = [{"path": path.name, "sha256": doc["sha256"]} for path, doc in zip(paths, docs)]
    return {"artifact-build.json": _json_bytes({"written": written})}


def cmd_artifact_promote(args) -> dict[str, bytes]:
    from app.learning import artifacts as art
    if not args.artifact:
        raise Refused("--artifact is required")
    entry = art.Registry(_resolve_registry(args.registry)).promote(args.artifact, approved_by=args.approved_by,
        at=args.at)
    return {f"promote-{Path(args.artifact).stem}.json": _json_bytes(entry)}


def cmd_artifact_rollback(args) -> dict[str, bytes]:
    from app.learning import artifacts as art
    doc = art.Registry(_resolve_registry(args.registry)).rollback(at=args.at)
    return {"rollback.json": _json_bytes({"champion_now": {"name": doc["name"], "version": doc["version"],
        "sha256": doc["sha256"]}})}


def cmd_artifact_show(args) -> dict[str, bytes]:
    from app.learning import artifacts as art
    doc = art.Registry(_resolve_registry(args.registry)).champion()
    return {f"champion-{args.tag}.json": _json_bytes({"champion": None if doc is None else
        {"name": doc["name"], "version": doc["version"], "sha256": doc["sha256"]}})}


def _challenger(result: dict[str, Any], verdict_path: str | None) -> str:
    if verdict_path:
        chosen = _load(verdict_path)["overall"].get("challenger")
        if chosen:
            return chosen
    comps = result["comparisons"]
    return min(comps, key=lambda k: (comps[k]["pooled_mae"], k))


def cmd_decisions(args) -> dict[str, bytes]:
    from app.learning import decisions as dec
    extract, data = _dataset(args)
    result = _load(args.backtest)
    challenger = _challenger(result, args.verdict)
    report = dec.league_lineup_counterfactual(data, extract, result, challenger,
        result["config"]["evaluation_windows"], common_coverage=bool(args.common_coverage))
    return {"decisions.json": _json_bytes(report)}


def cmd_transactions(args) -> dict[str, bytes]:
    from app.learning import decisions as dec
    extract, data = _dataset(args)
    result = _load(args.backtest)
    challenger = _challenger(result, args.verdict)
    report = dec.transaction_counterfactual(data, extract, result, challenger, result["config"]["evaluation_windows"],
        args.team_key, top_n=args.top_n)
    return {"transactions.json": _json_bytes(report)}


def cmd_learning_cycle(args) -> dict[str, bytes]:
    """Section 14 as one explicit offline run: dataset -> backtest -> verdict (no promotion) -> drift -> candidate
    artifacts. Never promotes, never schedules, never writes a database."""
    from app.learning import artifacts as art
    from app.learning import backtest as bt
    from app.learning import champion as ch
    from app.learning import drift as dr
    extract, data = _dataset(args)
    started = time.perf_counter()
    result = bt.run_backtest(data, _config(args))
    elapsed = time.perf_counter() - started
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    evaluations = [ch.evaluate(result["comparisons"][n], leakage_passed=result["leakage_audit"]["passed"],
        performance={"wall_seconds": elapsed, "peak_rss_bytes": usage, "single_process": True},
        reproducible=False, decision_validation=None) for n in ("B", "C", "D", "E")]
    docs = _artifact_docs(result, _as_of(extract))
    return {"learning-cycle.json": _json_bytes({"steps": ["load frozen extract", "build dataset",
        "rolling-origin backtest", "champion/challenger verdict (reproducibility not proven in a single run)",
        "drift", "candidate artifacts (not promoted)"], "input_version": data.input_version,
        "verdict": ch.overall_verdict(evaluations), "drift": dr.drift_report(result["drift_inputs"]),
        "candidate_artifacts": [{"name": d["name"], "version": d["version"], "sha256": d["sha256"]} for d in docs],
        "promotion": "none (owner action required)", "artifacts": [art.artifact_filename(d) for d in docs]})}


def cmd_performance_summary(args) -> dict[str, bytes]:
    """V2.3.2 Phase O: one checksummed MODEL PERFORMANCE summary built from existing offline artifacts only."""
    import hashlib
    from app.learning import performance_summary as ps
    paths = {"backtest": args.backtest, "predictions": args.predictions_file, "drift": args.drift,
        "verdict": args.verdict, "decisions": args.decisions, "decisions_common": args.decisions_common,
        "transactions": args.transactions, "extract_check": args.extract_check}
    for key in ("backtest", "predictions", "drift", "verdict", "extract_check"):
        if not paths[key]:
            flag = "predictions-file" if key == "predictions" else key.replace("_", "-")
            raise Refused(f"--{flag} is required for performance-summary")
    loaded = {key: (_load(path) if path else None) for key, path in paths.items()}
    sources = {key: {"file": Path(path).name, "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest()}
        for key, path in paths.items() if path}
    predictions = loaded["predictions"]
    if isinstance(predictions, dict):
        predictions = predictions.get("predictions", [])
    doc = ps.build_summary(backtest=loaded["backtest"], predictions=predictions, drift=loaded["drift"],
        verdict=loaded["verdict"], decisions=loaded["decisions"], transactions=loaded["transactions"],
        extract_check=loaded["extract_check"], created_at=_created_at(args),
        decisions_common=loaded["decisions_common"], sources=sources)
    return {ps.SUMMARY_FILE: ps.summary_bytes(doc)}


# ---------------------------------------------------------------- V2.3.3 commands (app.learning.v233_cli)

def _v233(name: str):
    def run(args) -> dict[str, bytes]:
        from app.learning import v233_cli
        return getattr(v233_cli, name)(args, json_bytes=_json_bytes, load=_load, resolve_out=_resolve_out,
            dataset=_dataset, created_at=_created_at, refused=Refused)
    return run


COMMANDS = {"capture-pregame": _v233("capture_pregame"), "error-intelligence": _v233("error_intelligence"),
    "experiments": _v233("experiments"), "learning-cycle-v233": _v233("learning_cycle"),
    "decision-diagnostics": _v233("decision_diagnostics"), "learning-summary": _v233("learning_summary"),
    "champion-challenger-v233": _v233("champion_challenger"),
    "extract-check": cmd_extract_check, "backtest": cmd_backtest, "verdict": cmd_verdict, "drift": cmd_drift,
    "replay-snapshots": cmd_replay_snapshots, "match-results": cmd_match_results,
    "artifact-build": cmd_artifact_build, "artifact-promote": cmd_artifact_promote,
    "artifact-rollback": cmd_artifact_rollback, "artifact-show": cmd_artifact_show, "decisions": cmd_decisions,
    "transactions": cmd_transactions, "learning-cycle": cmd_learning_cycle,
    "performance-summary": cmd_performance_summary}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.learning.cli")
    p.add_argument("command", choices=sorted(COMMANDS))
    p.add_argument("--out", required=True)
    p.add_argument("--extract")
    p.add_argument("--config-json")
    p.add_argument("--predictions", action="store_true")
    p.add_argument("--predictions-file")
    p.add_argument("--common-coverage", action="store_true")
    p.add_argument("--backtest")
    p.add_argument("--perf")
    p.add_argument("--repro", nargs="*", default=[])
    p.add_argument("--verdict")
    p.add_argument("--snapshots")
    p.add_argument("--models", nargs="*", default=["A", "B", "C", "D", "E"])
    p.add_argument("--registry")
    p.add_argument("--artifact")
    p.add_argument("--approved-by", default="")
    p.add_argument("--at")
    p.add_argument("--tag", default="current")
    p.add_argument("--created-at", help="ISO-8601 with offset; default: real UTC now (pass explicitly to reproduce)")
    p.add_argument("--replay-created-at")
    p.add_argument("--team-key", default="478.l.50505.t.9")
    p.add_argument("--top-n", type=int, default=5)
    p.add_argument("--drift")
    p.add_argument("--decisions")
    p.add_argument("--decisions-common")
    p.add_argument("--transactions")
    p.add_argument("--extract-check")
    p.add_argument("--store", help="V2.3.3 append-only capture store (inside LEARNING_OUT_ROOT)")
    p.add_argument("--evidence-cutoff", help="V2.3.3 capture: instant the read-only extract finished reading")
    p.add_argument("--game-dates", nargs="*", default=[])
    p.add_argument("--artifacts-dir")
    p.add_argument("--inputs", nargs="*", default=[], help="V2.3.3 name=path inputs")
    p.add_argument("--preregistration")
    p.add_argument("--wall-seconds", type=float, default=DEFAULT_WALL_SECONDS)
    p.add_argument("--address-space-bytes", type=int, default=ADDRESS_SPACE_LIMIT)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    start_wall, start_cpu = time.perf_counter(), time.process_time()
    try:
        out = _resolve_out(args.out)
    except Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    args.out = str(out)
    perf_path = out / f"perf-{args.command}.json"
    if perf_path.exists():
        print(f"refused: {perf_path} already exists: outputs are never overwritten", file=sys.stderr)
        return 2
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    limit = args.address_space_bytes if hard == resource.RLIM_INFINITY else min(args.address_space_bytes, hard)
    resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
    signal.signal(signal.SIGINT, _raise_cancel)
    signal.signal(signal.SIGTERM, _raise_cancel)
    signal.signal(signal.SIGALRM, _raise_cancel)
    signal.setitimer(signal.ITIMER_REAL, args.wall_seconds)
    status, code = "completed", 0
    try:
        outputs = COMMANDS[args.command](args)
        signal.setitimer(signal.ITIMER_REAL, 0)
        # no cancellation between outputs: block SIGINT/SIGTERM while the complete outputs are linked into place
        blocked = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM})
        try:
            existing = [name for name in outputs if (out / name).exists()]
            if existing:
                raise Refused(f"{existing} already exists: outputs are never overwritten")
            for name, data in outputs.items():
                atomic_write_bytes(out / name, lambda data=data: data)
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, blocked)
    except Cancelled as exc:
        status, code = f"cancelled: {exc}", 3
        print(status, file=sys.stderr)
    except MemoryError:
        status, code = "cancelled: address-space limit reached", 4
        print(status, file=sys.stderr)
    except Refused as exc:
        status, code = f"refused: {exc}", 2
        print(status, file=sys.stderr)
    except ValueError as exc:
        # ArtifactError / SnapshotError / DatasetError: a contract refusal, never a partial output
        status, code = f"refused: {type(exc).__name__}: {exc}", 2
        print(status, file=sys.stderr)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
    perf = _perf(start_wall, start_cpu, status, args.command)
    try:
        atomic_write_bytes(perf_path, lambda: _json_bytes(perf))
    except Refused:
        pass
    if code == 0:
        print(json.dumps(perf))
    return code


if __name__ == "__main__":
    sys.exit(main())
