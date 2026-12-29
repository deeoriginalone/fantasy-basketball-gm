// V2.3.3.1 independent QA (adversarial) — compact BEST MOVES window wording and genuine-count rendering guards.
// SYNTHETIC fixtures only. Expected strings are hand-written from the calendar (2027-03-14 Sun, 03-15 Mon,
// 03-16 Tue, 03-18 Thu, 03-21 Sun, 03-28 Sun), independently of the implementation.
// Tests carrying { todo: "QA-DEFECT ..." } document a QA finding; node:test reports them without failing the run.
import assert from "node:assert/strict";
import { test } from "node:test";

import * as dash from "./matchupDashboard.js";
import { genuineCountsView } from "./learningSummary.js";

const LABEL = "HISTORICAL-RATE SCENARIO — NOT A VALIDATED PROJECTION";
const FALLBACK_LABEL = "historical-rate estimate, not a projection; analysis window not reported";
const move = { add_player: { player_id: 9001, player_name: "QA Add" }, drop_player: { player_id: 9002, player_name: "QA Drop" },
  decision: "ADD", comparison: { explanation: { primary_reason: "QA reason" } }, reasons: [], limitations: [] };
const row = { category: "A", status: "A qa", unblock: "u", why: "w", add_name: "QA Add", drop_name: "QA Drop" };
const gate = { actionable: true, reason: null };
const scen = (window, start, end, delta = 3.2) => ({ window, window_start: start, window_end: end,
  totals: { state: "COMPLETE", baseline_usable_starts: 20, scenario_usable_starts: 22, usable_starts_delta: 2, scheduled_games_delta: 2,
    add_usable_starts: 3, drop_usable_starts: 1, incomplete_dates: [], reasons: [] },
  historical_rate_estimate: { state: "AVAILABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", delta, reasons: [] } });
const card = (s) => dash.moveCardView({ move, row, scenario: s, gate });

const WINDOWS = [
  ["today", "2027-03-15", "2027-03-15", "ESTIMATED +3.2 YAHOO FP TODAY (Mon, Mar 15, 2027, Pacific)"],
  ["tomorrow", "2027-03-16", "2027-03-16", "ESTIMATED +3.2 YAHOO FP TOMORROW (Tue, Mar 16, 2027, Pacific)"],
  ["this_week", "2027-03-18", "2027-03-21", "ESTIMATED +3.2 YAHOO FP OVER REST OF WEEK (Thu, Mar 18, 2027 – Sun, Mar 21, 2027, Pacific)"],
  ["next_7_days", "2027-03-15", "2027-03-21", "ESTIMATED +3.2 YAHOO FP OVER NEXT 7 DAYS (Mon, Mar 15, 2027 – Sun, Mar 21, 2027, Pacific)"],
  ["next_14_days", "2027-03-15", "2027-03-28", "ESTIMATED +3.2 YAHOO FP OVER NEXT 14 DAYS (Mon, Mar 15, 2027 – Sun, Mar 28, 2027, Pacific)"],
];

for (const [window, start, end, expected] of WINDOWS) {
  test(`QA-AA/AB/AC ${window} wording uses the response's own dates`, () => {
    const view = card(scen(window, start, end));
    assert.equal(view.secondary.available, true);
    assert.equal(view.secondary.text, expected);
    assert.equal(view.secondary.label, LABEL);
    assert.doesNotMatch(`${view.secondary.text} ${view.secondary.label}`, /guarantee|projected to|will score|validated projection(?!$)/i);
  });
}

test("QA-AD window wording never changes anything else on the card (no ranking/status/primary change)", () => {
  const views = WINDOWS.map(([w, s, e]) => card(scen(w, s, e)));
  const strip = ({ secondary, ...rest }) => rest;
  for (const v of views.slice(1)) assert.deepEqual(strip(v), strip(views[0]));
  assert.equal(views[0].status.code, "SUPPORTED");
  assert.equal(views[0].actionable, true);
});

test("QA-AD the FP delta is passed through unchanged (sign, one decimal), never recomputed per window", () => {
  assert.match(card(scen("next_14_days", "2027-03-15", "2027-03-28", 0)).secondary.text, /^ESTIMATED 0\.0 YAHOO FP OVER NEXT 14 DAYS/);
  assert.match(card(scen("today", "2027-03-15", "2027-03-15", -7.25)).secondary.text, /^ESTIMATED −7\.3 YAHOO FP TODAY|^ESTIMATED −7\.2 YAHOO FP TODAY/);
  const a = card(scen("next_7_days", "2027-03-15", "2027-03-21", 12.4)).secondary.text;
  const b = card(scen("next_14_days", "2027-03-15", "2027-03-28", 12.4)).secondary.text;
  assert.equal(/^ESTIMATED (\S+)/.exec(a)[1], "+12.4");
  assert.equal(/^ESTIMATED (\S+)/.exec(b)[1], "+12.4");
});

