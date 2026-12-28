// V2.2.1 — IL transaction rules (per-transaction-type eligibility, fail-closed consumption) and frontend
// performance helpers. Synthetic fixtures only; every state comes from the backend contract shape.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as tx from "./transactionEligibility.js";
import * as load from "./loadControl.js";
import * as view from "./matchupView.js";

const page = readFileSync(new URL("./DailyMatchupCommandCenter.tsx", import.meta.url), "utf8");
const waiver = readFileSync(new URL("./WaiverCenter.tsx", import.meta.url), "utf8");

const CHECKS = ["Transaction timing (roster locks and the Yahoo transaction deadline) is not verified.", "Game-time locks are not verified.",
  "Waiver-claim processing (claim order and clearing date) is not verified."];
const entry = (type, state, capacity, basis = "NONE") => ({ transaction_type: type, state, capacity, basis, label: `${type}: ${state}`,
  reasons: [`Synthetic ${type} reason.`], unverified_checks: CHECKS });
const OWNER_TEXT = "Owner-observed (not provider-verified): with an open regular roster spot, an ADD was accepted while a player stayed in IL after losing IL eligibility. This app has not verified the rule, and Yahoo may apply it differently.";
const LUKA = { player_id: 10140, player_name: "Synthetic Holdover", roster_slot: "IL", yahoo_status: "D", eligible_positions: ["PG"], il_state: "POSSIBLE_IL_HOLDOVER" };
const clearElig = () => ({ state: "CLEAR", label: "CLEAR", headline: "", reasons: [], il_holdovers: [],
  by_transaction_type: [entry("ADD_ONLY", "CLEAR", "NOT_AVAILABLE", "PERSISTED_EVIDENCE"), entry("ADD_DROP", "CLEAR", "REQUIRES_DROP", "PERSISTED_EVIDENCE"),
    entry("MOVE_TO_IL_THEN_ADD", "CLEAR", "NOT_AVAILABLE", "PERSISTED_EVIDENCE")],
  owner_observed_rule: null, weekly_adds_remaining: 3, weekly_add_limit: 4, weekly_adds_state: "available" });
const ownerElig = () => ({ state: "YAHOO_CHECK_REQUIRED", label: "YAHOO CHECK REQUIRED", headline: "Model-supported comparison.", reasons: ["Synthetic holdover reason."],
  il_holdovers: [LUKA],
  by_transaction_type: [entry("ADD_ONLY", "OWNER_OBSERVED_RULE", "SUPPORTED", "OWNER_OBSERVED_RULE"), entry("ADD_DROP", "ADDITIONAL_CHECK_REQUIRED", "REQUIRES_DROP"),
    entry("MOVE_TO_IL_THEN_ADD", "ADDITIONAL_CHECK_REQUIRED", "NOT_AVAILABLE")],
  owner_observed_rule: OWNER_TEXT, weekly_adds_remaining: 3, weekly_add_limit: 4, weekly_adds_state: "available" });
const fullElig = () => ({ ...ownerElig(), owner_observed_rule: null,
  by_transaction_type: [entry("ADD_ONLY", "ADDITIONAL_CHECK_REQUIRED", "NOT_AVAILABLE"), entry("ADD_DROP", "ADDITIONAL_CHECK_REQUIRED", "REQUIRES_DROP"),
    entry("MOVE_TO_IL_THEN_ADD", "ADDITIONAL_CHECK_REQUIRED", "NOT_AVAILABLE")] });
const legacyClear = () => ({ state: "CLEAR", label: "CLEAR", headline: "", reasons: [], il_holdovers: [] });

