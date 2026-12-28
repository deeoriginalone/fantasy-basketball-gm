"""V2.2.1 IL transaction rules (IL-01..IL-20): per-transaction-type eligibility on the ONE shared contract.

`TransactionEligibility` keeps its V2.2 top-level state (CLEAR | YAHOO_CHECK_REQUIRED | BLOCKED, never CLEAR while an IL
holdover or unknown IL eligibility exists) and adds `by_transaction_type` (ADD_ONLY, ADD_DROP, MOVE_TO_IL_THEN_ADD).
The owner-observed rule (an ADD with an open regular roster spot was accepted while a player stayed in IL after losing IL
eligibility) applies ONLY to ADD_ONLY with R >= 1, verified current-week adds remaining, a slot assignment dated today and
roster-sourced eligibility. It is never presented as a provider-verified rule.
"""

import re
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.features.waivers.capacity import RosterEntryEvidence, analyze_roster_capacity, eligibility_source_of
from app.features.waivers.contracts import AcquisitionContext, Evidence, TransactionEligibility
from app.features.waivers.capacity import analyze_team_needs
from app.features.waivers.service import analyze_transactions, build_board
from app.features.waivers import transaction_gate
from test_waivers import NOW, evidence_player, roster_ctx, slots_of, support_ctx

TODAY = NOW.date()
OWNER_RULE_TEXT = ("Owner-observed (not provider-verified): with an open regular roster spot, an ADD was accepted while "
    "a player stayed in IL after losing IL eligibility. This app has not verified the rule, and Yahoo may apply it "
    "differently.")
TYPES = ("ADD_ONLY", "ADD_DROP", "MOVE_TO_IL_THEN_ADD")
HYPOTHETICAL = "HYPOTHETICAL - YAHOO CHECK REQUIRED"
BANNED = [r"\ballowed\b", r"\blegal\b", r"yahoo permits", r"safe until", r"will play", r"VERIFIED_IL_HOLDOVER"]


def acq(remaining=3, limit=4, week=9, state="available"):
    used = None if remaining is None or limit is None else limit - remaining
    return AcquisitionContext(rules=[], data_quality=Evidence(state=state, source="Fixture", as_of=NOW, detail="fixture"),
        weekly_adds_used=used, weekly_adds_remaining=remaining, weekly_add_limit=limit,
        yahoo_week=week if remaining is not None else None, state=state, source="Fixture", as_of=NOW)


def entries_for(open_regular=1, holdover="roster", coverage=TODAY, il_movable=False):
    """PG, C and BN x (1 + open_regular) regular slots, one IL slot. Player 4 (Luka-like) sits in IL.

    holdover: "roster" / "player_pool" / None (eligibility source of a POSSIBLE_IL_HOLDOVER), "unknown" (no persisted
    eligible positions), "eligible" (currently IL-eligible), "conflict" (a second IL occupant overfills IL).
    """
    positions = slots_of(PG=1, C=1, BN=1 + open_regular, IL=1)
    rows = [
        (1, "PG", "PG", ("PG", "UTIL")), (2, "C", "C", ("C", "UTIL")),
        (3, "SF", "BN", ("SF", "UTIL", "IL") if il_movable else ("SF", "UTIL")),
    ]
    entries = [RosterEntryEvidence(player_id=pid, player_name=f"P{pid}", positions=pos, roster_slot=slot,
        eligible_positions=eligible, yahoo_status=None, status_state="available", coverage_date=coverage,
        eligibility_source="roster") for pid, pos, slot, eligible in rows]
    luka_eligible = {"unknown": None, "eligible": ("PG", "SG", "UTIL", "IL")}.get(holdover, ("PG", "SG", "UTIL"))
    source = holdover if holdover in {"roster", "player_pool"} else ("roster" if holdover != "unknown" else None)
    entries.append(RosterEntryEvidence(player_id=4, player_name="Luka Like", positions="PG,SG", roster_slot="IL",
        eligible_positions=luka_eligible, yahoo_status=None, status_state="available", coverage_date=coverage,
        eligibility_source=source))
    if holdover == "conflict":
        entries.append(RosterEntryEvidence(player_id=5, player_name="Second IL", positions="C", roster_slot="IL",
            eligible_positions=("C", "IL"), yahoo_status="O", status_state="available", coverage_date=coverage,
            eligibility_source="roster"))
    return positions, entries


