"""V2.3.3.1 Fix Round 1 (DQ F4) - CLI-level test of `v2331_cli.cmd_reassess_store`, end to end on a small extract.

The defect of runs/store2-reassessment-1 was in the CLI wiring: the raw `yahoo_players` row was handed to
`status_semantics.assess_status` instead of {"payload": source_payload, "imported_at": imported_at}, so every status
became MISSING STATUS EVIDENCE. Module-level tests could not see it. This test writes the extract tables exactly as
`scripts/extract-v2331.sh` does (one JSON file per table plus the transaction files) and runs the command function.
Only the store selection is replaced by a synthetic selection (the registry pins the real store-2). Every expected
class is written out by hand from the fixture below, without calling the status or freshness modules.
"""

import hashlib
import json
from argparse import Namespace
from datetime import datetime, timedelta
from types import SimpleNamespace

from app.learning import v2331_cli as cli

CREATED = "2026-12-28T23:59:38+00:00"
SETTINGS_RUN = "2026-12-28T11:35:12+00:00"
YAHOO_RUN = "2026-12-28T11:35:41+00:00"
NBA_RUN = "2026-12-28T11:54:43+00:00"
ROW_CHANGE = "2026-10-09T08:00:00+00:00"
# 24 h + 1 s before the capture: older than the canonical 24 h Yahoo threshold
STALE_RUN = (datetime.fromisoformat(CREATED) - timedelta(hours=24, seconds=1)).isoformat()

IDENTITIES = [
    {"id": "10", "nba_player_id": "1001", "yahoo_player_id": "6001", "player_name": "Synthetic Guard", "team": "BOS",
        "status": None, "updated_at": ROW_CHANGE},
    {"id": "11", "nba_player_id": "1002", "yahoo_player_id": "6002", "player_name": "Synthetic Wing", "team": "LAL",
        "status": "O", "updated_at": ROW_CHANGE},
    {"id": "12", "nba_player_id": "1003", "yahoo_player_id": "6003", "player_name": "Synthetic Twin", "team": "BOS",
        "status": None, "updated_at": ROW_CHANGE},
    {"id": "13", "nba_player_id": "1003", "yahoo_player_id": "6013", "player_name": "Synthetic Twin", "team": "LAL",
        "status": None, "updated_at": ROW_CHANGE},
    {"id": "14", "nba_player_id": "1004", "yahoo_player_id": "6004", "player_name": "Synthetic Center", "team": "BOS",
        "status": None, "updated_at": ROW_CHANGE},
    {"id": "15", "nba_player_id": "1005", "yahoo_player_id": "6005", "player_name": "Synthetic Forward", "team": "BOS",
        "status": None, "updated_at": ROW_CHANGE},
]
YAHOO_PLAYERS = [
    # 1001: present, fresh, no status key -> VERIFIED NO DESIGNATION
    {"player_identity_id": "10", "yahoo_player_id": "6001", "imported_at": YAHOO_RUN,
        "source_payload": {"player_id": "6001", "editorial_team_abbr": "BOS", "display_position": "PG"}},
    # 1002: present, fresh, status O -> EXPLICIT STATUS (O)
    {"player_identity_id": "11", "yahoo_player_id": "6002", "imported_at": YAHOO_RUN,
        "source_payload": {"player_id": "6002", "editorial_team_abbr": "LAL", "status": "O"}},
    # 1003: two identity rows -> UNVERIFIED IDENTITY (the observation is never consulted)
    {"player_identity_id": "12", "yahoo_player_id": "6003", "imported_at": YAHOO_RUN,
        "source_payload": {"player_id": "6003", "editorial_team_abbr": "BOS"}},
    # 1004: no player-pool row at all -> MISSING STATUS EVIDENCE
    # 1005: present but imported 24 h + 1 s before the capture -> STALE STATUS EVIDENCE
    {"player_identity_id": "15", "yahoo_player_id": "6005", "imported_at": STALE_RUN,
        "source_payload": {"player_id": "6005", "editorial_team_abbr": "BOS"}},
]
PLAYERS_NBA = [
    {"nba_player_id": "1001", "player_name": "Synthetic Guard", "team_id": "T1", "team_abbreviation": "BOS"},
    {"nba_player_id": "1002", "player_name": "Synthetic Wing", "team_id": "T2", "team_abbreviation": "LAL"},
    {"nba_player_id": "1003", "player_name": "Synthetic Twin", "team_id": "T1", "team_abbreviation": "BOS"},
    {"nba_player_id": "1004", "player_name": "Synthetic Center", "team_id": "T1", "team_abbreviation": "BOS"},
    {"nba_player_id": "1005", "player_name": "Synthetic Forward", "team_id": "T1", "team_abbreviation": "BOS"},
]
TABLES = {
    "games": [], "logs_from_2026_12_28": [], "import_runs": [],
    "league": [{"league_key": "478.l.1", "season": "2026", "imported_at": SETTINGS_RUN}],
    "league_settings": [{"league_key": "478.l.1", "imported_at": SETTINGS_RUN, "scoring_settings": {}}],
    "teams": [{"team_key": "478.l.1.t.1", "imported_at": SETTINGS_RUN},
        {"team_key": "478.l.1.t.2", "imported_at": SETTINGS_RUN}],
    "roster_imports": [{"team_key": "478.l.1.t.1", "imported_at": YAHOO_RUN},
        {"team_key": "478.l.1.t.2", "imported_at": YAHOO_RUN}],
    "yahoo_players": YAHOO_PLAYERS, "player_identity": IDENTITIES, "players_nba": PLAYERS_NBA,
    "nba_teams": [{"nba_team_id": "T1", "abbreviation": "BOS"}, {"nba_team_id": "T2", "abbreviation": "LAL"}],
}
FRESH_SOURCES = {"league_settings": SETTINGS_RUN, "yahoo_player_status": YAHOO_RUN, "nba_games": NBA_RUN,
    "player_game_logs": NBA_RUN, "player_identity": ROW_CHANGE}


