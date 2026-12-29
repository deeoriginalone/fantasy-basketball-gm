"""V2.3.3.2 Fix Round 1 - DQ 17 (M1, L1, L2, L3, L4/M2) and Guardian 18 (G-M1, G-M2, G-L1, G-L2, G-L4).

Written test-first: every test here is expected to FAIL on the pre-fix tree (archived in
qa-work/v2332-genuine-evaluation/fix1/pre-fix.tar). SYNTHETIC TEST fixtures only; every expectation is computed by
hand in the comments, never by the code under test. No database, network, provider, Yahoo or Git access; store-2 is
only ever copied (read) into tmp_path and is never opened for writing.
"""

import copy
import hashlib
import json
import os
import shutil
from argparse import Namespace
from pathlib import Path

import pytest

from test_v2331_store_selection import build
from test_v2332_fixtures import FIELDS, LEAGUE, OBSERVED, RESULT_IMPORTED, TIPOFF, box, champion, complete_game, \
    game_for, identities_for, log_row, store, with_records

from app.learning import capture as cap
from app.learning import cli as base
from app.learning import genuine_evaluation as ge
from app.learning import learning_summary as ls
from app.learning import outcomes as oc
from app.learning import status_semantics as ss
from app.learning import store_selection as sel
from app.learning import v2332_capture_schema as c3
from app.learning import v2332_cli as cli
from app.learning import v2332_completeness as comp
from app.learning import v2332_evaluation as ev


def _directory(chosen, *, imported_at=RESULT_IMPORTED, team=None):
    """Result-time NBA player directory (players_nba) rows for every captured player."""
    return [{"nba_player_id": r["player_id"], "team_id": r["team_id"] if team is None else team,
        "imported_at": imported_at} for r in champion(chosen)]


def _run(chosen, games, logs, *, directory=..., **kw):
    extra = {} if directory is ... else {"directory": directory}
    return ev.evaluate(chosen, games, logs, FIELDS, observed_at=OBSERVED, result_input_version="fix1",
        league_key=LEAGUE, identities=identities_for(chosen), **extra, **kw)


def _row(out, player, model="A"):
    return next(r for r in out["rows"] if r["player_id"] == player and r["model_id"] == model)


def _all_play(chosen):
    return {r["player_id"]: box(pts=10, minutes=20) for r in champion(chosen)}


# ================================================================ DQ M1: fixed, data-backed minutes bound

def _thirteen_row_side(drop_short=False, short_minutes=4, big_minutes=38):
    """Home T1: 11 players x 18 min x 2 pts + one 0-PTS `short_minutes` row + one `big_minutes` row with 10 pts.
    Hand: minutes 11*18 = 198 + 4 + 38 = 240 = 5 x 48 (reconciled); points 22 + 0 + 10 = 32 = home score.
    Away T2: 5 x 48 min x 10 pts = 240 min, 50 pts."""
    players = {f"H{i}": ("T1", box(pts=2, minutes=18)) for i in range(11)}
    players["HSHORT"] = ("T1", box(pts=0, reb=1, minutes=short_minutes))
    players["HBIG"] = ("T1", box(pts=10, minutes=big_minutes))
    players.update({f"A{i}": ("T2", box(pts=10, minutes=48)) for i in range(5)})
    game, logs = complete_game("0022600950", "T1", "T2", players)
    # complete_game adds one bench row per side filling the minutes to 240 (here 0 minutes, +2 pts): drop it and
    # restore the hand-computed scores so the side is exactly the 13 + 5 rows above.
    logs = [r for r in logs if not r["nba_player_id"].startswith("BENCH-")]
    game["source_payload"]["homeTeam_score"], game["source_payload"]["awayTeam_score"] = 32, 50
    if drop_short:
        logs = [r for r in logs if r["nba_player_id"] != "HSHORT"]
    return game, logs


def test_m1_reconciled_thirteen_row_side_is_complete_with_zero_deviation():
    game, logs = _thirteen_row_side()
    out = comp.assess_game(game, logs, FIELDS, observed_at=OBSERVED)
    assert out["state"] == comp.COMPLETE
    assert out["sides"]["T1"]["log_rows"] == 13 and out["sides"]["T1"]["minutes_deviation"] == 0


