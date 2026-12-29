// V2.3.3.1 Phases I + J — compact BEST MOVES wording (owner tests AA, AB, AC, AD) and the genuine-prediction
// status rows in the learning summary (owner tests Y, Z). SYNTHETIC fixtures only; expected strings are written out
// by hand (independently of the implementation) from the calendar.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

import * as dash from "./matchupDashboard.js";
import { GENUINE_ZERO_EVALUATED, LEARNING_LABELS, genuineCountsView } from "./learningSummary.js";

const require = createRequire(import.meta.url);
const SCENARIO_LABEL = "HISTORICAL-RATE SCENARIO — NOT A VALIDATED PROJECTION";
const move = { add_player: { player_id: 201, player_name: "Synthetic Add" }, drop_player: { player_id: 103, player_name: "Synthetic Drop" },
  decision: "ADD", comparison: { explanation: { primary_reason: "Synthetic reason" } }, reasons: [], limitations: [] };
const row = { category: "A", status: "A synthetic", unblock: "u", why: "w", add_name: "Synthetic Add", drop_name: "Synthetic Drop" };
const gate = { actionable: true, reason: null };
const scenario = (window, start, end, delta = 4.6) => ({ window, window_start: start, window_end: end,
  totals: { state: "COMPLETE", baseline_usable_starts: 10, scenario_usable_starts: 11, usable_starts_delta: 1, scheduled_games_delta: 1,
    add_usable_starts: 2, drop_usable_starts: 1, incomplete_dates: [], reasons: [] },
  historical_rate_estimate: { state: "AVAILABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", delta, reasons: [] } });
const card = (s) => dash.moveCardView({ move, row, scenario: s, gate });

test("V2331-AA NEXT 7 DAYS card says ESTIMATED +X YAHOO FP OVER NEXT 7 DAYS with the response's own date range", () => {
  // 2026-12-28 is a Monday; 2027-01-03 is a Sunday (hand-checked calendar).
  const missi = card(scenario("next_7_days", "2026-12-28", "2027-01-03", 4.6));
  assert.equal(missi.secondary.available, true);
  assert.equal(missi.secondary.text, "ESTIMATED +4.6 YAHOO FP OVER NEXT 7 DAYS (Mon, Dec 28, 2026 – Sun, Jan 3, 2027, Pacific)");
  assert.equal(missi.secondary.label, SCENARIO_LABEL);
  const porter = card(scenario("next_7_days", "2026-12-28", "2027-01-03", 1.9));
  assert.equal(porter.secondary.text, "ESTIMATED +1.9 YAHOO FP OVER NEXT 7 DAYS (Mon, Dec 28, 2026 – Sun, Jan 3, 2027, Pacific)");
  // dates come from the response, never hard-coded: a different response gives a different range
  const later = card(scenario("next_7_days", "2027-02-01", "2027-02-07", 1.9));
  assert.equal(later.secondary.text, "ESTIMATED +1.9 YAHOO FP OVER NEXT 7 DAYS (Mon, Feb 1, 2027 – Sun, Feb 7, 2027, Pacific)");
  // a negative estimate keeps the backend's sign
  assert.equal(card(scenario("next_7_days", "2026-12-28", "2027-01-03", -18)).secondary.text,
    "ESTIMATED −18.0 YAHOO FP OVER NEXT 7 DAYS (Mon, Dec 28, 2026 – Sun, Jan 3, 2027, Pacific)");
  for (const c of [missi, porter, later]) assert.doesNotMatch(`${c.secondary.text} ${c.secondary.label}`, /\bDec 28 estimate\b|one-day|guarantee/i);
});

test("V2331-AB TODAY / TOMORROW show the specific Pacific date", () => {
  assert.equal(card(scenario("today", "2026-12-28", "2026-12-28", 2.5)).secondary.text,
    "ESTIMATED +2.5 YAHOO FP TODAY (Mon, Dec 28, 2026, Pacific)");
  assert.equal(card(scenario("tomorrow", "2026-12-29", "2026-12-29", 2.5)).secondary.text,
    "ESTIMATED +2.5 YAHOO FP TOMORROW (Tue, Dec 29, 2026, Pacific)");
  // a single-date window whose response spans two dates is inconsistent: say so, never claim one day
  const odd = card(scenario("today", "2026-12-28", "2026-12-29", 2.5));
  assert.doesNotMatch(odd.secondary.text, /YAHOO FP TODAY/);
  assert.match(odd.secondary.text, /ANALYSIS DATES INCONSISTENT/);
  assert.equal(odd.secondary.label, SCENARIO_LABEL);
});

