"""V2.3.3.2 Phases D-J - genuine evaluation over the completeness gate (owner adversarial cases E-AD).

Every evaluation here is SYNTHETIC TEST (synthetic store, synthetic NBA box scores). Expected numbers are computed by
hand in the test (e.g. 20 PTS + 1.2 x 10 REB + 1.5 x 5 AST + 3 x 2 BLK + 3 x 1 STL - 3 TOV = 45.5 FP).
"""

import copy
import hashlib
import math

import pytest

from test_v2331_store_selection import _identity
from test_v2332_fixtures import FIELDS, LEAGUE, OBSERVED, box, champion, game_for, identities_for, store, \
    with_records

from app.learning import capture as cap
from app.learning import champion as champ
from app.learning import dataset as ds
from app.learning import error_intelligence as ei
from app.learning import genuine_evaluation as ge
from app.learning import store_selection as sel
from app.learning import v2332_evaluation as ev

BOX_45_5 = dict(pts=20, reb=10, ast=5, blk=2, stl=1, tov=3, minutes=34)     # 45.5 Yahoo FP by hand


def _run(chosen, games, logs, *, observed_at=OBSERVED, identities=None, previous=None, league_key=LEAGUE,
        directory=None):
    return ev.evaluate(chosen, games, logs, FIELDS, observed_at=observed_at, result_input_version="synthetic-1",
        league_key=league_key, identities=identities_for(chosen) if identities is None else identities,
        previous=previous, directory=directory)


def _directory(chosen):
    """Result-time players_nba rows placing every captured player on his captured team (Fix Round 1, DQ L1)."""
    return [{"nba_player_id": r["player_id"], "team_id": r["team_id"], "imported_at": "2026-12-29T06:30:00+00:00"}
        for r in champion(chosen)]


def _row(out, player, model="A"):
    return next(r for r in out["rows"] if r["player_id"] == player and r["model_id"] == model)


def _all_play(chosen, special=None):
    boxes = {r["player_id"]: box(pts=10, minutes=20) for r in champion(chosen)}
    boxes.update(special or {})
    return boxes


# ---------------------------------------------------------------- E (Phase E). Yahoo FP from raw components

def test_e_actual_fp_from_raw_components_by_hand():
    fp, components = ev.actual_fp_from_components(box(**BOX_45_5), FIELDS)
    assert fp == pytest.approx(45.5, abs=1e-12)
    assert components == {"PTS": 20, "REB": 10, "AST": 5, "BLK": 2, "STL": 1, "TOV": 3}


def test_e_nba_points_and_nba_fantasy_points_are_not_yahoo_fp():
    payload = box(**BOX_45_5, FANTASY_PTS=99.9)
    fp, _ = ev.actual_fp_from_components(payload, FIELDS)
    assert fp == pytest.approx(45.5) and fp != payload["PTS"] and fp != payload["FANTASY_PTS"]


@pytest.mark.parametrize("change", [{"REB": None}, {"BLK": -1}, {"STL": float("nan")}, {"AST": "5"}])
def test_e_incomplete_or_invalid_components_are_rejected(change):
    payload = box(**BOX_45_5)
    for key, value in change.items():
        if value is None:
            del payload[key]
        else:
            payload[key] = value
    with pytest.raises(ev.ScoringInputError):
        ev.actual_fp_from_components(payload, FIELDS)


def test_e_scoring_fields_come_from_the_league_settings_not_a_hard_coded_formula():
    assert FIELDS == {"PTS": 1.0, "REB": 1.2, "AST": 1.5, "BLK": 3.0, "STL": 3.0, "TOV": -1.0}
    doubled = {k: 2 * v for k, v in FIELDS.items()}
    fp, _ = ev.actual_fp_from_components(box(**BOX_45_5), doubled)
    assert fp == pytest.approx(91.0)


# ---------------------------------------------------------------- A/Y. verified Final + signed error

def test_y_signed_absolute_and_squared_error_by_hand(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen, {target["player_id"]: box(**BOX_45_5)}))
    out = _run(chosen, [game], logs)
    row = _row(out, target["player_id"])
    predicted = target["expected_fantasy_points"]
    assert row["bucket"] == ge.EVALUATED and row["actual_fp"] == pytest.approx(45.5)
    assert row["error"] == pytest.approx(45.5 - predicted)
    assert row["abs_error"] == pytest.approx(abs(45.5 - predicted))
    assert row["squared_error"] == pytest.approx((45.5 - predicted) ** 2)
    assert row["raw_components"] == {"PTS": 20, "REB": 10, "AST": 5, "BLK": 2, "STL": 1, "TOV": 3}
    assert row["completeness"] == "RESULT COMPLETE"
    assert row["predicted_fp"] == predicted


