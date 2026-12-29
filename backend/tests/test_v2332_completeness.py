"""V2.3.3.2 Phase B - result completeness gate (owner section 7; adversarial cases A-M, P, V and QA-N1).

SYNTHETIC TEST fixtures only. A game is scored only when its completeness is proven: verified Final (canonical
classifier), counting 002 game, both teams' box scores reconcile with the source team scores and minutes, every
required Yahoo scoring component present, finite and non-negative, valid timestamps and game identity. Anything else is
RESULT COMPLETENESS UNVERIFIED and is not scored. Expected values are written by hand.
"""

import copy

import pytest

from test_v2332_fixtures import FIELDS, OBSERVED, box, complete_game, final_payload, log_row, scheduled_game

from app.learning import v2332_completeness as cmp

GID = "0022600900"


def _two_player_game(**kw):
    return complete_game(GID, "T1", "T2", {"P1": ("T1", box(pts=20, reb=10, ast=5, blk=2, stl=1, tov=3, minutes=34)),
        "P2": ("T2", box(pts=11, minutes=30))}, **kw)


def _assess(game, logs, observed_at=OBSERVED):
    return cmp.assess_game(game, logs, FIELDS, observed_at=observed_at)


# ---------------------------------------------------------------- A. verified Final game

def test_a_complete_final_game_is_result_complete():
    game, logs = _two_player_game()
    out = _assess(game, logs)
    assert out["state"] == cmp.COMPLETE and out["reasons"] == []
    assert out["status"] == "FINAL"
    # hand check of the fixture: T1 score = 20 + 2 (bench) = 22, T2 = 11 + 2 = 13
    assert out["sides"]["T1"]["score"] == 22 and out["sides"]["T1"]["points_sum"] == 22
    assert out["sides"]["T2"]["score"] == 13 and out["sides"]["T2"]["complete"] is True
    assert out["tipoff_utc"] == "2026-12-29T00:30:00+00:00"
    assert out["required_components"] == ["AST", "BLK", "PTS", "REB", "STL", "TOV"]


def test_a_overtime_minutes_reconcile_with_the_final_ot_text():
    game, logs = _two_player_game(text="Final/OT2", ot=2)        # 5 x (48 + 10) = 290 minutes per side
    out = _assess(game, logs)
    assert out["state"] == cmp.COMPLETE and out["sides"]["T1"]["expected_minutes"] == 290


# ---------------------------------------------------------------- B/C/D. scheduled, postponed, cancelled

def test_b_scheduled_unfinished_game_is_not_final():
    out = _assess(scheduled_game(GID, "T1", "T2"), [])
    assert out["state"] == cmp.NOT_FINAL and out["status"] == "SCHEDULED"


@pytest.mark.parametrize("code,text,postponed", [(2, "Q3 5:12", "N"), (3, "Final", "Y"), (None, "Final", "N"),
    (3, "Halftime", "N")])
def test_b_in_progress_or_unverified_status_is_never_final(code, text, postponed):
    game, logs = _two_player_game()
    game["source_payload"].update({"gameStatus": code, "gameStatusText": text, "postponedStatus": postponed})
    game["game_status"] = text
    out = _assess(game, logs)
    assert out["state"] == cmp.NOT_FINAL


def test_c_postponed_game():
    game, logs = _two_player_game()
    game["source_payload"]["gameStatusText"] = game["game_status"] = "Postponed"
    assert _assess(game, logs)["state"] == cmp.POSTPONED


def test_d_cancelled_game():
    game, logs = _two_player_game()
    game["source_payload"]["gameStatusText"] = game["game_status"] = "Cancelled"
    assert _assess(game, logs)["state"] == cmp.CANCELLED


def test_final_column_without_a_source_payload_is_unverified():
    game, logs = _two_player_game()
    del game["source_payload"]
    out = _assess(game, logs)
    assert out["state"] == cmp.UNVERIFIED and any("payload" in r for r in out["reasons"])