def capacity_for(open_regular=1, holdover="roster", coverage=TODAY, acquisition="default", il_movable=False, today=TODAY):
    positions, entries = entries_for(open_regular, holdover, coverage, il_movable)
    return analyze_roster_capacity(roster_positions=positions, settings_state="available", roster_state="available",
        roster_as_of=NOW, status_as_of=NOW, entries=entries, today=today,
        acquisition=acq() if acquisition == "default" else acquisition)


def by_type(eligibility):
    return {row.transaction_type: row for row in eligibility.by_transaction_type}


def owner_ctx(open_regular=1, remaining=3, coverage=TODAY, source="roster", pool=((11, "C", 90),)):
    """A waiver Context (roster_ctx) whose capacity is rebuilt with dated, sourced entries and acquisition evidence."""
    roster = [evidence_player(1, "PG", 70, rostered=True), evidence_player(2, "C", 10, rostered=True),
        evidence_player(3, "SF", 50, rostered=True), evidence_player(4, "PG", 95, status="D", rostered=True)]
    roster[3].components.player_value = None
    positions = slots_of(PG=1, C=1, BN=1 + open_regular, IL=1)
    assignments = {1: "PG", 2: "C", 3: "BN", 4: "IL"}
    eligible = {4: ["PG", "SG", "UTIL"]}
    ctx = roster_ctx(roster, [evidence_player(pid, pos, value) for pid, pos, value in pool], positions, assignments,
        eligible=eligible)
    entries = [RosterEntryEvidence(player_id=row.player_id, player_name=row.player_name, positions=row.position,
        roster_slot=assignments[row.player_id],
        eligible_positions=tuple(eligible.get(row.player_id, [*(row.position or "").split(","), "UTIL"])),
        yahoo_status=row.yahoo_status, status_state="available", coverage_date=coverage, eligibility_source=source)
        for row in roster]
    ctx.roster_capacity = analyze_roster_capacity(roster_positions=positions, settings_state="available",
        roster_state="available", roster_as_of=NOW, status_as_of=NOW, entries=entries, today=TODAY,
        acquisition=acq(remaining))
    ctx.team_needs = analyze_team_needs(capacity=ctx.roster_capacity, players=ctx.players, roster_ids=ctx.roster_ids,
        starting_slots=ctx.slots, mode=ctx.mode, window_start=TODAY, window_end=TODAY + timedelta(days=6),
        roster_state="available", settings_state="available")
    support_ctx(ctx)
    ctx.league = SimpleNamespace(league_key="fixture", settings=None)
    return ctx


