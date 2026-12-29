// V2.3.3.5 — Integrated usability: decision-first /matchup command center. SYNTHETIC fixtures only; expected strings
// are written out by hand. Every number asserted here comes from a backend-shaped payload passed in (no new engine).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as cc from "./commandCenter.js";

const page = readFileSync(new URL("./DailyMatchupCommandCenter.tsx", import.meta.url), "utf8");
// The refresh controls live in their own component rendered inside DATA STATUS & REFRESH.
const toolbar = readFileSync(new URL("./MatchupRefreshToolbar.tsx", import.meta.url), "utf8");
const NOW = Date.parse("2026-12-26T20:00:00Z");
const TODAY = "2026-12-26";

const status = (over = {}) => ({
  job: null, already_running: false, duplicate_request: false, evidence: [], needs_refresh: false, stale_stages: [],
  last_complete_refresh_at: "2026-12-26T11:35:00Z", last_complete_refresh_source: "matchup_refresh", checked_at: "2026-12-26T19:59:00Z",
  controls: { enabled: true, backup: { state: "READY", code: null, created_at: "2026-12-26T10:00:00Z", age_hours: 10 }, available: true, blocked_code: null,
    scopes: ["YAHOO_THEN_NBA", "YAHOO_ONLY", "NBA_ONLY"], owner_configured: true, owner_authorized: true },  // V2.3.3.5A: authorized owner
  sources: [
    { source: "YAHOO", readiness: "CURRENT", last_success_at: "2026-12-28T11:35:00Z", last_success_source: "yahoo_import", detail: null },
    { source: "NBA", readiness: "PARTIAL", last_success_at: null, last_success_source: null, detail: "Game logs older than 24 hours." },
  ],
  ...over,
});
const job = (state, stages, over = {}) => ({ job_id: "j1", scope: "YAHOO_THEN_NBA", state, active: state === "RUNNING", stages, message: null,
  board_reload_recommended: state !== "RUNNING", client_request_id: "abcdef0123456789", ...over });
const stage = (key, label, state, message = null) => ({ stage: key, label, source: key.startsWith("yahoo") ? "YAHOO" : "NBA", state, message });

// --- 1. DATA STATUS & REFRESH toolbar ---------------------------------------------------------------------------------
test("V2335-T1: Pacific timestamps and readiness labels (text, never color only)", () => {
  assert.equal(cc.formatPacificTimestamp("2026-12-28T11:35:00Z"), "Dec 28, 2026, 3:35 AM PT");
  assert.equal(cc.formatPacificTimestamp(null), "Never");
  assert.equal(cc.formatPacificTimestamp("not a date"), "Never");
  const view = cc.refreshToolbarView(status(), NOW);
  assert.deepEqual(view.sources.map((row) => [row.label, row.readiness, row.lastSuccessText]),
    [["Yahoo", "CURRENT", "Dec 28, 2026, 3:35 AM PT"], ["NBA", "PARTIAL", "Never"]]);
  assert.equal(view.overall.text, "PARTIAL");
  assert.equal(view.footnote, "Readiness describes data readiness, not Yahoo transaction legality.");
  const errors = cc.refreshToolbarView(status({ sources: [{ source: "YAHOO", readiness: "REFRESH_REQUIRED", last_success_at: null },
    { source: "NBA", readiness: "ERROR", last_success_at: null }] }), NOW);
  assert.deepEqual(errors.sources.map((row) => row.readiness), ["REFRESH REQUIRED", "ERROR"]);
  assert.equal(errors.overall.text, "ERROR");
  const unknown = cc.refreshToolbarView(null, NOW);
  assert.equal(unknown.overall.text, "NOT CHECKED");
  assert.ok(unknown.buttons.filter((b) => !b.clientOnly).every((b) => b.disabled));
});

