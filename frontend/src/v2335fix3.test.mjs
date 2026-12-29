// V2.3.3.5 Fix Round 3 — Data Quality Guardian findings DQ-1..DQ-7. SYNTHETIC fixtures; expected strings written by hand.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as cc from "./commandCenter.js";

const toolbar = readFileSync(new URL("./MatchupRefreshToolbar.tsx", import.meta.url), "utf8");
const TODAY = "2026-12-29";
const NOW = Date.parse("2026-12-29T12:00:00Z");

test("FIX3-DQ1: sentence cutting never splits after initials, Jr./Sr./St./vs./No. or inside numbers", () => {
  const blocked = (blocker) => cc.decisionReadiness({ category: "C", blocker, status: "BLOCKED" }).reason;
  assert.equal(blocked("Drop P.J. Washington is PROTECTED. Choose another drop."), "Drop P.J. Washington is PROTECTED.");
  assert.equal(blocked("Drop Jaren Jackson Jr. is PROTECTED. Choose another drop."), "Drop Jaren Jackson Jr. is PROTECTED.");
  assert.equal(blocked("Gain is 1.5 starts vs. the No. 2 option at St. Louis. Second."), "Gain is 1.5 starts vs. the No. 2 option at St. Louis.");
  assert.equal(blocked("Sr. guard Gary Payton Sr. is out. Next."), "Sr. guard Gary Payton Sr. is out.");
  assert.equal(cc.firstSentences("One. Two. Three.", 2), "One. Two.");
  assert.equal(cc.firstSentences("Ends here! Next?", 1), "Ends here!");
});

test("FIX3-DQ2: a plain evidence item never drops a detailed one; plain duplicates merge into the detailed entry", () => {
  assert.deepEqual(cc.dedupeEvidence(["Yahoo roster", "Yahoo roster: stale (as of T)"]), ["Yahoo roster: stale (as of T)"]);
  assert.deepEqual(cc.dedupeEvidence(["Yahoo roster: stale (as of T)", "Yahoo roster"]), ["Yahoo roster: stale (as of T)"]);
  assert.deepEqual(cc.dedupeEvidence(["Yahoo roster", "Yahoo roster"]), ["Yahoo roster"]);
  assert.deepEqual(cc.dedupeEvidence(["NBA schedule", "Yahoo roster: stale (as of T)", "Yahoo roster: partial (as of T)"]),
    ["NBA schedule", "Yahoo roster: stale; partial (as of T)"]);
});

const waiverOf = (noMove) => cc.actionCenterCards({ lineup: { data: null }, today: TODAY, rows: [], scenarios: {}, rosterPlayers: [], noMove })
  .find((card) => card.kind === "WAIVER MOVE");

test("FIX3-DQ3: when the engine could NOT evaluate pairs (structured noMove.code) the card is MOVES NOT EVALUATED, never HOLD / no move needed", () => {
  for (const code of ["ENGINE_COULD_NOT_EVALUATE", "API_FAILED"]) {
    const card = waiverOf({ code, text: "(c) The waiver engine could not evaluate add/drop pairs (roster capacity or evidence is insufficient)." });
    assert.equal(card.action, "MOVES NOT EVALUATED", code);
    assert.equal(card.readiness.code, "BLOCKED", code);
    assert.notEqual(card.next, "No move needed now");
    assert.doesNotMatch(`${card.action} ${card.next} ${card.reason}`, /HOLD ROSTER|No move needed/);
  }
  assert.equal(waiverOf({ code: "ENGINE_COULD_NOT_EVALUATE", text: "x" }).next, "Refresh Yahoo, then recheck Best Moves");
  assert.equal(waiverOf({ code: "API_FAILED", text: "x" }).next, "Use RECALCULATE, then recheck Best Moves");
  // Pairs evaluated, none qualified: HOLD ROSTER / No move needed now is kept.
  // Fix Round 4 R1: NO_VERIFIED_AVAILABLE_PLAYERS moved out of this list (pairs could not be formed; see FIX4-R1).
  for (const code of ["NO_BENEFICIAL_MOVE", "NONE_PASSED_ELIGIBILITY"]) {
    const card = waiverOf({ code, text: "(a) The backend found no beneficial move for this window." });
    assert.equal(card.action, "HOLD ROSTER", code);
    assert.equal(card.next, "No move needed now", code);
    assert.equal(card.readiness.code, "HOLD", code);
  }
});