def test_column_status_disagreeing_with_payload_is_unverified():
    game, logs = _two_player_game()
    game["game_status"] = "7:30 pm ET"
    assert _assess(game, logs)["state"] == cmp.UNVERIFIED


def test_non_counting_game_is_rejected():
    game, logs = complete_game("0062600900", "T1", "T2", {"P1": ("T1", box(pts=10))})
    assert _assess(game, logs)["state"] == cmp.NOT_COUNTING


# ---------------------------------------------------------------- E. missing player log

def test_e_a_missing_scoring_log_breaks_the_team_score_reconciliation():
    game, logs = _two_player_game()
    logs = [r for r in logs if r["nba_player_id"] != "P1"]
    out = _assess(game, logs)
    assert out["state"] == cmp.UNVERIFIED
    assert out["sides"]["T1"]["complete"] is False and out["sides"]["T2"]["complete"] is True
    assert any("points" in r for r in out["sides"]["T1"]["reasons"])


def test_e_a_missing_zero_point_appearance_is_caught_by_the_minutes_reconciliation():
    game, logs = complete_game(GID, "T1", "T2", {"P1": ("T1", box(pts=0, minutes=20)), "P2": ("T2", box(pts=5))})
    logs = [r for r in logs if r["nba_player_id"] != "P1"]       # points still reconcile (0 missing)
    out = _assess(game, logs)
    assert out["sides"]["T1"]["complete"] is False
    assert any("minutes" in r for r in out["sides"]["T1"]["reasons"])


def test_e_a_team_with_no_logs_at_all_is_unverified():
    game, logs = _two_player_game()
    out = _assess(game, [r for r in logs if r["team_id"] != "T2"])
    assert out["state"] == cmp.UNVERIFIED and out["sides"]["T2"]["complete"] is False


# ---------------------------------------------------------------- H/I/J. scoring components

@pytest.mark.parametrize("field", ["PTS", "REB", "AST", "BLK", "STL", "TOV"])
def test_h_missing_scoring_component_is_not_zero(field):
    game, logs = _two_player_game()
    row = next(r for r in logs if r["nba_player_id"] == "P2")
    del row["stats_payload"][field]
    out = _assess(game, logs)
    assert out["state"] == cmp.UNVERIFIED
    assert any(field in r and "missing" in r for r in out["sides"]["T2"]["reasons"])


def test_i_explicit_zero_statistics_are_valid():
    game, logs = complete_game(GID, "T1", "T2", {"P1": ("T1", box(pts=0, reb=0, ast=0, blk=0, stl=0, tov=0,
        minutes=4)), "P2": ("T2", box(pts=3))})
    assert _assess(game, logs)["state"] == cmp.COMPLETE


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf"), "7", True, None])
def test_j_negative_or_non_numeric_statistic_is_invalid(value):
    game, logs = _two_player_game()
    next(r for r in logs if r["nba_player_id"] == "P2")["stats_payload"]["REB"] = value
    out = _assess(game, logs)
    assert out["state"] == cmp.UNVERIFIED and out["sides"]["T2"]["complete"] is False


def test_j_missing_minutes_is_invalid():
    game, logs = _two_player_game()
    del next(r for r in logs if r["nba_player_id"] == "P2")["stats_payload"]["MIN"]
    assert _assess(game, logs)["state"] == cmp.UNVERIFIED


# ---------------------------------------------------------------- K. wrong NBA game identity

def test_k_a_log_with_another_game_date_is_rejected():
    game, logs = _two_player_game()
    next(r for r in logs if r["nba_player_id"] == "P1")["game_date"] = "2026-12-27"
    assert _assess(game, logs)["sides"]["T1"]["complete"] is False


def test_k_payload_game_id_must_match_the_row():
    game, logs = _two_player_game()
    game["source_payload"]["gameId"] = "0022600901"
    assert _assess(game, logs)["state"] == cmp.UNVERIFIED


