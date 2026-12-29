import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as view2 from "./matchupView.js";

import {
  analysisWindow,
  formatTimestamp,
  gameLabel,
  gamesHeading,
  groupByStatus,
  isInWindow,
  isIsoDate,
  isStartingSlot,
  normalizeSlot,
  pacificToday,
  playerGamesText,
  savedVsRecommended,
  scheduleCounts,
  scheduleImportedAt,
  scheduleLabel,
  shiftDate,
  statusText,
} from "./matchupView.js";

const page = readFileSync(new URL("./DailyMatchupCommandCenter.tsx", import.meta.url), "utf8");
const app = readFileSync(new URL("./App.tsx", import.meta.url), "utf8");
const api = readFileSync(new URL("./api.ts", import.meta.url), "utf8");
const view = readFileSync(new URL("./matchupView.js", import.meta.url), "utf8");

const row = (overrides = {}) => ({
  player_id: "1", player_name: "P", slot: "BN", status_state: "NO_CURRENT_YAHOO_DESIGNATION",
  schedule_state: "COMPLETE", known_scheduled_games: 1, games: [], ...overrides,
});

test("pacificToday uses the Los Angeles calendar, including across UTC midnight and DST", () => {
  assert.equal(pacificToday(new Date("2026-12-27T07:59:00Z")), "2026-12-26");
  assert.equal(pacificToday(new Date("2026-12-27T08:00:00Z")), "2026-12-27");
  assert.equal(pacificToday(new Date("2027-03-14T09:59:00Z")), "2027-03-14"); // 01:59 PST, DST starts
  assert.equal(pacificToday(new Date("2027-07-01T06:59:00Z")), "2027-06-30"); // 23:59 PDT
});

test("shiftDate is calendar arithmetic across month, year and DST boundaries", () => {
  assert.equal(shiftDate("2026-12-31", 1), "2027-01-01");
  assert.equal(shiftDate("2027-01-01", -1), "2026-12-31");
  assert.equal(shiftDate("2027-03-13", 1), "2027-03-14");
  assert.equal(shiftDate("2027-11-07", 1), "2027-11-08");
  assert.equal(shiftDate("2028-02-28", 1), "2028-02-29");
  assert.throws(() => shiftDate("2026-02-30", 1), RangeError);
  assert.throws(() => shiftDate("not-a-date", 1), RangeError);
});

test("isIsoDate and the 14-day analysis window", () => {
  assert.equal(isIsoDate("2026-12-26"), true);
  assert.equal(isIsoDate("2026-13-01"), false);
  assert.equal(isIsoDate(""), false);
  assert.equal(isIsoDate(null), false);
  assert.deepEqual(analysisWindow("2026-12-26"), { start: "2026-12-26", end: "2027-01-08" });
  assert.equal(isInWindow("2026-12-26", "2026-12-26"), true);
  assert.equal(isInWindow("2027-01-08", "2026-12-26"), true);
  assert.equal(isInWindow("2027-01-09", "2026-12-26"), false);
  assert.equal(isInWindow("2026-12-25", "2026-12-26"), false);
  assert.equal(isInWindow("garbage", "2026-12-26"), false);
});

test("VERIFIED ZERO GAMES only for COMPLETE with zero games; everything else unknown is SCHEDULE UNKNOWN", () => {
  assert.equal(scheduleLabel(row({ schedule_state: "COMPLETE", known_scheduled_games: 0 })).label, "VERIFIED ZERO GAMES");
  assert.equal(scheduleLabel(row({ schedule_state: "COMPLETE", known_scheduled_games: 1 })).label, "1 GAME (VERIFIED)");
  assert.equal(scheduleLabel(row({ schedule_state: "COMPLETE", known_scheduled_games: 2 })).label, "2 GAMES (VERIFIED)");
  for (const state of ["UNKNOWN", "PARTIAL", "STALE", "UNAVAILABLE", "SOMETHING_NEW", undefined]) {
    const zero = scheduleLabel(row({ schedule_state: state, known_scheduled_games: 0 }));
    const missing = scheduleLabel(row({ schedule_state: state, known_scheduled_games: null }));
    assert.equal(zero.label, "SCHEDULE UNKNOWN", `${state} with 0 must not be a verified zero`);
    assert.equal(missing.label, "SCHEDULE UNKNOWN");
    assert.equal(zero.verified, false);
  }
  assert.equal(scheduleLabel(row({ schedule_state: "COMPLETE", known_scheduled_games: null })).label, "SCHEDULE UNKNOWN");
  assert.equal(scheduleLabel(row({ schedule_state: "PARTIAL", known_scheduled_games: 1 })).label, "1 GAME (NOT COMPLETENESS-VERIFIED)");
  assert.equal(scheduleLabel(null).label, "SCHEDULE UNKNOWN");
});

test("game labels never invent an opponent", () => {
  assert.equal(gameLabel({ opponent: "LAL", home_away: "HOME", home_team: "BOS", away_team: "LAL" }), "vs LAL");
  assert.equal(gameLabel({ opponent: "BOS", home_away: "AWAY", home_team: "BOS", away_team: "LAL" }), "@ BOS");
  assert.equal(gameLabel({ opponent: null, home_away: null, home_team: "BOS", away_team: "LAL" }), "LAL @ BOS");
  assert.equal(gameLabel({ opponent: null, home_away: null, home_team: null, away_team: "LAL" }), "Opponent unknown");
  assert.equal(gameLabel(null), "No game data");
});

test("player game text distinguishes verified zero, unknown and an older API without games", () => {
  const games = [{ game_id: "1", opponent: "LAL", home_away: "AWAY", status_label: "7:00 pm ET" }];
  assert.equal(playerGamesText(row({ games })), "@ LAL · 7:00 pm ET");
  assert.equal(playerGamesText(row({ known_scheduled_games: 0 })), "No game (verified)");
  assert.equal(playerGamesText(row({ schedule_state: "UNKNOWN", known_scheduled_games: null })), "Schedule unknown");
  assert.equal(playerGamesText(row({ games: undefined })), "Game details not provided by this API version");
  assert.equal(playerGamesText(row({ games: undefined, schedule_state: "STALE", known_scheduled_games: null })), "Schedule unknown");
});

test("status grouping keeps backend states and routes unrecognized states to Status unknown", () => {
  const groups = groupByStatus([
    row({ player_id: "1", status_state: "EXCLUDED" }), row({ player_id: "2", status_state: "NO_CURRENT_YAHOO_DESIGNATION" }),
    row({ player_id: "3", status_state: "WEIRD" }), row({ player_id: "4", status_state: "UNCERTAIN" }),
  ]);
  assert.deepEqual(groups.map((group) => [group.key, group.players.map((item) => item.player_id)]), [
    ["NO_CURRENT_YAHOO_DESIGNATION", ["2"]], ["UNCERTAIN", ["4"]], ["EXCLUDED", ["1"]], ["UNKNOWN", ["3"]],
  ]);
  assert.deepEqual(groupByStatus(null), []);
});

test("schedule counts and starting-slot detection", () => {
  assert.deepEqual(scheduleCounts([
    row({ known_scheduled_games: 0 }), row({ known_scheduled_games: 2 }),
    row({ schedule_state: "PARTIAL", known_scheduled_games: 1 }), row({ schedule_state: "UNKNOWN", known_scheduled_games: null }),
  ]), { VERIFIED_ZERO: 1, VERIFIED_GAMES: 1, KNOWN_GAMES: 1, COMPLETED: 0, NO_PLAYABLE_LISTED: 0, UNKNOWN: 1 });
  assert.equal(isStartingSlot("PG"), true);
  assert.equal(isStartingSlot("UTIL"), true);
  for (const slot of ["BN", "IL", "IL+", "NA", "", null]) assert.equal(isStartingSlot(slot), false);
});

test("saved vs recommended diff joins on the identity id and never guesses a missing saved slot", () => {
  const roster = [{ id: 1, roster_position: "BN" }, { id: 2, roster_position: "PG" }, { id: 3, roster_position: "C" },
    { id: 4, roster_position: "IL" }, { id: 6, roster_position: null }];
  const starters = [row({ player_id: "1", slot: "PG" }), row({ player_id: "3", slot: "UTIL" }), row({ player_id: "5", slot: "SF" })];
  const bench = [row({ player_id: "2", slot: "BN" }), row({ player_id: "4", slot: "IL" }), row({ player_id: "6", slot: "BN" })];
  const diff = Object.fromEntries(savedVsRecommended(roster, starters, bench).map((item) => [item.player_id, item.change]));
  assert.deepEqual(diff, { 1: "START", 3: "MOVE", 5: "UNKNOWN", 2: "BENCH", 4: "SAME", 6: "UNKNOWN" });
  assert.deepEqual(savedVsRecommended(null, null, null), []);
});

// Copied from qa-work/daily-matchup-command-center/qa-tests/matchupView.qa.test.mjs (QA-DMCC-03 / 03b, defect D1).
// Contract (backend test QA-DMCC-02): when today's verified team game is already Final the lineup row has
// schedule_state COMPLETE, known_scheduled_games 0 (remaining playable) and completed_games 1.
const finishedToday = {
  player_id: "1", player_name: "P", slot: "BN", status_state: "NO_CURRENT_YAHOO_DESIGNATION",
  schedule_state: "COMPLETE", known_scheduled_games: 0, completed_games: 1,
  games: [{ game_id: "0022600123", game_date: "2026-12-26", home_team: "UTA", away_team: "IND",
    opponent: "IND", home_away: "HOME", status_label: "Final" }],
};

test("QA-DMCC-03 a verified date whose only game is already Final is not labelled a verified zero-game day", () => {
  assert.notEqual(scheduleLabel(finishedToday).code, "VERIFIED_ZERO");
  assert.doesNotMatch(scheduleLabel(finishedToday).label, /ZERO/);
  assert.equal(scheduleCounts([finishedToday]).VERIFIED_ZERO, 0);
  assert.doesNotMatch(playerGamesText(finishedToday), /No game/);
});

test("QA-DMCC-03b control: a true verified off-day (0 remaining, 0 completed) stays VERIFIED ZERO GAMES", () => {
  const offDay = { ...finishedToday, completed_games: 0, games: [] };
  assert.equal(scheduleLabel(offDay).label, "VERIFIED ZERO GAMES");
  assert.equal(playerGamesText(offDay), "No game (verified)");
});

test("completed games are labelled GAME COMPLETED and never zero; listed non-playable games are not zero", () => {
  assert.equal(scheduleLabel(finishedToday).label, "GAME COMPLETED (no remaining games)");
  assert.equal(scheduleLabel(finishedToday).code, "COMPLETED");
  assert.equal(playerGamesText(finishedToday), "vs IND · Final");
  assert.equal(scheduleLabel({ ...finishedToday, completed_games: 2 }).label, "2 GAMES COMPLETED (no remaining games)");
  assert.equal(scheduleLabel({ ...finishedToday, games: [] }).label, "GAME COMPLETED (no remaining games)");
  assert.equal(playerGamesText({ ...finishedToday, games: [] }), "Game completed (details unavailable)");
  assert.equal(playerGamesText({ ...finishedToday, games: undefined }), "Game completed (details not provided by this API version)");
  const unverified = scheduleLabel({ ...finishedToday, schedule_state: "PARTIAL", known_scheduled_games: null });
  assert.equal(unverified.label, "GAME COMPLETED (remaining games not verified)");
  assert.equal(unverified.verified, false);
  // Older API without completed_games: zero remaining on a verified date with no listed games stays a verified zero.
  assert.equal(scheduleLabel({ schedule_state: "COMPLETE", known_scheduled_games: 0 }).code, "VERIFIED_ZERO");
  // A listed (e.g. postponed) game with zero remaining and zero completed is never a verified zero.
  const postponed = { ...finishedToday, completed_games: 0, games: [{ ...finishedToday.games[0], status_label: "PPD" }] };
  assert.equal(scheduleLabel(postponed).code, "NO_PLAYABLE_LISTED");
  assert.doesNotMatch(scheduleLabel(postponed).label, /ZERO/);
  assert.equal(playerGamesText(postponed), "vs IND · PPD");
  // A remaining game takes precedence.
  assert.equal(scheduleLabel({ ...finishedToday, known_scheduled_games: 1 }).label, "1 GAME (VERIFIED)");
  assert.deepEqual(scheduleCounts([finishedToday, postponed, { ...finishedToday, completed_games: 0, games: [] }]),
    { VERIFIED_ZERO: 1, VERIFIED_GAMES: 0, KNOWN_GAMES: 0, COMPLETED: 1, NO_PLAYABLE_LISTED: 1, UNKNOWN: 0 });
});

test("saved vs recommended compares slots case-insensitively and reports starters moving to the bench", () => {
  assert.equal(normalizeSlot(" Util "), "UTIL");
  assert.equal(normalizeSlot(null), null);
  const roster = [{ id: 1, roster_position: "Util" }, { id: 2, roster_position: "Util" }, { id: 3, roster_position: "pg" }];
  const starters = [row({ player_id: "1", slot: "UTIL" }), row({ player_id: "3", slot: "PG" })];
  const bench = [row({ player_id: "2", slot: "BN" })];
  const diff = Object.fromEntries(savedVsRecommended(roster, starters, bench).map((item) => [item.player_id, item.change]));
  assert.deepEqual(diff, { 1: "SAME", 3: "SAME", 2: "BENCH" });
});

