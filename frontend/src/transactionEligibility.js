// V2.2.1 — the ONE frontend reader of the backend's per-transaction-type eligibility
// (`transaction_eligibility.by_transaction_type`). Display only: every state, capacity and count comes from the backend.
// Fail closed everywhere: an absent, unknown or contradictory field is never actionable.

export const OWNER_BASIS = "OWNER_OBSERVED_RULE";
export const TRANSACTION_TYPES = ["ADD_ONLY", "ADD_DROP", "MOVE_TO_IL_THEN_ADD"];
export const TRANSACTION_TYPE_LABELS = { ADD_ONLY: "ADD ONLY", ADD_DROP: "ADD + DROP", MOVE_TO_IL_THEN_ADD: "MOVE TO IL THEN ADD" };
export const OWNER_CHIP = "ADD ONLY — OWNER-OBSERVED RULE · CONFIRM IN YAHOO";
export const OWNER_ALTERNATIVE_CHIP = "ADD ONLY — OWNER-OBSERVED RULE · ALTERNATIVE · CONFIRM IN YAHOO";
export const WEEKLY_LIMIT_TEXT = "BLOCKED — WEEKLY ACQUISITION LIMIT REACHED";

const TOP_STATES = new Set(["CLEAR", "YAHOO_CHECK_REQUIRED", "BLOCKED"]);
const TYPE_STATES = new Set(["CLEAR", "OWNER_OBSERVED_RULE", "ADDITIONAL_CHECK_REQUIRED", "BLOCKED"]);
const CAPACITIES = new Set(["SUPPORTED", "REQUIRES_DROP", "REQUIRES_IL_MOVE", "NOT_AVAILABLE", "UNDETERMINED"]);
const STATE_TEXT = {
  CLEAR: "CLEAR",
  OWNER_OBSERVED_RULE: "OWNER-OBSERVED RULE (not provider-verified)",
  ADDITIONAL_CHECK_REQUIRED: "YAHOO CHECK REQUIRED",
  BLOCKED: "BLOCKED",
  NOT_REPORTED: "NOT REPORTED",
};
const CHIP_TEXT = {
  CLEAR: "CLEAR",
  OWNER_OBSERVED_RULE: "OWNER RULE · CONFIRM IN YAHOO",
  ADDITIONAL_CHECK_REQUIRED: "YAHOO CHECK",
  BLOCKED: "BLOCKED",
  NOT_REPORTED: "NOT REPORTED",
};
const CAPACITY_TEXT = {
  SUPPORTED: "open regular spot",
  REQUIRES_DROP: "requires a drop",
  REQUIRES_IL_MOVE: "requires an IL move",
  NOT_AVAILABLE: "not available",
  UNDETERMINED: "undetermined",
};

const strings = (value) => (Array.isArray(value) ? value.filter((item) => typeof item === "string" && item) : []);

/** The shared eligibility object of any payload (top-level first, then roster_capacity); null when absent. */
export function eligibilityOf(payload) {
  return payload?.transaction_eligibility ?? payload?.roster_capacity?.transaction_eligibility ?? null;
}

/**
 * One transaction type's status. Fail closed: no eligibility, an unknown top-level state, no per-type list, no entry
 * or an unknown state is NOT_REPORTED. Contradictions are demoted: anything under a BLOCKED top level is BLOCKED; a
 * CLEAR type under a non-CLEAR top level needs a Yahoo check; the owner rule counts only for ADD_ONLY with SUPPORTED
 * capacity, an OWNER_OBSERVED_RULE basis and the backend's owner-observed rule text.
 */
export function typeStatus(eligibility, type) {
  const label = TRANSACTION_TYPE_LABELS[type] ?? String(type ?? "UNKNOWN TYPE");
  const base = { type, label, state: "NOT_REPORTED", capacity: "UNDETERMINED", basis: "NONE", actionable: false, owner: false,
    reasons: [], unverified_checks: [] };
  if (!eligibility || typeof eligibility !== "object" || !TOP_STATES.has(eligibility.state)) {
    return finish({ ...base, reasons: ["Transaction eligibility was not reported."] });
  }
  const list = Array.isArray(eligibility.by_transaction_type) ? eligibility.by_transaction_type : null;
  const entry = list?.find((row) => row?.transaction_type === type) ?? null;
  if (!entry || !TYPE_STATES.has(entry.state)) {
    return finish({ ...base, reasons: [`${label} eligibility was not reported by this API version.`] });
  }
  let state = entry.state;
  const capacity = CAPACITIES.has(entry.capacity) ? entry.capacity : "UNDETERMINED";
  const reasons = strings(entry.reasons);
  if (eligibility.state === "BLOCKED" && state !== "BLOCKED") state = "BLOCKED";
  if (eligibility.state !== "CLEAR" && state === "CLEAR") state = "ADDITIONAL_CHECK_REQUIRED";
  if (state === "OWNER_OBSERVED_RULE") {
    const owner = type === "ADD_ONLY" && entry.basis === OWNER_BASIS && capacity === "SUPPORTED"
      && typeof eligibility.owner_observed_rule === "string" && eligibility.owner_observed_rule.length > 0;
    if (!owner) state = "ADDITIONAL_CHECK_REQUIRED";
  }
  return finish({ ...base, state, capacity, basis: typeof entry.basis === "string" ? entry.basis : "NONE",
    actionable: state === "CLEAR" || state === "OWNER_OBSERVED_RULE", owner: state === "OWNER_OBSERVED_RULE",
    reasons, unverified_checks: strings(entry.unverified_checks) });
}