# ---------------------------------------------------------------- Z. MAE / RMSE / bias / median by hand

def test_z_metrics_by_hand():
    rows = [{"error": e, "player_id": f"P{i}"} for i, e in enumerate((3.0, -1.0, 2.0, -4.0))]
    out = ev.metrics(rows, recorded=10, excluded=2, pending=4)
    assert out["n"] == 4
    assert out["mae"] == pytest.approx(2.5)                     # (3 + 1 + 2 + 4) / 4
    assert out["rmse"] == pytest.approx(math.sqrt(7.5))          # (9 + 1 + 4 + 16) / 4
    assert out["bias"] == pytest.approx(0.0)
    assert out["median_abs_error"] == pytest.approx(2.5)         # sorted 1, 2, 3, 4
    assert out["coverage"] == pytest.approx(0.4)                 # 4 evaluated of 10 recorded
    assert out["exclusion_rate"] == pytest.approx(0.2)           # 2 of 10
    assert out["participation_accuracy"]["state"] == ge.UNAVAILABLE


def test_z_no_accuracy_is_reported_without_evaluated_rows():
    out = ev.metrics([], recorded=5, excluded=0, pending=5)
    assert out["n"] == 0 and out["mae"] is None and out["rmse"] is None and out["bias"] is None
    assert out["median_abs_error"] is None and out["coverage"] == 0.0


def test_z_evaluated_store_metrics_by_hand(tmp_path):
    chosen = store(tmp_path, shadow=False)
    a = champion(chosen)
    actual = {r["player_id"]: 10 + 4 * i for i, r in enumerate(a)}
    game, logs = game_for(chosen, {p: box(pts=v, minutes=20) for p, v in actual.items()})
    out = _run(chosen, [game], logs)
    errors = [actual[r["player_id"]] - r["expected_fantasy_points"] for r in a]
    m = out["by_model"]["A"]["metrics"]
    assert m["n"] == len(a)
    assert m["mae"] == pytest.approx(sum(abs(e) for e in errors) / len(errors))
    assert m["rmse"] == pytest.approx(math.sqrt(sum(e * e for e in errors) / len(errors)))
    assert m["bias"] == pytest.approx(sum(errors) / len(errors))


# ---------------------------------------------------------------- B. not final -> pending

def test_b_scheduled_game_keeps_every_prediction_pending(tmp_path):
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    game["source_payload"].update({"gameStatus": 1, "gameStatusText": "7:30 pm ET"})
    game["game_status"] = "7:30 pm ET"
    out = _run(chosen, [game], logs)
    assert out["counts"]["evaluated"] == 0 and out["counts"]["pending"] == out["counts"]["recorded"]


# ---------------------------------------------------------------- E/F/G. missing log, verified and unverified DNP

def test_f_verified_dnp_requires_a_complete_own_team_box_score(tmp_path):
    chosen = store(tmp_path, shadow=False)
    dnp = champion(chosen)[0]
    boxes = _all_play(chosen)
    del boxes[dnp["player_id"]]
    game, logs = game_for(chosen, boxes)
    out = _run(chosen, [game], logs, directory=_directory(chosen))   # Fix Round 1: DNP needs directory membership
    row = _row(out, dnp["player_id"])
    assert row["bucket"] == ge.PARTICIPATION and row["error"] is None and row["actual_fp"] is None
    assert "complete" in row["participation_evidence"]


def test_g_unverified_dnp_when_the_team_box_score_does_not_reconcile(tmp_path):
    chosen = store(tmp_path, shadow=False)
    dnp = champion(chosen)[0]
    boxes = _all_play(chosen)
    del boxes[dnp["player_id"]]
    game, logs = game_for(chosen, boxes)
    side = "homeTeam_score" if dnp["home"] else "awayTeam_score"
    game["source_payload"][side] += 7                    # a scorer is missing from the logs
    out = _run(chosen, [game], logs)
    row = _row(out, dnp["player_id"])
    assert row["bucket"] == ge.PENDING and row["reason"].startswith(ev.EX_COMPLETENESS)
    assert out["counts"]["participation_only"] == 0


