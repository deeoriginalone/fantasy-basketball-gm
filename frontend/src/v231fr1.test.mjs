// V2.3.1 Fix Round 1 — QA F1/F2/F6 and data-quality MINOR-1/3, NIT-1/4 (SYNTHETIC inputs only).
// Namespace import so a missing export fails only its own test (RED evidence per finding).
import assert from "node:assert/strict";
import test from "node:test";

import * as R from "./matchupReliability.js";

const TEAM = "478.l.50505.t.9";
const ROSTER_AS_OF = "2026-12-27T03:35:14.400022Z";
const players = [{ id: 1, yahoo_player_id: "y1", player_name: "Synthetic Guard", team: "BOS", position: "PG", status: null, roster_position: "PG" }];
const team = (overrides = {}) => ({ league_key: "478.l.50505", team_key: TEAM, team_name: "Synthetic Team", roster_data_status: "available",
  roster_source: "yahoo", roster_as_of: ROSTER_AS_OF, players, ...overrides });
const apiError = (status, code, details = {}) => ({ status, code, message: "Synthetic", requestId: null, details });
const stale = (details = { freshness_policy: "24 hours", settings_imported_at: "2026-12-26T03:34:55Z" }) => apiError(409, "SLOT_SETTINGS_STALE", details);
const missing = () => apiError(409, "SLOT_SETTINGS_MISSING", { freshness_policy: "24 hours" });

// --- QA F6: no NOT IMPORTED claim before the roster read starts -------------------------------------------------------
test("FR1 F6: an unknown roster (read not started: not loading, no team, no failure, found unknown) is LOADING, never NOT IMPORTED", () => {
  const idle = R.savedRosterState({ loading: false, failure: null, team: null, found: null });
  assert.equal(idle.code, "LOADING");
  assert.doesNotMatch(idle.text, /not imported|No saved Yahoo roster/i);
  assert.equal(R.savedRosterState().code, "LOADING");
  // A completed read that found no import is still NOT IMPORTED.
  assert.equal(R.savedRosterState({ loading: false, team: null, found: false }).code, "NOT_IMPORTED");
});

// --- QA F2 + DQ MINOR-1: no AVAILABLE before the backend freshness verdict --------------------------------------------
test("FR1 F2: a found roster without a backend freshness verdict is 'freshness being checked', never AVAILABLE", () => {
  const pending = R.savedRosterState({ loading: false, team: team(), found: true, quality: null });
  assert.equal(pending.code, "CHECKING");
  assert.equal(pending.label, "SAVED ROSTER — freshness being checked");
  assert.match(pending.text, /Dec 2[67], 2026/);
  assert.match(pending.text, /dated snapshot/i);
  assert.doesNotMatch(`${pending.label} ${pending.text}`, /\bAVAILABLE\b|\bcurrent\b|\bfresh\b(?!ness)/);
  // The /rosters import-order status "available" alone is not a freshness verdict.
  assert.notEqual(R.savedRosterState({ team: team({ roster_data_status: "available" }), found: true }).code, "AVAILABLE");
  // Backend verdicts: available -> AVAILABLE, stale -> STALE.
  assert.equal(R.savedRosterState({ team: team(), found: true, quality: { state: "available" } }).code, "AVAILABLE");
  assert.equal(R.savedRosterState({ team: team(), found: true, quality: { state: "stale" } }).code, "STALE");
});

test("FR1 F2: when the verdict cannot arrive (waiver read failed / not reported) the roster is 'freshness not verified', never AVAILABLE", () => {
  const unverified = R.savedRosterState({ team: team(), found: true, quality: null, qualityPending: false });
  assert.equal(unverified.code, "UNVERIFIED");
  assert.match(unverified.label, /freshness not verified/i);
  assert.match(unverified.text, /dated snapshot/i);
  const odd = R.savedRosterState({ team: team(), found: true, quality: { state: "missing" } });
  assert.equal(odd.code, "UNVERIFIED");
});

test("FR1 MINOR-1: every roster state carries one freshness phrase for the data-quality panel (same source as MY ROSTER)", () => {
  const cases = [
    [{ team: team(), found: true, quality: { state: "stale" } }, /stale/i],
    [{ team: team(), found: true, quality: { state: "available" } }, /available/i],
    [{ team: team(), found: true }, /being checked/i],
    [{ team: null, found: false }, /not imported/i],
    [{}, /loading/i],
  ];
  for (const [input, pattern] of cases) {
    const view = R.savedRosterState(input);
    assert.equal(typeof view.freshness, "string", JSON.stringify(input));
    assert.match(view.freshness, pattern);
  }
  // A stale verdict never reads "available" in the panel phrase.
  assert.doesNotMatch(R.savedRosterState(cases[0][0]).freshness, /available/i);
});