# --- capacity / contract ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("open_regular", [1, 2])
def test_il01_il02_open_regular_spot_with_holdover_applies_owner_rule_to_add_only(open_regular):
    """IL-01 (R=1) / IL-02 (R=2): ADD_ONLY is OWNER_OBSERVED_RULE; the other types need a Yahoo check."""
    capacity = capacity_for(open_regular=open_regular)
    assert capacity.transaction_shape == "ADD_ONLY" and capacity.open_roster_spots == open_regular
    eligibility = capacity.transaction_eligibility
    assert eligibility.state == "YAHOO_CHECK_REQUIRED", "top-level is never CLEAR while a holdover exists"
    types = by_type(eligibility)
    assert set(types) == set(TYPES)
    add_only = types["ADD_ONLY"]
    assert (add_only.state, add_only.basis, add_only.capacity) == ("OWNER_OBSERVED_RULE", "OWNER_OBSERVED_RULE", "SUPPORTED")
    assert (types["ADD_DROP"].state, types["ADD_DROP"].capacity) == ("ADDITIONAL_CHECK_REQUIRED", "REQUIRES_DROP")
    move = types["MOVE_TO_IL_THEN_ADD"]
    assert (move.state, move.capacity) == ("ADDITIONAL_CHECK_REQUIRED", "NOT_AVAILABLE"), "no IL move option exists"
    assert eligibility.owner_observed_rule == OWNER_RULE_TEXT
    assert (eligibility.weekly_adds_remaining, eligibility.weekly_add_limit, eligibility.weekly_adds_state) == (3, 4, "available")
    for row in types.values():
        joined = " ".join(row.unverified_checks).lower()
        assert "game-time lock" in joined and "waiver-claim" in joined and "timing" in joined
        assert "weekly adds remaining not verified" not in joined


def test_il03_full_roster_with_holdover_never_invents_a_spot():
    """IL-03: R == 0 -> ADD_ONLY NOT_AVAILABLE + ADDITIONAL_CHECK_REQUIRED, and no owner-rule text."""
    capacity = capacity_for(open_regular=0)
    assert capacity.open_roster_spots == 0 and capacity.transaction_shape == "ADD_DROP"
    eligibility = capacity.transaction_eligibility
    types = by_type(eligibility)
    assert (types["ADD_ONLY"].capacity, types["ADD_ONLY"].state) == ("NOT_AVAILABLE", "ADDITIONAL_CHECK_REQUIRED")
    assert types["ADD_ONLY"].basis == "NONE"
    assert all(row.state == "ADDITIONAL_CHECK_REQUIRED" for row in types.values())
    assert eligibility.owner_observed_rule is None
    assert eligibility.state == "YAHOO_CHECK_REQUIRED"


@pytest.mark.parametrize("holdover", ["roster", "eligible"])
def test_il04_weekly_adds_exhausted_blocks_every_add_type(holdover):
    """IL-04: verified current-week adds remaining == 0 blocks all add types, with or without a holdover."""
    eligibility = capacity_for(open_regular=1, holdover=holdover, acquisition=acq(remaining=0)).transaction_eligibility
    assert eligibility.state == "BLOCKED"
    for row in eligibility.by_transaction_type:
        assert row.state == "BLOCKED"
        assert any("weekly acquisition limit reached" in reason.lower() for reason in row.reasons)
    assert eligibility.owner_observed_rule is None
    assert eligibility.weekly_adds_remaining == 0


@pytest.mark.parametrize("acquisition", [None, "stale", "week_unknown", "missing"])
def test_il05_unknown_weekly_adds_needs_a_check_and_is_listed(acquisition):
    """IL-05: unknown or stale weekly adds -> ADD_ONLY ADDITIONAL_CHECK_REQUIRED + 'weekly adds remaining not verified'."""
    value = {None: None, "stale": acq(state="stale"), "week_unknown": acq(remaining=None),
        "missing": acq(remaining=None, limit=None, state="missing")}[acquisition]
    eligibility = capacity_for(open_regular=1, acquisition=value).transaction_eligibility
    add_only = by_type(eligibility)["ADD_ONLY"]
    assert add_only.state == "ADDITIONAL_CHECK_REQUIRED" and add_only.capacity == "SUPPORTED"
    assert any("weekly adds remaining not verified" in check for check in add_only.unverified_checks)
    assert eligibility.owner_observed_rule is None
    clear = capacity_for(open_regular=1, holdover="eligible", acquisition=value).transaction_eligibility
    assert clear.state == "CLEAR", "unknown adds alone does not invent an IL problem"
    assert any("weekly adds remaining not verified" in check for check in by_type(clear)["ADD_ONLY"].unverified_checks)


