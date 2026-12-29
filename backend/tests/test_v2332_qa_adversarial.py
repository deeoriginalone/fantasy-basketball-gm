"""V2.3.3.2 independent QA - adversarial tests (Basketball QA Test Engineer, not the implementer).

Every expected number below is computed BY HAND in comments from the raw components with the league formula
FP = PTS + 1.2 REB + 1.5 AST + 3 BLK + 3 STL - TO; the code under test is never used to derive an expectation.
All stores and box scores are SYNTHETIC TEST fixtures (tmp_path / in-memory). No database, network, provider,
Yahoo or Git access. Known defects are pinned with strict xfail and the QA finding id (see 16-independent-qa.md).
Updated to the V2.3.3.2 Fix Round 1 contracts (result-time players_nba directory for DNP, 3-minute per-side bound,
raw-input status class in upgrade()).
"""

import copy
import math
import random

import pytest

from test_v2331_store_selection import _identity
from test_v2332_capture3 import _raw as _raw3
from test_v2332_fixtures import FIELDS, LEAGUE, OBSERVED, RESULT_IMPORTED, TIPOFF, box, champion, complete_game, game_for, \
    identities_for, store, teams_of, with_records

from app.learning import capture as cap
from app.learning import dataset as ds
from app.learning import error_intelligence as ei
from app.learning import genuine_evaluation as ge
from app.learning import status_semantics as ss
from app.learning import store_selection as sel
from app.learning import v2332_capture_schema as c3
from app.learning import v2332_completeness as comp
from app.learning import v2332_evaluation as ev


def _directory(chosen):
    """Fix Round 1 contract: result-time players_nba rows (imported after tipoff, before observation) on the
    captured team for every captured player. Supplied by default so DNP paths can be proven."""
    return [{"nba_player_id": r["player_id"], "team_id": r["team_id"], "imported_at": RESULT_IMPORTED}
        for r in champion(chosen)]


def _run(chosen, games, logs, *, observed_at=OBSERVED, identities=None, previous=None, league_key=LEAGUE,
        directory=...):
    return ev.evaluate(chosen, games, logs, FIELDS, observed_at=observed_at, result_input_version="qa-synthetic-1",
        league_key=league_key, identities=identities_for(chosen) if identities is None else identities,
        previous=previous, directory=_directory(chosen) if directory is ... else directory)


def _row(out, player, model="A"):
    return next(r for r in out["rows"] if r["player_id"] == player and r["model_id"] == model)


def _all_play(chosen, special=None):
    boxes = {r["player_id"]: box(pts=10, minutes=20) for r in champion(chosen)}
    boxes.update(special or {})
    return boxes


# ================================================================ QA-E: FP arithmetic from raw components

# Real persisted Driveway Dudes scoring settings (verbatim shape of the read-only extract
# qa-work/v2332-genuine-evaluation/data/raw-v2332/league_settings.json, league 478.l.50505).
REAL_SCORING = {"categories": [{"name": "PTS", "stat_id": "12", "value": 1}, {"name": "REB", "stat_id": "15",
    "value": 1.2}, {"name": "AST", "stat_id": "16", "value": 1.5}, {"name": "BLK", "stat_id": "18", "value": 3},
    {"name": "ST", "stat_id": "17", "value": 3}, {"name": "TO", "stat_id": "19", "value": -1}],
    "scoring_type": "headpoint"}


def test_qa_e1_real_league_settings_map_to_the_owner_formula():
    fields = ds.scoring_fields_from_settings(REAL_SCORING)
    assert fields == {"PTS": 1.0, "REB": 1.2, "AST": 1.5, "BLK": 3.0, "STL": 3.0, "TOV": -1.0}


@pytest.mark.parametrize("line,expected", [
    # 27 + 1.2*8 (9.6) + 1.5*6 (9.0) + 3*1 (3) + 3*2 (6) - 4  = 50.6
    (dict(pts=27, reb=8, ast=6, blk=1, stl=2, tov=4), 50.6),
    # 31 + 1.2*12 (14.4) + 1.5*11 (16.5) + 0 + 3*3 (9) - 5     = 65.9
    (dict(pts=31, reb=12, ast=11, blk=0, stl=3, tov=5), 65.9),
    # 0 + 0 + 0 + 0 + 0 - 3: negative FP is legal              = -3.0
    (dict(pts=0, reb=0, ast=0, blk=0, stl=0, tov=3), -3.0),
    # 2 + 1.2*1 (1.2) + 1.5*1 (1.5) + 3*4 (12) + 0 - 0          = 16.7
    (dict(pts=2, reb=1, ast=1, blk=4, stl=0, tov=0), 16.7),
    # 0 everything (explicit zero line)                        = 0.0
    (dict(), 0.0),
])
def test_qa_e2_actual_fp_hand_arithmetic(line, expected):
    fp, components = ev.actual_fp_from_components(box(**line, minutes=30), ds.scoring_fields_from_settings(
        REAL_SCORING))
    assert fp == pytest.approx(expected, abs=1e-9)
    assert set(components) == {"PTS", "REB", "AST", "BLK", "STL", "TOV"}      # raw components preserved


def test_qa_e3_nba_points_are_never_used_as_fantasy_points():
    # 27 NBA points, but Yahoo FP = 50.6 (hand, above); a FANTASY_PTS / NBA_FANTASY_PTS field must be ignored
    fp, _ = ev.actual_fp_from_components(box(pts=27, reb=8, ast=6, blk=1, stl=2, tov=4, NBA_FANTASY_PTS=12.3,
        FANTASY_PTS=0.0), FIELDS)
    assert fp == pytest.approx(50.6) and fp != 27


@pytest.mark.parametrize("bad", [None, True, "3", float("inf"), -1, float("nan")])
def test_qa_e4_invalid_component_values_are_rejected_not_zeroed(bad):
    payload = box(pts=10, reb=4, minutes=30)
    payload["AST"] = bad
    with pytest.raises(ev.ScoringInputError):
        ev.actual_fp_from_components(payload, FIELDS)


