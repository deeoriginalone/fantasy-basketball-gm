// V2.3.1 — Roster Visibility and Lineup Reliability: pure presentation helpers (SYNTHETIC inputs only).
// The IL fixture mirrors the observed roster *structure* (three injury-slot occupants, one possible holdover); the
// names are fixture inputs, never production rules.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  analysisFailureState,
  ilRowsWithSavedRoster,
  lineupFailureView,
  moveEvidenceLabels,
  potentialMovesView,
  savedRosterRows,
  savedRosterState,
  technicalDetails,
} from "./matchupReliability.js";
import { acquisitionCard, dataConfidence } from "./matchupDashboard.js";
import { filterRosterRows, ilHoldoverRows, sortRosterRows } from "./matchupView.js";

const TEAM = "478.l.50505.t.9";
const ROSTER_AS_OF = "2026-12-27T03:35:14.400022Z";
const SETTINGS_AS_OF = "2026-12-27T03:34:55.155084Z";

const players = [
  { id: 1, yahoo_player_id: "y1", player_name: "Synthetic Point Guard", team: "SYN", position: "PG,SG", status: null, roster_position: "PG" },
  { id: 2, yahoo_player_id: "y2", player_name: "Synthetic Bench Wing", team: "SYN", position: "SF", status: null, roster_position: "BN" },
  { id: 3, yahoo_player_id: "y3", player_name: "Dillon Brooks", team: "PHX", position: "SF,PF", status: "O", roster_position: "IL" },
  { id: 4, yahoo_player_id: "y4", player_name: "Luka Dončić", team: "LAL", position: "PG,SG", status: "D", roster_position: "IL" },
  { id: 5, yahoo_player_id: "y5", player_name: "P.J. Washington", team: "DAL", position: "PF,C", status: "O", roster_position: "IL" },
];
const team = (overrides = {}) => ({ league_key: "478.l.50505", team_key: TEAM, team_name: "Synthetic Team", roster_data_status: "available",
  roster_source: "yahoo", roster_as_of: ROSTER_AS_OF, players, ...overrides });

function apiError(status, message, { code, requestId = null, details = {} } = {}) {
  return { status, message, code: code ?? `HTTP_${status}`, requestId, details };
}
const stale409 = () => apiError(409, "The saved Yahoo starting-slot settings are older than the 24 hours freshness policy.", {
  code: "SLOT_SETTINGS_STALE", requestId: "req-123",
  details: { field: "league_settings.imported_at", settings_state: "stale", settings_imported_at: SETTINGS_AS_OF, roster_state: "stale",
    roster_as_of: ROSTER_AS_OF, freshness_policy: "24 hours", access_token: "SECRET-SHOULD-NOT-APPEAR" },
});

// --- R231-06/07/08 + READ FAILED: roster states -----------------------------------------------------------------------
test("R231-08: available roster is a dated snapshot, never live; stale roster is labelled STALE with its timestamp", () => {
  // FR1 (QA F2): AVAILABLE requires the backend roster freshness verdict (was: no verdict needed).
  const available = savedRosterState({ loading: false, failure: null, team: team(), found: true, quality: { state: "available", as_of: ROSTER_AS_OF } });
  assert.equal(available.code, "AVAILABLE");
  assert.match(available.text, /Dec 2[67], 2026/);
  assert.match(available.text, /snapshot/i);
  assert.doesNotMatch(available.text, /\blive\b(?! Yahoo)/i);
  const stale = savedRosterState({ loading: false, failure: null, team: team({ roster_data_status: "stale" }), found: true });
  assert.equal(stale.code, "STALE");
  assert.match(stale.label, /STALE/);
  assert.match(stale.text, /Dec 2[67], 2026/);
  assert.match(stale.text, /not live/i);
  // A backend waiver-context freshness verdict of "stale" is honoured even when the roster endpoint says available.
  const contextStale = savedRosterState({ loading: false, failure: null, team: team(), found: true, quality: { state: "stale", as_of: ROSTER_AS_OF } });
  assert.equal(contextStale.code, "STALE");
});