test("status text falls back to the backend status state, never a guessed designation", () => {
  assert.equal(statusText({ status_label: "Questionable", yahoo_status: "Q", status_state: "UNCERTAIN" }), "Questionable");
  assert.equal(statusText({ status_label: null, yahoo_status: "GTD", status_state: "UNCERTAIN" }), "GTD");
  assert.equal(statusText({ status_label: null, yahoo_status: null, status_state: "UNKNOWN" }), "Status unknown");
  assert.equal(statusText({ status_label: null, yahoo_status: null, status_state: "SOMETHING_NEW" }), "Status unknown");
  assert.equal(statusText({ status_label: null, yahoo_status: null, status_state: "NO_CURRENT_YAHOO_DESIGNATION" }), "No designation");
  assert.equal(statusText({ status_label: null, yahoo_status: null, status_state: "EXCLUDED" }), "Excluded (Yahoo O/OFS/NA)");
  assert.equal(statusText(null), "Status unknown");
});

test("timestamps are Pacific and missing values are explicit", () => {
  assert.equal(formatTimestamp(null), "Not available");
  assert.equal(formatTimestamp("garbage"), "Not available");
  assert.match(formatTimestamp("2026-12-26T15:17:30Z"), /Dec 26, 2026.*7:17.*AM PT/);
});

test("page is read-only, routed, labelled and carries no scoring math", () => {
  assert.match(app, /path="\/matchup" element={<DailyMatchupCommandCenter/);
  assert.match(app, /to="\/matchup"[^>]*>Daily Matchup</);
  assert.match(api, /getLineupContext:/);
  assert.match(api, /\/api\/v1\/lineup\/context/);
  const lineupApi = api.slice(api.indexOf("getLineupContext:"), api.indexOf("getTeamCategoryBaseline:"));
  assert.doesNotMatch(lineupApi, /method:/, "lineup reads are GET-only");
  assert.doesNotMatch(page, /method: "(POST|PUT|DELETE|PATCH)"|api\.(startWaiverRefresh|addPlayer|dropPlayer|executeTransaction|saveLineup)/);
  assert.deepEqual([...new Set(page.match(/api\.\w+(?=\()/g))].sort(),
    ["api.getLineup", "api.getLineupContext", "api.getLineupPlan", "api.getLineupScenarios", "api.getRosters", "api.getWaiverReplacements",
      "api.getWaiverTransactions", "api.getWaivers"],
    "the page only reads (V2.1 adds the waiver board and per-drop replacements GETs); displayed pairs share ONE batched scenario read");
  assert.match(lineupApi, /getLineupScenarios:/, "the batched scenario read lives in the GET-only lineup section");
  assert.match(lineupApi, /\/lineup\/scenarios\?/);
  assert.match(page, /MATCHUP DATA NOT YET VERIFIED/);
  assert.match(page, /CURRENT SAVED LINEUP/);
  assert.match(page, /RECOMMENDED LINEUP/);
  assert.match(page, /historical, not a projection/);
  assert.match(page, /ownership not verified/);
  assert.doesNotMatch(page, /ctx\.ownership_note/, "ownership text is rendered once");
  assert.doesNotMatch(page, /Tip-off times are not shown/);
  assert.match(page, /NBA source status label as of the last schedule import/);
  // V2.2.1 D-06: the duplicate saved-vs-recommended table under ADVANCED DETAILS is removed (one primary roster table).
  assert.doesNotMatch(page, /Compared with saved Yahoo slot as of roster import|Saved Yahoo slot vs recommended slot/);
  assert.doesNotMatch(page, /<h3>Suggested changes<\/h3>/);
  assert.match(page, /aria-live/);
  for (const source of [page, view]) {
    assert.doesNotMatch(source, /\*\s*1\.2|\*\s*1\.5|\*\s*3\b.*(blk|stl)/i, "no fantasy scoring math in the frontend");
  }
});

test("scheduleImportedAt prefers source_freshness.schedule, falls back to schedule_completeness.snapshot_imported_at", () => {
  // Shape observed from the real lineup endpoint: source_freshness has no "schedule" key.
  const realShape = {
    source_freshness: { league: "2026-12-26T15:16:44Z", roster: "2026-12-26T15:17:04Z", settings: "2026-12-26T15:16:44Z",
      availability: "2026-12-26T15:17:04Z", category_scoring: null, acquisition_value: null },
    schedule_completeness: { snapshot_imported_at: "2026-12-26T15:17:30Z" },
  };
  assert.equal(scheduleImportedAt(realShape), "2026-12-26T15:17:30Z");
  assert.equal(scheduleImportedAt({ ...realShape, source_freshness: { schedule: "2026-12-25T10:00:00Z" } }), "2026-12-25T10:00:00Z");
  assert.equal(scheduleImportedAt({ ...realShape, source_freshness: { schedule: null } }), "2026-12-26T15:17:30Z");
  assert.equal(scheduleImportedAt({ source_freshness: {} }), null);
  assert.equal(scheduleImportedAt({ source_freshness: {}, schedule_completeness: { snapshot_imported_at: null } }), null);
  assert.equal(scheduleImportedAt(null), null);
  assert.equal(scheduleImportedAt(undefined), null);
});

test("gamesHeading says Today's games only for Pacific today, otherwise names the date", () => {
  assert.equal(gamesHeading("2026-12-26", "2026-12-26"), "Today's games");
  assert.equal(gamesHeading("2026-12-27", "2026-12-26"), "Games on Sun, Dec 27, 2026");
  assert.equal(gamesHeading("2027-01-08", "2026-12-26"), "Games on Fri, Jan 8, 2027");
  assert.equal(gamesHeading("", "2026-12-26"), "Games");
  assert.equal(gamesHeading("not-a-date", "2026-12-26"), "Games");
});

// ---------------------------------------------------------------------------------------------------------------
// Weekly Points Maximizer (V2). SYNTHETIC fixtures only. Namespace import so each missing helper fails its own test.
// ---------------------------------------------------------------------------------------------------------------

const NOW = new Date("2026-12-26T20:00:00Z");
const production = (value, current) => ({ value, current_season_value: current, basis: "CURRENT_SEASON_BLENDED" });
const synthCandidate = (id, name, overrides = {}) => ({
  player_id: id, player_name: name, roster_decision: "unavailable",
  availability_classification: "UNROSTERED_FROM_COMPLETE_ROSTER_SNAPSHOT",
  availability_evidence: { classification: "UNROSTERED_FROM_COMPLETE_ROSTER_SNAPSHOT", imported_at: "2026-12-26T15:17:04Z",
    label: "UNROSTERED — CONFIRM FA/WAIVER STATE IN YAHOO", actionable: true },
  ...overrides,
});
const synthSwap = (addId, addName, dropId, dropName, { decision = "ADD", explanation = {} } = {}) => ({
  add_player: synthCandidate(addId, addName), drop_player: synthCandidate(dropId, dropName, { availability_classification: "ROSTERED_BY_MANAGER" }),
  mode: "this_week", decision, reasons: [], limitations: [],
  comparison: { explanation: {
    horizon: "Rest of Week", window_start: "2026-12-26", window_end: "2026-12-27", add_name: addName, drop_name: dropName,
    add_player_id: addId, drop_player_id: dropId, add_games: 2, drop_games: 1, add_window_points: 40, drop_window_points: 20,
    window_points_gap: 20, add_production: production(23.7, 24.2), drop_production: production(19.0, 19.6),
    statement: "Synthetic statement.", primary_reason: `Synthetic reason for ${addName}`, omitted: {}, permanent_drop: null,
    ...explanation,
  } },
});
const synthAcquisition = (overrides = {}) => ({
  state: "available", source: "Synthetic league import", as_of: "2026-12-26T15:16:44Z", weekly_adds_used: 1,
  weekly_adds_remaining: 3, weekly_add_limit: 4, yahoo_week: 9, current_priority: 4, claim_clear_at: null, rules: [],
  detail: "Synthetic: 1 of 4 weekly adds used.",
  data_quality: { state: "available", source: "Synthetic", as_of: "2026-12-26T15:16:44Z", detail: "Synthetic acquisition detail." },
  ...overrides,
});
const synthPayload = (overrides = {}) => ({
  decision: "ADD", decision_reasons: ["Synthetic decision reason."],
  top_supported_transactions: [
    synthSwap(201, "Synthetic Add A", 103, "Synthetic Drop C"),
    synthSwap(202, "Synthetic Add B", 104, "Synthetic Drop D"),
    synthSwap(203, "Synthetic Add Hold", 104, "Synthetic Drop D", { decision: "INSUFFICIENT EVIDENCE" }),
    synthSwap(204, "Synthetic Add E", 105, "Synthetic Drop E", { decision: "STREAM" }),
    synthSwap(205, "Synthetic Add F", 103, "Synthetic Drop C"),
    synthSwap(206, "Synthetic Add G", 106, "Synthetic Drop G", { decision: "MUST ADD" }),
    synthSwap(207, "Synthetic Add H", 106, "Synthetic Drop G"),
  ],
  watch_transactions: [synthSwap(208, "Synthetic Watch", 104, "Synthetic Drop D", { decision: "WATCH" })],
  acquisition_context: synthAcquisition(), data_quality: {}, limitations: [],
  ...overrides,
});

test("V2 horizons: three rolling options, never called the Yahoo matchup week", () => {
  assert.deepEqual(view2.HORIZONS.map((h) => h.mode), ["this_week", "next_7_days", "next_14_days"]);
  assert.deepEqual(view2.HORIZONS.map((h) => h.label), ["Rest of week", "Next 7 days", "Next 14 days"]);
  assert.equal(view2.horizonStrategyLabel("next_7_days"), "ROLLING 7-DAY STRATEGY");
  assert.equal(view2.horizonStrategyLabel("next_14_days"), "ROLLING 14-DAY STRATEGY");
  assert.match(view2.horizonStrategyLabel("this_week"), /REST-OF-WEEK STRATEGY/);
  for (const h of view2.HORIZONS) assert.doesNotMatch(view2.horizonStrategyLabel(h.mode), /matchup week/i);
  // Saturday 2026-12-26: rest of week is Sat + Sun; rolling windows are 7 and 14 calendar days.
  assert.deepEqual(view2.horizonDates("2026-12-26", "this_week"), ["2026-12-26", "2026-12-27"]);
  assert.deepEqual(view2.horizonDates("2026-12-27", "this_week"), ["2026-12-27"]);
  assert.equal(view2.horizonDates("2026-12-21", "this_week").length, 7);
  assert.equal(view2.horizonDates("2026-12-26", "next_7_days").at(-1), "2027-01-01");
  assert.equal(view2.horizonDates("2026-12-26", "next_14_days").length, 14);
  assert.deepEqual(view2.horizonDates("bad", "next_7_days"), []);
});

test("V2 ids are normalized: waiver ints and lineup strings join", () => {
  assert.equal(view2.normalizeId(10540), "10540");
  assert.equal(view2.normalizeId("10540"), "10540");
  assert.equal(view2.normalizeId(null), null);
  assert.equal(view2.normalizeId(undefined), null);
  assert.equal(view2.normalizeId(""), null);
});

test("V2 best moves: backend order, at most 5, only MUST ADD/ADD/STREAM, watch listed separately", () => {
  const result = view2.bestMoves(synthPayload(), {});
  assert.deepEqual(result.moves.map((m) => m.add_player.player_id), [201, 202, 204, 205, 206]);
  assert.equal(result.hiddenProtected, 0);
  assert.equal(result.excludedNonActionable, 1);
  assert.deepEqual(result.watch.map((m) => m.add_player.player_id), [208]);
  for (const m of result.moves) assert.ok(["MUST ADD", "ADD", "STREAM"].includes(m.decision));
  assert.deepEqual(view2.bestMoves(null, {}).moves, []);
  assert.deepEqual(view2.bestMoves({ top_supported_transactions: [synthSwap(1, "W", 2, "X", { decision: "WATCH" }),
    synthSwap(3, "P", 4, "Y", { decision: "PASS" })] }, {}).moves, []);
});

test("V2 PROTECTED drops are hidden with a count; OPEN TO DROP and UNDECIDED stay", () => {
  const result = view2.bestMoves(synthPayload(), { "103": "PROTECTED", "104": "OPEN_TO_DROP", "106": "UNDECIDED" });
  assert.deepEqual(result.moves.map((m) => m.add_player.player_id), [202, 204, 206, 207]);
  assert.equal(result.hiddenProtected, 2);
  assert.equal(view2.hiddenProtectedText(2), "2 move(s) hidden because the drop is PROTECTED");
  assert.equal(view2.hiddenProtectedText(0), "");
});

test("V2 protection store is keyed by team, defaults to UNDECIDED and ignores junk", () => {
  const store = new Map();
  const storage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)) };
  assert.notEqual(view2.protectionStorageKey("t.1"), view2.protectionStorageKey("t.2"));
  assert.deepEqual(view2.readProtections(storage, "t.1"), {});
  assert.equal(view2.protectionFor({}, 101), "UNDECIDED");
  const next = view2.writeProtection(storage, "t.1", {}, 101, "PROTECTED");
  assert.deepEqual(next, { "101": "PROTECTED" });
  assert.deepEqual(view2.readProtections(storage, "t.1"), { "101": "PROTECTED" });
  assert.deepEqual(view2.readProtections(storage, "t.2"), {});
  assert.equal(view2.protectionFor(next, "101"), "PROTECTED");
  store.set(view2.protectionStorageKey("t.3"), "{not json");
  assert.deepEqual(view2.readProtections(storage, "t.3"), {});
  store.set(view2.protectionStorageKey("t.4"), JSON.stringify({ "1": "MAYBE", "2": "OPEN_TO_DROP" }));
  assert.deepEqual(view2.readProtections(storage, "t.4"), { "2": "OPEN_TO_DROP" });
  assert.deepEqual(view2.writeProtection(storage, "t.1", next, 101, "UNDECIDED"), {});
  assert.deepEqual(view2.readProtections(null, "t.1"), {});
  assert.deepEqual(view2.PROTECTION_OPTIONS.map((o) => o.label), ["UNDECIDED", "PROTECTED", "OPEN TO DROP"]);
});