def test_qa_e5_empty_scoring_settings_never_fall_back_to_a_formula():
    with pytest.raises(ev.ScoringInputError):
        ev.actual_fp_from_components(box(pts=10), {})


def test_qa_e6_fractional_counting_stat_is_invalid():
    with pytest.raises(ev.ScoringInputError):
        ev.actual_fp_from_components(box(pts=10, reb=2.5, minutes=30), FIELDS)


# ================================================================ QA-Z: metrics by hand

def test_qa_z1_metrics_odd_sample_by_hand():
    # errors 5, -3, 0.5, -7.5, 2
    # |e| = 5, 3, 0.5, 7.5, 2 -> sum 18 -> MAE 3.6 ; sorted |e| 0.5 2 3 5 7.5 -> median 3
    # e^2 = 25 + 9 + 0.25 + 56.25 + 4 = 94.5 -> /5 = 18.9 -> RMSE sqrt(18.9) = 4.3474130...
    # sum e = -3 -> bias -0.6 ; coverage 5/8 = 0.625 ; exclusion 1/8 = 0.125
    rows = [{"error": e, "player_id": f"P{i}"} for i, e in enumerate((5.0, -3.0, 0.5, -7.5, 2.0))]
    out = ev.metrics(rows, recorded=8, excluded=1, pending=2)
    assert out["n"] == 5
    assert out["mae"] == pytest.approx(3.6)
    assert out["rmse"] == pytest.approx(4.347413023856832)
    assert out["bias"] == pytest.approx(-0.6)
    assert out["median_abs_error"] == pytest.approx(3.0)
    assert out["coverage"] == pytest.approx(0.625) and out["exclusion_rate"] == pytest.approx(0.125)


def test_qa_z2_missing_error_is_not_a_zero_error():
    # A row whose error is None (missing result) must not enter n, MAE, RMSE, bias or median.
    rows = [{"error": 4.0, "player_id": "P1"}, {"error": None, "player_id": "P2"}, {"error": -2.0, "player_id": "P3"}]
    out = ev.metrics(rows, recorded=3, excluded=0, pending=1)
    assert out["n"] == 2
    assert out["mae"] == pytest.approx(3.0)            # (4 + 2) / 2 ; a zero would have given 2.0
    assert out["bias"] == pytest.approx(1.0)           # (4 - 2) / 2
    assert out["median_abs_error"] == pytest.approx(3.0)
    assert out["rmse"] == pytest.approx(math.sqrt(10.0))  # (16 + 4) / 2


def test_qa_y1_store_level_signed_error_metrics_by_hand(tmp_path):
    """Two champion players get hand-computed lines; everyone else 10 PTS (10.0 FP)."""
    chosen = store(tmp_path, shadow=True)
    a = champion(chosen)
    p1, p2 = a[0], a[1]
    lines = {p1["player_id"]: box(pts=27, reb=8, ast=6, blk=1, stl=2, tov=4, minutes=36),   # 50.6
             p2["player_id"]: box(pts=0, reb=0, ast=0, blk=0, stl=0, tov=3, minutes=12)}     # -3.0
    game, logs = game_for(chosen, _all_play(chosen, lines))
    out = _run(chosen, [game], logs)
    actual = {r["player_id"]: 10.0 for r in a}
    actual[p1["player_id"]], actual[p2["player_id"]] = 50.6, -3.0
    for model in ("A", "B"):
        recs = [r for r in chosen.records if r["model_id"] == model]
        errors = [actual[r["player_id"]] - r["expected_fantasy_points"] for r in recs]
        m = out["by_model"][model]["metrics"]
        assert m["n"] == len(recs)
        assert m["mae"] == pytest.approx(sum(abs(e) for e in errors) / len(errors))
        assert m["rmse"] == pytest.approx(math.sqrt(sum(e * e for e in errors) / len(errors)))
        assert m["bias"] == pytest.approx(sum(errors) / len(errors))
        srt = sorted(abs(e) for e in errors)
        mid = len(srt) // 2
        median = srt[mid] if len(srt) % 2 else (srt[mid - 1] + srt[mid]) / 2
        assert m["median_abs_error"] == pytest.approx(median)
        for rec in recs:
            row = _row(out, rec["player_id"], model)
            assert row["error"] == pytest.approx(actual[rec["player_id"]] - rec["expected_fantasy_points"])
            assert row["predicted_fp"] == rec["expected_fantasy_points"]     # sign: actual - predicted


# ================================================================ QA-W/X: paired comparison

def _hetero_pairs(n_players=25):
    """Per player: 2 even games (champion +2.0, challenger +1.0) and 2 odd games (champion -3.0, challenger
    -(3.0 + 0.1 p)). Paired |error| differences: even -1.0, odd +0.1 p. Per-player mean (-2 + 0.2 p) / 4."""
    a_rows, b_rows = [], []
    for p in range(n_players):
        for g in range(4):
            key = {"player_id": f"P{p:02d}", "game_id": f"0022600{p:02d}{g}", "actual_fp": 25.0,
                "evidence_cutoff": "2026-12-28T23:57:44Z", "result_input_version": "r1"}
            if g % 2 == 0:
                a_err, b_err = 2.0, 1.0
            else:
                a_err, b_err = -3.0, -(3.0 + 0.1 * p)
            a_rows.append({**key, "model_id": "A", "error": a_err})
            b_rows.append({**key, "model_id": "B", "error": b_err})
    return a_rows, b_rows