def test_il06_assignment_dated_yesterday_needs_a_check():
    """IL-06: the slot assignment must describe today (Pacific) for the owner rule."""
    eligibility = capacity_for(open_regular=1, coverage=TODAY - timedelta(days=1)).transaction_eligibility
    add_only = by_type(eligibility)["ADD_ONLY"]
    assert add_only.state == "ADDITIONAL_CHECK_REQUIRED"
    assert eligibility.owner_observed_rule is None
    assert any("assignment" in reason.lower() for reason in add_only.reasons)
    missing = capacity_for(open_regular=1, coverage=None).transaction_eligibility
    assert by_type(missing)["ADD_ONLY"].state == "ADDITIONAL_CHECK_REQUIRED"


def test_il07_unknown_il_eligibility_requires_additional_check_for_every_type():
    """IL-07: IL_ELIGIBILITY_UNKNOWN -> every type ADDITIONAL_CHECK_REQUIRED, never the owner rule."""
    eligibility = capacity_for(open_regular=1, holdover="unknown").transaction_eligibility
    assert eligibility.state == "YAHOO_CHECK_REQUIRED"
    assert all(row.state == "ADDITIONAL_CHECK_REQUIRED" for row in eligibility.by_transaction_type)
    assert eligibility.owner_observed_rule is None


def test_il08_roster_data_conflict_blocks_every_type():
    """IL-08: an overfilled IL slot is a conflict: capacity UNDETERMINED, every type BLOCKED (as V2.2)."""
    capacity = capacity_for(open_regular=1, holdover="conflict")
    eligibility = capacity.transaction_eligibility
    assert capacity.transaction_shape == "UNDETERMINED" and eligibility.state == "BLOCKED"
    assert all((row.state, row.capacity) == ("BLOCKED", "UNDETERMINED") for row in eligibility.by_transaction_type)
    assert eligibility.owner_observed_rule is None


def test_il09_player_pool_eligibility_fallback_is_not_enough_for_the_owner_rule():
    """IL-09: a holdover whose eligible positions came from the player pool (not the roster entry) needs a check."""
    eligibility = capacity_for(open_regular=1, holdover="player_pool").transaction_eligibility
    add_only = by_type(eligibility)["ADD_ONLY"]
    assert add_only.state == "ADDITIONAL_CHECK_REQUIRED"
    assert any("player pool" in reason.lower() for reason in add_only.reasons)
    assert eligibility.il_holdovers[0].eligibility_source == "player_pool"
    assert eligibility_source_of({"eligible_positions": ["PG"]}, {"eligible_positions": ["PG"]}) == "roster"
    assert eligibility_source_of({}, {"eligible_positions": ["PG"]}) == "player_pool"
    assert eligibility_source_of({}, {}) is None


def test_il10_no_holdover_is_clear_on_persisted_evidence():
    """IL-10: without a holdover every type is CLEAR (basis PERSISTED_EVIDENCE); Yahoo checks are still listed."""
    eligibility = capacity_for(open_regular=1, holdover="eligible").transaction_eligibility
    assert eligibility.state == "CLEAR"
    assert eligibility.owner_observed_rule is None
    for row in eligibility.by_transaction_type:
        assert (row.state, row.basis) == ("CLEAR", "PERSISTED_EVIDENCE")
        joined = " ".join(row.unverified_checks).lower()
        assert "game-time lock" in joined and "waiver-claim" in joined


def test_il11_holdover_wording_is_neutral():
    """IL-11: no 'Yahoo may block adds until ... activated'; neutral possible-holdover wording everywhere."""
    for open_regular in (0, 1):
        capacity = capacity_for(open_regular=open_regular)
        texts = [*capacity.warnings, *capacity.transaction_eligibility.reasons,
            *[reason for row in capacity.transaction_eligibility.by_transaction_type for reason in row.reasons]]
        joined = " ".join(texts)
        assert "may block adds" not in joined and "Yahoo may refuse" not in joined
        assert "possible IL holdover" in joined
        assert "no longer" in joined
        # Fix round 1 (Guardian 8): the owner-observed explanation ("activation is not required for an ADD with an
        # open regular spot") lives only in owner_observed_rule; holdover reasons stay short and neutral.
        assert not any("activation is not required" in text.lower() for text in capacity.transaction_eligibility.reasons)
    assert "may refuse adds" not in (TransactionEligibility.__doc__ or "")