test("FIX3-DQ4: a FAILED refresh never claims 'no data changed'; it says data may have changed (backend message kept)", () => {
  const failed = cc.jobResultView({ state: "FAILED", active: false, message: "Yahoo stage failed: HTTP 502.", stages: [{ stage: "yahoo_league", label: "Yahoo league", state: "FAILED" }] });
  assert.equal(failed.text, "Refresh failed — reload before relying on the data; each stage below says what was kept"); // Fix Round 1 F2 wording
  assert.doesNotMatch(failed.text, /may have changed/);
  assert.equal(failed.detail, "Yahoo stage failed: HTTP 502.");
  assert.doesNotMatch(failed.text, /no data changed/i);
});

test("FIX3-DQ5: each source carries a one-line backend detail and labels persisted evidence as 'last saved import'", () => {
  const long = `NBA coverage PARTIAL: ${"game logs missing for some players; ".repeat(8)}`;
  const view = cc.refreshToolbarView({ sources: [
    { source: "YAHOO", readiness: "CURRENT", last_success_at: "2026-12-28T11:35:12Z", last_success_source: "persisted_evidence", detail: null },
    { source: "NBA", readiness: "PARTIAL", last_success_at: "2026-12-28T11:54:00Z", last_success_source: "refresh_job", detail: long },
    { source: "NBA", readiness: "CURRENT", last_success_at: null, last_success_source: null, detail: "Line one\nline two" },
  ], controls: { enabled: false, available: false, blocked_code: "REFRESH_CONTROLS_DISABLED" } }, NOW);
  const [yahoo, nba, other] = view.sources;
  assert.equal(yahoo.timeLabel, "last saved import");
  assert.equal(nba.timeLabel, "last refresh");
  assert.equal(other.timeLabel, "last success");
  assert.equal(yahoo.detailShort, null);
  assert.ok(nba.detailShort.length <= 120 && nba.detailShort.endsWith("…"), nba.detailShort);
  assert.equal(nba.detailFull, long.trim());
  assert.equal(other.detailShort, "Line one line two");
  assert.match(toolbar, /source\.timeLabel/);
  assert.match(toolbar, /source\.detailShort/);
});

test("FIX3-DQ6: displayText strips only the internal lower-case markers, never status-like prefixes", () => {
  assert.equal(cc.displayText("(c) The waiver engine could not evaluate."), "The waiver engine could not evaluate.");
  assert.equal(cc.displayText("(a) The backend found no beneficial move."), "The backend found no beneficial move.");
  assert.equal(cc.displayText("(O) Stephen Curry is out."), "(O) Stephen Curry is out.");
  assert.equal(cc.displayText("(C) Center slot."), "(C) Center slot.");
  assert.equal(cc.displayText("(z) Not an internal marker."), "(z) Not an internal marker.");
});

test("FIX3-DQ7: missing unknown_days and missing open-slot counts render as unknown, never 0", () => {
  const rows = cc.rosterRowsView({ rows: [{ player_id: "1", player_name: "A", positions: "PG", recommended_slot: "PG", change: "SAME", usable_starts: 3 },
    { player_id: "2", player_name: "B", positions: "PG", recommended_slot: "PG", change: "SAME", usable_starts: 0, unknown_days: null }], lineup: null, today: TODAY });
  assert.equal(rows[0].weekly, "unknown");
  assert.equal(rows[1].weekly, "unknown");
  const day = (date, over = {}) => ({ fantasy_date: date, optimization_status: "QUALIFIED", known_playable_starts: 5, confirmed_open_slot_count: 1,
    unresolved_open_slot_count: 0, players_with_unknown_schedule: 0, value_complete: true, known_value_total: 50, benched_players_with_games: [], ...over });
  const plan = { days: [day(TODAY, { confirmed_open_slot_count: undefined, unresolved_open_slot_count: null })] };
  const [today] = cc.weeklyOpportunitiesView(plan, { today: TODAY }).groups;
  assert.equal(today.confirmedOpen, "unknown");
  assert.equal(today.unresolvedOpen, "unknown");
  const [known] = cc.weeklyOpportunitiesView({ days: [day(TODAY)] }, { today: TODAY }).groups;
  assert.equal(known.confirmedOpen, "1");
  assert.equal(known.unresolvedOpen, "0");
});

