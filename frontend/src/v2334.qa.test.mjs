// V2.3.3.4 INDEPENDENT QA (Basketball QA Test Engineer). Adversarial, hand-built SYNTHETIC fixtures; expectations are
// written from the owner rules (no INCOMPLETE / NOT_ESTIMABLE pair may be A or "Supported"; no numeric FP when not
// estimable; owner roster-changed flag never clears by time), not copied from the implementation.
import assert from "node:assert/strict";
import { test } from "node:test";

import * as view from "./matchupView.js";
import { moveCardView, moveStatus } from "./matchupDashboard.js";
import { moveEvidenceLabels } from "./matchupReliability.js";

const WINDOW = "next_7_days";
const START = "2026-12-29";
const DROP = 701;
const clear = () => ({ state: "CLEAR", label: "CLEAR", headline: "QA", reasons: [], il_holdovers: [],
  by_transaction_type: ["ADD_ONLY", "ADD_DROP", "MOVE_TO_IL_THEN_ADD"].map((transaction_type) => ({ transaction_type,
    capacity: transaction_type === "ADD_ONLY" ? "SUPPORTED" : "REQUIRES_DROP", state: "CLEAR", basis: "PERSISTED_EVIDENCE",
    label: "CLEAR", reasons: [], unverified_checks: [] })) });
const capacity = () => ({ state: "available", transaction_shape: "ADD_DROP", assignment_as_of: START, blockers: [], assignments: [],
  transaction_eligibility: clear() });
const pair = (add) => ({ add_player: { player_id: add, player_name: `QA Add ${add}` }, drop_player: { player_id: DROP, player_name: "QA Drop" },
  decision: "STREAM", model_decision: "STREAM", comparison: { net_improvement: 0.4, explanation: { primary_reason: "QA" } }, reasons: [], limitations: [] });
const tx = (adds, over = {}) => ({ mode: WINDOW, decision: "STREAM", model_decision: "STREAM", decision_reasons: [], roster_capacity: capacity(),
  transaction_eligibility: clear(), top_supported_transactions: adds.map(pair), watch_transactions: [], evaluated_pair_count: 9,
  data_quality: { roster: { state: "available", as_of: "2026-12-29T06:00:00Z" } }, ...over });
// NB: "delta" in opts is honoured even when explicitly undefined (JS default params would otherwise substitute 4.2).
const scen = (opts = {}) => {
  const { start = START, startsDelta = 1, dropTotals = false, dropEst = false } = opts;
  const pick = (k, d) => (k in opts ? opts[k] : d);
  const totals = pick("totals", "COMPLETE"); const est = pick("est", "AVAILABLE");
  const delta = pick("delta", 4.2);
  const s = { window: WINDOW, window_start: start, window_end: "2027-01-04",
    days: [{ date: start, baseline_usable_starts: 5, scenario_usable_starts: 5 + startsDelta }],
    totals: { state: totals, baseline_usable_starts: 30, scenario_usable_starts: 30 + startsDelta, usable_starts_delta: startsDelta,
      scheduled_games_delta: startsDelta, incomplete_dates: totals === "INCOMPLETE" ? [start] : [], reasons: [] },
    historical_rate_estimate: { state: est, delta, label: "HISTORICAL-RATE SCENARIO ESTIMATE", reasons: est === "AVAILABLE" ? [] : ["QA reason"] } };
  if (dropTotals) delete s.totals;
  if (dropEst) delete s.historical_rate_estimate;
  return s;
};
const rows = (adds, scenarioByAdd, over = {}) => view.opportunityRows({ windowId: WINDOW, transactions: tx(adds, over.tx), board: null,
  replacements: [], protections: {}, acquisition: { actionable: true, blockReason: null }, scenarioDate: START,
  scenarios: Object.fromEntries(adds.map((add) => [view.scenarioKeyFor(add, DROP, WINDOW, START), scenarioByAdd(add)])), ...over.input });
const one = (scenario, input = {}) => rows([601], () => (scenario === undefined ? undefined : { data: scenario }), { input }).find((r) => r.source === "top");
const card = (row, scenario) => {
  const gate = view.cardActionability({ row, baseGate: { actionable: true, reason: null }, daily: false });
  const c = moveCardView({ move: row.move, row, scenario, gate });
  return { gate, c, labels: moveEvidenceLabels({ move: row.move, statusCode: c.status.code, primary: c.primary, secondary: c.secondary, row, gate }) };
};