test("R231-06: a missing roster import is NOT IMPORTED, never an empty roster", () => {
  const missing = savedRosterState({ loading: false, failure: null, team: null, found: false });
  assert.equal(missing.code, "NOT_IMPORTED");
  assert.notEqual(missing.label, "EMPTY SAVED ROSTER");
  assert.doesNotMatch(missing.text, /has no players|roster is empty/i);
  assert.match(missing.text, /not an empty roster/);
  const notImported = savedRosterState({ loading: false, failure: null, team: team({ roster_data_status: "not_imported", players: [], roster_as_of: null }), found: true });
  assert.equal(notImported.code, "NOT_IMPORTED");
});

test("R231-07: a genuinely empty imported roster is labelled EMPTY", () => {
  const empty = savedRosterState({ loading: false, failure: null, team: team({ players: [] }), found: true });
  assert.equal(empty.code, "EMPTY");
  assert.match(empty.text, /no players/i);
});

test("roster READ FAILED is targeted and retryable; loading is distinct", () => {
  const failed = savedRosterState({ loading: false, failure: apiError(503, "busy"), team: null, found: null });
  assert.equal(failed.code, "READ_FAILED");
  assert.equal(failed.retry, true);
  assert.match(failed.text, /HTTP 503/);
  assert.equal(savedRosterState({ loading: true, failure: null, team: null, found: null }).code, "LOADING");
});

// --- R231-01/02/03/05/11: roster rows independent of the lineup ------------------------------------------------------
test("R231-01/R231-11: saved roster rows render every player when the lineup failed; LINEUP UNAVAILABLE; unknown FP/G never zero", () => {
  const rows = savedRosterRows({ players, protections: {}, lineupStatus: "FAILED" });
  // Live finding (D-02 rule): the GAME cell is compact; the reason lives once in the notice and in schedule_note.
  for (const row of rows) { assert.equal(row.game_today, "Not available"); assert.match(row.schedule_note, /Lineup analysis unavailable/); }
  assert.equal(rows.length, 5);
  assert.deepEqual(rows.map((row) => row.player_id), ["1", "2", "3", "4", "5"]);
  for (const row of rows) {
    assert.equal(row.recommended_text, "LINEUP UNAVAILABLE");
    assert.equal(row.historical_fp_g, null);
    assert.notEqual(row.historical_fp_g, 0);
    assert.equal(row.usable_starts, null);
    assert.equal(row.window_games, null);
  }
  assert.equal(rows[0].saved_slot, "PG");
  assert.equal(rows[0].positions, "PG, SG");
  assert.match(rows[2].il_status, /injury slot/i);
  assert.match(rows[2].status, /O/);
});

test("saved roster rows take FP/G only from the waiver board's current-season form window; null stays unavailable with its reason", () => {
  const boardRoster = [
    { player_id: 1, form: { windows: [{ key: "CURRENT_SEASON", fantasy_ppg: 41.5, games: 30, reason_label: null }] } },
    { player_id: 2, form: { windows: [{ key: "CURRENT_SEASON", fantasy_ppg: null, games: 12, reason_label: "Scoring settings unavailable" }] } },
  ];
  const rows = savedRosterRows({ players, protections: {}, boardRoster, lineupStatus: "FAILED" });
  assert.equal(rows[0].historical_fp_g, 41.5);
  assert.equal(rows[1].historical_fp_g, null);
  assert.match(rows[1].historical_fp_g_state, /Scoring settings unavailable/);
  assert.equal(rows[2].historical_fp_g, null);
  assert.match(rows[2].historical_fp_g_state, /not available/i);
});

test("saved roster rows skip players already present in the lineup rows (one primary table, no duplicates)", () => {
  const rows = savedRosterRows({ players, protections: {}, excludeIds: ["1", "2"], lineupStatus: "LOADED" });
  assert.deepEqual(rows.map((row) => row.player_id), ["3", "4", "5"]);
  assert.match(rows[0].recommended_text, /Not in the lineup read/);
});

test("R231-02/R231-03/R231-04: search, sort and protection work on saved rows without the lineup", () => {
  const rows = savedRosterRows({ players, protections: { 2: "PROTECTED" }, lineupStatus: "FAILED" });
  assert.deepEqual(filterRosterRows(rows, { query: "washington" }).map((row) => row.player_name), ["P.J. Washington"]);
  assert.deepEqual(sortRosterRows(rows, "player_name", "asc").map((row) => row.player_id), ["3", "4", "5", "2", "1"]);
  assert.equal(rows[1].protection, "PROTECTED");
  assert.equal(filterRosterRows(rows, { action: "PROTECTED" }).length, 1);
});