def test_m1_dq_red_removed_zero_point_four_minute_row_is_not_complete():
    """DQ RED: removing the 0-PTS 4-MIN row keeps points reconciled (32) but minutes are 236: deviation 4 > 3.
    Pre-fix: tolerance 0.5 x 12 rows = 6 >= 4 -> falsely RESULT COMPLETE."""
    game, logs = _thirteen_row_side(drop_short=True)
    out = comp.assess_game(game, logs, FIELDS, observed_at=OBSERVED)
    assert out["sides"]["T1"]["minutes_sum"] == 236
    assert out["state"] == comp.UNVERIFIED


def test_m1_bound_is_a_fixed_per_side_constant_of_three_minutes():
    assert comp.MINUTES_TOLERANCE_PER_SIDE == 3
    assert not hasattr(comp, "MINUTES_TOLERANCE_PER_ROW")
    assert comp.POLICY_VERSION == "v2332-result-completeness-2"


@pytest.mark.parametrize("big,state,deviation", [(35, comp.COMPLETE, 3), (34.5, comp.UNVERIFIED, 3.5),
    (41, comp.COMPLETE, 3), (41.5, comp.UNVERIFIED, 3.5)])
def test_m1_deviation_of_three_is_the_largest_accepted(big, state, deviation):
    # hand: 198 + 4 + big ; 240 - (202 + 35) = 3 ; 202 + 34.5 = 236.5 -> 3.5 ; 202 + 41 = 243 -> 3 ; 243.5 -> 3.5
    game, logs = _thirteen_row_side(big_minutes=big)
    out = comp.assess_game(game, logs, FIELDS, observed_at=OBSERVED)
    assert out["state"] == state
    assert out["sides"]["T1"]["minutes_deviation"] == pytest.approx(deviation)


@pytest.mark.parametrize("minutes", [1, 2, 3])                # QA-F2 residual: every in-bound missing appearance
def test_m1_dnp_from_a_side_with_nonzero_minutes_deviation_is_dnp_unverified(tmp_path, minutes):
    """The target played 1 scoreless minute and his log is missing: own side minutes are 1 short (within the bound,
    so the game is COMPLETE), but a DNP needs an exactly reconciled side -> DNP UNVERIFIED (PENDING), never a DNP.
    Pre-fix: PARTICIPATION ONLY (the QA-F2 defect)."""
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    boxes = _all_play(chosen)
    boxes[target["player_id"]] = box(pts=0, reb=2, minutes=minutes)
    game, logs = game_for(chosen, boxes)
    logs = [r for r in logs if r["nba_player_id"] != target["player_id"]]
    out = _run(chosen, [game], logs, directory=_directory(chosen))
    row = _row(out, target["player_id"])
    assert out["games"][game["game_id"]]["state"] == comp.COMPLETE
    assert row["bucket"] == ge.PENDING and row["reason"].startswith(ev.DNP_UNVERIFIED)
    assert row["actual_fp"] is None and row["error"] is None
    assert out["counts"]["participation_only"] == 0