def _independent_cluster_ci(a_rows, b_rows, seed):
    """Independent re-implementation of a player-cluster bootstrap of the mean paired |error| difference."""
    sums, counts = {}, {}
    for a, b in zip(a_rows, b_rows):
        d = abs(b["error"]) - abs(a["error"])
        sums[a["player_id"]] = sums.get(a["player_id"], 0.0) + d
        counts[a["player_id"]] = counts.get(a["player_id"], 0) + 1
    players = sorted(sums)
    rng = random.Random(seed)
    means = []
    for _ in range(2000):
        pick = rng.choices(range(len(players)), k=len(players))
        means.append(sum(sums[players[i]] for i in pick) / sum(counts[players[i]] for i in pick))
    means.sort()

    def q(p):
        pos = p * (len(means) - 1)
        lo = math.floor(pos)
        hi = min(lo + 1, len(means) - 1)
        return means[lo] + (means[hi] - means[lo]) * (pos - lo)
    return [round(q(0.025), 6), round(q(0.975), 6)]


def test_qa_w1_paired_metrics_by_hand():
    a_rows, b_rows = _hetero_pairs()
    out = ev.paired_compare(a_rows, b_rows, challenger="B", seed=11)
    # champion |e| per player: 2, 2, 3, 3 -> MAE 2.5 ; e^2 4 4 9 9 -> RMSE sqrt(6.5) ; bias (2+2-3-3)/4 = -0.5
    assert out["n_identical_rows"] == 100 and out["players"] == 25
    assert out["champion"]["mae"] == pytest.approx(2.5)
    assert out["champion"]["rmse"] == pytest.approx(math.sqrt(6.5))
    assert out["champion"]["bias"] == pytest.approx(-0.5)
    # challenger: mean over p of (1 + 1 + 2 (3 + 0.1 p)) / 4 = (8 + 0.2 * mean p) / 4, mean p = 12 -> 2.6
    assert out["challenger"]["mae"] == pytest.approx(2.6)
    # paired difference mean: -0.5 + 0.05 * 12 = +0.1 (challenger worse)
    assert out["paired_abs_error_difference"] == pytest.approx(0.1)
    assert out["challenger"]["mae"] - out["champion"]["mae"] == pytest.approx(out["paired_abs_error_difference"])
    assert out["verdict"] == ge.KEEP_CHAMPION and out["promotion"] == ge.NO_PROMOTION


def test_qa_w2_cluster_bootstrap_matches_an_independent_implementation_and_is_deterministic():
    a_rows, b_rows = _hetero_pairs()
    one = ev.paired_compare(a_rows, b_rows, challenger="B", seed=11)
    two = ev.paired_compare(list(reversed(a_rows)), list(reversed(b_rows)), challenger="B", seed=11)
    assert one["paired_difference_ci95"] == two["paired_difference_ci95"]           # order-invariant
    assert one["seed"] == "11:B"
    expected = _independent_cluster_ci(a_rows, b_rows, "11:B")
    assert one["paired_difference_ci95"] == pytest.approx(expected, abs=1e-6)
    lo, hi = one["paired_difference_ci95"]
    assert lo < 0.1 < hi and hi - lo > 0.05                                         # genuinely non-degenerate
    other = ev.paired_compare(a_rows, b_rows, challenger="B", seed=12)
    assert other["paired_difference_ci95"] != one["paired_difference_ci95"]          # the seed matters


def test_qa_w3_cluster_bootstrap_resamples_players_not_rows():
    # One player carries all of the difference: a row bootstrap would give a much narrower interval than resampling
    # 25 player clusters where 24 contribute 0 and one contributes 4 rows of -4. Point estimate -16/100 = -0.16.
    a_rows, b_rows = _hetero_pairs()
    for a, b in zip(a_rows, b_rows):
        a["error"] = 2.0
        b["error"] = 2.0 if a["player_id"] != "P00" else 6.0      # only P00 differs: 6 - 2 = +4 on 4 rows
    out = ev.paired_compare(a_rows, b_rows, challenger="B", seed=5)
    assert out["paired_abs_error_difference"] == pytest.approx(16 / 100)
    lo, hi = out["paired_difference_ci95"]
    assert lo == pytest.approx(0.0)              # >= 2.5% of resamples omit P00 entirely: (24/25)^25 = 36%
    assert hi > 16 / 100


def test_qa_x1_unequal_or_mismatched_samples_are_rejected():
    a_rows, b_rows = _hetero_pairs()
    with pytest.raises(ev.UnequalSampleError):                         # challenger has an extra row
        ev.paired_compare(a_rows, b_rows + [{**b_rows[0], "game_id": "0022699999"}], challenger="B")
    with pytest.raises(ev.UnequalSampleError):                         # duplicated row on one side
        ev.paired_compare(a_rows + [a_rows[0]], b_rows + [b_rows[1]], challenger="B")
    swapped = copy.deepcopy(b_rows)
    swapped[0]["game_id"] = "0022600999"                               # same count, different identity
    with pytest.raises(ev.UnequalSampleError):
        ev.paired_compare(a_rows, swapped, challenger="B")


def test_qa_x2_store_comparison_never_pairs_a_scored_champion_with_an_unscored_challenger(tmp_path):
    chosen = store(tmp_path, shadow=True)
    a = champion(chosen)
    leak_b = next(r for r in chosen.records if r["model_id"] == "B" and r["player_id"] == a[0]["player_id"])
    leak_b = copy.deepcopy(leak_b)
    leak_b["source_import_timestamps"]["player_game_logs"] = "2026-12-29T06:30:00+00:00"   # B row leaks
    leak_b["classification"] = cap.classify_existing(leak_b)
    leak_b = _identity(leak_b)
    records = [leak_b if (r["model_id"] == "B" and r["player_id"] == a[0]["player_id"]) else r
        for r in chosen.records]
    game, logs = game_for(chosen, _all_play(chosen))
    out = _run(with_records(chosen, records), [game], logs)
    assert _row(out, a[0]["player_id"], "A")["bucket"] == ge.EVALUATED
    assert _row(out, a[0]["player_id"], "B")["bucket"] == ge.EXCLUDED
    comp_b = next(c for c in out["comparisons"] if c["challenger_id"] == "B")
    assert comp_b["n_identical_rows"] == len(a) - 1


