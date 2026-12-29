// V2.3.3.5 Fix Round 2 — Director re-review of the real preview in the STALE / lineup-409 fail-closed state (S-1..S-7).
// SYNTHETIC fixtures only; expected strings are written out by hand. Display-only helpers.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as cc from "./commandCenter.js";

const page = readFileSync(new URL("./DailyMatchupCommandCenter.tsx", import.meta.url), "utf8");
const TODAY = "2026-12-29";
// The real 409 shape (SLOT_SETTINGS_STALE) as carried by failureOf(ApiError): status, code, message, requestId, details.
const STALE_FAILURE = { status: 409, code: "SLOT_SETTINGS_STALE", requestId: "f98eda1c1de14b57",
  message: "The saved Yahoo starting-slot settings are older than the 24-hour freshness policy (imported 2026-12-28T11:35:12.273688+00:00), so lineup analysis is not run on them.",
  details: { settings_imported_at: "2026-12-28T11:35:12.273688+00:00", freshness_policy: "24 hours", roster_state: "stale" } };
const RAW = /HTTP \d{3}|Request ID|f98eda1c1de14b57|2026-12-28T11:35|\+00:00/;
const lineupOf = (lineup) => cc.actionCenterCards({ lineup, today: TODAY, rows: [], scenarios: {}, rosterPlayers: [] }).find((card) => card.kind === "LINEUP");

test("FIX2-S1: a stale-settings 409 gives ONE short plain LINEUP sentence (PT time); raw message, HTTP status and request ID only in technical", () => {
  const card = lineupOf({ data: null, failure: STALE_FAILURE, error: "raw text (HTTP 409). Request ID: f98eda1c1de14b57." });
  assert.equal(card.action, "VERIFY LINEUP");
  assert.equal(card.reason, "Saved Yahoo lineup settings are older than 24 hours (imported Dec 28, 2026, 3:35 AM PT) — refresh Yahoo before relying on lineup advice.");
  assert.doesNotMatch(`${card.reason} ${card.readiness.reason} ${card.next}`, RAW);
  const tech = Object.fromEntries(card.technical.map((item) => [item.label, item.value]));
  assert.equal(tech["HTTP status"], "409");
  assert.equal(tech["Request ID"], "f98eda1c1de14b57");
  assert.equal(tech.Code, "SLOT_SETTINGS_STALE");
  assert.match(tech["Backend message"], /older than the 24-hour freshness policy/);
});