test("QA fallback: impossible date, timestamps, reversed range, unknown window, missing dates", () => {
  const cases = [
    scen("next_7_days", "2027-02-30", "2027-03-07"),
    scen("next_7_days", "2027-03-15T00:00:00Z", "2027-03-21"),
    scen("next_7_days", "2027-03-21", "2027-03-15"),
    scen("next_30_days", "2027-03-15", "2027-04-13"),
    scen("next_7_days", null, "2027-03-21"),
    scen("today", undefined, undefined),
    { ...scen("today", "2027-03-15", "2027-03-15"), window: undefined },
  ];
  for (const s of cases) {
    const v = card(s);
    assert.equal(v.secondary.text, "+3.2 Yahoo FP", JSON.stringify([s.window, s.window_start, s.window_end]));
    assert.equal(v.secondary.label, FALLBACK_LABEL);
  }
});

test("QA single-day window with a multi-day response is flagged, never presented as one day", () => {
  const v = card(scen("tomorrow", "2027-03-16", "2027-03-18"));
  assert.doesNotMatch(v.secondary.text, /YAHOO FP TOMORROW \(/);
  assert.match(v.secondary.text, /ANALYSIS DATES INCONSISTENT/);
});

test("QA no estimate → no FP text at all (never invents a number)", () => {
  const s = scen("next_7_days", "2027-03-15", "2027-03-21");
  s.historical_rate_estimate = { state: "UNAVAILABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", delta: null, reasons: ["x"] };
  const v = card(s);
  assert.equal(v.secondary.available, false);
  assert.doesNotMatch(v.secondary.text, /\d/);
});

test("QA range length vs window label is not cross-checked (NEXT 7 DAYS over a 3-day range)",
  { todo: "QA-DEFECT QA-I1 (Info): estimateWording does not verify range length matches NEXT 7/14 DAYS" }, () => {
    const v = card(scen("next_7_days", "2027-03-15", "2027-03-17"));
    assert.doesNotMatch(v.secondary.text, /OVER NEXT 7 DAYS \(Mon, Mar 15, 2027 – Wed, Mar 17, 2027/);
  });

// ---------------------------------------------------------------- genuine counts --------------------------------------
const live = (over = {}) => ({ label: "GENUINE PREGAME", genuine_recorded: 359, genuine_evaluated: 0, genuine_pending: 359,
  genuine_excluded: 0, genuine_participation_only: 0, evaluated_text: "0 GENUINE PREDICTIONS EVALUATED",
  headline: "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED - 0 GENUINE PREDICTIONS EVALUATED",
  evaluation: { store_id: "store-2", label: "GENUINE PREGAME", evaluation_cutoff: "2026-12-29T01:16:23+00:00" }, ...over });

test("QA genuine counts: the real store-2 state renders 359 / 0 / 359", () => {
  const v = genuineCountsView(live());
  assert.equal(v.available, true);
  assert.deepEqual(v.rows.map((r) => r.text), ["359 GENUINE PREGAME", "0 GENUINE PREDICTIONS EVALUATED", "359 awaiting final NBA results"]);
});

test("QA genuine counts refuse synthetic/replay labels, bad types and inconsistent sums", () => {
  const bad = [
    live({ evaluation: { store_id: "store-2", label: "SYNTHETIC TEST" } }),
    live({ evaluation: { store_id: "store-2", label: "HISTORICAL BACKTEST" } }),
    live({ evaluation: { store_id: "store-2", label: "SHADOW PREDICTION" } }),
    live({ evaluation: null }),
    live({ genuine_evaluated: "0" }),
    live({ genuine_pending: -1, genuine_evaluated: 360 }),
    live({ genuine_pending: 358.5, genuine_excluded: 0.5 }),
    live({ genuine_recorded: 4428 }),
    live({ genuine_evaluated: 4428, genuine_pending: 0, genuine_recorded: 4428 }),          // evaluated_text mismatch
    live({ evaluated_text: "359 GENUINE PREDICTIONS EVALUATED" }),
    live({ headline: null }),
    null, [], "359",
  ];
  for (const b of bad) {
    const v = genuineCountsView(b);
    assert.equal(v.available, false, JSON.stringify(b)?.slice(0, 120));
    assert.ok(v.rows.every((r) => r.text === "INSUFFICIENT EVIDENCE"));
    assert.doesNotMatch(JSON.stringify(v), /4428|359 GENUINE/);
  }
});

test("QA genuine counts refuse a live block whose own label is not GENUINE PREGAME",
  () => {
    const v = genuineCountsView(live({ label: "SYNTHETIC TEST" }));
    assert.equal(v.available, false);
  });