# ================================================================ missing != zero, missing log != DNP

def test_qa_m1_missing_component_never_produces_a_zero_fp_row(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    payload = box(pts=10, reb=3, minutes=20)
    del payload["BLK"]
    game, logs = game_for(chosen, _all_play(chosen, {target["player_id"]: payload}))
    out = _run(chosen, [game], logs)
    row = _row(out, target["player_id"])
    assert row["bucket"] == ge.PENDING and row["actual_fp"] is None and row["error"] is None
    assert row["reason"].startswith(ev.EX_COMPLETENESS)
    assert all(r["actual_fp"] is None for r in out["rows"])           # whole game unverified, nothing scored
    assert out["counts"]["participation_only"] == 0


def test_qa_m2_explicit_null_component_is_missing_not_zero(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen, {target["player_id"]: box(pts=10, stl=None, minutes=20)}))
    out = _run(chosen, [game], logs)
    assert _row(out, target["player_id"])["bucket"] == ge.PENDING
    assert out["counts"]["evaluated"] == 0


def test_qa_m3_missing_log_of_a_scoreless_appearance_is_not_a_dnp(tmp_path):
    """The target played 18 scoreless minutes; his log is missing. Points still reconcile, minutes do not ->
    the game is unverified and the target stays PENDING, never a verified DNP."""
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen, {target["player_id"]: box(pts=0, reb=3, minutes=18)}))
    logs = [r for r in logs if r["nba_player_id"] != target["player_id"]]
    out = _run(chosen, [game], logs)
    row = _row(out, target["player_id"])
    assert row["bucket"] == ge.PENDING and row["reason"].startswith(ev.EX_COMPLETENESS)
    assert out["counts"]["participation_only"] == 0


def _thirteen_row_home(short_minutes, drop_short):
    """Real-shape side (the real store-2 sides have ~13 rows). Hand arithmetic:
    home T1: 11 x (18 min, 2 pts) = 198 min / 22 pts; SHORT (short_minutes, 0 pts, 2 reb); BIG (42 - short_minutes,
    10 pts) -> 198 + short + 42 - short = 240 min = 5 x 48; points 22 + 0 + 10 = 32. Away T2: 5 x (48 min, 10 pts)
    = 240 min / 50 pts. complete_game's bench filler rows are removed and the hand scores restored."""
    players = {f"H{i}": ("T1", box(pts=2, minutes=18)) for i in range(11)}
    players["SHORT"] = ("T1", box(pts=0, reb=2, minutes=short_minutes))
    players["BIG"] = ("T1", box(pts=10, minutes=42 - short_minutes))
    players.update({f"A{i}": ("T2", box(pts=10, minutes=48)) for i in range(5)})
    game, logs = complete_game("0022600960", "T1", "T2", players)
    logs = [r for r in logs if not str(r["nba_player_id"]).startswith("BENCH-")]
    game["source_payload"]["homeTeam_score"], game["source_payload"]["awayTeam_score"] = 32, 50
    if drop_short:
        logs = [r for r in logs if r["nba_player_id"] != "SHORT"]
    return game, logs


def test_qa_m4_real_shape_side_missing_a_4_minute_scoreless_log_is_unverified():
    """QA-F2 (pre-fix: 0.5 min x 12 rows = 6 min tolerance hid this) - Fix Round 1: 4 > 3 min per-side bound."""
    complete, logs = _thirteen_row_home(4, drop_short=False)
    assert comp.assess_game(complete, logs, FIELDS, observed_at=OBSERVED)["state"] == comp.COMPLETE
    game, logs = _thirteen_row_home(4, drop_short=True)
    assert comp.assess_game(game, logs, FIELDS, observed_at=OBSERVED)["state"] == comp.UNVERIFIED


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="QA-F2 residual (LOW, documented bound): a missing log "
    "for a scoreless appearance of <= 3 minutes (MINUTES_TOLERANCE_PER_SIDE) still reconciles, so such a player can "
    "still be labelled a verified DNP")
def test_qa_m4b_missing_2_minute_scoreless_log_is_still_undetectable():
    game, logs = _thirteen_row_home(2, drop_short=True)
    assert comp.assess_game(game, logs, FIELDS, observed_at=OBSERVED)["state"] == comp.UNVERIFIED


def test_qa_m4c_dnp_without_a_result_time_directory_fails_closed(tmp_path):
    """Fix Round 1 contract (DQ M1 / G-M1): no players_nba directory -> never a DNP; EXCLUDED UNKNOWN TEAM MEMBERSHIP."""
    chosen = store(tmp_path, shadow=False)
    dnp = champion(chosen)[0]
    boxes = _all_play(chosen)
    del boxes[dnp["player_id"]]
    game, logs = game_for(chosen, boxes)
    row = _row(_run(chosen, [game], logs, directory=None), dnp["player_id"])
    assert row["bucket"] == ge.EXCLUDED and row["reason"].startswith(ge.EX_MEMBERSHIP)
    assert row["actual_fp"] is None
    moved = [{**d, "team_id": "T9"} if d["nba_player_id"] == dnp["player_id"] else d for d in _directory(chosen)]
    row = _row(_run(chosen, [game], logs, directory=moved), dnp["player_id"])
    assert row["bucket"] == ge.EXCLUDED                     # directory places him elsewhere at result time
    pregame = [{**d, "imported_at": TIPOFF} for d in _directory(chosen)]
    row = _row(_run(chosen, [game], logs, directory=pregame), dnp["player_id"])
    assert row["bucket"] == ge.EXCLUDED                     # imported at tipoff = pregame membership only