test("V2331-AC REST OF WEEK and NEXT 14 DAYS show the actual remaining / full range", () => {
  // 2026-12-31 is a Thursday, 2027-01-03 Sunday; 2027-01-10 is a Sunday (14 days from Mon Dec 28).
  assert.equal(card(scenario("this_week", "2026-12-31", "2027-01-03", 3.4)).secondary.text,
    "ESTIMATED +3.4 YAHOO FP OVER REST OF WEEK (Thu, Dec 31, 2026 – Sun, Jan 3, 2027, Pacific)");
  assert.equal(card(scenario("next_14_days", "2026-12-28", "2027-01-10", 9)).secondary.text,
    "ESTIMATED +9.0 YAHOO FP OVER NEXT 14 DAYS (Mon, Dec 28, 2026 – Sun, Jan 10, 2027, Pacific)");
});

test("V2331-AA fail-safe: unknown window or missing/invalid/reversed dates never invent a window", () => {
  for (const s of [scenario(undefined, "2026-12-28", "2027-01-03"), scenario("season", "2026-12-28", "2027-01-03"),
    scenario("next_7_days", "2026-12-28", undefined), scenario("next_7_days", "bad", "2027-01-03"),
    scenario("next_7_days", "2027-01-03", "2026-12-28")]) {
    const c = card(s);
    assert.equal(c.secondary.available, true);
    assert.equal(c.secondary.text, "+4.6 Yahoo FP");
    assert.match(c.secondary.label, /historical-rate estimate, not a projection/);
    assert.match(c.secondary.label, /analysis window not reported/);
    assert.doesNotMatch(c.secondary.text, /OVER|TODAY|TOMORROW/);
  }
  const noFp = card({ ...scenario("next_7_days", "2026-12-28", "2027-01-03"), historical_rate_estimate: { state: "NOT_ESTIMABLE", delta: null, reasons: [] } });
  assert.equal(noFp.secondary.available, false);
  assert.equal(noFp.secondary.text, "FP difference not estimable");
});