def _record(n, model, player, stored_status=None, sources=FRESH_SOURCES):
    return {"prediction_id": f"p{n}", "model_id": model,
        "classification": "GENUINE PREGAME" if model == "A" else "SHADOW PREDICTION", "player_id": player,
        "prediction_created_at": CREATED, "availability": {"yahoo_status": stored_status},
        "source_freshness": {"state": "STALE"}, "source_import_timestamps": dict(sources)}


RECORDS = [
    _record(1, "A", "1001"),
    _record(2, "A", "1002", stored_status="O"),
    _record(3, "A", "1003"),
    _record(4, "A", "1004"),
    # required Yahoo player-pool sync time absent -> SOURCE FRESHNESS UNVERIFIED
    _record(5, "A", "1005", sources={k: v for k, v in FRESH_SOURCES.items() if k != "yahoo_player_status"}),
    _record(6, "B", "1001"),
]
PROVENANCE = {"store_id": "synthetic-cli-store", "sha256": "0" * 64, "label": "SYNTHETIC TEST"}

# Independently written expectations (by hand from the fixture comments above).
EXPECTED_CLASS = {"p1": "VERIFIED NO DESIGNATION", "p2": "EXPLICIT STATUS", "p3": "UNVERIFIED IDENTITY",
    "p4": "MISSING STATUS EVIDENCE", "p5": "STALE STATUS EVIDENCE", "p6": "VERIFIED NO DESIGNATION"}
EXPECTED_FRESHNESS = {"p1": "FRESH", "p2": "FRESH", "p3": "FRESH", "p4": "FRESH",
    "p5": "SOURCE FRESHNESS UNVERIFIED", "p6": "FRESH"}


def _write_extract(directory):
    directory.mkdir()
    for name in cli.EXTRACT_FILES:
        (directory / f"{name}.json").write_text(json.dumps(TABLES[name]))
    (directory / "read-started-at.txt").write_text("2026-12-29T01:16:23.369535Z\n")
    (directory / "read-finished-at.txt").write_text("2026-12-29T01:16:24.000000Z\n")
    (directory / "transaction-snapshot.txt").write_text(json.dumps({"isolation": "repeatable read",
        "read_only": "on", "txid_snapshot": "1:1:", "db_now": "2026-12-29T01:16:23+00:00"}))


