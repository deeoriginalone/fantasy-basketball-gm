"""V2.2 B1/B2: per-injury-slot IL state, one shared transaction_eligibility, and determinate waiver analysis.

An injury-slot occupant whose persisted Yahoo eligibility no longer lists that slot (a possible IL holdover; consistent
sources, the 2026-12 Luka Doncic case) is not a roster-data conflict. It no longer suppresses hypothetical waiver
analysis, but no surface may present a move as currently actionable until Yahoo transaction eligibility is CLEAR.
"""

from types import SimpleNamespace

import pytest

from app.features.waivers.service import analyze_transactions, build_board, compare
from test_waivers import evidence_player, roster_ctx, slots_of, support_ctx

ACTIONABLE = {"ADD", "STREAM", "MUST ADD"}
ACTIONABLE_TYPES = {"ADD_ONLY", "MOVE_TO_IL_THEN_ADD", "ADD_DROP"}
HYPOTHETICAL = "HYPOTHETICAL - YAHOO CHECK REQUIRED"
HEADLINE = "Model-supported comparison; Yahoo transaction eligibility is not verified."


def holdover_ctx(holdover_eligible=("PG", "SG", "UTIL"), extra_il=None):
    """Full non-injury roster (PG, C, BN) and one IL slot whose occupant (4, status D) has no IL eligibility."""
    roster = [evidence_player(1, "PG", 70, rostered=True), evidence_player(2, "C", 10, rostered=True),
        evidence_player(3, "SF", 50, rostered=True), evidence_player(4, "PG", 95, status="D", rostered=True)]
    roster[3].components.player_value = None
    assignments = {1: "PG", 2: "C", 3: "BN", 4: "IL"}
    eligible = {4: list(holdover_eligible) if holdover_eligible is not None else ["PG", "UTIL"]}
    positions = slots_of(PG=1, C=1, BN=1, IL=1)
    if extra_il:
        roster.append(evidence_player(5, "C", 80, status="O", rostered=True))
        roster[4].components.player_value = None
        assignments[5] = extra_il
        eligible[5] = ["C", "UTIL", "IL"]
    ctx = roster_ctx(roster, [evidence_player(11, "C", 90)], positions, assignments, eligible=eligible)
    if holdover_eligible is None:
        # roster_ctx always derives a tuple; rebuild the capacity with genuinely unknown eligibility.
        from app.features.waivers.capacity import RosterEntryEvidence, analyze_roster_capacity
        from test_waivers import NOW
        entries = [RosterEntryEvidence(
            player_id=row.player_id, player_name=row.player_name, positions=row.position,
            roster_slot=assignments.get(row.player_id),
            eligible_positions=None if row.player_id == 4 else tuple(
                eligible.get(row.player_id, [*(row.position or "").split(","), "UTIL"])),
            yahoo_status=row.yahoo_status, status_state="available") for row in roster]
        ctx.roster_capacity = analyze_roster_capacity(roster_positions=positions, settings_state="available",
            roster_state="available", roster_as_of=NOW, status_as_of=NOW, entries=entries, today=NOW.date())
    support_ctx(ctx)
    ctx.league = SimpleNamespace(league_key="fixture", settings=None)
    return ctx


def il_states(capacity):
    return {row.player_id: row.il_state for row in capacity.assignments}


# --- B1 capacity -------------------------------------------------------------------------------------------------

def test_red1_possible_il_holdover_is_not_a_conflicting_or_invalid_roster():
    capacity = holdover_ctx().roster_capacity
    assert capacity.state == "available", capacity.blockers
    assert capacity.transaction_shape == "ADD_DROP"
    assert capacity.requires_drop is True
    assert capacity.blockers == []
    assert any("IL holdover" in warning or "no longer lists" in warning for warning in capacity.warnings)
    assert il_states(capacity) == {1: None, 2: None, 3: None, 4: "POSSIBLE_IL_HOLDOVER"}
    eligibility = capacity.transaction_eligibility
    assert eligibility.state == "YAHOO_CHECK_REQUIRED"
    assert [row.player_id for row in eligibility.il_holdovers] == [4]
    holdover = eligibility.il_holdovers[0]
    assert (holdover.roster_slot, holdover.yahoo_status, holdover.il_state) == ("IL", "D", "POSSIBLE_IL_HOLDOVER")
    assert holdover.eligible_positions == ["PG", "SG", "UTIL"]
    assert eligibility.reasons and "IL" in eligibility.reasons[0]