def test_qa_m5_verified_dnp_carries_no_fp_and_no_error(tmp_path):
    chosen = store(tmp_path, shadow=True)
    dnp = champion(chosen)[0]
    boxes = _all_play(chosen)
    del boxes[dnp["player_id"]]                       # never on the floor: no log, box score reconciles
    game, logs = game_for(chosen, boxes)
    out = _run(chosen, [game], logs)
    for model in ("A", "B"):
        row = _row(out, dnp["player_id"], model)
        assert row["bucket"] == ge.PARTICIPATION
        assert row["actual_fp"] is None and row["error"] is None and row["abs_error"] is None
    assert out["by_model"]["A"]["metrics"]["n"] == len(champion(chosen)) - 1       # DNP not in MAE


def test_qa_m6_opponent_side_incomplete_blocks_own_side_dnp(tmp_path):
    """Own team's box score reconciles, opponent's does not: the whole game is unverified (conservative)."""
    chosen = store(tmp_path, shadow=False)
    dnp = champion(chosen)[0]
    boxes = _all_play(chosen)
    del boxes[dnp["player_id"]]
    game, logs = game_for(chosen, boxes)
    other_side = "awayTeam_score" if dnp["home"] else "homeTeam_score"
    game["source_payload"][other_side] += 3
    row = _row(_run(chosen, [game], logs), dnp["player_id"])
    assert row["bucket"] == ge.PENDING


def test_qa_m7_own_team_logs_imported_before_tipoff_keep_dnp_pending(tmp_path):
    chosen = store(tmp_path, shadow=False)
    dnp = champion(chosen)[0]
    boxes = _all_play(chosen)
    del boxes[dnp["player_id"]]
    game, logs = game_for(chosen, boxes)
    for r in logs:
        if r["team_id"] == dnp["team_id"]:
            r["imported_at"] = "2026-12-29T00:10:00+00:00"           # before the 00:30 tipoff
    row = _row(_run(chosen, [game], logs), dnp["player_id"])
    assert row["bucket"] == ge.PENDING and row["reason"].startswith(ev.EX_COMPLETENESS)


def test_qa_m8_log_imported_exactly_at_tipoff_is_not_a_result():
    game, logs = complete_game("0022600901", "T1", "T2", {"P1": ("T1", box(pts=10, minutes=30))})
    for r in logs:
        r["imported_at"] = TIPOFF
    out = comp.assess_game(game, logs, FIELDS, observed_at=OBSERVED)
    assert out["state"] == comp.UNVERIFIED


# ================================================================ postponed / cancelled / not final

@pytest.mark.parametrize("text,state", [("Postponed", comp.POSTPONED), ("Cancelled", comp.CANCELLED),
    ("Canceled", comp.CANCELLED)])
def test_qa_p1_postponed_or_cancelled_rows_are_excluded_and_unscored(tmp_path, text, state):
    chosen = store(tmp_path, shadow=True)
    game, logs = game_for(chosen, _all_play(chosen))
    game["source_payload"]["gameStatusText"] = game["game_status"] = text
    out = _run(chosen, [game], logs)
    assert {r["bucket"] for r in out["rows"]} == {ge.EXCLUDED}
    assert {r["reason"] for r in out["rows"]} == {state}
    assert all(r["actual_fp"] is None for r in out["rows"])
    assert out["by_model"]["A"]["metrics"]["mae"] is None


@pytest.mark.parametrize("code,text,postponed", [(3, "Final", "Y"), (2, "Q3 5:12", "N"), (3, "Final/2OT", "N"),
    ("3", "Final", "N"), (True, "Final", "N")])
def test_qa_p2_final_lookalikes_are_never_scored(tmp_path, code, text, postponed):
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    game["source_payload"].update({"gameStatus": code, "gameStatusText": text, "postponedStatus": postponed})
    game["game_status"] = text
    out = _run(chosen, [game], logs)
    assert out["counts"]["evaluated"] == 0 and out["counts"]["participation_only"] == 0


def test_qa_p3_overtime_text_must_match_the_minutes():
    """Final/OT means 5 x 53 = 265 team minutes; a regulation-length (240) box score under Final/OT is incomplete."""
    game, logs = complete_game("0022600902", "T1", "T2", {"P1": ("T1", box(pts=10, minutes=30))})
    game["source_payload"]["gameStatusText"] = game["game_status"] = "Final/OT"
    out = comp.assess_game(game, logs, FIELDS, observed_at=OBSERVED)
    assert out["state"] == comp.UNVERIFIED


# ================================================================ wrong game / player / team / league

def test_qa_k1_players_log_filed_under_another_game_is_not_his_result(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen))
    for r in logs:
        if r["nba_player_id"] == target["player_id"]:
            r["game_id"] = "0022600999"
    out = _run(chosen, [game], logs)
    row = _row(out, target["player_id"])
    assert row["bucket"] == ge.PENDING and row["actual_fp"] is None          # team sums no longer reconcile


def test_qa_l1_impostor_log_with_the_targets_stats_is_never_attributed(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen, {target["player_id"]: box(pts=27, reb=8, ast=6, blk=1, stl=2,
        tov=4, minutes=20)}))
    for r in logs:
        if r["nba_player_id"] == target["player_id"]:
            r["nba_player_id"] = "IMPOSTOR-1"
    row = _row(_run(chosen, [game], logs), target["player_id"])
    assert row["actual_fp"] is None and row["error"] is None
    assert row["bucket"] == ge.PARTICIPATION          # reconciled box score without his log: participation only