test("V2 acquisitions: as-of Pacific, week-scoped, cross-week note, STALE and zero remaining block actions", () => {
  const ok = view2.acquisitionView(synthAcquisition(), "this_week", NOW);
  assert.equal(ok.state, "AVAILABLE");
  assert.equal(ok.actionable, true);
  assert.equal(ok.headline, "1 of 4 weekly adds used · 3 remaining (Yahoo week 9)");
  assert.match(ok.asOfText, /^as of Dec 26, 2026, 7:16 AM PT \(last league import\)$/);
  assert.equal(ok.weekNote, null);
  const rolling = view2.acquisitionView(synthAcquisition(), "next_7_days", NOW);
  assert.equal(rolling.weekNote, "This window can cross into the next Yahoo week; the counts apply only to Yahoo week 9.");
  assert.ok(view2.acquisitionView(synthAcquisition(), "next_14_days", NOW).weekNote);
  const stale = view2.acquisitionView(synthAcquisition({ as_of: "2026-12-25T19:00:00Z" }), "this_week", NOW);
  assert.equal(stale.state, "STALE");
  assert.equal(stale.actionable, false);
  assert.match(stale.headline, /^STALE — /);
  assert.match(stale.blockReason, /older than 24 hours/);
  const none = view2.acquisitionView(synthAcquisition({ weekly_adds_used: 4, weekly_adds_remaining: 0 }), "this_week", NOW);
  assert.equal(none.actionable, false);
  assert.match(none.blockReason, /No weekly adds remaining in Yahoo week 9/);
  for (const ctx of [null, synthAcquisition({ state: "missing" }), synthAcquisition({ weekly_adds_remaining: null })]) {
    const unknown = view2.acquisitionView(ctx, "this_week", NOW);
    assert.equal(unknown.state, "NOT_VERIFIED");
    assert.equal(unknown.headline, "ACQUISITION AVAILABILITY NOT VERIFIED");
    assert.equal(unknown.actionable, false);
  }
  const caveat = view2.acquisitionView(synthAcquisition({ data_quality: { state: "missing", detail: "Synthetic: adds unverified." } }),
    "this_week", NOW, { acquisition_value: { state: "missing", detail: "Synthetic: rolling priority unverified." } });
  assert.deepEqual(caveat.caveats, ["Synthetic: adds unverified.", "Synthetic: rolling priority unverified."]);
  assert.equal(view2.addsConsumedNote(ok), "Uses 1 of the 3 remaining weekly adds (Yahoo week 9).");
  assert.equal(view2.addsConsumedNote(view2.acquisitionView(null, "this_week", NOW)), "Uses 1 weekly add (remaining adds not verified).");
});

test("V2 permanent drop text: null is not applied, 0.0 is break-even arithmetic, >0 is the cost arithmetic", () => {
  const notApplied = view2.permanentDropText(synthSwap(1, "A", 2, "B").comparison.explanation);
  assert.equal(notApplied.code, "NOT_APPLIED");
  assert.equal(notApplied.text, "Long-term drop check not applied (production-led move); compare season FP/G shown");
  const base = { horizon: "Rest of Week", window_gain: 12.5, add_value: 22, drop_value: 15, add_current_season_value: 21,
    drop_current_season_value: 14, replacement_player_id: 9, replacement_name: "Synthetic Replacement", replacement_value: 16.2,
    drop_excess: 0, drop_rest_of_season_games: 40, drop_window_games: 2, drop_games_after_window: 38, permanent_cost: 0,
    supported: true, lower_cost_drop: null, detail: "Synthetic detail." };
  const even = view2.permanentDropText({ drop_name: "Synthetic Drop", permanent_drop: base });
  assert.equal(even.code, "BREAK_EVEN");
  assert.equal(even.text, "Break-even check: Synthetic Drop 15.0 FP/G is not above best available (Synthetic Replacement, 16.2). "
    + "Long-term points given up: 0.0 — arithmetic, not a forecast; assumes replacement is obtainable (FA/waiver unconfirmed)");
  const cost = view2.permanentDropText({ drop_name: "Synthetic Drop", permanent_drop: { ...base, drop_value: 25, replacement_value: 20,
    drop_excess: 5, permanent_cost: 190, supported: false, lower_cost_drop: { player_id: 3, player_name: "Synthetic Cheaper", net: 1,
      window_points_gap: 5, permanent_cost: 0 } } });
  assert.equal(cost.code, "COST");
  assert.equal(cost.text, "5.0 FP/G above replacement × 38 games after window = 190.0 Yahoo FP given up (arithmetic, not a projection)");
  assert.ok(cost.extra.some((line) => /not supported/i.test(line)));
  assert.ok(cost.extra.some((line) => line.includes("Synthetic Cheaper")));
  assert.ok(cost.extra.some((line) => line.includes("40")), "rest-of-season games shown");
  // Zero cost because no games remain after the window is still the cost arithmetic, not "not above replacement".
  const noGames = view2.permanentDropText({ drop_name: "D", permanent_drop: { ...base, drop_value: 25, replacement_value: 20, drop_excess: 5,
    drop_games_after_window: 0, permanent_cost: 0 } });
  assert.equal(noGames.code, "COST");
  assert.match(noGames.text, /× 0 games after window = 0\.0 Yahoo FP given up/);
  for (const result of [notApplied, even, cost]) assert.doesNotMatch(result.text, /no long-term cost/i);
});

test("V2 caution badge when the add's current-season FP/G is below the drop's but the blend is higher", () => {
  const caution = view2.cautionBadge({ add_name: "Synthetic Comeback", drop_name: "Synthetic Steady",
    add_production: production(22.51, 19.03), drop_production: production(19.04, 21.6) });
  assert.equal(caution, "CAUTION: Synthetic Comeback current-season 19.03 FP/G is below Synthetic Steady 21.60 FP/G; "
    + "the backend's blended value (22.51 vs 19.04) ranks the add higher");
  assert.equal(view2.cautionBadge(synthSwap(1, "A", 2, "B").comparison.explanation), null);
  assert.equal(view2.cautionBadge({ add_production: production(22, null), drop_production: production(19, 21) }), null);
  // permanent_drop current-season fields are a fallback source.
  assert.match(view2.cautionBadge({ add_name: "A", drop_name: "B", add_production: production(22, null), drop_production: production(19, null),
    permanent_drop: { add_current_season_value: 18, drop_current_season_value: 20 } }) ?? "", /^CAUTION: A current-season 18.00/);
});

test("V2 games: shown add vs drop; schedule omitted is an evidence gap, never zero", () => {
  const plain = view2.gamesView(synthSwap(1, "A", 2, "B").comparison.explanation);
  assert.equal(plain.text, "2 vs 1 scheduled games (add vs drop)");
  assert.equal(plain.gap, null);
  const omitted = view2.gamesView({ add_games: 2, drop_games: 1, statement: "Production. Schedule is not part of this comparison: x.",
    omitted: { schedule: "synthetic stale schedule (unknown, never zero), so schedule is omitted for every pair." } });
  assert.equal(omitted.gap, "EVIDENCE GAP: schedule is not part of the backend comparison — synthetic stale schedule (unknown, never zero), so schedule is omitted for every pair.");
  const missing = view2.gamesView({ add_games: null, drop_games: null, statement: "Schedule is not part of this comparison.", omitted: {} });
  assert.equal(missing.text, "Scheduled games not reported");
  assert.match(missing.gap, /^EVIDENCE GAP/);
  assert.doesNotMatch(missing.text, /\b0\b/);
});

test("V2 usable starts and points: verified only from the scenario; estimate only when AVAILABLE", () => {
  assert.equal(view2.usableStartsView(null).text, "USABLE STARTS NOT VERIFIED");
  assert.equal(view2.usableStartsView({ error: "HTTP 503" }).text, "USABLE STARTS NOT VERIFIED");
  const scenario = { totals: { state: "COMPLETE", baseline_usable_starts: 10, scenario_usable_starts: 11, usable_starts_delta: 1,
    baseline_scheduled_games: 12, scenario_scheduled_games: 14, scheduled_games_delta: 2, add_usable_starts: 2, drop_usable_starts: 1,
    incomplete_dates: [], reasons: [] },
    historical_rate_estimate: { state: "AVAILABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", baseline: 300, scenario: 312.5, delta: 12.5,
      basis: "Synthetic basis.", reasons: [] } };
  const starts = view2.usableStartsView(scenario);
  assert.equal(starts.verified, true);
  assert.equal(starts.text, "+1 usable start(s) (10 → 11)");
  assert.equal(starts.detail, "Scheduled games +2; the added player starts 2 date(s), the dropped player started 1.");
  const incomplete = view2.usableStartsView({ ...scenario, totals: { ...scenario.totals, state: "INCOMPLETE", incomplete_dates: ["2026-12-27"],
    reasons: ["Synthetic reason."] } });
  assert.equal(incomplete.verified, false);
  assert.equal(incomplete.text, "USABLE STARTS NOT VERIFIED");
  assert.match(incomplete.detail, /1 incomplete date/);
  const points = view2.pointsView(scenario);
  assert.equal(points.available, true);
  assert.equal(points.label, "HISTORICAL-RATE SCENARIO ESTIMATE");
  assert.equal(points.text, "+12.5 Yahoo FP over the window — historical-rate (backend blended FP/G × usable starts); not a projection");
  // V2.3.3.4 FIX1 F1: a numeric estimate needs COMPLETE totals, so the fixture carries the scenario's COMPLETE totals.
  const negative = view2.pointsView({ totals: scenario.totals, historical_rate_estimate: { ...scenario.historical_rate_estimate, delta: -3.3 } });
  assert.match(negative.text, /^−3\.3 Yahoo FP|^-3\.3 Yahoo FP/);
  for (const value of [null, { error: "x" }, { historical_rate_estimate: { state: "NOT_ESTIMABLE", reasons: ["Synthetic gap."], delta: null } }]) {
    const p = view2.pointsView(value);
    assert.equal(p.available, false);
    assert.equal(p.text, "POINTS GAIN NOT YET ESTIMABLE");
  }
  assert.deepEqual(view2.pointsView({ historical_rate_estimate: { state: "NOT_ESTIMABLE", reasons: ["Synthetic gap."] } }).reasons, ["Synthetic gap."]);
});

test("V2 availability caveat wording for unrostered snapshot players", () => {
  const add = synthCandidate(201, "Synthetic Add A");
  assert.equal(view2.availabilityCaveat(add), "Not on any league roster as of Dec 26, 2026, 7:17 AM PT. "
    + "Free-agent vs waiver status and claim timing are not verified — confirm in Yahoo before acting.");
  assert.match(view2.availabilityCaveat({ availability_classification: "OTHER", availability_evidence: null }), /confirm in Yahoo before acting/);
  assert.match(view2.availabilityCaveat(null), /not verified/);
});

test("V2 no-move text carries the backend decision verbatim", () => {
  assert.equal(view2.noMoveText({ decision: "HOLD", decision_reasons: ["Synthetic: nothing clears the bar."] }),
    "NO SAFE MOVE — backend decision: HOLD. Synthetic: nothing clears the bar.");
  assert.match(view2.noMoveText({ decision: "INSUFFICIENT EVIDENCE", decision_reasons: [] }), /^NO SAFE MOVE — backend decision: INSUFFICIENT EVIDENCE/);
  // An actionable backend decision with no listable pair is not "NO SAFE MOVE" (that would contradict the backend).
  const actionable = view2.noMoveText({ decision: "ADD", decision_reasons: ["Synthetic long reason."] });
  assert.doesNotMatch(actionable, /NO SAFE MOVE|Synthetic long reason/);
  assert.match(actionable, /^NO MOVE LISTED — backend decision ADD/);
  assert.equal(view2.noMoveText(null), "NO SAFE MOVE — backend decision not available.");
});

const planDay = (date, overrides = {}) => ({
  fantasy_date: date, optimization_status: "EXACT", recommended_starters: [], recommended_bench: [], open_starting_slots: [],
  known_playable_starts: 0, benched_players_with_games: [], known_unstarted_games: 0, unfilled_starting_opportunities: 0,
  confirmed_open_slot_count: 0, unresolved_open_slot_count: 0, known_scheduled_games: 0, players_with_unknown_schedule: 0,
  historical_value_basis: "Historical", known_value_total: 0, value_complete: true, schedule_coverage: "COMPLETE",
  game_status_uncertainty: [], source_freshness: {}, uncertainty: [], blockers: [], ...overrides,
});

test("V2 weekly opportunities summarize only the window's plan days; estimate only when every day is value-complete", () => {
  const days = [
    planDay("2026-12-26", { known_scheduled_games: 8, known_playable_starts: 6, known_unstarted_games: 2, confirmed_open_slot_count: 1,
      known_value_total: 150.25, benched_players_with_games: [{ player_id: "7", player_name: "Synthetic Bench", eligible_positions: ["C"], known_scheduled_games: 1 }] }),
    planDay("2026-12-27", { known_scheduled_games: 5, known_playable_starts: 5, unresolved_open_slot_count: 2, known_value_total: 100 }),
    planDay("2026-12-28", { known_scheduled_games: 99, known_playable_starts: 99 }),
  ];
  const summary = view2.opportunitySummary(days, ["2026-12-26", "2026-12-27"]);
  assert.equal(summary.scheduled_games, 13);
  assert.equal(summary.usable_starts, 11);
  assert.equal(summary.unstarted_games, 2);
  assert.equal(summary.confirmed_open, 1);
  assert.equal(summary.unresolved_open, 2);
  assert.deepEqual(summary.bench_conflicts, [{ date: "2026-12-26", player_name: "Synthetic Bench", games: 1 }]);
  assert.equal(summary.estimate.available, true);
  assert.equal(summary.estimate.total, 250.25);
  assert.deepEqual(summary.missing_dates, []);
  const partial = view2.opportunitySummary([days[0], planDay("2026-12-27", { value_complete: false, known_value_total: null,
    optimization_status: "INCOMPLETE", players_with_unknown_schedule: 3 })], ["2026-12-26", "2026-12-27", "2026-12-28"]);
  assert.equal(partial.estimate.available, false);
  assert.equal(partial.estimate.total, null);
  assert.deepEqual(partial.missing_dates, ["2026-12-28"]);
  assert.ok(partial.gaps.some((gap) => /2026-12-27.*INCOMPLETE/.test(gap)));
  assert.ok(partial.gaps.some((gap) => /3 player\(s\) with unknown schedule/.test(gap)));
  assert.ok(partial.gaps.some((gap) => /2026-12-28.*not in the plan/.test(gap)));
  assert.equal(view2.opportunitySummary(null, ["2026-12-26"]).estimate.available, false);
});

