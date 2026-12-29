// V2.3.3.5 Fix Round 1 — Director visual review of the real preview (UX-1..UX-11). SYNTHETIC fixtures only; expected
// strings are written out by hand. Display-only helpers: every figure comes from a backend-shaped payload passed in.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as cc from "./commandCenter.js";

const page = readFileSync(new URL("./DailyMatchupCommandCenter.tsx", import.meta.url), "utf8");
const toolbar = readFileSync(new URL("./MatchupRefreshToolbar.tsx", import.meta.url), "utf8");
const css = readFileSync(new URL("./styles.css", import.meta.url), "utf8");
const NOW = Date.parse("2026-12-29T12:00:00Z");
// Acquisition counts are read about half an hour after the saved import (fresh; a day-old import is stale by design).
const ACQ_NOW = Date.parse("2026-12-28T12:05:00Z");
const TODAY = "2026-12-29";

// Real saved-roster shape (types.ts YahooRosterBaseline.players): player_name, not name.
const yahoo = (id, playerName, slot, status = null) => ({ id, yahoo_player_id: `nba.p.${id}`, player_name: playerName, team: "GSW", position: "PG",
  status, roster_position: slot });
const ilOf = (input) => cc.actionCenterCards({ lineup: { data: null }, today: TODAY, rows: [], scenarios: {}, holdoverRows: [], ...input })
  .find((card) => card.kind === "INJURY / IL");

test("FIX1-UX1: the IL card names the real player from the saved Yahoo roster (player_name), never a generic 'player'", () => {
  const one = ilOf({ rosterPlayers: [yahoo(1, "Stephen Curry", "G", "O"), yahoo(2, "Khaman Maluach", "C")] });
  assert.equal(one.action, "REVIEW IL: Stephen Curry");
  assert.deepEqual(one.players, ["Stephen Curry"]);
  assert.equal(one.reason, "Stephen Curry is listed O in a starting slot (G).");
  const many = ilOf({ rosterPlayers: [yahoo(1, "Stephen Curry", "G", "O"), yahoo(3, "Pascal Siakam", "F", "O"), yahoo(4, "Luka Dončić", "PG", "INJ"),
    yahoo(5, "Dillon Brooks", "BN", "O")] });
  assert.equal(many.action, "REVIEW IL: Stephen Curry +2 more");
  assert.deepEqual(many.players, ["Stephen Curry", "Pascal Siakam", "Luka Dončić"]);
  assert.match(many.reason, /Stephen Curry \(G\), Pascal Siakam \(F\) and Luka Dončić \(PG\) are listed O\/INJ in starting slots\./);
  const healthy = ilOf({ rosterPlayers: [yahoo(7, "Healthy Holder", "IL")] });
  assert.equal(healthy.action, "REVIEW IL: Healthy Holder");
  const open = ilOf({ rosterPlayers: [yahoo(8, "Bench Hurt", "BN", "INJ")], capacity: { open_injury_slots: 1, injured_players_outside_injury_slots: [8] } });
  assert.equal(open.action, "REVIEW IL: Bench Hurt");
  for (const card of [one, many, healthy, open]) {
    assert.doesNotMatch(`${card.action} ${card.reason}`, /\bplayer\b|A player/i, card.action);
    assert.doesNotMatch(JSON.stringify(card), /ACTIVATE|automatic(ally)? (activat|drop)/i);
  }
  // A missing name in the data stays explicit (identity unknown), never the word "player".
  const unnamed = ilOf({ rosterPlayers: [{ id: 9, roster_position: "G", status: "O" }] });
  assert.equal(unnamed.action, "REVIEW IL: Unnamed roster entry 9");
});

const TODAY_ISO = "2026-12-29";
const row = (category, add, drop, over = {}) => ({ category, status: `status ${category}`, blocker: `blocker ${category}`, add_id: add, drop_id: drop,
  add_name: `Add ${add}`, drop_name: `Drop ${drop}`, key: `${add}:${drop}`, scenarioKey: `s-${add}-${drop}`, why: "Reason.", source: "top", ...over });
