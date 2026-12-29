// V2.3.1 defect correction D-2 (SYNTHETIC inputs only). Namespace import: a missing behaviour fails only its test.
import assert from "node:assert/strict";
import test from "node:test";

import * as V from "./matchupView.js";

const day = (row) => ({
  fantasy_date: "2026-12-29", optimization_status: "QUALIFIED",
  recommended_starters: [{ player_id: "2", player_name: "Synthetic Starter", slot: "C", known_scheduled_games: 1, status_state: "NO_CURRENT_YAHOO_DESIGNATION" }],
  recommended_bench: [row],
});

test("D-2: a benched player with a verified Yahoo O status is explained by that status, not by a better assignment", () => {
  const view = V.playerDayView(day({ player_id: "1", player_name: "Synthetic Out Forward", slot: "BN", known_scheduled_games: 1,
    yahoo_status: "O", status_state: "EXCLUDED" }), "1");
  assert.equal(view.start, "NOT STARTED");
  assert.match(view.reason, /Yahoo status O/);
  assert.doesNotMatch(view.reason, /better valid assignment/);
  assert.doesNotMatch(view.reason, /return/i);
});

test("D-2: an EXCLUDED backend classification without a Yahoo code still avoids the generic assignment reason", () => {
  const view = V.playerDayView(day({ player_id: "1", slot: "BN", known_scheduled_games: 1, yahoo_status: null, status_state: "EXCLUDED" }), "1");
  assert.doesNotMatch(view.reason, /better valid assignment/);
  assert.match(view.reason, /exclude/i);
  assert.doesNotMatch(view.reason, /return/i);
});

test("D-2: a healthy benched player keeps the optimizer assignment explanation; a Q player is not treated as Out", () => {
  const healthy = V.playerDayView(day({ player_id: "1", slot: "BN", known_scheduled_games: 1, yahoo_status: null,
    status_state: "NO_CURRENT_YAHOO_DESIGNATION" }), "1");
  assert.match(healthy.reason, /better valid assignment/);
  const questionable = V.playerDayView(day({ player_id: "1", slot: "BN", known_scheduled_games: 1, yahoo_status: "Q", status_state: "UNCERTAIN" }), "1");
  assert.match(questionable.reason, /better valid assignment/);
  assert.doesNotMatch(questionable.reason, /Yahoo status/);
});

test("D-2: an IL occupant keeps the injury-slot reason", () => {
  const view = V.playerDayView(day({ player_id: "1", slot: "IL", known_scheduled_games: 1, yahoo_status: "O", status_state: "EXCLUDED" }), "1");
  assert.equal(view.reason, "In an injury slot.");
});