const assignment = (id, name, slot, games, extra = {}) => ({
  player_id: id, player_name: name, slot, eligible_positions: ["PG"], status_state: "NO_CURRENT_YAHOO_DESIGNATION",
  schedule_state: games === null ? "UNKNOWN" : "COMPLETE", known_scheduled_games: games, historical_fp_g: 20, historical_fp_g_state: "available",
  model_production_value: 22.5, model_production_label: "Synthetic blended value",
  games: games ? [{ game_id: `g${id}`, game_date: "2026-12-26", opponent: "LAL", home_away: "HOME", status_label: "7:00 pm ET" }] : [],
  explanation: [`Synthetic ${name}.`], completed_games: 0, ...extra,
});

test("V2 roster rows merge today's lineup, window plan, saved slots, protection and backend decisions", () => {
  const lineup = { recommended_starters: [assignment("101", "Synthetic Alpha", "PG", 1)],
    recommended_bench: [assignment("103", "Synthetic Charlie", "BN", 0), assignment("104", "Synthetic Delta", "BN", null)] };
  const plan = { days: [
    planDay("2026-12-26", { recommended_starters: [assignment("101", "Synthetic Alpha", "PG", 1)],
      recommended_bench: [assignment("103", "Synthetic Charlie", "BN", 0), assignment("104", "Synthetic Delta", "BN", null)] }),
    planDay("2026-12-27", { recommended_starters: [assignment("101", "Synthetic Alpha", "PG", 1), assignment("103", "Synthetic Charlie", "C", 1)],
      recommended_bench: [assignment("104", "Synthetic Delta", "BN", 1)] }),
    planDay("2026-12-28", { recommended_starters: [assignment("101", "Synthetic Alpha", "PG", 1)] }),
  ] };
  const payload = synthPayload();
  const rows = view2.rosterRows({ lineup, plan, dates: ["2026-12-26", "2026-12-27"], rosterPlayers: [{ id: 101, roster_position: "BN" },
    { id: 103, roster_position: "C" }], protections: { "104": "PROTECTED" }, moves: view2.bestMoves(payload, {}).moves, transactions: payload });
  const byId = Object.fromEntries(rows.map((r) => [r.player_id, r]));
  assert.equal(byId["101"].saved_slot, "BN");
  assert.equal(byId["101"].recommended_slot, "PG");
  assert.equal(byId["101"].change, "START");
  assert.equal(byId["101"].window_games, 2);
  assert.equal(byId["101"].unknown_days, 0);
  assert.equal(byId["101"].usable_starts, 2);
  assert.equal(byId["101"].action_code, "START");
  assert.match(byId["101"].next_game, /vs LAL/);
  assert.equal(byId["103"].change, "BENCH");
  assert.equal(byId["103"].usable_starts, 1);
  assert.equal(byId["103"].action_code, "REVIEW_DROP");
  assert.match(byId["103"].action, /REVIEW DROP — top move adds Synthetic Add A/);
  assert.equal(byId["103"].drop_candidate, "Drop candidate in 2 backend move(s)");
  assert.equal(byId["104"].drop_candidate, "Drop candidate in 3 backend move(s)", "supported and watch pairs both count");
  assert.equal(byId["101"].drop_candidate, "Not evaluated here — see Waiver Center");
  assert.equal(byId["101"].blended_fp_g, 22.5, "the backend blended value is exposed separately from the current-season FP/G");
  assert.equal(byId["101"].historical_fp_g, 20);
  assert.ok(rows.every((row) => !("roster_decision" in row)), "no roster decision is invented");
  assert.equal(byId["104"].window_games, 1);
  assert.equal(byId["104"].unknown_days, 1, "unknown schedule is counted as unknown, never zero");
  assert.equal(byId["104"].protection, "PROTECTED");
  assert.notEqual(byId["104"].action_code, "REVIEW_DROP", "a protected player is never a drop action");
  assert.equal(byId["104"].saved_slot, null);
  const noPlan = view2.rosterRows({ lineup, plan: null, dates: ["2026-12-26"], rosterPlayers: null, protections: {}, moves: [], transactions: null });
  assert.equal(noPlan[0].window_games, null);
  assert.equal(noPlan[0].usable_starts, null);
  assert.equal(noPlan[0].drop_candidate, "Not evaluated here — see Waiver Center");
  assert.deepEqual(view2.rosterRows({ lineup: null }), []);
});

test("V2 roster sort, filter and search", () => {
  const rows = [
    { player_id: "1", player_name: "Synthetic Bravo", historical_fp_g: 20, window_games: 3, usable_starts: 2, action_code: "START", protection: "UNDECIDED" },
    { player_id: "2", player_name: "Synthetic Alpha", historical_fp_g: null, window_games: null, usable_starts: null, action_code: "SAME", protection: "PROTECTED" },
    { player_id: "3", player_name: "Synthetic Charlie", historical_fp_g: 30, window_games: 1, usable_starts: 1, action_code: "REVIEW_DROP", protection: "OPEN_TO_DROP" },
  ];
  assert.deepEqual(view2.sortRosterRows(rows, "player_name", "asc").map((r) => r.player_id), ["2", "1", "3"]);
  assert.deepEqual(view2.sortRosterRows(rows, "historical_fp_g", "desc").map((r) => r.player_id), ["3", "1", "2"], "unknown last");
  assert.deepEqual(view2.sortRosterRows(rows, "historical_fp_g", "asc").map((r) => r.player_id), ["1", "3", "2"], "unknown last");
  assert.deepEqual(rows.map((r) => r.player_id), ["1", "2", "3"], "sort does not mutate");
  assert.deepEqual(view2.filterRosterRows(rows, { query: "  charl ", action: "ALL" }).map((r) => r.player_id), ["3"]);
  assert.deepEqual(view2.filterRosterRows(rows, { query: "", action: "REVIEW_DROP" }).map((r) => r.player_id), ["3"]);
  assert.deepEqual(view2.filterRosterRows(rows, { query: "", action: "LINEUP_CHANGE" }).map((r) => r.player_id), ["1"]);
  assert.deepEqual(view2.filterRosterRows(rows, { query: "", action: "PROTECTED" }).map((r) => r.player_id), ["2"]);
  assert.equal(view2.filterRosterRows(rows, {}).length, 3);
});

test("V2 sources: no hard-coded real player names, no banned wording, no client scoring", () => {
  // V2.3 Fix Round 2 (guardian MINOR-3): the V2.3 presentation helper module is scanned too.
  const dashboard = readFileSync(new URL("./matchupDashboard.js", import.meta.url), "utf8");
  // V2.3.1: the reliability helper module is scanned too.
  const reliability = readFileSync(new URL("./matchupReliability.js", import.meta.url), "utf8");
  for (const source of [page, view, dashboard, reliability]) {
    assert.doesNotMatch(source, /risk-free|safe drop|no downside|probabilit|no long-term cost/i);
    assert.doesNotMatch(source, /Maluach|Isaiah Joe|Porter|Grimes|Huerter|Kris Dunn|Derrick Jones/);
    assert.doesNotMatch(source, /window_points_gap|add_window_points/, "scheduled-games × FP/G is never shown as a points gain");
  }
  assert.match(page, /WEEKLY POINTS MAXIMIZER/);
  assert.match(page, /Daily Matchup Command Center/);
  assert.match(page, /OPEN FULL WAIVER COMMAND CENTER/);
  // V2.3 layout (owner-approved Hybrid Dashboard): ADVANCED DETAILS became ADVANCED ANALYSIS; the numbered V2.1 sections
  // became MY FANTASY DASHBOARD / BEST MOVES / MY ROSTER / INJURED LIST STRATEGY, and COMPARE A PLAYER + WEEKLY POINTS
  // OPPORTUNITIES moved (unnumbered) into ADVANCED ANALYSIS. The full opportunity table is under VIEW ALL OPPORTUNITIES.
  assert.match(page, /ADVANCED ANALYSIS/);
  assert.match(page, /"BEST MOVES"/);
  assert.match(page, /"MY ROSTER"/);
  assert.match(page, /"COMPARE A PLAYER"/);
  assert.match(page, /"WEEKLY POINTS OPPORTUNITIES"/);
  assert.match(page, /VIEW ALL OPPORTUNITIES/);
  assert.match(page, /My roster and lineup — /);
});

// ---- Director fix round r2 (synthetic) ------------------------------------------------------------------------

test("r2 D-01: all supported moves hidden by protection is its own state, never NO SAFE MOVE", () => {
  const payload = synthPayload({ decision_reasons: ["Synthetic long backend reason dump."] });
  const text = view2.allHiddenText(3, payload);
  assert.match(text, /^ALL 3 SUPPORTED MOVES ARE HIDDEN BY YOUR PROTECTION SETTINGS/);
  assert.match(text, /Backend decision: ADD/);
  assert.doesNotMatch(text, /NO SAFE MOVE|Synthetic long backend reason dump/);
  assert.equal(view2.allHiddenText(0, payload), "");
  const result = view2.bestMoves(payload, { "103": "PROTECTED", "104": "PROTECTED", "105": "PROTECTED", "106": "PROTECTED" });
  assert.equal(result.moves.length, 0);
  assert.equal(result.hiddenProtected, 6);
});

const scenarioWith = ({ starts = 0, delta = 5, state = "AVAILABLE", totalsState = "COMPLETE" } = {}) => ({
  totals: { state: totalsState, baseline_usable_starts: 10, scenario_usable_starts: 10 + starts, usable_starts_delta: starts,
    baseline_scheduled_games: 12, scenario_scheduled_games: 13, scheduled_games_delta: 1, add_usable_starts: 1, drop_usable_starts: 1,
    incomplete_dates: totalsState === "COMPLETE" ? [] : ["2026-12-27"], reasons: [] },
  historical_rate_estimate: state === "AVAILABLE"
    ? { state, label: "HISTORICAL-RATE SCENARIO ESTIMATE", baseline: 300, scenario: 300 + delta, delta, basis: "Synthetic.", reasons: [] }
    : { state, baseline: null, scenario: null, delta: null, reasons: ["Synthetic gap."] },
});

test("r2 D-02: lineup scenario conflict flags (display gate, order unchanged)", () => {
  const move = synthSwap(201, "Synthetic Add A", 103, "Synthetic Drop C");
  const blocking = view2.scenarioConflict(move, scenarioWith({ starts: -1, delta: -18 }));
  assert.equal(blocking.blocking, true);
  assert.match(blocking.text, /^LINEUP SCENARIO CONFLICT/);
  assert.match(blocking.text, /backend decision ADD/);
  assert.match(blocking.text, /−1 usable start\(s\)/);
  assert.match(blocking.text, /−18\.0 Yahoo FP historical-rate/);
  assert.match(blocking.text, /the backend pair score is not a usable-start projection; review before acting/);
  assert.equal(view2.scenarioConflict(move, scenarioWith({ starts: 0, delta: 0 })).blocking, true, "a zero estimate is a conflict");
  const caution = view2.scenarioConflict(move, scenarioWith({ starts: -1, delta: 4.5 }));
  assert.equal(caution.blocking, false, "a start loss with a positive estimate stays actionable");
  assert.match(caution.text, /−1 usable start\(s\)/);
  assert.match(caution.text, /\+4\.5 Yahoo FP/);
  const notEstimable = view2.scenarioConflict(move, scenarioWith({ starts: -1, state: "NOT_ESTIMABLE" }));
  assert.equal(notEstimable.blocking, false);
  assert.match(notEstimable.text, /estimate not available/);
  assert.equal(view2.scenarioConflict(move, scenarioWith({ starts: 1, delta: 5 })), null);
  assert.equal(view2.scenarioConflict(move, scenarioWith({ starts: 0, state: "NOT_ESTIMABLE" })), null);
  assert.equal(view2.scenarioConflict(move, scenarioWith({ starts: -1, state: "NOT_ESTIMABLE", totalsState: "INCOMPLETE" })), null,
    "unverified starts are never a conflict");
  assert.equal(view2.scenarioConflict(move, null), null);
  assert.equal(view2.scenarioConflict(move, { error: "HTTP 503" }), null);
  // The gate never reorders: bestMoves output is untouched by scenarios.
  assert.deepEqual(view2.bestMoves(synthPayload(), {}).moves.map((m) => m.add_player.player_id), [201, 202, 204, 205, 206]);
  // Actionability: acquisition gate AND no blocking conflict.
  const acquisition = view2.acquisitionView(synthAcquisition(), "this_week", NOW);
  assert.deepEqual(view2.moveActionability(acquisition, blocking), { actionable: false,
    reason: "Historical-rate scenario estimate is not positive (−18.0 Yahoo FP); see LINEUP SCENARIO CONFLICT." });
  assert.deepEqual(view2.moveActionability(acquisition, caution), { actionable: true, reason: null });
  assert.deepEqual(view2.moveActionability(acquisition, null), { actionable: true, reason: null });
  const stale = view2.acquisitionView(synthAcquisition({ as_of: "2026-12-20T00:00:00Z" }), "this_week", NOW);
  assert.equal(view2.moveActionability(stale, null).actionable, false);
  assert.equal(view2.moveActionability(stale, null).reason, stale.blockReason);
});