const move = (add, drop, explanation = null) => ({ decision: "ADD", add_player: { player_id: add, player_name: `Add ${add}` },
  drop_player: { player_id: drop, player_name: `Drop ${drop}` }, comparison: { explanation } });
const incomplete = () => ({ window_start: TODAY_ISO, totals: { state: "INCOMPLETE", baseline_usable_starts: 34, scenario_usable_starts: 34, usable_starts_delta: 0,
  incomplete_dates: ["2026-12-29"] }, historical_rate_estimate: { state: "NOT_ESTIMABLE", baseline: null, scenario: null, delta: null, reasons: [] },
days: [{ date: "2026-12-29" }, { date: "2026-12-30" }] });
const complete = (delta) => ({ window_start: TODAY_ISO, totals: { state: "COMPLETE", baseline_usable_starts: 10, scenario_usable_starts: 11, usable_starts_delta: 1,
  incomplete_dates: [] }, historical_rate_estimate: { state: "AVAILABLE", baseline: 300, scenario: 300 + delta, delta }, days: [] });
const acqCtx = (over = {}) => ({ state: "available", weekly_add_limit: 4, weekly_adds_used: 0, weekly_adds_remaining: 4, yahoo_week: 10,
  as_of: "2026-12-28T11:35:00Z", source: "yahoo", ...over });

test("FIX1-UX3: primary card face fields are short — next step one line, cost one line, drop risk one label; index text never on the face", () => {
  const cost = { permanent_drop: { supported: true, permanent_cost: 190, drop_excess: 5, drop_games_after_window: 38, window_gain: 4, drop_rest_of_season_games: 40,
    drop_window_games: 2 } };
  const breakEven = { drop_name: "Drop 104", permanent_drop: { supported: true, permanent_cost: 0, drop_excess: 0, drop_value: 15, replacement_value: 16.2,
    replacement_name: "Repl", drop_games_after_window: 30, window_gain: 1, drop_rest_of_season_games: 31, drop_window_games: 1 } };
  const view = cc.bestMovesView({ moves: [move(201, 105), move(202, 104, breakEven), move(203, 103, cost)],
    rows: [row("A", 201, 105), row("U", 202, 104), row("U", 203, 103)], scenarios: { "s-201-105": { data: complete(12.5) }, "s-202-104": { data: incomplete() } },
    acquisition: cc.acquisitionStrategy(acqCtx(), { nowMs: ACQ_NOW, readyMove: true }) });
  assert.deepEqual(view.primary.map((card) => card.dropRiskLabel), ["Drop risk: not checked", "Drop risk: none (break-even)", "Drop risk: 190.0 FP long-term"]);
  assert.deepEqual(view.primary.map((card) => card.next), ["Confirm in Yahoo", "Verify the lineup impact before acting", "Verify the lineup impact before acting"]);
  assert.equal(view.primary[0].cost, "Uses 1 of 4 remaining adds");
  for (const card of view.primary) {
    assert.ok(card.dropRiskLabel.length <= 40 && !/×|arithmetic/.test(card.dropRiskLabel), card.dropRiskLabel);
    assert.ok(card.next.length <= 60, card.next);
  }
});

test("FIX1-UX2: alternatives carry one-line figures — KNOWN DATES ONLY starts, FP or NOT ESTIMABLE, a short ranked-lower reason", () => {
  const moves = [move(201, 105), move(202, 105), move(203, 104), move(204, 103), move(205, 102)];
  const rows = moves.map((item, index) => row(index === 0 ? "A" : "U", item.add_player.player_id, item.drop_player.player_id));
  const view = cc.bestMovesView({ moves, rows, scenarios: { "s-204-103": { data: incomplete() }, "s-205-102": { data: complete(-3) } },
    acquisition: cc.acquisitionStrategy(acqCtx(), { nowMs: ACQ_NOW }) });
  assert.equal(view.alternatives.length, 2);
  const [first, second] = view.alternatives;
  assert.match(first.startsText, /^KNOWN DATES ONLY/);
  assert.equal(first.fpText, "FP IMPACT NOT ESTIMABLE");
  assert.equal(second.fpText, "▼ LOSS −3.0 FP");
  assert.equal(second.startsText, "▲ GAIN +1");
  for (const alt of view.alternatives) assert.ok(alt.lowerReason.length <= 80 && !/index/i.test(alt.lowerReason), alt.lowerReason);
});