def test_currently_il_eligible_occupant_and_clear_eligibility():
    ctx = holdover_ctx(holdover_eligible=("PG", "UTIL", "IL"))
    capacity = ctx.roster_capacity
    assert il_states(capacity)[4] == "CURRENTLY_IL_ELIGIBLE"
    assert capacity.transaction_eligibility.state == "CLEAR"
    assert capacity.transaction_eligibility.il_holdovers == []
    assert capacity.transaction_eligibility.reasons == []


def test_unknown_il_eligibility_requires_yahoo_check_not_a_conflict():
    capacity = holdover_ctx(holdover_eligible=None).roster_capacity
    assert capacity.state == "available" and capacity.transaction_shape == "ADD_DROP"
    assert il_states(capacity)[4] == "IL_ELIGIBILITY_UNKNOWN"
    assert capacity.transaction_eligibility.state == "YAHOO_CHECK_REQUIRED"


def test_overfilled_injury_slot_is_still_a_real_conflict_and_blocked():
    capacity = holdover_ctx(holdover_eligible=("PG", "UTIL", "IL"), extra_il="IL").roster_capacity
    assert capacity.state == "conflicting" and capacity.transaction_shape == "UNDETERMINED"
    assert capacity.transaction_eligibility.state == "BLOCKED"
    assert il_states(capacity)[4] == il_states(capacity)[5] == "ROSTER_DATA_CONFLICT"


def test_unknown_slot_reference_stays_conflicting_and_blocked():
    capacity = holdover_ctx(holdover_eligible=("PG", "UTIL", "IL"), extra_il="IR+").roster_capacity
    assert capacity.state == "conflicting" and capacity.transaction_shape == "UNDETERMINED"
    assert capacity.transaction_eligibility.state == "BLOCKED"


def test_verified_il_holdover_is_never_produced_without_roster_history():
    for eligible in (("PG", "SG", "UTIL"), ("PG", "UTIL", "IL"), None):
        assert "VERIFIED_IL_HOLDOVER" not in il_states(holdover_ctx(holdover_eligible=eligible).roster_capacity).values()


# --- B2 waiver engine --------------------------------------------------------------------------------------------

def test_red2_one_holdover_no_longer_suppresses_hypothetical_waiver_analysis():
    ctx = holdover_ctx()
    analysis = analyze_transactions(ctx)
    assert analysis.evaluated_pair_count == 3, "11 x non-injury drops {1, 2, 3}; the IL occupant is never a drop"
    assert analysis.recommended_action_type != "INSUFFICIENT_EVIDENCE"
    assert analysis.transaction_eligibility.state == "YAHOO_CHECK_REQUIRED"
    # The underlying model verdict is exposed separately and unchanged.
    assert analysis.model_decision == "ADD"
    assert analysis.model_recommended_action_type == "ADD_DROP"
    best = analysis.best_transaction
    assert (best.add_player.player_id, best.drop_player.player_id) == (11, 2)
    assert best.model_decision == "ADD"
    assert best.add_player.model_recommended_action == "ADD"
    assert best.add_player.model_recommended_action_type == "ADD_DROP"
    assert best.add_player.model_verdict == "SUPPORTED_ADD"
    assert best.comparison == compare(ctx, ctx.players[11], 2)


def test_no_currently_actionable_field_unless_transaction_eligibility_is_clear():
    ctx = holdover_ctx()
    analysis = analyze_transactions(ctx)
    assert analysis.decision == HYPOTHETICAL
    assert analysis.recommended_action_type == "YAHOO_CHECK_REQUIRED"
    assert analysis.action_label.startswith(HYPOTHETICAL)
    assert HEADLINE in analysis.action_label
    for swap in [analysis.best_transaction, *analysis.top_supported_transactions]:
        assert swap.decision not in ACTIONABLE
        assert swap.add_player.recommended_action not in ACTIONABLE
        assert swap.add_player.recommended_action_type not in ACTIONABLE_TYPES
        assert swap.add_player.verdict != "SUPPORTED_ADD"
        assert "SUPPORTED ADD" not in swap.add_player.verdict_text
        assert "SUPPORTED ADD" not in (swap.add_player.action_label or "")
        assert swap.add_player.move_intent not in {"STREAM", "TWO_WEEK_STREAM", "LONGER_TERM_ADD"}
    clear = holdover_ctx()
    clear.roster_capacity.transaction_eligibility = clear.roster_capacity.transaction_eligibility.model_copy(
        update={"state": "CLEAR", "reasons": [], "il_holdovers": []})
    model = analyze_transactions(clear)
    assert model.decision == "ADD" and model.recommended_action_type == "ADD_DROP"
    assert (analysis.supported_move_count, analysis.evaluated_pair_count) == (
        model.supported_move_count, model.evaluated_pair_count), "counts stay model counts"
    assert analysis.model_action_label == model.action_label