def test_m1_dnp_from_an_exactly_reconciled_side_with_verified_membership_is_participation_only(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    boxes = _all_play(chosen)
    del boxes[target["player_id"]]                      # never on the floor; bench row fills minutes to exactly 240
    game, logs = game_for(chosen, boxes)
    row = _row(_run(chosen, [game], logs, directory=_directory(chosen)), target["player_id"])
    assert row["bucket"] == ge.PARTICIPATION


# ================================================================ DQ L1 + Guardian G-L2: result-time membership

def _dnp_case(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    boxes = _all_play(chosen)
    del boxes[target["player_id"]]
    game, logs = game_for(chosen, boxes)
    return chosen, target, game, logs


def test_l1_dq_red_null_directory_team_is_not_a_dnp(tmp_path):
    """DQ RED (Drew Peterson shape): players_nba.team_id NULL + no log in the complete own-team box -> EXCLUDED
    (UNKNOWN TEAM MEMBERSHIP), never PARTICIPATION ONLY."""
    chosen, target, game, logs = _dnp_case(tmp_path)
    directory = _directory(chosen)
    next(d for d in directory if d["nba_player_id"] == target["player_id"])["team_id"] = None
    row = _row(_run(chosen, [game], logs, directory=directory), target["player_id"])
    assert row["bucket"] == ge.EXCLUDED and row["reason"].startswith(ge.EX_MEMBERSHIP)


@pytest.mark.parametrize("change", ["other_team", "absent", "imported_before_tipoff", "imported_after_observation",
    "duplicate_rows", "no_directory"])
def test_l1_unverified_result_time_membership_is_never_a_dnp(tmp_path, change):
    chosen, target, game, logs = _dnp_case(tmp_path)
    directory = _directory(chosen)
    mine = next(d for d in directory if d["nba_player_id"] == target["player_id"])
    if change == "other_team":
        mine["team_id"] = "T9"
    elif change == "absent":
        directory.remove(mine)
    elif change == "imported_before_tipoff":
        mine["imported_at"] = "2026-12-29T00:10:00+00:00"          # before the 00:30 tipoff: not result-time
    elif change == "imported_after_observation":
        mine["imported_at"] = "2026-12-29T08:00:00+00:00"          # after the 07:00 observation: future data
    elif change == "duplicate_rows":
        directory.append(dict(mine))
    kwargs = {} if change == "no_directory" else {"directory": directory}
    out = ev.evaluate(chosen, [game], logs, FIELDS, observed_at=OBSERVED, result_input_version="fix1",
        league_key=LEAGUE, identities=identities_for(chosen), **kwargs)
    row = _row(out, target["player_id"])
    assert row["bucket"] == ge.EXCLUDED and row["reason"].startswith(ge.EX_MEMBERSHIP)
    assert out["counts"]["participation_only"] == 0


def test_l1_membership_is_not_required_for_a_player_who_appeared(tmp_path):
    """Appearance is proven by the own-team log; the directory only gates a DNP."""
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    out = _run(chosen, [game], logs, directory=[])
    assert all(r["bucket"] == ge.EVALUATED for r in out["rows"])


def test_g_l2_dnp_without_any_own_team_logs_has_its_own_reason(tmp_path):
    """Guardian G-L2: the recorded team has no logs in the game (team change) -> UNKNOWN TEAM MEMBERSHIP with its
    own text, never 'RESULT IMPORTED BEFORE TIPOFF'."""
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    target = champion(chosen)[0]
    moved = copy.deepcopy(chosen.records)
    for record in moved:
        if record["player_id"] == target["player_id"]:
            record["team_id"] = "T9"                       # not one of the game's two teams
    logs = [r for r in logs if r["nba_player_id"] != target["player_id"]]
    base_out = ge.evaluate(with_records(chosen, moved), [game], logs, FIELDS, observed_at=OBSERVED,
        result_input_version="fix1")
    row = next(r for r in base_out["rows"] if r["player_id"] == target["player_id"])
    if row["status"] == "DNP":
        assert row["bucket"] == ge.EXCLUDED
        assert row["reason"] != ge.EX_RESULT_BEFORE_TIPOFF and row["reason"].startswith(ge.EX_MEMBERSHIP)
        assert "no box-score logs for the recorded team" in row["reason"]
    else:                                              # the outcome layer already refuses the team change
        assert row["bucket"] == ge.EXCLUDED and row["reason"] != ge.EX_RESULT_BEFORE_TIPOFF


def test_g_l2_dnp_without_own_team_logs_direct():
    """Direct unit check of the G-L2 branch: a DNP whose own-team (game, team) key has no logs."""
    assert ge.EX_NO_OWN_TEAM_LOGS.startswith(ge.EX_MEMBERSHIP)
    assert ge.EX_NO_OWN_TEAM_LOGS != ge.EX_RESULT_BEFORE_TIPOFF


# ================================================================ DQ L2 + Guardian G-M1: capture-3

IDENTITY = {"yahoo_player_id": "6001", "status": None, "team": "BOS", "player_name": "Synthetic Guard"}
ABBREVIATIONS = {"T1": "BOS", "T2": "LAL", "T3": "NYK", "T4": "MIA"}
POOL_AT = "2026-12-28T11:35:41+00:00"


def _v2(tmp_path):
    _, _, records = build(tmp_path, shadow=False)
    return [{k: v for k, v in r.items() if k not in ("sequence", "prev_record_sha256")} for r in records]


def _inputs(record, status=..., imported_at=POOL_AT, league=LEAGUE, player_key="478.p.6001"):
    payload = {"player_id": "6001", "player_key": player_key, "editorial_team_abbr": "BOS"}
    if status is not ...:
        payload["status"] = status
    identity = {**IDENTITY, "nba_player_id": record["player_id"]}
    nba = [{"nba_player_id": record["player_id"], "player_name": "Synthetic Guard", "team_id": "T1",
        "team_abbreviation": "BOS"}]
    return {"observation": {"payload": payload, "imported_at": imported_at, "league_key": league},
        "identity": identity, "nba_players": nba, "abbreviations": ABBREVIATIONS, "rosters_complete": True}


@pytest.mark.parametrize("status,klass", [(..., ss.VERIFIED_NO_DESIGNATION), ("O", ss.EXPLICIT_STATUS),
    ("GTD", ss.UNRECOGNIZED_STATUS)])
def test_l2_upgrade_recomputes_the_class_from_raw_inputs_through_status_semantics(tmp_path, status, klass):
    record = _v2(tmp_path)[0]
    inputs = _inputs(record, status=status)
    out = c3.upgrade(record, league_key=LEAGUE, **inputs)
    expected = ss.assess_status(inputs["observation"], identity=inputs["identity"], nba_players=inputs["nba_players"],
        abbreviations=ABBREVIATIONS, assessed_at=record["evidence_cutoff"], rosters_complete=True)
    evidence = out["availability"]["status_evidence"]
    assert evidence["class"] == klass == expected["class"]
    assert evidence["as_of"] == expected["as_of"] and evidence["canonical"] == expected["canonical"]
    assert out["yahoo_player_key"] == "478.p.6001"
    assert out["availability"]["status_raw"]["yahoo_player_key"] == "478.p.6001"
    c3.validate_record3(out)


def test_l2_caller_supplied_status_evidence_is_refused(tmp_path):
    record = _v2(tmp_path)[0]
    claim = {"policy_version": ss.POLICY_VERSION, "class": ss.VERIFIED_NO_DESIGNATION, "status": None,
        "as_of": POOL_AT, "source": ss.SOURCE, "health_claim": False, "reason": "trust me"}
    with pytest.raises(cap.CaptureError, match="raw"):
        c3.upgrade(record, league_key=LEAGUE, status_evidence=claim)


@pytest.mark.parametrize("tamper", ["class_vs_raw_status", "as_of_vs_raw_import", "raw_status_vs_canonical",
    "player_key_missing", "player_key_other_player", "assessed_at_not_cutoff", "stale_claimed_fresh"])
def test_l2_validator_cross_checks_the_class_against_the_raw_fields(tmp_path, tamper):
    record = _v2(tmp_path)[0]
    out = c3.upgrade(record, league_key=LEAGUE, **_inputs(record, status="O"))      # EXPLICIT STATUS O
    evidence, raw = out["availability"]["status_evidence"], out["availability"]["status_raw"]
    if tamper == "class_vs_raw_status":
        evidence.update({"class": ss.VERIFIED_NO_DESIGNATION, "status": None})
    elif tamper == "as_of_vs_raw_import":
        evidence["as_of"] = "2026-12-28T10:00:00+00:00"
    elif tamper == "raw_status_vs_canonical":
        raw["raw_status"] = None
    elif tamper == "player_key_missing":
        del out["yahoo_player_key"]
    elif tamper == "player_key_other_player":
        out["yahoo_player_key"] = raw["yahoo_player_key"] = "478.p.9999"
    elif tamper == "assessed_at_not_cutoff":
        raw["assessed_at"] = "2026-12-28T12:00:00+00:00"
    elif tamper == "stale_claimed_fresh":
        raw["observation_imported_at"] = evidence["as_of"] = "2026-12-20T11:35:41+00:00"   # 8 days before cutoff
    with pytest.raises(cap.CaptureError):
        c3.validate_record3(out)


def test_l2_observation_player_key_must_match_the_identity(tmp_path):
    record = _v2(tmp_path)[0]
    with pytest.raises(cap.CaptureError, match="player key"):
        c3.upgrade(record, league_key=LEAGUE, **_inputs(record, player_key="478.p.7777"))


def _bytes(path):
    return path.read_bytes() if path.exists() else None


def _assert_refused_untouched(path, records):
    head = path.with_name(path.name + ".head.json")
    lock = path.with_name(path.name + ".lock")
    before = (_bytes(path), _bytes(head), lock.exists())
    with pytest.raises(cap.CaptureError):
        c3.CaptureStore3(path).append_many(records)
    assert (_bytes(path), _bytes(head), lock.exists()) == before


def _v3_records(tmp_path):
    records = _v2(tmp_path / "v3src")
    return [c3.upgrade(r, league_key=LEAGUE, **_inputs(r)) for r in records[:2]]


def test_g_m1_capture3_refuses_an_existing_v2_store(tmp_path):
    """Guardian G-M1: a store-2-shaped (v233-pregame-capture-2) store is never appended to or re-headed as v3."""
    root, _, _ = build(tmp_path / "v2", shadow=False)
    path = root / "store" / "pregame.jsonl"
    _assert_refused_untouched(path, _v3_records(tmp_path))


def test_g_m1_capture3_refuses_a_real_store2_copy(tmp_path):
    """Guardian G-M1 acceptance: copy store-2 into tmp_path; append_many raises; jsonl + head sha256 unchanged."""
    repo = Path(os.environ.get("FBGM_REPO_ROOT", "/repo"))
    source = repo / sel.REGISTRY["v233-pregame-store-2"].relative_path
    if not source.is_file():
        pytest.skip("store-2 not mounted in this harness (run with FBGM_REPO_ROOT and a read-only qa-work mount)")
    target = tmp_path / "copy" / "pregame.jsonl"
    target.parent.mkdir()
    shutil.copyfile(source, target)
    shutil.copyfile(source.with_name("pregame.jsonl.head.json"), target.with_name("pregame.jsonl.head.json"))
    digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
    assert digest(target) == sel.REGISTRY["v233-pregame-store-2"].sha256
    head_before = digest(target.with_name("pregame.jsonl.head.json"))
    with pytest.raises(cap.CaptureError):
        c3.CaptureStore3(target).append_many(_v3_records(tmp_path))
    assert digest(target) == sel.REGISTRY["v233-pregame-store-2"].sha256
    assert digest(target.with_name("pregame.jsonl.head.json")) == head_before


@pytest.mark.parametrize("store_id", sorted(sel.REGISTRY))
def test_g_m1_capture3_refuses_any_registered_store_path_even_when_absent(tmp_path, store_id):
    path = tmp_path / sel.REGISTRY[store_id].relative_path
    _assert_refused_untouched(path, _v3_records(tmp_path))


def test_g_m1_capture3_refuses_a_head_of_another_schema_even_with_no_records(tmp_path):
    path = tmp_path / "s" / "pregame.jsonl"
    path.parent.mkdir()
    path.with_name("pregame.jsonl.head.json").write_text(json.dumps({"count": 0, "last_sha256": "0" * 64,
        "schema_version": "v233-pregame-capture-2"}) + "\n")
    _assert_refused_untouched(path, _v3_records(tmp_path))


def test_g_m1_capture3_still_appends_to_a_new_v3_store(tmp_path):
    path = tmp_path / "new" / "pregame.jsonl"
    records = _v3_records(tmp_path)
    c3.CaptureStore3(path).append_many(records)
    head = json.loads(path.with_name("pregame.jsonl.head.json").read_text())
    assert head["schema_version"] == c3.SCHEMA_VERSION and head["count"] == len(records)
    with pytest.raises(cap.CaptureError):
        c3.CaptureStore3(path).append_many(records)                     # duplicates still refused


# ================================================================ DQ L3: result-version diff against a prior run

def _cli_args(tmp_path, **over):
    args = dict(extract=None, store_id=None, store_path=None, root=None, previous_run=None, logs_from=None)
    args.update(over)
    return Namespace(**args)


def test_l3_result_version_diff_reports_changed_added_and_removed_games():
    prior = {"result_versions": {"G1": "a", "G2": "b", "G3": None}, "store": {"sha256": "S"}}
    current = {"result_versions": {"G1": "a", "G2": "c", "G3": "d", "G4": None}, "store": {"sha256": "S"}}
    diff = cli.result_version_diff(prior, current)
    # hand: G1 unchanged; G2 b->c changed (a stat correction); G3 None->d newly complete; G4 new game, no result
    assert diff["changed"] == {"G2": {"previous": "b", "current": "c"}}
    assert diff["newly_versioned"] == {"G3": "d"}
    assert diff["unchanged"] == 1
    assert diff["withdrawn"] == {}


def test_l3_withdrawn_result_versions_are_reported():
    diff = cli.result_version_diff({"result_versions": {"G1": "a"}}, {"result_versions": {"G1": None}})
    assert diff["withdrawn"] == {"G1": "a"} and diff["changed"] == {}


def test_l3_previous_rows_feed_the_late_stat_correction_path(tmp_path):
    """A prior evaluated row with a different payload is reported LATE_STAT_CORRECTION by the outcome layer when the
    CLI passes the prior run's rows as `previous` (pre-fix: the CLI never passed previous=)."""
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen))
    first = _run(chosen, [game], logs, directory=_directory(chosen))
    prior_rows = cli.previous_rows({"rows": first["rows"], "games": first["games"]})
    corrected = copy.deepcopy(logs)
    for r in corrected:
        if r["nba_player_id"] == target["player_id"]:
            r["stats_payload"]["REB"] = 3                  # 10 PTS + 1.2 x 3 = 13.6 (was 10.0)
            r["stats_payload"]["PTS"] = 10
    second = _run(chosen, [game], corrected, directory=_directory(chosen), previous=prior_rows)
    row = _row(second, target["player_id"])
    assert row["status"] == oc.LATE_STAT_CORRECTION == "LATE STAT CORRECTION"
    assert row["actual_fp"] == pytest.approx(13.6) and row["previous_actual_fp"] == pytest.approx(10.0)
    assert second["result_versions"][game["game_id"]] != first["result_versions"][game["game_id"]]