def test_k_a_log_for_a_team_not_in_the_game_is_rejected():
    game, logs = _two_player_game()
    logs.append(log_row("P9", GID, "T7", box(pts=0, minutes=1)))
    out = _assess(game, logs)
    assert out["state"] == cmp.UNVERIFIED and any("T7" in r for r in out["reasons"])


def test_k_payload_team_ids_must_match_the_row():
    game, logs = _two_player_game()
    game["source_payload"]["awayTeam_teamId"] = "T9"
    assert _assess(game, logs)["state"] == cmp.UNVERIFIED


def test_k_stats_team_id_disagreeing_with_the_log_team_is_rejected():
    game, logs = _two_player_game()
    next(r for r in logs if r["nba_player_id"] == "P1")["stats_payload"]["TEAM_ID"] = "T2"
    assert _assess(game, logs)["sides"]["T1"]["complete"] is False


# ---------------------------------------------------------------- P. duplicate actual result

def test_p_duplicate_player_log_is_rejected():
    game, logs = _two_player_game()
    logs.append(copy.deepcopy(next(r for r in logs if r["nba_player_id"] == "P1")))
    out = _assess(game, logs)
    assert out["state"] == cmp.UNVERIFIED and any("duplicate" in r for r in out["sides"]["T1"]["reasons"])


# ---------------------------------------------------------------- timestamps

def test_logs_imported_before_tipoff_or_after_the_observation_are_unverified():
    game, logs = _two_player_game()
    logs[0]["imported_at"] = "2026-12-29T00:10:00+00:00"
    assert _assess(game, logs)["state"] == cmp.UNVERIFIED
    game, logs = _two_player_game()
    assert _assess(game, logs, observed_at="2026-12-29T06:00:00+00:00")["state"] == cmp.UNVERIFIED
    game, logs = _two_player_game()
    logs[0]["imported_at"] = None
    assert _assess(game, logs)["state"] == cmp.UNVERIFIED


def test_unverifiable_tipoff_is_unverified():
    game, logs = _two_player_game()
    game["source_payload"]["gameDateTimeUTC"] = "2026-12-29T01:30:00Z"   # disagrees with the Eastern clock
    assert _assess(game, logs)["state"] == cmp.UNVERIFIED


@pytest.mark.parametrize("score", [None, -3, "22", 22.5])
def test_score_must_be_a_non_negative_integer(score):
    game, logs = _two_player_game()
    game["source_payload"]["homeTeam_score"] = score
    assert _assess(game, logs)["state"] == cmp.UNVERIFIED


def test_scoring_settings_required():
    game, logs = _two_player_game()
    with pytest.raises(ValueError):
        cmp.assess_game(game, logs, {}, observed_at=OBSERVED)


# ---------------------------------------------------------------- V. stat correction versioning

def test_v_result_digest_changes_with_any_box_score_change():
    game, logs = _two_player_game()
    first = _assess(game, logs)["result_sha256"]
    corrected = copy.deepcopy(logs)
    row = next(r for r in corrected if r["nba_player_id"] == "P1")
    row["stats_payload"]["REB"] = 11
    row["stats_payload"]["MIN"] = 34
    second = _assess(game, corrected)["result_sha256"]
    assert first != second and len(first) == 64


def test_assess_games_indexes_every_game_once():
    game, logs = _two_player_game()
    other = scheduled_game("0022600901", "T3", "T4")
    out = cmp.assess_games([game, other], logs, FIELDS, observed_at=OBSERVED)
    assert set(out) == {GID, "0022600901"}
    assert out["0022600901"]["state"] == cmp.NOT_FINAL


def test_duplicate_game_rows_are_unverified():
    game, logs = _two_player_game()
    out = cmp.assess_games([game, copy.deepcopy(game)], logs, FIELDS, observed_at=OBSERVED)
    assert out[GID]["state"] == cmp.UNVERIFIED


def test_final_payload_helper_is_consistent():
    payload = final_payload(GID, "T1", "T2", 1, 2)
    assert payload["gameStatus"] == 3 and payload["postponedStatus"] == "N"
