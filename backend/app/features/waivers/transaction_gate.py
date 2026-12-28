"""V2.2 Yahoo transaction-eligibility gate, applied after every model decision has been made.

The waiver model (weights, thresholds, evidence gates, the Phase 9 permanent-drop gate and the Phase 10 explanation
gate) is untouched. This module only relabels presentation fields: while the shared
`RosterCapacity.transaction_eligibility` is not CLEAR, nothing on the transactions, board, replacements or impact
surface may read as currently actionable. An actionable model verdict (ADD / STREAM / MUST ADD, or an ADD_ONLY /
MOVE_TO_IL_THEN_ADD / ADD_DROP action type) becomes HYPOTHETICAL - YAHOO CHECK REQUIRED and the model value is kept in
a separate `model_*` field. WATCH, HOLD, PASS and INSUFFICIENT EVIDENCE are never touched, so they can never become
actionable. Every function is idempotent (candidates are shared between lists).

An actionable candidate `move_intent` becomes YAHOO_CHECK_REQUIRED (model value in `model_move_intent`); decision
options drop it. Repository Guardian r1: roster `roster_decision` and the drop summary `decision` "review_replacement"
become "hypothetical_replacement" (model value in `model_roster_decision` / `model_decision`), and the board
`best_add_for_team_id` / `best_drop_for_team_id` become null (the model ids are always in
`model_best_add_for_team_id` / `model_best_drop_for_team_id`). Known, documented limits: every count stays a model
count, and the drop summary `best_valid_replacement_id` stays the model's first supported pair; it names a card whose
own verdict is gated, so it is never actionable by itself.

V2.2.1: gating is per transaction type. A row is gated iff the shared eligibility's `by_transaction_type` entry for the
row's own type is not CLEAR / OWNER_OBSERVED_RULE (fail closed: an unknown row type or a missing entry falls back to
the top-level state). OWNER_OBSERVED_RULE ADD_ONLY rows keep the model verdict, fill the model_* audit fields, carry
`transaction_basis="OWNER_OBSERVED_RULE"` and an owner-rule label (never a plain "SUPPORTED ADD"); at most
min(open regular spots, weekly adds remaining) fills keep it. Board aggregates un-gate only when their own type is
ADD_ONLY under the owner rule; drop summaries and ADD_DROP / MOVE rows never do.
"""

from app.features.waivers.contracts import (
    ACTIONABLE_TYPE_STATES,
    HYPOTHETICAL_DECISION,
    HYPOTHETICAL_HEADLINE,
    OWNER_RULE_LABEL,
    WEEKLY_LIMIT_LABEL,
    Candidate,
    DecisionSupport,
    DropSummary,
    FillRecommendation,
    OptionGroups,
    RosterCapacity,
    SwapAnalysis,
    TransactionAnalysis,
    TransactionEligibility,
    WaiverBoard,
    WaiverImpact,
)

ACTIONABLE_DECISIONS = frozenset({"ADD", "STREAM", "MUST ADD"})
ACTIONABLE_TYPES = frozenset({"ADD_ONLY", "MOVE_TO_IL_THEN_ADD", "ADD_DROP"})
ACTIONABLE_INTENTS = frozenset({"STREAM", "TWO_WEEK_STREAM", "LONGER_TERM_ADD"})
GATED_TYPE = "YAHOO_CHECK_REQUIRED"
GATED_VERDICT = "HYPOTHETICAL_YAHOO_CHECK"
GATED_CLASS = "HYPOTHETICAL_YAHOO_CHECK"
GATED_ROSTER_DECISION = "hypothetical_replacement"
OWNER_BASIS = "OWNER_OBSERVED_RULE"
_SUPPORTED_PREFIX = "SUPPORTED ADD — "
_OWNER_STRIP_PREFIXES = (_SUPPORTED_PREFIX, "ADD ONLY: ", "ADD ONLY — ")


def eligibility_of(capacity: RosterCapacity | None) -> TransactionEligibility | None:
    """The shared answer from `analyze_roster_capacity` (always set by the loader). Hand-built contexts without a
    capacity analysis have none; they keep the model fields unchanged (`transaction_eligibility` stays null)."""
    return capacity.transaction_eligibility if capacity is not None else None


def type_state(eligibility: TransactionEligibility | None, action_type: str | None) -> str | None:
    if eligibility is None or action_type is None:
        return None
    entry = next((row for row in eligibility.by_transaction_type if row.transaction_type == action_type), None)
    return entry.state if entry is not None else None