def test_l3_previous_run_must_be_from_the_same_store_and_not_the_output(tmp_path):
    prior = tmp_path / "prior"
    prior.mkdir()
    (prior / "genuine-evaluation.json").write_text(json.dumps({"store": {"sha256": "OTHER"}, "result_versions": {},
        "rows": [], "games": {}}))
    with pytest.raises(base.Refused, match="store"):
        cli.load_previous_run(str(prior), store_sha256="S", out=str(tmp_path / "new"))
    with pytest.raises(base.Refused):
        cli.load_previous_run(str(prior), store_sha256="OTHER", out=str(prior))
    link = tmp_path / "link"
    link.symlink_to(prior)
    with pytest.raises(base.Refused):
        cli.load_previous_run(str(link), store_sha256="OTHER", out=str(tmp_path / "new"))
    loaded = cli.load_previous_run(str(prior), store_sha256="OTHER", out=str(tmp_path / "new"))
    assert loaded["file"] == "genuine-evaluation.json" and len(loaded["sha256"]) == 64


# ================================================================ DQ M2 + Guardian G-L4: observation instant, extract

def _extract_dir(tmp_path, logs_from="2026_12_28", players_nba=True):
    root = tmp_path / "extract"
    root.mkdir()
    for name in cli.BASE_EXTRACT_FILES:
        if name == "players_nba" and not players_nba:
            continue
        (root / f"{name}.json").write_text("[]\n")
    (root / f"logs_from_{logs_from}.json").write_text("[]\n")
    (root / "transaction-snapshot.txt").write_text(json.dumps({"isolation": "repeatable read", "read_only": "on",
        "db_now": "2026-12-29T03:39:00.743073+00:00"}))
    (root / "read-started-at.txt").write_text("2026-12-29T03:39:00Z")
    (root / "read-finished-at.txt").write_text("2026-12-29T03:39:01Z")
    return root