test("FIX1-UX4: Best Moves header is ONE notice line plus ONE acquisition line", () => {
  const moves = [move(201, 105), move(202, 105), move(203, 104), move(204, 103), move(205, 102)];
  const rows = moves.map((item) => row("U", item.add_player.player_id, item.drop_player.player_id));
  const scenarios = Object.fromEntries(rows.map((item) => [item.scenarioKey, { data: incomplete() }]));
  const acquisition = cc.acquisitionStrategy(acqCtx(), { nowMs: ACQ_NOW, readyMove: false });
  const view = cc.bestMovesView({ moves, rows, scenarios, acquisition });
  const header = cc.bestMovesHeader({ view, acquisition });
  assert.equal(header.code, "HOLD");
  assert.equal(header.notice, "HOLD — no move is ready for Yahoo confirmation. 5 model-supported moves are conditional: lineup impact unverified for Tue, Dec 29, 2026.");
  assert.equal(header.acquisitionLine, "Acquisitions: 0 of 4 used · 4 remaining (Yahoo week 10, as of Dec 28, 2026, 3:35 AM PT) — keeping adds preserves flexibility");
  // READY: the add-now sentence; never "legal"/"allowed".
  const readyAcq = cc.acquisitionStrategy(acqCtx({ weekly_adds_used: 1, weekly_adds_remaining: 3 }), { nowMs: ACQ_NOW, readyMove: true });
  const ready = cc.bestMovesHeader({ view: cc.bestMovesView({ moves: [move(201, 105)], rows: [row("A", 201, 105)], scenarios: { "s-201-105": { data: complete(4) } },
    acquisition: readyAcq }), acquisition: readyAcq });
  assert.equal(ready.code, "READY");
  assert.equal(ready.notice, "READY — 1 move is ready for Yahoo confirmation; Yahoo legality still requires confirmation.");
  assert.match(ready.acquisitionLine, /1 of 4 used · 3 remaining .* — using 1 add now is supported$/);
  // Stale acquisitions: no remaining count presented as current.
  const stale = cc.acquisitionStrategy(acqCtx({ as_of: null }), { nowMs: ACQ_NOW });
  const staleHeader = cc.bestMovesHeader({ view: cc.bestMovesView({ moves: [], rows: [], acquisition: stale, noMove: { text: "The backend found no beneficial move." } }),
    acquisition: stale });
  // Fix Round 2 S-7: the one line now also states NOT ACTIONABLE (the separate box beside it was removed).
  assert.equal(staleHeader.acquisitionLine, "ACQUISITIONS NEED VERIFICATION — moves are NOT ACTIONABLE until the weekly add count is verified in Yahoo.");
  assert.equal(staleHeader.notice, "HOLD — The backend found no beneficial move.");
  // Roster flag: BLOCKED.
  const flagged = cc.bestMovesHeader({ view: cc.bestMovesView({ moves: [move(201, 105)], rows: [row("A", 201, 105)], acquisition: readyAcq, rosterChanged: true }),
    acquisition: readyAcq, rosterChanged: true });
  assert.equal(flagged.code, "BLOCKED");
  assert.match(flagged.notice, /^BLOCKED — /);
  for (const text of [header.notice, header.acquisitionLine, ready.notice, staleHeader.notice, flagged.notice]) {
    assert.doesNotMatch(text, /\blegal\b|allowed|guaranteed|projected|index/i, text);
  }
});

test("FIX1-UX5: the WAIVER MOVE action card is a compact summary pointing to Best Moves (no duplicated reason / next step)", () => {
  const cards = cc.actionCenterCards({ lineup: { data: null }, today: TODAY, rows: [row("U", 202, 105, { why: "Schedule: 4 games vs 3 games, +0.72 index points" })],
    scenarios: { "s-202-105": { data: incomplete() } }, acquisition: cc.acquisitionStrategy(acqCtx(), { nowMs: ACQ_NOW }) });
  const waiver = cards.find((card) => card.kind === "WAIVER MOVE");
  assert.equal(waiver.summary, true);
  assert.equal(waiver.link, "See Best Moves this week");
  assert.doesNotMatch(JSON.stringify(waiver), /index points/);
  assert.equal(waiver.readiness.label, "CONDITIONAL");
});