def gated(eligibility: TransactionEligibility | None, action_type: str | None = None) -> bool:
    """Per-type gate. None eligibility (hand-built contexts) and a CLEAR top level never gate; otherwise the row's own
    type must be CLEAR or OWNER_OBSERVED_RULE. Unknown type or missing entry: gated (fail closed)."""
    if eligibility is None or eligibility.state == "CLEAR":
        return False
    return type_state(eligibility, action_type) not in ACTIONABLE_TYPE_STATES


def owner_rule(eligibility: TransactionEligibility | None, action_type: str | None) -> bool:
    """True only for ADD_ONLY while that type rests on the owner-observed holdover rule."""
    return (eligibility is not None and eligibility.state != "CLEAR" and action_type == "ADD_ONLY"
        and type_state(eligibility, "ADD_ONLY") == OWNER_BASIS)


def limit_blocked(eligibility: TransactionEligibility | None) -> bool:
    """Fix round 1 (Guardian 5): BLOCKED because the VERIFIED weekly acquisition limit is reached (capacity determined,
    current-week adds evidence available or partial, 0 remaining) - not an unverified hypothetical."""
    if eligibility is None or eligibility.state != "BLOCKED" or eligibility.weekly_adds_remaining != 0:
        return False
    if eligibility.weekly_adds_state not in {"available", "partial"}:
        return False
    add_only = next((row for row in eligibility.by_transaction_type if row.transaction_type == "ADD_ONLY"), None)
    return add_only is not None and add_only.state == "BLOCKED" and add_only.capacity != "UNDETERMINED"


def gated_label(eligibility: TransactionEligibility | None) -> str:
    return WEEKLY_LIMIT_LABEL if limit_blocked(eligibility) else HYPOTHETICAL_DECISION


def hypothetical_text(text: str, eligibility: TransactionEligibility | None = None) -> str:
    body = text[len(_SUPPORTED_PREFIX):] if text.startswith(_SUPPORTED_PREFIX) else text
    body = body.replace("SUPPORTED ADD", "model-supported add")
    if limit_blocked(eligibility):
        return f"{WEEKLY_LIMIT_LABEL} — {body}".strip(" —") if body else WEEKLY_LIMIT_LABEL
    return f"{HYPOTHETICAL_DECISION} — {body} {HYPOTHETICAL_HEADLINE}".strip()


def owner_text(text: str) -> str:
    body = text
    for prefix in _OWNER_STRIP_PREFIXES:
        if body.startswith(prefix):
            body = body[len(prefix):]
            break
    body = body.replace("SUPPORTED ADD", "model-supported add")
    return f"{OWNER_RULE_LABEL}. {body}".strip() if body else OWNER_RULE_LABEL


def _actionable(decision: str | None, action_type: str | None) -> bool:
    return decision in ACTIONABLE_DECISIONS or action_type in ACTIONABLE_TYPES


def _candidate_kind(row: Candidate) -> str | None:
    return row.model_recommended_action_type if row.model_recommended_action is not None else row.recommended_action_type


def _restore_candidate(row: Candidate) -> None:
    """Undo an owner-rule annotation so the row can be gated (e.g. a fill beyond the owner-rule count)."""
    row.recommended_action = row.model_recommended_action
    row.recommended_action_type = row.model_recommended_action_type
    row.action_label = row.model_action_label or row.action_label
    row.verdict = row.model_verdict
    row.verdict_text = row.model_verdict_text or row.verdict_text
    if row.model_move_intent is not None:
        row.move_intent = row.model_move_intent
    row.model_recommended_action = row.model_recommended_action_type = row.model_action_label = None
    row.model_verdict = row.model_verdict_text = row.model_move_intent = None
    row.transaction_basis = None
    _sync_verdict_dimension(row)


def _sync_verdict_dimension(row: Candidate) -> None:
    for dimension in row.evidence_dimensions:
        if dimension.key == "TRANSACTION_VERDICT":
            dimension.state, dimension.text = row.verdict, row.verdict_text