function finish(status) {
  return { ...status, state_text: STATE_TEXT[status.state], chip: CHIP_TEXT[status.state],
    capacity_text: CAPACITY_TEXT[status.capacity] ?? "undetermined" };
}

/** Fully CLEAR: the top level is CLEAR and every transaction type is reported CLEAR (absent entries fail closed). */
export function transactionClear(eligibility) {
  return eligibility?.state === "CLEAR" && TRANSACTION_TYPES.every((type) => typeStatus(eligibility, type).state === "CLEAR");
}

/** Whether a row of this transaction type may keep its model verdict; an unknown type uses the top level (fail closed). */
export function typeActionable(eligibility, type) {
  if (!TRANSACTION_TYPE_LABELS[type]) return transactionClear(eligibility);
  return typeStatus(eligibility, type).actionable;
}

/** Short row chip, e.g. "ADD ONLY: OWNER RULE · CONFIRM IN YAHOO" — never the long blocker text. */
export function rowChip(eligibility, type) {
  const status = typeStatus(eligibility, type);
  return `${status.label}: ${status.chip}`;
}

function weeklyAddsText(eligibility) {
  const remaining = eligibility?.weekly_adds_remaining;
  const limit = eligibility?.weekly_add_limit;
  const known = ["available", "partial"].includes(eligibility?.weekly_adds_state) && typeof remaining === "number";
  if (!known) return "Weekly adds remaining NOT VERIFIED";
  return `${remaining}${typeof limit === "number" ? ` of ${limit}` : ""} weekly adds remaining`;
}

/**
 * Fix round 1 (Guardian 5): BLOCKED because the VERIFIED weekly acquisition limit is reached — current-week adds
 * evidence (available / partial) with 0 remaining and a determined ADD ONLY capacity. Mirrors the backend's
 * transaction_gate.limit_blocked; it is still fail closed (nothing becomes actionable), only the wording differs.
 */
export function weeklyLimitReached(eligibility) {
  if (eligibility?.state !== "BLOCKED" || eligibility?.weekly_adds_remaining !== 0) return false;
  if (!["available", "partial"].includes(eligibility?.weekly_adds_state)) return false;
  const addOnly = Array.isArray(eligibility?.by_transaction_type)
    ? eligibility.by_transaction_type.find((row) => row?.transaction_type === "ADD_ONLY") : null;
  return addOnly?.state === "BLOCKED" && addOnly?.capacity !== "UNDETERMINED";
}

/** Distinct player ids carrying the backend's owner-rule marker across board candidates, options and fills. */
export function ownerRuleCount(...payloads) {
  const ids = new Set();
  const take = (row, id = row?.player_id) => { if (row?.transaction_basis === OWNER_BASIS && id !== null && id !== undefined) ids.add(String(id)); };
  for (const payload of payloads) {
    if (!payload || typeof payload !== "object") continue;
    for (const row of Array.isArray(payload.candidates) ? payload.candidates : []) take(row);
    for (const row of Array.isArray(payload.decision_support?.options) ? payload.decision_support.options : []) take(row);
    for (const fill of [...(Array.isArray(payload.add_only_recommendations) ? payload.add_only_recommendations : []), payload.best_addition]) {
      if (fill) take(fill, fill.add_player?.player_id);
    }
  }
  return ids.size;
}

/**
 * Fix round 1 (Guardian 7 / QA D2): owner-rule ADD ONLY rows are alternatives when there are more of them than
 * min(open regular spots, weekly adds remaining) — the backend's owner_rule_add_limit. Unknown limit: fail closed
 * (every owner row is an alternative once there is more than one).
 */