def test_e_missing_logs_for_the_whole_team_are_pending_not_dnp_or_zero(tmp_path):
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    first = champion(chosen)[0]
    logs = [r for r in logs if r["team_id"] != first["team_id"]]
    out = _run(chosen, [game], logs)
    mine = [r for r in out["rows"] if r["player_id"] in {x["player_id"] for x in champion(chosen)
        if x["team_id"] == first["team_id"]}]
    assert mine and all(r["bucket"] == ge.PENDING and r["actual_fp"] is None for r in mine)
    assert all(r["reason"].startswith(ev.EX_COMPLETENESS) for r in mine)


def test_e_whole_game_unverified_means_no_row_is_scored(tmp_path):
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    game["source_payload"]["homeTeam_score"] += 1
    out = _run(chosen, [game], logs)
    assert out["counts"]["evaluated"] == 0 and out["counts"]["participation_only"] == 0


def test_h_missing_scoring_component_is_not_scored(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    payload = box(**BOX_45_5)
    del payload["TOV"]
    game, logs = game_for(chosen, _all_play(chosen, {target["player_id"]: payload}))
    out = _run(chosen, [game], logs)
    assert _row(out, target["player_id"])["bucket"] != ge.EVALUATED
    assert out["counts"]["evaluated"] == 0


def test_i_explicit_zero_line_is_scored_as_zero(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen, {target["player_id"]: box(minutes=3)}))
    row = _row(_run(chosen, [game], logs), target["player_id"])
    assert row["bucket"] == ge.EVALUATED and row["actual_fp"] == 0
    assert row["error"] == pytest.approx(-target["expected_fantasy_points"])


def test_j_negative_statistic_is_not_scored(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen, {target["player_id"]: box(pts=10, reb=-2, minutes=20)}))
    out = _run(chosen, [game], logs)
    assert out["counts"]["evaluated"] == 0


# ---------------------------------------------------------------- K/L/M/N. identity

def test_k_prediction_for_a_game_not_in_the_schedule_is_pending(tmp_path):
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    game = dict(game, game_id="0022600999", source_payload=dict(game["source_payload"], gameId="0022600999"))
    for row in logs:
        row["game_id"] = "0022600999"
    out = _run(chosen, [game], logs)
    assert out["counts"]["evaluated"] == 0


def test_l_unresolved_player_identity_is_never_scored(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen))
    identities = [i for i in identities_for(chosen) if i["nba_player_id"] != target["player_id"]]
    row = _row(_run(chosen, [game], logs, identities=identities), target["player_id"])
    assert row["bucket"] == ge.EXCLUDED and row["reason"] == ev.EX_IDENTITY
    doubled = identities_for(chosen) + [{"id": 99, "nba_player_id": target["player_id"]}]
    row = _row(_run(chosen, [game], logs, identities=doubled), target["player_id"])
    assert row["bucket"] == ge.EXCLUDED and row["reason"] == ev.EX_IDENTITY


def test_l_a_log_for_another_player_id_is_not_our_result(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    boxes = _all_play(chosen)
    del boxes[target["player_id"]]
    game, logs = game_for(chosen, boxes)
    impostor = copy.deepcopy(next(r for r in logs if r["team_id"] == target["team_id"]
        and r["nba_player_id"].startswith("BENCH")))
    assert all(r["nba_player_id"] != target["player_id"] for r in logs)
    row = _row(_run(chosen, [game], logs), target["player_id"])
    assert row["actual_fp"] is None and impostor["nba_player_id"] != target["player_id"]


def test_m_result_logged_for_the_other_team_is_unknown_membership(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen))
    other = game["away_team_id"] if target["team_id"] == game["home_team_id"] else game["home_team_id"]
    from test_v2332_fixtures import complete_game, teams_of
    gid, home, away = teams_of(chosen)
    team = {r["player_id"]: r["team_id"] for r in champion(chosen)}
    team[target["player_id"]] = other
    game, logs = complete_game(gid, home, away, {p: (team[p], box(pts=10, minutes=20)) for p in team})
    row = _row(_run(chosen, [game], logs), target["player_id"])
    assert row["bucket"] == ge.EXCLUDED and row["reason"] == ev.EX_MEMBERSHIP