test("IL-15 (N1): an absent eligibility, absent by_transaction_type, unknown state or unknown type is never actionable", () => {
  for (const type of tx.TRANSACTION_TYPES) {
    for (const eligibility of [null, undefined, {}, legacyClear(), { ...clearElig(), state: "MAYBE" },
      { ...clearElig(), by_transaction_type: clearElig().by_transaction_type.map((row) => ({ ...row, state: "SOMETHING_NEW" })) },
      { ...clearElig(), by_transaction_type: "CLEAR" }, { ...clearElig(), by_transaction_type: [] }]) {
      const status = tx.typeStatus(eligibility, type);
      assert.equal(status.actionable, false, `${type} with ${JSON.stringify(eligibility)?.slice(0, 60)}`);
      assert.notEqual(status.state, "CLEAR");
    }
  }
  assert.equal(tx.transactionClear(legacyClear()), false, "top-level CLEAR without per-type entries fails closed");
  assert.equal(tx.transactionClear(clearElig()), true, "positive control");
  assert.equal(tx.typeActionable(clearElig(), "UNKNOWN_TYPE"), true, "unknown row type falls back to the (fully CLEAR) top level");
  assert.equal(tx.typeActionable(ownerElig(), "UNKNOWN_TYPE"), false, "unknown row type under a non-CLEAR top level fails closed");
  assert.equal(tx.typeActionable(legacyClear(), null), false);
});

test("IL-16: contradictory per-type entries fail closed (top BLOCKED, CLEAR under a holdover, owner rule on another type or without its text)", () => {
  const blocked = { ...clearElig(), state: "BLOCKED" };
  for (const type of tx.TRANSACTION_TYPES) assert.equal(tx.typeActionable(blocked, type), false, `${type} under top BLOCKED`);
  const clearUnderCheck = { ...ownerElig(), by_transaction_type: [entry("ADD_ONLY", "CLEAR", "SUPPORTED"), entry("ADD_DROP", "CLEAR", "REQUIRES_DROP"),
    entry("MOVE_TO_IL_THEN_ADD", "CLEAR", "REQUIRES_IL_MOVE")] };
  for (const type of tx.TRANSACTION_TYPES) assert.equal(tx.typeActionable(clearUnderCheck, type), false, `${type} CLEAR under YAHOO_CHECK_REQUIRED`);
  const ownerOnDrop = { ...ownerElig(), by_transaction_type: [entry("ADD_ONLY", "ADDITIONAL_CHECK_REQUIRED", "NOT_AVAILABLE"),
    entry("ADD_DROP", "OWNER_OBSERVED_RULE", "REQUIRES_DROP", "OWNER_OBSERVED_RULE"), entry("MOVE_TO_IL_THEN_ADD", "OWNER_OBSERVED_RULE", "REQUIRES_IL_MOVE", "OWNER_OBSERVED_RULE")] };
  assert.equal(tx.typeActionable(ownerOnDrop, "ADD_DROP"), false, "the owner rule never applies to ADD + DROP");
  assert.equal(tx.typeActionable(ownerOnDrop, "MOVE_TO_IL_THEN_ADD"), false, "the owner rule never applies to MOVE TO IL THEN ADD");
  assert.equal(tx.typeActionable({ ...ownerElig(), owner_observed_rule: null }, "ADD_ONLY"), false, "owner state without its rule text fails closed");
  const noCapacity = ownerElig();
  noCapacity.by_transaction_type[0] = { ...noCapacity.by_transaction_type[0], capacity: "NOT_AVAILABLE" };
  assert.equal(tx.typeActionable(noCapacity, "ADD_ONLY"), false, "owner state without SUPPORTED capacity fails closed");
  const owner = tx.typeStatus(ownerElig(), "ADD_ONLY");
  assert.equal(owner.actionable, true);
  assert.equal(owner.owner, true);
  assert.equal(owner.state, "OWNER_OBSERVED_RULE");
  assert.equal(tx.typeActionable(ownerElig(), "ADD_DROP"), false);
  assert.equal(tx.transactionClear(ownerElig()), false, "the top level is never CLEAR under the owner rule");
});

