// V2.3 — Hybrid Dashboard presentation helpers and page structure. Synthetic fixtures only (no real league data).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as dash from "./matchupDashboard.js";
import * as view from "./matchupView.js";

const page = readFileSync(new URL("./DailyMatchupCommandCenter.tsx", import.meta.url), "utf8");
const css = readFileSync(new URL("./styles.css", import.meta.url), "utf8");

const scenarioOk = (startsDelta = 1, fpDelta = 12.5) => ({ window_start: "2026-12-26",
  totals: { state: "COMPLETE", baseline_usable_starts: 10, scenario_usable_starts: 10 + startsDelta, usable_starts_delta: startsDelta,
    scheduled_games_delta: 1, add_usable_starts: 2, drop_usable_starts: 1, incomplete_dates: [], reasons: [] },
  historical_rate_estimate: { state: "AVAILABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", delta: fpDelta, reasons: [] } });
const scenarioNoFp = () => ({ ...scenarioOk(), historical_rate_estimate: { state: "NOT_ESTIMABLE", delta: null, reasons: ["Synthetic: value incomplete."] } });
const move = { add_player: { player_id: 201, player_name: "Synthetic Add" }, drop_player: { player_id: 103, player_name: "Synthetic Drop" }, decision: "ADD",
  comparison: { explanation: { primary_reason: "Synthetic production lead" } }, reasons: [], limitations: [] };
const row = (category, extra = {}) => ({ category, status: `${category} synthetic status`, unblock: `Synthetic unblock ${category}`, next_check: "Synthetic next",
  why: "Synthetic row why", add_name: "Synthetic Add", drop_name: "Synthetic Drop", ...extra });