def test_red3_replacements_drop_summary_reads_the_same_transaction_eligibility():
    ctx = holdover_ctx()
    analysis = analyze_transactions(ctx)
    board = build_board(ctx, "fixture", "t1", ctx.mode, 2)
    assert board.transaction_eligibility == analysis.transaction_eligibility == ctx.roster_capacity.transaction_eligibility
    summary = board.drop_summary
    # Guardian r1 MAJOR-1: the decision is gated too; the model value stays in model_decision.
    assert summary.decision == "hypothetical_replacement"
    assert summary.model_decision == "review_replacement"
    assert summary.model_result == "ADD"
    assert summary.result == HYPOTHETICAL
    assert "SUPPORTED ADD" not in summary.headline
    assert summary.headline.startswith(HEADLINE)
    assert board.selected_player_result == HYPOTHETICAL
    assert board.recommended_action_type == "YAHOO_CHECK_REQUIRED"
    assert board.model_recommended_action_type == "ADD_DROP"
    pick = next(row for row in board.candidates if row.player_id == 11)
    assert pick.recommended_action == HYPOTHETICAL and pick.model_recommended_action == "ADD"


def test_board_decision_support_is_hypothetical_under_yahoo_check():
    ctx = holdover_ctx()
    board = build_board(ctx, "fixture", "t1", ctx.mode, None)
    assert board.transaction_eligibility.state == "YAHOO_CHECK_REQUIRED"
    assert board.recommended_action_type == "YAHOO_CHECK_REQUIRED"
    support = board.decision_support
    assert support.state == "HYPOTHETICAL_YAHOO_CHECK"
    assert "Yahoo transaction eligibility is not verified" in support.headline
    option = next(row for row in support.options if row.player_id == 11)
    assert option.classification == "HYPOTHETICAL_YAHOO_CHECK"
    assert option.model_classification == "SUPPORTED_ACTION"
    assert all(row.classification != "SUPPORTED_ACTION" for row in support.options)
    assert all(row.move_intent is None for row in support.options if row.classification == "HYPOTHETICAL_YAHOO_CHECK")


def test_watch_and_hold_never_become_actionable_under_yahoo_check():
    ctx = holdover_ctx()
    # Low sample: the only pair is WATCH, never actionable, and stays WATCH (not relabeled).
    ctx.players[11].current_season_games = ctx.players[11].recent.games = 2
    analysis = analyze_transactions(ctx)
    assert analysis.best_transaction is None
    assert analysis.decision == "HOLD" and analysis.recommended_action_type == "HOLD"
    assert all(swap.decision == "WATCH" for swap in analysis.watch_transactions)
    assert all(swap.add_player.recommended_action == "WATCH" for swap in analysis.watch_transactions)
    assert analysis.transaction_eligibility.state == "YAHOO_CHECK_REQUIRED"


def test_clear_eligibility_keeps_actionable_add_unchanged():
    ctx = holdover_ctx(holdover_eligible=("PG", "UTIL", "IL"))
    analysis = analyze_transactions(ctx)
    assert analysis.transaction_eligibility.state == "CLEAR"
    assert analysis.decision == "ADD" and analysis.recommended_action_type == "ADD_DROP"
    assert analysis.model_decision == "ADD"
    assert analysis.best_transaction.add_player.recommended_action == "ADD"
    assert analysis.best_transaction.add_player.model_recommended_action is None
    board = build_board(ctx, "fixture", "t1", ctx.mode, 2)
    assert board.drop_summary.result == "ADD" and board.drop_summary.model_result is None


def test_blocked_eligibility_keeps_insufficient_evidence_shape():
    ctx = holdover_ctx(holdover_eligible=("PG", "UTIL", "IL"), extra_il="IL")
    analysis = analyze_transactions(ctx)
    assert analysis.transaction_eligibility.state == "BLOCKED"
    assert analysis.evaluated_pair_count == 0 and analysis.decision == "INSUFFICIENT EVIDENCE"