test("V2331-AD wording only: status, gate, starts and order of cards are unchanged", () => {
  const before = { ...card(scenario(undefined, "2026-12-28", "2027-01-03")) };
  const after = card(scenario("next_7_days", "2026-12-28", "2027-01-03"));
  for (const key of ["add", "drop", "status", "classification", "primary", "why", "nextStep", "badge", "actionable"]) {
    assert.deepEqual(after[key], before[key], key);
  }
  const source = readFileSync(new URL("./matchupDashboard.js", import.meta.url), "utf8");
  // no sort / ranking added by this wording change: exactly the one pre-existing date sort of plan days, no scores
  assert.equal((source.match(/\.sort\(/g) ?? []).length, 1);
  assert.match(source, /\[\.\.\.plan\.days\]\.sort\(/);
  assert.doesNotMatch(source, /rankScore|index_score|\.reverse\(/);
});

// ---------------------------------------------------------------- Phase J (Y / Z)
const componentSource = readFileSync(new URL("./ModelPerformance.tsx", import.meta.url), "utf8");
function render(props) {
  const output = ts.transpileModule(componentSource, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
  const exports = {};
  new Function("require", "exports", output)((name) => (name === "./api" ? { api: {} } : require(name)), exports);
  return renderToStaticMarkup(React.createElement(exports.LearningSummaryView, props));
}
const textOf = (html) => html.replace(/<[^>]+>/g, " ").replace(/&[a-z#0-9]+;/g, " ").replace(/\s+/g, " ");
const item = (label, text, value = null) => ({ label, text, value });
const evaluation = { store_id: "v233-pregame-store-2", store_path: "qa-work/x/pregame.jsonl", store_sha256: "b".repeat(64),
  label: "GENUINE PREGAME", evaluation_cutoff: "2026-12-29T02:00:00Z" };
const live = (evaluated, pending, excluded = 0) => ({ label: "GENUINE PREGAME", status: "x", genuine_recorded: 359,
  genuine_evaluated: evaluated, genuine_pending: pending, genuine_excluded: excluded, genuine_participation_only: 0, shadow_recorded: 1436,
  evaluated_text: `${evaluated} GENUINE PREDICTIONS EVALUATED`,
  headline: evaluated === 0 ? "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED" : "GENUINE OUTCOMES EVALUATED", evaluation });
const summary = (liveBlock) => ({ schema: "v233-learning-summary-1", sha256: "c".repeat(64), created_at: "2026-12-29T03:00:00Z", champion: "A",
  promotion: "NONE - promotion is an explicit owner action", banner: null, synthetic: false, labels: LEARNING_LABELS.slice(),
  compact: { active_champion: item("HISTORICAL BACKTEST", "Model A - unchanged", "A"),
    last_evaluation: item("HISTORICAL BACKTEST", "replay through 2026-12-27"),
    predictions_evaluated: item("HISTORICAL BACKTEST", "8000 replay predictions (W4-W8)", 8000),
    recent_prediction_error: item("HISTORICAL BACKTEST", "MAE 7.44 FP", 7.44),
    recurring_error_patterns: item("HISTORICAL BACKTEST", "4 supported", 4),
    challenger_status: item("HISTORICAL BACKTEST", "KEEP CHAMPION - PROMOTION PENDING DECISION VALIDATION", "KEEP CHAMPION"),
    learning_experiments: item("HISTORICAL BACKTEST", "4 REJECTED", 4),
    decision_outcome_coverage: item("INSUFFICIENT EVIDENCE", "DECISION LEARNING NOT YET VERIFIABLE", 0) },
  live_predictions: liveBlock, details: {}, sources: {} });

test("V2331-Z genuineCountsView: recorded / evaluated / pending rows, 0 GENUINE PREDICTIONS EVALUATED, never a replay number", () => {
  assert.equal(GENUINE_ZERO_EVALUATED, "0 GENUINE PREDICTIONS EVALUATED");
  const view = genuineCountsView(live(0, 359));
  assert.deepEqual(view.rows.map((r) => [r.title, r.text]), [["PREDICTIONS RECORDED", "359 GENUINE PREGAME"],
    ["PREDICTIONS EVALUATED", "0 GENUINE PREDICTIONS EVALUATED"], ["PREDICTIONS PENDING", "359 awaiting final NBA results"]]);
  assert.equal(view.headline, "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED");
  assert.equal(view.label, "GENUINE PREGAME");
  const done = genuineCountsView(live(300, 40, 19));
  assert.equal(done.rows[1].text, "300 GENUINE PREDICTIONS EVALUATED");
  assert.equal(done.rows[2].text, "40 awaiting final NBA results");
  assert.equal(done.rows[3].title, "PREDICTIONS EXCLUDED");
  // missing / malformed blocks: words only, never a number taken from elsewhere
  for (const bad of [null, {}, { genuine_recorded: "359" }, { ...live(0, 359), genuine_pending: 358 }, { ...live(0, 359), genuine_evaluated: -1 }]) {
    const v = genuineCountsView(bad);
    assert.equal(v.available, false);
    assert.equal(v.rows[1].text, "INSUFFICIENT EVIDENCE");
  }
});

test("V2331-Y/Z rendered learning section: genuine rows labelled GENUINE PREGAME; replay accuracy stays HISTORICAL BACKTEST", () => {
  const html = render({ response: { status: "AVAILABLE", reason: "", summary: summary(live(0, 359)) } });
  const text = textOf(html);
  for (const expected of ["PREDICTIONS RECORDED", "PREDICTIONS EVALUATED", "PREDICTIONS PENDING", "0 GENUINE PREDICTIONS EVALUATED",
    "359 GENUINE PREGAME", "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED", "HISTORICAL BACKTEST", "GENUINE PREGAME",
    "SHADOW PREDICTION", "INSUFFICIENT EVIDENCE", "PROMOTION PENDING DECISION VALIDATION", "v233-pregame-store-2"]) {
    assert.ok(text.includes(expected), expected);
  }
  // the replay MAE is labelled HISTORICAL BACKTEST and never next to a GENUINE label claim of accuracy
  assert.match(text, /MAE 7\.44 FP HISTORICAL BACKTEST/);
  assert.doesNotMatch(text, /GENUINE PREGAME[^.]*MAE/);
  // malformed live block does not throw and shows words only
  const malformed = textOf(render({ response: { status: "AVAILABLE", reason: "", summary: summary({ genuine_recorded: "x", evaluation: 5 }) } }));
  assert.ok(malformed.includes("INSUFFICIENT EVIDENCE"));
});