test("[owner UX-01/UX-02] (was UX-02): the default window is NEXT 7 DAYS; ?window= deep links accept only known ids", () => {
  assert.equal(dash.DEFAULT_WINDOW, "next_7_days");
  assert.equal(dash.initialWindow(""), "next_7_days");
  assert.equal(dash.initialWindow(undefined), "next_7_days");
  assert.equal(dash.initialWindow("?window=this_week"), "this_week");
  assert.equal(dash.initialWindow("?window=today"), "today");
  assert.equal(dash.initialWindow("?window=drop_everyone"), "next_7_days");
  assert.match(page, /initialWindow\(/, "the page reads its initial window from the helper");
  assert.doesNotMatch(page, /useState<AnalysisWindowId>\("this_week"\)/, "this_week is no longer the default");
});

test("[owner UX-04/UX-05] (was UX-08): 3 compact move cards initially, 5 after expanding, never more than the backend list", () => {
  assert.equal(dash.visibleMoveCount(6, false), 3);
  assert.equal(dash.visibleMoveCount(6, true), 5);
  assert.equal(dash.visibleMoveCount(2, false), 2);
  assert.equal(dash.visibleMoveCount(0, true), 0);
  assert.equal(dash.visibleMoveCount(Number.NaN, true), 0);
});

test("[owner UX-09] (was UX-09/UX-12): status mapping is text + tone; Yahoo-check rows are never Supported", () => {
  const actionable = { actionable: true, reason: null };
  const blocked = { actionable: false, reason: "Synthetic gate" };
  assert.equal(dash.moveStatus({ row: row("A"), gate: actionable }).label, "Supported");
  assert.equal(dash.moveStatus({ row: row("H"), gate: actionable }).label, "Yahoo Check Required", "H never Supported even if a gate says actionable");
  assert.equal(dash.moveStatus({ row: row("H"), gate: blocked }).label, "Yahoo Check Required");
  assert.equal(dash.moveStatus({ row: row("B"), gate: blocked }).label, "Watch");
  assert.equal(dash.moveStatus({ row: row("B", { status: "LINEUP CHECK NOT VERIFIED — backend ADD" }), gate: blocked }).label, "Unavailable");
  assert.equal(dash.moveStatus({ row: row("C"), gate: blocked }).label, "Blocked");
  assert.equal(dash.moveStatus({ row: row("A"), gate: blocked }).label, "Blocked", "an A row whose card gate fails is Blocked, not Supported");
  assert.equal(dash.moveStatus({ row: null, gate: actionable }).label, "Unavailable");
  const tones = new Set(Object.values(dash.MOVE_STATUS).map((status) => status.tone));
  assert.equal(tones.size, 6, "V2.3.3.4 adds the distinct 'unverified' tone for MODEL_ONLY (Category U)");
  for (const status of Object.values(dash.MOVE_STATUS)) assert.ok(status.label.length > 3, "every status has text");
});

test("[owner UX-08] (was UX-10/UX-11): primary = verified usable-start change; secondary FP only when provided (never zero-filled)", () => {
  const supported = dash.moveCardView({ move, row: row("A"), scenario: scenarioOk(), gate: { actionable: true, reason: null } });
  assert.equal(supported.primary.text, "+1 usable start(s) (10 → 11)");
  assert.equal(supported.primary.verified, true);
  assert.equal(supported.secondary.available, true);
  assert.equal(supported.secondary.text, "+12.5 Yahoo FP");
  assert.match(supported.secondary.label, /historical-rate estimate, not a projection/);
  const noFp = dash.moveCardView({ move, row: row("A"), scenario: scenarioNoFp(), gate: { actionable: true, reason: null } });
  assert.equal(noFp.secondary.available, false);
  assert.doesNotMatch(noFp.secondary.text, /\b0(\.0)?\b/, "an unavailable estimate is never shown as 0");
  const failed = dash.moveCardView({ move, row: row("C"), scenario: { error: "Synthetic: busy" }, gate: { actionable: false, reason: "x" } });
  assert.equal(failed.primary.verified, false);
  assert.equal(failed.primary.text, "Usable starts not verified");
  assert.equal(failed.secondary.available, false);
  const pending = dash.moveCardView({ move, row: row("B", { status: "LINEUP CHECK NOT VERIFIED — backend ADD" }), scenario: null, pending: true, gate: { actionable: false, reason: "x" } });
  assert.equal(pending.primary.text, "Checking usable starts…");
  assert.equal(pending.status.label, "Unavailable");
  const negative = dash.moveCardView({ move, row: row("A"), scenario: scenarioOk(-1, -18), gate: { actionable: false, reason: "Synthetic conflict" } });
  assert.equal(negative.secondary.text, "−18.0 Yahoo FP");
});

test("[owner UX-07/UX-10] (was UX-13/UX-14): WHY and NEXT STEP are one line from backend text; Yahoo-check cards carry a short badge", () => {
  const supported = dash.moveCardView({ move, row: row("A"), scenario: scenarioOk(), gate: { actionable: true, reason: null } });
  assert.equal(supported.why, "Synthetic production lead");
  assert.match(supported.nextStep, /make the move yourself in Yahoo/);
  assert.equal(supported.badge, null);
  assert.equal(supported.actionable, true);
  const yahoo = dash.moveCardView({ move, row: row("H"), scenario: scenarioOk(), gate: { actionable: false, reason: "x" } });
  assert.equal(yahoo.badge, "IL / Yahoo check");
  assert.equal(yahoo.nextStep, "Synthetic unblock H");
  assert.equal(yahoo.actionable, false);
  assert.equal(yahoo.classification, "H synthetic status", "the exact backend classification is kept for the details");
  for (const card of [supported, yahoo]) {
    assert.doesNotMatch(`${card.why} ${card.nextStep}`, /\n/);
    assert.doesNotMatch(`${card.why} ${card.nextStep} ${card.secondary.label ?? ""}`, /allowed|legal|guarantee|projected|will play|safe until|risk-free/i);
  }
});

const day = (date, status = "EXACT", extra = {}) => ({ fantasy_date: date, optimization_status: status, ...extra });

test("[owner UX-19] (was UX-05): daily INCOMPLETE lineup = unavailable; multi-day windows are partial unless every day is incomplete", () => {
  const daily = dash.windowLineupState({ daily: true, lineup: { optimization_status: "INCOMPLETE", fantasy_date: "2026-12-27" } });
  assert.equal(daily.available, false);
  assert.equal(daily.state, "UNAVAILABLE");
  assert.equal(daily.reasons.length, 1);
  assert.equal(dash.windowLineupState({ daily: true, lineup: { optimization_status: "QUALIFIED" } }).available, true);
  const dates = ["2026-12-27", "2026-12-28", "2026-12-29"];
  const partial = dash.windowLineupState({ planDays: [day(dates[0], "INCOMPLETE"), day(dates[1]), day(dates[2])], dates });
  assert.equal(partial.state, "PARTIAL");
  assert.deepEqual(partial.unavailableDays, ["2026-12-27"]);
  const none = dash.windowLineupState({ planDays: dates.map((date) => day(date, "INCOMPLETE")), dates });
  assert.equal(none.state, "UNAVAILABLE");
  const missing = dash.windowLineupState({ planDays: [day(dates[0])], dates });
  assert.equal(missing.state, "PARTIAL");
  assert.equal(dash.windowLineupState({ planDays: null, dates }).state, "NOT_LOADED");
  assert.equal(dash.LINEUP_UNAVAILABLE_TEXT, "Lineup recommendation unavailable. Some schedule or player information needs verification.");
});

test("[owner UX-03/UX-08] (was UX-04/UX-27): summary cards never show unknown as zero", () => {
  assert.equal(dash.lineupOpportunityCard(null, null).value, "Not available");
  assert.equal(dash.benchConflictCard(null).value, "Not available");
  assert.equal(dash.benchConflictCard({ days: 0, bench_conflicts: [], gaps: [] }).count, null);
  const summary = view.opportunitySummary([
    { fantasy_date: "2026-12-26", known_playable_starts: 5, confirmed_open_slot_count: 1, unresolved_open_slot_count: 0, players_with_unknown_schedule: 1,
      benched_players_with_games: [{ player_name: "Synthetic Bench", known_scheduled_games: 1 }] },
  ], ["2026-12-26", "2026-12-27"]);
  const card = dash.lineupOpportunityCard(summary, { state: "PARTIAL" });
  assert.match(card.value, /^5 usable start\(s\) known$/);
  assert.match(card.detail, /partial evidence/);
  const bench = dash.benchConflictCard(summary);
  assert.equal(bench.count, 1);
  assert.match(bench.value, /partial evidence/);
  assert.equal(dash.lineupOpportunityCard(summary, { state: "UNAVAILABLE" }).value, "Unavailable");
  // Live-preview finding: an unavailable window must not show "0 known" bench conflicts (unknown is not zero).
  assert.equal(dash.benchConflictCard(summary, { state: "UNAVAILABLE" }).value, "Unavailable");
  assert.equal(dash.benchConflictCard(summary, { state: "UNAVAILABLE" }).count, null);
  const notVerified = dash.acquisitionCard({ state: "missing", weekly_adds_used: null, weekly_adds_remaining: null, yahoo_week: null }, { state: "NOT_VERIFIED" });
  assert.equal(notVerified.value, "Not verified");
  assert.equal(notVerified.week, "Yahoo week not reported");
  assert.equal(dash.acquisitionCard(null, null).value, "Not verified");
});

test("[owner UX-03] (was UX-04): WEEKLY ACQUISITIONS shows used/remaining, Yahoo week, source and timestamp", () => {
  const context = { state: "available", source: "Synthetic league teams resource", as_of: "2026-12-26T15:16:44Z", weekly_adds_used: 1,
    weekly_adds_remaining: 3, weekly_add_limit: 4, yahoo_week: 9 };
  const card = dash.acquisitionCard(context, view.acquisitionView(context, "next_7_days", new Date("2026-12-26T20:00:00Z")));
  assert.equal(card.value, "1 of 4 used · 3 remaining");
  assert.equal(card.week, "Yahoo week 9");
  assert.equal(card.source, "Synthetic league teams resource");
  assert.match(card.asOf, /Dec 26, 2026/);
  const stale = dash.acquisitionCard(context, view.acquisitionView(context, "next_7_days", new Date("2026-12-28T20:00:00Z")));
  assert.match(stale.value, /^STALE — /);
});

test("[owner UX-03/UX-19] (was UX-06): DATA CONFIDENCE combines completeness, window lineup state and acquisition freshness", () => {
  const ok = { state: "AVAILABLE", reasons: [] };
  assert.equal(dash.dataConfidence({ lineupState: ok, completeness: { state: "COMPLETE" }, summary: { gaps: [] }, acquisitionState: "AVAILABLE" }).label, "Complete");
  assert.equal(dash.dataConfidence({ lineupState: ok, completeness: { state: "COMPLETE" }, summary: { gaps: [] }, acquisitionState: "AVAILABLE", qualified: true }).label, "Qualified");
  const partial = dash.dataConfidence({ lineupState: { state: "PARTIAL", reasons: ["Dec 27: lineup INCOMPLETE"] }, completeness: { state: "COMPLETE" },
    summary: { gaps: ["2026-12-27: plan INCOMPLETE — required evidence is unknown.", "2026-12-28: 1 player(s) with unknown schedule."] }, acquisitionState: "AVAILABLE" });
  assert.equal(partial.label, "Partial");
  assert.equal(partial.reasons.length, 2, "plan-INCOMPLETE gaps are not repeated");
  assert.equal(dash.dataConfidence({ lineupState: ok, completeness: { state: "COMPLETE" }, acquisitionState: "STALE" }).label, "Stale");
  assert.equal(dash.dataConfidence({ lineupState: { state: "UNAVAILABLE", reasons: ["x"] }, completeness: { state: "COMPLETE" } }).label, "Unavailable");
  assert.equal(dash.dataConfidence({}).label, "Unavailable");
  assert.ok(dash.dataConfidence({ lineupState: ok, completeness: undefined }).reasons.includes("Schedule completeness not reported."));
});

test("[owner UX-20] (was UX-18): GAME column uses the backend tip_off_utc in Pacific time and never invents a time", () => {
  assert.equal(dash.tipOffPacific({ tip_off_utc: "2026-12-29T02:00:00Z" }), "6:00 PM PT");
  assert.equal(dash.tipOffPacific({ tip_off_utc: null }), null);
  assert.equal(dash.tipOffPacific({ tip_off_utc: "garbage" }), null);
  const text = dash.rosterGameText({ games: [{ game_date: "2026-12-28", opponent: "PHX", home_away: "AWAY", status_label: "9:00 pm ET", tip_off_utc: "2026-12-29T02:00:00Z" }] });
  assert.equal(text, "@ PHX · 6:00 PM PT");
  const final = dash.rosterGameText({ games: [{ game_date: "2026-12-28", opponent: "PHX", home_away: "HOME", status_label: "Final", tip_off_utc: "2026-12-29T02:00:00Z" }] });
  assert.equal(final, "vs PHX · Final");
  const etOnly = dash.rosterGameText({ games: [{ game_date: "2026-12-28", opponent: "PHX", home_away: "HOME", status_label: "7:00 pm ET" }] });
  assert.equal(etOnly, "vs PHX · 7:00 pm ET (source label)", "an ET source label is never relabelled as Pacific");
  assert.equal(dash.rosterGameText({ games: [{ opponent: "PHX", home_away: "HOME" }] }), "vs PHX · tip-off not reported");
  assert.equal(dash.rosterGameText({ games: [] }), null);
  assert.equal(dash.rosterGameText({ games: null }), null);
});

test("[owner UX-21] (was UX-19): saved Yahoo slot and conditional recommended slot are distinguished", () => {
  assert.deepEqual(dash.lineupCellText({ available: false, recommendedSlot: "PG", savedSlot: "BN" }), { text: "UNAVAILABLE", detail: null },
    "an unavailable recommendation never shows a slot");
  assert.deepEqual(dash.lineupCellText({ available: true, recommendedSlot: "PG", savedSlot: "PG" }), { text: "START PG", detail: "same as saved Yahoo slot" });
  assert.deepEqual(dash.lineupCellText({ available: true, recommendedSlot: "PG", savedSlot: "BN" }), { text: "START PG", detail: "conditional; saved BN" });
  assert.equal(dash.lineupCellText({ available: true, recommendedSlot: "BN", savedSlot: null }).text, "BENCH");
  assert.equal(dash.lineupCellText({ available: true, recommendedSlot: "IL+", savedSlot: "IL+" }).text, "IL");
  assert.equal(dash.lineupCellText({ available: true, recommendedSlot: null, savedSlot: "PG" }).text, "Not in plan");
});

test("[owner UX-03/UX-06/UX-11/UX-17/UX-18] (was UX-01/UX-07/UX-16/UX-22/UX-23): page structure — dashboard, best moves, one roster table, IL strategy, collapsed advanced", () => {
  // V2.3.3.5: MY FANTASY DASHBOARD became DATA STATUS & REFRESH (+ TODAY'S ACTION CENTER); IL strategy lives in ADVANCED ANALYSIS.
  for (const title of ["DATA STATUS & REFRESH", "TODAY'S ACTION CENTER", "BEST MOVES THIS WEEK", "MY ROSTER", "WEEKLY OPPORTUNITIES", "INJURED LIST STRATEGY", "ADVANCED ANALYSIS"]) {
    assert.match(page, new RegExp(title), `${title} present`);
  }
  for (const card of ["LINEUP OPPORTUNITIES", "BENCH CONFLICTS", "WEEKLY ACQUISITIONS", "DATA CONFIDENCE"]) assert.match(page, new RegExp(card));
  assert.match(page, /VIEW ALL OPPORTUNITIES/);
  assert.match(page, /VIEW MISSING INFORMATION/);
  assert.match(page, /VIEW IL DETAILS/);
  assert.match(page, /MANAGE IL STRATEGY/);
  assert.match(page, /LINEUP_UNAVAILABLE_TEXT/);
  // One primary roster table: the V1 "My daily lineup" duplicate is gone.
  assert.doesNotMatch(page, /My daily lineup for/);
  assert.equal((page.match(/My roster and lineup — /g) ?? []).length, 1);
  // Advanced stays lazy.
  assert.match(page, /advancedOpen &&/);
  // V2.3.3.5 roster columns (Yahoo slot, FP/G, lineup and action moved into each row's details).
  for (const column of ["PLAYER", "POSITION", "TODAY", "NEXT GAME", "WEEKLY OPPORTUNITY", "STATUS", "PROTECTION"]) assert.match(page, new RegExp(`label: "${column}"`));
  for (const column of ["YAHOO SLOT", "GAME \\(PT\\)", "LINEUP", "ACTION"]) assert.doesNotMatch(page, new RegExp(`label: "${column}"`));
});

test("[owner UX-28] (was UX-26): V2.3 styles are scoped (v23- prefix) so the Waiver Center does not change", () => {
  assert.match(css, /\.v23-status-supported/);
  assert.match(css, /\.v23-status-yahoo/);
  assert.match(css, /\.v23-status-watch/);
  assert.match(css, /\.v23-status-blocked/);
  assert.match(css, /\.v23-status-unavailable/);
  const v23Rules = css.replace(/\/\*[\s\S]*?\*\//g, "").split("}").filter((rule) => /v23-/.test(rule));
  for (const rule of v23Rules) {
    const parts = rule.split("{");
    if (parts.length < 2) continue;
    const selector = parts[parts.length - 2].trim();
    for (const one of selector.split(",").map((item) => item.trim()).filter(Boolean)) {
      assert.match(one, /^\.v23-page\b/, `unscoped V2.3 selector: ${one}`);
    }
  }
});

test("[owner UX-24 + wording rules] (was UX-28): no banned wording in the new helper module", () => {
  // V2.3.1: matchupReliability.js is held to the same wording rules.
  for (const file of ["./matchupDashboard.js", "./matchupReliability.js"]) {
  const source = readFileSync(new URL(file, import.meta.url), "utf8").replace(/^\s*\/\/.*$/gm, "");
  assert.doesNotMatch(source, /\ballowed\b|\blegal\b|yahoo permits|safe until|will play|verified il holdover|risk-free|safe drop|no downside|probabilit|no long-term cost|guaranteed|\bprojected\b/i);
  }
});

// ---- V2.3 Fix Round 1 (data-quality review M1/M2/m1–m6/n1 and QA D-01..D-05). Synthetic fixtures only. -------------
const dayRow = (id, extra = {}) => ({ player_id: id, player_name: `Synthetic ${id}`, slot: "BN", schedule_state: "COMPLETE", known_scheduled_games: 1,
  games: [{ game_date: "2026-12-28", opponent: "PHX", home_away: "AWAY", status_label: "9:00 pm ET", tip_off_utc: "2026-12-29T02:00:00Z" }], ...extra });

test("[FR1 M1] a listed team game is never called a verified game (STALE, unknown count, Yahoo O)", () => {
  const stale = dayRow(7, { schedule_state: "STALE", known_scheduled_games: null, yahoo_status: "O" });
  const lineup = { fantasy_date: "2026-12-27", recommended_starters: [], recommended_bench: [{ ...stale, games: [] }] };
  const plan = { days: [{ fantasy_date: "2026-12-28", recommended_starters: [], recommended_bench: [stale] }] };
  const next = dash.nextGameView({ lineup, plan, playerId: "7" });
  assert.equal(next.verified, false);
  assert.equal(next.label, "Next team game listed (status O; participation not established)");
  assert.doesNotMatch(`${next.label} ${next.text}`, /verified/i);
  assert.match(next.text, /Mon, Dec 28, 2026 · @ PHX · 6:00 PM PT/, "m5: Pacific time from tip_off_utc");
});

test("[FR1b] an unavailable-type Yahoo status is never a verified game even on a COMPLETE row with a known game", () => {
  for (const status of ["O", "INJ", "OUT", "SUSP", "NA", " o ", "out"]) {
    const row = dayRow(11, { schedule_state: "COMPLETE", known_scheduled_games: 1, yahoo_status: status });
    const plan = { days: [{ fantasy_date: "2026-12-28", recommended_starters: [], recommended_bench: [row] }] };
    const next = dash.nextGameView({ lineup: { fantasy_date: "2026-12-27", recommended_starters: [], recommended_bench: [] }, plan, playerId: 11 });
    assert.equal(next.verified, false, status);
    assert.equal(next.label, `Next team game listed (status ${status.trim().toUpperCase()}; participation not established)`, status);
    assert.doesNotMatch(`${next.label} ${next.text}`, /verified/i, status);
  }
  // Same COMPLETE row with no unavailable-type status keeps the verified wording (GTD/DTD and no status are not in the list).
  for (const status of [null, "GTD", "DTD"]) {
    const row = dayRow(12, { schedule_state: "COMPLETE", known_scheduled_games: 1, yahoo_status: status });
    const plan = { days: [{ fantasy_date: "2026-12-28", recommended_starters: [row], recommended_bench: [] }] };
    assert.equal(dash.nextGameView({ lineup: null, plan, playerId: 12 }).label, "Next verified game", String(status));
  }
  // No-plan fallback with status O also names the status and never says verified.
  const noPlan = dash.nextGameView({ lineup: { fantasy_date: "2026-12-28", recommended_starters: [dayRow(13, { yahoo_status: "O" })], recommended_bench: [] }, plan: null, playerId: 13 });
  assert.equal(noPlan.label, "Next game listed (status O; participation not established)");
});

test("[FR1 M1] verified wording only for COMPLETE/QUALIFIED with known_scheduled_games > 0; no-plan fallback is 'Next game listed'", () => {
  const ok = dayRow(8, { schedule_state: "QUALIFIED", known_scheduled_games: 1 });
  const plan = { days: [{ fantasy_date: "2026-12-28", recommended_starters: [ok], recommended_bench: [] }] };
  const verified = dash.nextGameView({ lineup: { fantasy_date: "2026-12-27", recommended_starters: [], recommended_bench: [] }, plan, playerId: 8 });
  assert.equal(verified.verified, true);
  assert.equal(verified.label, "Next verified game");
  const zero = dayRow(8, { schedule_state: "COMPLETE", known_scheduled_games: 0 });
  assert.equal(dash.nextGameView({ lineup: null, plan: { days: [{ fantasy_date: "2026-12-28", recommended_starters: [zero], recommended_bench: [] }] }, playerId: 8 }).verified, false);
  const noPlan = dash.nextGameView({ lineup: { fantasy_date: "2026-12-28", recommended_starters: [dayRow(9, { schedule_state: "STALE", known_scheduled_games: null })], recommended_bench: [] }, plan: null, playerId: 9 });
  assert.equal(noPlan.label, "Next game listed");
  assert.doesNotMatch(noPlan.text, /verified/i);
  const none = dash.nextGameView({ lineup: null, plan: { days: [] }, playerId: 10 });
  assert.equal(none.verified, false);
  assert.match(none.text, /unknown, not zero/);
  // The page renders the wrapper, never the raw "Next verified game: {row.next_game}" text.
  assert.doesNotMatch(page, /Next verified game: \{row\.next_game\}/);
  assert.doesNotMatch(page, /<dt>Next verified game<\/dt><dd>\{row\.next_game\}/);
  assert.doesNotMatch(page, /verified[^"\n]*\(team game; participation not established\)/);
  assert.match(page, /nextGameView\(/);
});

test("[FR1 M2] DATA CONFIDENCE reads the backend schedule_coverage of the in-window days", () => {
  const exact = { state: "EXACT", available: true, reasons: [] };
  const coverage = dash.windowCoverage({ daily: false, planDays: [
    { fantasy_date: "2026-12-27", schedule_coverage: "STALE" }, { fantasy_date: "2026-12-28", schedule_coverage: "COMPLETE" },
    { fantasy_date: "2026-12-29", schedule_coverage: "UNAVAILABLE" }], dates: ["2026-12-27", "2026-12-28"] });
  assert.deepEqual(coverage, [{ date: "2026-12-27", coverage: "STALE" }, { date: "2026-12-28", coverage: "COMPLETE" }]);
  assert.deepEqual(dash.windowCoverage({ daily: true, lineup: { fantasy_date: "2026-12-27", schedule_coverage: "STALE" } }),
    [{ date: "2026-12-27", coverage: "STALE" }]);
  const stale = dash.dataConfidence({ lineupState: exact, completeness: { state: "COMPLETE" }, summary: { gaps: [] }, acquisitionState: "AVAILABLE",
    coverage: [{ date: "2026-12-27", coverage: "STALE" }] });
  assert.equal(stale.label, "Stale", "an EXACT day with STALE schedule coverage is never Complete or Partial");
  assert.ok(stale.reasons.some((reason) => /schedule coverage STALE/.test(reason)));
  const unavailable = dash.dataConfidence({ lineupState: exact, completeness: { state: "COMPLETE" }, summary: { gaps: [] }, acquisitionState: "AVAILABLE",
    coverage: [{ date: "2026-12-27", coverage: "UNAVAILABLE" }, { date: "2026-12-28", coverage: "COMPLETE" }] });
  assert.notEqual(unavailable.label, "Complete");
  assert.ok(unavailable.reasons.some((reason) => /schedule coverage UNAVAILABLE/.test(reason)));
  const complete = dash.dataConfidence({ lineupState: exact, completeness: { state: "COMPLETE" }, summary: { gaps: [] }, acquisitionState: "AVAILABLE",
    coverage: [{ date: "2026-12-27", coverage: "COMPLETE" }] });
  assert.equal(complete.label, "Complete");
  assert.match(page, /windowCoverage\(/);
});

test("[FR1 m3] acquisitions not loaded or failed are a confidence reason, never Complete", () => {
  const exact = { state: "EXACT", available: true, reasons: [] };
  const result = dash.dataConfidence({ lineupState: exact, completeness: { state: "COMPLETE" }, summary: { gaps: [] }, acquisitionState: null,
    coverage: [{ date: "2026-12-27", coverage: "COMPLETE" }] });
  assert.notEqual(result.label, "Complete");
  assert.ok(result.reasons.includes("Weekly acquisition counts are not loaded."));
});

test("[FR1 m1] usable starts summed over INCOMPLETE days are disclosed (values unchanged)", () => {
  const summary = { days: 2, usable_starts: 9, confirmed_open: 1, unresolved_open: 0, missing_dates: [],
    gaps: ["2026-12-27: plan INCOMPLETE — required evidence is unknown."] };
  const card = dash.lineupOpportunityCard(summary, { state: "PARTIAL" });
  assert.match(card.value, /^9 usable start\(s\) known/);
  assert.match(card.value, /includes 1 incomplete day\(s\)/);
});

test("[FR1 m2] the acquisition card shows a short cross-week caveat when the window can cross a Yahoo week", () => {
  const context = { state: "available", source: "Synthetic", as_of: "2026-12-26T15:16:44Z", weekly_adds_used: 1, weekly_adds_remaining: 3,
    weekly_add_limit: 4, yahoo_week: 9 };
  const crossing = dash.acquisitionCard(context, { state: "AVAILABLE", weekNote: "This window can cross into the next Yahoo week; the counts apply only to Yahoo week 9." });
  assert.match(crossing.caveat, /next Yahoo week/);
  assert.match(crossing.caveat, /week 9/);
  assert.equal(dash.acquisitionCard(context, { state: "AVAILABLE", weekNote: null }).caveat, null);
  assert.match(page, /acquisitionSummary\.caveat/);
});

test("[FR1 m4] the ET source-label check trims the label first", () => {
  const text = dash.rosterGameText({ games: [{ opponent: "PHX", home_away: "AWAY", status_label: " 9:00 pm ET ", tip_off_utc: "2026-12-29T02:00:00Z" }] });
  assert.equal(text, "@ PHX · 6:00 PM PT");
});

test("[FR1 m6] bench conflicts count unique players and name the player-day total", () => {
  const summary = { days: 2, gaps: [], bench_conflicts: [
    { date: "2026-12-27", player_name: "Synthetic Big", games: 1 }, { date: "2026-12-28", player_name: "Synthetic Big", games: 1 }] };
  const card = dash.benchConflictCard(summary);
  assert.equal(card.count, 1);
  assert.match(card.value, /^1 player\(s\) known$/);
  assert.match(card.detail, /Synthetic Big/);
  assert.match(card.detail, /2 player-day\(s\)/);
});

test("[FR1 n1] saved vs recommended slot comparison is case-insensitive (Util = UTIL)", () => {
  assert.equal(dash.lineupCellText({ available: true, recommendedSlot: "UTIL", savedSlot: "Util" }).detail, "same as saved Yahoo slot");
});

const luminance = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

test("[FR1 D-01] the loading status text has at least 4.5:1 contrast on the page canvas", () => {
  const rule = /\.v23-page \.matchup-live\s*\{[^}]*color:\s*(#[0-9a-fA-F]{6})/.exec(css);
  assert.ok(rule, "a scoped .v23-page .matchup-live colour rule exists");
  assert.ok(contrast(rule[1], "#f2f5f0") >= 4.5, `contrast ${contrast(rule[1], "#f2f5f0").toFixed(2)}`);
});

test("[FR1 D-03] the protection-hidden notice is rendered once (not repeated inside VIEW ALL)", () => {
  assert.equal((page.match(/hiddenProtectedText\(best\.hiddenProtected\)/g) ?? []).length, 1);
  assert.equal((page.match(/allHiddenText\(best\.hiddenProtected, txData\)/g) ?? []).length, 1);
});

test("[FR1 m5] details-panel day lines use the Pacific tip-off for that date's own row (null when not listed)", () => {
  const lineup = { fantasy_date: "2026-12-27", recommended_starters: [dayRow(11, { games: [{ opponent: "MIN", home_away: "HOME", status_label: "8:30 pm ET", tip_off_utc: "2026-12-28T01:30:00Z" }] })], recommended_bench: [] };
  const plan = { days: [{ fantasy_date: "2026-12-28", recommended_starters: [], recommended_bench: [dayRow(11)] }] };
  assert.equal(dash.dayGameText({ lineup, plan, playerId: 11, date: "2026-12-27" }), "vs MIN · 5:30 PM PT");
  assert.equal(dash.dayGameText({ lineup, plan, playerId: 11, date: "2026-12-28" }), "@ PHX · 6:00 PM PT");
  assert.equal(dash.dayGameText({ lineup, plan, playerId: 11, date: "2026-12-29" }), null);
  assert.equal(dash.dayGameText({ lineup, plan: null, playerId: 99, date: "2026-12-27" }), null);
  assert.match(page, /dayGameText\(/);
});

// ---- V2.3 Fix Round 2 (guardian review 09: 3 MINOR + aria-controls NIT). Synthetic fixtures only. ------------------

test("[FR2 MINOR-2] multi-day DATA CONFIDENCE reads the plan's schedule_completeness; daily windows keep /lineup", () => {
  const lineup = { schedule_completeness: { state: "COMPLETE" } };
  const plan = { schedule_completeness: { state: "PARTIAL" } };
  assert.equal(typeof dash.windowCompleteness, "function");
  assert.deepEqual(dash.windowCompleteness({ daily: false, lineup, plan }), { state: "PARTIAL" });
  assert.deepEqual(dash.windowCompleteness({ daily: true, lineup, plan }), { state: "COMPLETE" });
  assert.equal(dash.windowCompleteness({ daily: false, lineup, plan: null }), null, "plan not loaded is not reported, never the daily value");
  assert.equal(dash.windowCompleteness({ daily: true, lineup: null, plan }), null);
  const exact = { state: "EXACT", available: true, reasons: [] };
  const conf = dash.dataConfidence({ lineupState: exact, completeness: dash.windowCompleteness({ daily: false, lineup, plan }),
    summary: { gaps: [] }, acquisitionState: "AVAILABLE", coverage: [{ date: "2026-12-27", coverage: "COMPLETE" }] });
  assert.notEqual(conf.label, "Complete");
  assert.ok(conf.reasons.includes("Schedule completeness PARTIAL."));
  assert.match(page, /completeness: windowCompleteness\(/);
  assert.doesNotMatch(page, /completeness: data\?\.schedule_completeness \?\? plan\.data\?\.schedule_completeness/);
});

test("[FR2 MINOR-1] the scenario checking / RETRY LINEUP SCENARIO notice is rendered once (not again inside VIEW ALL)", () => {
  assert.equal(page.match(/>RETRY LINEUP SCENARIO<\/button>/g)?.length ?? 0, 1);
  assert.equal(page.match(/Checking the lineup scenario for the listed pairs/g)?.length ?? 0, 1);
});

test("[FR2 MINOR-3] matchupDashboard.js has no hard-coded real player names and no client scoring tokens", () => {
  for (const file of ["./matchupDashboard.js", "./matchupReliability.js"]) {
  const source = readFileSync(new URL(file, import.meta.url), "utf8");
  assert.doesNotMatch(source, /Maluach|Isaiah Joe|Porter|Grimes|Huerter|Kris Dunn|Derrick Jones|Brooks|Washington|Don[cč]i[cć]/);
  assert.doesNotMatch(source, /window_points_gap|add_window_points/, "scheduled-games × FP/G is never shown as a points gain");
  }
});

test("[FR2 NIT] VIEW MISSING INFORMATION sets aria-controls only when the list is rendered", () => {
  assert.doesNotMatch(page, /aria-controls="v23-missing-list"/);
  assert.match(page, /aria-controls=\{missingOpen \? "v23-missing-list" : undefined\}/);
});