def test_m2_observation_instant_is_the_transaction_db_now(tmp_path):
    root = _extract_dir(tmp_path)
    _, manifest = cli._extract(_cli_args(tmp_path, extract=str(root)))
    assert cli.observation_instant(manifest) == "2026-12-29T03:39:00.743073+00:00"


def test_m2_extract_without_db_now_is_refused(tmp_path):
    root = _extract_dir(tmp_path)
    (root / "transaction-snapshot.txt").write_text(json.dumps({"isolation": "repeatable read", "read_only": "on"}))
    with pytest.raises(base.Refused, match="db_now"):
        cli.observation_instant(cli._extract(_cli_args(tmp_path, extract=str(root)))[1])


def test_g_l4_logs_window_is_a_parameter(tmp_path):
    root = _extract_dir(tmp_path, logs_from="2026_12_30")
    tables, manifest = cli._extract(_cli_args(tmp_path, extract=str(root), logs_from="2026-12-30"))
    assert manifest["logs_table"] == "logs_from_2026_12_30" and "logs_from_2026_12_30" in tables
    with pytest.raises(base.Refused):
        cli._extract(_cli_args(tmp_path, extract=str(root), logs_from="2026-12-28"))    # that file is absent
    with pytest.raises(base.Refused):
        cli._extract(_cli_args(tmp_path, extract=str(root), logs_from="../x"))