// ---- QA-1: exhaustive "never A / never Supported" for any non-COMPLETE or non-AVAILABLE pair ----------------------------
test("QA-1 property: every (totals, estimate, delta) combination that is not COMPLETE+AVAILABLE+finite>0 is never A nor Supported", () => {
  const totalsStates = ["COMPLETE", "INCOMPLETE", "UNKNOWN", null, undefined];
  const estStates = ["AVAILABLE", "NOT_ESTIMABLE", "UNKNOWN", null];
  const deltas = [4.2, 0.01, 0, -0.01, -3, NaN, Infinity, -Infinity, null, undefined, "4.2", true];
  let checked = 0; let aCount = 0;
  for (const totals of totalsStates) for (const est of estStates) for (const delta of deltas) {
    const s = scen({ totals, est, delta });
    const row = one(s);
    const good = totals === "COMPLETE" && est === "AVAILABLE" && typeof delta === "number" && Number.isFinite(delta) && delta > 0;
    const { c } = card(row, s);
    checked += 1;
    if (good) { aCount += 1; assert.equal(row.category, "A", `expected A for ${totals}/${est}/${delta}`); assert.equal(c.status.label, "Supported"); continue; }
    assert.notEqual(row.category, "A", `A leaked for ${totals}/${est}/${String(delta)}`);
    assert.notEqual(c.status.code, "SUPPORTED", `SUPPORTED leaked for ${totals}/${est}/${String(delta)}`);
    assert.notEqual(c.status.label, "Supported");
    assert.equal(c.actionable, false);
  }
  assert.equal(checked, 5 * 4 * 12);
  assert.equal(aCount, 2, "only delta 4.2 and 0.01 with COMPLETE+AVAILABLE");
});

test("QA-2 boundaries: COMPLETE+AVAILABLE delta 0 / negative → C conflict; NaN / Infinity / string / null → U", () => {
  assert.equal(one(scen({ delta: 0 })).category, "C");
  assert.equal(one(scen({ delta: -0.01 })).category, "C");
  assert.equal(one(scen({ delta: NaN })).category, "U");
  assert.equal(one(scen({ delta: Infinity })).category, "U");
  assert.equal(one(scen({ delta: "4.2" })).category, "U");
  assert.equal(one(scen({ delta: null })).category, "U");
  // A zero start delta does not matter when the FP estimate is positive and complete (owner rule: estimate is the gate).
  assert.equal(one(scen({ startsDelta: 0 })).category, "A");
});

test("QA-3 missing pieces: no totals / no estimate → U; no scenario → B not verified; scenario for another date → B", () => {
  assert.equal(one(scen({ dropTotals: true })).category, "U");
  assert.equal(one(scen({ dropEst: true })).category, "U");
  const none = one(undefined);
  assert.equal(none.category, "B");
  const other = one(scen({ start: "2026-12-30" }));
  assert.equal(other.category, "B", "a scenario computed for a different start date is not verification");
  assert.match(other.status, /NOT VERIFIED/);
});

test("QA-4 scenario read error → C (not A, not U)", () => {
  const row = rows([601], () => ({ error: { status: 500, message: "QA" }, data: null }), {}).find((r) => r.source === "top");
  assert.equal(row.category, "C");
});

// ---- QA-5: numeric FP must never appear when not estimable -------------------------------------------------------------
test("QA-5 no numeric FP on cards when the estimate is NOT_ESTIMABLE or non-finite", () => {
  for (const s of [scen({ totals: "INCOMPLETE", est: "NOT_ESTIMABLE", delta: null }), scen({ est: "NOT_ESTIMABLE", delta: null }),
    scen({ delta: NaN }), scen({ delta: Infinity }), scen({ dropEst: true })]) {
    const { c, labels } = card(one(s), s);
    assert.equal(c.secondary.available, false);
    assert.doesNotMatch(c.secondary.text, /\d/);
    assert.equal(labels.points, "WEEKLY FP IMPACT NOT ESTIMABLE");
  }
});