test("V2335-T2: buttons, scopes and disabled reasons (403 / backup / running); RECALCULATE is client-only", () => {
  const view = cc.refreshToolbarView(status(), NOW);
  assert.deepEqual(view.buttons.map((b) => [b.label, b.scope, Boolean(b.primary), b.disabled]), [
    ["REFRESH EVERYTHING", "YAHOO_THEN_NBA", true, false], ["REFRESH YAHOO", "YAHOO_ONLY", false, false],
    ["REFRESH NBA", "NBA_ONLY", false, false], ["RECALCULATE", null, false, false]]);
  assert.equal(view.buttons[3].clientOnly, true);
  const disabled = cc.refreshToolbarView(status({ controls: { enabled: false, backup: { state: "READY" }, available: false, blocked_code: "REFRESH_CONTROLS_DISABLED" } }), NOW);
  assert.equal(disabled.disabledReason, "Refresh is not enabled on this server.");
  assert.ok(disabled.buttons.filter((b) => !b.clientOnly).every((b) => b.disabled && b.reason === "Refresh is not enabled on this server."));
  assert.equal(disabled.buttons[3].disabled, false);
  for (const code of ["BACKUP_NOT_READY", "BACKUP_NOT_CONFIGURED", "BACKUP_STALE"]) {
    const backup = cc.refreshToolbarView(status({ controls: { enabled: true, backup: { state: "NOT_READY", code }, available: false, blocked_code: code } }), NOW);
    assert.equal(backup.disabledReason, "Refresh unavailable: a verified database backup is required.", code);
  }
  const running = cc.refreshToolbarView(status({ job: job("RUNNING", [stage("yahoo_rosters", "Yahoo rosters", "RUNNING")]), already_running: true }), NOW);
  assert.equal(running.disabledReason, "A refresh is already running.");
  const busyLocal = cc.refreshToolbarView(status(), NOW, { busy: true });
  assert.equal(busyLocal.disabledReason, "A refresh is already running.");
  assert.equal(cc.refreshBlockedText("REFRESH_CONTROLS_DISABLED"), "Refresh is not enabled on this server.");
  assert.equal(cc.refreshBlockedText("BACKUP_NOT_READY"), "Refresh unavailable: a verified database backup is required.");
});

test("V2335-T3: job results — complete, PARTIAL SUCCESS, failed (never success when an in-scope stage failed), running", () => {
  assert.equal(cc.jobResultView(job("SUCCEEDED", [stage("yahoo_rosters", "Yahoo rosters", "SUCCEEDED")])).text, "Refresh complete");
  const partial = cc.jobResultView(job("PARTIAL_FAILURE", [stage("yahoo_rosters", "Yahoo rosters", "SUCCEEDED"),
    stage("nba_game_logs", "NBA game logs", "FAILED"), stage("nba_stats", "NBA season stats", "FAILED")]));
  assert.equal(partial.text, "PARTIAL SUCCESS — NBA game logs, NBA season stats failed; earlier sources were saved");
  assert.equal(partial.tone, "partial");
  const lying = cc.jobResultView(job("SUCCEEDED", [stage("yahoo_rosters", "Yahoo rosters", "SUCCEEDED"), stage("nba_schedule", "NBA schedule", "FAILED")]));
  assert.notEqual(lying.text, "Refresh complete");
  assert.match(lying.text, /^PARTIAL SUCCESS — NBA schedule failed/);
  const failed = cc.jobResultView(job("FAILED", [stage("yahoo_rosters", "Yahoo rosters", "FAILED")], { message: "Yahoo returned 401." }));
  // Fix Round 3 DQ-4 / Fix Round 1 F2: never claims "no data changed"; each stage says what was kept.
  assert.equal(failed.text, "Refresh failed — reload before relying on the data; each stage below says what was kept");
  assert.equal(failed.detail, "Yahoo returned 401.");
  assert.equal(failed.tone, "failed");
  const running = cc.jobResultView(job("RUNNING", [stage("yahoo_rosters", "Yahoo rosters", "SUCCEEDED"), stage("nba_schedule", "NBA schedule", "RUNNING")]));
  assert.equal(running.text, "Refreshing… NBA schedule");
  assert.equal(running.active, true);
  assert.equal(cc.jobResultView(null), null);
});