def test_il12_banned_phrases_never_appear_in_eligibility_or_owner_rule_text():
    """IL-12: 'allowed', 'legal', 'Yahoo permits', 'safe until', 'will play' and VERIFIED_IL_HOLDOVER are banned."""
    texts = []
    for kwargs in ({}, {"open_regular": 2}, {"open_regular": 0}, {"holdover": "unknown"}, {"holdover": "conflict"},
            {"acquisition": acq(remaining=0)}, {"acquisition": None}, {"holdover": "player_pool"}):
        texts.append(capacity_for(**kwargs).transaction_eligibility.model_dump_json())
    ctx = owner_ctx()
    analysis = analyze_transactions(ctx)
    board = build_board(ctx, "fixture", "t1", ctx.mode, None)
    texts += [analysis.action_label, *[fill.label for fill in analysis.add_only_recommendations],
        *[fill.add_player.action_label for fill in analysis.add_only_recommendations],
        *[fill.add_player.verdict_text for fill in analysis.add_only_recommendations],
        board.transaction_eligibility.model_dump_json()]
    for text in texts:
        for pattern in BANNED:
            assert not re.search(pattern, text, re.IGNORECASE), (pattern, text)


# --- gate (transactions / board) -----------------------------------------------------------------------------------

def test_il13_owner_rule_add_only_fill_keeps_the_model_verdict_with_an_owner_marker():
    """IL-13: OWNER_OBSERVED_RULE ADD_ONLY rows are not hypothetical; model_* audit fields and a marker are set."""
    ctx = owner_ctx()
    assert by_type(ctx.roster_capacity.transaction_eligibility)["ADD_ONLY"].state == "OWNER_OBSERVED_RULE"
    analysis = analyze_transactions(ctx)
    assert analysis.transaction_eligibility.state == "YAHOO_CHECK_REQUIRED"
    fill = analysis.best_addition
    assert fill is not None and fill.add_player.player_id == 11
    assert fill.action_type == "ADD_ONLY" and fill.decision in {"ADD", "STREAM", "MUST ADD"}
    assert fill.transaction_basis == "OWNER_OBSERVED_RULE"
    assert fill.model_action_type == "ADD_ONLY" and fill.model_decision == fill.decision
    assert fill.label.startswith("ADD ONLY — capacity supported by owner-observed Yahoo behavior")
    assert "confirm in Yahoo" in fill.label
    add = fill.add_player
    assert add.recommended_action_type == "ADD_ONLY" and add.recommended_action != HYPOTHETICAL
    assert add.transaction_basis == "OWNER_OBSERVED_RULE"
    assert add.model_recommended_action == add.recommended_action
    assert not add.action_label.startswith("SUPPORTED ADD"), "plain SUPPORTED ADD is never the primary status"
    assert not add.verdict_text.startswith("SUPPORTED ADD")
    assert analysis.recommended_action_type == "ADD_ONLY" and analysis.decision != HYPOTHETICAL
    assert analysis.transaction_basis == "OWNER_OBSERVED_RULE"
    # Idempotent: gating again changes nothing.
    before = analysis.model_dump()
    transaction_gate.gate_transactions(analysis, ctx.roster_capacity)
    assert analysis.model_dump() == before