// --- R231-09/10: lineup failure text and technical details ----------------------------------------------------------
test("R231-09: a stale slot-settings 409 gives the specific SAVED ROSTER AVAILABLE explanation (non-success)", () => {
  const view = lineupFailureView(stale409(), { rosterVisible: true });
  assert.equal(view.title, "SAVED ROSTER AVAILABLE");
  assert.match(view.text, /^Your saved Yahoo roster is displayed below\. Lineup recommendations are unavailable because /);
  assert.match(view.text, /starting-slot settings/);
  assert.match(view.text, /24-hour/);
  assert.doesNotMatch(view.text, /saved data is changing|retry shortly/i);
  assert.equal(view.success, false);
  const invalid = lineupFailureView(apiError(409, "x", { code: "SLOT_SETTINGS_INVALID" }), { rosterVisible: true });
  assert.match(invalid.text, /could not be validated/);
  const missing = lineupFailureView(apiError(409, "x", { code: "SLOT_SETTINGS_MISSING" }), { rosterVisible: true });
  assert.match(missing.text, /no saved Yahoo league settings/i);
  // Legacy plain-string 409 detail stays compatible (owner example text). V2.3.1 FR2 (Guardian MINOR-1): an uncoded 409
  // is no longer asserted as a slot-settings problem; the sanitized backend message is shown instead.
  const legacy = lineupFailureView(apiError(409, "Persisted Yahoo starting-slot configuration is unavailable or invalid."), { rosterVisible: true });
  assert.match(legacy.text, /lineup analysis was blocked by the backend: Persisted Yahoo starting-slot configuration is unavailable or invalid/);
  assert.doesNotMatch(legacy.text, /the saved starting-slot settings could not be validated/);
  const noRoster = lineupFailureView(stale409(), { rosterVisible: false });
  assert.equal(noRoster.title, "LINEUP ANALYSIS UNAVAILABLE");
  assert.doesNotMatch(noRoster.text, /displayed below/);
});

test("R231-09: technical details list status, code, request id, timestamps, field and blocker — never secrets", () => {
  const rows = technicalDetails([{ label: "Daily lineup", error: stale409() }], { rosterAsOf: ROSTER_AS_OF });
  const text = rows.map((row) => `${row.label}: ${row.value}`).join("\n");
  assert.match(text, /HTTP status: 409/);
  assert.match(text, /Error code: SLOT_SETTINGS_STALE/);
  assert.match(text, /Request ID: req-123/);
  assert.match(text, /Field: league_settings\.imported_at/);
  assert.match(text, /Settings imported at: .*2026/);
  assert.match(text, /Roster import as of: .*2026/);
  assert.match(text, /Backend blocker: .*24 hours/);
  assert.doesNotMatch(text, /SECRET|access_token/);
  const unknown = technicalDetails([{ label: "Daily lineup", error: apiError(503, "busy") }], {});
  assert.match(unknown.map((row) => `${row.label}: ${row.value}`).join("\n"), /Request ID: not reported/);
});

test("R231-10: no failure → no failure view and the analysis state is untouched", () => {
  assert.equal(lineupFailureView(null, { rosterVisible: true }), null);
  const state = { state: "AVAILABLE", available: true, unavailableDays: [], reasons: [] };
  assert.equal(analysisFailureState(state, null), state);
});

test("a failed analysis makes the window state UNAVAILABLE with the specific reason; data confidence is never Complete", () => {
  const state = analysisFailureState({ state: "NOT_LOADED", available: false, unavailableDays: [], reasons: [] }, stale409());
  assert.equal(state.state, "UNAVAILABLE");
  assert.match(state.reasons[0], /starting-slot settings/);
  const confidence = dataConfidence({ lineupState: state, completeness: { state: "COMPLETE" }, acquisitionState: "AVAILABLE", coverage: [] });
  assert.equal(confidence.level, "UNAVAILABLE");
  assert.ok(confidence.reasons.some((reason) => /starting-slot settings/.test(reason)));
});