def test_qa_l2_prediction_for_a_player_on_a_team_not_in_the_game_is_never_scored(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = copy.deepcopy(champion(chosen)[0])
    target["team_id"] = "T9"
    target = _identity(target)
    records = [target if r["player_id"] == target["player_id"] and r["model_id"] == "A" else r
        for r in chosen.records]
    game, logs = game_for(chosen, _all_play(chosen))
    logs = [r for r in logs if r["nba_player_id"] != target["player_id"]]
    out = _run(with_records(chosen, records), [game], logs)
    row = next(r for r in out["rows"] if r["prediction_id"] == target["prediction_id"])
    assert row["bucket"] in (ge.EXCLUDED, ge.PENDING) and row["actual_fp"] is None
    assert row["bucket"] != ge.PARTICIPATION                                  # never a DNP for a foreign team


@pytest.mark.parametrize("league", ["478.l.50506", "478.l.505050", "", 47850505, None, " 478.l.50505"])
def test_qa_n1_wrong_or_malformed_league_refuses_the_whole_evaluation(tmp_path, league):
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    with pytest.raises(ev.WrongLeagueError):
        _run(chosen, [game], logs, league_key=league)


def test_qa_n2_one_record_from_another_league_refuses_the_whole_evaluation(tmp_path):
    chosen = store(tmp_path, shadow=False)
    records = copy.deepcopy(chosen.records)
    records[-1]["league_key"] = "999.l.1"
    game, logs = game_for(chosen, _all_play(chosen))
    with pytest.raises(ev.WrongLeagueError):
        _run(with_records(chosen, records), [game], logs)


# ================================================================ duplicates

def test_qa_o1_duplicate_result_rows_are_never_double_counted(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen))
    twin = copy.deepcopy(next(r for r in logs if r["nba_player_id"] == target["player_id"]))
    out = _run(chosen, [game], logs + [twin])
    assert out["counts"]["evaluated"] == 0                # duplicate log -> whole game unverified
    assert _row(out, target["player_id"])["bucket"] == ge.PENDING


def test_qa_o2_duplicate_game_rows_are_never_evaluated(tmp_path):
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    out = _run(chosen, [game, copy.deepcopy(game)], logs)
    assert out["counts"]["evaluated"] == 0 and out["counts"]["participation_only"] == 0


def test_qa_o3_duplicate_prediction_id_across_models_refuses(tmp_path):
    chosen = store(tmp_path, shadow=True)
    records = copy.deepcopy(chosen.records)
    b = next(i for i, r in enumerate(records) if r["model_id"] == "B")
    records[b]["prediction_id"] = records[0]["prediction_id"]
    game, logs = game_for(chosen, _all_play(chosen))
    with pytest.raises(ev.EvaluationIntegrityError):
        _run(with_records(chosen, records), [game], logs)


# ================================================================ stat corrections