def test_il14_add_drop_and_move_rows_stay_hypothetical_under_the_owner_rule():
    """IL-14: per-type gating — an ADD_DROP swap or MOVE fill is hypothetical even while ADD_ONLY is owner-rule."""
    eligibility = owner_ctx().roster_capacity.transaction_eligibility
    assert transaction_gate.gated(eligibility, "ADD_ONLY") is False
    assert transaction_gate.gated(eligibility, "ADD_DROP") is True
    assert transaction_gate.gated(eligibility, "MOVE_TO_IL_THEN_ADD") is True
    assert transaction_gate.gated(eligibility, None) is True, "unknown row type falls back to the top-level state"
    full = owner_ctx(open_regular=0)
    analysis = analyze_transactions(full)
    assert analysis.decision == HYPOTHETICAL and analysis.recommended_action_type == "YAHOO_CHECK_REQUIRED"
    for swap in [analysis.best_transaction, *analysis.top_supported_transactions]:
        if swap is not None:
            assert swap.add_player.recommended_action not in {"ADD", "STREAM", "MUST ADD"}
            assert swap.decision not in {"ADD", "STREAM", "MUST ADD"}
            assert swap.add_player.transaction_basis is None


def test_il14b_fail_closed_without_by_transaction_type():
    """IL-14b: an eligibility object without per-type entries gates every type unless the top level is CLEAR."""
    bare = TransactionEligibility(state="YAHOO_CHECK_REQUIRED")
    assert all(transaction_gate.gated(bare, kind) for kind in (*TYPES, None))
    assert not any(transaction_gate.gated(TransactionEligibility(state="CLEAR"), kind) for kind in (*TYPES, None))
    assert not transaction_gate.gated(None, "ADD_ONLY"), "hand-built contexts without capacity keep model fields"


def test_il15_board_aggregates_follow_only_their_own_transaction_type():
    """IL-15: best_add/decision_support un-gate only for an ADD_ONLY board; a drop comparison stays hypothetical."""
    ctx = owner_ctx()
    board = build_board(ctx, "fixture", "t1", ctx.mode, None)
    assert board.recommended_action_type == "ADD_ONLY"
    assert board.transaction_basis == "OWNER_OBSERVED_RULE"
    assert board.best_add_for_team_id == board.model_best_add_for_team_id == 11
    pick = next(row for row in board.candidates if row.player_id == 11)
    assert pick.transaction_basis == "OWNER_OBSERVED_RULE" and pick.recommended_action != HYPOTHETICAL
    if board.decision_support is not None and board.decision_support.supported_count:
        assert board.decision_support.state == "SUPPORTED_ACTION"
    compared = build_board(ctx, "fixture", "t1", ctx.mode, 2)
    if compared.drop_summary is not None and compared.drop_summary.model_decision is not None:
        assert compared.drop_summary.decision == "hypothetical_replacement"
    full = owner_ctx(open_regular=0)
    full_board = build_board(full, "fixture", "t1", full.mode, 2)
    assert full_board.best_add_for_team_id is None and full_board.best_drop_for_team_id is None
    assert full_board.transaction_basis is None
    assert full_board.drop_summary.decision == "hypothetical_replacement"


def test_il16_owner_rule_fill_count_never_exceeds_open_spots_or_adds_remaining():
    """IL-16: at most min(R, weekly adds remaining) owner-rule ADD_ONLY fills."""
    pool = ((11, "C", 90), (12, "PG", 88), (13, "SF", 86))
    for open_regular, remaining in ((1, 3), (2, 3), (2, 1)):
        ctx = owner_ctx(open_regular=open_regular, remaining=remaining, pool=pool)
        analysis = analyze_transactions(ctx)
        owner = [fill for fill in analysis.add_only_recommendations if fill.transaction_basis == "OWNER_OBSERVED_RULE"]
        add_only = [fill for fill in analysis.add_only_recommendations if (fill.model_action_type or fill.action_type) == "ADD_ONLY"]
        assert len(add_only) <= open_regular
        assert len(owner) <= min(open_regular, remaining)
        assert owner, "at least one owner-rule fill exists in this fixture"
        for fill in analysis.add_only_recommendations:
            if fill not in owner:
                assert fill.decision not in {"ADD", "STREAM", "MUST ADD"}