test("IL-17 (N1, every surface): each surface helper fails closed on a payload without per-type eligibility", () => {
  // Matchup page: the shared eligibility view, the opportunity table, the compare table and the roster table.
  const legacy = view.eligibilityView({ transaction_eligibility: legacyClear() });
  assert.equal(legacy.clear, false);
  assert.ok(view.eligibilityBanner(legacy), "the banner shows for a legacy CLEAR");
  const capacity = { state: "available", transaction_shape: "ADD_DROP", blockers: [], assignments: [], transaction_eligibility: legacyClear() };
  const move = { add_player: { player_id: 201, player_name: "Add" }, drop_player: { player_id: 501, player_name: "Drop" }, decision: "STREAM",
    comparison: { explanation: { primary_reason: "r" } }, reasons: [], limitations: [] };
  const transactions = { mode: "this_week", decision: "STREAM", decision_reasons: [], roster_capacity: capacity, transaction_eligibility: legacyClear(),
    top_supported_transactions: [move], watch_transactions: [], evaluated_pair_count: 1 };
  const scenarios = { [view.scenarioKeyFor(201, 501, "this_week")]: { data: { totals: { state: "COMPLETE", usable_starts_delta: 1 },
    historical_rate_estimate: { state: "AVAILABLE", delta: 3, reasons: [] } } } };
  const acquisition = { actionable: true, blockReason: null };
  const legacyRows = view.opportunityRows({ windowId: "this_week", transactions, scenarios, acquisition });
  assert.equal(legacyRows.filter((row) => row.category === "A").length, 0, "opportunity table: no A row");
  const clearCapacity = { ...capacity, transaction_eligibility: clearElig() };
  const clearRows = view.opportunityRows({ windowId: "this_week", scenarios, acquisition,
    transactions: { ...transactions, roster_capacity: clearCapacity, transaction_eligibility: clearElig() } });
  assert.equal(clearRows.filter((row) => row.category === "A").length, 1, "positive control: CLEAR with per-type entries keeps A");
  const ownerRows = view.opportunityRows({ windowId: "this_week", scenarios, acquisition,
    transactions: { ...transactions, roster_capacity: { ...capacity, transaction_eligibility: ownerElig() }, transaction_eligibility: ownerElig() } });
  assert.equal(ownerRows.filter((row) => row.category === "A").length, 0, "an ADD + DROP pair is never actionable under the ADD ONLY owner rule");
  const gate = view.capacityGate(clearCapacity);
  for (const eligibility of [undefined, null, legacyClear(), ownerElig()]) {
    const blocked = view.compareRowBlocker({ action: "STREAM", gate, eligibility });
    assert.ok(blocked, `compare table: ${JSON.stringify(eligibility)?.slice(0, 40)}`);
    assert.match(blocked.status, /HYPOTHETICAL|YAHOO CHECK/);
  }
  assert.equal(view.compareRowBlocker({ action: "STREAM", gate, eligibility: clearElig() }), null, "positive control");
  const rows = view.rosterRows({ lineup: { fantasy_date: "2026-12-26", recommended_starters: [{ player_id: "501", player_name: "Drop", slot: "PG", games: [] }],
    recommended_bench: [] }, plan: null, dates: ["2026-12-26"], rosterPlayers: null, protections: {}, moves: [move], transactions, eligibility: null });
  assert.match(rows[0].action, /HYPOTHETICAL/, "roster table: an absent eligibility marks the move hypothetical");
  // Waiver Center: one shared display rule for every verdict badge.
  for (const eligibility of [undefined, null, legacyClear(), fullElig()]) {
    assert.equal(tx.displayVerdict("SUPPORTED_ADD", null, eligibility).code, "HYPOTHETICAL_YAHOO_CHECK");
  }
  assert.equal(tx.displayVerdict("SUPPORTED_ADD", null, clearElig()).code, "SUPPORTED_ADD");
  assert.equal(tx.displayVerdict("SUPPORTED_ADD", "OWNER_OBSERVED_RULE", ownerElig()).code, "OWNER_OBSERVED_RULE");
  assert.doesNotMatch(tx.displayVerdict("SUPPORTED_ADD", "OWNER_OBSERVED_RULE", ownerElig()).text, /^SUPPORTED ADD$/);
  assert.equal(tx.displayVerdict("SUPPORTED_ADD", "OWNER_OBSERVED_RULE", fullElig()).code, "HYPOTHETICAL_YAHOO_CHECK", "a stale owner basis fails closed");
  assert.equal(tx.displayVerdict("WATCH_ONLY", null, null).code, "WATCH_ONLY", "non-supported verdicts are never upgraded");
  // Every VerdictBadge in the Waiver Center goes through the shared rule (context-scoped, fail-closed default).
  assert.match(waiver, /displayVerdict\(/);
  assert.match(waiver, /createContext/);
  assert.doesNotMatch(waiver, /export function eligibilityClear[^}]*state === "CLEAR";\s*}/, "eligibilityClear delegates to the per-type rule");
});