export function ownerAlternatives(eligibility, ownerCount = 0) {
  const none = { limit: null, count: ownerCount, alternative: false, note: null };
  if (!typeStatus(eligibility, "ADD_ONLY").owner || !(ownerCount > 0)) return none;
  const raw = eligibility.owner_rule_add_limit;
  const limit = typeof raw === "number" && Number.isInteger(raw) && raw >= 0 ? raw : null;
  if (limit === null) {
    return ownerCount > 1 ? { limit, count: ownerCount, alternative: true,
      note: "The number of adds that fit the open regular spot(s) was not reported; treat these as alternatives and choose one" } : none;
  }
  if (ownerCount <= limit) return { ...none, limit };
  return { limit, count: ownerCount, alternative: true,
    note: `Up to ${limit} add(s) fit the open regular spot(s); ${limit === 1 ? "choose one" : `choose up to ${limit}`}` };
}

/** The per-type strip: ADD ONLY / ADD + DROP / MOVE TO IL THEN ADD, each with state and capacity, plus weekly adds. */
export function transactionStatusStrip(eligibility, ownerCount = 0) {
  const alternatives = ownerAlternatives(eligibility, ownerCount);
  return {
    entries: TRANSACTION_TYPES.map((type) => typeStatus(eligibility, type)),
    weeklyAdds: weeklyAddsText(eligibility),
    ownerRule: typeStatus(eligibility, "ADD_ONLY").owner ? eligibility.owner_observed_rule : null,
    ownerNote: alternatives.note,
    alternative: alternatives.alternative,
  };
}

const holdoversOf = (eligibility) => (Array.isArray(eligibility?.il_holdovers) ? eligibility.il_holdovers : []).filter((row) => row?.player_name);

/**
 * The ONE notice summary (shared by the Waiver Center and the Daily Matchup banner). Fix round 1 (Guardian 4/8):
 * BLOCKED leads (with the weekly-limit reason when verified); possible holdovers and unknown-eligibility occupants are
 * described separately (unknown is never "no longer listed"); the owner-observed explanation itself is NOT repeated
 * here — it appears once, as the notice's ownerRule, only when ADD ONLY rests on it.
 */
export function noticeSummary(eligibility) {
  if (!eligibility || !TOP_STATES.has(eligibility?.state)) {
    return "Transaction eligibility was not reported by this response, so no move is shown as currently actionable.";
  }
  const parts = [];
  if (eligibility.state === "BLOCKED") {
    parts.push(weeklyLimitReached(eligibility)
      ? "BLOCKED — weekly acquisition limit reached for the current week; no add is actionable until Yahoo's weekly adds reset."
      : `BLOCKED — ${strings(eligibility.reasons)[0] ?? "transaction eligibility is blocked"}; no move is actionable.`);
  }
  const holdovers = holdoversOf(eligibility);
  const possible = holdovers.filter((row) => row.il_state === "POSSIBLE_IL_HOLDOVER").map((row) => row.player_name);
  const unknown = holdovers.filter((row) => row.il_state === "IL_ELIGIBILITY_UNKNOWN").map((row) => row.player_name);
  const other = holdovers.filter((row) => !["POSSIBLE_IL_HOLDOVER", "IL_ELIGIBILITY_UNKNOWN"].includes(row.il_state)).map((row) => row.player_name);
  if (possible.length) parts.push(`Possible IL holdover: ${possible.join(", ")} — the saved Yahoo eligibility no longer lists the injury slot.`);
  if (unknown.length) parts.push(`IL eligibility unknown: ${unknown.join(", ")} — the saved Yahoo eligible positions are missing.`);
  if (other.length) parts.push(`Injury-slot occupant needs a Yahoo check: ${other.join(", ")}.`);
  if (eligibility.state !== "BLOCKED") {
    parts.push(typeStatus(eligibility, "ADD_ONLY").owner
      ? "ADD ONLY with an open regular spot rests on the note below; every other move needs a Yahoo check."
      : "Every move needs a Yahoo check.");
  }
  return parts.join(" ");
}

/** The ONE shared IL / eligibility notice (null when fully CLEAR); neutral wording, owner rule only when applied. */
export function ilNotice(eligibility, ownerCount = 0) {
  if (transactionClear(eligibility)) return null;
  const strip = transactionStatusStrip(eligibility, ownerCount);
  return { state: eligibility?.state ?? "NOT_REPORTED", summary: noticeSummary(eligibility), ownerRule: strip.ownerRule, strip,
    reasons: strings(eligibility?.reasons) };
}

const VERDICT_TEXT = {
  SUPPORTED_ADD: "SUPPORTED ADD", WATCH_ONLY: "WATCH ONLY", NEAR_TIE: "NEAR TIE — NO STRONG PREFERENCE",
  DO_NOT_ADD: "DO NOT ADD", CANNOT_EVALUATE: "CANNOT EVALUATE", HYPOTHETICAL_YAHOO_CHECK: "HYPOTHETICAL - YAHOO CHECK REQUIRED",
};