test("FIX2-S1: other failures are one plain sentence too; a bare error string never reaches the card face", () => {
  const cases = [
    [{ status: 409, code: "SLOT_SETTINGS_MISSING", message: "x", requestId: "r1", details: {} }, /^No saved Yahoo league settings/],
    [{ status: 409, code: null, message: "Persisted league contract mismatch", requestId: "r2", details: {} }, /^The backend blocked lineup analysis/],
    [{ status: 0, code: "TIMEOUT", message: "t", requestId: null, details: {} }, /timed out/],
    [{ status: 0, code: "NETWORK_ERROR", message: "n", requestId: null, details: {} }, /could not be reached/],
    [{ status: 502, code: null, message: "bad gateway", requestId: "r3", details: {} }, /^Today's lineup could not be read/],
  ];
  for (const [failure, pattern] of cases) {
    const card = lineupOf({ data: null, failure });
    assert.match(card.reason, pattern, failure.code ?? String(failure.status));
    assert.doesNotMatch(card.reason, /HTTP|Request ID|r[123]\b|bad gateway|contract mismatch/);
    assert.ok(card.technical.length > 0);
  }
  const bare = lineupOf({ data: null, error: "Something odd (HTTP 500). Request ID: abc123." });
  assert.equal(bare.reason, "Today's lineup could not be read — see technical details.");
  assert.deepEqual(bare.technical, [{ label: "Error", value: "Something odd (HTTP 500). Request ID: abc123." }]);
});

test("FIX2-S6: internal enumeration markers never reach user text (waiver card + Best Moves notice)", () => {
  assert.equal(cc.displayText("(c) The waiver engine could not evaluate add/drop pairs."), "The waiver engine could not evaluate add/drop pairs.");
  assert.equal(cc.displayText("  (f) Model-supported pairs exist."), "Model-supported pairs exist.");
  assert.equal(cc.displayText("Keep (c) inside a sentence."), "Keep (c) inside a sentence.");
  const noMove = { text: "(c) The waiver engine could not evaluate add/drop pairs (roster capacity or evidence is insufficient). Named targets and blocked comparisons are still listed below." };
  const waiver = cc.actionCenterCards({ lineup: { data: null }, today: TODAY, rows: [], scenarios: {}, rosterPlayers: [], noMove }).find((card) => card.kind === "WAIVER MOVE");
  assert.equal(waiver.action, "HOLD ROSTER");
  assert.doesNotMatch(`${waiver.reason} ${waiver.readiness.reason}`, /\([a-h]\)/);
  const header = cc.bestMovesHeader({ view: cc.bestMovesView({ moves: [], rows: [], noMove }) });
  assert.match(header.notice, /^HOLD — The waiver engine could not evaluate/);
});

test("FIX2-S7: unverified acquisitions are ONE line that also states NOT ACTIONABLE", () => {
  const stale = cc.acquisitionStrategy(null, { nowMs: Date.parse("2026-12-29T12:00:00Z") });
  const header = cc.bestMovesHeader({ view: cc.bestMovesView({ moves: [], rows: [], acquisition: stale }), acquisition: stale });
  assert.equal(header.acquisitionLine, "ACQUISITIONS NEED VERIFICATION — moves are NOT ACTIONABLE until the weekly add count is verified in Yahoo.");
  assert.equal(header.acquisitionLine.split("ACQUISITIONS NEED VERIFICATION").length, 2);
  // The page renders the separate "Moves are NOT ACTIONABLE" box only when no header line states it.
  assert.match(page, /acquisition\.blockReason && txData && !bestHeader/);
});

test("FIX2-S4: 'No Yahoo designation in the saved roster' is a short label with the full text kept; Yahoo status O stays explicit", () => {
  const rows = cc.rosterRowsView({ rows: [
    { player_id: 1, player_name: "Keyonte George", status: "No Yahoo designation in the saved roster", saved_only: true },
    { player_id: 2, player_name: "Stephen Curry", status: "Yahoo status O", saved_only: true },
  ], lineup: null, today: TODAY });
  assert.equal(rows[0].status_label, "No designation");
  assert.equal(rows[0].status_full, "No Yahoo designation in the saved roster");
  assert.equal(rows[1].status_label, "Yahoo status O");
  assert.equal(rows[1].status_full, null);
});

test("FIX2-S3: with no lineup, every row is VERIFY with one shared reason (stated once by the page, not per row)", () => {
  const rows = cc.rosterRowsView({ rows: [{ player_id: 1, player_name: "A", saved_only: true }, { player_id: 2, player_name: "B", saved_only: true }],
    lineup: null, today: TODAY });
  assert.equal(cc.sharedTodayReason(rows), "Today's lineup is not available; check in Yahoo.");
  // The page computes the shared reason whether or not a lineup loaded (it previously required a loaded lineup).
  assert.doesNotMatch(page, /const sharedReason = data &&/);
});

test("FIX2-S2: the stale saved-data statement is built once (Section 1) from the backend verdicts; null when nothing is stale", () => {
  assert.equal(cc.staleSavedDataText({ lineupFailure: STALE_FAILURE, rosterState: "STALE" }),
    "SAVED YAHOO DATA IS STALE — the Yahoo import of Dec 28, 2026, 3:35 AM PT is older than 24 hours. Refresh Yahoo before relying on lineup or move advice.");
  assert.equal(cc.staleSavedDataText({ lineupFailure: null, rosterState: "STALE", rosterAsOf: "2026-12-28T11:35:12Z" }),
    "SAVED YAHOO DATA IS STALE — the Yahoo roster import of Dec 28, 2026, 3:35 AM PT is older than the backend freshness policy. Refresh Yahoo before relying on lineup or move advice.");
  assert.equal(cc.staleSavedDataText({ lineupFailure: null, rosterState: "AVAILABLE" }), null);
  assert.equal(cc.staleSavedDataText({ lineupFailure: { status: 502, code: null, details: {} }, rosterState: "AVAILABLE" }), null);
});

test("FIX2-S2: missing-evidence lines are deduplicated (exact and same-source variants merged)", () => {
  assert.deepEqual(cc.dedupeEvidence([
    "Yahoo rosters: stale (as of Dec 28, 2026, 3:35 AM PT)", "Yahoo rosters: partial (as of Dec 28, 2026, 3:35 AM PT)",
    "Waiver model: unsupported", "Waiver model: unsupported", "Free text without a source.",
  ]), ["Yahoo rosters: stale; partial (as of Dec 28, 2026, 3:35 AM PT)", "Waiver model: unsupported", "Free text without a source."]);
  assert.deepEqual(cc.dedupeEvidence([]), []);
});
