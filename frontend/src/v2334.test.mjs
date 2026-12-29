// V2.3.3.4 — Roster integrity and lineup-impact gating (V2334-D1 + owner roster-changed flag). SYNTHETIC fixtures that
// mirror the live NEXT 7 DAYS preview payload shape (2026-12-29); expected strings are written out by hand.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as view from "./matchupView.js";
import { MOVE_STATUS, acquisitionCard, dataConfidence, moveCardView, moveStatus } from "./matchupDashboard.js";
import { moveEvidenceLabels, rosterNoteText, savedRosterState } from "./matchupReliability.js";

const page = readFileSync(new URL("./DailyMatchupCommandCenter.tsx", import.meta.url), "utf8");
const styles = readFileSync(new URL("./styles.css", import.meta.url), "utf8");

// ---- fixtures ---------------------------------------------------------------------------------------------------
const WINDOW = "next_7_days";
const START = "2026-12-29";
const DATES = ["2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03", "2027-01-04"];
const clearEligibility = () => ({ state: "CLEAR", label: "CLEAR", headline: "Synthetic: no IL holdover.", reasons: [], il_holdovers: [],
  by_transaction_type: ["ADD_ONLY", "ADD_DROP", "MOVE_TO_IL_THEN_ADD"].map((transaction_type) => ({ transaction_type,
    capacity: transaction_type === "ADD_ONLY" ? "SUPPORTED" : "REQUIRES_DROP", state: "CLEAR", basis: "PERSISTED_EVIDENCE", label: "CLEAR",
    reasons: [], unverified_checks: [] })) });
const capacity = () => ({ state: "available", transaction_shape: "ADD_DROP", assignment_as_of: START, blockers: [], assignments: [],
  transaction_eligibility: clearEligibility() });
const swap = (add, addName, decision = "STREAM") => ({
  add_player: { player_id: add, player_name: addName }, drop_player: { player_id: 701, player_name: "Synthetic Cameron Drop" },
  decision, model_decision: decision,
  comparison: { net_improvement: 0.3, explanation: { primary_reason: `Synthetic reason ${addName}.` } }, reasons: [], limitations: [],
});
const ADDS = [[601, "Synthetic Porter"], [602, "Synthetic Claxton"], [603, "Synthetic Goodwin"], [604, "Synthetic Missi"], [605, "Synthetic McConnell"]];
const liveTransactions = (over = {}) => ({
  mode: WINDOW, decision: "STREAM", model_decision: "STREAM", decision_reasons: [], roster_capacity: capacity(),
  transaction_eligibility: clearEligibility(), top_supported_transactions: ADDS.map(([id, name]) => swap(id, name)),
  watch_transactions: [], evaluated_pair_count: 40,
  data_quality: { roster: { state: "available", as_of: "2026-12-29T06:00:00Z", source: "Yahoo roster" } }, ...over,
});
const okAcquisition = { actionable: true, blockReason: null };
const days = (deltaDate = null) => DATES.map((date) => ({ date, baseline_usable_starts: 5, scenario_usable_starts: date === deltaDate ? 6 : 5 }));

/** The live payload: totals INCOMPLETE (today's schedule coverage STALE), estimate NOT_ESTIMABLE. */
const incompleteScenario = (startsDelta = 1) => ({
  window: WINDOW, window_start: START, window_end: DATES[6], days: days(startsDelta ? "2026-12-31" : null),
  totals: { state: "INCOMPLETE", baseline_usable_starts: 34, scenario_usable_starts: 34 + startsDelta, usable_starts_delta: startsDelta,
    scheduled_games_delta: startsDelta, add_usable_starts: 3, drop_usable_starts: 2, incomplete_dates: ["2026-12-29"],
    reasons: ["Synthetic: 2026-12-29 schedule coverage STALE."] },
  historical_rate_estimate: { state: "NOT_ESTIMABLE", delta: null, label: "HISTORICAL-RATE SCENARIO ESTIMATE",
    reasons: ["Synthetic: lineup totals are INCOMPLETE, so no estimate is made."] },
});
const completeScenario = ({ startsDelta = 1, estimate = 6.5, estimateState = "AVAILABLE" } = {}) => ({
  window: WINDOW, window_start: START, window_end: DATES[6], days: days(),
  totals: { state: "COMPLETE", baseline_usable_starts: 34, scenario_usable_starts: 34 + startsDelta, usable_starts_delta: startsDelta,
    scheduled_games_delta: startsDelta, add_usable_starts: 3, drop_usable_starts: 2, incomplete_dates: [], reasons: [] },
  historical_rate_estimate: { state: estimateState, delta: estimateState === "AVAILABLE" ? estimate : null, label: "HISTORICAL-RATE SCENARIO ESTIMATE",
    reasons: estimateState === "AVAILABLE" ? [] : ["Synthetic: a dropped player's blended value is unknown."] },
});
const scenarioMap = (byAdd) => Object.fromEntries(ADDS.map(([id]) => [view.scenarioKeyFor(id, 701, WINDOW, START),
  { data: typeof byAdd === "function" ? byAdd(id) : byAdd }]));