def test_l1_extract_requires_the_nba_player_directory(tmp_path):
    root = _extract_dir(tmp_path, players_nba=False)
    with pytest.raises(base.Refused, match="players_nba"):
        cli._extract(_cli_args(tmp_path, extract=str(root)))


def test_g_l4_cli_parser_accepts_previous_run_and_logs_from():
    args = cli.parser().parse_args(["evaluate", "--out", "/x", "--previous-run", "/p", "--logs-from", "2026-12-30"])
    assert args.previous_run == "/p" and args.logs_from == "2026-12-30"


# ================================================================ DQ L4 + Guardian G-M2: freshness wording/expiry

RECORDS_TIPOFFS = ["2026-12-29T00:30:00+00:00", "2026-12-29T03:30:00+00:00"]


def _tables(logs_sync="2026-12-28T11:54:43+00:00"):
    return {"import_runs": [
        {"source": "league_settings", "max_imported_at": "2026-12-28T11:35:12+00:00"},
        {"source": "yahoo_player_status", "max_imported_at": "2026-12-28T11:35:41+00:00"},
        {"source": "nba_games", "max_imported_at": "2026-12-28T11:54:43+00:00"},
        {"source": "player_game_logs_all_teams", "max_imported_at": logs_sync}]}


def test_l4_freshness_carries_assessed_at_expiry_and_the_outcome_qualifier():
    out = cli._source_freshness(_tables(), "2026-12-29T03:39:00+00:00", tipoffs=RECORDS_TIPOFFS)
    assert out["assessed_at"] == "2026-12-29T03:39:00+00:00"
    assert out["as_of"] == "2026-12-28T11:35:12+00:00"
    # hand: Yahoo sources expire 24 h after sync -> league_settings 2026-12-29T11:35:12Z is the earliest expiry
    assert out["expires_at"] == "2026-12-29T11:35:12+00:00"
    assert out["outcome_data_predates_tipoffs"] is True
    assert out["label"].startswith("SYNC FRESHNESS") and "predates all store-2 tipoffs" in out["label"]