// Contract note: backend features/lineup/service.py:1436-1437 + 1541-1545 makes INCOMPLETE totals imply NOT_ESTIMABLE,
// so this payload is contract-impossible today. The frontend should still fail closed (owner rule in 04: NOT ESTIMABLE
// whenever totals INCOMPLETE OR estimate NOT_ESTIMABLE). Was a todo (QA-L1); fixed in V2.3.3.4 Fix Round 1 F1, now a passing test.
test("QA-5b INCOMPLETE totals with an AVAILABLE positive estimate: U card must not show a numeric FP", () => {
  const s = scen({ totals: "INCOMPLETE", est: "AVAILABLE", delta: 5 });
  const row = one(s);
  assert.equal(row.category, "U");
  const { c, labels } = card(row, s);
  assert.notEqual(c.status.code, "SUPPORTED");
  assert.equal(c.secondary.available, false, `observed secondary: ${JSON.stringify(c.secondary)}`);
  assert.equal(labels.points, "WEEKLY FP IMPACT NOT ESTIMABLE");
});

// ---- QA-6: planning mode ----------------------------------------------------------------------------------------------
test("QA-6 planning mode returns the same pair set (keys) whatever the scenarios / rosterChanged; planning is never the display call", () => {
  const adds = [601, 602, 603];
  const base = { windowId: WINDOW, transactions: tx(adds), board: null, replacements: [], protections: {},
    acquisition: { actionable: true, blockReason: null }, scenarioDate: START, planning: true };
  const k = (rs) => rs.map((r) => r.scenarioKey ?? `${r.add_id}/${r.drop_id}`).sort().join("|");
  const empty = view.opportunityRows({ ...base, scenarios: {} });
  const full = view.opportunityRows({ ...base, scenarios: Object.fromEntries(adds.map((a) => [view.scenarioKeyFor(a, DROP, WINDOW, START), { data: scen({ totals: "INCOMPLETE", est: "NOT_ESTIMABLE", delta: null }) }])) });
  assert.equal(k(empty), k(full));
  assert.equal(empty.filter((r) => r.source === "top").length, 3);
});

// ---- QA-7: rosterChanged overrides every other gate --------------------------------------------------------------------
test("QA-7 rosterChanged turns every actionable top pair into C ROSTER CHANGED, whatever the scenario (A, U, conflict, none)", () => {
  const adds = [601, 602, 603, 604];
  const byAdd = { 601: scen(), 602: scen({ totals: "INCOMPLETE", est: "NOT_ESTIMABLE", delta: null }), 603: scen({ delta: -1 }), 604: undefined };
  const rs = rows(adds, (a) => (byAdd[a] ? { data: byAdd[a] } : undefined), { input: { rosterChanged: true } }).filter((r) => r.source === "top");
  assert.equal(rs.length, 4);
  for (const r of rs) { assert.equal(r.category, "C"); assert.equal(r.status, view.ROSTER_CHANGED_STATUS); }
  // Also when the acquisition gate is closed and the daily window applies.
  const daily = view.opportunityRows({ windowId: "today", transactions: { ...tx([601]), mode: "today" }, board: null, replacements: [],
    protections: { [String(DROP)]: true }, acquisition: { actionable: false, blockReason: "QA closed" }, scenarioDate: START, scenarios: {}, rosterChanged: true })
    .filter((r) => r.source === "top");
  assert.ok(daily.every((r) => r.category === "C" && r.status === view.ROSTER_CHANGED_STATUS));
  assert.equal(view.noMoveReason({ rows: rs, transactions: tx(adds), board: null, failed: false, rosterChanged: true }).code, "ROSTER_CHANGED");
  // API_FAILED is (unchanged) "failed with no transactions payload"; it outranks the roster flag.
  assert.equal(view.noMoveReason({ rows: [], transactions: null, board: null, failed: true, rosterChanged: true }).code, "API_FAILED");
  const blocked = view.compareRowBlocker({ action: "STREAM", gate: { open: false, reason: "QA capacity" }, daily: true, protectedDrop: true, rosterChanged: true });
  assert.equal(blocked.status, view.ROSTER_CHANGED_STATUS);
  assert.equal(view.compareRowBlocker({ action: "HOLD", rosterChanged: true }), null, "non-actionable compare actions stay unblocked");
});