// --- QA F1: name exactly which analysis is unavailable ---------------------------------------------------------------
test("FR1 F1: plan-only failure says 'Weekly plan unavailable; daily lineup shown' and never claims lineup recommendations are unavailable", () => {
  assert.equal(typeof R.analysisNoticeView, "function");
  const view = R.analysisNoticeView({ lineupFailure: null, planFailure: stale(), rosterVisible: true });
  assert.match(view.scope, /^Weekly plan unavailable; daily lineup shown\./);
  assert.equal(view.title, "WEEKLY PLAN UNAVAILABLE");
  assert.doesNotMatch(`${view.title} ${view.scope} ${view.text}`, /lineup recommendations are unavailable|LINEUP ANALYSIS UNAVAILABLE|SAVED ROSTER AVAILABLE/i);
  assert.match(view.text, /24-hour freshness policy/);
});

test("FR1 F1: lineup-only failure says 'Daily lineup could not be loaded. Weekly plan shown'; both failing names both", () => {
  const lineupOnly = R.analysisNoticeView({ lineupFailure: stale(), planFailure: null, rosterVisible: true });
  assert.match(lineupOnly.scope, /^Daily lineup could not be loaded\. Weekly plan shown/);
  assert.doesNotMatch(lineupOnly.scope, /either/);
  assert.equal(lineupOnly.title, "SAVED ROSTER AVAILABLE");
  assert.doesNotMatch(lineupOnly.text, /weekly plan .*unavailable/i);
  const both = R.analysisNoticeView({ lineupFailure: stale(), planFailure: stale(), rosterVisible: true });
  assert.match(both.scope, /^Daily lineup could not be loaded\. The weekly plan could not be loaded either/);
  assert.equal(both.title, "SAVED ROSTER AVAILABLE");
  assert.match(both.text, /Lineup recommendations are unavailable because/);
  const noRoster = R.analysisNoticeView({ lineupFailure: stale(), planFailure: stale(), rosterVisible: false });
  assert.equal(noRoster.title, "LINEUP ANALYSIS UNAVAILABLE");
  assert.equal(R.analysisNoticeView({ lineupFailure: null, planFailure: null }), null);
});

// --- DQ MINOR-3: MISSING says import, STALE says refresh -------------------------------------------------------------
test("FR1 MINOR-3: MISSING settings advice says import (not refresh); STALE says refresh", () => {
  const missingView = R.lineupFailureView(missing(), { rosterVisible: true });
  assert.match(missingView.nextStep, /\bimports?\b/i);
  assert.doesNotMatch(missingView.nextStep, /refresh/i);
  const staleView = R.lineupFailureView(stale(), { rosterVisible: true });
  assert.match(staleView.nextStep, /refresh/i);
});

// --- DQ NIT-1: the freshness policy comes from the backend detail ---------------------------------------------------
test("FR1 NIT-1: the STALE reason uses details.freshness_policy; without it the wording has no number", () => {
  assert.match(R.analysisFailureReason(stale({ freshness_policy: "48 hours" })), /older than the 48-hour freshness policy/);
  assert.doesNotMatch(R.analysisFailureReason(stale({ freshness_policy: "48 hours" })), /24/);
  assert.match(R.analysisFailureReason(stale({ freshness_policy: "6 hours" })), /6-hour freshness policy/);
  const none = R.analysisFailureReason(stale({}));
  assert.match(none, /older than the backend freshness policy/);
  assert.doesNotMatch(none, /\d+-hour|\d+ hours/);
  // Non-standard policy text is quoted, never reinterpreted.
  assert.match(R.analysisFailureReason(stale({ freshness_policy: "one day" })), /freshness policy \(one day\)/);
});

// --- DQ NIT-4: roster note never describes a LINEUP assignment when the lineup is unavailable ------------------------
test("FR1 NIT-4: the roster note describes LINEUP only when a lineup loaded", () => {
  assert.equal(typeof R.rosterNoteText, "function");
  const loaded = R.rosterNoteText({ lineupLoaded: true, savedSource: "saved Yahoo slot", dateLabel: "Dec 26, 2026" });
  assert.match(loaded, /LINEUP is the backend's conditional assignment for Dec 26, 2026/);
  const failed = R.rosterNoteText({ lineupLoaded: false, lineupLoading: false, savedSource: "saved Yahoo slot", dateLabel: "Dec 26, 2026" });
  assert.doesNotMatch(failed, /conditional assignment/);
  assert.match(failed, /LINEUP UNAVAILABLE/);
  const loading = R.rosterNoteText({ lineupLoaded: false, lineupLoading: true, savedSource: "saved Yahoo slot", dateLabel: "Dec 26, 2026" });
  assert.doesNotMatch(loading, /conditional assignment/);
});
