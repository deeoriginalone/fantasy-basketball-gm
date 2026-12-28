"""V2.2 Repository Guardian r1: MAJOR-1 (roster_decision / best_* / drop-summary decision gating) and MINOR-8 tests.

Under a non-CLEAR shared transaction_eligibility no board field may name a currently actionable replacement. The model
values are preserved in separate `model_*` fields; scoring, weights, thresholds and Phase 8/9/10 math are unchanged.
"""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.features.waivers.contracts import WaiverImpact
from app.features.waivers.service import MODEL_VERSION, build_board, enrich
from app.features.waivers.transaction_gate import gate_impact
from test_v22_capacity_waivers import HYPOTHETICAL, holdover_ctx

ACTIONABLE_TYPES = {"ADD_ONLY", "MOVE_TO_IL_THEN_ADD", "ADD_DROP"}


def clear_ctx():
    ctx = holdover_ctx()
    ctx.roster_capacity.transaction_eligibility = ctx.roster_capacity.transaction_eligibility.model_copy(
        update={"state": "CLEAR", "reasons": [], "il_holdovers": []})
    return ctx


def test_board_roster_decision_is_gated_with_the_model_value_preserved():
    board = build_board(holdover_ctx(), "fixture", "t1", "this_week", None)
    assert board.transaction_eligibility.state == "YAHOO_CHECK_REQUIRED"
    rows = {row.player_id: row for row in board.roster}
    assert rows[2].roster_decision == "hypothetical_replacement"
    assert rows[2].model_roster_decision == "review_replacement"
    assert all(row.roster_decision != "review_replacement" for row in board.roster)
    # WATCH / keep values are never relabeled.
    assert all(row.model_roster_decision is None for row in board.roster if row.roster_decision != "hypothetical_replacement")


def test_board_roster_decision_unchanged_when_clear():
    board = build_board(clear_ctx(), "fixture", "t1", "this_week", None)
    rows = {row.player_id: row for row in board.roster}
    assert rows[2].roster_decision == "review_replacement"
    assert rows[2].model_roster_decision is None


def test_board_best_ids_are_gated_with_model_copies():
    board = build_board(holdover_ctx(), "fixture", "t1", "this_week", None)
    assert board.best_add_for_team_id is None and board.best_drop_for_team_id is None
    assert (board.model_best_add_for_team_id, board.model_best_drop_for_team_id) == (11, 2)
    clear = build_board(clear_ctx(), "fixture", "t1", "this_week", None)
    assert (clear.best_add_for_team_id, clear.best_drop_for_team_id) == (11, 2)
    assert (clear.model_best_add_for_team_id, clear.model_best_drop_for_team_id) == (11, 2)


def test_drop_summary_decision_is_gated_with_the_model_value_preserved():
    board = build_board(holdover_ctx(), "fixture", "t1", "this_week", 2)
    summary = board.drop_summary
    assert summary.decision == "hypothetical_replacement"
    assert summary.model_decision == "review_replacement"
    assert summary.result == HYPOTHETICAL and summary.model_result == "ADD"
    clear = build_board(clear_ctx(), "fixture", "t1", "this_week", 2).drop_summary
    assert clear.decision == "review_replacement" and clear.model_decision is None


def test_option_groups_by_need_never_actionable_under_yahoo_check():
    board = build_board(holdover_ctx(), "fixture", "t1", "this_week", None)
    needs = board.option_groups.by_need
    assert all(need.action_type not in ACTIONABLE_TYPES for need in needs)
    assert all("SUPPORTED ADD" not in need.reason for need in needs)
    clear = build_board(clear_ctx(), "fixture", "t1", "this_week", None).option_groups.by_need
    gated = [need for need in needs if need.action_type == "YAHOO_CHECK_REQUIRED"]
    model = [need for need in clear if need.action_type in ACTIONABLE_TYPES]
    assert len(gated) == len(model), "every model-actionable need is relabeled, nothing else"
    assert [need.candidate_id for need in needs] == [need.candidate_id for need in clear]


def test_impact_candidate_is_gated_under_yahoo_check():
    ctx = holdover_ctx()
    candidate = enrich(ctx, ctx.players[11], 2)
    impact = gate_impact(WaiverImpact(league_key="fixture", team_key="t1", mode="this_week", model_version=MODEL_VERSION,
        candidate=candidate, comparison=candidate.comparison, limitations=[], roster_capacity=ctx.roster_capacity),
        ctx.roster_capacity)
    assert impact.transaction_eligibility.state == "YAHOO_CHECK_REQUIRED"
    assert impact.candidate.recommended_action == HYPOTHETICAL
    assert impact.candidate.model_recommended_action == "ADD"
    assert impact.candidate.recommended_action_type not in ACTIONABLE_TYPES
    assert impact.candidate.verdict != "SUPPORTED_ADD" and impact.candidate.model_verdict == "SUPPORTED_ADD"


def test_scenario_router_rejects_more_than_five_pairs_plus_activations_before_any_read(monkeypatch):
    """MINOR-8 guard: the combined pairs + activations limit is enforced in the router (422, no service call).

    D-01: a router-only app with no lifespan, so the test never touches the module-global async engine whose pooled
    connections may belong to another test module's event loop (order-dependent "attached to a different loop").
    """
    from fastapi import FastAPI

    from app.core.database import get_session
    from app.features.lineup.router import router as lineup_router

    app = FastAPI()
    app.include_router(lineup_router)

    calls = []

    async def session_override():
        yield SimpleNamespace()

    async def forbidden(*args, **kwargs):
        calls.append(args)
        raise AssertionError("over-limit requests must not reach the scenario service")

    monkeypatch.setattr("app.features.lineup.router.get_lineup_scenarios", forbidden)
    monkeypatch.setattr("app.features.lineup.router.get_settings",
        lambda: SimpleNamespace(waiver_manager_team_key="478.l.50505.t.9"))
    app.dependency_overrides[get_session] = session_override
    base = "/api/v1/leagues/478.l.50505/teams/478.l.50505.t.9/lineup/scenarios"
    try:
        with TestClient(app) as client:
            three_plus_three = client.get(f"{base}?pairs=1:2,3:4,5:6&activate=7:8,9:8,10:8")
            four_plus_two = client.get(f"{base}?pairs=1:2,3:4,5:6,11:12&activate=7:8,9")
            six_activations = client.get(f"{base}?activate=1,2,3,4,5,6")
        assert three_plus_three.status_code == 422
        assert four_plus_two.status_code == 422
        assert six_activations.status_code == 422
        assert "At most 5" in three_plus_three.json()["detail"]
        assert not calls
    finally:
        app.dependency_overrides.pop(get_session, None)


def test_qa_d04_activation_limitation_says_conditional_starts_are_included_and_labelled():
    """QA D-04: usable starts in the activation scenario include conditional (uncertain-status) starts, labelled."""
    from app.features.lineup.service import ACTIVATION_LIMITATIONS

    text = " ".join(ACTIVATION_LIMITATIONS)
    assert "known supported starts only" not in text
    assert "conditional" in text and "uncertain-status" in text and "labelled" in text