def _annotate_owner_candidate(row: Candidate) -> None:
    if row.transaction_basis == OWNER_BASIS or row.model_recommended_action is not None:
        return
    if not _actionable(row.recommended_action, row.recommended_action_type) and row.verdict != "SUPPORTED_ADD":
        return
    row.model_recommended_action = row.recommended_action
    row.model_recommended_action_type = row.recommended_action_type
    row.model_action_label = row.action_label
    row.model_verdict = row.verdict
    row.model_verdict_text = row.verdict_text
    row.transaction_basis = OWNER_BASIS
    row.action_label = owner_text(row.action_label)
    row.verdict_text = owner_text(row.verdict_text)
    _sync_verdict_dimension(row)


def gate_candidate(row: Candidate | None, eligibility: TransactionEligibility | None, action_type: str | None = None,
        allow_owner: bool = True) -> None:
    if row is None or eligibility is None:
        return
    kind = action_type or _candidate_kind(row)
    if not gated(eligibility, kind) and (allow_owner or not owner_rule(eligibility, kind)):
        if owner_rule(eligibility, kind):
            _annotate_owner_candidate(row)
        return
    if row.transaction_basis == OWNER_BASIS:
        _restore_candidate(row)
    if row.model_recommended_action is not None:
        return
    if not _actionable(row.recommended_action, row.recommended_action_type) and row.verdict != "SUPPORTED_ADD":
        return
    row.model_recommended_action = row.recommended_action
    row.model_recommended_action_type = row.recommended_action_type
    row.model_action_label = row.action_label
    row.model_verdict = row.verdict
    row.model_verdict_text = row.verdict_text
    if row.move_intent in ACTIONABLE_INTENTS:
        row.model_move_intent, row.move_intent = row.move_intent, GATED_TYPE
    if row.recommended_action in ACTIONABLE_DECISIONS:
        row.recommended_action = HYPOTHETICAL_DECISION
    if row.recommended_action_type in ACTIONABLE_TYPES:
        row.recommended_action_type = GATED_TYPE
    if row.verdict == "SUPPORTED_ADD":
        row.verdict = GATED_VERDICT
    row.verdict_text = hypothetical_text(row.verdict_text, eligibility)
    row.action_label = hypothetical_text(row.action_label, eligibility)
    if row.decision_support_class == "SUPPORTED_ACTION":
        row.decision_support_class = GATED_CLASS
    _sync_verdict_dimension(row)


def gate_swap(swap: SwapAnalysis | None, eligibility: TransactionEligibility | None) -> None:
    """A swap is always ADD_DROP-typed."""
    if swap is None or not gated(eligibility, "ADD_DROP"):
        return
    gate_candidate(swap.add_player, eligibility, "ADD_DROP")
    if swap.model_decision is None and swap.decision in ACTIONABLE_DECISIONS:
        swap.model_decision = swap.decision
        swap.decision = HYPOTHETICAL_DECISION


def gate_fill(fill: FillRecommendation | None, eligibility: TransactionEligibility | None,
        allow_owner: bool = True) -> None:
    if fill is None or eligibility is None:
        return
    kind = fill.model_action_type or fill.action_type
    if not gated(eligibility, kind) and (allow_owner or not owner_rule(eligibility, kind)):
        if owner_rule(eligibility, kind) and fill.transaction_basis != OWNER_BASIS and fill.model_action_type is None \
                and _actionable(fill.decision, fill.action_type):
            fill.model_action_type, fill.model_label, fill.model_decision = fill.action_type, fill.label, fill.decision
            fill.transaction_basis = OWNER_BASIS
            fill.label = owner_text(fill.label)
        gate_candidate(fill.add_player, eligibility, kind)
        return
    if fill.transaction_basis == OWNER_BASIS:
        fill.action_type, fill.label, fill.decision = fill.model_action_type, fill.model_label, fill.model_decision
        fill.model_action_type = fill.model_label = fill.model_decision = None
        fill.transaction_basis = None
    gate_candidate(fill.add_player, eligibility, kind, allow_owner=False)
    if fill.model_action_type is None and _actionable(fill.decision, fill.action_type):
        fill.model_action_type, fill.model_label, fill.model_decision = fill.action_type, fill.label, fill.decision
        if fill.action_type in ACTIONABLE_TYPES:
            fill.action_type = GATED_TYPE
        if fill.decision in ACTIONABLE_DECISIONS:
            fill.decision = HYPOTHETICAL_DECISION
        fill.label = hypothetical_text(fill.label, eligibility)