def test_il17_verified_il_holdover_is_never_produced():
    """IL-17: VERIFIED_IL_HOLDOVER is never produced on any fixture."""
    for kwargs in ({}, {"open_regular": 0}, {"holdover": "unknown"}, {"holdover": "player_pool"}, {"holdover": "eligible"}):
        capacity = capacity_for(**kwargs)
        assert "VERIFIED_IL_HOLDOVER" not in {row.il_state for row in capacity.assignments}
        assert "VERIFIED_IL_HOLDOVER" not in capacity.transaction_eligibility.model_dump_json()


# --- lineup side ---------------------------------------------------------------------------------------------------

def _activation_ctx(open_spots):
    capacity = SimpleNamespace(open_roster_spots=open_spots, assignments=[
        SimpleNamespace(player_id=4, slot_kind="injury", roster_slot="IL"),
        SimpleNamespace(player_id=5, slot_kind="injury", roster_slot="IL+"),
        SimpleNamespace(player_id=1, slot_kind="starting", roster_slot="PG")])
    return SimpleNamespace(roster_ids=[1, 2, 4, 5], roster_capacity=capacity)


@pytest.mark.parametrize(("open_spots", "activate", "drop", "code"), [
    (0, 4, None, "DROP_REQUIRED"), (1, 4, 1, "DROP_NOT_ALLOWED"), (0, 1, 2, "NOT_IN_INJURY_SLOT"),
    (0, 9, 1, "NOT_ON_ROSTER"), (None, 4, 1, "CAPACITY_UNDETERMINED"), (0, 4, 5, "INVALID_DROP"),
    (0, 4, 4, "INVALID_DROP"), (0, 4, 77, "INVALID_DROP"),
])
def test_il18_activation_errors_are_typed_and_drop_required_iff_no_open_spot(open_spots, activate, drop, code):
    """IL-18 / D-05: activation validation errors carry a typed code (drop required iff open_roster_spots == 0)."""
    from app.features.lineup.service import validate_activation
    with pytest.raises(HTTPException) as info:
        validate_activation(_activation_ctx(open_spots), activate, drop)
    assert info.value.status_code == 422
    assert getattr(info.value, "code", None) == code
    validate_activation(_activation_ctx(0), 4, 1)
    validate_activation(_activation_ctx(1), 4, None)


def test_il18b_scenario_pair_error_contract_has_a_typed_code():
    """IL-18b / D-05: ScenarioPairError exposes `code` (HTTP 200 batch with per-entry typed errors)."""
    from app.features.lineup.contracts import ScenarioPairError
    assert "code" in ScenarioPairError.model_fields
    assert ScenarioPairError(status_code=422, detail="x").code == "VALIDATION_ERROR"


def test_il19_duplicate_identical_activations_are_deduplicated():
    """IL-19 / MINOR-7: identical (activate, drop) requests are de-duplicated in order, not rejected."""
    from app.features.lineup.service import parse_scenario_activations
    assert parse_scenario_activations([(4, 1), (4, 1), (4, None), (4, 2), (4, None)]) == [(4, 1), (4, None), (4, 2)]


def test_il20_roster_flexibility_counts_il_movable_regular_players():
    """IL-20: M = regular-slot players with fresh status whose saved eligibility lists an injury slot."""
    assert capacity_for(open_regular=1, il_movable=True).il_movable_regular_players == 1
    assert capacity_for(open_regular=1, il_movable=False).il_movable_regular_players == 0
    assert capacity_for(open_regular=1, holdover="conflict").il_movable_regular_players is None
    from app.features.lineup.contracts import LineupResponse
    annotation = LineupResponse.model_fields["transaction_eligibility"].annotation
    assert TransactionEligibility in getattr(annotation, "__args__", (annotation,)), "lineup reads the same contract"