// --- R231-13/14: IL holdover from the saved roster -------------------------------------------------------------------
test("R231-13: every saved-roster injury-slot occupant stays visible even without roster capacity", () => {
  const rows = ilRowsWithSavedRoster({ rows: [], players });
  assert.deepEqual(rows.map((row) => row.player_name), ["Dillon Brooks", "Luka Dončić", "P.J. Washington"]);
  for (const row of rows) {
    assert.equal(row.holdover, false);
    assert.match(row.classification, /not loaded/i);
    assert.match(row.transaction_status, /Not verified/);
  }
});

test("R231-13/R231-14: capacity classification wins; possible holdover is identified, never auto-activated", () => {
  const capacity = {
    assignments: [
      { player_id: 3, player_name: "Dillon Brooks", roster_slot: "IL", slot_kind: "injury", eligible_injury_slots: ["IL"], yahoo_status: "O", il_state: "CURRENTLY_IL_ELIGIBLE" },
      { player_id: 4, player_name: "Luka Dončić", roster_slot: "IL", slot_kind: "injury", eligible_injury_slots: [], yahoo_status: "D", il_state: "POSSIBLE_IL_HOLDOVER" },
      { player_id: 5, player_name: "P.J. Washington", roster_slot: "IL", slot_kind: "injury", eligible_injury_slots: ["IL"], yahoo_status: "O", il_state: "CURRENTLY_IL_ELIGIBLE" },
    ],
    transaction_eligibility: { state: "YAHOO_CHECK_REQUIRED", label: "YAHOO CHECK REQUIRED", reasons: [], by_transaction_type: [],
      il_holdovers: [{ player_id: 4, player_name: "Luka Dončić", roster_slot: "IL", il_state: "POSSIBLE_IL_HOLDOVER" }] },
  };
  const base = ilHoldoverRows({ lineup: null, capacity, plan: null });
  const rows = ilRowsWithSavedRoster({ rows: base, players });
  assert.equal(rows.length, 3);
  const luka = rows.find((row) => row.player_name === "Luka Dončić");
  assert.equal(luka.holdover, true);
  assert.match(luka.transaction_status, /POSSIBLE IL HOLDOVER/);
  assert.doesNotMatch(`${luka.next_check} ${luka.transaction_status}`, /\bactivate now\b|\bmove .* out of IL now\b/i);
  assert.equal(rows.filter((row) => row.holdover).length, 1);
});

// --- R231-15/16/17: potential moves -----------------------------------------------------------------------------------
test("R231-17: zero evaluated pairs → 'Potential moves cannot be evaluated from the saved evidence.' with the missing evidence", () => {
  const transactions = { decision: "INSUFFICIENT EVIDENCE", decision_reasons: ["Synthetic: roster capacity could not be determined."],
    top_supported_transactions: [], watch_transactions: [], evaluated_pair_count: 0,
    transaction_eligibility: { state: "BLOCKED", reasons: ["Synthetic: league settings evidence is stale."] },
    data_quality: { settings: { state: "stale", source: "Yahoo settings", as_of: SETTINGS_AS_OF }, roster: { state: "stale", source: "Yahoo rosters", as_of: ROSTER_AS_OF },
      schedule: { state: "available", source: "NBA", as_of: ROSTER_AS_OF } } };
  const view = potentialMovesView({ transactions, moves: [], rows: [], eligibility: { clear: false } });
  assert.equal(view.cannotEvaluate, true);
  assert.equal(view.text, "Potential moves cannot be evaluated from the saved evidence.");
  assert.ok(view.missing.some((item) => /settings evidence is stale/.test(item)));
  assert.ok(view.missing.some((item) => /Yahoo settings: stale/.test(item)));
  assert.ok(view.missing.some((item) => /roster capacity could not be determined/.test(item)));
  assert.ok(!view.missing.some((item) => /NBA: available/.test(item)));
  assert.equal(view.heading, null);
});