test("IL-18: the per-type transaction-status strip and the single IL notice (owner rule only when applied)", () => {
  const strip = tx.transactionStatusStrip(ownerElig());
  assert.deepEqual(strip.entries.map((row) => row.label), ["ADD ONLY", "ADD + DROP", "MOVE TO IL THEN ADD"]);
  assert.deepEqual(strip.entries.map((row) => row.state), ["OWNER_OBSERVED_RULE", "ADDITIONAL_CHECK_REQUIRED", "ADDITIONAL_CHECK_REQUIRED"]);
  assert.deepEqual(strip.entries.map((row) => row.capacity), ["SUPPORTED", "REQUIRES_DROP", "NOT_AVAILABLE"]);
  assert.match(strip.weeklyAdds, /3 of 4 weekly adds remaining/);
  assert.match(tx.transactionStatusStrip({ ...ownerElig(), weekly_adds_remaining: null, weekly_adds_state: "missing" }).weeklyAdds, /NOT VERIFIED/);
  assert.deepEqual(tx.transactionStatusStrip(null).entries.map((row) => row.state), ["NOT_REPORTED", "NOT_REPORTED", "NOT_REPORTED"]);
  const notice = tx.ilNotice(ownerElig());
  assert.equal(notice.ownerRule, OWNER_TEXT);
  assert.match(notice.summary, /Possible IL holdover: Synthetic Holdover/);
  assert.doesNotMatch(notice.summary, /may block adds|allowed|legal|Yahoo permits|safe until|will play/i);
  assert.equal(tx.ilNotice(fullElig()).ownerRule, null, "no owner text when the rule is not applied");
  assert.equal(tx.ilNotice(clearElig()), null, "no notice when fully CLEAR");
  const banner = view.eligibilityBanner(view.eligibilityView({ transaction_eligibility: ownerElig() }));
  assert.equal(banner.owner_rule, OWNER_TEXT);
  assert.doesNotMatch(`${banner.summary} ${banner.next_check}`, /may block adds|allowed|legal|Yahoo permits|safe until|will play/i);
  // Short row chips, not repeated long blockers.
  assert.ok(tx.rowChip(ownerElig(), "ADD_ONLY").length <= 40);
  assert.match(tx.rowChip(ownerElig(), "ADD_ONLY"), /OWNER RULE/);
  assert.match(tx.rowChip(ownerElig(), "ADD_DROP"), /YAHOO CHECK/);
  assert.match(tx.rowChip(null, "ADD_DROP"), /NOT REPORTED/);
  // Both pages render the strip and the notice from the shared module.
  for (const source of [page, waiver]) {
    assert.match(source, /transactionStatusStrip\(/);
    assert.match(source, /owner_?[rR]ule/);
  }
});

test("IL-19 (N3): the per-drop best replacement heading is comparison wording, never execution wording", () => {
  assert.doesNotMatch(waiver, /BEST VALID REPLACEMENT/);
  assert.match(waiver, /BEST MODEL-SUPPORTED REPLACEMENT \(comparison\)/);
});

test("IL-20: activation drop choices never pre-select, exclude PROTECTED / IL / activated, and list OPEN TO DROP first", () => {
  const roster = [{ player_id: 1, player_name: "Undecided A" }, { player_id: 2, player_name: "Protected B" }, { player_id: 3, player_name: "Open C" },
    { player_id: 4, player_name: "IL D" }, { player_id: 5, player_name: "Activated E" }, { player_id: 6, player_name: "Open F" }, { player_id: 1, player_name: "Undecided A" }];
  const protections = { 2: "PROTECTED", 3: "OPEN_TO_DROP", 6: "OPEN_TO_DROP" };
  for (const requiresDrop of [true, false, null]) {
    const choices = view.activationDropChoices({ roster, activateId: 5, injuryIds: [4, 5], protections, requiresDrop });
    assert.equal(choices.defaultId, null, `never pre-selected (requiresDrop ${requiresDrop})`);
    assert.deepEqual(choices.options.map((row) => row.player_name), ["Open C", "Open F", "Undecided A"]);
  }
  assert.equal(view.activationScenarioReady({ activateId: "5", drop: "", requiresDrop: true }), false, "not run until a drop is picked");
  assert.equal(view.activationScenarioReady({ activateId: "5", drop: "3", requiresDrop: true }), true);
  assert.equal(view.activationScenarioReady({ activateId: "5", drop: "", requiresDrop: false }), true, "no drop needed with an open spot");
  assert.equal(view.activationScenarioReady({ activateId: "5", drop: "3", requiresDrop: false }), false, "a drop is never sent when none is allowed");
  assert.equal(view.activationScenarioReady({ activateId: "5", drop: "3", requiresDrop: null }), false, "unknown capacity never runs");
  assert.doesNotMatch(page, /activationChoices\.defaultId/, "the page never reads a default drop");
});

test("IL-20b (MINOR-7, D-05): canonical activation keys dedupe identical requests; activation errors are typed", () => {
  assert.equal(view.activationRequestKey([{ activate: 5, drop: 3 }, { activate: "5", drop: "3" }]), view.activationRequestKey([{ activate: 5, drop: 3 }]));
  assert.equal(view.activationRequestKey([{ activate: 5, drop: 3 }, { activate: 6, drop: null }]), view.activationRequestKey([{ activate: 6, drop: null }, { activate: 5, drop: 3 }]));
  assert.notEqual(view.activationRequestKey([{ activate: 5, drop: 3 }]), view.activationRequestKey([{ activate: 5, drop: 4 }]));
  const typed = view.activationErrorView({ status_code: 422, detail: "Every non-injury roster spot is full; activating this player requires a drop", code: "DROP_REQUIRED" });
  assert.equal(typed.code, "DROP_REQUIRED");
  assert.match(typed.title, /DROP REQUIRED/);
  assert.equal(typed.retryable, false);
  assert.equal(view.activationErrorView({ status_code: 422, detail: "x" }).code, "VALIDATION_ERROR", "an untyped error is a validation error");
  assert.equal(view.activationErrorView({ status_code: 422, detail: "x", code: "SOMETHING_NEW" }).code, "VALIDATION_ERROR");
  assert.match(page, /activationErrorView\(/);
});

test("IL-21: roster flexibility = R + min(I, M) per keep / activate scenario, from capacity (unknown, never guessed)", () => {
  const assignment = (id, kind, injury, state = "available") => ({ player_id: id, slot_kind: kind, eligible_injury_slots: injury, status_state: state });
  const capacity = { open_roster_spots: 0, open_injury_slots: 0, il_movable_regular_players: 1,
    assignments: [assignment(1, "starting", ["IL"]), assignment(2, "bench", []), assignment(3, "bench", ["IL"], "stale"), assignment(10, "injury", [])] };
  const keep = tx.rosterFlexibility(capacity);
  assert.deepEqual([keep.R, keep.I, keep.M, keep.adds], [0, 0, 1, 0]);
  const withDrop = tx.activationFlexibility(capacity, { activateId: 10, dropId: 2 });
  assert.deepEqual([withDrop.activate.R, withDrop.activate.I, withDrop.activate.M, withDrop.activate.adds], [0, 1, 1, 1]);
  assert.equal(withDrop.delta, 1);
  const dropMovable = tx.activationFlexibility(capacity, { activateId: 10, dropId: 1 });
  assert.deepEqual([dropMovable.activate.M, dropMovable.activate.adds], [0, 0], "dropping the only IL-movable player removes M");
  const open = tx.activationFlexibility({ ...capacity, open_roster_spots: 2 }, { activateId: 10, dropId: null });
  assert.deepEqual([open.keep.adds, open.activate.R, open.activate.I, open.activate.adds, open.delta], [2, 1, 1, 2, 0]);
  const unknown = tx.rosterFlexibility({ open_roster_spots: null, open_injury_slots: 0, assignments: [] });
  assert.equal(unknown.adds, null);
  assert.match(unknown.text, /unknown/i);
  const fromCount = tx.rosterFlexibility({ open_roster_spots: 1, open_injury_slots: 1, il_movable_regular_players: 2 });
  assert.equal(fromCount.adds, 2, "falls back to the backend count without assignments");
  assert.match(page, /activationFlexibility\(/);
});

test("PERF-06: a stale (older) response never overwrites the newer selected horizon", async () => {
  const guard = load.createLatestGuard();
  let shown = null;
  const fetchFor = (mode, delay) => new Promise((resolve) => setTimeout(() => resolve(`data:${mode}`), delay));
  const run = async (mode, delay) => {
    const token = guard.begin(mode);
    const data = await fetchFor(mode, delay);
    if (guard.isCurrent(token)) shown = data;
  };
  await Promise.all([run("this_week", 30), run("next_7_days", 5)]);
  assert.equal(shown, "data:next_7_days", "the slower, older this_week response is discarded");
  const first = guard.begin("a");
  const second = guard.begin("b");
  assert.equal(guard.isCurrent(first), false);
  assert.equal(guard.isCurrent(second), true);
  assert.match(page, /txGuard = useLazyRef\(createLatestGuard\)/);
  assert.match(page, /boardGuard = useLazyRef\(createLatestGuard\)/);
  assert.match(page, /AbortController/);
});

test("PERF-08: client caches are bounded (LRU)", () => {
  const cache = load.boundedCache(3);
  for (const key of ["a", "b", "c"]) cache.set(key, key);
  cache.get("a");
  cache.set("d", "d");
  assert.equal(cache.size, 3);
  assert.equal(cache.has("b"), false, "the least recently used entry is evicted");
  assert.equal(cache.has("a"), true);
  assert.deepEqual(Object.keys(cache.snapshot()).sort(), ["a", "c", "d"]);
  cache.delete("a");
  assert.equal(cache.size, 2);
  assert.throws(() => load.boundedCache(0));
  for (const name of ["txCache", "boardCache", "replacementCache", "scenarioCache", "activationCache"]) {
    // Fix round 1: lazily initialised (useLazyRef) so the factory runs once.
    assert.match(page, new RegExp(`${name} = useLazyRef\\(\\(\\) => boundedCache(<[^>\\n]*>)?\\(`), `${name} is bounded`);
  }
});

test("PERF-07: horizon switches are debounced (~250 ms): rapid switches fire once with the last value", () => {
  const timers = [];
  const fakeSet = (fn, ms) => { timers.push({ fn, ms, live: true }); return timers.length - 1; };
  const fakeClear = (id) => { if (timers[id]) timers[id].live = false; };
  const fired = [];
  const debounced = load.createDebouncer((value) => fired.push(value), 250, fakeSet, fakeClear);
  debounced("today");
  debounced("tomorrow");
  debounced("next_7_days");
  for (const timer of timers) if (timer.live) timer.fn();
  assert.deepEqual(fired, ["next_7_days"]);
  assert.equal(timers[0].ms, 250);
  assert.equal(load.HORIZON_DEBOUNCE_MS, 250);
  assert.match(page, /HORIZON_DEBOUNCE_MS/);
});

test("PERF-01/PERF-05: no sequential waterfall; waiver reads start without the plan; comparison renders progressively; ADVANCED DETAILS lazy", () => {
  assert.doesNotMatch(page, /lineupSettled/, "the plan read does not wait for the daily lineup");
  assert.doesNotMatch(page, /planSettled/, "waiver reads do not wait for the plan");
  assert.match(page, /const rows = useMemo\(\(\) => txSettled/, "rows render as soon as the transactions read settles");
  assert.match(page, /advancedOpen &&/, "collapsed ADVANCED DETAILS content is not rendered until opened");
  assert.match(page, /onToggle=/);
});

test("D-06: ONE primary roster table — the saved-vs-recommended duplicate is removed from ADVANCED DETAILS", () => {
  assert.doesNotMatch(page, /Saved Yahoo slot vs recommended slot/);
  assert.doesNotMatch(page, /compared with the recommended slot for/);
});