const rowsFor = (scenarios, over = {}) => view.opportunityRows({ windowId: WINDOW, transactions: liveTransactions(), board: null, replacements: [],
  scenarios, protections: {}, acquisition: okAcquisition, scenarioDate: START, ...over });
const top = (rows) => rows.filter((row) => row.source === "top");

function memoryStorage(initial = {}) {
  const data = new Map(Object.entries(initial));
  return { getItem: (key) => (data.has(key) ? data.get(key) : null), setItem: (key, value) => data.set(key, String(value)),
    removeItem: (key) => data.delete(key), data };
}
const TEAM = "466.l.1.t.4";
const FLAG_KEY = `fbgm.weeklyMaximizer.rosterChanged.v1:${TEAM}`;

// ---- 1. lineup-impact gating ------------------------------------------------------------------------------------
test("V2334-D1: the live INCOMPLETE scenario makes every supported pair U (model supported, lineup impact unverified), never A", () => {
  const rows = rowsFor(scenarioMap((id) => incompleteScenario(id === 603 || id === 604 ? 1 : 0)));
  assert.equal(rows.filter((row) => row.category === "A").length, 0, "no A row from an INCOMPLETE scenario");
  assert.deepEqual(top(rows).map((row) => row.category), ["U", "U", "U", "U", "U"]);
  assert.deepEqual(top(rows).map((row) => row.rank), ["U1", "U2", "U3", "U4", "U5"]);
  const row = top(rows)[0];
  assert.equal(row.status, "MODEL SUPPORTED — LINEUP IMPACT UNVERIFIED (backend STREAM)");
  assert.match(row.blocker, /Tue, Dec 29, 2026/);
  assert.equal(row.unblock, "A complete lineup scenario for every date in this window (for example after the schedule import covers Tue, Dec 29, 2026).");
  assert.doesNotMatch(row.status, /^ACTIONABLE/);
});

test("V2334: COMPLETE + positive estimate stays A; COMPLETE with a zero start delta but a positive estimate is A", () => {
  const rows = rowsFor(scenarioMap(completeScenario()));
  assert.deepEqual(top(rows).map((row) => row.category), ["A", "A", "A", "A", "A"]);
  assert.match(top(rows)[0].status, /^ACTIONABLE — STREAM/);
  const zero = rowsFor(scenarioMap(completeScenario({ startsDelta: 0, estimate: 2.1 })));
  assert.ok(top(zero).every((row) => row.category === "A"), "no start gain but FP-verified positive");
});

test("V2334: COMPLETE + non-positive estimate stays C LINEUP SCENARIO CONFLICT (unchanged)", () => {
  for (const estimate of [-3, 0]) {
    const rows = rowsFor(scenarioMap(completeScenario({ estimate })));
    assert.ok(top(rows).every((row) => row.category === "C" && row.status === "BLOCKED: LINEUP SCENARIO CONFLICT"), `estimate ${estimate}`);
  }
});