// ---- QA-8: flag clear rules (never by time) ----------------------------------------------------------------------------
const FLAG = { flagged_at: "2026-12-29T07:00:00.000Z", roster_as_of: "2026-12-29T06:00:00Z" };
// FIX1 F2 (Director-mandated): the verdict must carry an as_of covering the import; here it refers to that same import.
const state = (flag, rosterAsOf, verdict) => view.rosterChangeFlagState({ flag, rosterAsOf, verdict, verdictAsOf: rosterAsOf });
test("QA-8 flag state: only a STRICTLY newer import with backend verdict 'available' clears", () => {
  assert.equal(state(FLAG, "2026-12-29T06:00:00Z", "available").active, true, "equal timestamp");
  assert.equal(state(FLAG, "2026-12-29T06:00:00.000+00:00", "available").active, true, "equal instant, other spelling");
  assert.equal(state(FLAG, "2026-12-29T05:59:59Z", "available").active, true, "older import");
  assert.equal(state(FLAG, "garbage", "available").active, true, "unparsable current");
  assert.equal(state(FLAG, null, "available").active, true, "missing current");
  for (const v of ["stale", "unavailable", null, undefined, "AVAILABLE", ""]) assert.equal(state(FLAG, "2026-12-29T06:00:01Z", v).active, true, `verdict ${String(v)}`);
  const cleared = state(FLAG, "2026-12-29T06:00:01Z", "available");
  assert.equal(cleared.active, false); assert.equal(cleared.clearedByRefresh, true);
  // roster_as_of unparsable → baseline falls back to flagged_at (07:00), so a 06:30 import does NOT clear.
  const bad = { flagged_at: "2026-12-29T07:00:00.000Z", roster_as_of: "nope" };
  assert.equal(state(bad, "2026-12-29T06:30:00Z", "available").active, true);
  assert.equal(state(bad, "2026-12-29T07:00:01Z", "available").active, false);
  assert.equal(state(null, "2026-12-29T09:00:00Z", "available").active, false, "no flag → inactive");
});

test("QA-8b no time-based clearing: the state is a pure function of its inputs, independent of the clock", () => {
  const realNow = Date.now;
  try {
    const before = state(FLAG, "2026-12-29T06:00:00Z", "available");
    Date.now = () => Date.parse("2099-01-01T00:00:00Z");
    const OriginalDate = globalThis.Date;
    const after = state(FLAG, "2026-12-29T06:00:00Z", "available");
    assert.deepEqual(after, before);
    assert.equal(after.active, true, "a flag set decades ago is still active without a newer import");
    assert.equal(OriginalDate, globalThis.Date);
  } finally { Date.now = realNow; }
});

test("QA-8c storage: per-team isolation, malformed values read as null, throwing storage tolerated", () => {
  const data = new Map();
  const st = { getItem: (k) => (data.has(k) ? data.get(k) : null), setItem: (k, v) => data.set(k, String(v)), removeItem: (k) => data.delete(k) };
  const flag = view.writeRosterChangeFlag(st, "T1", { rosterAsOf: "2026-12-29T06:00:00Z", now: new Date("2026-12-29T07:00:00Z") });
  assert.deepEqual(flag, { flagged_at: "2026-12-29T07:00:00.000Z", roster_as_of: "2026-12-29T06:00:00Z" });
  assert.equal(view.readRosterChangeFlag(st, "T2"), null, "other team unaffected");
  assert.deepEqual(view.readRosterChangeFlag(st, "T1"), flag);
  view.clearRosterChangeFlag(st, "T1");
  assert.equal(view.readRosterChangeFlag(st, "T1"), null);
  for (const raw of ["{", "[]", "null", "42", '"x"', JSON.stringify({ flagged_at: "nope" }), JSON.stringify({})]) {
    data.set("fbgm.weeklyMaximizer.rosterChanged.v1:T3", raw);
    assert.equal(view.readRosterChangeFlag(st, "T3"), null, `raw ${raw}`);
  }
  const boom = { getItem: () => { throw new Error("x"); }, setItem: () => { throw new Error("x"); }, removeItem: () => { throw new Error("x"); } };
  assert.equal(view.readRosterChangeFlag(boom, "T1"), null);
  assert.ok(view.writeRosterChangeFlag(boom, "T1"), "write still returns the in-memory flag");
  assert.doesNotThrow(() => view.clearRosterChangeFlag(boom, "T1"));
  assert.equal(view.readRosterChangeFlag(null, "T1"), null);
});