// ---- V2.3.3.5 Fix Round 4 (DQ re-review Low findings R1..R3). SYNTHETIC fixtures. ----
test("FIX4-R1: YAHOO_CHECK_REQUIRED and NO_VERIFIED_AVAILABLE_PLAYERS never say HOLD ROSTER / No move needed now", () => {
  const yahoo = waiverOf({ code: "YAHOO_CHECK_REQUIRED", text: "(f) Model-supported pairs exist, but Yahoo transaction eligibility is not verified." });
  assert.equal(yahoo.action, "VERIFY IN YAHOO");
  assert.equal(yahoo.readiness.code, "CONDITIONAL");
  assert.equal(yahoo.next, "Verify transaction eligibility in Yahoo, then recheck Best Moves");
  assert.equal(yahoo.impact.starts, "Not verified");
  const pool = waiverOf({ code: "NO_VERIFIED_AVAILABLE_PLAYERS", text: "(d) No verified available players were found in the saved player pool." });
  assert.equal(pool.action, "NO VERIFIED ADDS");
  assert.equal(pool.readiness.code, "CONDITIONAL");
  assert.equal(pool.next, "Recheck after the next Yahoo player refresh");
  for (const card of [yahoo, pool]) {
    assert.doesNotMatch(`${card.action} ${card.next} ${card.impact.starts}`, /HOLD ROSTER|No move needed|No change/);
    assert.notEqual(card.readiness.code, "HOLD");
  }
  // The roster-changed flag still wins (BLOCKED, reconcile first).
  const flagged = cc.actionCenterCards({ lineup: { data: null }, today: TODAY, rows: [], scenarios: {}, rosterPlayers: [], rosterChanged: true,
    noMove: { code: "YAHOO_CHECK_REQUIRED", text: "x" } }).find((card) => card.kind === "WAIVER MOVE");
  assert.equal(flagged.readiness.code, "BLOCKED");
  // Evaluated-none-qualified codes keep HOLD ROSTER / No move needed now.
  assert.equal(waiverOf({ code: "NO_BENEFICIAL_MOVE", text: "x" }).action, "HOLD ROSTER");
});

test("FIX4-R2: failed/partial refresh details drop a backend 'No data was changed' sentence but keep the stage detail", () => {
  const stages = [{ stage: "nba_schedule", label: "NBA schedule", state: "FAILED" }];
  const failed = cc.jobResultView({ state: "FAILED", message: "NBA schedule failed: HTTP 502. No data was changed.", stages });
  assert.equal(failed.detail, "NBA schedule failed: HTTP 502.");
  const partial = cc.jobResultView({ state: "PARTIAL_FAILURE", message: "Yahoo saved. No data was changed for NBA. NBA schedule failed.", stages });
  assert.equal(partial.detail, "Yahoo saved. NBA schedule failed.");
  const only = cc.jobResultView({ state: "FAILED", message: "No data was changed.", stages });
  assert.equal(only.detail, null);
  for (const view of [failed, partial, only]) assert.doesNotMatch(`${view.text} ${view.detail ?? ""}`, /no data (was )?changed/i);
  assert.equal(cc.jobResultView({ state: "FAILED", message: "Yahoo league failed: HTTP 401.", stages }).detail, "Yahoo league failed: HTTP 401.");
});

test("FIX4-R3: Best Moves header leads with NOT EVALUATED / VERIFY IN YAHOO for those codes; HOLD only for evaluated-none-qualified", () => {
  const header = (code, text) => cc.bestMovesHeader({ view: cc.bestMovesView({ moves: [], rows: [], noMove: { code, text } }) });
  const engine = header("ENGINE_COULD_NOT_EVALUATE", "(c) The waiver engine could not evaluate add/drop pairs (roster capacity or evidence is insufficient).");
  assert.match(engine.notice, /^NOT EVALUATED — The waiver engine could not evaluate/);
  assert.equal(engine.code, "BLOCKED");
  assert.match(header("API_FAILED", "(e) The waiver analysis could not be read.").notice, /^NOT EVALUATED — The waiver analysis could not be read/);
  const yahoo = header("YAHOO_CHECK_REQUIRED", "(f) Model-supported pairs exist, but Yahoo transaction eligibility is not verified.");
  assert.match(yahoo.notice, /^VERIFY IN YAHOO — Model-supported pairs exist/);
  assert.equal(yahoo.code, "CONDITIONAL");
  assert.match(header("NO_VERIFIED_AVAILABLE_PLAYERS", "(d) No verified available players were found.").notice, /^NO VERIFIED ADDS — /);
  assert.match(header("NO_BENEFICIAL_MOVE", "(a) The backend found no beneficial move for this window.").notice, /^HOLD — The backend found no beneficial move/);
  for (const code of ["ENGINE_COULD_NOT_EVALUATE", "API_FAILED", "YAHOO_CHECK_REQUIRED"]) assert.doesNotMatch(header(code, "x").notice, /^HOLD/);
  // Roster flag still BLOCKED first.
  const flagged = cc.bestMovesHeader({ view: cc.bestMovesView({ moves: [], rows: [], noMove: { code: "YAHOO_CHECK_REQUIRED", text: "x" } }), rosterChanged: true });
  assert.match(flagged.notice, /^BLOCKED — /);
});