def test_l4_no_qualifier_once_outcome_data_was_synced_after_the_last_tipoff():
    out = cli._source_freshness(_tables(logs_sync="2026-12-30T10:00:00+00:00"), "2026-12-30T11:00:00+00:00",
        tipoffs=RECORDS_TIPOFFS)
    assert out["outcome_data_predates_tipoffs"] is False and "predates" not in out["label"]


def _detail(**fresh):
    from test_v2332_cli import PROTECTION, _genuine_eval
    evaluation = _genuine_eval()
    evaluation["source_freshness"] = {"state": "FRESH", "as_of": "2026-12-28T11:35:12+00:00",
        "assessed_at": "2026-12-29T02:39:00+00:00", "expires_at": "2026-12-29T11:35:12+00:00",
        "outcome_data_predates_tipoffs": True,
        "label": "SYNC FRESHNESS - outcome data predates all store-2 tipoffs", **fresh}
    return cli.evaluation_detail(evaluation, PROTECTION)


def test_g_m2_detail_carries_assessed_at_and_expiry():
    fresh = _detail()["genuine"]["source_freshness"]
    assert fresh["assessed_at"] == "2026-12-29T02:39:00+00:00" and fresh["expires_at"] == "2026-12-29T11:35:12+00:00"
    assert fresh["label"].startswith("SYNC FRESHNESS")