def test_qa_v1_downward_correction_is_a_new_version_and_the_prediction_is_untouched(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    frozen = copy.deepcopy(chosen.records)
    first_line = box(pts=27, reb=8, ast=6, blk=1, stl=2, tov=4, minutes=36)      # 50.6
    game, logs = game_for(chosen, _all_play(chosen, {target["player_id"]: first_line}))
    first = _run(chosen, [game], logs)
    row1 = _row(first, target["player_id"])
    previous = [{"prediction_id": row1["prediction_id"], "player_id": row1["player_id"], "game_id": row1["game_id"],
        "game_date": "2026-12-28", "predicted_fp": row1["predicted_fp"], "actual_fp": row1["actual_fp"],
        "payload_sha256": row1["payload_sha256"]}]
    frozen_previous = copy.deepcopy(previous)
    # correction: one steal becomes a turnover -> 50.6 - 3 - 1 = 46.6
    corrected = box(pts=27, reb=8, ast=6, blk=1, stl=1, tov=5, minutes=36)
    game2, logs2 = game_for(chosen, _all_play(chosen, {target["player_id"]: corrected}))
    second = _run(chosen, [game2], logs2, previous=previous)
    row2 = _row(second, target["player_id"])
    assert row1["actual_fp"] == pytest.approx(50.6) and row2["actual_fp"] == pytest.approx(46.6)
    assert row2["status"] == "LATE STAT CORRECTION" and row2["previous_actual_fp"] == pytest.approx(50.6)
    assert row2["error"] == pytest.approx(46.6 - target["expected_fantasy_points"])
    assert row2["predicted_fp"] == row1["predicted_fp"] == target["expected_fantasy_points"]
    assert row2["original_prediction_sha256"] == row1["original_prediction_sha256"]
    assert first["result_versions"][row1["game_id"]] != second["result_versions"][row1["game_id"]]
    assert chosen.records == frozen and previous == frozen_previous


def test_qa_v2_identical_rerun_is_not_a_correction(tmp_path):
    chosen = store(tmp_path, shadow=False)
    target = champion(chosen)[0]
    game, logs = game_for(chosen, _all_play(chosen))
    first = _run(chosen, [game], logs)
    row1 = _row(first, target["player_id"])
    previous = [{"prediction_id": row1["prediction_id"], "player_id": row1["player_id"], "game_id": row1["game_id"],
        "game_date": "2026-12-28", "predicted_fp": row1["predicted_fp"], "actual_fp": row1["actual_fp"],
        "payload_sha256": row1["payload_sha256"]}]
    second = _run(chosen, [game], logs, previous=previous)
    assert _row(second, target["player_id"])["status"] == "OBSERVED"
    assert first["result_versions"] == second["result_versions"]


# ================================================================ post-tipoff / leakage / observation time

def test_qa_t1_prediction_created_exactly_at_tipoff_is_late(tmp_path):
    chosen = store(tmp_path, shadow=False)
    late = copy.deepcopy(champion(chosen)[0])
    late["prediction_created_at"] = TIPOFF                                       # equal, not strictly before
    late["classification"] = cap.classify_existing(late)
    assert late["classification"] == cap.LATE_OR_INVALID
    late = _identity(late)
    records = [late if r["prediction_id"] == champion(chosen)[0]["prediction_id"] else r for r in chosen.records]
    game, logs = game_for(chosen, _all_play(chosen))
    row = next(r for r in _run(with_records(chosen, records), [game], logs)["rows"]
        if r["prediction_id"] == late["prediction_id"])
    assert row["bucket"] == ge.EXCLUDED and row["actual_fp"] is None


def test_qa_t2_relabelled_genuine_after_tipoff_is_invalid(tmp_path):
    """A post-tipoff record that still CLAIMS GENUINE PREGAME (relabelled) is excluded, not trusted."""
    chosen = store(tmp_path, shadow=False)
    late = copy.deepcopy(champion(chosen)[0])
    late["prediction_created_at"] = "2026-12-29T00:31:00+00:00"
    late = _identity(late)                                                       # classification left GENUINE
    assert late["classification"] == cap.GENUINE_PREGAME
    records = [late if r["player_id"] == late["player_id"] and r["model_id"] == "A" else r for r in chosen.records]
    game, logs = game_for(chosen, _all_play(chosen))
    row = next(r for r in _run(with_records(chosen, records), [game], logs)["rows"]
        if r["prediction_id"] == late["prediction_id"])
    assert row["bucket"] == ge.EXCLUDED and row["reason"] == ge.EX_INVALID


def test_qa_u1_evidence_cutoff_after_creation_is_leakage(tmp_path):
    chosen = store(tmp_path, shadow=False)
    leak = copy.deepcopy(champion(chosen)[0])
    leak["evidence_cutoff"] = "2026-12-29T00:20:00+00:00"
    leak["prediction_created_at"] = "2026-12-29T00:10:00+00:00"
    leak["classification"] = cap.classify_existing(leak)
    leak = _identity(leak)
    records = [leak if r["player_id"] == leak["player_id"] and r["model_id"] == "A" else r for r in chosen.records]
    game, logs = game_for(chosen, _all_play(chosen))
    row = next(r for r in _run(with_records(chosen, records), [game], logs)["rows"]
        if r["prediction_id"] == leak["prediction_id"])
    assert row["bucket"] == ge.EXCLUDED and row["actual_fp"] is None


def test_qa_u2_observation_before_tipoff_scores_nothing(tmp_path):
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    out = _run(chosen, [game], logs, observed_at="2026-12-29T00:29:59+00:00")
    assert out["counts"]["evaluated"] == 0 and out["counts"]["participation_only"] == 0


def test_qa_u3_naive_observation_instant_is_refused(tmp_path):
    chosen = store(tmp_path, shadow=False)
    game, logs = game_for(chosen, _all_play(chosen))
    with pytest.raises(ValueError):
        _run(chosen, [game], logs, observed_at="2026-12-29T07:00:00")


# ================================================================ store selection / legacy fallback / labels

@pytest.mark.parametrize("store_id", ["v233-pregame-store-1", "latest", "", None, "v233-pregame-store-2 "])
def test_qa_s1_genuine_label_with_a_non_approved_store_id_is_refused(tmp_path, store_id):
    chosen = store(tmp_path, shadow=False)
    forged = type(chosen)(records=chosen.records, provenance={**chosen.provenance, "store_id": store_id},
        evidence_label=sel.GENUINE_PREGAME)
    game, logs = game_for(chosen, _all_play(chosen))
    with pytest.raises(sel.StoreSelectionError):
        _run(forged, [game], logs)


def test_qa_s2_store2_registry_entry_with_forged_records_is_refused(tmp_path):
    """Real store-2 provenance (checksum/count) on synthetic records: count + chain re-verification refuses."""
    chosen = store(tmp_path, shadow=False)
    entry = sel.REGISTRY["v233-pregame-store-2"]
    forged = type(chosen)(records=chosen.records, provenance={**chosen.provenance, "store_id": entry.store_id,
        "sha256": entry.sha256, "count": entry.count}, evidence_label=sel.GENUINE_PREGAME)
    game, logs = game_for(chosen, _all_play(chosen))
    with pytest.raises(sel.StoreSelectionError):
        _run(forged, [game], logs)


@pytest.mark.parametrize("label", ["HISTORICAL BACKTEST", "SHADOW PREDICTION", "genuine pregame", None])
def test_qa_s3_unknown_evidence_labels_are_refused(tmp_path, label):
    chosen = store(tmp_path, shadow=False)
    forged = type(chosen)(records=chosen.records, provenance=chosen.provenance, evidence_label=label)
    game, logs = game_for(chosen, _all_play(chosen))
    with pytest.raises(sel.StoreSelectionError):
        _run(forged, [game], logs)


def test_qa_s4_store1_is_registered_but_never_approved():
    entry = sel.REGISTRY["v233-pregame-store-1"]
    assert entry.approved is False
    approved = sorted(k for k, v in sel.REGISTRY.items() if v.approved and v.evidence_label == sel.GENUINE_PREGAME)
    assert approved == ["v233-pregame-store-2"]


def test_qa_aa1_synthetic_evaluation_with_perfect_accuracy_is_never_genuine(tmp_path):
    """Even a perfect synthetic result set (every error 0) reports 0 genuine evaluated and a not-genuine headline."""
    chosen = store(tmp_path, shadow=True)
    a = champion(chosen)
    boxes = {}
    for r in a:
        boxes[r["player_id"]] = box(pts=int(round(r["expected_fantasy_points"])), minutes=20)
    game, logs = game_for(chosen, boxes)
    out = _run(chosen, [game], logs)
    assert out["genuine_recorded"] == 0 and out["genuine_evaluated"] == 0 and out["genuine_pending"] == 0
    assert out["evidence_label"] == ev.SYNTHETIC_LABEL
    assert out["sections"]["genuine_pregame_evaluation"]["label"] == ev.SYNTHETIC_LABEL
    assert out["sections"]["historical_backtest"]["label"] == ev.HISTORICAL_LABEL
    assert "not genuine" in out["headline"] and "GENUINE PREDICTIONS EVALUATED;" not in out["headline"]
    for rec in ev.diagnostic_records(out, chosen.records, games=[game]):
        assert rec["label"] == ev.SYNTHETIC_LABEL


def test_qa_aa2_genuine_headline_wording_by_hand():
    assert ge.headline(label=sel.GENUINE_PREGAME, genuine_evaluated=0, genuine_pending=359) == \
        "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED - 0 GENUINE PREDICTIONS EVALUATED"
    assert ge.headline(label=sel.SYNTHETIC_TEST, genuine_evaluated=5, genuine_pending=0).startswith(
        "SYNTHETIC TEST - not genuine evidence")


def test_qa_ad1_better_challenger_on_large_sample_is_still_not_promoted():
    a_rows, b_rows = _hetero_pairs()
    for b in b_rows:
        b["error"] = 0.1 if b["error"] > 0 else -0.1                  # challenger much better on every row
    comp_b = ev.paired_compare(a_rows, b_rows, challenger="B", seed=3)
    assert comp_b["paired_difference_ci95"][1] < 0
    assert comp_b["promotion"] == ge.NO_PROMOTION
    out = ev.champion_protection([comp_b])
    assert out["champion"] == "A" and out["champion_changed"] is False and out["verdict"] == "KEEP CHAMPION"


# ================================================================ next capture schema (AI / AJ)

def _v2_of(chosen, i=0):
    return {k: v for k, v in champion(chosen)[i].items() if k not in ("sequence", "prev_record_sha256")}


def test_qa_aj0_caller_supplied_status_evidence_is_refused(tmp_path):
    """Fix Round 1 contract (DQ L2): the class is computed from raw inputs; a caller-supplied block is refused."""
    v2 = _v2_of(store(tmp_path, shadow=False))
    with pytest.raises(cap.CaptureError):
        c3.upgrade(v2, league_key=LEAGUE, status_evidence={"class": "VERIFIED NO DESIGNATION", "status": None})


@pytest.mark.parametrize("klass,status", [(ss.EXPLICIT_STATUS, "O"), (ss.STALE_STATUS_EVIDENCE, None),
    (ss.MISSING_STATUS_EVIDENCE, None), (ss.VERIFIED_NO_DESIGNATION, None)])
def test_qa_aj1_status_classes_are_computed_from_raw_inputs(tmp_path, klass, status):
    v2 = _v2_of(store(tmp_path, shadow=False))
    rec = c3.upgrade(v2, league_key=LEAGUE, **_raw3(v2, klass))
    assert rec["schema_version"] == "v2332-pregame-capture-3" and rec["league_key"] == LEAGUE
    evidence = rec["availability"]["status_evidence"]
    assert evidence["class"] == klass and evidence["status"] == status and evidence["health_claim"] is False


@pytest.mark.parametrize("change", [{"class": ss.MISSING_STATUS_EVIDENCE, "status": "O"},
    {"class": ss.VERIFIED_NO_DESIGNATION, "status": "Q"}, {"class": ss.UNRECOGNIZED_STATUS, "as_of": None},
    {"class": ss.STALE_STATUS_EVIDENCE, "as_of": "not-a-date"}, {"health_claim": 0}, {"health_claim": None},
    {"class": ss.EXPLICIT_STATUS, "status": "   "}])
def test_qa_aj2_tampered_status_evidence_is_rejected(tmp_path, change):
    v2 = _v2_of(store(tmp_path, shadow=False))
    rec = c3.upgrade(v2, league_key=LEAGUE, **_raw3(v2))
    rec["availability"]["status_evidence"].update(change)
    with pytest.raises(cap.CaptureError):
        c3.validate_record3(rec)


def test_qa_ai1_store2_schema_still_reads_with_the_unchanged_validator(tmp_path):
    chosen = store(tmp_path, shadow=False)
    v2 = {k: v for k, v in champion(chosen)[0].items() if k not in ("sequence", "prev_record_sha256")}
    assert sel._validator("v233-pregame-capture-2") is cap.validate_record
    cap.validate_record(v2)
    with pytest.raises(cap.CaptureError):
        c3.validate_record3(v2)                                       # a v2 record is never silently "v3"
    assert sel.REGISTRY["v233-pregame-store-2"].schema_version == "v233-pregame-capture-2"


def test_qa_ai2_capture3_records_evaluate_like_capture2_and_enforce_their_league(tmp_path):
    chosen = store(tmp_path, shadow=False)
    v3 = []
    for r in chosen.records:
        base = {k: v for k, v in r.items() if k not in ("sequence", "prev_record_sha256")}
        v3.append(c3.upgrade(base, league_key=LEAGUE, **_raw3(base, ss.MISSING_STATUS_EVIDENCE)))
    game, logs = game_for(chosen, _all_play(chosen))
    v2_out = _run(chosen, [game], logs)
    v3_out = _run(with_records(chosen, v3), [game], logs)
    assert v3_out["counts"] == v2_out["counts"]
    assert v3_out["by_model"]["A"]["metrics"]["mae"] == pytest.approx(v2_out["by_model"]["A"]["metrics"]["mae"])
    wrong = copy.deepcopy(v3)
    wrong[0]["league_key"] = "478.l.1"
    with pytest.raises(ev.WrongLeagueError):
        _run(with_records(chosen, wrong), [game], logs)


# ================================================================ QA-F1 (documented limitation, pinned)

def test_qa_n3_store2_records_carry_no_league_key_so_record_level_league_check_is_vacuous():
    """Documented limitation (DQ F5): store-2 (capture-2) records have no league_key; league identity for store-2
    rests on the call-site league_key (extract league == settings league) only. capture-3 closes this."""
    record = {"prediction_id": "x", "model_id": "A", "player_id": "1", "nba_game_id": "0022600001"}
    ev._check_league(LEAGUE, [record])                               # no exception: nothing to compare against