test("R231-16/R231-15: model-supported pairs under a non-CLEAR eligibility stay visible as POTENTIAL MOVES — YAHOO CHECK REQUIRED", () => {
  const move = { add_player: { player_id: 9, player_name: "Synthetic Add" }, drop_player: { player_id: 2, player_name: "Synthetic Bench Wing" },
    decision: "HYPOTHETICAL - YAHOO CHECK REQUIRED", model_decision: "ADD" };
  const view = potentialMovesView({ transactions: { evaluated_pair_count: 4, top_supported_transactions: [move] }, moves: [move], rows: [{ category: "H" }], eligibility: { clear: false } });
  assert.equal(view.heading, "POTENTIAL MOVES — YAHOO CHECK REQUIRED");
  assert.equal(view.cannotEvaluate, false);
  const clear = potentialMovesView({ transactions: { evaluated_pair_count: 4 }, moves: [move], rows: [{ category: "A" }], eligibility: { clear: true } });
  assert.equal(clear.heading, null);
  const labels = moveEvidenceLabels({ move, statusCode: "YAHOO_CHECK", primary: { verified: false, text: "Usable starts not verified" },
    row: { blocker: "Yahoo transaction eligibility is not verified." }, gate: { actionable: false, reason: "x" } });
  assert.match(labels.model, /^MODEL SUPPORTED/);
  assert.match(labels.model, /ADD/);
  assert.match(labels.lineup, /^LINEUP IMPACT UNVERIFIED/); // V2.3.3.4 relabel (was LINEUP NOT VERIFIED)
  assert.match(labels.blocker, /not verified/);
  assert.doesNotMatch(`${labels.model} ${labels.lineup}`, /YAHOO ACTION CONFIRMED|allowed|guaranteed/i);
  const verified = moveEvidenceLabels({ move, statusCode: "SUPPORTED", primary: { verified: true, text: "+1 usable start(s) (10 → 11)" }, row: { blocker: "None" }, gate: { actionable: true } });
  assert.match(verified.lineup, /^LINEUP IMPACT VERIFIED — \+1/); // V2.3.3.4 relabel (was LINEUP VERIFIED)
  assert.equal(verified.blocker, "None");
});

// --- R231-18: stale acquisition -------------------------------------------------------------------------------------
test("R231-18: stale acquisition evidence shows the saved timestamp and says weekly adds are unverified", () => {
  const card = acquisitionCard({ state: "available", weekly_adds_used: 1, weekly_adds_remaining: 3, weekly_add_limit: 4, yahoo_week: 9,
    source: "Synthetic", as_of: SETTINGS_AS_OF }, { state: "STALE", weekNote: null });
  assert.match(card.value, /^STALE/);
  assert.match(card.stale, /weekly adds unverified/i);
  assert.match(card.stale, /Dec 2[67], 2026/);
  assert.equal(acquisitionCard({ state: "available", weekly_adds_remaining: 3, as_of: SETTINGS_AS_OF }, { state: "AVAILABLE" }).stale, null);
});

test("R231-18 (live finding): backend-reported state 'stale' (acquisitionView NOT_VERIFIED) still shows the dated 'weekly adds unverified' line", () => {
  // Live preview shape: acquisition_context.state = "stale"; acquisitionView (unchanged) maps it to NOT_VERIFIED.
  const card = acquisitionCard({ state: "stale", weekly_adds_used: 1, weekly_adds_remaining: 3, weekly_add_limit: 4, yahoo_week: 9,
    source: "Synthetic", as_of: SETTINGS_AS_OF }, { state: "NOT_VERIFIED", weekNote: null });
  assert.equal(card.value, "Not verified", "stale counts are never shown as verified");
  assert.match(card.stale ?? "", /weekly adds unverified/i);
  assert.match(card.stale ?? "", /Dec 2[67], 2026/);
  // Negative: a context the backend did not mark stale and the client did not age out has no stale line.
  assert.equal(acquisitionCard({ state: "unavailable", as_of: null }, { state: "NOT_VERIFIED" }).stale, null);
});

// --- R231-26/27: no scoring, ranking or player-specific policy -------------------------------------------------------
test("R231-26/R231-27: the reliability module has no scoring tokens, player names or hard-coded slot lists", () => {
  const source = readFileSync(new URL("./matchupReliability.js", import.meta.url), "utf8");
  assert.doesNotMatch(source, /window_points_gap|add_window_points|ranking_value|overall_score/);
  assert.doesNotMatch(source, /Dončić|Doncic|Brooks|Washington|Isaiah Joe|Grimes|Maluach/i);
  assert.doesNotMatch(source, /\[\s*"PG"\s*,\s*"SG"/);
  assert.doesNotMatch(source, /fetch\(|method:\s*"(POST|PUT|PATCH|DELETE)"/);
});