test("r2 D-07: long-term (ROS) protection compares season FP/G and remaining games from the payload only", () => {
  const ros = (value, games) => ({ value, games, season: "2026-27", label: "Synthetic season evidence" });
  const move = synthSwap(201, "Synthetic Add A", 103, "Synthetic Drop C");
  move.add_player = { ...move.add_player, ros: ros(24.21, 19), schedule: { rest_of_season_games: 50 } };
  move.drop_player = { ...move.drop_player, ros: ros(19.6, 30), schedule: { rest_of_season_games: 52 } };
  const view = view2.rosComparison(move);
  assert.equal(view.title, "LONG-TERM (ROS) PROTECTION");
  assert.deepEqual(view.lines, [
    "Drop Synthetic Drop C: season FP/G 19.60 (30 games, 2026-27) · rest-of-season games 52",
    "Add Synthetic Add A: season FP/G 24.21 (19 games, 2026-27) · rest-of-season games 50",
  ]);
  assert.match(view.note, /season-to-date, not a projection/);
  assert.equal(view.permanent, null);
  const checked = synthSwap(201, "Synthetic Add A", 103, "Synthetic Drop C", { explanation: { permanent_drop: {
    permanent_cost: 12, window_gain: 20, drop_value: 21, replacement_value: 19, replacement_name: "Synthetic Repl", drop_window_games: 1,
    drop_games_after_window: 6, drop_rest_of_season_games: 7, supported: true, lower_cost_drop: null, detail: null } } });
  const withCheck = view2.rosComparison(checked);
  assert.match(withCheck.lines[0], /season FP\/G unknown · rest-of-season games 7/, "the backend check's remaining games are used");
  assert.match(withCheck.lines[1], /season FP\/G unknown · rest-of-season games unknown/, "missing values are unknown, never zero");
  assert.match(withCheck.permanent, /Backend permanent-drop check: 6 games after the window/);
});

// ---- r3: failed scenario reads are not cached; cached successes are invalidated per horizon ----------------

test("r3 scenarioKeysToFetch refetches missing and failed keys but keeps successes", () => {
  const cache = {
    "1:2:this_week": { data: { totals: {} } },
    "3:2:this_week": { error: "Synthetic: busy (HTTP 503)." },
  };
  assert.deepEqual(view2.scenarioKeysToFetch(["1:2:this_week", "3:2:this_week", "4:2:this_week"], cache),
    ["3:2:this_week", "4:2:this_week"]);
  assert.deepEqual(view2.scenarioKeysToFetch([], cache), []);
  assert.deepEqual(view2.scenarioKeysToFetch(["1:2:this_week"], {}), ["1:2:this_week"]);
});

test("r3 invalidateScenarioMode drops only the reloaded horizon's entries and never mutates the cache", () => {
  const cache = {
    "1:2:this_week": { data: {} },
    "3:2:this_week": { error: "x" },
    "1:2:next_7_days": { data: {} },
    "1:2:next_14_days": { data: {} },
  };
  const next = view2.invalidateScenarioMode(cache, "this_week");
  assert.deepEqual(Object.keys(next).sort(), ["1:2:next_14_days", "1:2:next_7_days"]);
  assert.equal(Object.keys(cache).length, 4);
  // "next_7_days" must not match a suffix of another mode.
  assert.deepEqual(Object.keys(view2.invalidateScenarioMode(cache, "next_7_days")).sort(),
    ["1:2:next_14_days", "1:2:this_week", "3:2:this_week"]);
});

// ---- V2.1: daily strategy + visible waiver recommendations (RED first; synthetic) -----------------------------

const conflictCapacity = (overrides = {}) => ({
  state: "conflicting", transaction_shape: "UNDETERMINED", assignment_as_of: "2026-12-26",
  headline: "ROSTER CAPACITY NEEDS A YAHOO REFRESH",
  blockers: ["Synthetic Injured Star occupy an injury slot, but persisted Yahoo eligibility no longer lists that slot. Resolve the roster in Yahoo (activate or move the player) before relying on capacity."],
  assignments: [
    { player_id: 901, player_name: "Synthetic Injured Star", positions: "PG,SG", roster_slot: "IL", slot_kind: "injury", yahoo_status: "D",
      status_label: "D · UNKNOWN", eligible_positions_known: true, eligible_injury_slots: [], injured: true, injury_note: "Quadriceps" },
    { player_id: 902, player_name: "Synthetic Legit IL", positions: "C", roster_slot: "IL", slot_kind: "injury", yahoo_status: "O",
      status_label: "O", eligible_positions_known: true, eligible_injury_slots: ["IL"], injured: true, injury_note: "Knee" },
    { player_id: 903, player_name: "Synthetic Bench Wing", positions: "SF", roster_slot: "BN", slot_kind: "bench", yahoo_status: null,
      eligible_positions_known: true, eligible_injury_slots: [], injured: false, injury_note: null },
  ],
  ...overrides,
});
// V2.2: the shared transaction_eligibility is CLEAR on an actionable roster (a missing one fails closed).
const clearEligibility = () => ({ state: "CLEAR", label: "CLEAR", headline: "Synthetic: no IL holdover.", reasons: [], il_holdovers: [],
  // V2.2.1: per-type eligibility is required; a legacy object without it fails closed.
  by_transaction_type: ["ADD_ONLY", "ADD_DROP", "MOVE_TO_IL_THEN_ADD"].map((transaction_type) => ({ transaction_type, capacity: transaction_type === "ADD_ONLY" ? "SUPPORTED" : "REQUIRES_DROP", state: "CLEAR", basis: "PERSISTED_EVIDENCE", label: "CLEAR", reasons: [], unverified_checks: [] })) });
const availableCapacity = () => ({ state: "available", transaction_shape: "ADD_DROP", assignment_as_of: "2026-12-26", blockers: [], assignments: [],
  transaction_eligibility: clearEligibility() });
const blockedCandidate = (id, name, rank, action = "INSUFFICIENT EVIDENCE") => ({
  player_id: id, player_name: name, recommended_action: action, verdict: "CANNOT_EVALUATE", decision_rank: rank,
  decision_support_class: "MEASURED", evidence_blockers: ["Synthetic capacity blocker: roster capacity is conflicting."], comparison: null,
});
const conflictBoard = () => ({
  mode: "this_week", recommended_action_type: "INSUFFICIENT_EVIDENCE", roster_capacity: conflictCapacity(),
  candidates: [blockedCandidate(301, "Synthetic Target Three", 3), blockedCandidate(302, "Synthetic Target One", 1), blockedCandidate(303, "Synthetic Target Seven", 7)],
  roster: [
    { player_id: 501, player_name: "Synthetic Review Big", roster_decision: "review_replacement" },
    { player_id: 502, player_name: "Synthetic Review Wing", roster_decision: "review_replacement" },
    { player_id: 503, player_name: "Synthetic Keeper", roster_decision: "keep_on_measured_model" },
    { player_id: 901, player_name: "Synthetic Injured Star", roster_decision: "unavailable" },
  ],
});
const conflictTransactions = () => ({
  mode: "this_week", decision: "INSUFFICIENT EVIDENCE", decision_reasons: ["Synthetic: roster capacity is conflicting."],
  top_supported_transactions: [], watch_transactions: [], evaluated_pair_count: 0, roster_capacity: conflictCapacity(),
});
const streamReplacements = () => ({
  mode: "this_week", roster_capacity: conflictCapacity(), recommended_action_type: "ADD_DROP",
  drop_summary: { drop_player_id: 502, drop_player_name: "Synthetic Review Wing", decision: "review_replacement", result: "STREAM",
    headline: "SUPPORTED ADD — ADD Synthetic Streamer / DROP Synthetic Review Wing", best_valid_replacement_id: 401, watch_candidate_id: null },
  candidates: [
    { player_id: 401, player_name: "Synthetic Streamer", recommended_action: "STREAM", verdict: "SUPPORTED_ADD", verdict_text: "Synthetic supported.",
      comparison: { player_id: 502, player_name: "Synthetic Review Wing", net_improvement: 0.12 }, evidence_blockers: [] },
    { player_id: 402, player_name: "Synthetic Watcher", recommended_action: "WATCH", verdict: "WATCH_ONLY", verdict_text: "Synthetic sample gate.",
      comparison: { player_id: 502, player_name: "Synthetic Review Wing", net_improvement: 0.2 }, evidence_blockers: ["Synthetic sample gate."] },
    { player_id: 403, player_name: "Synthetic Pass", recommended_action: "PASS", verdict: "DO_NOT_ADD",
      comparison: { player_id: 502, player_name: "Synthetic Review Wing", net_improvement: -0.1 }, evidence_blockers: [] },
  ],
});
const swap = (add, addName, drop, dropName, decision = "STREAM") => ({
  add_player: { player_id: add, player_name: addName }, drop_player: { player_id: drop, player_name: dropName }, decision,
  comparison: { net_improvement: 0.3, explanation: { primary_reason: `Synthetic reason ${addName}.` } }, reasons: [], limitations: [],
});
const actionableTransactions = () => ({
  mode: "this_week", decision: "STREAM", decision_reasons: [], roster_capacity: availableCapacity(),
  top_supported_transactions: [swap(201, "Synthetic Add A", 501, "Synthetic Review Big"), swap(202, "Synthetic Add B", 502, "Synthetic Review Wing")],
  watch_transactions: [swap(203, "Synthetic Watch Add", 501, "Synthetic Review Big", "WATCH")], evaluated_pair_count: 10,
});
const okAcquisition = { actionable: true, blockReason: null };

test("V2.1 RED 1: the TODAY window exists and maps to a single Pacific date", () => {
  assert.ok(Array.isArray(view2.ANALYSIS_WINDOWS), "ANALYSIS_WINDOWS exported");
  assert.deepEqual(view2.ANALYSIS_WINDOWS.map((w) => w.id), ["today", "tomorrow", "this_week", "next_7_days", "next_14_days"]);
  assert.deepEqual(view2.ANALYSIS_WINDOWS.map((w) => w.label), ["TODAY", "TOMORROW", "REST OF WEEK", "NEXT 7 DAYS", "NEXT 14 DAYS"]);
  const today = view2.windowRequest("today", "2026-12-26");
  assert.deepEqual(today.dates, ["2026-12-26"]);
  assert.equal(today.daily, true);
});

test("V2.1 RED 2: the TOMORROW window exists and maps to Pacific today + 1", () => {
  const tomorrow = view2.windowRequest("tomorrow", "2026-12-26");
  assert.deepEqual(tomorrow.dates, ["2026-12-27"]);
  assert.equal(tomorrow.daily, true);
  assert.equal(view2.windowRequest("tomorrow", "2026-12-31").lineupDate, "2027-01-01");
});