test("V2334: COMPLETE but estimate NOT_ESTIMABLE is U and its blocker names the estimate reasons", () => {
  const rows = rowsFor(scenarioMap(completeScenario({ estimateState: "NOT_ESTIMABLE" })));
  assert.ok(top(rows).every((row) => row.category === "U"));
  assert.match(top(rows)[0].blocker, /a dropped player's blended value is unknown/);
  assert.match(top(rows)[0].unblock, /^A complete lineup scenario for every date in this window/);
});

test("V2334: earlier gates keep their order — protected drop C, failed read C, pending B; planning mode unchanged", () => {
  const prot = rowsFor(scenarioMap(incompleteScenario()), { protections: { 701: "PROTECTED" } });
  assert.ok(top(prot).every((row) => row.category === "C" && row.status === "BLOCKED: PROTECTED DROP"));
  const failed = rowsFor(Object.fromEntries(ADDS.map(([id]) => [view.scenarioKeyFor(id, 701, WINDOW, START), { error: "BUSY (HTTP 503)." }])));
  assert.ok(top(failed).every((row) => row.category === "C" && row.status === "BLOCKED: LINEUP CHECK FAILED"));
  const pending = rowsFor({});
  assert.ok(top(pending).every((row) => row.category === "B" && /LINEUP CHECK NOT VERIFIED/.test(row.status)));
  const planned = rowsFor({}, { planning: true });
  assert.deepEqual(top(planned).map((row) => row.category), ["A", "A", "A", "A", "A"], "planning only selects which pairs to read");
  const plannedRoster = rowsFor({}, { planning: true, rosterChanged: false });
  assert.deepEqual(plannedRoster.map((row) => row.scenarioKey), planned.map((row) => row.scenarioKey));
});

test("V2334: category order is A, U, H, B, C", () => {
  const scenarios = { ...scenarioMap(incompleteScenario()), [view.scenarioKeyFor(601, 701, WINDOW, START)]: { data: completeScenario() } };
  const rows = view.opportunityRows({ windowId: WINDOW, transactions: liveTransactions({ watch_transactions: [swap(611, "Synthetic Watcher", "WATCH")] }),
    scenarios, protections: {}, acquisition: okAcquisition, scenarioDate: START });
  assert.match(rows.map((row) => row.category).join(""), /^A+U+B+$/);
  assert.equal(rows[0].rank, "A1");
  assert.equal(rows[1].rank, "U1");
});

// ---- 2. move card ------------------------------------------------------------------------------------------------
test("V2334: a U card is MODEL_ONLY, never Supported; known-dates text names the incomplete dates and is not verified", () => {
  assert.deepEqual(MOVE_STATUS.MODEL_ONLY, { code: "MODEL_ONLY", label: "Model Supported — Lineup Impact Unverified", tone: "unverified" });
  const scenario = incompleteScenario(1);
  const row = top(rowsFor(scenarioMap(scenario)))[2];
  const gate = view.cardActionability({ row, baseGate: okAcquisition, daily: false });
  assert.equal(gate.actionable, false);
  assert.equal(moveStatus({ row, gate }).code, "MODEL_ONLY");
  const card = moveCardView({ move: row.move, row, scenario, gate });
  assert.equal(card.status.code, "MODEL_ONLY");
  assert.notEqual(card.status.label, "Supported");
  assert.equal(card.actionable, false);
  assert.equal(card.primary.verified, false);
  assert.equal(card.primary.partial, true);
  assert.equal(card.primary.text, "KNOWN DATES ONLY: +1 usable start(s) (34 → 35) on 6 of 7 dates — Tue, Dec 29, 2026 unverified");
  assert.doesNotMatch(card.primary.text, /VERIFIED|(?<!un)verified/);
  assert.equal(card.secondary.available, false);
  assert.equal(card.secondary.text, "WEEKLY FP IMPACT NOT ESTIMABLE");
  assert.doesNotMatch(card.secondary.text, /\d/);
  assert.equal(card.nextStep, "Conditional analysis only: confirm availability, timing and your current roster in Yahoo; the weekly lineup impact is not verified.");
  assert.doesNotMatch(card.nextStep, /make the move yourself/);
  // Without per-date detail the "of" part is omitted.
  const noDays = { ...scenario, days: undefined };
  assert.equal(moveCardView({ move: row.move, row, scenario: noDays, gate }).primary.text,
    "KNOWN DATES ONLY: +1 usable start(s) (34 → 35) — Tue, Dec 29, 2026 unverified");
});

test("V2334: evidence labels separate MODEL / LINEUP IMPACT / WEEKLY FP IMPACT / YAHOO and never show a numeric FP when not estimable", () => {
  const scenario = incompleteScenario(1);
  const row = top(rowsFor(scenarioMap(scenario)))[0];
  const gate = view.cardActionability({ row, baseGate: okAcquisition, daily: false });
  const card = moveCardView({ move: row.move, row, scenario, gate });
  const labels = moveEvidenceLabels({ move: row.move, statusCode: card.status.code, primary: card.primary, secondary: card.secondary, row, gate });
  assert.equal(labels.model, "MODEL SUPPORTED — backend model verdict STREAM");
  assert.match(labels.lineup, /^LINEUP IMPACT UNVERIFIED — KNOWN DATES ONLY: \+1 usable start\(s\)/);
  assert.equal(labels.points, "WEEKLY FP IMPACT NOT ESTIMABLE");
  assert.equal(labels.yahoo, "YAHOO CONFIRMATION REQUIRED — player availability, waiver/free-agent state, transaction timing and your current Yahoo roster");
  assert.ok(labels.blocker.length > 0);
  // A verified A card.
  const okScenario = completeScenario();
  const aRow = top(rowsFor(scenarioMap(okScenario)))[0];
  const aGate = view.cardActionability({ row: aRow, baseGate: okAcquisition, daily: false });
  const aCard = moveCardView({ move: aRow.move, row: aRow, scenario: okScenario, gate: aGate });
  assert.equal(aCard.status.code, "SUPPORTED");
  const aLabels = moveEvidenceLabels({ move: aRow.move, statusCode: aCard.status.code, primary: aCard.primary, secondary: aCard.secondary, row: aRow, gate: aGate });
  assert.match(aLabels.lineup, /^LINEUP IMPACT VERIFIED — \+1 usable start\(s\) \(34 → 35\)/);
  assert.match(aLabels.points, /^WEEKLY FP IMPACT: ESTIMATED \+6\.5 YAHOO FP OVER NEXT 7 DAYS/);
  // COMPLETE but not estimable: still unverified lineup impact.
  const ne = completeScenario({ estimateState: "NOT_ESTIMABLE" });
  const neRow = top(rowsFor(scenarioMap(ne)))[0];
  const neGate = view.cardActionability({ row: neRow, baseGate: okAcquisition, daily: false });
  const neCard = moveCardView({ move: neRow.move, row: neRow, scenario: ne, gate: neGate });
  const neLabels = moveEvidenceLabels({ move: neRow.move, statusCode: neCard.status.code, primary: neCard.primary, secondary: neCard.secondary, row: neRow, gate: neGate });
  assert.match(neLabels.lineup, /^LINEUP IMPACT UNVERIFIED/);
  assert.equal(neLabels.points, "WEEKLY FP IMPACT NOT ESTIMABLE");
});

test("V2334: the page renders the WEEKLY FP IMPACT and YAHOO rows and describes Category U; the unverified tone has CSS", () => {
  assert.match(page, /v2334-move-points/);
  assert.match(page, /v2334-move-yahoo/);
  assert.match(page, /<dt>WEEKLY FP IMPACT<\/dt>/);
  assert.match(page, /<dt>YAHOO<\/dt>/);
  assert.match(page, /<strong>U<\/strong> MODEL SUPPORTED — LINEUP IMPACT UNVERIFIED/);
  assert.match(styles, /\.v23-status-unverified/);
});

// ---- 4. no-move reason ----------------------------------------------------------------------------------------------
test("V2334: noMoveReason NO_VERIFIED_LINEUP_GAIN with only U rows; precedence API_FAILED, ROSTER_CHANGED, ENGINE, NO_VERIFIED_LINEUP_GAIN", () => {
  const rows = rowsFor(scenarioMap(incompleteScenario()));
  const reason = view.noMoveReason({ rows, transactions: liveTransactions(), board: null });
  assert.equal(reason.code, "NO_VERIFIED_LINEUP_GAIN");
  assert.equal(reason.text, "No verified positive lineup improvement exists for this window. 5 model-supported move(s) are shown as conditional analysis — lineup impact unverified.");
  assert.equal(reason.header, "NO VERIFIED ACTIONABLE MOVE");
  const changedRows = rowsFor(scenarioMap(incompleteScenario()), { rosterChanged: true });
  const changed = view.noMoveReason({ rows: changedRows, transactions: liveTransactions(), board: null, rosterChanged: true });
  assert.equal(changed.code, "ROSTER_CHANGED");
  assert.equal(changed.text, "Your saved Yahoo roster is reported changed since the import; every move is analysis only until reconciled.");
  assert.equal(view.noMoveReason({ rows: [], transactions: null, failed: true, rosterChanged: true }).code, "API_FAILED");
  const engine = view.noMoveReason({ rows, transactions: liveTransactions({ decision: "INSUFFICIENT EVIDENCE" }), board: null });
  assert.equal(engine.code, "ENGINE_COULD_NOT_EVALUATE");
  // Verified A present: no notice at all.
  assert.equal(view.noMoveReason({ rows: rowsFor(scenarioMap(completeScenario())), transactions: liveTransactions() }), null);
});

// ---- 5. owner roster-changed flag -----------------------------------------------------------------------------------
test("V2334 flag: write / read / clear per team; bad JSON and storage errors are tolerated", () => {
  const storage = memoryStorage();
  assert.equal(view.rosterChangeFlagKey(TEAM), FLAG_KEY);
  assert.equal(view.readRosterChangeFlag(storage, TEAM), null);
  const flag = view.writeRosterChangeFlag(storage, TEAM, { rosterAsOf: "2026-12-29T06:00:00Z", now: new Date("2026-12-29T08:00:00Z") });
  assert.deepEqual(flag, { flagged_at: "2026-12-29T08:00:00.000Z", roster_as_of: "2026-12-29T06:00:00Z" });
  assert.deepEqual(JSON.parse(storage.data.get(FLAG_KEY)), flag);
  assert.deepEqual(view.readRosterChangeFlag(storage, TEAM), flag);
  assert.equal(view.readRosterChangeFlag(storage, "other.team"), null, "per team");
  assert.equal(view.clearRosterChangeFlag(storage, TEAM), null);
  assert.equal(view.readRosterChangeFlag(storage, TEAM), null);
  assert.equal(view.readRosterChangeFlag(memoryStorage({ [FLAG_KEY]: "{not json" }), TEAM), null);
  assert.equal(view.readRosterChangeFlag(memoryStorage({ [FLAG_KEY]: "[1,2]" }), TEAM), null);
  const broken = { getItem: () => { throw new Error("denied"); }, setItem: () => { throw new Error("quota"); }, removeItem: () => { throw new Error("denied"); } };
  assert.equal(view.readRosterChangeFlag(broken, TEAM), null);
  assert.equal(view.writeRosterChangeFlag(broken, TEAM, { rosterAsOf: null, now: new Date("2026-12-29T08:00:00Z") }).flagged_at, "2026-12-29T08:00:00.000Z");
  assert.equal(view.clearRosterChangeFlag(broken, TEAM), null);
  assert.equal(view.readRosterChangeFlag(null, TEAM), null);
});

test("V2334 flag: never cleared by time; cleared only by a strictly newer import AND a backend available verdict", () => {
  const flag = { flagged_at: "2026-11-29T08:00:00.000Z", roster_as_of: "2026-11-29T06:00:00Z" };
  assert.deepEqual(view.rosterChangeFlagState({ flag: null, rosterAsOf: "2026-12-29T06:00:00Z", verdict: "available" }), { active: false, clearedByRefresh: false });
  assert.deepEqual(view.rosterChangeFlagState({ flag, rosterAsOf: flag.roster_as_of, verdict: "available" }), { active: true, clearedByRefresh: false },
    "30-day-old flag, same import, available verdict -> still active");
  assert.deepEqual(view.rosterChangeFlagState({ flag, rosterAsOf: "2026-12-29T06:00:00Z", verdict: "stale" }), { active: true, clearedByRefresh: false });
  assert.deepEqual(view.rosterChangeFlagState({ flag, rosterAsOf: "2026-12-29T06:00:00Z", verdict: null }), { active: true, clearedByRefresh: false });
  assert.deepEqual(view.rosterChangeFlagState({ flag, rosterAsOf: "2026-11-01T06:00:00Z", verdict: "available" }), { active: true, clearedByRefresh: false });
  assert.deepEqual(view.rosterChangeFlagState({ flag, rosterAsOf: null, verdict: "available" }), { active: true, clearedByRefresh: false });
  // FIX1 F2: the clear also needs the verdict's as_of to cover the newer import (missing as_of never clears).
  assert.deepEqual(view.rosterChangeFlagState({ flag, rosterAsOf: "2026-12-29T06:00:00Z", verdict: "available" }), { active: true, clearedByRefresh: false });
  assert.deepEqual(view.rosterChangeFlagState({ flag, rosterAsOf: "2026-12-29T06:00:00Z", verdict: "available", verdictAsOf: "2026-12-29T06:00:00Z" }),
    { active: false, clearedByRefresh: true });
});

test("V2334 flag: rosterChanged blocks every actionable supported pair (A and U) as C; watch rows stay B; planning unaffected", () => {
  for (const scenario of [completeScenario(), incompleteScenario()]) {
    const rows = view.opportunityRows({ windowId: WINDOW, transactions: liveTransactions({ watch_transactions: [swap(611, "Synthetic Watcher", "WATCH")] }),
      scenarios: scenarioMap(scenario), protections: {}, acquisition: okAcquisition, scenarioDate: START, rosterChanged: true });
    assert.ok(top(rows).every((row) => row.category === "C" && row.status === "BLOCKED: SAVED ROSTER CHANGED"));
    assert.equal(top(rows)[0].blocker, "You reported Yahoo roster changes since the saved import; this pair is analysis only until the roster is reconciled.");
    assert.equal(rows.find((row) => row.source === "watch").category, "B");
    assert.equal(rows.filter((row) => row.category === "A" || row.category === "U").length, 0);
  }
  // First hard gate: even ahead of roster legality and protected drop.
  const noCap = liveTransactions({ roster_capacity: null });
  const rows = view.opportunityRows({ windowId: WINDOW, transactions: noCap, scenarios: {}, protections: { 701: "PROTECTED" }, acquisition: okAcquisition,
    scenarioDate: START, rosterChanged: true });
  assert.ok(top(rows).every((row) => row.status === "BLOCKED: SAVED ROSTER CHANGED"));
  // The page never passes rosterChanged into the planning call.
  const planningCall = page.match(/opportunityRows\(\{ \.\.\.rowInput, scenarios: \{\}, planning: true \}\)/);
  assert.ok(planningCall, "planning call unchanged");
  assert.doesNotMatch(page.match(/const rowInput = [^\n]+/)[0], /rosterChanged/);
});

test("V2334 flag: compareRowBlocker, savedRosterState, dataConfidence, acquisitionCard and notes", () => {
  const blocked = view.compareRowBlocker({ action: "ADD", gate: { open: true, reason: null }, eligibility: clearEligibility(), rosterChanged: true });
  assert.equal(blocked.status, "BLOCKED: SAVED ROSTER CHANGED");
  assert.equal(view.compareRowBlocker({ action: "PASS", rosterChanged: true }), null, "non-actionable targets need no blocker");
  assert.equal(view.compareRowBlocker({ action: "ADD", gate: { open: true, reason: null }, eligibility: clearEligibility(), rosterChanged: false }), null);

  const team = { roster_data_status: "available", roster_as_of: "2026-12-29T06:00:00Z", players: [{ id: 1 }] };
  const ownerFlag = { flagged_at: "2026-12-29T08:00:00.000Z", roster_as_of: "2026-12-29T06:00:00Z" };
  const state = savedRosterState({ team, found: true, quality: { state: "available" }, ownerFlag });
  assert.equal(state.code, "OWNER_REPORTED_STALE");
  assert.equal(state.label, "STALE ROSTER — CHANGED IN YAHOO SINCE THIS IMPORT");
  assert.match(state.text, /Dec 28, 2026, 10:00 PM PT/, "names the saved import");
  assert.match(state.text, /Dec 29, 2026, 12:00 AM PT/, "names when it was flagged");
  assert.equal(savedRosterState({ failure: { status: 500 }, ownerFlag }).code, "READ_FAILED");
  assert.equal(savedRosterState({ team: { ...team, players: [] }, found: true, ownerFlag }).code, "EMPTY");
  assert.equal(savedRosterState({ team, found: true, quality: { state: "available" } }).code, "AVAILABLE");

  const lineupState = { state: "AVAILABLE", available: true, unavailableDays: [], reasons: [] };
  const base = { lineupState, completeness: { state: "COMPLETE" }, summary: { gaps: [] }, acquisitionState: "AVAILABLE", coverage: [] };
  assert.equal(dataConfidence(base).level, "COMPLETE");
  const stale = dataConfidence({ ...base, ownerRosterChanged: true });
  assert.equal(stale.level, "STALE");
  assert.ok(stale.reasons.includes("Owner reported Yahoo roster changes since the saved import."));

  const context = { weekly_adds_used: 0, weekly_add_limit: 4, weekly_adds_remaining: 4, yahoo_week: 10, source: "Yahoo", as_of: "2026-12-29T06:00:00Z" };
  assert.equal(acquisitionCard(context, { state: "AVAILABLE" }, { ownerRosterChanged: true }).caveat,
    "Owner reported roster changes; the saved weekly add count may be outdated.");
  assert.equal(acquisitionCard(context, { state: "AVAILABLE" }).caveat, null);
  assert.match(rosterNoteText({ lineupLoaded: true, rosterChanged: true }), /based on the saved import and NOT ACTIONABLE until reconciled/);
  assert.doesNotMatch(rosterNoteText({ lineupLoaded: true }), /NOT ACTIONABLE until reconciled/);
});

test("V2334 flag: the page wires the toggle, banner, two-step reconciliation and the refresh-cleared notice", () => {
  assert.match(page, /My Yahoo roster changed since this import\./);
  assert.match(page, /data-testid="roster-changed-banner"/);
  assert.match(page, /notice notice-warning v2334-roster-changed/);
  assert.match(page, /I HAVE RECONCILED MY ROSTER/);
  assert.match(page, /CONFIRM RECONCILIATION/);
  assert.doesNotMatch(page, /window\.confirm/);
  assert.match(page, /Roster-changed flag cleared: a newer Yahoo roster import/);
  for (const item of ["MY ROSTER", "DAILY LINEUP", "BEST MOVES", "WEEKLY ACQUISITIONS", "INJURED LIST STRATEGY / MANAGE IL STRATEGY", "ROSTER CAPACITY",
    "PLAYER PROTECTION", "REPLACEMENT COMPARISONS"]) assert.ok(page.includes(`"${item}"`), item);
  // Personal-Use Access: the line moved to commandCenter.rosterRefreshSourceText (OWNER_SESSION text unchanged; see v2335apb).
  assert.match(page, /rosterRefreshSourceText\(accessMode\)/);
  assert.match(readFileSync(new URL("./commandCenter.js", import.meta.url), "utf8"), /Source to refresh: Yahoo roster \(owner-authorized Yahoo-only refresh\)\./);
});

// ---- FIX ROUND 1 ------------------------------------------------------------------------------------------------------
/** Contract-impossible today (INCOMPLETE totals imply NOT_ESTIMABLE) but the frontend must fail closed. */
const incompleteWithEstimate = () => ({ ...incompleteScenario(1),
  historical_rate_estimate: { state: "AVAILABLE", delta: 5.5, label: "HISTORICAL-RATE SCENARIO ESTIMATE", reasons: [] } });

test("FIX1 F1: a numeric FP is shown only when totals are COMPLETE and the estimate is AVAILABLE with a finite delta", () => {
  const s = incompleteWithEstimate();
  const points = view.pointsView(s);
  assert.equal(points.available, false);
  assert.equal(points.text, "WEEKLY FP IMPACT NOT ESTIMABLE");
  assert.doesNotMatch(points.text, /\d/);
  assert.equal(view.fpDifferenceText(s).available, false);
  assert.doesNotMatch(view.fpDifferenceText(s).text, /\d/);
  // Every non-COMPLETE totals state behaves the same, and the always-NOT_ESTIMABLE live shape says so too.
  for (const state of ["INCOMPLETE", "UNKNOWN", null]) {
    const other = { ...s, totals: { ...s.totals, state } };
    assert.equal(view.pointsView(other).available, false, String(state));
    assert.equal(view.pointsView(other).text, "WEEKLY FP IMPACT NOT ESTIMABLE");
  }
  assert.equal(view.pointsView(incompleteScenario(1)).text, "WEEKLY FP IMPACT NOT ESTIMABLE");
  // Missing totals is also never numeric.
  const { totals: _drop, ...noTotals } = completeScenario();
  assert.equal(view.pointsView(noTotals).available, false);
  assert.equal(view.fpDifferenceText(noTotals).available, false);
  // The card and the evidence labels: no digits, the owner wording.
  const row = top(rowsFor(scenarioMap(s)))[0];
  assert.equal(row.category, "U");
  const gate = view.cardActionability({ row, baseGate: { actionable: true, reason: null }, daily: false });
  const c = moveCardView({ move: row.move, row, scenario: s, gate });
  assert.equal(c.secondary.available, false);
  assert.equal(c.secondary.text, "WEEKLY FP IMPACT NOT ESTIMABLE");
  const labels = moveEvidenceLabels({ move: row.move, statusCode: c.status.code, primary: c.primary, secondary: c.secondary, row, gate });
  assert.equal(labels.points, "WEEKLY FP IMPACT NOT ESTIMABLE");
  assert.doesNotMatch(`${c.secondary.text} ${labels.points}`, /5\.5|Yahoo FP/);
  // A non-U card (pending/unavailable status) with INCOMPLETE totals also never shows a number.
  const plain = moveCardView({ move: row.move, row: null, scenario: s, gate: { actionable: false, reason: "x" } });
  assert.equal(plain.secondary.available, false);
  assert.equal(plain.secondary.text, "WEEKLY FP IMPACT NOT ESTIMABLE");
});

test("FIX1 F1: COMPLETE scenarios are unchanged (numeric estimate kept; NOT_ESTIMABLE keeps its old wording)", () => {
  const ok = completeScenario({ estimate: 6.5 });
  assert.equal(view.pointsView(ok).available, true);
  assert.match(view.pointsView(ok).text, /^\+6\.5 Yahoo FP over the window/);
  assert.equal(view.fpDifferenceText(ok).text, "+6.5 Yahoo FP");
  const notEst = completeScenario({ estimateState: "NOT_ESTIMABLE" });
  assert.equal(view.pointsView(notEst).text, "POINTS GAIN NOT YET ESTIMABLE");
  assert.equal(view.fpDifferenceText(notEst).text, "NOT ESTIMABLE");
});

test("FIX1 F2: the refresh clear also needs the backend verdict as_of to cover the newer import", () => {
  const flag = { flagged_at: "2026-12-29T07:00:00.000Z", roster_as_of: "2026-12-29T06:00:00Z" };
  const newer = "2026-12-29T08:00:00Z";
  assert.deepEqual(view.rosterChangeFlagState({ flag, rosterAsOf: newer, verdict: "available", verdictAsOf: newer }), { active: false, clearedByRefresh: true });
  assert.deepEqual(view.rosterChangeFlagState({ flag, rosterAsOf: newer, verdict: "available", verdictAsOf: "2026-12-29T09:00:00Z" }), { active: false, clearedByRefresh: true });
  // Negative: the available verdict refers to an older import.
  assert.deepEqual(view.rosterChangeFlagState({ flag, rosterAsOf: newer, verdict: "available", verdictAsOf: "2026-12-29T06:00:00Z" }), { active: true, clearedByRefresh: false });
  // Missing / unparsable verdict as_of never clears.
  for (const verdictAsOf of [undefined, null, "", "not a date"]) {
    assert.deepEqual(view.rosterChangeFlagState({ flag, rosterAsOf: newer, verdict: "available", verdictAsOf }), { active: true, clearedByRefresh: false }, String(verdictAsOf));
  }
  assert.match(page, /verdictAsOf: rosterQuality\?\.as_of/);
});

test("FIX1 F3/F4/F5: reconciliation wording, focus management, live-region roles and the browser-only note", () => {
  assert.doesNotMatch(page, /or that you will refresh it/);
  assert.match(page, /Confirm that the saved import now matches your current Yahoo roster\./);
  assert.match(page, /data-testid="roster-changed-banner"[^>]*role="status"|role="status"[^>]*data-testid="roster-changed-banner"/);
  assert.match(page, /data-testid="roster-flag-cleared"[^>]*role="status"/);
  assert.match(page, /This flag is stored in this browser only\./);
  assert.match(page, /confirmReconcileRef\.current\?\.focus\(\)/);
  assert.match(page, /rosterToggleRef\.current\?\.focus\(\)/);
});

test("FIX1 F6: NO_VERIFIED_LINEUP_GAIN and ROSTER_CHANGED texts come from NO_MOVE_REASONS", () => {
  assert.equal(typeof view.NO_MOVE_REASONS.NO_VERIFIED_LINEUP_GAIN, "function");
  assert.equal(view.NO_MOVE_REASONS.NO_VERIFIED_LINEUP_GAIN(3),
    "No verified positive lineup improvement exists for this window. 3 model-supported move(s) are shown as conditional analysis — lineup impact unverified.");
  assert.equal(view.NO_MOVE_REASONS.ROSTER_CHANGED, "Your saved Yahoo roster is reported changed since the import; every move is analysis only until reconciled.");
  const reason = view.noMoveReason({ rows: top(rowsFor(scenarioMap(incompleteScenario(1)))), transactions: liveTransactions() });
  assert.equal(reason.text, view.NO_MOVE_REASONS.NO_VERIFIED_LINEUP_GAIN(5));
});
