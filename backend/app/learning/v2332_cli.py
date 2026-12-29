"""V2.3.3.2 offline commands (explicit local runs only; no scheduler, network, database or provider refresh).

    python -m app.learning.v2332_cli <command> --out DIR --root REPO --extract DIR --store-id ID --store-path PATH

    audit-store         Phase C: explicit selection + the 15-check store integrity audit (fails closed)
    evaluate            Phases D-J: completeness-gated genuine evaluation, paired shadow comparison, pattern re-test,
                        diagnostic records and champion protection (unchanged 04a criteria; never promotes)
    learning-summary    Phase K: the checksummed learning-summary.json with the three-section evaluation detail

Fix Round 1 (DQ 17 L3/M2/L4, Guardian 18 G-M2/G-L4):
  --logs-from YYYY-MM-DD   the extract's logs window file (logs_from_YYYY_MM_DD.json), default 2026-12-28;
  --previous-run DIR       a prior evaluate output of the SAME store: its rows feed the outcome layer's
                           LATE STAT CORRECTION path and the per-game result_versions are diffed (changed / newly
                           versioned / withdrawn games reported); the prior run is never modified or overwritten;
  the observation instant is the extract transaction's db_now (one snapshot instant), not a host clock reading;
  source freshness carries assessed_at, expires_at and a SYNC FRESHNESS label (never a bare FRESH).

Outputs are written by the bounded runner of `app.learning.v2331_cli` (itself reusing `app.learning.cli`): atomic,
never overwritten, confined to LEARNING_OUT_ROOT, with perf-<command>.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.learning import cli as base
from app.learning import v2331_cli as prev

BASE_EXTRACT_FILES = ("games", "league", "league_settings", "player_identity", "import_runs", "players_nba")
DEFAULT_LOGS_FROM = "2026-12-28"
EXTRACT_FILES = BASE_EXTRACT_FILES + ("logs_from_2026_12_28",)       # the default window (kept for callers)
STORE_NAME = "store-2"
EXTRACT_SOURCE = "development-preview DB (fbgm_preview), one REPEATABLE READ READ ONLY transaction"
FRESHNESS_SOURCES = {"league_settings": "league_settings", "yahoo_player_status": "yahoo_player_status",
    "nba_games": "nba_games", "player_game_logs": "player_game_logs_all_teams"}


def _sha(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def logs_table(logs_from: Any) -> str:
    """G-L4: the logs window file name from --logs-from (validated calendar date, no path characters)."""
    value = DEFAULT_LOGS_FROM if logs_from is None else logs_from
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise base.Refused(f"--logs-from must be YYYY-MM-DD, got {value!r}")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise base.Refused(f"--logs-from is not a calendar date: {value!r}") from exc
    return "logs_from_" + value.replace("-", "_")


def _extract(args) -> tuple[dict[str, Any], dict[str, Any]]:
    if not args.extract:
        raise base.Refused("--extract is required")
    root = Path(args.extract)
    logs_name = logs_table(getattr(args, "logs_from", None))
    tables, files = {}, {}
    for name in BASE_EXTRACT_FILES + (logs_name,):
        path = root / f"{name}.json"
        if not path.is_file() or path.is_symlink():
            raise base.Refused(f"extract table {name}.json is missing")
        tables[name] = json.loads(path.read_text())
        files[f"{name}.json"] = _sha(path)
    snapshot = json.loads((root / "transaction-snapshot.txt").read_text().strip())
    if snapshot.get("read_only") != "on" or snapshot.get("isolation") != "repeatable read":
        raise base.Refused("the extract was not read in one REPEATABLE READ READ ONLY transaction")
    return tables, {"directory": root.name, "files": files, "transaction": snapshot, "source": EXTRACT_SOURCE,
        "logs_table": logs_name,
        "read_started_at": (root / "read-started-at.txt").read_text().strip(),
        "read_finished_at": (root / "read-finished-at.txt").read_text().strip()}


def _league(tables: dict[str, Any]) -> str:
    league = (tables["league"] or [{}])[0].get("league_key")
    settings = (tables["league_settings"] or [{}])[0].get("league_key")
    if not league or league != settings:
        raise base.Refused("league and league settings disagree or are missing in the extract")
    return str(league)


def _fields(tables: dict[str, Any]) -> dict[str, float]:
    from app.learning import dataset as ds
    fields = ds.scoring_fields_from_settings((tables["league_settings"] or [{}])[0].get("scoring_settings") or {})
    if not fields:
        raise base.Refused("league scoring settings missing from the extract")
    return fields


def _selected(args, tables: dict[str, Any]):
    from app.learning import v2332_store_audit as audit
    if not args.store_id or not args.store_path or not args.root:
        raise base.Refused("--store-id, --store-path and --root are required (explicit selection only)")
    return audit.select_and_audit(args.store_id, args.store_path, root=args.root, games=tables["games"],
        identities=tables["player_identity"], league_key=_league(tables))


def cmd_audit_store(args) -> dict[str, bytes]:
    from app.learning import v2332_store_audit as audit
    from app.learning import store_selection as sel
    tables, manifest = _extract(args)
    if not args.store_id or not args.store_path or not args.root:
        raise base.Refused("--store-id, --store-path and --root are required (explicit selection only)")
    chosen = sel.select_store(args.store_id, args.store_path, root=args.root)
    result = audit.audit(chosen, games=tables["games"], identities=tables["player_identity"],
        league_key=_league(tables))
    result["extract"] = manifest
    return {"store-audit.json": base._json_bytes(result)}


def _when(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def observation_instant(manifest: dict[str, Any]) -> str:
    """DQ M2: the observation instant is the extract transaction's db_now (the snapshot's own clock)."""
    value = (manifest.get("transaction") or {}).get("db_now")
    if _when(value) is None:
        raise base.Refused("the extract transaction-snapshot has no timezone-aware db_now: observation instant "
            "unverified")
    return str(value)


def _source_freshness(tables: dict[str, Any], at: str, *, tipoffs: Any = None,
        store_name: str = STORE_NAME) -> dict[str, Any]:
    """Sync freshness of the evaluation's sources (DQ L4 / Guardian G-M2): a statement about WHEN each source was
    last synchronised, valid only as assessed at `at` and only until `expires_at` (earliest as_of + threshold);
    the label says so and flags outcome data that predates every tipoff of the store."""
    from app.learning import freshness as fr
    runs = {str(r.get("source")): r.get("max_imported_at") for r in tables["import_runs"] or []}
    sources = {name: runs.get(column) for name, column in FRESHNESS_SOURCES.items()}
    assessed = fr.assess(sources, at)
    stamps = sorted(v for v in sources.values() if isinstance(v, str))
    expiries = [(_when(e["as_of"]) + timedelta(hours=e["threshold_hours"])) for e in assessed["sources"].values()
        if e.get("threshold_hours") and _when(e.get("as_of")) is not None]
    tips = sorted(t for t in (_when(str(v)) for v in tipoffs or []) if t is not None)
    logs_sync = _when(sources.get("player_game_logs"))
    predates = bool(tips) and logs_sync is not None and logs_sync < tips[0]
    if predates:
        label = (f"SYNC FRESHNESS - outcome data predates all {store_name} tipoffs (NBA logs last synced "
            f"{sources['player_game_logs']}; first tipoff {tips[0].isoformat()})")
    elif logs_sync is not None:
        label = f"SYNC FRESHNESS - NBA logs last synced {sources['player_game_logs']}"
    else:
        label = "SYNC FRESHNESS - NBA log sync time unverified"
    return {"state": assessed["state"], "as_of": stamps[0] if stamps else None, "assessed_at": at,
        "expires_at": min(expiries).isoformat() if expiries else None,
        "outcome_data_predates_tipoffs": predates, "label": label,
        "basis": "oldest import-run sync time of the required sources; a sync-time statement valid as assessed "
            "at assessed_at until expires_at, not a statement that outcomes exist", "assessment": assessed}


def load_previous_run(directory: str, *, store_sha256: str, out: Any) -> dict[str, Any]:
    """DQ L3: a prior evaluate output of the same store (read-only; never the output directory; no symlinks)."""
    path = Path(directory)
    if path.is_symlink() or not path.is_dir():
        raise base.Refused(f"--previous-run {directory} must be an existing directory (no symlink)")
    if out is not None and Path(out).absolute().resolve() == path.absolute().resolve():
        raise base.Refused("--previous-run cannot be the output directory: outputs are never overwritten")
    target = path / "genuine-evaluation.json"
    if target.is_symlink() or not target.is_file():
        raise base.Refused(f"{target} missing or not a regular file")
    data = target.read_bytes()
    doc = json.loads(data)
    if (doc.get("store") or {}).get("sha256") != store_sha256:
        raise base.Refused("the previous run was produced from a different store: no result-version diff")
    return {"path": str(path), "file": target.name, "sha256": hashlib.sha256(data).hexdigest(), "doc": doc}


def previous_rows(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Prior evaluated rows in the outcome layer's `previous` shape (rows without an actual FP are skipped there)."""
    games = doc.get("games") or {}
    out = []
    for row in doc.get("rows") or []:
        if row.get("actual_fp") is None:
            continue
        out.append({"prediction_id": row["prediction_id"], "player_id": row["player_id"], "game_id": row["game_id"],
            "game_date": str((games.get(row["game_id"]) or {}).get("game_date")), "predicted_fp": row["predicted_fp"],
            "actual_fp": row["actual_fp"], "payload_sha256": row.get("payload_sha256")})
    return out