def test_n_wrong_league_refuses_the_evaluation(tmp_path):
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    with pytest.raises(ev.WrongLeagueError):
        _run(chosen, [game], logs, league_key="999.l.1")
    with pytest.raises(ev.WrongLeagueError):
        _run(chosen, [game], logs, league_key=None)


# ---------------------------------------------------------------- O. duplicate prediction

def test_o_duplicate_prediction_is_refused(tmp_path):
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    records = chosen.records + [copy.deepcopy(chosen.records[0])]
    with pytest.raises(ev.EvaluationIntegrityError, match="duplicate"):
        _run(with_records(chosen, records), [game], logs)


def test_o_same_model_player_game_twice_is_refused(tmp_path):
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    twin = copy.deepcopy(chosen.records[0])
    twin["expected_fantasy_points"] += 1
    twin["prediction_id"] = "f" * 32
    with pytest.raises(ev.EvaluationIntegrityError):
        _run(with_records(chosen, chosen.records + [twin]), [game], logs)


# ---------------------------------------------------------------- Q. corrupt chain on a genuine-labelled store

def test_q_corrupt_chain_stops_a_genuine_evaluation(tmp_path, monkeypatch):
    chosen = store(tmp_path, shadow=False)
    prov = chosen.provenance
    entry = sel.ApprovedStore(store_id=prov["store_id"], relative_path=prov["path"], sha256=prov["sha256"],
        count=prov["count"], head_last_sha256=prov["head_last_sha256"], schema_version=prov["schema_version"],
        artifacts_dir="artifacts", artifacts={}, evidence_label=sel.GENUINE_PREGAME, approved=True, note="test")
    monkeypatch.setitem(sel.REGISTRY, prov["store_id"], entry)
    records = copy.deepcopy(chosen.records)
    records[0]["expected_fantasy_points"] += 0.5            # tampered in memory
    tampered = type(chosen)(records=records, provenance=prov, evidence_label=sel.GENUINE_PREGAME)
    game, logs = game_for(chosen, _all_play(chosen))
    with pytest.raises(sel.StoreSelectionError):
        _run(tampered, [game], logs)


# ---------------------------------------------------------------- T/U. post-tipoff prediction, leakage

def test_t_post_tipoff_prediction_is_never_evaluated(tmp_path):
    chosen = store(tmp_path, shadow=False)
    late = copy.deepcopy(champion(chosen)[0])
    late["prediction_created_at"] = "2026-12-29T00:45:00+00:00"
    late["classification"] = cap.classify_existing(late)
    assert late["classification"] == cap.LATE_OR_INVALID
    late = _identity(late)
    records = [late if r["prediction_id"] == champion(chosen)[0]["prediction_id"] else r for r in chosen.records]
    game, logs = game_for(chosen, _all_play(chosen))
    row = next(r for r in _run(with_records(chosen, records), [game], logs)["rows"]
        if r["prediction_id"] == late["prediction_id"])
    assert row["bucket"] == ge.EXCLUDED and row["reason"] == ge.EX_INVALID


def test_u_future_data_leakage_is_excluded(tmp_path):
    chosen = store(tmp_path, shadow=False)
    leak = copy.deepcopy(champion(chosen)[0])
    leak["source_import_timestamps"]["player_game_logs"] = "2026-12-29T06:30:00+00:00"
    leak["classification"] = cap.classify_existing(leak)
    records = [leak if r["prediction_id"] == leak["prediction_id"] else r for r in chosen.records]
    game, logs = game_for(chosen, _all_play(chosen))
    row = next(r for r in _run(with_records(chosen, records), [game], logs)["rows"]
        if r["prediction_id"] == leak["prediction_id"])
    assert row["bucket"] == ge.EXCLUDED and row["reason"] == ge.EX_LEAKAGE


# ---------------------------------------------------------------- V. stat correction