def _run(tmp_path, monkeypatch):
    extract = tmp_path / "raw-synthetic"
    _write_extract(extract)
    selected = SimpleNamespace(records=[dict(r) for r in RECORDS], provenance=dict(PROVENANCE))
    calls = []
    monkeypatch.setattr(cli, "_select", lambda args: calls.append(args) or selected)
    args = Namespace(extract=str(extract), store_id="synthetic-cli-store", store_path="unused", root=str(tmp_path))
    out = cli.cmd_reassess_store(args)
    assert list(out) == ["store-reassessment.json"] and len(calls) == 1
    return json.loads(out["store-reassessment.json"]), extract


def test_f4_cmd_reassess_store_end_to_end_classes_match_the_hand_computed_answers(tmp_path, monkeypatch):
    doc, extract = _run(tmp_path, monkeypatch)
    rows = {r["prediction_id"]: r for r in doc["rows"]}
    assert {pid: r["status"]["class"] for pid, r in rows.items()} == EXPECTED_CLASS
    assert {pid: r["source_freshness"]["state"] for pid, r in rows.items()} == EXPECTED_FRESHNESS
    # the observation reached the interpreter: source time and canonical value are carried, never a health claim
    assert rows["p1"]["status"]["as_of"] == YAHOO_RUN and rows["p1"]["status"]["status"] is None
    assert rows["p2"]["status"]["as_of"] == YAHOO_RUN and rows["p2"]["status"]["status"] == "O"
    assert rows["p5"]["status"]["as_of"] == STALE_RUN
    assert all(r["status"]["health_claim"] is False for r in rows.values())
    assert rows["p3"]["status"]["reason"].startswith("2 identity rows")
    assert rows["p1"]["source_freshness"]["rejected"] == ["player_identity"]


def test_f4_cmd_reassess_store_summary_and_provenance(tmp_path, monkeypatch):
    doc, extract = _run(tmp_path, monkeypatch)
    assert doc["assessment_version"] == cli.ASSESSMENT_VERSION == "v2331-store-reassessment-2"
    assert doc["store"] == PROVENANCE and doc["store_modified"] is False
    assert doc["extract"]["files"] == {f"{n}.json": hashlib.sha256((extract / f"{n}.json").read_bytes()).hexdigest()
        for n in cli.EXTRACT_FILES}
    assert doc["rosters_complete_at_capture"][CREATED]["complete"] is True
    assert doc["rosters_complete_at_capture"][CREATED]["current"] == 2
    summary = doc["summary"]
    assert summary["records"] == 6
    assert summary["status_class_A"] == {"EXPLICIT STATUS": 1, "MISSING STATUS EVIDENCE": 1,
        "STALE STATUS EVIDENCE": 1, "UNVERIFIED IDENTITY": 1, "VERIFIED NO DESIGNATION": 1}
    assert summary["stored_null_status_A"] == 4
    assert summary["stored_null_status_A_reclassified"] == {"MISSING STATUS EVIDENCE": 1,
        "STALE STATUS EVIDENCE": 1, "UNVERIFIED IDENTITY": 1, "VERIFIED NO DESIGNATION": 1}
    assert summary["stored_explicit_status_A_reclassified"] == {"O -> EXPLICIT STATUS": 1}
    assert summary["freshness_by_model"] == {"A": {"FRESH": 4, "SOURCE FRESHNESS UNVERIFIED": 1}, "B": {"FRESH": 1}}
    assert summary["stored_freshness_A"] == {"STALE": 5}


def test_f4_the_run1_wiring_defect_would_be_caught(tmp_path, monkeypatch):
    """Run-1 symptom: every present observation collapsed to MISSING STATUS EVIDENCE. The hand-computed answers
    require a VERIFIED NO DESIGNATION, an EXPLICIT STATUS and a STALE STATUS EVIDENCE, which can only come from
    observations that reached the interpreter with their payload and import time."""
    doc, _ = _run(tmp_path, monkeypatch)
    classes = [r["status"]["class"] for r in doc["rows"] if r["model_id"] == "A"]
    assert classes.count("MISSING STATUS EVIDENCE") == 1          # only the player with no pool row
    assert {"VERIFIED NO DESIGNATION", "EXPLICIT STATUS", "STALE STATUS EVIDENCE"} <= set(classes)