test("V2.1 RED 3: every window selection changes the lineup date, scenario window and waiver mode per the 03 mapping", () => {
  const T = "2026-12-26";
  const table = Object.fromEntries(["today", "tomorrow", "this_week", "next_7_days", "next_14_days"].map((id) => {
    const r = view2.windowRequest(id, T);
    return [id, [r.lineupDate, r.scenarioWindow, r.waiverMode, r.daily]];
  }));
  assert.deepEqual(table, {
    today: [T, "today", "this_week", true],
    tomorrow: ["2026-12-27", "tomorrow", "this_week", true],
    this_week: [T, "this_week", "this_week", false],
    next_7_days: [T, "next_7_days", "next_7_days", false],
    next_14_days: [T, "next_14_days", "next_14_days", false],
  });
  assert.match(view2.windowRequest("this_week", T).note, /rolling-to-Sunday fallback; Yahoo matchup bounds unverified/);
  assert.match(view2.windowRequest("today", T).note, /SINGLE PACIFIC DATE/);
  assert.equal(view2.windowRequest("bogus", T), null);
  // The page derives every request from the window mapping.
  assert.match(page, /windowRequest\(/);
});

test("V2.1 RED 4: named board candidates stay visible (Category B, backend decision_rank order) when the capacity gate blocks every pair", () => {
  const rows = view2.opportunityRows({ windowId: "this_week", transactions: conflictTransactions(), board: conflictBoard(),
    replacements: [], scenarios: {}, protections: {}, acquisition: okAcquisition });
  const boardRows = rows.filter((row) => row.source === "board");
  assert.deepEqual(boardRows.map((row) => row.add_name), ["Synthetic Target One", "Synthetic Target Three", "Synthetic Target Seven"]);
  assert.ok(boardRows.every((row) => row.category === "B"));
  assert.deepEqual(boardRows.map((row) => row.rank), ["B1", "B2", "B3"]);
  assert.equal(rows.filter((row) => row.category === "A").length, 0);
});

test("V2.1 RED 5: every blocked or watch row carries a blocker and an unblock condition", () => {
  const rows = view2.opportunityRows({ windowId: "this_week", transactions: conflictTransactions(), board: conflictBoard(),
    replacements: [streamReplacements()], scenarios: {}, protections: {}, acquisition: okAcquisition });
  assert.ok(rows.length >= 4);
  for (const row of rows.filter((item) => item.category !== "A")) {
    assert.ok(typeof row.blocker === "string" && row.blocker.length > 0, `blocker for ${row.add_name}`);
    assert.ok(typeof row.unblock === "string" && row.unblock.length > 0, `unblock for ${row.add_name}`);
    assert.ok(typeof row.why === "string" && row.why.length > 0, `why for ${row.add_name}`);
  }
  // Daily windows demote supported pairs with TRANSACTION TIMING NOT VERIFIED.
  const daily = view2.opportunityRows({ windowId: "tomorrow", transactions: actionableTransactions(), board: null,
    replacements: [], scenarios: {}, protections: {}, acquisition: okAcquisition });
  assert.equal(daily.filter((row) => row.category === "A").length, 0);
  assert.ok(daily.filter((row) => row.source === "top").every((row) => /TRANSACTION TIMING NOT VERIFIED/.test(row.blocker)));
});

test("V2.1 RED 6: COMPARE A PLAYER — a selected roster player yields up to 5 backend-ordered targets and a section on the page", () => {
  const targets = view2.compareTargets(streamReplacements(), 5);
  assert.deepEqual(targets.map((t) => t.player_id), [401, 402, 403]);
  assert.equal(view2.compareTargets({ candidates: Array.from({ length: 9 }, (_, i) => ({ player_id: i + 1, player_name: `S${i}` })) }, 5).length, 5);
  assert.deepEqual(view2.compareTargets(null, 5), []);
  const drops = view2.dropCandidates({ board: conflictBoard(), transactions: actionableTransactions(), protections: { 502: "PROTECTED", 503: "OPEN_TO_DROP" }, limit: 3 });
  assert.deepEqual(drops.map((d) => d.player_id), [503, 501], "OPEN TO DROP first, then backend review_replacement order; PROTECTED and unavailable excluded");
  assert.equal(drops[0].player_id, 503, "OPEN TO DROP first");
  assert.ok(!drops.some((d) => d.player_id === 502), "PROTECTED never a drop candidate");
  assert.ok(drops.length <= 3);
  assert.match(page, /COMPARE A PLAYER/);
});

test("V2.1 RED 7: an invalid IL slot is a fail-closed blocker card; replacements STREAM under a conflicting capacity is Category C", () => {
  const cards = view2.ilBlockerCards(conflictCapacity());
  assert.equal(cards.length, 1);
  const card = cards[0];
  assert.equal(card.player_name, "Synthetic Injured Star");
  assert.equal(card.slot, "IL");
  assert.match(card.status, /D/);
  assert.match(card.eligibility, /no longer lists IL/);
  assert.match(card.snapshot, /2026-12-26/);
  assert.ok(card.rule.length > 0 && card.unblock.length > 0);
  assert.deepEqual(view2.ilBlockerCards(availableCapacity()), []);
  const rows = view2.opportunityRows({ windowId: "this_week", transactions: conflictTransactions(), board: conflictBoard(),
    replacements: [streamReplacements()], scenarios: {}, protections: {}, acquisition: okAcquisition });
  assert.equal(rows.filter((row) => row.category === "A").length, 0, "never actionable under a conflicting capacity");
  const streamer = rows.find((row) => row.add_name === "Synthetic Streamer");
  assert.equal(streamer.category, "C");
  assert.match(streamer.status, /BLOCKED: ROSTER LEGALITY/);
  const order = rows.map((row) => row.category).join("");
  assert.match(order, /^A*B*C*$/, "A, then B, then C");
  const reason = view2.noMoveReason({ rows, transactions: conflictTransactions(), board: conflictBoard(), failed: false });
  assert.equal(reason.code, "ENGINE_COULD_NOT_EVALUATE");
  assert.match(reason.header, /NO VERIFIED ACTIONABLE MOVE/);
});

test("V2.1 RED 8: an unsupported FP difference is never rendered as a number", () => {
  const notEstimable = view2.fpDifferenceText({ historical_rate_estimate: { state: "NOT_ESTIMABLE", delta: 12.5, reasons: ["Synthetic: unknown value."] } });
  assert.equal(notEstimable.available, false);
  assert.doesNotMatch(notEstimable.text, /\d/);
  assert.match(notEstimable.text, /NOT ESTIMABLE/);
  // V2.3.3.4 FIX1 F1: a numeric FP needs COMPLETE totals (the fixture previously had none).
  const available = view2.fpDifferenceText({ totals: { state: "COMPLETE" }, historical_rate_estimate: { state: "AVAILABLE", delta: 4.25, reasons: [] } });
  assert.equal(available.available, true);
  assert.match(available.text, /\+4\.3/);
  assert.match(available.label, /HISTORICAL-RATE SCENARIO ESTIMATE/);
  assert.equal(view2.fpDifferenceText(null).available, false);
  assert.equal(view2.fpDifferenceText({ error: "x", historical_rate_estimate: { state: "AVAILABLE", delta: 3 } }).available, false);
});

// ---- V2.1 fix round r2 (RED first; synthetic) -----------------------------------------------------------------

const okScenario = (start = "2026-12-26", delta = 5) => ({ window_start: start,
  totals: { state: "COMPLETE", usable_starts_delta: 1, baseline_usable_starts: 10, scenario_usable_starts: 11 },
  historical_rate_estimate: { state: "AVAILABLE", delta, reasons: [] } });
const scenarioMap = (windowId, entry, date) => Object.fromEntries([[201, 501], [202, 502]].map(([add, drop]) =>
  [view2.scenarioKeyFor(add, drop, windowId, date), entry]));

test("V2.1 r2 F1: a top pair with a missing or pending scenario is B (LINEUP CHECK NOT VERIFIED), an ERROR scenario is C, never A", () => {
  const base = { windowId: "this_week", transactions: actionableTransactions(), board: null, replacements: [], protections: {}, acquisition: okAcquisition };
  const pending = view2.opportunityRows({ ...base, scenarios: {} });
  assert.equal(pending.filter((row) => row.category === "A").length, 0, "no A while the lineup check is missing/pending");
  for (const row of pending.filter((item) => item.source === "top")) {
    assert.equal(row.category, "B");
    assert.match(row.blocker, /LINEUP CHECK NOT VERIFIED/);
    assert.doesNotMatch(row.status, /^ACTIONABLE/);
  }
  const failed = view2.opportunityRows({ ...base, scenarios: scenarioMap("this_week", { error: "BUSY (HTTP 503)." }) });
  assert.equal(failed.filter((row) => row.category === "A").length, 0, "scenario batch 503 -> 0 A rows");
  assert.ok(failed.filter((row) => row.source === "top").every((row) => row.category === "C" && /LINEUP CHECK/.test(row.status)));
  assert.equal(view2.noMoveReason({ rows: failed, transactions: actionableTransactions(), board: null }).code, "NONE_PASSED_ELIGIBILITY");
  const verified = view2.opportunityRows({ ...base, scenarios: scenarioMap("this_week", { data: okScenario() }) });
  assert.equal(verified.filter((row) => row.category === "A").length, 2, "a verified lineup check keeps the pair A");
  // Planning mode only chooses which pairs to read; it never renders.
  const planned = view2.opportunityRows({ ...base, scenarios: {}, planning: true });
  assert.deepEqual(planned.filter((row) => row.category === "A").map((row) => row.add_id), [201, 202]);
});

test("V2.1 r2 F2: a move card is actionable only when its row is Category A", () => {
  const open = { actionable: true, reason: null };
  assert.equal(view2.cardActionability({ row: null, baseGate: open, daily: false }).actionable, false, "no row -> not actionable");
  const c = view2.cardActionability({ row: { category: "C", status: "BLOCKED: ROSTER LEGALITY", blocker: "capacity missing" }, baseGate: open, daily: false });
  assert.equal(c.actionable, false);
  assert.match(c.reason, /BLOCKED: ROSTER LEGALITY/);
  assert.equal(view2.cardActionability({ row: { category: "A" }, baseGate: open, daily: false }).actionable, true);
  assert.match(view2.cardActionability({ row: { category: "A" }, baseGate: open, daily: true }).reason, /TRANSACTION TIMING NOT VERIFIED/);
  const acq = view2.cardActionability({ row: { category: "C", status: "x", blocker: "y" }, baseGate: { actionable: false, reason: "No weekly adds remaining." }, daily: false });
  assert.equal(acq.reason, "No weekly adds remaining.", "the specific gate reason is kept");
  // Missing roster_capacity fails closed for every top pair.
  const noCapacity = { ...actionableTransactions() };
  delete noCapacity.roster_capacity;
  const rows = view2.opportunityRows({ windowId: "this_week", transactions: noCapacity, scenarios: scenarioMap("this_week", { data: okScenario() }), acquisition: okAcquisition });
  assert.ok(rows.filter((row) => row.source === "top").every((row) => row.category === "C"));
});

test("V2.1 r2 F3: a blocked per-drop row never presents the SUPPORTED ADD headline as advice", () => {
  const rows = view2.opportunityRows({ windowId: "this_week", transactions: conflictTransactions(), board: null,
    replacements: [streamReplacements()], scenarios: {}, protections: {}, acquisition: okAcquisition });
  const streamer = rows.find((row) => row.add_name === "Synthetic Streamer");
  assert.equal(streamer.category, "C");
  assert.match(streamer.why, /^Per-drop summary \(blocked by roster legality\): /);
});

test("V2.1 r2 F4: COMPARE rows carry timing, protected-drop and capacity blockers", () => {
  const open = { open: true, reason: null };
  const closed = view2.capacityGate(conflictCapacity());
  const eligibility = clearEligibility();
  assert.equal(view2.compareRowBlocker({ action: "ADD", gate: open, daily: false, protectedDrop: false, eligibility }), null);
  // V2.2.1 N1: missing transaction eligibility fails closed (hypothetical), never an actionable row.
  assert.match(view2.compareRowBlocker({ action: "ADD", gate: open, daily: false, protectedDrop: false }).status, /HYPOTHETICAL/);
  assert.match(view2.compareRowBlocker({ action: "ADD", gate: open, daily: true, protectedDrop: false, eligibility }).status, /TRANSACTION TIMING NOT VERIFIED/);
  assert.match(view2.compareRowBlocker({ action: "ADD", gate: open, daily: false, protectedDrop: true, eligibility }).status, /BLOCKED: PROTECTED DROP/);
  const capacity = view2.compareRowBlocker({ action: "STREAM", gate: closed, daily: true, protectedDrop: true });
  assert.match(capacity.status, /BLOCKED: ROSTER LEGALITY/, "the hard capacity blocker comes first");
  assert.match(capacity.blocker, /roster capacity conflicting/);
  assert.equal(view2.compareRowBlocker({ action: "PASS", gate: open, daily: false, protectedDrop: true }), null, "non-actionable targets need no blocker");
});

test("V2.1 r2 F5: B rows whose drop is PROTECTED say so", () => {
  const rows = view2.opportunityRows({ windowId: "this_week", transactions: actionableTransactions(), scenarios: {},
    protections: { 501: "PROTECTED" }, acquisition: okAcquisition });
  const watch = rows.find((row) => row.source === "watch");
  assert.equal(watch.category, "B");
  assert.match(watch.status, /drop is PROTECTED/);
  const other = rows.find((row) => row.add_id === 202);
  assert.doesNotMatch(other.status, /drop is PROTECTED/);
});

test("V2.1 r2 F6: scenario keys include the first window date and a mismatched window_start is NOT VERIFIED", () => {
  assert.equal(view2.scenarioKeyFor(201, 501, "today", "2026-12-26"), "201:501:today:2026-12-26");
  assert.notEqual(view2.scenarioKeyFor(201, 501, "today", "2026-12-26"), view2.scenarioKeyFor(201, 501, "today", "2026-12-27"));
  assert.equal(view2.scenarioKeyFor(201, 501, "today"), "201:501:today");
  assert.equal(view2.invalidateScenarioMode({ "1:2:today:2026-12-26": { data: {} } }, "today")["1:2:today:2026-12-26"], undefined);
  const base = { windowId: "this_week", transactions: actionableTransactions(), protections: {}, acquisition: okAcquisition, scenarioDate: "2026-12-26" };
  const ok = view2.opportunityRows({ ...base, scenarios: scenarioMap("this_week", { data: okScenario("2026-12-26") }, "2026-12-26") });
  assert.equal(ok.filter((row) => row.category === "A").length, 2);
  assert.equal(ok[0].scenarioKey, "201:501:this_week:2026-12-26");
  const stale = view2.opportunityRows({ ...base, scenarios: scenarioMap("this_week", { data: okScenario("2026-12-25") }, "2026-12-26") });
  assert.equal(stale.filter((row) => row.category === "A").length, 0, "a scenario for another date is never trusted");
  assert.match(stale[0].blocker, /LINEUP CHECK NOT VERIFIED/);
  assert.equal(view2.scenarioMatchesDate({ window_start: "2026-12-25" }, "2026-12-26"), false);
  assert.equal(view2.scenarioMatchesDate({ window_start: "2026-12-26" }, "2026-12-26"), true);
});

test("V2.1 r2 F7: Category A also requires an actionable overall backend decision", () => {
  const tx = { ...actionableTransactions(), decision: "HOLD" };
  const rows = view2.opportunityRows({ windowId: "this_week", transactions: tx, scenarios: scenarioMap("this_week", { data: okScenario() }), acquisition: okAcquisition });
  assert.equal(rows.filter((row) => row.category === "A").length, 0);
  assert.ok(rows.filter((row) => row.source === "top").every((row) => row.category === "B" && /overall backend decision HOLD/.test(row.status)));
});

test("V2.1 r2 D-03: the IL card snapshot shows the full roster import timestamp (Pacific + Z)", () => {
  const card = view2.ilBlockerCards(conflictCapacity({ evidence: { as_of: "2026-12-27T03:35:14.400022Z" } }))[0];
  assert.match(card.snapshot, /Dec 26, 2026, 7:35 PM PT/);
  assert.match(card.snapshot, /2026-12-27T03:35:14Z/);
  assert.match(view2.ilBlockerCards(conflictCapacity())[0].snapshot, /import time not reported/);
});

// ---- V2.2: IL holdover strategy, shared transaction eligibility, schedule explanations (RED first; synthetic) -------

const HOLDOVER_REASON = "Synthetic Holdover Star occupies IL, but persisted Yahoo eligibility (PG, SG) no longer lists IL (status D): a possible IL holdover. Yahoo may block adds until Synthetic Holdover Star is activated or the slot is resolved; not verified.";
const holdoverEligibility = () => ({ state: "YAHOO_CHECK_REQUIRED", label: "YAHOO CHECK REQUIRED",
  headline: "Model-supported comparison; Yahoo transaction eligibility is not verified.", reasons: [HOLDOVER_REASON],
  il_holdovers: [{ player_id: 901, player_name: "Synthetic Holdover Star", roster_slot: "IL", yahoo_status: "D", eligible_positions: ["PG", "SG"], il_state: "POSSIBLE_IL_HOLDOVER" }] });
const holdoverCapacity = () => ({ ...availableCapacity(), warnings: [HOLDOVER_REASON], transaction_eligibility: holdoverEligibility(),
  evidence: { as_of: "2026-12-27T03:35:14Z" },
  assignments: [
    { player_id: 901, player_name: "Synthetic Holdover Star", positions: "PG,SG", roster_slot: "IL", slot_kind: "injury", yahoo_status: "D",
      status_label: "D · UNKNOWN", eligible_positions_known: true, eligible_injury_slots: [], injured: true, injury_note: "Quadriceps", il_state: "POSSIBLE_IL_HOLDOVER" },
    { player_id: 902, player_name: "Synthetic Legit IL", positions: "C", roster_slot: "IL", slot_kind: "injury", yahoo_status: "O",
      status_label: "O", eligible_positions_known: true, eligible_injury_slots: ["IL"], injured: true, injury_note: "Knee", il_state: "CURRENTLY_IL_ELIGIBLE" },
    { player_id: 501, player_name: "Synthetic Review Big", positions: "C", roster_slot: "BN", slot_kind: "bench", yahoo_status: null,
      eligible_positions_known: true, eligible_injury_slots: [], injured: false, injury_note: null, il_state: null },
  ] });
const gatedSwap = (add, addName, drop, dropName, model = "ADD") => ({ ...swap(add, addName, drop, dropName, "HYPOTHETICAL - YAHOO CHECK REQUIRED"), model_decision: model });
const gatedTransactions = () => ({
  mode: "this_week", decision: "HYPOTHETICAL - YAHOO CHECK REQUIRED", model_decision: "ADD", decision_reasons: ["Synthetic gated reason."],
  recommended_action_type: "YAHOO_CHECK_REQUIRED", model_recommended_action_type: "ADD_DROP",
  roster_capacity: holdoverCapacity(), transaction_eligibility: holdoverEligibility(),
  top_supported_transactions: [gatedSwap(201, "Synthetic Add A", 501, "Synthetic Review Big"), gatedSwap(202, "Synthetic Add B", 502, "Synthetic Review Wing", "STREAM")],
  watch_transactions: [swap(203, "Synthetic Watch Add", 501, "Synthetic Review Big", "WATCH")], evaluated_pair_count: 7332,
});
const gatedReplacements = () => ({
  mode: "this_week", roster_capacity: holdoverCapacity(), transaction_eligibility: holdoverEligibility(), recommended_action_type: "YAHOO_CHECK_REQUIRED",
  drop_summary: { drop_player_id: 502, drop_player_name: "Synthetic Review Wing", decision: "review_replacement", result: "HYPOTHETICAL - YAHOO CHECK REQUIRED",
    headline: "Model-supported comparison; Yahoo transaction eligibility is not verified. ADD Synthetic Streamer / DROP Synthetic Review Wing.",
    model_result: "STREAM", model_headline: "SUPPORTED ADD — ADD Synthetic Streamer / DROP Synthetic Review Wing", best_valid_replacement_id: 401 },
  candidates: [
    { player_id: 401, player_name: "Synthetic Streamer", recommended_action: "HYPOTHETICAL - YAHOO CHECK REQUIRED", model_recommended_action: "STREAM",
      verdict: "HYPOTHETICAL_YAHOO_CHECK", model_verdict: "SUPPORTED_ADD", verdict_text: "HYPOTHETICAL - YAHOO CHECK REQUIRED — Synthetic. Model-supported comparison; Yahoo transaction eligibility is not verified.",
      comparison: { player_id: 502, player_name: "Synthetic Review Wing", net_improvement: 0.12 }, evidence_blockers: [] },
    { player_id: 402, player_name: "Synthetic Watcher", recommended_action: "WATCH", verdict: "WATCH_ONLY", verdict_text: "Synthetic sample gate.",
      comparison: { player_id: 502, player_name: "Synthetic Review Wing", net_improvement: 0.2 }, evidence_blockers: ["Synthetic sample gate."] },
  ],
});
const gatedScenarios = () => Object.fromEntries([[201, 501], [202, 502]].map(([add, drop]) =>
  [view2.scenarioKeyFor(add, drop, "this_week", "2026-12-26"), { data: okScenario("2026-12-26") }]));

test("V2.2 RED 3: under YAHOO_CHECK_REQUIRED no pair is actionable; model-supported pairs are HYPOTHETICAL rows with the model verdict separate", () => {
  const rows = view2.opportunityRows({ windowId: "this_week", transactions: gatedTransactions(), board: null, replacements: [gatedReplacements()],
    scenarios: gatedScenarios(), protections: {}, acquisition: okAcquisition, scenarioDate: "2026-12-26" });
  assert.equal(rows.filter((row) => row.category === "A").length, 0, "never actionable unless eligibility is CLEAR");
  const top = rows.filter((row) => row.source === "top");
  assert.equal(top.length, 2);
  for (const row of top) {
    assert.equal(row.category, "H");
    assert.equal(row.status, view2.HYPOTHETICAL_STATUS);
    assert.equal(view2.HYPOTHETICAL_STATUS, "HYPOTHETICAL - YAHOO CHECK REQUIRED");
    assert.match(row.underlying, /ADD|STREAM/, "the underlying model verdict is shown separately");
    assert.doesNotMatch(row.status, /SUPPORTED ADD|ACTIONABLE —/);
    assert.equal(row.transaction_status, "YAHOO CHECK REQUIRED");
    assert.ok(typeof row.next_check === "string" && row.next_check.length > 0);
  }
  assert.match(rows.find((row) => row.add_id === 202).underlying, /STREAM/);
  // WATCH stays a watchlist row; it never becomes actionable or hypothetical.
  const watch = rows.find((row) => row.source === "watch");
  assert.equal(watch.category, "B");
  const replacement = rows.find((row) => row.add_name === "Synthetic Streamer");
  assert.equal(replacement.category, "H", "a gated per-drop comparison is HYPOTHETICAL, never SUPPORTED ADD");
  assert.doesNotMatch(`${replacement.status} ${replacement.why}`, /SUPPORTED ADD/);
  assert.equal(rows.find((row) => row.add_name === "Synthetic Watcher").category, "B");
  assert.match(rows.map((row) => row.category).join(""), /^A*H*B*C*$/, "A, then HYPOTHETICAL, then B, then C");
  // The model-supported moves still appear as evidence cards, never actionable.
  const best = view2.bestMoves(gatedTransactions(), {});
  assert.equal(best.moves.length, 2);
  const card = view2.cardActionability({ row: top[0], baseGate: { actionable: true, reason: null }, daily: false });
  assert.equal(card.actionable, false);
  assert.match(card.reason, /HYPOTHETICAL - YAHOO CHECK REQUIRED/);
  const reason = view2.noMoveReason({ rows, transactions: gatedTransactions(), board: null, failed: false });
  assert.equal(reason.code, "YAHOO_CHECK_REQUIRED");
});

test("V2.2 RED 3: transaction eligibility is read once, fails closed when missing, and CLEAR keeps Category A", () => {
  assert.equal(view2.eligibilityView(gatedTransactions()).state, "YAHOO_CHECK_REQUIRED");
  assert.equal(view2.eligibilityView({ roster_capacity: holdoverCapacity() }).state, "YAHOO_CHECK_REQUIRED", "falls back to roster_capacity");
  const missing = view2.eligibilityView({ roster_capacity: { state: "available", transaction_shape: "ADD_DROP" } });
  assert.equal(missing.state, "NOT_REPORTED");
  assert.equal(missing.clear, false);
  assert.equal(view2.eligibilityView(actionableTransactions()).clear, true);
  const noEligibility = { ...actionableTransactions(), roster_capacity: { state: "available", transaction_shape: "ADD_DROP", blockers: [], assignments: [] } };
  const closed = view2.opportunityRows({ windowId: "this_week", transactions: noEligibility, scenarios: scenarioMap("this_week", { data: okScenario() }), acquisition: okAcquisition });
  assert.equal(closed.filter((row) => row.category === "A").length, 0, "missing eligibility fails closed");
  const open = view2.opportunityRows({ windowId: "this_week", transactions: actionableTransactions(), scenarios: scenarioMap("this_week", { data: okScenario() }), acquisition: okAcquisition });
  assert.equal(open.filter((row) => row.category === "A").length, 2);
  const banner = view2.eligibilityBanner(view2.eligibilityView(gatedTransactions()));
  assert.equal(banner.label, "HYPOTHETICAL - YAHOO CONFIRMATION REQUIRED");
  assert.deepEqual(banner.reasons, [HOLDOVER_REASON]);
  assert.match(banner.summary, /Synthetic Holdover Star/);
  assert.equal(view2.eligibilityBanner(view2.eligibilityView(actionableTransactions())), null);
  assert.equal(view2.MODEL_SUPPORTED_HEADLINE, "Model-supported comparison; Yahoo transaction eligibility is not verified.");
});

test("V2.2 RED 7: the full capacity or IL reason is never repeated in every pair row; rows carry a short status and their own detail", () => {
  const conflict = view2.opportunityRows({ windowId: "this_week", transactions: conflictTransactions(), board: conflictBoard(),
    replacements: [streamReplacements()], scenarios: {}, protections: {}, acquisition: okAcquisition });
  const long = conflictCapacity().blockers[0];
  for (const row of conflict) assert.ok(!row.blocker.includes(long), `row ${row.add_name} repeats the capacity blocker`);
  const streamer = conflict.find((row) => row.add_name === "Synthetic Streamer");
  assert.match(streamer.blocker, /BLOCKED: ROSTER LEGALITY/);
  assert.ok(String(streamer.detail ?? "").includes(long), "the full reason stays in the row's expandable detail");
  const gated = view2.opportunityRows({ windowId: "this_week", transactions: gatedTransactions(), board: null, replacements: [gatedReplacements()],
    scenarios: gatedScenarios(), protections: {}, acquisition: okAcquisition, scenarioDate: "2026-12-26" });
  for (const row of gated) assert.ok(!`${row.blocker} ${row.status}`.includes(HOLDOVER_REASON), `row ${row.add_name} repeats the IL reason`);
  const hypothetical = gated.filter((row) => row.category === "H");
  assert.ok(hypothetical.length >= 2);
  for (const row of hypothetical) {
    assert.equal(row.blocker, "Yahoo check required — see IL issue");
    assert.ok(String(row.detail ?? "").includes(HOLDOVER_REASON));
  }
});

test("V2.2 RED 4: a game label next to a non-COMPLETE/QUALIFIED schedule state carries an explanation", () => {
  const game = { game_id: "1", game_date: "2026-12-27", opponent: "LAL", home_away: "HOME", status_label: "7:00 pm ET" };
  const unknown = view2.scheduleExplanation({ schedule_state: "UNKNOWN", known_scheduled_games: null, games: [game] });
  assert.ok(unknown && unknown.inline, "an explanation exists");
  assert.match(unknown.inline, /TEAM GAME LISTED/);
  assert.match(unknown.inline, /participation NOT ESTABLISHED/);
  assert.match(unknown.inline, /UNKNOWN/);
  assert.ok(view2.scheduleExplanation({ schedule_state: "STALE", known_scheduled_games: 1, games: [game] }).inline);
  assert.ok(view2.scheduleExplanation({ schedule_state: "PARTIAL", known_scheduled_games: 1, games: [game] }).inline);
  assert.equal(view2.scheduleExplanation({ schedule_state: "COMPLETE", known_scheduled_games: 1, games: [game] }), null);
  assert.equal(view2.scheduleExplanation({ schedule_state: "QUALIFIED", known_scheduled_games: 1, games: [game] }), null);
  assert.equal(view2.scheduleExplanation({ schedule_state: "UNKNOWN", known_scheduled_games: null, games: [] }), null, "no label, nothing to explain");
  const noted = view2.scheduleExplanation({ schedule_state: "COMPLETE", known_scheduled_games: 1, games: [game],
    schedule_note: "Synthetic: game status not refreshed since import." });
  assert.equal(noted.inline, null);
  assert.equal(noted.note, "Synthetic: game status not refreshed since import.");
});

const ilLineup = () => ({ fantasy_date: "2026-12-26", optimization_status: "QUALIFIED", slot_assignment_as_of: "2026-12-25",
  transaction_eligibility: holdoverEligibility(),
  il_states: [{ player_id: 901, player_name: "Synthetic Holdover Star", roster_slot: "IL", il_state: "POSSIBLE_IL_HOLDOVER" },
    { player_id: 902, player_name: "Synthetic Legit IL", roster_slot: "IL", il_state: "CURRENTLY_IL_ELIGIBLE" }],
  recommended_starters: [{ player_id: "501", player_name: "Synthetic Review Big", slot: "C", schedule_state: "COMPLETE", known_scheduled_games: 1, games: [] }],
  recommended_bench: [
    { player_id: "901", player_name: "Synthetic Holdover Star", slot: "IL", schedule_state: "COMPLETE", known_scheduled_games: 1, yahoo_status: "D",
      games: [{ game_id: "9", game_date: "2026-12-26", opponent: "BOS", home_away: "AWAY", status_label: "4:30 pm ET" }] },
    { player_id: "902", player_name: "Synthetic Legit IL", slot: "IL", schedule_state: "COMPLETE", known_scheduled_games: 0, yahoo_status: "O", games: [] },
    { player_id: "503", player_name: "Synthetic Keeper", slot: "BN", schedule_state: "COMPLETE", known_scheduled_games: 0, games: [] },
  ] });

test("V2.2 IL HOLDOVER STRATEGY: one row per injury-slot occupant with classification, transaction status and next check", () => {
  const rows = view2.ilHoldoverRows({ lineup: ilLineup(), capacity: holdoverCapacity(), plan: null });
  assert.deepEqual(rows.map((row) => row.player_name), ["Synthetic Holdover Star", "Synthetic Legit IL"]);
  const star = rows[0];
  assert.equal(star.slot, "IL");
  assert.equal(star.il_state, "POSSIBLE_IL_HOLDOVER");
  assert.match(star.classification, /POSSIBLE IL HOLDOVER/);
  assert.match(star.status, /D/);
  assert.match(star.eligibility, /PG/);
  // Fix round 1 (Guardian 8): a short neutral status; the owner-observed explanation lives only in the shared notice.
  assert.match(star.transaction_status, /^POSSIBLE IL HOLDOVER — (ADD ONLY: see the IL notice; other moves|every move): Yahoo check required$/);
  assert.doesNotMatch(star.transaction_status, /owner-observed/i);
  assert.doesNotMatch(star.transaction_status, /Yahoo may block|until .* is activated/);
  for (const key of ["next_game", "lineup_impact", "next_check"]) assert.ok(typeof star[key] === "string" && star[key].length > 0, key);
  assert.match(rows[1].classification, /CURRENTLY IL ELIGIBLE/);
  assert.doesNotMatch(rows[1].transaction_status, /YAHOO CHECK REQUIRED/i);
  assert.equal(view2.ilHoldoverRows({ lineup: null, capacity: null, plan: null }).length, 0);
});

test("V2.2 activation drop choices exclude PROTECTED players, the activated player and every IL occupant; never hard-coded", () => {
  const roster = [{ player_id: "501", player_name: "Synthetic Review Big" }, { player_id: "503", player_name: "Synthetic Keeper" },
    { player_id: "504", player_name: "Synthetic Spare" }, { player_id: "901", player_name: "Synthetic Holdover Star" }, { player_id: "902", player_name: "Synthetic Legit IL" }];
  const choices = view2.activationDropChoices({ roster, activateId: 901, injuryIds: [901, 902], protections: { 503: "PROTECTED", 504: "OPEN_TO_DROP" } });
  // V2.2.1 (IL-17): OPEN TO DROP players are listed first; nothing is ever pre-selected.
  assert.deepEqual(choices.options.map((option) => option.player_id), ["504", "501"]);
  assert.equal(choices.defaultId, null, "no drop is pre-selected, even an OPEN TO DROP player");
  const none = view2.activationDropChoices({ roster, activateId: 901, injuryIds: [901, 902], protections: {} });
  assert.equal(none.defaultId, null, "no drop is pre-selected without an OPEN TO DROP setting");
});

test("V2.2 activation view: conditional vs confirmed starts, who loses a start, the gate and the timing caveat; no fabricated FP", () => {
  const scenario = { activate_player_id: 901, activate_player_name: "Synthetic Holdover Star", activate_yahoo_status: "D", drop_player_id: 501,
    drop_player_name: "Synthetic Review Big", requires_drop: true, activation_timing: "ACTIVATION TIMING NOT VERIFIED", window_start: "2026-12-26",
    days: [{ date: "2026-12-26", baseline_usable_starts: 10, scenario_usable_starts: 10, baseline_status: "QUALIFIED", scenario_status: "QUALIFIED",
      activated_conditional_start: true, activated_confirmed_start: false, benched_starters: [503], drop_started_baseline: false }],
    totals: { state: "COMPLETE", conditional_starts: 1, confirmed_starts: 0, baseline_usable_starts: 10, scenario_usable_starts: 10, usable_starts_delta: 0,
      benched_starter_dates: 1, incomplete_dates: [], reasons: ["Current designation D: starts are conditional on playing; none is confirmed."] },
    permanent_drop_gate: { state: "NOT_APPLICABLE", detail: "Synthetic gate detail.", check: null, net_improvement: 1.2 }, uncertainty: [], limitations: [] };
  const names = { 503: "Synthetic Keeper" };
  const view = view2.activationView(scenario, names);
  assert.equal(view.timing, "ACTIVATION TIMING NOT VERIFIED");
  assert.equal(view.conditional, 1);
  assert.equal(view.confirmed, 0);
  assert.match(view.startsText, /1 conditional/);
  assert.match(view.startsText, /0 confirmed/);
  assert.deepEqual(view.days[0].benched, ["Synthetic Keeper"]);
  assert.match(view.gate, /NOT_APPLICABLE/);
  assert.equal(view.points.available, false);
  assert.ok(view.points.missing.length > 0, "missing inputs are listed instead of a number");
  assert.doesNotMatch(view.points.text, /\d/);
  const withEstimate = view2.activationView({ ...scenario, historical_rate_estimate: { state: "AVAILABLE", delta: 6.5, reasons: [] } }, names);
  assert.equal(withEstimate.points.available, false, "a delta without the confirmed/conditional split is never shown as an FP figure");
  assert.ok(withEstimate.points.missing.some((item) => /confirmed/.test(item)));
});

const ACTIVATION_ESTIMATE = { state: "AVAILABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", baseline: 100, confirmed_estimate: 92,
  conditional_estimate: 131.5, confirmed_delta: -8, conditional_delta: 31.5, delta: -8, activated_conditional_value: 39.5,
  status_label: "GAME STATUS UNCERTAIN (D)", basis: "Synthetic basis.", reasons: [] };
const activationScenario = (estimate) => ({ activate_player_id: 901, activate_yahoo_status: "D", drop_player_id: 501, requires_drop: true,
  activation_timing: "ACTIVATION TIMING NOT VERIFIED",
  days: [{ date: "2026-12-26", baseline_usable_starts: 5, scenario_usable_starts: 5, baseline_status: "QUALIFIED", scenario_status: "QUALIFIED",
    activated_conditional_start: true, activated_confirmed_start: false, benched_starters: [], drop_started_baseline: true,
    baseline_value_total: 50, scenario_value_total: 81.5, activated_value: 39.5 }],
  totals: { state: "COMPLETE", conditional_starts: 1, confirmed_starts: 0, baseline_usable_starts: 5, scenario_usable_starts: 5,
    usable_starts_delta: 0, benched_starter_dates: 0, incomplete_dates: [], reasons: [] },
  permanent_drop_gate: { state: "NOT_APPLICABLE", detail: "" }, historical_rate_estimate: estimate, uncertainty: [], limitations: [] });

test("V2.2 activation estimate: confirmed and conditional figures are separate; the headline never includes conditional value", () => {
  const view = view2.activationView(activationScenario(ACTIVATION_ESTIMATE), {});
  assert.equal(view.points.available, true);
  assert.equal(view.points.label, "HISTORICAL-RATE SCENARIO ESTIMATE");
  assert.match(view.points.confirmed, /^−8\.0 Yahoo FP/);
  assert.match(view.points.confirmed, /92\.0 vs 100\.0 baseline/);
  assert.doesNotMatch(view.points.confirmed, /31\.5|131\.5|39\.5/, "conditional value never enters the confirmed figure");
  assert.equal(view.points.text, view.points.confirmed, "the headline is the confirmed figure");
  assert.equal(view.points.status_label, "GAME STATUS UNCERTAIN (D)");
  assert.match(view.points.conditional, /^\+31\.5 Yahoo FP/);
  assert.match(view.points.conditional, /131\.5 vs 100\.0 baseline/);
  assert.match(view.points.conditional, /39\.5/);
  assert.deepEqual(view.points.missing, []);
  assert.equal(view.days[0].fp, "50.0 → 81.5 (activated player 39.5)");
});

test("V2.2 activation estimate: a confirmable player shows one figure and no GAME STATUS UNCERTAIN line", () => {
  const estimate = { ...ACTIVATION_ESTIMATE, confirmed_estimate: 131.5, confirmed_delta: 31.5, delta: 31.5, activated_conditional_value: 0, status_label: null };
  const view = view2.activationView(activationScenario(estimate), {});
  assert.equal(view.points.available, true);
  assert.match(view.points.confirmed, /^\+31\.5 Yahoo FP/);
  assert.equal(view.points.conditional, null);
  assert.equal(view.points.status_label, null);
});

test("V2.2 activation estimate: NOT_ESTIMABLE lists the backend's missing inputs and shows no FP number", () => {
  const estimate = { state: "NOT_ESTIMABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", baseline: null, confirmed_estimate: null, conditional_estimate: null,
    confirmed_delta: null, conditional_delta: null, delta: null, activated_conditional_value: null, status_label: "GAME STATUS UNCERTAIN (D)",
    reasons: ["2026-12-27 current roster: INCOMPLETE evidence (schedule, eligibility, status or identity)."] };
  const scenario = activationScenario(estimate);
  scenario.days[0] = { ...scenario.days[0], baseline_value_total: null, scenario_value_total: null, activated_value: null };
  const view = view2.activationView(scenario, {});
  assert.equal(view.points.available, false);
  assert.equal(view.points.text, "HISTORICAL-RATE SCENARIO ESTIMATE NOT AVAILABLE");
  assert.deepEqual(view.points.missing, estimate.reasons);
  assert.equal(view.points.confirmed, null);
  assert.equal(view.points.conditional, null);
  assert.equal(view.days[0].fp, "Not estimable");
});

// ---- V2.2 Repository Guardian r1 ----------------------------------------------------------------------------------

test("Guardian r1 MAJOR-1: dropCandidates reads the GATED roster_decision (hypothetical_replacement), never needs the model value", () => {
  const board = { roster: [
    { player_id: 601, player_name: "Synthetic Keep", roster_decision: "keep_on_measured_model" },
    { player_id: 602, player_name: "Synthetic Hypothetical", roster_decision: "hypothetical_replacement", model_roster_decision: "review_replacement" },
  ] };
  const drops = view2.dropCandidates({ board, transactions: null, protections: {}, limit: 3 });
  assert.deepEqual(drops.map((d) => d.player_id), [602]);
  assert.match(drops[0].source, /hypothetical_replacement/);
  assert.match(drops[0].source, /Yahoo check required/i);
  assert.doesNotMatch(drops[0].source, /review_replacement/);
});

test("Guardian r1 MINOR-5: the activation drop requirement uses open_roster_spots (the backend validation signal), not requires_drop", () => {
  assert.equal(view2.activationDropRequirement({ open_roster_spots: 0, requires_drop: false }), true);
  assert.equal(view2.activationDropRequirement({ open_roster_spots: -1 }), true);
  assert.equal(view2.activationDropRequirement({ open_roster_spots: 1, requires_drop: true }), false);
  assert.equal(view2.activationDropRequirement({ requires_drop: true }), null, "undetermined capacity is never guessed");
  assert.equal(view2.activationDropRequirement(null), null);
});

test("Guardian r1 MINOR-6: usable starts that include uncertain-status starts are labelled conditional", () => {
  const scenario = activationScenario(ACTIVATION_ESTIMATE);
  scenario.totals = { ...scenario.totals, usable_starts_delta: 1, scenario_usable_starts: 6 };
  const view = view2.activationView(scenario, {});
  assert.equal(view.usable, "+1 usable start(s) (5 → 6; conditional: includes uncertain-status starts)");
  const confirmable = activationScenario(ACTIVATION_ESTIMATE);
  confirmable.totals = { ...confirmable.totals, conditional_starts: 1, confirmed_starts: 1, usable_starts_delta: 1, scenario_usable_starts: 6 };
  assert.equal(view2.activationView(confirmable, {}).usable, "+1 usable start(s) (5 → 6)");
});

// ---- V2.2 independent QA D-03 / Guardian r2 N2 ----------------------------------------------------------------------
test("QA D-03: a date-only as-of value is a calendar date with no time and no time-zone shift; a timestamp keeps its PT time", () => {
  assert.equal(view2.formatAsOfDate("2026-12-26"), "Sat, Dec 26, 2026");
  assert.doesNotMatch(view2.formatAsOfDate("2026-12-26"), /PM|AM|PT|Dec 25/);
  assert.match(view2.formatAsOfDate("2026-12-26T15:17:04Z"), /Dec 26, 2026, 7:17 AM PT/);
  assert.equal(view2.formatAsOfDate(null), "unknown");
  assert.equal(view2.formatAsOfDate("garbage"), "unknown");
});

test("Guardian r2 N2: when activation needs no drop (open roster spot) no drop is pre-selected, even with an OPEN TO DROP setting", () => {
  const roster = [{ player_id: "501", player_name: "Synthetic Review Big" }, { player_id: "504", player_name: "Synthetic Spare" },
    { player_id: "901", player_name: "Synthetic Holdover Star" }];
  const open = view2.activationDropChoices({ roster, activateId: 901, injuryIds: [901], protections: { 504: "OPEN_TO_DROP" }, requiresDrop: false });
  assert.equal(open.defaultId, null);
  // V2.2.1 (IL-17): never pre-selected, even when a drop is required or the need is unknown.
  const full = view2.activationDropChoices({ roster, activateId: 901, injuryIds: [901], protections: { 504: "OPEN_TO_DROP" }, requiresDrop: true });
  assert.equal(full.defaultId, null);
  assert.equal(full.options[0].player_id, "504", "OPEN TO DROP first");
  const unknown = view2.activationDropChoices({ roster, activateId: 901, injuryIds: [901], protections: { 504: "OPEN_TO_DROP" }, requiresDrop: null });
  assert.equal(unknown.defaultId, null);
});