test("FIX1-UX7: roster rows — NOT CONFIRMED badge for a listed-but-unestablished team game; a shared VERIFY reason is stated once", () => {
  const rows = cc.rosterRowsView({ rows: [
    { player_id: "1", player_name: "Julius Randle", positions: "F, PF", recommended_slot: "BN", usable_starts: 3, unknown_days: 1,
      next_game: "Tue, Dec 29, 2026 @ POR · 7:00 PM PT", schedule_explanation: { inline: "TEAM GAME LISTED — participation NOT ESTABLISHED (STALE); not counted", state: "STALE" } },
    { player_id: "2", player_name: "Khaman Maluach", positions: "C", recommended_slot: "C", usable_starts: 4, next_game: "Wed, Dec 30, 2026 vs PHI · 6:00 PM PT" },
  ], lineup: { fantasy_date: TODAY, optimization_status: "INCOMPLETE", recommended_starters: [], recommended_bench: [] }, today: TODAY });
  assert.equal(rows[0].next_game_badge, "NOT CONFIRMED");
  assert.equal(rows[0].next_game_note, "TEAM GAME LISTED — participation NOT ESTABLISHED (STALE); not counted");
  assert.equal(rows[1].next_game_badge, null);
  assert.equal(cc.sharedTodayReason(rows), "Required evidence is unknown for this date.");
  const mixed = [{ today: { code: "VERIFY", reason: "a" } }, { today: { code: "START", reason: "b" } }];
  assert.equal(cc.sharedTodayReason(mixed), null);
});

test("FIX1-UX8: source refresh vs analysis evidence are labelled distinctly; no technical field names", () => {
  const view = cc.refreshToolbarView({ sources: [{ source: "YAHOO", readiness: "CURRENT", last_success_at: "2026-12-28T11:35:00Z" },
    { source: "NBA", readiness: "CURRENT", last_success_at: "2026-12-28T11:54:00Z" }], controls: { enabled: false, available: false, blocked_code: "REFRESH_CONTROLS_DISABLED",
    backup: { state: "NOT_CONFIGURED", code: "BACKUP_NOT_CONFIGURED" } } }, NOW);
  assert.equal(view.overall.label, "Source refresh");
  assert.equal(cc.analysisEvidenceText({ label: "Stale", reasons: ["a", "b", "c"] }), "Analysis evidence: STALE — 3 gaps");
  assert.equal(cc.analysisEvidenceText({ label: "Complete", reasons: [] }), "Analysis evidence: COMPLETE — no gaps reported");
  assert.equal(cc.analysisEvidenceText({ label: "Partial", reasons: ["a"] }), "Analysis evidence: PARTIAL — 1 gap");
  assert.match(toolbar, /view\.overall\.label/);
});

test("FIX1-UX8/9/10: page structure — no WEEKLY ACQUISITIONS card in section 1, disabled refresh styling, advanced subsections are h3", () => {
  const status = page.slice(page.indexOf('title="DATA STATUS & REFRESH"'), page.indexOf('title="TODAY\'S ACTION CENTER"'));
  assert.doesNotMatch(status, /WEEKLY ACQUISITIONS/);
  assert.doesNotMatch(status, /acquisitionSummary\.source/);
  assert.match(css, /\.v2335-actions \.button:disabled[^}]*background/);
  assert.match(css, /\.v2335-primary:disabled[^}]*background/);
  for (const title of ["INJURED LIST STRATEGY", "All opportunities", "Data timestamps"]) {
    assert.match(page, new RegExp(`title="${title}"[^>]*level=\\{3\\}`), title);
  }
  // UX-6: one weekly presentation (no TODAY / NEXT 7 tiles next to the window cards).
  assert.doesNotMatch(page, /v2335-weekly-facts/);
});