def test_v_stat_correction_is_versioned_and_never_rewrites_the_prediction(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    frozen = copy.deepcopy(chosen.records)
    game, logs = game_for(chosen, _all_play(chosen, {target["player_id"]: box(**BOX_45_5)}))
    first = _run(chosen, [game], logs)
    row1 = _row(first, target["player_id"])
    corrected = dict(BOX_45_5, reb=11, minutes=34)               # +1.2 FP by hand -> 46.7
    game2, logs2 = game_for(chosen, _all_play(chosen, {target["player_id"]: box(**corrected)}))
    previous = [{"prediction_id": row1["prediction_id"], "player_id": row1["player_id"], "game_id": row1["game_id"],
        "game_date": "2026-12-28", "predicted_fp": row1["predicted_fp"], "actual_fp": row1["actual_fp"],
        "payload_sha256": row1["payload_sha256"]}]
    second = _run(chosen, [game2], logs2, previous=previous)
    row2 = _row(second, target["player_id"])
    assert row2["status"] == "LATE STAT CORRECTION" and row2["bucket"] == ge.EVALUATED
    assert row2["actual_fp"] == pytest.approx(46.7) and row2["previous_actual_fp"] == pytest.approx(45.5)
    assert row2["predicted_fp"] == row1["predicted_fp"] == target["expected_fantasy_points"]
    assert row2["original_prediction_sha256"] == row1["original_prediction_sha256"]
    assert first["result_versions"][row1["game_id"]] != second["result_versions"][row1["game_id"]]
    assert chosen.records == frozen


# ---------------------------------------------------------------- QA-N1 (genuine_evaluation fix)

def test_qa_n1_dnp_timing_uses_the_players_own_team_logs(tmp_path):
    """V2.3.3.1 path (ge.evaluate): the own team's logs were imported before tipoff, the opponent's after. The old code
    took the latest import over the whole game and accepted the DNP; the own team's latest import decides now."""
    from v232_fixtures import fp_stats, log
    chosen = store(tmp_path, shadow=False)
    dnp = champion(chosen)[0]
    game = {"game_id": dnp["nba_game_id"], "season": "2026-27", "game_date": "2026-12-28", "game_status": "Final",
        "home_team_id": dnp["team_id"] if dnp["home"] else dnp["opponent_id"],
        "away_team_id": dnp["opponent_id"] if dnp["home"] else dnp["team_id"], "imported_at": "2026-12-29T06:30:00Z"}
    logs = []
    for rec in champion(chosen):
        if rec["player_id"] == dnp["player_id"]:
            continue
        row = log(rec["player_id"], {"game_id": rec["nba_game_id"], "game_date": "2026-12-28"}, rec["team_id"],
            fp_stats(10, 20))
        row["imported_at"] = ("2026-12-28T20:00:00+00:00" if rec["team_id"] == dnp["team_id"]
            else "2026-12-29T06:30:00+00:00")
        logs.append(row)
    assert any(r["team_id"] == dnp["team_id"] for r in logs)
    out = ge.evaluate(chosen, [game], logs, FIELDS, observed_at=OBSERVED, result_input_version="x")
    row = next(r for r in out["rows"] if r["prediction_id"] == dnp["prediction_id"])
    assert row["bucket"] == ge.EXCLUDED and row["reason"] == ge.EX_RESULT_BEFORE_TIPOFF


# ---------------------------------------------------------------- W/X. paired comparison

def _pairs(n_players=25, per_player=5, champion_err=2.0, challenger_err=1.0, flip=False):
    a_rows, b_rows = [], []
    for p in range(n_players):
        for g in range(per_player):
            key = {"player_id": f"P{p}", "game_id": f"00226{p:02d}{g:03d}", "actual_fp": 30.0,
                "evidence_cutoff": "2026-12-28T23:57:44Z", "result_input_version": "r1"}
            sign = -1 if (g % 2 and flip) else 1
            a_rows.append({**key, "model_id": "A", "error": sign * champion_err, "interval80": [-3.0, 3.0]})
            b_rows.append({**key, "model_id": "B", "error": sign * challenger_err, "interval80": [-0.5, 0.5]})
    return a_rows, b_rows


def test_w_identical_samples_paired_difference_by_hand():
    a_rows, b_rows = _pairs()
    out = ev.paired_compare(a_rows, b_rows, challenger="B", seed=7)
    assert out["n_identical_rows"] == 125 and out["players"] == 25
    assert out["champion"]["mae"] == pytest.approx(2.0) and out["challenger"]["mae"] == pytest.approx(1.0)
    assert out["champion"]["rmse"] == pytest.approx(2.0) and out["challenger"]["bias"] == pytest.approx(1.0)
    assert out["champion"]["coverage80"] == pytest.approx(1.0) and out["challenger"]["coverage80"] == pytest.approx(0.0)
    assert out["paired_abs_error_difference"] == pytest.approx(-1.0)      # 1.0 - 2.0 on every row
    lo, hi = out["paired_difference_ci95"]
    assert lo == pytest.approx(-1.0) and hi == pytest.approx(-1.0)          # constant difference -> degenerate CI
    assert out["method"].startswith("player-cluster bootstrap") and out["bootstrap"] == ei.BOOTSTRAP
    assert out["promotion"] == ge.NO_PROMOTION


def test_w_small_identical_sample_is_insufficient():
    a_rows, b_rows = _pairs(n_players=5, per_player=2)
    out = ev.paired_compare(a_rows, b_rows, challenger="B", seed=7)
    assert out["status"] == ge.INSUFFICIENT_EVIDENCE and out["verdict"] == ge.KEEP_CHAMPION


def test_x_unequal_samples_are_rejected():
    a_rows, b_rows = _pairs()
    with pytest.raises(ev.UnequalSampleError):
        ev.paired_compare(a_rows[:-1], b_rows, challenger="B", seed=7)


@pytest.mark.parametrize("field,value", [("actual_fp", 31.0), ("evidence_cutoff", "2026-12-28T20:00:00Z"),
    ("result_input_version", "r2")])
def test_x_pairs_must_share_actual_result_cutoff_and_result_version(field, value):
    a_rows, b_rows = _pairs()
    b_rows[3] = {**b_rows[3], field: value}
    with pytest.raises(ev.UnequalSampleError):
        ev.paired_compare(a_rows, b_rows, challenger="B", seed=7)


def test_x_store_comparison_uses_only_identical_eligible_rows(tmp_path):
    chosen = store(tmp_path, shadow=True)
    a = champion(chosen)
    dropped = a[0]["player_id"]
    boxes = {r["player_id"]: box(pts=12, minutes=20) for r in a}
    game, logs = game_for(chosen, boxes)
    identities = [i for i in identities_for(chosen) if i["nba_player_id"] != dropped]
    out = _run(chosen, [game], logs, identities=identities)
    comp = next(c for c in out["comparisons"] if c["challenger_id"] == "B")
    assert comp["n_identical_rows"] == len(a) - 1
    assert comp["status"] == ge.INSUFFICIENT_EVIDENCE and comp["verdict"] == ge.KEEP_CHAMPION


# ---------------------------------------------------------------- AA/AB. labels

def test_aa_ab_synthetic_store_is_labelled_synthetic_and_never_genuine(tmp_path):
    chosen = store(tmp_path, shadow=True)
    game, logs = game_for(chosen, _all_play(chosen))
    out = _run(chosen, [game], logs)
    assert out["label"] == sel.SYNTHETIC_TEST and out["evidence_label"] == ev.SYNTHETIC_LABEL
    assert out["genuine_evaluated"] == 0 and out["genuine_recorded"] == 0
    assert out["sections"]["genuine_pregame_evaluation"]["label"] == ev.SYNTHETIC_LABEL
    assert out["sections"]["shadow_model_comparison"]["label"] == ev.SYNTHETIC_LABEL
    assert out["evaluation_version"] == ev.EVALUATION_VERSION
    assert "not genuine" in out["headline"]


def test_aa_historical_numbers_are_never_reported_as_genuine():
    hist = ev.historical_reference()
    assert hist["label"] == "HISTORICAL BACKTEST" and hist["champion_mae"] == pytest.approx(7.4432)
    assert "not genuine" in hist["note"].lower()


# ---------------------------------------------------------------- J/AD. champion protection, no promotion

def test_ad_small_batch_never_changes_the_champion():
    a_rows, b_rows = _pairs(n_players=25, per_player=5)
    comp = ev.paired_compare(a_rows, b_rows, challenger="B", seed=3)
    out = ev.champion_protection([comp])
    assert out["champion"] == "A" and out["champion_changed"] is False
    assert out["verdict"] == "KEEP CHAMPION" and out["promotion"] == "PROMOTION NOT JUSTIFIED"
    crit = {c["id"]: c["passed"] for c in out["evaluations"][0]["criteria"]}
    assert crit[6] is False and crit[7] is False      # 04a: >= 3,000 player-games / decision validation


def test_ad_even_a_large_better_sample_is_never_an_automatic_promotion():
    a_rows, b_rows = _pairs(n_players=220, per_player=15)
    comp = ev.paired_compare(a_rows, b_rows, challenger="B", seed=3)
    out = ev.champion_protection([comp])
    assert out["champion"] == "A" and out["champion_changed"] is False
    assert out["promotion"] in ("PROMOTION NOT JUSTIFIED", ge.PROMOTION_PENDING)


def test_j_promotion_criteria_are_the_unchanged_04a_rules():
    assert champ.MAX_WALL_SECONDS == 600.0 and champ.CHAMPION == "A"
    assert ev.champion_protection.__module__ == "app.learning.v2332_evaluation"
    assert ev.CRITERIA_SOURCE == "app.learning.champion.evaluate (04a, unchanged)"


# ---------------------------------------------------------------- H. pattern re-test

def test_h_framework_constants_are_the_preregistered_ones():
    assert (ei.MIN_ROWS, ei.MIN_PLAYERS, ei.BOOTSTRAP, ei.FDR_Q, ei.STABILITY_SEEDS, ei.STABILITY_MIN_SHARE) == \
        (100, 20, 2000, 0.10, 20, 0.9)
    assert [p["id"] for p in ge.PATTERNS] == ["A-rest-back-to-back", "A-recent-hot", "A-opponent-1610612749",
        "A-opponent-1610612738"]


def test_h_no_genuine_rows_is_insufficient_genuine_evidence():
    out = ev.pattern_retest([])
    assert [p["label"] for p in out["patterns"]] == [ev.INSUFFICIENT_GENUINE] * 4
    assert out["corrective_weights_applied"] is False and out["fdr_q"] == ei.FDR_Q


def test_h_a_strong_synthetic_back_to_back_pattern_persists_after_fdr():
    rows = []
    for p in range(30):
        for g in range(8):
            b2b = g < 4
            rows.append({"player_id": f"P{p}", "error": (3.0 if b2b else 0.0) + (0.5 if g % 2 else -0.5),
                "rest_days": 0 if b2b else 2, "opponent_id": "X", "recent_delta": None})
    out = ev.pattern_retest(rows)
    rest = next(p for p in out["patterns"] if p["id"] == "A-rest-back-to-back")
    assert rest["n"] == 120 and rest["label"] == ge.SUPPORTED_PATTERN and rest["fdr_survives"] is True
    others = [p for p in out["patterns"] if p["id"] != "A-rest-back-to-back"]
    assert all(p["label"] == ev.INSUFFICIENT_GENUINE for p in others)


# ---------------------------------------------------------------- I. diagnostic records

def test_i_diagnostic_record_fields_and_classes(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen, {target["player_id"]: box(**BOX_45_5)}))
    out = _run(chosen, [game], logs)
    records = ev.diagnostic_records(out, chosen.records, games=[game])
    rec = next(r for r in records if r["prediction_id"] == target["prediction_id"])
    for key in ("prediction_id", "player_id", "nba_game_id", "model_version", "prediction_created_at",
            "actual_result_imported_at", "predicted_fp", "actual_fp", "signed_error", "absolute_error",
            "minutes_evidence", "participation_evidence", "recent_form", "rest_context", "opponent",
            "source_freshness", "data_completeness", "known_limitations", "explanations", "label"):
        assert key in rec
    assert rec["label"] == ev.SYNTHETIC_LABEL
    assert rec["signed_error"] == pytest.approx(45.5 - target["expected_fantasy_points"])
    classes = {e["class"] for e in rec["explanations"]}
    assert classes <= {ei.SUPPORTED, ei.UNVERIFIED_HYPOTHESIS, ei.INSUFFICIENT}
    assert ei.SUPPORTED not in classes                 # no genuine pattern support exists
    assert not any("injur" in str(e).lower() or "coach" in str(e).lower() for e in rec["explanations"])


def test_i_a_large_error_alone_never_creates_a_supported_factor(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen, {target["player_id"]: box(pts=90, minutes=40)}))
    out = _run(chosen, [game], logs)
    rec = next(r for r in ev.diagnostic_records(out, chosen.records, games=[game])
        if r["prediction_id"] == target["prediction_id"])
    assert all(e["class"] != ei.SUPPORTED for e in rec["explanations"])


# ---------------------------------------------------------------- determinism

def test_evaluation_is_deterministic(tmp_path):
    chosen = store(tmp_path, shadow=True)
    game, logs = game_for(chosen, _all_play(chosen))
    one = _run(chosen, [game], logs)
    two = _run(chosen, [game], logs)
    blob = lambda d: hashlib.sha256(ds.canonical_bytes({k: v for k, v in d.items()})).hexdigest()
    assert blob(one) == blob(two)