def owner_fill_cap(capacity: RosterCapacity | None, eligibility: TransactionEligibility | None) -> int:
    """At most min(open regular spots, weekly adds remaining) owner-rule ADD ONLY fills."""
    if capacity is None or eligibility is None or not owner_rule(eligibility, "ADD_ONLY"):
        return 0
    return max(0, min(capacity.open_roster_spots or 0, eligibility.weekly_adds_remaining or 0))


def gate_transactions(analysis: TransactionAnalysis, capacity: RosterCapacity | None) -> TransactionAnalysis:
    eligibility = eligibility_of(capacity)
    analysis.transaction_eligibility = eligibility
    if analysis.model_decision is None:
        analysis.model_decision = analysis.decision
        analysis.model_recommended_action_type = analysis.recommended_action_type
        analysis.model_action_label = analysis.action_label
    if not gated(eligibility):
        return analysis
    for swap in [analysis.best_transaction, *analysis.top_supported_transactions]:
        gate_swap(swap, eligibility)
    cap = owner_fill_cap(capacity, eligibility)
    owner_count = 0
    fills = list({id(fill): fill for fill in [*analysis.add_only_recommendations, analysis.best_addition]
        if fill is not None}.values())
    for fill in fills:
        kind = fill.model_action_type or fill.action_type
        allow = owner_rule(eligibility, kind) and owner_count < cap
        gate_fill(fill, eligibility, allow_owner=allow)
        owner_count += fill.transaction_basis == OWNER_BASIS
    kind = analysis.model_recommended_action_type
    best = analysis.best_addition
    if owner_rule(eligibility, kind) and best is not None and best.transaction_basis == OWNER_BASIS:
        analysis.transaction_basis = OWNER_BASIS
        analysis.action_label = owner_text(analysis.model_action_label or analysis.action_label)
        return analysis
    if _actionable(analysis.decision, analysis.recommended_action_type):
        if analysis.decision in ACTIONABLE_DECISIONS:
            analysis.decision = HYPOTHETICAL_DECISION
        if analysis.recommended_action_type in ACTIONABLE_TYPES:
            analysis.recommended_action_type = GATED_TYPE
        analysis.action_label = hypothetical_text(analysis.action_label, eligibility)
        analysis.decision_reasons = [*eligibility.reasons[:1], *analysis.decision_reasons][:5]  # type: ignore[union-attr]
    return analysis


def gate_drop_summary(summary: DropSummary | None, eligibility: TransactionEligibility | None) -> None:
    """A drop summary is always ADD_DROP-typed; it never rests on the owner rule."""
    if summary is None or not gated(eligibility, "ADD_DROP") or summary.model_result is not None:
        return
    if summary.decision != "review_replacement":
        return
    summary.model_decision, summary.decision = summary.decision, GATED_ROSTER_DECISION
    summary.model_result, summary.model_headline = summary.result, summary.headline
    summary.result = HYPOTHETICAL_DECISION
    body = summary.headline[len(_SUPPORTED_PREFIX):] if summary.headline.startswith(_SUPPORTED_PREFIX) else summary.headline
    body = body.replace('SUPPORTED ADD', 'model-supported add')
    summary.headline = (f"{WEEKLY_LIMIT_LABEL} — {body}".strip(" —") if limit_blocked(eligibility)
        else f"{HYPOTHETICAL_HEADLINE} {body}".strip())