test("V2335-T4: confirmation text per scope; reads providers, writes only the app database, never changes Yahoo", () => {
  const yahoo = cc.confirmationText("YAHOO_ONLY");
  assert.equal(yahoo.title, "Refresh Yahoo data?");
  assert.match(yahoo.body.join(" "), /league settings, the player pool, and all rosters, slots and statuses/);
  const nba = cc.confirmationText("NBA_ONLY");
  assert.match(nba.body.join(" "), /teams and players, the schedule, game logs, and season stats \(30 recent days\)/);
  const all = cc.confirmationText("YAHOO_THEN_NBA");
  assert.match(all.body.join(" "), /Yahoo first, then NBA/);
  assert.match(all.body.join(" "), /stops if the Yahoo refresh fails/);
  for (const scope of ["YAHOO_ONLY", "NBA_ONLY", "YAHOO_THEN_NBA"]) {
    const text = cc.confirmationText(scope).body.join(" ");
    assert.match(text, /reads the provider/i, scope);
    assert.match(text, /writes only this app's database/, scope);
    assert.match(text, /never changes anything in Yahoo/, scope);
  }
  assert.equal(cc.isValidClientRequestId("abcDEF_01-23"), true);
  assert.equal(cc.isValidClientRequestId("short"), false);
  assert.equal(cc.isValidClientRequestId("has space 123456"), false);
  const id = cc.newClientRequestId(() => "123e4567-e89b-12d3-a456-426614174000");
  assert.equal(id, "123e4567e89b12d3a456426614174000");
  assert.equal(cc.isValidClientRequestId(cc.newClientRequestId()), true);
});

// --- 2. Decision readiness -------------------------------------------------------------------------------------------
const row = (category, over = {}) => ({ category, status: `status ${category}`, blocker: `blocker ${category}`, add_id: 201, add_name: "Add One",
  drop_id: 105, drop_name: "Drop One", key: `201:105:${category}`, scenarioKey: `k-${category}`, why: "Reason.", ...over });

test("V2335-T5: decision readiness mapping (A actionable / U / H / B / C / roster flag / protected / limit)", () => {
  const ready = cc.decisionReadiness(row("A"), { actionable: true }, false);
  assert.equal(ready.label, "READY FOR YAHOO CONFIRMATION");
  assert.match(ready.reason, /Yahoo legality still requires confirmation/);
  assert.equal(cc.decisionReadiness(row("A"), { actionable: false, reason: "Weekly adds remaining are not verified." }).label, "CONDITIONAL");
  assert.equal(cc.decisionReadiness(row("U"), { actionable: false }).label, "CONDITIONAL");
  assert.equal(cc.decisionReadiness(row("H"), {}).label, "CONDITIONAL");
  assert.equal(cc.decisionReadiness(row("B"), {}).label, "CONDITIONAL");
  const blocked = cc.decisionReadiness(row("C", { blocker: "You marked Drop One PROTECTED." }), {});
  assert.equal(blocked.label, "BLOCKED");
  assert.equal(blocked.reason, "You marked Drop One PROTECTED.");
  assert.equal(cc.decisionReadiness(row("A"), { actionable: true }, true).label, "BLOCKED");
  assert.match(cc.decisionReadiness(row("A"), { actionable: true }, true).reason, /roster changed/i);
  assert.equal(cc.decisionReadiness(row("A"), { actionable: true, protectedDrop: true }).label, "BLOCKED");
  assert.equal(cc.decisionReadiness(row("A"), { actionable: true, limitReached: true }).label, "BLOCKED");
  assert.equal(cc.decisionReadiness(null, {}).label, "HOLD");
  for (const label of ["CONDITIONAL", "HOLD", "BLOCKED"]) assert.ok(!cc.DECISION_LABELS[label].includes("Supported"));
});

// --- 3. Impact comparison ---------------------------------------------------------------------------------------------
const complete = (delta, startsDelta = 1) => ({ window_start: TODAY, totals: { state: "COMPLETE", baseline_usable_starts: 10, scenario_usable_starts: 10 + startsDelta,
  usable_starts_delta: startsDelta, incomplete_dates: [] },
historical_rate_estimate: { state: "AVAILABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", baseline: 300, scenario: 300 + delta, delta }, days: [] });
const incomplete = () => ({ window_start: TODAY, totals: { state: "INCOMPLETE", baseline_usable_starts: 34, scenario_usable_starts: 35, usable_starts_delta: 1,
  incomplete_dates: ["2026-12-26"] }, historical_rate_estimate: { state: "NOT_ESTIMABLE", baseline: null, scenario: null, delta: null, reasons: [] },
days: [{ date: "2026-12-26" }, { date: "2026-12-27" }, { date: "2026-12-28" }] });

test("V2335-T6: positive, negative, zero and not-estimable FP impact (sign word + symbol, never color only)", () => {
  const gain = cc.impactComparison(complete(12.5));
  assert.equal(gain.complete, true);
  assert.deepEqual(gain.starts, { before: 10, after: 11, diff: 1, sign: "GAIN", text: "▲ GAIN +1" });
  assert.deepEqual([gain.fp.before, gain.fp.after, gain.fp.diff, gain.fp.sign, gain.fp.text], [300, 312.5, 12.5, "GAIN", "▲ GAIN +12.5 FP"]);
  assert.equal(gain.note, "Historical-rate FP is descriptive, not a calibrated prediction.");
  const loss = cc.impactComparison(complete(-4, -1));
  assert.equal(loss.fp.text, "▼ LOSS −4.0 FP");
  assert.equal(loss.starts.text, "▼ LOSS −1");
  assert.equal(cc.impactComparison(complete(0, 0)).fp.text, "= NO CHANGE 0.0 FP");
  const notEst = cc.impactComparison({ ...complete(5), historical_rate_estimate: { state: "NOT_ESTIMABLE", delta: null } });
  assert.equal(notEst.fp.text, "FP IMPACT NOT ESTIMABLE");
  assert.equal(notEst.fp.sign, "UNKNOWN");
  assert.equal(cc.impactComparison(null).fp.text, "FP IMPACT NOT ESTIMABLE");
  assert.equal(cc.impactComparison({ error: "boom" }).starts.sign, "UNKNOWN");
});

test("V2335-T7: incomplete scenario — no totals, KNOWN DATES ONLY figures, incomplete dates listed, FP not estimable", () => {
  const view = cc.impactComparison(incomplete());
  assert.equal(view.complete, false);
  assert.equal(view.starts.before, null);
  assert.equal(view.starts.after, null);
  assert.match(view.starts.text, /^KNOWN DATES ONLY: \+1 usable start\(s\)/);
  assert.deepEqual(view.incompleteDates, ["2026-12-26"]);
  assert.equal(view.fp.text, "FP IMPACT NOT ESTIMABLE");
  assert.equal(view.fp.diff, null);
  // Even an AVAILABLE estimate never yields a number when the totals are not COMPLETE.
  const sneaky = cc.impactComparison({ ...incomplete(), historical_rate_estimate: { state: "AVAILABLE", baseline: 1, scenario: 9, delta: 8 } });
  assert.equal(sneaky.fp.text, "FP IMPACT NOT ESTIMABLE");
});

// --- 4. Acquisition strategy -------------------------------------------------------------------------------------------
const acq = (over = {}) => ({ state: "available", weekly_add_limit: 4, weekly_adds_used: 1, weekly_adds_remaining: 3, yahoo_week: 9,
  as_of: "2026-12-26T18:00:00Z", source: "yahoo", ...over });

test("V2335-T8: acquisition strategy — current counts; stale or missing -> ACQUISITIONS NEED VERIFICATION with no current remaining", () => {
  const view = cc.acquisitionStrategy(acq(), { nowMs: NOW, readyMove: true });
  assert.deepEqual([view.limit, view.used, view.remaining, view.week], [4, 1, 3, 9]);
  assert.equal(view.verified, true);
  assert.equal(view.costText, "Uses 1 of 3 remaining adds");
  assert.match(view.advice, /ready for Yahoo confirmation/);
  assert.match(cc.acquisitionStrategy(acq(), { nowMs: NOW, readyMove: false }).advice, /preserv/i);
  const stale = cc.acquisitionStrategy(acq({ as_of: "2026-12-20T00:00:00Z" }), { nowMs: NOW, readyMove: true });
  assert.equal(stale.verified, false);
  assert.equal(stale.headline, "ACQUISITIONS NEED VERIFICATION");
  assert.equal(stale.remaining, null);
  assert.equal(stale.costText, "ACQUISITIONS NEED VERIFICATION");
  const missing = cc.acquisitionStrategy(null, { nowMs: NOW });
  assert.equal(missing.headline, "ACQUISITIONS NEED VERIFICATION");
  assert.equal(missing.remaining, null);
  const none = cc.acquisitionStrategy(acq({ weekly_adds_used: 4, weekly_adds_remaining: 0 }), { nowMs: NOW });
  assert.equal(none.limitReached, true);
  assert.doesNotMatch(JSON.stringify([view, stale, missing, none]), /claim time|will be available|waiver clears/i);
});

// --- 5. Best moves -----------------------------------------------------------------------------------------------------
const move = (add, drop, over = {}) => ({ decision: "ADD", add_player: { player_id: add, player_name: `Add ${add}` }, drop_player: { player_id: drop, player_name: `Drop ${drop}` },
  comparison: { explanation: null }, ...over });
const pairRow = (category, add, drop, over = {}) => row(category, { add_id: add, drop_id: drop, add_name: `Add ${add}`, drop_name: `Drop ${drop}`,
  key: `${add}:${drop}`, scenarioKey: `s-${add}-${drop}`, source: "top", ...over });

test("V2335-T9: best moves — ≤3 primary in backend order, ≤3 alternatives, no duplicate pairs, index never labelled FP", () => {
  const moves = [move(201, 105), move(202, 105), move(203, 104), move(204, 103), move(205, 102)];
  const rows = [pairRow("A", 201, 105), pairRow("U", 202, 105), pairRow("U", 203, 104), pairRow("U", 204, 103), pairRow("U", 205, 102),
    pairRow("B", 301, 105, { source: "board", status: "POTENTIAL TARGET — WATCH", blocker: "Backend action WATCH; not a supported transaction pair.", index: 0.42 }),
    pairRow("B", 201, 105, { source: "watch" }), pairRow("C", 401, 101, { blocker: "You marked Drop 101 PROTECTED." })];
  const scenarios = { "s-201-105": { data: complete(12.5) }, "s-202-105": { data: incomplete() } };
  const view = cc.bestMovesView({ moves, rows, scenarios, acquisition: cc.acquisitionStrategy(acq(), { nowMs: NOW, readyMove: true }), rosterChanged: false });
  assert.deepEqual(view.primary.map((card) => card.key), ["201:105", "202:105", "203:104"]);
  assert.equal(view.primary[0].readiness.label, "READY FOR YAHOO CONFIRMATION");
  assert.equal(view.primary[0].impact.fp.text, "▲ GAIN +12.5 FP");
  assert.equal(view.primary[0].cost, "Uses 1 of 3 remaining adds");
  assert.equal(view.primary[1].readiness.label, "CONDITIONAL");
  assert.match(view.primary[1].impact.starts.text, /^KNOWN DATES ONLY/);
  assert.equal(view.primary[1].impact.fp.text, "FP IMPACT NOT ESTIMABLE");
  assert.ok(view.alternatives.length <= 3);
  assert.deepEqual(view.alternatives.map((alt) => alt.key), ["204:103", "205:102", "301:105"]);
  const keys = [...view.primary, ...view.alternatives].map((card) => card.key);
  assert.equal(new Set(keys).size, keys.length);
  assert.ok(view.alternatives.every((alt) => alt.lowerReason && alt.readiness.label));
  assert.doesNotMatch(JSON.stringify(view.alternatives), /0\.42 FP|0\.42 Yahoo FP/);
  assert.equal(view.hold, null);
});

test("V2335-T10: HOLD when no supported positive move; conditional alternatives still listed; acquisitions stale", () => {
  const rows = [pairRow("B", 301, 105, { source: "board" }), pairRow("C", 401, 101)];
  const view = cc.bestMovesView({ moves: [], rows, scenarios: {}, acquisition: cc.acquisitionStrategy(null, { nowMs: NOW }), noMove: { text: "(a) The backend found no beneficial move for this window." } });
  assert.equal(view.primary.length, 0);
  // Fix Round 2 S-6: the internal "(a)" marker is stripped for display.
  assert.deepEqual(view.hold, { label: "HOLD", text: "The backend found no beneficial move for this window." });
  assert.deepEqual(view.alternatives.map((alt) => alt.key), ["301:105"]);
  const flagged = cc.bestMovesView({ moves: [move(201, 105)], rows: [pairRow("C", 201, 105, { status: "BLOCKED: SAVED ROSTER CHANGED" })], scenarios: {},
    acquisition: cc.acquisitionStrategy(acq(), { nowMs: NOW }), rosterChanged: true });
  assert.equal(flagged.primary[0].readiness.label, "BLOCKED");
  const staleAcq = cc.bestMovesView({ moves: [move(201, 105)], rows: [pairRow("A", 201, 105)], scenarios: { "s-201-105": { data: complete(3) } },
    acquisition: cc.acquisitionStrategy(acq({ as_of: null }), { nowMs: NOW }) });
  assert.equal(staleAcq.primary[0].cost, "ACQUISITIONS NEED VERIFICATION");
  assert.notEqual(staleAcq.primary[0].readiness.label, "READY FOR YAHOO CONFIRMATION");
});

// --- 6. Today's Action Center ------------------------------------------------------------------------------------------
const assignment = (id, name, slot, positions, over = {}) => ({ player_id: String(id), player_name: name, slot, eligible_positions: positions,
  yahoo_status: null, status_label: null, status_state: "NO_CURRENT_YAHOO_DESIGNATION", explanation: [], games: [], ...over });
const lineupData = (over = {}) => ({ fantasy_date: TODAY, optimization_status: "EXACT", known_playable_starts: 8,
  recommended_starters: [assignment(101, "Guard One", "PG", ["PG", "G"]), assignment(102, "Wing Two", "SF", ["SF"])],
  recommended_bench: [assignment(103, "Big Three", "BN", ["C"])], suggested_changes: [], ...over });
const saved = (slots) => slots.map(([id, slot, status = null]) => ({ id, roster_position: slot, status, name: `p${id}` }));

test("V2335-T11: action center — at most 3 cards, one per kind, lineup change from saved vs optimized slots", () => {
  const cards = cc.actionCenterCards({ lineup: { data: lineupData() }, today: TODAY, rosterPlayers: saved([[101, "BN"], [102, "SF"], [103, "C"]]),
    rows: [pairRow("A", 201, 105)], scenarios: { "s-201-105": { data: complete(12.5) } }, acquisition: cc.acquisitionStrategy(acq(), { nowMs: NOW, readyMove: true }),
    holdoverRows: [{ player_id: "107", player_name: "Hurt Seven", slot: "IL", holdover: true, il_state: "POSSIBLE_IL_HOLDOVER" }], rosterChanged: false });
  assert.ok(cards.length <= 3);
  assert.deepEqual(cards.map((card) => card.kind), ["LINEUP", "WAIVER MOVE", "INJURY / IL"]);
  assert.equal(cards[0].action, "START Guard One");
  assert.match(cards[0].reason, /PG/);
  assert.equal(cards[0].impact.fp, "FP IMPACT NOT ESTIMABLE");
  assert.equal(cards[1].action, "ADD Add 201 / DROP Drop 105");
  assert.equal(cards[1].impact.fp, "▲ GAIN +12.5 FP");
  assert.equal(cards[1].readiness.label, "READY FOR YAHOO CONFIRMATION");
  assert.equal(cards[1].next, "Confirm in Yahoo");
  assert.equal(cards[2].action, "REVIEW IL: Hurt Seven");
  assert.match(cards[2].reason, /holdover/i);
  assert.doesNotMatch(JSON.stringify(cards), /ACTIVATE|automatic(ally)? (activat|drop)/i);
  for (const card of cards) assert.ok(card.reason.split(/(?<=\.)\s/).length <= 2, card.reason);
});

test("V2335-T12: no manufactured cards — empty data yields only VERIFY lineup + HOLD ROSTER, no IL card", () => {
  const cards = cc.actionCenterCards({ lineup: { data: null, error: "Lineup read failed (502)." }, today: TODAY, rosterPlayers: [], rows: [], scenarios: {},
    acquisition: cc.acquisitionStrategy(null, { nowMs: NOW }), holdoverRows: [], noMove: { text: "(e) The waiver analysis could not be read. This is not evidence that no useful move exists." } });
  assert.deepEqual(cards.map((card) => [card.kind, card.action]), [["LINEUP", "VERIFY LINEUP"], ["WAIVER MOVE", "HOLD ROSTER"]]);
  // Fix Round 2 S-1: the card face is one plain sentence; the raw error text is kept in the collapsed technical details.
  assert.equal(cards[0].reason, "Today's lineup could not be read — see technical details.");
  assert.deepEqual(cards[0].technical, [{ label: "Error", value: "Lineup read failed (502)." }]);
  assert.match(cards[1].reason, /could not be read/);
  assert.equal(cards[1].readiness.label, "HOLD");
  // Lineup all SAME -> LINEUP SET; another date -> VERIFY; INCOMPLETE -> VERIFY.
  const set = cc.actionCenterCards({ lineup: { data: lineupData() }, today: TODAY, rosterPlayers: saved([[101, "PG"], [102, "SF"], [103, "BN"]]), rows: [], scenarios: {} });
  assert.equal(set[0].action, "LINEUP SET — no changes needed");
  const other = cc.actionCenterCards({ lineup: { data: lineupData({ fantasy_date: "2026-12-27" }) }, today: TODAY, rosterPlayers: saved([[101, "PG"]]), rows: [], scenarios: {} });
  assert.equal(other[0].action, "VERIFY LINEUP");
  const inc = cc.actionCenterCards({ lineup: { data: lineupData({ optimization_status: "INCOMPLETE" }) }, today: TODAY, rosterPlayers: saved([[101, "PG"]]), rows: [], scenarios: {} });
  assert.equal(inc[0].action, "VERIFY LINEUP");
  // Roster-changed flag: lineup and move are BLOCKED / not actionable.
  const flagged = cc.actionCenterCards({ lineup: { data: lineupData() }, today: TODAY, rosterPlayers: saved([[101, "BN"]]), rows: [pairRow("C", 201, 105)], scenarios: {}, rosterChanged: true });
  assert.ok(flagged.every((card) => card.readiness.label === "BLOCKED" || card.readiness.label === "HOLD"));
});

test("V2335-T13: waiver card picks A before U; a U card is CONDITIONAL with KNOWN DATES ONLY figures", () => {
  const cards = cc.actionCenterCards({ lineup: { data: null, loading: true }, today: TODAY, rows: [pairRow("U", 202, 105)],
    scenarios: { "s-202-105": { data: incomplete() } }, acquisition: cc.acquisitionStrategy(acq(), { nowMs: NOW }) });
  const waiver = cards.find((card) => card.kind === "WAIVER MOVE");
  assert.equal(waiver.readiness.label, "CONDITIONAL");
  assert.match(waiver.impact.starts, /^KNOWN DATES ONLY/);
  assert.equal(waiver.impact.fp, "FP IMPACT NOT ESTIMABLE");
  const both = cc.actionCenterCards({ lineup: { data: null }, today: TODAY, rows: [pairRow("U", 202, 105), pairRow("A", 201, 104)], scenarios: {},
    acquisition: cc.acquisitionStrategy(acq(), { nowMs: NOW }) });
  assert.equal(both.find((card) => card.kind === "WAIVER MOVE").action, "ADD Add 201 / DROP Drop 104");
});

test("V2335-T14: IL card only on owner-attention cases (injured starter / open IL slot)", () => {
  const injuredStarter = cc.actionCenterCards({ lineup: { data: null }, today: TODAY, rows: [], scenarios: {}, holdoverRows: [],
    rosterPlayers: [{ id: 104, name: "Out Four", roster_position: "PF", status: "O" }] });
  const il = injuredStarter.find((card) => card.kind === "INJURY / IL");
  assert.equal(il.action, "REVIEW IL: Out Four");
  assert.match(il.reason, /\bO\b/);
  const openSlot = cc.actionCenterCards({ lineup: { data: null }, today: TODAY, rows: [], scenarios: {}, holdoverRows: [],
    rosterPlayers: [{ id: 104, name: "Out Four", roster_position: "BN", status: "INJ" }], capacity: { open_injury_slots: 1, injured_players_outside_injury_slots: [104] } });
  assert.match(openSlot.find((card) => card.kind === "INJURY / IL").reason, /IL slot is open/);
  const quiet = cc.actionCenterCards({ lineup: { data: null }, today: TODAY, rows: [], scenarios: {},
    holdoverRows: [{ player_id: "107", player_name: "Healthy IL", slot: "IL", holdover: false, il_state: "CURRENTLY_IL_ELIGIBLE" }],
    rosterPlayers: [{ id: 107, name: "Healthy IL", roster_position: "IL", status: "O" }] });
  assert.equal(quiet.find((card) => card.kind === "INJURY / IL"), undefined);
});

// --- 7. Weekly opportunities -------------------------------------------------------------------------------------------
test("V2335-T15: weekly opportunities — rolling label, missing evidence is never zero, completed dates excluded", () => {
  const day = (date, over = {}) => ({ fantasy_date: date, optimization_status: "QUALIFIED", known_playable_starts: 5, confirmed_open_slot_count: 1,
    unresolved_open_slot_count: 0, known_unstarted_games: 0, known_scheduled_games: 6, players_with_unknown_schedule: 0, value_complete: true,
    known_value_total: 50, benched_players_with_games: [], recommended_starters: [], recommended_bench: [], ...over });
  const plan = { days: [day("2026-12-25", { known_playable_starts: 99 }), day("2026-12-26"), day("2026-12-27", { players_with_unknown_schedule: 2 }), day("2026-12-28")] };
  const view = cc.weeklyOpportunitiesView(plan, { today: TODAY });
  assert.deepEqual(view.groups.map((group) => group.label), ["TODAY", "NEXT 7 DAYS (rolling; Yahoo matchup week not verified)"]);
  const [today, week] = view.groups;
  assert.equal(today.usableStarts, "5 usable start(s)");
  assert.equal(week.usableStarts, "15 usable start(s) known");
  assert.match(week.incomplete.join(" "), /2026-12-27/);
  assert.equal(week.incompleteCount, 5);
  assert.doesNotMatch(week.usableStarts, /99|114/);
  const empty = cc.weeklyOpportunitiesView(null, { today: TODAY });
  assert.ok(empty.groups.every((group) => group.usableStarts === "unknown" && group.confirmedOpen === "unknown" && group.benchConflicts === "unknown"));
});

// --- 8. Roster rows -----------------------------------------------------------------------------------------------------
const baseRow = (id, name, slot, over = {}) => ({ player_id: String(id), player_name: name, positions: "PG, G", recommended_slot: slot, change: "SAME",
  status: "No designation", protection: "UNDECIDED", next_game: "Sat, Dec 26 · vs BOS", usable_starts: 3, unknown_days: 0, window_games: 3, ...over });

test("V2335-T16: roster rows — Out verbatim, VERIFY when the lineup is unavailable, a mismatched slot is never shown", () => {
  const lineup = lineupData({ recommended_starters: [assignment(101, "Guard One", "PG", ["PG", "G"]), assignment(102, "Wing Two", "C", ["SF"])],
    recommended_bench: [assignment(104, "Out Four", "BN", ["PF"], { status_label: "Out", yahoo_status: "O" })] });
  const rows = cc.rosterRowsView({ rows: [baseRow(101, "Guard One", "PG", { change: "START" }), baseRow(102, "Wing Two", "C", { positions: "SF" }),
    baseRow(104, "Out Four", "BN", { status: "Out", positions: "PF", usable_starts: null, unknown_days: null })], lineup, today: TODAY });
  assert.deepEqual(rows.map((r) => r.today.code), ["START", "VERIFY", "BENCH"]);
  assert.equal(rows[0].today.text, "START · PG");
  assert.doesNotMatch(rows[1].today.text, /\bC\b/);
  assert.equal(rows[2].status, "Out");
  assert.equal(rows[2].weekly, "unknown");
  assert.equal(rows[0].weekly, "3 usable start(s)");
  const unavailable = cc.rosterRowsView({ rows: [baseRow(101, "Guard One", "PG")], lineup: lineupData({ optimization_status: "INCOMPLETE" }), today: TODAY });
  assert.equal(unavailable[0].today.code, "VERIFY");
  const none = cc.rosterRowsView({ rows: [{ ...baseRow(101, "Guard One", null), saved_only: true }], lineup: null, today: TODAY });
  assert.equal(none[0].today.code, "VERIFY");
  const partial = cc.rosterRowsView({ rows: [baseRow(101, "Guard One", "PG", { usable_starts: 2, unknown_days: 1 })], lineup, today: TODAY });
  assert.equal(partial[0].weekly, "2 usable start(s) known (+1 day(s) unknown)");
  const il = cc.rosterRowsView({ rows: [baseRow(107, "IL Seven", "IL")], lineup: lineupData({ recommended_bench: [assignment(107, "IL Seven", "IL", ["PG", "IL"])] }), today: TODAY });
  assert.equal(il[0].today.code, "HOLD");
  assert.equal(cc.slotFits("G", ["PG"]), true);
  assert.equal(cc.slotFits("F", ["SF"]), true);
  assert.equal(cc.slotFits("UTIL", ["C"]), true);
  assert.equal(cc.slotFits("C", ["SF"]), false);
  assert.equal(cc.slotFits("PG", []), false);
  // search + sort keys
  const filtered = cc.filterRosterView(rows, "out");
  assert.deepEqual(filtered.map((r) => r.player_name), ["Out Four"]);
  assert.ok(["player_name", "positions", "today_sort", "next_game", "weekly_sort", "status", "protection"].every((key) => key in rows[0]));
});

// --- 9. Page wiring (structure only; behaviour is covered by the Playwright suite) --------------------------------------
test("V2335-T17: page section order and refresh wiring", () => {
  const render = page.slice(page.indexOf("return <main"));
  const order = ["DATA STATUS & REFRESH", "TODAY'S ACTION CENTER", "BEST MOVES THIS WEEK", "MY ROSTER", "WEEKLY OPPORTUNITIES", "ADVANCED ANALYSIS"]
    .map((title) => render.indexOf(`title="${title}"`) >= 0 ? render.indexOf(`title="${title}"`) : render.indexOf(`>${title}<`));
  assert.ok(order.every((index) => index > 0), String(order));
  assert.deepEqual([...order].sort((a, b) => a - b), order);
  assert.equal((render.match(/<table className="[^"]*wpm-roster-table/g) ?? []).length, 1);
  for (const source of [page, toolbar]) assert.doesNotMatch(source, /waivers\/refresh|refreshWaivers|startWaiverRefresh/);
  assert.match(page, /<MatchupRefreshToolbar /);
  assert.match(toolbar, /startMatchupRefresh/);
  assert.match(toolbar, /getMatchupRefresh/);
});