def _validated(detail):
    from test_v2331_safety import NOW, _evaluation, _summary
    return ls.validate(_summary(_evaluation(), evaluation_detail=detail), now=NOW)


@pytest.mark.parametrize("change", [{"assessed_at": None}, {"expires_at": None}, {"label": "FRESH"},
    {"expires_at": "2026-12-28T11:00:00+00:00"}, {"assessed_at": "2026-12-28T11:00:00+00:00"},
    {"state": "BRAND NEW"}])
def test_g_m2_validator_rejects_bare_or_inconsistent_freshness(change):
    detail = _detail()
    detail["genuine"]["source_freshness"].update(change)
    with pytest.raises(ValueError):
        _validated(detail)


def test_g_m2_well_formed_freshness_validates():
    _validated(_detail())


# ================================================================ Guardian G-L1: exact allowlists

@pytest.mark.parametrize("field,value", [("champion_status", "KEEP CHAMPION - but B wins"),
    ("champion_status", "KEEP CHAMPION"), ("shadow_promotion", "NONE yet but B wins"),
    ("shadow_promotion", "NONE")])
def test_g_l1_promotion_and_champion_status_are_exact_allowlists(field, value):
    detail = _detail()
    if field == "champion_status":
        detail["genuine"]["champion_status"] = value
    else:
        detail["shadow"]["promotion"] = value
    with pytest.raises(ValueError):
        _validated(detail)


def test_g_l1_allowlists_are_built_from_the_engine_constants():
    assert ls.CHAMPION_STATUSES == (f"{ge.KEEP_CHAMPION} - {ev.PROMOTION_NOT_JUSTIFIED}",
        f"{ge.KEEP_CHAMPION} - {ge.PROMOTION_PENDING}")
    assert ls.SHADOW_PROMOTIONS == (ge.NO_PROMOTION,)


# ================================================================ QA-F3: counting stats are whole numbers

@pytest.mark.parametrize("key", ["PTS", "REB", "AST", "BLK", "STL", "TOV"])
@pytest.mark.parametrize("value", [2.5, 0.1, 10.000001])
def test_qa_f3_fractional_counting_stat_is_rejected(key, value):
    payload = box(pts=10, reb=4, minutes=30)
    payload[key] = value
    with pytest.raises(ev.ScoringInputError, match="whole number"):
        ev.actual_fp_from_components(payload, FIELDS)


def test_qa_f3_integral_floats_are_still_accepted():
    # hand: PTS 10*1 + REB 4*1.2 + AST 0 + BLK 0 + STL 0 - TOV 0 = 14.8 (box() defaults the rest to 0)
    payload = box(pts=10, reb=4, minutes=30)
    payload["PTS"], payload["REB"] = 10.0, 4.0
    total, _ = ev.actual_fp_from_components(payload, FIELDS)
    assert total == pytest.approx(14.8)