def gate_decision_support(support: DecisionSupport | None, eligibility: TransactionEligibility | None,
        owner_board: bool = False) -> None:
    """Options gate per their own action type; the aggregate state stays SUPPORTED_ACTION only for an owner-rule
    ADD_ONLY board with at least one remaining owner-rule option."""
    if support is None or not gated(eligibility):
        return
    gated_count = 0
    kept: set[int] = set()
    for option in support.options:
        if option.classification != "SUPPORTED_ACTION":
            continue
        if owner_board and owner_rule(eligibility, option.action_type):
            kept.add(option.player_id)
            if option.transaction_basis != OWNER_BASIS:
                option.transaction_basis = OWNER_BASIS
                option.headline = owner_text(option.headline) if option.headline else OWNER_RULE_LABEL
            continue
        gated_count += 1
        option.model_classification = option.classification
        option.classification = GATED_CLASS
        if option.action_type in ACTIONABLE_TYPES:
            option.action_type = GATED_TYPE
        if option.verdict == "SUPPORTED_ADD":
            option.verdict = GATED_VERDICT
        option.verdict_text = hypothetical_text(option.verdict_text, eligibility)
        option.headline = hypothetical_text(option.headline, eligibility) if option.headline else gated_label(eligibility)
        option.reason = hypothetical_text(option.reason, eligibility)
        option.move_intent = None
        option.user_action = gated_label(eligibility)
        for dimension in option.evidence_dimensions:
            if dimension.key == "TRANSACTION_VERDICT":
                dimension.state, dimension.text = option.verdict, option.verdict_text
    kept |= {option.player_id for option in support.options if option.transaction_basis == OWNER_BASIS}
    for group in support.groups:
        if group.verdict == "SUPPORTED_ADD" and group.player_id not in kept:
            group.verdict = GATED_VERDICT
            group.title = group.title.replace("BEST SUPPORTED ", "BEST MODEL-SUPPORTED ") + (
                " — BLOCKED (WEEKLY ACQUISITION LIMIT REACHED)" if limit_blocked(eligibility) else " — YAHOO CHECK REQUIRED")
    if support.state == "SUPPORTED_ACTION" and not kept:
        count = gated_count or support.supported_count
        support.state = GATED_CLASS
        plural = 's' if count != 1 else ''
        support.headline = (f"{WEEKLY_LIMIT_LABEL} — {count} model-supported comparison{plural}; no add is actionable "
            "this week." if limit_blocked(eligibility) else f"{count} model-supported comparison{plural}; "
            "Yahoo transaction eligibility is not verified.")
        support.detail = " ".join([*eligibility.reasons[:1], support.detail]).strip()  # type: ignore[union-attr]


def gate_option_groups(groups: OptionGroups | None, eligibility: TransactionEligibility | None) -> None:
    if groups is None or not gated(eligibility):
        return
    for need in groups.by_need:
        if need.action_type in ACTIONABLE_TYPES and gated(eligibility, need.action_type):
            need.action_type = GATED_TYPE
            need.reason = hypothetical_text(need.reason, eligibility)


def gate_roster_decision(row: Candidate, eligibility: TransactionEligibility | None) -> None:
    """A roster player's "review_replacement" (a supported replacement exists) is a current ADD_DROP action; gate it."""
    if not gated(eligibility, "ADD_DROP") or row.roster_decision != "review_replacement":
        return
    row.model_roster_decision, row.roster_decision = row.roster_decision, GATED_ROSTER_DECISION


def gate_board(board: WaiverBoard, capacity: RosterCapacity | None) -> WaiverBoard:
    eligibility = eligibility_of(capacity)
    board.transaction_eligibility = eligibility
    if board.model_recommended_action_type is None:
        board.model_recommended_action_type = board.recommended_action_type
    if board.model_best_add_for_team_id is None and board.model_best_drop_for_team_id is None:
        board.model_best_add_for_team_id = board.best_add_for_team_id
        board.model_best_drop_for_team_id = board.best_drop_for_team_id
    if not gated(eligibility):
        return board
    owner_board = owner_rule(eligibility, board.model_recommended_action_type)
    board.best_drop_for_team_id = None
    if owner_board:
        board.transaction_basis = OWNER_BASIS
    else:
        board.best_add_for_team_id = None
    for row in board.roster:
        gate_roster_decision(row, eligibility)
    for row in board.candidates:
        gate_candidate(row, eligibility)
    if owner_board and board.best_add_for_team_id is not None:
        pick = next((row for row in board.candidates if row.player_id == board.best_add_for_team_id), None)
        if pick is not None and pick.transaction_basis != OWNER_BASIS:
            board.best_add_for_team_id = None
    gate_drop_summary(board.drop_summary, eligibility)
    gate_decision_support(board.decision_support, eligibility, owner_board)
    gate_option_groups(board.option_groups, eligibility)
    if board.recommended_action_type in ACTIONABLE_TYPES and gated(eligibility, board.recommended_action_type):
        board.recommended_action_type = GATED_TYPE
    result_kind = "ADD_DROP" if board.selected_drop_player_id is not None else board.model_recommended_action_type
    if board.selected_player_result in ACTIONABLE_DECISIONS and gated(eligibility, result_kind):
        board.selected_player_result = HYPOTHETICAL_DECISION
    return board


def gate_impact(impact: WaiverImpact, capacity: RosterCapacity | None) -> WaiverImpact:
    eligibility = eligibility_of(capacity)
    impact.transaction_eligibility = eligibility
    gate_candidate(impact.candidate, eligibility)
    return impact