def result_version_diff(prior: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """Per-game result-version comparison of two runs (a changed version = a stat correction or a re-import)."""
    before, after = prior.get("result_versions") or {}, current.get("result_versions") or {}
    changed, new, withdrawn, same = {}, {}, {}, 0
    for game in sorted(set(before) | set(after)):
        old, now = before.get(game), after.get(game)
        if old is None and now is not None:
            new[game] = now
        elif old is not None and now is None:
            withdrawn[game] = old
        elif old != now:
            changed[game] = {"previous": old, "current": now}
        elif old is not None:
            same += 1
    return {"changed": changed, "newly_versioned": new, "withdrawn": withdrawn, "unchanged": same}


def _evaluate(args):
    from app.learning import v2332_evaluation as ev
    tables, manifest = _extract(args)
    chosen, audit_result = _selected(args, tables)
    fields = _fields(tables)
    logs_name = manifest["logs_table"]
    version = hashlib.sha256((manifest["files"]["games.json"] + manifest["files"][f"{logs_name}.json"])
        .encode()).hexdigest()
    observed_at = observation_instant(manifest)
    prior = None
    if getattr(args, "previous_run", None):
        prior = load_previous_run(args.previous_run, store_sha256=chosen.provenance["sha256"],
            out=getattr(args, "out", None))
    out = ev.evaluate(chosen, tables["games"], tables[logs_name], fields,
        observed_at=observed_at, result_input_version=version, league_key=_league(tables),
        identities=tables["player_identity"], directory=tables["players_nba"],
        previous=previous_rows(prior["doc"]) if prior else None)
    out["extract"] = manifest
    out["observation_instant_basis"] = "extract transaction db_now (DQ M2)"
    out["audit"] = {"audit_version": audit_result.get("audit_version"), "passed": audit_result.get("passed")}
    out["source_freshness"] = _source_freshness(tables, observed_at,
        tipoffs=[r.get("scheduled_tipoff") for r in chosen.records])
    if prior is not None:
        from app.learning import outcomes as oc
        out["previous_run"] = {"path": prior["path"], "file": prior["file"], "sha256": prior["sha256"],
            "result_version_changes": result_version_diff(prior["doc"], out),
            "late_stat_correction_rows": sum(1 for r in out["rows"] if r.get("status") == oc.LATE_STAT_CORRECTION)}
    return chosen, tables, out


def cmd_evaluate(args) -> dict[str, bytes]:
    from app.learning import v2332_evaluation as ev
    chosen, tables, out = _evaluate(args)
    genuine_a = [r for r in out["rows"] if r["model_id"] == ev.CHAMPION and r["bucket"] == "EVALUATED"] \
        if out["label"] == ev.GENUINE_LABEL else []
    patterns = ev.pattern_retest(genuine_a)
    diagnostics = ev.diagnostic_records(out, chosen.records, games=tables["games"], patterns=patterns)
    protection = ev.champion_protection(out["comparisons"])
    store = out["store"]
    return {"genuine-evaluation.json": base._json_bytes(out),
        "pattern-retest.json": base._json_bytes({**patterns, "store": store, "rows_tested": len(genuine_a)}),
        "diagnostics.json": base._json_bytes({"store": store, "records": diagnostics}),
        "champion-protection.json": base._json_bytes({**protection, "store": store})}


def evaluation_detail(evaluation: dict[str, Any], protection: dict[str, Any]) -> dict[str, Any]:
    """The three MODEL PERFORMANCE sections from one genuine evaluation (counts are the evaluation's own)."""
    from app.learning import learning_summary as ls
    from app.learning import v2332_evaluation as ev
    if evaluation.get("label") != ev.GENUINE_LABEL or evaluation.get("evidence_label") != ev.GENUINE_LABEL:
        raise base.Refused("only a GENUINE PREGAME evaluation can feed the genuine evaluation section")
    champion = evaluation["by_model"].get(ev.CHAMPION, {}).get("metrics") or {}
    evaluated = evaluation["genuine_evaluated"]
    shadow = evaluation["sections"]["shadow_model_comparison"]["counts"]
    statuses = sorted({str(c.get("status")) for c in evaluation["comparisons"]})
    historical = ev.historical_reference()
    return {"evaluation_version": evaluation["evaluation_version"],
        "historical_backtest": {"label": ls.BACKTEST, "champion_mae": historical["champion_mae"],
            "note": historical["note"]},
        "genuine": {"label": ls.GENUINE, "recorded": evaluation["genuine_recorded"], "evaluated": evaluated,
            "pending": evaluation["genuine_pending"], "excluded": evaluation["genuine_excluded"],
            "participation_only": evaluation["genuine_participation_only"],
            "mae": champion.get("mae") if evaluated else None, "bias": champion.get("bias") if evaluated else None,
            "last_evaluated_game_date": evaluation["last_evaluated_game_date"] if evaluated else None,
            "source_freshness": {k: evaluation["source_freshness"].get(k) for k in ls.FRESHNESS_FIELDS},
            "champion_status": f"{protection['verdict']} - {protection['promotion']}"},
        "shadow": {"label": ls.SHADOW, **{k: shadow[k] for k in ("recorded", "evaluated", "pending",
            "excluded", "participation_only")},
            "comparison_status": ", ".join(statuses) if statuses else "NO COMPARISON",
            "promotion": ls.SHADOW_PROMOTIONS[0]}}


def cmd_learning_summary(args) -> dict[str, bytes]:
    from app.learning import learning_summary as ls
    if not args.evaluation or not args.protection:
        raise base.Refused("--evaluation (genuine-evaluation.json) and --protection are required")
    tables, _manifest = _extract(args)
    chosen, _audit = _selected(args, tables)
    evaluation = json.loads(Path(args.evaluation).read_text())
    protection = json.loads(Path(args.protection).read_text())
    for name, doc in (("evaluation", evaluation), ("protection", protection)):
        if doc.get("store", {}).get("sha256") != chosen.provenance["sha256"]:
            raise base.Refused(f"the {name} was not produced from the selected store")
    files = {}
    for item in args.inputs or []:
        name, _, path = item.partition("=")
        if not name or not path:
            raise base.Refused(f"--inputs entries are name=path, got {item!r}")
        files[name] = path
    loaded = {name: json.loads(Path(path).read_text()) for name, path in files.items()}
    stamp = lambda path: datetime.fromtimestamp(Path(path).stat().st_mtime, timezone.utc).isoformat()  # noqa: E731
    sources = {name: {"file": Path(path).name, "sha256": _sha(path), "modified_at": stamp(path)}
        for name, path in files.items()}
    for name, path in (("genuine-evaluation", args.evaluation), ("champion-protection", args.protection)):
        sources[name] = {"file": Path(path).name, "sha256": _sha(path), "modified_at": stamp(path)}
    block = {"store_id": chosen.provenance["store_id"], "store_path": chosen.provenance["path"],
        "store_sha256": chosen.provenance["sha256"], "label": evaluation["label"],
        "evaluation_cutoff": evaluation["observed_at"], "genuine_recorded": evaluation["genuine_recorded"],
        "genuine_evaluated": evaluation["genuine_evaluated"], "genuine_pending": evaluation["genuine_pending"],
        "genuine_excluded": evaluation["genuine_excluded"],
        "genuine_participation_only": evaluation["genuine_participation_only"]}
    doc = ls.build_learning_summary(loaded, chosen.records, created_at=base._created_at(args), sources=sources,
        evaluation=block, evaluation_detail=evaluation_detail(evaluation, protection))
    return {ls.SUMMARY_FILE: ls.summary_bytes(doc)}


COMMANDS = {"audit-store": cmd_audit_store, "evaluate": cmd_evaluate, "learning-summary": cmd_learning_summary}


_BASE_PARSER = prev.parser


def parser() -> argparse.ArgumentParser:
    p = _BASE_PARSER()
    p.prog = "python -m app.learning.v2332_cli"
    for action in p._actions:
        if action.dest == "command":
            action.choices = sorted(COMMANDS)
    p.add_argument("--protection")
    p.add_argument("--previous-run", dest="previous_run",
        help="prior evaluate output dir of the same store (result-version diff; never overwritten)")
    p.add_argument("--logs-from", dest="logs_from", help="logs window of the extract (YYYY-MM-DD, default 2026-12-28)")
    return p


def main(argv: list[str] | None = None) -> int:
    # Reuse the V2.3.3.1 bounded runner unchanged; only the command table and parser differ.
    saved_commands, saved_parser = prev.COMMANDS, prev.parser
    prev.COMMANDS, prev.parser = COMMANDS, parser
    try:
        return prev.main(argv)
    finally:
        prev.COMMANDS, prev.parser = saved_commands, saved_parser


if __name__ == "__main__":
    raise SystemExit(main())