test("QA-9 moveStatus: U is MODEL_ONLY even if a caller passes an actionable gate; only A + actionable is SUPPORTED", () => {
  const u = one(scen({ totals: "INCOMPLETE", est: "NOT_ESTIMABLE", delta: null }));
  assert.equal(moveStatus({ row: u, gate: { actionable: true, reason: null } }).code, "MODEL_ONLY");
  const a = one(scen());
  assert.equal(moveStatus({ row: a, gate: { actionable: false, reason: "QA" } }).code === "SUPPORTED", false);
  assert.equal(view.cardActionability({ row: u, baseGate: { actionable: true }, daily: false }).actionable, false);
});

// ---- QA Fix Round 1 re-review (independent of the state() helper, which passes verdictAsOf = rosterAsOf) ---------------
const raw = (rosterAsOf, verdict, verdictAsOf) => view.rosterChangeFlagState({ flag: FLAG, rosterAsOf, verdict, verdictAsOf });
test("QA-F2 negative: the 'available' verdict must be as of the newer import or later; missing / older / unparsable never clears", () => {
  const NEW = "2026-12-29T08:00:00Z";
  assert.equal(raw(NEW, "available", undefined).active, true, "verdictAsOf omitted");
  assert.equal(raw(NEW, "available", null).active, true, "verdictAsOf null");
  assert.equal(raw(NEW, "available", "").active, true, "verdictAsOf empty");
  assert.equal(raw(NEW, "available", "not-a-date").active, true, "verdictAsOf unparsable");
  assert.equal(raw(NEW, "available", "2026-12-29T07:59:59Z").active, true, "verdict 1 s older than the newer import");
  assert.equal(raw(NEW, "available", "2026-12-29T06:00:00Z").active, true, "verdict as of the flagged (old) import");
  assert.equal(raw(NEW, "stale", "2026-12-29T09:00:00Z").active, true, "newer verdict but stale");
  assert.equal(raw("2026-12-29T06:00:00Z", "available", "2026-12-29T09:00:00Z").active, true, "fresh verdict but import not newer");
  // Positive boundary: verdict exactly at, or after, the newer import clears (equal instant with a different spelling too).
  assert.equal(raw(NEW, "available", NEW).clearedByRefresh, true);
  assert.equal(raw(NEW, "available", "2026-12-29T08:00:00.000+00:00").clearedByRefresh, true);
  assert.equal(raw(NEW, "available", "2026-12-29T08:00:01Z").clearedByRefresh, true);
  // Still never by time: a 2099 clock with a missing verdict as_of leaves the flag active.
  const realNow = Date.now;
  try { Date.now = () => Date.parse("2099-01-01T00:00:00Z"); assert.equal(raw(NEW, "available", null).active, true); }
  finally { Date.now = realNow; }
});

test("QA-F1 regression: COMPLETE + AVAILABLE FP display is unchanged (A card numeric, conflict negative), and missing totals never numeric", () => {
  const s = scen({ delta: 4.25 });
  const { c, labels } = card(one(s), s);
  assert.equal(c.status.label, "Supported");
  assert.equal(c.secondary.available, true);
  assert.match(c.secondary.text, /^ESTIMATED \+4\.3 YAHOO FP OVER NEXT 7 DAYS/);
  assert.match(labels.points, /^WEEKLY FP IMPACT: ESTIMATED \+4\.3 YAHOO FP/);
  assert.equal(view.pointsView(s).text, "+4.3 Yahoo FP over the window — historical-rate (backend blended FP/G × usable starts); not a projection");
  assert.equal(view.fpDifferenceText(s).text, "+4.3 Yahoo FP");
  assert.match(view.pointsView(scen({ delta: -3.3 })).text, /^[−-]3\.3 Yahoo FP/);
  assert.equal(view.estimableFpDelta(scen({ delta: 4.25 })), 4.25);
  for (const bad of [scen({ totals: "INCOMPLETE", delta: 5 }), scen({ dropTotals: true }), scen({ totals: "complete" }), { ...scen(), error: "x" }]) {
    assert.equal(view.estimableFpDelta(bad), null);
    assert.equal(view.pointsView(bad).available, false);
    assert.doesNotMatch(view.pointsView(bad).text, /\d/);
    assert.equal(view.fpDifferenceText(bad).available, false);
  }
  assert.equal(view.pointsView(scen({ totals: "INCOMPLETE", delta: 5 })).text, "WEEKLY FP IMPACT NOT ESTIMABLE");
});