/**
 * The displayed verdict on every Waiver Center surface. SUPPORTED ADD stays only when fully CLEAR; an owner-rule row
 * (backend transaction_basis) shows the owner chip only while ADD ONLY is OWNER_OBSERVED_RULE; otherwise HYPOTHETICAL.
 */
export function displayVerdict(verdict, basis, eligibility, { alternative = false } = {}) {
  const value = verdict ?? "CANNOT_EVALUATE";
  const limited = weeklyLimitReached(eligibility);
  if (limited && (value === "SUPPORTED_ADD" || value === "HYPOTHETICAL_YAHOO_CHECK")) return { code: "BLOCKED", text: WEEKLY_LIMIT_TEXT };
  if (value !== "SUPPORTED_ADD") return { code: value, text: VERDICT_TEXT[value] ?? value };
  if (basis === OWNER_BASIS) {
    return typeStatus(eligibility, "ADD_ONLY").owner ? { code: OWNER_BASIS, text: alternative ? OWNER_ALTERNATIVE_CHIP : OWNER_CHIP }
      : { code: "HYPOTHETICAL_YAHOO_CHECK", text: VERDICT_TEXT.HYPOTHETICAL_YAHOO_CHECK };
  }
  return transactionClear(eligibility) ? { code: value, text: VERDICT_TEXT[value] }
    : { code: "HYPOTHETICAL_YAHOO_CHECK", text: VERDICT_TEXT.HYPOTHETICAL_YAHOO_CHECK };
}

const finite = (value) => typeof value === "number" && Number.isFinite(value);
const idOf = (value) => (value === null || value === undefined || String(value).trim() === "" ? null : String(value));

function movable(row) {
  return ["starting", "bench"].includes(row?.slot_kind) && row?.status_state === "available"
    && Array.isArray(row?.eligible_injury_slots) && row.eligible_injury_slots.length > 0;
}

function flex(R, I, M) {
  if (![R, I, M].every(finite)) {
    return { R: finite(R) ? R : null, I: finite(I) ? I : null, M: finite(M) ? M : null, adds: null,
      text: "Adds without a drop: unknown (roster capacity incomplete)" };
  }
  const adds = Math.max(0, R) + Math.min(Math.max(0, I), Math.max(0, M));
  return { R, I, M, adds, text: `Adds without a drop: ${adds} (${R} open regular + min(${I} open IL, ${M} IL-movable))` };
}

/**
 * Roster flexibility from capacity: R open regular spots, I open IL slots, M regular-slot players with fresh status
 * whose saved eligibility lists an injury slot; adds without a drop = R + min(I, M). M is counted from the capacity
 * assignments when present, else the backend's il_movable_regular_players; unknown stays unknown.
 */
export function rosterFlexibility(capacity) {
  const assignments = Array.isArray(capacity?.assignments) && capacity.assignments.length ? capacity.assignments : null;
  const M = assignments ? assignments.filter(movable).length : capacity?.il_movable_regular_players;
  return flex(capacity?.open_roster_spots, capacity?.open_injury_slots, M);
}

/**
 * KEEP vs ACTIVATE flexibility. Activating frees the player's injury slot (I + 1); with a drop the activated player
 * takes the dropped player's spot (R unchanged), without one he takes an open regular spot (R - 1). M loses a dropped
 * IL-movable player and gains the activated player only if his own fresh saved eligibility lists an injury slot.
 */
export function activationFlexibility(capacity, { activateId = null, dropId = null } = {}) {
  const keep = rosterFlexibility(capacity);
  if (keep.adds === null) return { keep, activate: flex(null, null, null), delta: null };
  const assignments = Array.isArray(capacity?.assignments) ? capacity.assignments : [];
  const find = (id) => assignments.find((row) => idOf(row?.player_id) === idOf(id)) ?? null;
  const drop = idOf(dropId) === null ? null : find(dropId);
  const activated = find(activateId);
  const R = idOf(dropId) === null ? keep.R - 1 : keep.R;
  const I = keep.I + 1;
  const activatedMovable = activated !== null && activated.status_state === "available"
    && Array.isArray(activated.eligible_injury_slots) && activated.eligible_injury_slots.length > 0;
  const M = keep.M - (drop && movable(drop) ? 1 : 0) + (activatedMovable ? 1 : 0);
  if (R < 0) return { keep, activate: flex(null, I, M), delta: null };
  const activate = flex(R, I, M);
  return { keep, activate, delta: activate.adds - keep.adds };
}
