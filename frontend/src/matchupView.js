// Pure presentation helpers for the Daily Matchup Command Center. No scoring or optimization math lives here:
// every count, slot and status comes from the read-only backend lineup contracts.

import { noticeSummary, transactionClear, transactionStatusStrip, typeStatus } from "./transactionEligibility.js";

export const PACIFIC_TIME_ZONE = "America/Los_Angeles";
export const PLAN_WINDOW_DAYS = 14;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const STARTING_SLOT_EXCLUSIONS = new Set(["BN", "IL", "IL+", "NA"]);

/** True for a real calendar date in YYYY-MM-DD form. */
export function isIsoDate(value) {
  if (typeof value !== "string" || !ISO_DATE.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
}

/** The America/Los_Angeles calendar date for an instant (the fantasy date). */
export function pacificToday(now = new Date()) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: PACIFIC_TIME_ZONE, year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(now);
  const part = (type) => parts.find((item) => item.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}`;
}

/** Shift a YYYY-MM-DD calendar date by whole days (calendar arithmetic, DST-safe). */
export function shiftDate(isoDate, days) {
  if (!isIsoDate(isoDate)) throw new RangeError(`Invalid ISO date: ${isoDate}`);
  const parsed = new Date(`${isoDate}T00:00:00Z`);
  parsed.setUTCDate(parsed.getUTCDate() + days);
  return parsed.toISOString().slice(0, 10);
}

/** The backend-supported analysis window: Pacific today through 13 days ahead (not a Yahoo matchup week). */
export function analysisWindow(today) {
  return { start: today, end: shiftDate(today, PLAN_WINDOW_DAYS - 1) };
}

/** Whether a date can be analyzed (the backend answers 422 outside the window). */
export function isInWindow(isoDate, today) {
  if (!isIsoDate(isoDate) || !isIsoDate(today)) return false;
  const { start, end } = analysisWindow(today);
  return isoDate >= start && isoDate <= end;
}

/** Readable long date for a YYYY-MM-DD calendar date (no time-zone shift). */
export function formatFantasyDate(isoDate) {
  if (!isIsoDate(isoDate)) return "Unknown date";
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC", weekday: "short", month: "short", day: "numeric", year: "numeric",
  }).format(new Date(`${isoDate}T00:00:00Z`));
}

/** A persisted timestamp shown in Pacific time; missing values are explicit. */
export function formatTimestamp(value) {
  if (!value) return "Not available";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "Not available";
  return `${new Intl.DateTimeFormat("en-US", {
    timeZone: PACIFIC_TIME_ZONE, month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit",
  }).format(parsed)} PT`;
}

/**
 * QA D-03: an as-of value that may be a date-only YYYY-MM-DD (e.g. slot_assignment_as_of / assignment_as_of): a
 * calendar date with no time and no time-zone shift; a full timestamp keeps its Pacific time; anything else "unknown".
 */
export function formatAsOfDate(value) {
  if (typeof value !== "string" || value === "") return "unknown";
  if (isIsoDate(value)) return formatFantasyDate(value);
  const text = formatTimestamp(value);
  return text === "Not available" ? "unknown" : text;
}

const pluralGames = (count) => `${count} GAME${count === 1 ? "" : "S"}`;
const countOrZero = (value) => (typeof value === "number" && Number.isFinite(value) && value > 0 ? value : 0);

/**
 * Schedule labelling. known_scheduled_games is the backend count of REMAINING playable games and completed_games the
 * count of games already final. VERIFIED ZERO GAMES only when the backend verified the schedule (COMPLETE), reports
 * zero remaining and zero completed games (completed_games missing on an older API counts as zero) and no game is
 * listed. A finished game is GAME COMPLETED, never a zero-game day; any other state without a known positive count is
 * SCHEDULE UNKNOWN, never zero.
 */
export function scheduleLabel(assignment) {
  const state = typeof assignment?.schedule_state === "string" ? assignment.schedule_state : "UNKNOWN";
  const games = assignment?.known_scheduled_games;
  const completed = countOrZero(assignment?.completed_games);
  const listed = Array.isArray(assignment?.games) ? assignment.games.length : 0;
  if (typeof games === "number" && games > 0) {
    if (state === "COMPLETE") return { code: "VERIFIED_GAMES", label: `${pluralGames(games)} (VERIFIED)`, verified: true, state };
    return { code: "KNOWN_GAMES", label: `${pluralGames(games)} (NOT COMPLETENESS-VERIFIED)`, verified: false, state };
  }
  if (completed > 0 && (games === 0 || games === null || games === undefined)) {
    const done = completed === 1 ? "GAME COMPLETED" : `${completed} GAMES COMPLETED`;
    return state === "COMPLETE"
      ? { code: "COMPLETED", label: `${done} (no remaining games)`, verified: true, state }
      : { code: "COMPLETED", label: `${done} (remaining games not verified)`, verified: false, state };
  }
  if (state === "COMPLETE" && games === 0) {
    if (listed === 0) return { code: "VERIFIED_ZERO", label: "VERIFIED ZERO GAMES", verified: true, state };
    return { code: "NO_PLAYABLE_LISTED", label: "NO PLAYABLE GAME (see listed NBA game status)", verified: false, state };
  }
  return { code: "UNKNOWN", label: "SCHEDULE UNKNOWN", verified: false, state };
}

/** "vs OPP" for home, "@ OPP" for away; otherwise only the persisted sides, never an invented opponent. */
export function gameLabel(game) {
  if (!game) return "No game data";
  if (game.opponent && game.home_away === "HOME") return `vs ${game.opponent}`;
  if (game.opponent && game.home_away === "AWAY") return `@ ${game.opponent}`;
  if (game.away_team && game.home_team) return `${game.away_team} @ ${game.home_team}`;
  return "Opponent unknown";
}

/** Game cell text for a player: game labels when present, else the schedule label. */
export function playerGamesText(assignment) {
  const games = Array.isArray(assignment?.games) ? assignment.games : null;
  if (games && games.length) {
    return games.map((game) => game.status_label ? `${gameLabel(game)} · ${game.status_label}` : gameLabel(game)).join("; ");
  }
  const schedule = scheduleLabel(assignment);
  if (schedule.code === "VERIFIED_ZERO") return "No game (verified)";
  if (schedule.code === "COMPLETED") return games === null ? "Game completed (details not provided by this API version)" : "Game completed (details unavailable)";
  if (games === null && schedule.code !== "UNKNOWN") return "Game details not provided by this API version";
  return schedule.code === "UNKNOWN" ? "Schedule unknown" : "Game details unavailable";
}

const STATUS_GROUPS = [
  ["NO_CURRENT_YAHOO_DESIGNATION", "No current Yahoo designation"],
  ["UNCERTAIN", "Uncertain Yahoo designation"],
  ["EXCLUDED", "Excluded (Yahoo O/OFS/NA)"],
  ["UNKNOWN", "Status unknown"],
];

/** Group assignments by backend status_state (unrecognized states fall into Status unknown). */
export function groupByStatus(assignments) {
  const known = new Set(STATUS_GROUPS.map(([key]) => key));
  return STATUS_GROUPS.map(([key, label]) => ({
    key,
    label,
    players: (assignments ?? []).filter((row) => (known.has(row.status_state) ? row.status_state : "UNKNOWN") === key),
  })).filter((group) => group.players.length);
}

/** Readable status cell: backend label, else Yahoo code, else the backend status_state (never a guessed "no designation"). */
export function statusText(assignment) {
  if (assignment?.status_label) return assignment.status_label;
  if (assignment?.yahoo_status) return assignment.yahoo_status;
  const state = assignment?.status_state;
  if (state === "NO_CURRENT_YAHOO_DESIGNATION") return "No designation";
  const group = STATUS_GROUPS.find(([key]) => key === state);
  return group ? group[1] : "Status unknown";
}

/**
 * Schedule import time for the games note. Prefers an explicit source_freshness.schedule key (older/fixture shape),
 * then falls back to schedule_completeness.snapshot_imported_at (the shape the real lineup endpoint returns).
 * Returns null when neither is reported.
 */
export function scheduleImportedAt(response) {
  const explicit = response?.source_freshness?.schedule;
  if (explicit) return explicit;
  return response?.schedule_completeness?.snapshot_imported_at || null;
}

/** Heading for the games section: "Today's games" only when the selected date is Pacific today. */
export function gamesHeading(selectedDate, today) {
  if (!isIsoDate(selectedDate)) return "Games";
  if (selectedDate === today) return "Today's games";
  return `Games on ${formatFantasyDate(selectedDate)}`;
}

/** Count roster players by schedule label for the games section. */
export function scheduleCounts(assignments) {
  const counts = { VERIFIED_ZERO: 0, VERIFIED_GAMES: 0, KNOWN_GAMES: 0, COMPLETED: 0, NO_PLAYABLE_LISTED: 0, UNKNOWN: 0 };
  for (const row of assignments ?? []) counts[scheduleLabel(row).code] += 1;
  return counts;
}

/** Case-insensitive slot comparison key (Yahoo "Util" and the optimizer's "UTIL" are the same slot). */
export function normalizeSlot(slot) {
  return typeof slot === "string" ? slot.trim().toUpperCase() : null;
}

/** Whether a persisted Yahoo roster slot is a starting slot. */
export function isStartingSlot(slot) {
  return typeof slot === "string" && slot.trim() !== "" && !STARTING_SLOT_EXCLUSIONS.has(slot.trim().toUpperCase());
}

/**
 * Saved (persisted Yahoo roster import) vs recommended (conditional) slot per player. Identity join is on the
 * internal player identity id (lineup player_id === String(rosters players[].id)).
 */
export function savedVsRecommended(rosterPlayers, starters, bench) {
  const saved = new Map((rosterPlayers ?? []).map((row) => [String(row.id), row.roster_position ?? null]));
  const rows = [...(starters ?? []).map((row) => ({ row, starter: true })), ...(bench ?? []).map((row) => ({ row, starter: false }))];
  return rows.map(({ row, starter }) => {
    const savedSlot = saved.has(row.player_id) ? saved.get(row.player_id) : null;
    const recommendedSlot = row.slot;
    let change = "UNKNOWN";
    if (savedSlot !== null) {
      if (normalizeSlot(savedSlot) === normalizeSlot(recommendedSlot)) change = "SAME";
      else if (isStartingSlot(savedSlot) && !starter) change = "BENCH";
      else if (!isStartingSlot(savedSlot) && starter) change = "START";
      else change = "MOVE";
    }
    return { player_id: row.player_id, player_name: row.player_name, saved_slot: savedSlot, recommended_slot: recommendedSlot, starter, change };
  });
}

/** Readable optimization status. */
export function optimizationStatusText(status) {
  if (status === "EXACT") return "EXACT — every input verified for this date";
  if (status === "QUALIFIED") return "QUALIFIED — recommendation shown with stated uncertainty";
  if (status === "INCOMPLETE") return "INCOMPLETE — required evidence is unknown; treat the recommendation as unavailable";
  return "UNKNOWN STATUS";
}

/** Readable schedule coverage. */
export function coverageText(coverage) {
  if (coverage === "COMPLETE") return "COMPLETE (verified)";
  if (coverage === "PARTIAL") return "PARTIAL — some players unverified";
  if (coverage === "STALE") return "STALE — schedule import predates this date";
  if (coverage === "UNAVAILABLE") return "UNAVAILABLE — identity or mapping blocks attribution";
  return "UNKNOWN";
}

// ---------------------------------------------------------------------------------------------------------------
// Weekly Points Maximizer (V2). Display-only: every decision, order, gate and number comes from the backend waiver
// transactions and lineup plan/scenario contracts. Nothing here re-scores or re-ranks a move.
// ---------------------------------------------------------------------------------------------------------------

export const HORIZONS = [
  { mode: "this_week", label: "Rest of week" },
  { mode: "next_7_days", label: "Next 7 days" },
  { mode: "next_14_days", label: "Next 14 days" },
];

/** Strategy heading for a horizon. Rolling windows from Pacific today; Yahoo matchup-week bounds are not verified. */
export function horizonStrategyLabel(mode) {
  if (mode === "next_7_days") return "ROLLING 7-DAY STRATEGY";
  if (mode === "next_14_days") return "ROLLING 14-DAY STRATEGY";
  return "REST-OF-WEEK STRATEGY (Pacific today through Sunday)";
}

/** Calendar dates in a horizon: this_week runs through Sunday; rolling windows are 7 or 14 days from today. */
export function horizonDates(today, mode) {
  if (!isIsoDate(today)) return [];
  let length = 14;
  if (mode === "next_7_days") length = 7;
  else if (mode === "this_week") length = ((7 - new Date(`${today}T00:00:00Z`).getUTCDay()) % 7) + 1;
  return Array.from({ length }, (_, index) => shiftDate(today, index));
}

/** One identity key: waiver ids are integers and lineup ids strings; both are the same player identity id. */
export function normalizeId(value) {
  if (value === null || value === undefined) return null;
  const text = String(value).trim();
  return text === "" ? null : text;
}

const ACTIONABLE_DECISIONS = new Set(["MUST ADD", "ADD", "STREAM"]);
/** V2.2: the underlying model verdict (model_decision when the backend gated the pair, else decision). */
const modelDecisionOf = (move) => move?.model_decision ?? move?.decision;
export const BEST_MOVE_LIMIT = 5;

/**
 * Best moves in backend order: only MUST ADD / ADD / STREAM decisions, drops the manager marked PROTECTED removed (and
 * counted), at most five. WATCH / PASS / HOLD / INSUFFICIENT EVIDENCE are never actionable; watch pairs stay separate.
 */
export function bestMoves(payload, protections, limit = BEST_MOVE_LIMIT) {
  const top = Array.isArray(payload?.top_supported_transactions) ? payload.top_supported_transactions : [];
  const watch = Array.isArray(payload?.watch_transactions) ? payload.watch_transactions : [];
  // V2.2: a gated pair (decision HYPOTHETICAL - YAHOO CHECK REQUIRED) keeps its model verdict in model_decision; it is
  // still listed as evidence, and the opportunity row decides actionability (never actionable unless eligibility is CLEAR).
  const eligible = top.filter((move) => ACTIONABLE_DECISIONS.has(modelDecisionOf(move)));
  const open = eligible.filter((move) => protectionFor(protections, move?.drop_player?.player_id) !== "PROTECTED");
  return {
    moves: open.slice(0, limit),
    hiddenProtected: eligible.length - open.length,
    excludedNonActionable: top.length - eligible.length,
    watch,
  };
}

export function hiddenProtectedText(count) {
  return count > 0 ? `${count} move(s) hidden because the drop is PROTECTED` : "";
}

/**
 * The explicit empty state. NO SAFE MOVE only for a genuinely non-actionable backend decision (with its reasons
 * verbatim); an actionable decision that returned no listable pair is stated as such, never as NO SAFE MOVE.
 */
export function noMoveText(payload) {
  if (!payload?.decision) return "NO SAFE MOVE — backend decision not available.";
  if (ACTIONABLE_DECISIONS.has(payload.decision)) {
    return `NO MOVE LISTED — backend decision ${payload.decision} returned no MUST ADD, ADD or STREAM pair to show.`;
  }
  const reasons = Array.isArray(payload.decision_reasons) ? payload.decision_reasons.join(" ") : "";
  return `NO SAFE MOVE — backend decision: ${payload.decision}.${reasons ? ` ${reasons}` : ""}`;
}

/** Every supported move drops a player the manager marked PROTECTED: say so; the backend decision is context only. */
export function allHiddenText(count, payload) {
  if (!(count > 0)) return "";
  return `ALL ${count} SUPPORTED MOVES ARE HIDDEN BY YOUR PROTECTION SETTINGS. `
    + `Backend decision: ${payload?.decision ?? "not available"} (context only; each hidden move drops a PROTECTED player). `
    + "Change a player's protection in MY ROSTER AND LINEUP to see those moves.";
}

// --- Manager protection (local browser preference only; never sent anywhere) ---
export const PROTECTION_OPTIONS = [
  { value: "UNDECIDED", label: "UNDECIDED" },
  { value: "PROTECTED", label: "PROTECTED" },
  { value: "OPEN_TO_DROP", label: "OPEN TO DROP" },
];
const PROTECTION_VALUES = new Set(PROTECTION_OPTIONS.map((option) => option.value));

export function protectionStorageKey(teamKey) {
  return `fbgm.weeklyMaximizer.protection.v1:${teamKey}`;
}

export function protectionFor(protections, playerId) {
  const key = normalizeId(playerId);
  const value = key === null ? undefined : protections?.[key];
  return PROTECTION_VALUES.has(value) ? value : "UNDECIDED";
}

export function readProtections(storage, teamKey) {
  try {
    const raw = storage?.getItem(protectionStorageKey(teamKey));
    const parsed = raw ? JSON.parse(raw) : {};
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    return Object.fromEntries(Object.entries(parsed).filter(([, value]) => value !== "UNDECIDED" && PROTECTION_VALUES.has(value)));
  } catch {
    return {};
  }
}

/** Returns the next protection map (UNDECIDED is the default and is not stored) and persists it when storage works. */
export function writeProtection(storage, teamKey, protections, playerId, value) {
  const key = normalizeId(playerId);
  const next = { ...(protections ?? {}) };
  if (key !== null) {
    if (value === "UNDECIDED" || !PROTECTION_VALUES.has(value)) delete next[key];
    else next[key] = value;
  }
  try {
    storage?.setItem(protectionStorageKey(teamKey), JSON.stringify(next));
  } catch {
    // Private mode or a full quota: the choice still applies for this page view.
  }
  return next;
}

// --- V2.3.3.4 owner roster-changed flag (local browser preference only; never sent anywhere) ---
export function rosterChangeFlagKey(teamKey) {
  return `fbgm.weeklyMaximizer.rosterChanged.v1:${teamKey}`;
}

const parseTime = (value) => {
  if (typeof value !== "string" || !value) return null;
  const time = Date.parse(value);
  return Number.isNaN(time) ? null : time;
};

/** The stored flag { flagged_at, roster_as_of } for this team, or null (missing, bad JSON or a storage error). */
export function readRosterChangeFlag(storage, teamKey) {
  try {
    const raw = storage?.getItem(rosterChangeFlagKey(teamKey));
    const parsed = raw ? JSON.parse(raw) : null;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed) || parseTime(parsed.flagged_at) === null) return null;
    return { flagged_at: parsed.flagged_at, roster_as_of: typeof parsed.roster_as_of === "string" && parsed.roster_as_of ? parsed.roster_as_of : null };
  } catch {
    return null;
  }
}

/** Sets the flag now for the saved import it describes; returns the flag even when storage fails (applies to this view). */
export function writeRosterChangeFlag(storage, teamKey, { rosterAsOf = null, now = new Date() } = {}) {
  const flag = { flagged_at: now.toISOString(), roster_as_of: typeof rosterAsOf === "string" && rosterAsOf ? rosterAsOf : null };
  try {
    storage?.setItem(rosterChangeFlagKey(teamKey), JSON.stringify(flag));
  } catch {
    // Private mode or a full quota: the flag still applies for this page view.
  }
  return flag;
}

/** Removes the flag. Called only on the owner's explicit reconciliation confirmation (V2.3.3.5A). Always returns null. */
export function clearRosterChangeFlag(storage, teamKey) {
  try {
    if (typeof storage?.removeItem === "function") storage.removeItem(rosterChangeFlagKey(teamKey));
    else storage?.setItem(rosterChangeFlagKey(teamKey), "");
  } catch {
    // Storage unavailable: the flag is cleared for this page view.
  }
  return null;
}

/**
 * Whether a verified newer import exists for the owner flag. Elapsed time never matters. `clearedByRefresh` is true when a
 * saved import strictly newer than the one flagged (flag.roster_as_of; flagged_at when the flag had no import) has a backend
 * roster verdict "available" for that import. Since V2.3.3.5A this only PROMPTS the owner: the caller keeps the flag active
 * (staleRosterFlagView) and only the owner's explicit confirmation clears it (clearRosterChangeFlag).
 */
export function rosterChangeFlagState({ flag = null, rosterAsOf = null, verdict = null, verdictAsOf = null } = {}) {
  if (!flag) return { active: false, clearedByRefresh: false };
  const baseline = parseTime(flag.roster_as_of) ?? parseTime(flag.flagged_at);
  const current = parseTime(rosterAsOf);
  // FIX1 F2 (G34-L1): the "available" verdict must refer to the same-or-newer import; a missing/unparsable as_of never clears.
  const verdictTime = parseTime(verdictAsOf);
  const cleared = baseline !== null && current !== null && current > baseline && verdict === "available"
    && verdictTime !== null && verdictTime >= current;
  return { active: !cleared, clearedByRefresh: cleared };
}

// --- Acquisitions ---
const DAY_MS = 24 * 60 * 60 * 1000;

/**
 * Weekly add counts from the backend acquisition context, scoped to its Yahoo week. Counts older than 24 hours are
 * STALE; missing counts are NOT VERIFIED. Either, or zero remaining adds, makes every move non-actionable.
 */
export function acquisitionView(context, mode, now = new Date(), dataQuality = null) {
  const caveats = [];
  if (context?.data_quality && context.data_quality.state !== "available" && context.data_quality.detail) caveats.push(context.data_quality.detail);
  const acquisitionValue = dataQuality?.acquisition_value;
  if (acquisitionValue && acquisitionValue.state !== "available" && acquisitionValue.detail) caveats.push(acquisitionValue.detail);
  const week = typeof context?.yahoo_week === "number" ? context.yahoo_week : null;
  const weekText = week === null ? "Yahoo week not reported" : `Yahoo week ${week}`;
  const asOfText = `as of ${formatTimestamp(context?.as_of)} (last league import)`;
  const weekNote = mode === "this_week" ? null
    : `This window can cross into the next Yahoo week; the counts apply only to ${week === null ? "the reported Yahoo week" : `Yahoo week ${week}`}.`;
  const remaining = context?.weekly_adds_remaining;
  if (!context || context.state !== "available" || typeof remaining !== "number") {
    return { state: "NOT_VERIFIED", actionable: false, headline: "ACQUISITION AVAILABILITY NOT VERIFIED", asOfText, weekNote, caveats,
      remaining: null, week, blockReason: "Weekly adds remaining are not verified." };
  }
  const used = context.weekly_adds_used;
  const limit = context.weekly_add_limit;
  const counts = `${typeof used === "number" ? used : "?"}${typeof limit === "number" ? ` of ${limit}` : ""} weekly adds used · ${remaining} remaining (${weekText})`;
  const asOf = context.as_of ? new Date(context.as_of).getTime() : Number.NaN;
  const stale = Number.isNaN(asOf) || now.getTime() - asOf > DAY_MS;
  if (stale) {
    return { state: "STALE", actionable: false, headline: `STALE — ${counts}`, asOfText, weekNote, caveats, remaining, week,
      blockReason: "Acquisition counts are older than 24 hours (or have no import time); refresh the league import before acting." };
  }
  if (remaining <= 0) {
    return { state: "AVAILABLE", actionable: false, headline: counts, asOfText, weekNote, caveats, remaining, week,
      blockReason: `No weekly adds remaining in ${weekText}.` };
  }
  return { state: "AVAILABLE", actionable: true, headline: counts, asOfText, weekNote, caveats, remaining, week, blockReason: null };
}

export function addsConsumedNote(view) {
  if (view?.state === "AVAILABLE" && typeof view.remaining === "number") {
    return `Uses 1 of the ${view.remaining} remaining weekly adds (${view.week === null ? "Yahoo week not reported" : `Yahoo week ${view.week}`}).`;
  }
  return "Uses 1 weekly add (remaining adds not verified).";
}

// --- Per-move display text ---
const fixed = (value, digits) => (typeof value === "number" && Number.isFinite(value) ? value.toFixed(digits) : "unknown");
const signed = (value, digits) => {
  if (typeof value !== "number" || !Number.isFinite(value)) return "unknown";
  const text = Math.abs(value).toFixed(digits);
  if (value > 0) return `+${text}`;
  if (value < 0) return `−${text}`;
  return text;
};

/** Backend permanent-drop check in words: not applied (null), break-even (cost 0, drop not above replacement) or the cost arithmetic. */
export function permanentDropText(explanation) {
  const check = explanation?.permanent_drop;
  if (!check) {
    return { code: "NOT_APPLIED", text: "Long-term drop check not applied (production-led move); compare season FP/G shown", extra: [] };
  }
  const drop = explanation.drop_name ?? "The dropped player";
  const extra = [
    `Window gain used by the check: ${fixed(check.window_gain, 1)} · drop rest-of-season games: ${check.drop_rest_of_season_games} (${check.drop_window_games} in this window, ${check.drop_games_after_window} after).`,
  ];
  if (check.supported === false) extra.push("Backend: the window gain does not cover this permanent cost (not supported).");
  if (check.lower_cost_drop) extra.push(`Lower-cost drop named by the backend: ${check.lower_cost_drop.player_name} (permanent cost ${fixed(check.lower_cost_drop.permanent_cost, 1)}).`);
  if (check.detail) extra.push(check.detail);
  const cost = check.permanent_cost;
  const excess = typeof check.drop_excess === "number" ? check.drop_excess : (check.drop_value ?? 0) - (check.replacement_value ?? 0);
  if (cost === 0 && !(excess > 0)) {
    return { code: "BREAK_EVEN", extra, text: `Break-even check: ${drop} ${fixed(check.drop_value, 1)} FP/G is not above best available `
      + `(${check.replacement_name ?? "replacement not named"}, ${fixed(check.replacement_value, 1)}). Long-term points given up: 0.0 — `
      + "arithmetic, not a forecast; assumes replacement is obtainable (FA/waiver unconfirmed)" };
  }
  return { code: "COST", extra, text: `${fixed(excess, 1)} FP/G above replacement × ${check.drop_games_after_window} games after window = `
    + `${fixed(cost, 1)} Yahoo FP given up (arithmetic, not a projection)` };
}

/** Caution (shown, never re-ranked) when the add's current-season FP/G trails the drop's although the blended value leads. */
export function cautionBadge(explanation) {
  const add = explanation?.add_production;
  const drop = explanation?.drop_production;
  const addCurrent = add?.current_season_value ?? explanation?.permanent_drop?.add_current_season_value ?? null;
  const dropCurrent = drop?.current_season_value ?? explanation?.permanent_drop?.drop_current_season_value ?? null;
  if (typeof addCurrent !== "number" || typeof dropCurrent !== "number" || addCurrent >= dropCurrent) return null;
  const blended = typeof add?.value === "number" && typeof drop?.value === "number" ? ` (${fixed(add.value, 2)} vs ${fixed(drop.value, 2)})` : "";
  return `CAUTION: ${explanation.add_name ?? "The added player"} current-season ${fixed(addCurrent, 2)} FP/G is below `
    + `${explanation.drop_name ?? "the dropped player"} ${fixed(dropCurrent, 2)} FP/G; the backend's blended value${blended} ranks the add higher`;
}

const SCHEDULE_OMITTED = /Schedule is not part of this comparison/i;

/** Scheduled games add vs drop; a schedule the backend left out of the comparison is an evidence gap, never zero. */
export function gamesView(explanation) {
  const add = explanation?.add_games;
  const drop = explanation?.drop_games;
  const text = typeof add === "number" && typeof drop === "number"
    ? `${add} vs ${drop} scheduled games (add vs drop)` : "Scheduled games not reported";
  const omitted = explanation?.omitted?.schedule;
  let gap = null;
  if (omitted) gap = `EVIDENCE GAP: schedule is not part of the backend comparison — ${omitted}`;
  else if (SCHEDULE_OMITTED.test(explanation?.statement ?? "")) gap = "EVIDENCE GAP: schedule is not part of the backend comparison.";
  else if (text === "Scheduled games not reported") gap = "EVIDENCE GAP: scheduled games were not reported for this pair.";
  return { text, gap };
}

const NOT_VERIFIED = "USABLE STARTS NOT VERIFIED";

/** Usable starts from the lineup scenario endpoint; anything missing, failed or incomplete is NOT VERIFIED. */
export function usableStartsView(scenario) {
  const totals = scenario?.totals;
  if (!totals || scenario?.error) return { verified: false, text: NOT_VERIFIED, detail: scenario?.error ?? null };
  if (totals.state !== "COMPLETE") {
    const dates = Array.isArray(totals.incomplete_dates) ? totals.incomplete_dates.length : 0;
    return { verified: false, text: NOT_VERIFIED,
      detail: `${dates} incomplete date(s).${totals.reasons?.length ? ` ${totals.reasons.join(" ")}` : ""}` };
  }
  return {
    verified: true,
    text: `${signed(totals.usable_starts_delta, 0)} usable start(s) (${totals.baseline_usable_starts} → ${totals.scenario_usable_starts})`,
    detail: `Scheduled games ${signed(totals.scheduled_games_delta, 0)}; the added player starts ${totals.add_usable_starts} date(s), `
      + `the dropped player started ${totals.drop_usable_starts}.`,
  };
}

/** Points only from the backend historical-rate estimate when AVAILABLE; otherwise NOT YET ESTIMABLE with its reasons. */
export const FP_IMPACT_NOT_ESTIMABLE = "WEEKLY FP IMPACT NOT ESTIMABLE";

/**
 * V2.3.3.4 FIX1 (QA-L1): the only condition under which a numeric weekly FP difference may be shown — lineup totals
 * COMPLETE and the historical-rate estimate AVAILABLE with a finite delta. Returns that delta, otherwise null.
 */
export function estimableFpDelta(scenario) {
  const estimate = scenario?.historical_rate_estimate;
  if (!scenario || scenario.error || scenario.totals?.state !== "COMPLETE") return null;
  if (estimate?.state !== "AVAILABLE" || typeof estimate.delta !== "number" || !Number.isFinite(estimate.delta)) return null;
  return estimate.delta;
}
/** True when lineup totals exist but are not COMPLETE: the weekly FP impact is then never estimable. */
const totalsNotComplete = (scenario) => Boolean(scenario && !scenario.error && scenario.totals && scenario.totals.state !== "COMPLETE");

export function pointsView(scenario) {
  const estimate = scenario?.historical_rate_estimate;
  if (estimableFpDelta(scenario) === null) {
    const reasons = Array.isArray(estimate?.reasons) ? estimate.reasons : [];
    if (totalsNotComplete(scenario)) {
      const dates = Array.isArray(scenario.totals.incomplete_dates) ? scenario.totals.incomplete_dates.filter((d) => typeof d === "string") : [];
      const why = `Lineup scenario totals are not COMPLETE${dates.length ? ` (unverified: ${dates.map(formatFantasyDate).join(", ")})` : ""}, so no weekly FP impact is shown.`;
      return { available: false, label: null, text: FP_IMPACT_NOT_ESTIMABLE, reasons: reasons.includes(why) ? reasons : [why, ...reasons] };
    }
    return { available: false, label: null, text: "POINTS GAIN NOT YET ESTIMABLE", reasons };
  }
  return { available: true, label: estimate.label ?? "HISTORICAL-RATE SCENARIO ESTIMATE",
    text: `${signed(estimate.delta, 1)} Yahoo FP over the window — ${POINTS_BASIS}; not a projection`, reasons: [] };
}

export const POINTS_BASIS = "historical-rate (backend blended FP/G × usable starts)";
const CONFLICT_SUFFIX = "the backend pair score is not a usable-start projection; review before acting";

/**
 * Display gate on backend-computed numbers (never a re-rank): the waiver decision is compared with the read-only lineup
 * scenario for the same pair. Blocking when the historical-rate estimate is AVAILABLE and not positive; a verified
 * usable-start loss with a positive or unavailable estimate is a caution only. Unverified scenarios never conflict.
 */
export function scenarioConflict(move, scenario) {
  const totals = scenario?.totals;
  if (!totals || scenario?.error || totals.state !== "COMPLETE") return null;
  const estimate = scenario.historical_rate_estimate;
  const estimated = estimate?.state === "AVAILABLE" && typeof estimate.delta === "number";
  const startsLoss = typeof totals.usable_starts_delta === "number" && totals.usable_starts_delta < 0;
  const blocking = estimated && estimate.delta <= 0;
  if (!blocking && !startsLoss) return null;
  const startsText = `${signed(totals.usable_starts_delta, 0)} usable start(s) (${totals.baseline_usable_starts} → ${totals.scenario_usable_starts})`;
  const pointsText = estimated ? `${signed(estimate.delta, 1)} Yahoo FP historical-rate scenario estimate` : "historical-rate estimate not available";
  return {
    blocking,
    starts_delta: totals.usable_starts_delta,
    points_delta: estimated ? estimate.delta : null,
    text: `LINEUP SCENARIO CONFLICT: backend decision ${move?.decision ?? "unknown"}, but the lineup scenario for this window shows `
      + `${startsText} and ${pointsText}; ${CONFLICT_SUFFIX}.`,
  };
}

/** A card is actionable only when the acquisition gate passes and no blocking scenario conflict exists. */
export function moveActionability(acquisition, conflict) {
  if (!acquisition?.actionable) return { actionable: false, reason: acquisition?.blockReason ?? "Weekly adds remaining are not verified." };
  if (conflict?.blocking) {
    return { actionable: false,
      reason: `Historical-rate scenario estimate is not positive (${signed(conflict.points_delta, 1)} Yahoo FP); see LINEUP SCENARIO CONFLICT.` };
  }
  return { actionable: true, reason: null };
}

const seasonLine = (role, player, restGames) => {
  const ros = player?.ros;
  const value = typeof ros?.value === "number" ? `season FP/G ${fixed(ros.value, 2)} (${ros.games} games, ${ros.season ?? "season unknown"})` : "season FP/G unknown";
  const games = typeof restGames === "number" ? String(restGames) : "unknown";
  return `${role} ${player?.player_name ?? "unknown player"}: ${value} · rest-of-season games ${games}`;
};

/** Separate long-term comparison from the transactions payload only (no ROS board read). */
export function rosComparison(move) {
  const check = move?.comparison?.explanation?.permanent_drop ?? null;
  const dropRest = typeof check?.drop_rest_of_season_games === "number" ? check.drop_rest_of_season_games : move?.drop_player?.schedule?.rest_of_season_games;
  return {
    title: "LONG-TERM (ROS) PROTECTION",
    lines: [seasonLine("Drop", move?.drop_player, dropRest), seasonLine("Add", move?.add_player, move?.add_player?.schedule?.rest_of_season_games)],
    note: "Current-season FP/G is season-to-date, not a projection; rest-of-season games are persisted NBA schedule counts.",
    permanent: check ? `Backend permanent-drop check: ${check.drop_games_after_window} games after the window, `
      + `permanent cost ${fixed(check.permanent_cost, 1)} Yahoo FP (arithmetic, not a projection).` : null,
  };
}

/** Availability caveat: the snapshot proves only absence from league rosters, never FA vs waiver state. */
export function availabilityCaveat(candidate) {
  const evidence = candidate?.availability_evidence;
  const classification = evidence?.classification ?? candidate?.availability_classification;
  if (classification === "UNROSTERED_FROM_COMPLETE_ROSTER_SNAPSHOT") {
    return `Not on any league roster as of ${formatTimestamp(evidence?.imported_at)}. `
      + "Free-agent vs waiver status and claim timing are not verified — confirm in Yahoo before acting.";
  }
  if (!candidate) return "Availability not verified — confirm in Yahoo before acting.";
  return `${evidence?.label ?? "Availability not verified"} — confirm in Yahoo before acting.`;
}

// --- Weekly opportunities (lineup plan days inside the horizon) ---
export function opportunitySummary(days, dates) {
  const byDate = new Map((Array.isArray(days) ? days : []).map((day) => [day.fantasy_date, day]));
  const inWindow = (dates ?? []).map((date) => byDate.get(date)).filter(Boolean);
  const missing = (dates ?? []).filter((date) => !byDate.has(date));
  const sum = (key) => inWindow.reduce((total, day) => total + (typeof day[key] === "number" ? day[key] : 0), 0);
  const gaps = [];
  for (const day of inWindow) {
    if (day.optimization_status === "INCOMPLETE") gaps.push(`${day.fantasy_date}: plan INCOMPLETE — required evidence is unknown.`);
    if (day.players_with_unknown_schedule > 0) gaps.push(`${day.fantasy_date}: ${day.players_with_unknown_schedule} player(s) with unknown schedule.`);
  }
  for (const date of missing) gaps.push(`${date}: not in the plan (outside the backend window or not loaded).`);
  const complete = inWindow.length > 0 && !missing.length
    && inWindow.every((day) => day.value_complete && typeof day.known_value_total === "number" && day.optimization_status !== "INCOMPLETE");
  const total = complete ? Math.round(inWindow.reduce((acc, day) => acc + day.known_value_total, 0) * 100) / 100 : null;
  const incompleteDays = inWindow.filter((day) => !day.value_complete).length;
  // V2.2 R-PTS-01: team games LISTED for roster players (labels; not proof of participation), kept apart from player games.
  const listedRows = inWindow.flatMap((day) => [...(day.recommended_starters ?? []), ...(day.recommended_bench ?? [])]);
  const listed = listedRows.some((row) => Array.isArray(row?.games))
    ? listedRows.reduce((total, row) => total + (Array.isArray(row?.games) ? row.games.length : 0), 0) : null;
  return {
    days: inWindow.length,
    team_games_listed: listed,
    scheduled_games: sum("known_scheduled_games"),
    usable_starts: sum("known_playable_starts"),
    unstarted_games: sum("known_unstarted_games"),
    confirmed_open: sum("confirmed_open_slot_count"),
    unresolved_open: sum("unresolved_open_slot_count"),
    bench_conflicts: inWindow.flatMap((day) => (day.benched_players_with_games ?? []).map((row) => ({
      date: day.fantasy_date, player_name: row.player_name, games: row.known_scheduled_games }))),
    estimate: { available: complete, total,
      reasons: complete ? [] : [inWindow.length ? `${incompleteDays} day(s) without complete historical values${missing.length ? `; ${missing.length} day(s) not in the plan` : ""}.` : "No plan days loaded for this window."] },
    gaps,
    missing_dates: missing,
  };
}

// --- Roster table ---
const CHANGE_ACTION = {
  START: "START (lineup)", BENCH: "BENCH (lineup)", MOVE: "MOVE slot (lineup)", SAME: "No lineup change", UNKNOWN: "Compare slot in Yahoo",
};

/** What this page actually knows: how many loaded backend pairs (supported + watch) drop this player. */
function dropCandidateFor(transactions, id) {
  const pairs = [...(transactions?.top_supported_transactions ?? []), ...(transactions?.watch_transactions ?? [])];
  const count = pairs.filter((move) => normalizeId(move?.drop_player?.player_id) === id).length;
  return count ? `Drop candidate in ${count} backend move(s)` : "Not evaluated here — see Waiver Center";
}

function nextGameText(assignments) {
  for (const { date, row } of assignments) {
    if (typeof row.known_scheduled_games === "number" && row.known_scheduled_games > 0) {
      const game = Array.isArray(row.games) && row.games.length ? row.games[0] : null;
      return `${formatFantasyDate(date)}${game ? ` · ${gameLabel(game)}` : ""}`;
    }
  }
  return assignments.some(({ row }) => typeof row.known_scheduled_games !== "number") ? "Unknown (schedule not verified)" : "None in window";
}

/** One row per rostered player: today's lineup, window plan totals, saved slot, protection, backend roster decision. */
export function rosterRows({ lineup, plan, dates, rosterPlayers, protections, moves, transactions, eligibility = null } = {}) {
  if (!lineup) return [];
  const ilStates = new Map((Array.isArray(lineup.il_states) ? lineup.il_states : []).map((row) => [normalizeId(row?.player_id), row.il_state]));
  const unavailable = lineup.optimization_status === "INCOMPLETE";
  const tomorrow = isIsoDate(lineup.fantasy_date) ? shiftDate(lineup.fantasy_date, 1) : null;
  // V2.2.1 (N1): an absent eligibility fails closed — any move shown on this table is hypothetical.
  const hypothetical = !eligibility?.clear;
  const starters = lineup.recommended_starters ?? [];
  const bench = lineup.recommended_bench ?? [];
  const diff = new Map(savedVsRecommended(rosterPlayers ?? null, starters, bench).map((row) => [row.player_id, row]));
  const planDays = new Map((plan?.days ?? []).map((day) => [day.fantasy_date, day]));
  const window = (dates ?? []).filter((date) => planDays.has(date));
  const dropMoves = new Map();
  for (const move of moves ?? []) {
    const id = normalizeId(move?.drop_player?.player_id);
    if (id !== null && !dropMoves.has(id)) dropMoves.set(id, move);
  }
  return [...starters, ...bench].map((row) => {
    const id = normalizeId(row.player_id);
    const saved = diff.get(row.player_id);
    const protection = protectionFor(protections, id);
    const perDay = [];
    let unknownDays = 0;
    let usable = 0;
    let games = 0;
    for (const date of window) {
      const day = planDays.get(date);
      const starter = (day.recommended_starters ?? []).find((item) => normalizeId(item.player_id) === id);
      const assigned = starter ?? (day.recommended_bench ?? []).find((item) => normalizeId(item.player_id) === id);
      if (!assigned || typeof assigned.known_scheduled_games !== "number") { unknownDays += 1; if (assigned) perDay.push({ date, row: assigned }); continue; }
      perDay.push({ date, row: assigned });
      games += assigned.known_scheduled_games;
      if (starter && assigned.known_scheduled_games > 0) usable += 1;
    }
    const hasPlan = Boolean(plan) && window.length > 0;
    const move = protection === "PROTECTED" ? null : dropMoves.get(id);
    const change = saved?.change ?? "UNKNOWN";
    return {
      player_id: id,
      player_name: row.player_name,
      positions: (row.eligible_positions ?? []).join(", ") || "Unknown",
      saved_slot: saved?.saved_slot ?? null,
      recommended_slot: row.slot,
      change,
      historical_fp_g: typeof row.historical_fp_g === "number" ? row.historical_fp_g : null,
      historical_fp_g_state: row.historical_fp_g_state ?? null,
      blended_fp_g: typeof row.model_production_value === "number" ? row.model_production_value : null,
      blended_label: row.model_production_label ?? null,
      window_games: hasPlan ? games : null,
      unknown_days: hasPlan ? unknownDays : null,
      usable_starts: hasPlan ? usable : null,
      next_game: hasPlan ? nextGameText(perDay) : playerGamesText(row),
      drop_candidate: dropCandidateFor(transactions, id),
      protection,
      action_code: move ? "REVIEW_DROP" : change,
      action: move ? `REVIEW DROP — top move adds ${move.add_player?.player_name ?? "a player"}${hypothetical ? " (HYPOTHETICAL — Yahoo check required)" : ""}`
        : unavailable ? "LINEUP RECOMMENDATION UNAVAILABLE" : CHANGE_ACTION[change] ?? CHANGE_ACTION.UNKNOWN,
      status: statusText(row),
      schedule: scheduleLabel(row).label,
      explanation: Array.isArray(row.explanation) ? row.explanation : [],
      // V2.2: today's team game (with the participation explanation), schedule state/note, IL state and per-day detail.
      recommended_text: unavailable ? "UNAVAILABLE" : row.slot,
      game_today: playerGamesText(row),
      schedule_state: typeof row.schedule_state === "string" ? row.schedule_state : "UNKNOWN",
      schedule_note: typeof row.schedule_note === "string" && row.schedule_note ? row.schedule_note : null,
      schedule_explanation: scheduleExplanation(row),
      il_status: ilStates.has(id) ? ilStateText(ilStates.get(id)) : row.slot === "IL" || row.slot === "IL+" ? "In an injury slot (IL state not reported)" : "—",
      days: [lineup, tomorrow ? planDays.get(tomorrow) ?? null : null].map((day, index) => ({
        label: index === 0 ? "Selected date" : "Next date",
        ...(index === 0 ? playerDayView(lineup, id) : day ? playerDayView(day, id) : { date: tomorrow, slot: "NOT LOADED", game: "Not loaded",
          start: "NOT LOADED", reason: "The backend plan for this date is not loaded." }),
      })),
    };
  });
}

/** Stable sort that never mutates; unknown (null) values always sort last. */
export function sortRosterRows(rows, key, direction = "asc") {
  const factor = direction === "desc" ? -1 : 1;
  return [...(rows ?? [])].map((row, index) => ({ row, index })).sort((a, b) => {
    const left = a.row[key];
    const right = b.row[key];
    const leftMissing = left === null || left === undefined;
    const rightMissing = right === null || right === undefined;
    if (leftMissing || rightMissing) return leftMissing === rightMissing ? a.index - b.index : leftMissing ? 1 : -1;
    const compared = typeof left === "number" && typeof right === "number" ? left - right : String(left).localeCompare(String(right));
    return compared === 0 ? a.index - b.index : compared * factor;
  }).map(({ row }) => row);
}

export const ROSTER_FILTERS = [
  { value: "ALL", label: "All players" },
  { value: "REVIEW_DROP", label: "Drop candidates in best moves" },
  { value: "LINEUP_CHANGE", label: "Lineup changes (START / BENCH / MOVE)" },
  { value: "PROTECTED", label: "PROTECTED players" },
  { value: "OPEN_TO_DROP", label: "OPEN TO DROP players" },
];

export function filterRosterRows(rows, { query = "", action = "ALL" } = {}) {
  const needle = query.trim().toLowerCase();
  return (rows ?? []).filter((row) => {
    if (needle && !String(row.player_name ?? "").toLowerCase().includes(needle)) return false;
    if (action === "REVIEW_DROP") return row.action_code === "REVIEW_DROP";
    if (action === "LINEUP_CHANGE") return ["START", "BENCH", "MOVE"].includes(row.action_code);
    if (action === "PROTECTED" || action === "OPEN_TO_DROP") return row.protection === action;
    return true;
  });
}

/** r3: keys to read now — missing or previously failed (failures are never cached); successes are kept. */
export function scenarioKeysToFetch(keys, cache) {
  return (keys ?? []).filter((key) => !cache?.[key] || !cache[key].data);
}

/** r3: a copy of the cache without the given horizon's entries (its moves were reloaded). */
export function invalidateScenarioMode(cache, mode) {
  const next = {};
  for (const [key, value] of Object.entries(cache ?? {})) {
    if (key.split(":")[2] !== mode) next[key] = value;
  }
  return next;
}

// ---------------------------------------------------------------------------------------------------------------
// V2.1 — daily strategy + visible waiver recommendations. Display-only categorisation of backend results; order is
// always the backend order inside each category (A, then B, then C). No ranking formula and no scoring here.
// ---------------------------------------------------------------------------------------------------------------

export const ANALYSIS_WINDOWS = [
  { id: "today", label: "TODAY" },
  { id: "tomorrow", label: "TOMORROW" },
  { id: "this_week", label: "REST OF WEEK" },
  { id: "next_7_days", label: "NEXT 7 DAYS" },
  { id: "next_14_days", label: "NEXT 14 DAYS" },
];
export const SINGLE_DATE_LABEL = "SINGLE PACIFIC DATE — not the Yahoo matchup week";
export const TIMING_NOT_VERIFIED = "TRANSACTION TIMING NOT VERIFIED";
export const NO_VERIFIED_MOVE = "NO VERIFIED ACTIONABLE MOVE";
const DAILY_WINDOWS = new Set(["today", "tomorrow"]);

/** Request parameters for a UI window (03 mapping): lineup date, scenario window and waiver mode. */
export function windowRequest(id, today) {
  const item = ANALYSIS_WINDOWS.find((entry) => entry.id === id);
  if (!item || !isIsoDate(today)) return null;
  if (DAILY_WINDOWS.has(id)) {
    const day = id === "today" ? today : shiftDate(today, 1);
    return { id, label: item.label, lineupDate: day, scenarioWindow: id, waiverMode: "this_week", daily: true, dates: [day],
      note: `${SINGLE_DATE_LABEL}. Waiver pairs and candidates come from the rest-of-week (this_week) waiver analysis and are re-checked by the lineup scenario for this one date; ${TIMING_NOT_VERIFIED} (add/drop effective date, waiver period and game locks are not checked), so no move is actionable here.` };
  }
  const note = id === "this_week"
    ? "Pacific today through Sunday — rolling-to-Sunday fallback; Yahoo matchup bounds unverified."
    : `Rolling ${id === "next_7_days" ? 7 : 14}-day window from Pacific today; Yahoo matchup-week bounds are not verified.`;
  return { id, label: item.label, lineupDate: today, scenarioWindow: id, waiverMode: id, daily: false, dates: horizonDates(today, id), note };
}

const CAPACITY_UNBLOCK = "Resolve the roster in Yahoo (see the roster blocker card), then the owner refreshes the Yahoo roster import.";

/** Roster-capacity gate: anything but available with a determined shape blocks every add/drop (fail-closed). */
export function capacityGate(capacity) {
  if (!capacity) {
    const text = "BLOCKED: ROSTER LEGALITY — roster capacity was not reported, so roster legality is not verified.";
    return { open: false, reason: text, detail: text, unblock: CAPACITY_UNBLOCK };
  }
  if (capacity.state !== "available" || capacity.transaction_shape === "UNDETERMINED") {
    const blockers = (Array.isArray(capacity.blockers) ? capacity.blockers : []).filter((item) => typeof item === "string" && item);
    const detail = blockers.join(" ") || capacity.headline || capacity.short_reason || "";
    // V2.2 (RED 7): rows carry this short reason; the full roster text is shown once (blocker card) and in row details.
    return { open: false,
      reason: `BLOCKED: ROSTER LEGALITY — roster capacity ${capacity.state}, transaction shape ${capacity.transaction_shape ?? "unknown"}; see the roster issue above.`,
      detail: detail || `Roster capacity ${capacity.state}.`, unblock: CAPACITY_UNBLOCK };
  }
  return { open: true, reason: null, detail: null, unblock: null };
}

/** One fail-closed card per injury-slot occupant whose persisted Yahoo eligibility no longer lists that slot. */
export function ilBlockerCards(capacity) {
  if (!capacity || capacityGate(capacity).open) return [];
  const blockers = Array.isArray(capacity.blockers) ? capacity.blockers : [];
  const importedAt = capacity.evidence?.as_of ?? null;
  const parsedImport = importedAt ? new Date(importedAt) : null;
  const importText = parsedImport && !Number.isNaN(parsedImport.getTime())
    ? `Yahoo roster import ${formatTimestamp(importedAt)} (${parsedImport.toISOString().replace(/\.\d+Z$/, "Z")})`
    : "Yahoo roster import time not reported";
  const snapshot = `${importText}; slot assignments as of ${capacity.assignment_as_of ?? "unknown"}`;
  const assignments = Array.isArray(capacity.assignments) ? capacity.assignments : [];
  const cards = assignments.filter((row) => row?.slot_kind === "injury" && row.eligible_positions_known && row.roster_slot
    && !(Array.isArray(row.eligible_injury_slots) ? row.eligible_injury_slots : []).includes(row.roster_slot)).map((row) => ({
    player_id: row.player_id,
    player_name: row.player_name,
    slot: row.roster_slot,
    status: `Yahoo status ${row.yahoo_status ?? "none"}${row.status_label ? ` (${row.status_label})` : ""}${row.injury_note ? ` · ${row.injury_note}` : ""}`,
    eligibility: `Persisted Yahoo eligibility (${row.positions ?? "positions unknown"}) no longer lists ${row.roster_slot}`,
    snapshot,
    rule: "A player whose persisted Yahoo eligibility does not include the injury slot they occupy makes roster capacity CONFLICTING; every add/drop is blocked here (fail-closed) until the roster is resolved. Yahoo's own transaction lock is not readable, so this rule is applied conservatively.",
    unblock: `In Yahoo, move ${row.player_name} out of ${row.roster_slot} (to the bench or an active slot; a drop may be needed if the roster is full), or wait for Yahoo to restore ${row.roster_slot} eligibility. Then the owner refreshes the Yahoo roster import.`,
    blocker: blockers.find((text) => typeof text === "string" && text.includes(row.player_name)) ?? blockers[0] ?? "",
  }));
  if (cards.length) return cards;
  return [{ player_id: null, player_name: null, slot: null,
    status: capacity.headline ?? `Roster capacity ${capacity.state}`,
    eligibility: blockers.join(" ") || "No specific roster blocker was reported.",
    snapshot,
    rule: "Roster capacity is not available, so roster legality cannot be verified; every add/drop is blocked here (fail-closed).",
    unblock: CAPACITY_UNBLOCK, blocker: blockers[0] ?? "" }];
}

/** Historical-rate FP difference only when the backend estimate is AVAILABLE; otherwise NOT ESTIMABLE, never a number. */
export function fpDifferenceText(scenario) {
  const estimate = scenario?.historical_rate_estimate;
  if (estimableFpDelta(scenario) === null) {
    return { available: false, label: null, text: "NOT ESTIMABLE", reasons: Array.isArray(estimate?.reasons) ? estimate.reasons : [] };
  }
  return { available: true, label: "HISTORICAL-RATE SCENARIO ESTIMATE", text: `${signed(estimate.delta, 1)} Yahoo FP`, reasons: [] };
}

const API_FAILURES = {
  404: "NOT FOUND (HTTP 404) — the team, player or window is not in the saved data.",
  409: "CONFLICT (HTTP 409) — saved data is changing (for example a refresh in progress); retry shortly.",
  422: "REQUEST REJECTED (HTTP 422) — the player or window is not valid for this team.",
  500: "SERVER ERROR (HTTP 500) — the analysis failed on the server.",
  502: "BAD GATEWAY (HTTP 502) — the API is temporarily unreachable.",
  503: "BUSY (HTTP 503) — the server is busy with other analyses; retry shortly.",
  504: "GATEWAY TIMEOUT (HTTP 504) — the analysis took too long on the server.",
};

/** Distinct, explicit failure text; a failed read is never evidence that no useful move exists. */
export function apiFailureText(error) {
  const status = typeof error?.status === "number" ? error.status : 0;
  const code = error?.code ?? null;
  let text;
  if (code === "TIMEOUT") text = "TIMED OUT — the request took too long in the browser.";
  else if (code === "NETWORK_ERROR") text = "NETWORK ERROR — the API could not be reached.";
  else if (API_FAILURES[status]) text = API_FAILURES[status];
  else if (status) text = `REQUEST FAILED (HTTP ${status}).`;
  else text = "REQUEST FAILED — unexpected error.";
  const detail = typeof error?.message === "string" && error.message ? ` ${error.message}` : "";
  const request = error?.requestId ? ` Request ID: ${error.requestId}.` : "";
  return `${text}${detail}${request} This is not evidence that no useful move exists.`;
}

/** r2 F6: scenario cache/lookup key; the window's first date is part of it, so a Pacific-midnight rollover never reuses a stale read. */
export function scenarioKeyFor(add, drop, windowId, startDate = null) {
  return `${add}:${drop}:${windowId}${startDate ? `:${startDate}` : ""}`;
}

/** r2 F6: a scenario is only trusted for the date it was computed for. */
export function scenarioMatchesDate(scenario, startDate) {
  if (!startDate) return true;
  return scenario?.window_start === startDate;
}

const pairKeyOf = (add, drop) => `${normalizeId(add)}:${normalizeId(drop) ?? "-"}`;
const reasonOf = (move) => move?.comparison?.explanation?.primary_reason ?? move?.reasons?.[0] ?? "No reason reported.";
export const BOARD_CANDIDATE_LIMIT = 12;
const REPLACEMENT_TARGET_LIMIT = 5;

/** Board candidates in backend decision_rank order (missing ranks keep their backend position after ranked ones). */
export function boardCandidates(board, limit = BOARD_CANDIDATE_LIMIT) {
  const list = Array.isArray(board?.candidates) ? board.candidates : [];
  return list.map((candidate, index) => ({ candidate, index }))
    .sort((a, b) => {
      const ra = typeof a.candidate?.decision_rank === "number" ? a.candidate.decision_rank : Number.POSITIVE_INFINITY;
      const rb = typeof b.candidate?.decision_rank === "number" ? b.candidate.decision_rank : Number.POSITIVE_INFINITY;
      return ra === rb ? a.index - b.index : ra - rb;
    })
    .slice(0, limit).map((item) => item.candidate);
}

/**
 * V2.3.3.4 (V2334-D1): a read lineup scenario verifies a positive weekly lineup impact only when its totals are COMPLETE
 * and its historical-rate estimate is AVAILABLE with a numeric delta > 0. Otherwise returns why the impact is unverified
 * (incomplete dates and/or estimate reasons). Display gate only; no backend number is changed.
 */
export function lineupImpactGap(scenario) {
  const totals = scenario?.totals ?? null;
  const estimate = scenario?.historical_rate_estimate ?? null;
  const complete = totals?.state === "COMPLETE";
  const positive = estimate?.state === "AVAILABLE" && typeof estimate.delta === "number" && Number.isFinite(estimate.delta) && estimate.delta > 0;
  if (complete && positive) return null;
  const incompleteDates = (Array.isArray(totals?.incomplete_dates) ? totals.incomplete_dates : []).filter((date) => typeof date === "string");
  const dateText = incompleteDates.map(formatFantasyDate).join(", ");
  const estimateReasons = (Array.isArray(estimate?.reasons) ? estimate.reasons : []).filter((item) => typeof item === "string" && item);
  const parts = [];
  if (!totals) parts.push("the lineup scenario reported no window totals");
  else if (!complete) parts.push(`the lineup scenario is INCOMPLETE${dateText ? ` for ${dateText}` : ""} (schedule, status or identity evidence unknown on ${incompleteDates.length === 1 ? "that date" : "those dates"})`);
  if (!positive) parts.push(`the weekly FP impact is not estimable${estimateReasons.length ? `: ${estimateReasons.join(" ")}` : ""}`);
  return {
    incompleteDates,
    estimateReasons,
    blocker: `LINEUP IMPACT UNVERIFIED — ${parts.join("; ")}`.replace(/[.\s]*$/, "."),
    unblock: `A complete lineup scenario for every date in this window (for example after the schedule import covers ${dateText || "every date in this window"}).`,
  };
}

/**
 * One table: A (actionable: transaction-analysis supported pairs passing every gate with a verified positive lineup
 * impact), U (model-supported pairs whose lineup impact is unverified), H (Yahoo check), B (watch / potential targets /
 * daily-demoted pairs) and C (hard-blocked pairs). Backend order inside each category; C never outranks A.
 */
export function opportunityRows({ windowId, transactions = null, board = null, replacements = [], scenarios = {}, protections = {}, acquisition = null,
  scenarioDate = null, planning = false, rosterChanged = false, accessMode = null } = {}) {
  const daily = DAILY_WINDOWS.has(windowId);
  const out = { A: [], U: [], H: [], B: [], C: [] };
  const txEligibility = eligibilityView(transactions);
  const seen = new Set();
  const seenAdds = new Set();
  const push = (category, row) => {
    const key = pairKeyOf(row.add_id, row.drop_id);
    if (seen.has(key)) return;
    seen.add(key);
    seenAdds.add(normalizeId(row.add_id));
    const scenarioKeyValue = normalizeId(row.add_id) !== null && normalizeId(row.drop_id) !== null ? scenarioKeyFor(row.add_id, row.drop_id, windowId, scenarioDate) : null;
    // r2 F5: a watch / potential row whose drop the manager PROTECTED says so.
    const status = category === "B" && normalizeId(row.drop_id) !== null && protectionFor(protections, row.drop_id) === "PROTECTED"
      ? `${row.status} — drop is PROTECTED` : row.status;
    // V2.2: every row names its underlying model verdict, the shared transaction status and the next required check.
    out[category].push({ underlying: row.decision ?? "unknown", transaction_status: row.eligibility?.label ?? txEligibility.label, detail: null,
      ...row, next_check: row.next_check ?? row.unblock, status, key, category, scenarioKey: scenarioKeyValue });
  };
  const hypothetical = (eligibility) => ({ status: HYPOTHETICAL_STATUS, eligibility,
    blocker: eligibility.state === "NOT_REPORTED" ? YAHOO_CHECK_NOT_REPORTED : YAHOO_CHECK_SHORT,
    detail: [eligibility.headline, ...eligibility.reasons].filter(Boolean).join(" "),
    unblock: eligibilityNextCheck(eligibility) });
  const txGate = capacityGate(transactions?.roster_capacity ?? null);
  const timing = { blocker: `${TIMING_NOT_VERIFIED} — this is a single-date window; the Yahoo add/drop effective date, waiver period and game locks are not checked.`,
    unblock: "Confirm in Yahoo that the add takes effect for this date before tip-off; or use REST OF WEEK / NEXT 7 / NEXT 14 for an actionable move." };

  for (const move of Array.isArray(transactions?.top_supported_transactions) ? transactions.top_supported_transactions : []) {
    const model = modelDecisionOf(move);
    const base = { source: "top", move, decision: move?.decision ?? "unknown", underlying: model ?? "unknown", add_id: move?.add_player?.player_id,
      add_name: move?.add_player?.player_name ?? "unknown",
      drop_id: move?.drop_player?.player_id, drop_name: move?.drop_player?.player_name ?? "unknown", why: reasonOf(move),
      evidence: [...(move?.reasons ?? [])], origin: "Transaction analysis — supported pair" };
    if (!ACTIONABLE_DECISIONS.has(model)) {
      push("B", { ...base, status: `NOT ACTIONABLE — backend decision ${move?.decision ?? "unknown"}`,
        blocker: `Backend decision ${move?.decision ?? "unknown"} is not MUST ADD, ADD or STREAM.`, unblock: "The backend upgrades the decision on refreshed evidence." });
      continue;
    }
    const key = scenarioKeyFor(move.add_player?.player_id, move.drop_player?.player_id, windowId, scenarioDate);
    const entry = scenarios?.[key];
    // r2 F1/F6: only a returned scenario for this window's first date verifies the lineup check.
    const verified = Boolean(entry?.data) && scenarioMatchesDate(entry.data, scenarioDate);
    const conflict = scenarioConflict(move, verified ? entry.data : (entry?.error ? { error: entry.error } : null));
    const overall = modelDecisionOf(transactions) ?? "unknown";
    let hard = null;
    if (rosterChanged) {
      hard = { status: ROSTER_CHANGED_STATUS, blocker: ROSTER_CHANGED_BLOCKER, unblock: rosterChangedUnblockText(accessMode) };
    } else if (!txGate.open) hard = { status: "BLOCKED: ROSTER LEGALITY", blocker: txGate.reason, detail: txGate.detail, unblock: txGate.unblock };
    else if (protectionFor(protections, move.drop_player?.player_id) === "PROTECTED") {
      hard = { status: "BLOCKED: PROTECTED DROP", blocker: `You marked ${base.drop_name} PROTECTED.`, unblock: `Change ${base.drop_name}'s protection to UNDECIDED or OPEN TO DROP.` };
    } else if (!acquisition?.actionable) {
      hard = { status: "BLOCKED: ACQUISITIONS NOT VERIFIED", blocker: acquisition?.blockReason ?? "Weekly adds remaining are not verified.",
        unblock: "Refresh the league import (owner) or wait for the next Yahoo week's adds." };
    } else if (entry?.error && !planning) {
      hard = { status: "BLOCKED: LINEUP CHECK FAILED", blocker: `LINEUP CHECK FAILED — the lineup scenario could not be read: ${entry.error}`,
        unblock: "RETRY LINEUP SCENARIO; the pair stays blocked until its lineup check is read." };
    } else if (conflict?.blocking) {
      hard = { status: "BLOCKED: LINEUP SCENARIO CONFLICT", blocker: conflict.text, unblock: "A lineup scenario with a positive historical-rate estimate for this window." };
    }
    if (hard) push("C", { ...base, ...hard });
    else if (txEligibility.state === "BLOCKED") {
      push("C", { ...base, status: "BLOCKED: TRANSACTION ELIGIBILITY", blocker: "Transaction eligibility BLOCKED — see the roster issue above.",
        detail: [txEligibility.headline, ...txEligibility.reasons].filter(Boolean).join(" "), unblock: eligibilityNextCheck(txEligibility) });
    } else if (!txEligibility.clear) push("H", { ...base, ...hypothetical(txEligibility) });
    else if (daily) push("B", { ...base, status: `${TIMING_NOT_VERIFIED} — backend ${move.decision} (rest of week)`, ...timing });
    else if (!ACTIONABLE_DECISIONS.has(overall)) {
      // r2 F7: the overall transaction decision must itself be actionable.
      push("B", { ...base, status: `NOT ACTIONABLE — overall backend decision ${overall}`,
        blocker: `The transaction analysis' overall decision is ${overall}, not MUST ADD, ADD or STREAM.`, unblock: "The backend's overall decision becomes actionable on refreshed evidence." });
    } else if (!verified && !planning) {
      push("B", { ...base, status: `LINEUP CHECK NOT VERIFIED — backend ${move.decision}`,
        blocker: entry?.data ? `LINEUP CHECK NOT VERIFIED — the lineup scenario is for ${entry.data.window_start ?? "an unknown date"}, not ${scenarioDate}.`
          : "LINEUP CHECK NOT VERIFIED — the lineup scenario for this pair is pending or was not read.",
        unblock: "The lineup scenario for this pair and window loads (or RETRY LINEUP SCENARIO)." });
    } else {
      // V2.3.3.4 (V2334-D1): a read scenario must verify a positive lineup impact; otherwise the pair is conditional analysis (U).
      const gap = verified ? lineupImpactGap(entry.data) : null;
      if (gap) {
        push("U", { ...base, status: `MODEL SUPPORTED — LINEUP IMPACT UNVERIFIED (backend ${move.decision})`, blocker: gap.blocker, unblock: gap.unblock });
      } else push("A", { ...base, status: `ACTIONABLE — ${move.decision}`, blocker: conflict ? conflict.text : "None", unblock: "—" });
    }
  }

  for (const move of Array.isArray(transactions?.watch_transactions) ? transactions.watch_transactions : []) {
    push("B", { source: "watch", move, decision: move?.decision ?? "WATCH", add_id: move?.add_player?.player_id, add_name: move?.add_player?.player_name ?? "unknown",
      drop_id: move?.drop_player?.player_id, drop_name: move?.drop_player?.player_name ?? "unknown", why: reasonOf(move), evidence: [...(move?.reasons ?? [])],
      origin: "Transaction analysis — watch pair", status: `WATCH — backend decision ${move?.decision ?? "WATCH"}`,
      blocker: `Backend decision ${move?.decision ?? "WATCH"}: the evidence does not clear the supported-move bar.${txGate.open ? "" : ` ${txGate.reason}`}`,
      detail: txGate.open ? null : txGate.detail,
      unblock: "More current-season evidence (games, role) that lets the backend upgrade the decision." });
  }

  const deferredC = [];
  for (const payload of Array.isArray(replacements) ? replacements : []) {
    if (!payload) continue;
    const gate = capacityGate(payload.roster_capacity ?? null);
    const eligibility = eligibilityView(payload);
    const summary = payload.drop_summary ?? null;
    const dropId = summary?.drop_player_id ?? payload.selected_drop_player_id ?? null;
    const dropName = summary?.drop_player_name ?? "selected drop";
    const protectedDrop = protectionFor(protections, dropId) === "PROTECTED";
    const list = (Array.isArray(payload.candidates) ? payload.candidates : [])
      .filter((candidate) => ACTIONABLE_DECISIONS.has(modelActionOf(candidate)) || modelActionOf(candidate) === "WATCH").slice(0, REPLACEMENT_TARGET_LIMIT);
    for (const candidate of list) {
      const best = summary?.best_valid_replacement_id === candidate.player_id;
      const action = modelActionOf(candidate);
      const base = { source: "replacements", decision: action, underlying: action, eligibility,
        add_id: candidate.player_id, add_name: candidate.player_name ?? "unknown",
        drop_id: dropId, drop_name: dropName, why: (best && summary?.headline) || candidate.verdict_text || candidate.reasons?.[0] || `Per-drop verdict ${candidate.verdict ?? "unknown"}.`,
        evidence: [summary?.headline, ...(candidate.evidence_blockers ?? [])].filter(Boolean),
        origin: `Per-drop comparison (Compare a Specific Drop: ${dropName})`, index: candidate?.comparison?.net_improvement ?? null };
      if (action === "WATCH") {
        push("B", { ...base, status: `WATCH — per-drop verdict ${candidate.verdict ?? "WATCH"}`,
          blocker: `${candidate.evidence_blockers?.[0] ?? candidate.verdict_text ?? "Backend WATCH."}${gate.open ? "" : ` ${gate.reason}`}`,
          detail: gate.open ? null : gate.detail,
          unblock: "More current-season evidence (games, role) that lets the backend upgrade the decision." });
      } else if (!gate.open) {
        // r2 F3: the per-drop headline is context, never advice, while roster legality blocks the move.
        deferredC.push({ ...base, why: `Per-drop summary (blocked by roster legality): ${base.why}`, status: "BLOCKED: ROSTER LEGALITY", blocker: gate.reason,
          detail: gate.detail, unblock: gate.unblock });
      } else if (protectedDrop) {
        deferredC.push({ ...base, status: "BLOCKED: PROTECTED DROP", blocker: `You marked ${dropName} PROTECTED.`, unblock: `Change ${dropName}'s protection to UNDECIDED or OPEN TO DROP.` });
      } else if (!eligibility.clear) {
        push("H", { ...base, ...hypothetical(eligibility), why: `Per-drop comparison: ${base.why}` });
      } else {
        push("B", { ...base, status: `PER-DROP ${action} — not a transaction-analysis pair`,
          blocker: "Not among the transaction analysis' supported pairs for this window (per-drop comparisons are not checked against every gate).",
          unblock: "The pair appears as a supported pair in the transaction analysis for this window." });
      }
    }
  }

  const boardGate = capacityGate(board?.roster_capacity ?? null);
  const boardRows = [];
  for (const candidate of boardCandidates(board)) {
    if (!candidate || seenAdds.has(normalizeId(candidate.player_id))) continue;
    if (deferredC.some((row) => normalizeId(row.add_id) === normalizeId(candidate.player_id))) continue;
    const blockers = Array.isArray(candidate.evidence_blockers) ? candidate.evidence_blockers : [];
    boardRows.push({ source: "board", decision: candidate.recommended_action, add_id: candidate.player_id, add_name: candidate.player_name ?? "unknown",
      drop_id: candidate.comparison?.player_id ?? null, drop_name: candidate.comparison?.player_name ?? "Not determined",
      status: `POTENTIAL TARGET — ${candidate.recommended_action ?? "unknown"}${candidate.verdict ? ` (${candidate.verdict})` : ""}`,
      why: candidate.verdict_text || candidate.reasons?.[0] || `Backend class ${candidate.decision_support_class ?? "not reported"}${typeof candidate.decision_rank === "number" ? `, decision rank ${candidate.decision_rank}` : ""}.`,
      blocker: blockers[0] ?? (boardGate.open ? `Backend action ${candidate.recommended_action ?? "unknown"}; not a supported transaction pair.` : boardGate.reason),
      detail: boardGate.open ? null : boardGate.detail, underlying: candidate.model_recommended_action ?? candidate.recommended_action ?? "unknown",
      unblock: boardGate.open ? "The candidate appears as a supported pair in the transaction analysis for this window." : boardGate.unblock,
      evidence: blockers.slice(1), origin: `Waiver board (decision rank ${candidate.decision_rank ?? "not reported"})` });
  }
  for (const row of boardRows) push("B", row);
  for (const row of deferredC) push("C", row);

  return ["A", "U", "H", "B", "C"].flatMap((category) => out[category].map((row, index) => ({ ...row, rank: `${category}${index + 1}` })));
}

export const ROSTER_CHANGED_STATUS = "BLOCKED: SAVED ROSTER CHANGED";
const ROSTER_CHANGED_BLOCKER = "You reported Yahoo roster changes since the saved import; this pair is analysis only until the roster is reconciled.";
const ROSTER_CHANGED_UNBLOCK = "Reconcile your roster (owner-authorized Yahoo-only roster refresh, or I HAVE RECONCILED MY ROSTER).";
// Personal-Use Access: PERSONAL_PRIVATE has no owner wording; OWNER_SESSION, a missing or an invalid mode keep the text above.
export function rosterChangedUnblockText(accessMode) {
  return accessMode === "PERSONAL_PRIVATE" ? "Reconcile your roster (Yahoo-only roster refresh, or I HAVE RECONCILED MY ROSTER)." : ROSTER_CHANGED_UNBLOCK;
}

export const NO_MOVE_REASONS = {
  NO_VERIFIED_LINEUP_GAIN: (count) => `No verified positive lineup improvement exists for this window. ${count} model-supported move(s) are shown as conditional analysis — lineup impact unverified.`,
  API_FAILED: "(e) The waiver analysis could not be read. This is not evidence that no useful move exists.",
  ROSTER_CHANGED: "Your saved Yahoo roster is reported changed since the import; every move is analysis only until reconciled.",
  ENGINE_COULD_NOT_EVALUATE: "(c) The waiver engine could not evaluate add/drop pairs (roster capacity or evidence is insufficient). Named targets and blocked comparisons are still listed below.",
  NO_VERIFIED_AVAILABLE_PLAYERS: "(d) No verified available players were found in the saved player pool.",
  NONE_PASSED_ELIGIBILITY: "(b) Pairs exist, but none passed every gate (roster legality, protection, acquisitions, lineup scenario, transaction timing). See each row's blocker.",
  NO_BENEFICIAL_MOVE: "(a) The backend found no beneficial move for this window.",
  YAHOO_CHECK_REQUIRED: "(f) Model-supported pairs exist, but Yahoo transaction eligibility is not verified (see the IL issue above), so every such pair is HYPOTHETICAL - YAHOO CHECK REQUIRED and none is actionable.",
};

/** Why no Category A row exists (null when one does). */
export function noMoveReason({ rows = [], transactions = null, board = null, failed = false, rosterChanged = false } = {}) {
  if (rows.some((row) => row.category === "A")) return null;
  let code;
  const unverified = rows.filter((row) => row.category === "U").length;
  if (failed && !transactions) code = "API_FAILED";
  else if (rosterChanged) code = "ROSTER_CHANGED";
  else if (!capacityGate(transactions?.roster_capacity ?? board?.roster_capacity ?? null).open || transactions?.decision === "INSUFFICIENT EVIDENCE") code = "ENGINE_COULD_NOT_EVALUATE";
  else if (unverified) code = "NO_VERIFIED_LINEUP_GAIN";
  else if (rows.some((row) => row.category === "H")) code = "YAHOO_CHECK_REQUIRED";
  else if (rows.some((row) => row.source === "top" || row.category === "C")) code = "NONE_PASSED_ELIGIBILITY";
  else if (board && Array.isArray(board.candidates) && board.candidates.length === 0 && !(transactions?.evaluated_pair_count > 0)) code = "NO_VERIFIED_AVAILABLE_PLAYERS";
  else code = "NO_BENEFICIAL_MOVE";
  const reasons = Array.isArray(transactions?.decision_reasons) ? transactions.decision_reasons.join(" ") : "";
  const reason = NO_MOVE_REASONS[code];
  const text = typeof reason === "function" ? reason(unverified) : reason;
  return { code, header: NO_VERIFIED_MOVE, text,
    backend: transactions?.decision ? `Backend decision: ${transactions.decision}.${reasons ? ` ${reasons}` : ""}` : null };
}

/**
 * Drop candidates to compare (bounded): OPEN TO DROP players first, then backend review/watch replacements in board
 * order, then transaction-pair drops. PROTECTED players are never drop candidates. No names are hard-coded.
 */
export function dropCandidates({ board = null, transactions = null, protections = {}, roster = [], limit = 3 } = {}) {
  const names = new Map();
  const remember = (id, name) => { const key = normalizeId(id); if (key !== null && name && !names.has(key)) names.set(key, name); };
  for (const row of Array.isArray(board?.roster) ? board.roster : []) remember(row?.player_id, row?.player_name);
  for (const row of Array.isArray(roster) ? roster : []) remember(row?.player_id, row?.player_name);
  const pairs = [...(transactions?.top_supported_transactions ?? []), ...(transactions?.watch_transactions ?? [])];
  for (const move of pairs) remember(move?.drop_player?.player_id, move?.drop_player?.player_name);
  const out = [];
  const add = (id, source) => {
    const key = normalizeId(id);
    if (key === null || out.length >= limit || out.some((row) => row.player_id === Number(key))) return;
    if (protectionFor(protections, key) === "PROTECTED" || !names.has(key)) return;
    out.push({ player_id: Number(key), player_name: names.get(key), source });
  };
  for (const [id, value] of Object.entries(protections ?? {})) if (value === "OPEN_TO_DROP") add(id, "OPEN TO DROP (your setting)");
  // Guardian r1: the GATED roster_decision only. Under a non-CLEAR transaction eligibility the backend reports
  // hypothetical_replacement (model value in model_roster_decision, never read here); it is a comparison candidate only.
  const SOURCE = {
    review_replacement: "Backend roster decision review_replacement",
    hypothetical_replacement: "Backend roster decision hypothetical_replacement (Yahoo check required)",
    watch_replacement: "Backend roster decision watch_replacement",
  };
  for (const decision of ["review_replacement", "hypothetical_replacement", "watch_replacement"]) {
    for (const row of Array.isArray(board?.roster) ? board.roster : []) if (row?.roster_decision === decision) add(row.player_id, SOURCE[decision]);
  }
  for (const move of pairs) add(move?.drop_player?.player_id, "Drop in a backend transaction pair");
  return out;
}

/** COMPARE A PLAYER: the first `limit` replacement targets in backend order. Indexes are never labelled FP. */
export function compareTargets(replacements, limit = 5) {
  const list = Array.isArray(replacements?.candidates) ? replacements.candidates : [];
  return list.slice(0, limit).map((candidate) => ({
    player_id: candidate.player_id, player_name: candidate.player_name, recommended_action: candidate.recommended_action ?? null,
    verdict: candidate.verdict ?? null, verdict_text: candidate.verdict_text ?? null,
    roster_index_delta: typeof candidate.comparison?.net_improvement === "number" ? candidate.comparison.net_improvement : null,
    blocker: candidate.evidence_blockers?.[0] ?? null,
  }));
}

/** Post-move lineup per date from the scenario per-date detail (counts only; the backend returns no per-player slots). */
export function postMoveDays(scenario) {
  const days = Array.isArray(scenario?.days) ? scenario.days : [];
  return days.map((day) => ({
    date: day.date,
    starts: `${day.baseline_usable_starts} → ${day.scenario_usable_starts}`,
    games: `${day.baseline_scheduled_games} → ${day.scenario_scheduled_games}`,
    open: `${day.baseline_open_slots} → ${day.scenario_open_slots}`,
    status: day.baseline_status === day.scenario_status ? day.scenario_status : `${day.baseline_status} → ${day.scenario_status}`,
    add: day.add_starts ? "starts" : "does not start",
    drop: day.drop_starts ? "started (lost)" : "was not starting",
  }));
}

/** INCOMPLETE optimizer output is never start/bench advice. */
export function lineupRecommendationState(lineup) {
  if (!lineup) return { available: false, text: "Lineup not loaded." };
  if (lineup.optimization_status === "INCOMPLETE") {
    return { available: false, text: "LINEUP RECOMMENDATION UNAVAILABLE — required schedule, status or identity evidence is unknown for this date (or its games are already in progress or final); no start/bench advice is given." };
  }
  return { available: true, text: optimizationStatusText(lineup.optimization_status) };
}

/** Bounded concurrency for heavy reads (default 2 at once); aborted tasks still release their slot. */
export function createLimiter(max = 2) {
  let active = 0;
  const queue = [];
  const next = () => {
    if (active >= max || !queue.length) return;
    active += 1;
    const { task, resolve, reject } = queue.shift();
    Promise.resolve().then(task).then(resolve, reject).finally(() => { active -= 1; next(); });
  };
  const run = (task) => new Promise((resolve, reject) => { queue.push({ task, resolve, reject }); next(); });
  run.active = () => active;
  run.pending = () => queue.length;
  return run;
}

/** r2 F2: a backend move card is actionable only when its opportunity row is Category A (and its own gates pass). */
export function cardActionability({ row = null, baseGate = null, daily = false } = {}) {
  if (baseGate && !baseGate.actionable) return { actionable: false, reason: baseGate.reason };
  if (daily) return { actionable: false, reason: `${TIMING_NOT_VERIFIED} for a single-date window.` };
  if (!row) return { actionable: false, reason: "This pair is not in the opportunity table for this window." };
  if (row.category !== "A") return { actionable: false, reason: `${row.status}: ${row.blocker}` };
  return { actionable: true, reason: null };
}

/** r2 F4: the blocker for a COMPARE A PLAYER target (null when none applies); capacity first, then protection, then timing. */
export function compareRowBlocker({ action = null, gate = null, daily = false, protectedDrop = false, eligibility = undefined, rosterChanged = false } = {}) {
  if (!ACTIONABLE_DECISIONS.has(action)) return null;
  if (rosterChanged) return { status: ROSTER_CHANGED_STATUS, blocker: ROSTER_CHANGED_BLOCKER };
  if (gate && !gate.open) return { status: "BLOCKED: ROSTER LEGALITY", blocker: gate.reason };
  if (protectedDrop) return { status: "BLOCKED: PROTECTED DROP", blocker: "You marked this player PROTECTED; comparison only." };
  // V2.2.1 (N1): a compare target is an ADD + DROP; it keeps its model action only when eligibility is fully CLEAR.
  if (!transactionClear(eligibility)) {
    const status = typeStatus(eligibility, "ADD_DROP");
    return { status: HYPOTHETICAL_STATUS, blocker: status.state === "NOT_REPORTED" ? YAHOO_CHECK_NOT_REPORTED : YAHOO_CHECK_SHORT };
  }
  if (daily) return { status: `${TIMING_NOT_VERIFIED}`, blocker: `${TIMING_NOT_VERIFIED} — single-date window; the Yahoo add/drop effective date, waiver period and game locks are not checked.` };
  return null;
}

// ---------------------------------------------------------------------------------------------------------------
// V2.2 — IL holdover strategy and the shared transaction eligibility. Display only: every state, count and gate
// result comes from the backend (capacity il_state, transaction_eligibility, the activation scenario).
// ---------------------------------------------------------------------------------------------------------------

export const HYPOTHETICAL_STATUS = "HYPOTHETICAL - YAHOO CHECK REQUIRED";
export const ELIGIBILITY_BANNER_LABEL = "HYPOTHETICAL - YAHOO CONFIRMATION REQUIRED";
export const MODEL_SUPPORTED_HEADLINE = "Model-supported comparison; Yahoo transaction eligibility is not verified.";
export const YAHOO_CHECK_SHORT = "Yahoo check required — see IL issue";
const YAHOO_CHECK_NOT_REPORTED = "Yahoo check required — transaction eligibility not reported";
export const ACTIVATION_TIMING_NOT_VERIFIED = "ACTIVATION TIMING NOT VERIFIED";

/** V2.2: the per-drop candidate's underlying model action (model_recommended_action when the backend gated it). */
function modelActionOf(candidate) {
  return candidate?.model_recommended_action ?? candidate?.recommended_action;
}

/**
 * The shared transaction eligibility of a payload (top-level first, then roster_capacity). A payload without it is
 * NOT_REPORTED and never CLEAR (fail-closed on this page).
 */
export function eligibilityView(payload) {
  const raw = payload?.transaction_eligibility ?? payload?.roster_capacity?.transaction_eligibility ?? null;
  if (!raw || typeof raw.state !== "string") {
    return { state: "NOT_REPORTED", clear: false, label: "NOT REPORTED",
      headline: `Transaction eligibility was not reported by this API version. ${MODEL_SUPPORTED_HEADLINE}`, reasons: [], il_holdovers: [] };
  }
  const strip = transactionStatusStrip(raw);
  return {
    state: raw.state,
    // V2.2.1 (N1): CLEAR only when the top level AND every reported transaction type are CLEAR; absent types fail closed.
    clear: transactionClear(raw),
    types: strip.entries,
    weekly_adds: strip.weeklyAdds,
    owner_observed_rule: strip.ownerRule,
    label: typeof raw.label === "string" && raw.label ? raw.label : raw.state.replace(/_/g, " "),
    headline: typeof raw.headline === "string" && raw.headline ? raw.headline : MODEL_SUPPORTED_HEADLINE,
    reasons: (Array.isArray(raw.reasons) ? raw.reasons : []).filter((item) => typeof item === "string" && item),
    il_holdovers: Array.isArray(raw.il_holdovers) ? raw.il_holdovers : [],
    raw,
  };
}

/** The next check that would clear a non-CLEAR eligibility (shared by every hypothetical row). */
function eligibilityNextCheck(eligibility) {
  const names = (eligibility?.il_holdovers ?? []).map((row) => row?.player_name).filter(Boolean);
  if (names.length) {
    return `In Yahoo, check how ${names.join(" and ")} in the injury slot affects the transaction you want; then the owner refreshes the Yahoo roster import.`;
  }
  return "Confirm the transaction in Yahoo for this roster, then the owner refreshes the Yahoo roster import.";
}

/** The one compact banner for a non-CLEAR eligibility (null when CLEAR). Full reasons go into a <details>. */
export function eligibilityBanner(view) {
  if (!view || view.clear) return null;
  // Fix round 1 (Guardian 4/8): the ONE shared summary (BLOCKED first; unknown eligibility never "no longer listed";
  // the owner-observed explanation only as owner_rule).
  const summary = view.state === "NOT_REPORTED" || !view.raw ? view.headline : noticeSummary(view.raw);
  return { label: ELIGIBILITY_BANNER_LABEL, state: view.state, headline: view.headline, summary, reasons: view.reasons,
    next_check: eligibilityNextCheck(view), owner_rule: view.owner_observed_rule ?? null, types: view.types ?? [],
    weekly_adds: view.weekly_adds ?? null };
}

const ESTABLISHED_SCHEDULE = new Set(["COMPLETE", "QUALIFIED"]);

/**
 * RED 4: a listed game is the TEAM's game; when the player's schedule_state is not COMPLETE/QUALIFIED the player's
 * participation is not established, and that is said next to the label. A backend schedule_note is kept separately.
 */
export function scheduleExplanation(assignment) {
  const games = Array.isArray(assignment?.games) ? assignment.games : [];
  const state = typeof assignment?.schedule_state === "string" ? assignment.schedule_state : "UNKNOWN";
  const note = typeof assignment?.schedule_note === "string" && assignment.schedule_note ? assignment.schedule_note : null;
  const inline = games.length && !ESTABLISHED_SCHEDULE.has(state)
    ? `TEAM GAME LISTED — player participation NOT ESTABLISHED (schedule state ${state}); not counted as a usable start.`
    : null;
  if (!inline && !note) return null;
  return { inline, note, state };
}

const IL_STATE_TEXT = {
  CURRENTLY_IL_ELIGIBLE: "CURRENTLY IL ELIGIBLE — persisted Yahoo eligibility lists the slot",
  POSSIBLE_IL_HOLDOVER: "POSSIBLE IL HOLDOVER — persisted eligibility no longer lists the slot; not verified",
  IL_ELIGIBILITY_UNKNOWN: "IL ELIGIBILITY UNKNOWN — eligibility not in the roster import",
  ROSTER_DATA_CONFLICT: "ROSTER DATA CONFLICT — roster sources disagree",
};
// The backend never produces VERIFIED_IL_HOLDOVER (no roster history can prove it); if it ever arrives it is shown, and
// treated, exactly like a possible holdover (fail closed, no "verified" wording).
IL_STATE_TEXT.VERIFIED_IL_HOLDOVER = IL_STATE_TEXT.POSSIBLE_IL_HOLDOVER;
const HOLDOVER_STATES = new Set(["POSSIBLE_IL_HOLDOVER", "IL_ELIGIBILITY_UNKNOWN", "ROSTER_DATA_CONFLICT", "VERIFIED_IL_HOLDOVER"]);

export function ilStateText(state) {
  return IL_STATE_TEXT[state] ?? "IL STATE NOT REPORTED";
}

function lineupAssignment(lineup, id) {
  return [...(lineup?.recommended_starters ?? []), ...(lineup?.recommended_bench ?? [])].find((row) => normalizeId(row?.player_id) === id) ?? null;
}

function nextVerifiedGame(lineup, plan, id) {
  const today = lineupAssignment(lineup, id);
  const games = Array.isArray(today?.games) ? today.games : [];
  if (games.length) {
    const game = games[0];
    return `${formatFantasyDate(game.game_date ?? lineup?.fantasy_date)} · ${gameLabel(game)}${game.status_label ? ` · ${game.status_label}` : ""}`
      + (ESTABLISHED_SCHEDULE.has(today?.schedule_state) ? "" : " (team game; participation not established)");
  }
  for (const day of plan?.days ?? []) {
    const row = lineupAssignment(day, id);
    const listed = Array.isArray(row?.games) ? row.games : [];
    if (listed.length) return `${formatFantasyDate(day.fantasy_date)} · ${gameLabel(listed[0])}`;
  }
  return "No team game in the loaded data (unknown, not zero)";
}

/** One row per injury-slot occupant (capacity assignments, else the lineup's il_states), in backend order. */
export function ilHoldoverRows({ lineup = null, capacity = null, plan = null } = {}) {
  const eligibility = eligibilityView(capacity?.transaction_eligibility ? capacity : lineup);
  const lineupStates = new Map((Array.isArray(lineup?.il_states) ? lineup.il_states : []).map((row) => [normalizeId(row?.player_id), row]));
  const fromCapacity = (Array.isArray(capacity?.assignments) ? capacity.assignments : []).filter((row) => row?.slot_kind === "injury");
  const occupants = fromCapacity.length ? fromCapacity : [...lineupStates.values()];
  const holdoverIds = new Set(eligibility.il_holdovers.map((row) => normalizeId(row?.player_id)));
  const ownerAddOnly = (eligibility.types ?? []).some((row) => row.type === "ADD_ONLY" && row.owner);
  return occupants.map((row) => {
    const id = normalizeId(row.player_id);
    const assignment = lineupAssignment(lineup, id);
    const state = row.il_state ?? lineupStates.get(id)?.il_state ?? null;
    const slot = row.roster_slot ?? lineupStates.get(id)?.roster_slot ?? "IL";
    const name = row.player_name ?? assignment?.player_name ?? `player ${id}`;
    const yahoo = row.yahoo_status ?? assignment?.yahoo_status ?? null;
    const holdover = holdoverIds.has(id) || HOLDOVER_STATES.has(state);
    const injurySlots = Array.isArray(row.eligible_injury_slots) ? row.eligible_injury_slots : [];
    const positions = row.positions ?? (Array.isArray(assignment?.eligible_positions) ? assignment.eligible_positions.join(",") : null);
    return {
      player_id: id,
      player_name: name,
      slot,
      il_state: state,
      classification: ilStateText(state),
      status: `Yahoo status ${yahoo ?? "none"}${row.status_label && row.status_label !== yahoo ? ` (${row.status_label})` : ""}${row.injury_note ? ` · ${row.injury_note}` : ""}`,
      eligibility: `Positions ${positions ?? "unknown"}; injury slots ${injurySlots.length ? injurySlots.join(", ") : "none listed"}`,
      // Fix round 1 (Guardian 8): a short neutral status; the owner-observed explanation is only in the shared notice.
      transaction_status: holdover
        ? `${state === "IL_ELIGIBILITY_UNKNOWN" ? "IL ELIGIBILITY UNKNOWN" : state === "ROSTER_DATA_CONFLICT" ? "ROSTER DATA CONFLICT" : "POSSIBLE IL HOLDOVER"} — ${ownerAddOnly
          ? "ADD ONLY: see the IL notice; other moves: Yahoo check required" : "every move: Yahoo check required"}`
        : state === "CURRENTLY_IL_ELIGIBLE" ? "No transaction issue from this slot (IL-eligible)" : "Not verified",
      next_game: nextVerifiedGame(lineup, plan, id),
      lineup_impact: `In ${slot}: not an active roster spot, so no usable starts while there. Activating needs an open non-injury spot (see Scenario B).`,
      next_check: holdover
        ? `In Yahoo, check how ${name} in ${slot} affects the transaction you want; then the owner refreshes the Yahoo roster import.`
        : `Re-check ${name}'s Yahoo status before the next game; activation timing is not verified.`,
      holdover,
    };
  });
}

/**
 * Drop options for an activation scenario: never the activated player, never another injury-slot occupant and never
 * a PROTECTED player. V2.2.1: nothing is ever pre-selected (even when a drop is required); OPEN TO DROP players are
 * listed first, then the rest in roster order. The scenario does not run until the manager picks a drop.
 */
export function activationDropChoices({ roster = [], activateId = null, injuryIds = [], protections = {}, requiresDrop = null } = {}) {
  const excluded = new Set([normalizeId(activateId), ...(injuryIds ?? []).map(normalizeId)].filter((id) => id !== null));
  const seen = new Set();
  const options = [];
  for (const row of Array.isArray(roster) ? roster : []) {
    const id = normalizeId(row?.player_id);
    if (id === null || seen.has(id) || excluded.has(id)) continue;
    seen.add(id);
    const protection = protectionFor(protections, id);
    if (protection === "PROTECTED") continue;
    options.push({ player_id: id, player_name: row.player_name ?? `player ${id}`, protection });
  }
  const ordered = [...options.filter((option) => option.protection === "OPEN_TO_DROP"),
    ...options.filter((option) => option.protection !== "OPEN_TO_DROP")];
  return { options: ordered, defaultId: null, requiresDrop };
}

/**
 * V2.2.1: whether the activation scenario may run. A required drop must be picked explicitly; no drop is ever sent
 * when an open spot exists; an undetermined requirement never runs.
 */
export function activationScenarioReady({ activateId = null, drop = null, requiresDrop = null } = {}) {
  if (normalizeId(activateId) === null) return false;
  const picked = normalizeId(drop) !== null;
  if (requiresDrop === true) return picked;
  if (requiresDrop === false) return !picked;
  return false;
}

/** V2.2.1 (MINOR-7): a canonical, order-independent key for an activation batch (identical act:drop pairs collapse). */
export function activationRequestKey(list) {
  const pairs = new Set((Array.isArray(list) ? list : []).map((row) => `${normalizeId(row?.activate) ?? "-"}:${normalizeId(row?.drop) ?? "-"}`));
  return [...pairs].sort().join(",");
}

const ACTIVATION_ERRORS = {
  DROP_REQUIRED: { title: "DROP REQUIRED", hint: "Every non-injury roster spot is full; pick a drop for this activation." },
  DROP_NOT_ALLOWED: { title: "NO DROP NEEDED", hint: "An open regular roster spot exists; run the activation without a drop." },
  INVALID_DROP: { title: "INVALID DROP", hint: "Pick a different drop (on this roster, not in an injury slot, not the activated player)." },
  NOT_ON_ROSTER: { title: "NOT ON ROSTER", hint: "The activated player is not on the saved roster; the owner refreshes the Yahoo roster import." },
  NOT_IN_INJURY_SLOT: { title: "NOT IN AN INJURY SLOT", hint: "Only an injury-slot occupant can be activated." },
  CAPACITY_UNDETERMINED: { title: "ROSTER CAPACITY UNDETERMINED", hint: "The owner refreshes the Yahoo roster import, then retry." },
  VALIDATION_ERROR: { title: "ACTIVATION REQUEST REJECTED", hint: "The backend rejected this activation request." },
};

/** V2.2.1 (D-05): the typed error state for a per-pair activation failure (HTTP 200 batch with an inline error). */
export function activationErrorView(error) {
  const code = typeof error?.code === "string" && ACTIVATION_ERRORS[error.code] ? error.code : "VALIDATION_ERROR";
  const meta = ACTIVATION_ERRORS[code];
  const detail = typeof error?.detail === "string" && error.detail ? error.detail : "No detail reported.";
  return { code, title: `ACTIVATION ERROR — ${meta.title}`, detail, hint: meta.hint,
    status_code: typeof error?.status_code === "number" ? error.status_code : null, retryable: false };
}

/**
 * Guardian r1 MINOR-5: whether activating an injury-slot player needs a drop, from the SAME signal the backend
 * activation validation uses (`open_roster_spots`: <= 0 requires a drop, > 0 forbids one). Null when undetermined;
 * `requires_drop` (the waiver transaction shape) is never used for this.
 */
export function activationDropRequirement(capacity) {
  const open = capacity?.open_roster_spots;
  if (typeof open !== "number" || !Number.isFinite(open)) return null;
  return open <= 0;
}

/** The activation scenario in words: conditional vs confirmed starts, who loses a start per date, the gate, FP only when estimated. */
export function activationView(scenario, namesById = {}) {
  const totals = scenario?.totals ?? {};
  const conditional = typeof totals.conditional_starts === "number" ? totals.conditional_starts : null;
  const confirmed = typeof totals.confirmed_starts === "number" ? totals.confirmed_starts : null;
  const nameOf = (id) => namesById?.[id] ?? namesById?.[String(id)] ?? `player ${id}`;
  const gate = scenario?.permanent_drop_gate ?? null;
  const estimate = scenario?.historical_rate_estimate ?? null;
  const finite = (value) => typeof value === "number" && Number.isFinite(value);
  const split = estimate?.state === "AVAILABLE" && [estimate.baseline, estimate.confirmed_estimate, estimate.conditional_estimate,
    estimate.confirmed_delta, estimate.conditional_delta].every(finite);
  const estimated = split;
  const missing = estimated ? [] : (Array.isArray(estimate?.reasons) && estimate.reasons.length ? estimate.reasons
    : estimate?.state === "AVAILABLE" ? ["The estimate does not separate confirmed from conditional (GAME STATUS UNCERTAIN) value."]
    : [
      "The activation scenario returns no historical-rate FP estimate (no historical_rate_estimate in the response).",
      "Per-date FP/G for the activated player and for each benched starter is not part of the activation response.",
    ]);
  const uncertainValue = finite(estimate?.activated_conditional_value) ? estimate.activated_conditional_value : 0;
  const statusLabel = estimate?.status_label || null;
  const confirmedText = estimated
    ? `${signed(estimate.confirmed_delta, 1)} Yahoo FP (${estimate.confirmed_estimate.toFixed(1)} vs ${estimate.baseline.toFixed(1)} baseline${uncertainValue > 0 ? "; excludes the activated player's conditional starts" : ""})`
    : null;
  const conditionalText = estimated && statusLabel && uncertainValue > 0
    ? `${signed(estimate.conditional_delta, 1)} Yahoo FP (${estimate.conditional_estimate.toFixed(1)} vs ${estimate.baseline.toFixed(1)} baseline; includes ${uncertainValue.toFixed(1)} FP from starts that need him to play)`
    : null;
  return {
    timing: scenario?.activation_timing || ACTIVATION_TIMING_NOT_VERIFIED,
    status: scenario?.activate_yahoo_status ?? null,
    conditional,
    confirmed,
    startsText: `${conditional ?? "unknown"} conditional start(s) · ${confirmed ?? "unknown"} confirmed start(s)`,
    // Guardian r1 MINOR-6: the usable-start delta counts the activated player's uncertain-status (D/Q/unknown)
    // starts; say so whenever there are more conditional than confirmed starts.
    usable: totals.state === "COMPLETE" && typeof totals.usable_starts_delta === "number"
      ? `${signed(totals.usable_starts_delta, 0)} usable start(s) (${totals.baseline_usable_starts} → ${totals.scenario_usable_starts}${
        conditional !== null && conditional > (confirmed ?? 0) ? "; conditional: includes uncertain-status starts" : ""})`
      : `USABLE STARTS NOT VERIFIED${Array.isArray(totals.incomplete_dates) && totals.incomplete_dates.length ? ` (${totals.incomplete_dates.length} incomplete date(s))` : ""}`,
    reasons: Array.isArray(totals.reasons) ? totals.reasons : [],
    days: (Array.isArray(scenario?.days) ? scenario.days : []).map((day) => ({
      date: day.date,
      starts: `${day.baseline_usable_starts ?? "?"} → ${day.scenario_usable_starts ?? "?"}`,
      status: day.baseline_status === day.scenario_status ? day.scenario_status : `${day.baseline_status} → ${day.scenario_status}`,
      activated: day.activated_confirmed_start ? "CONFIRMED START" : day.activated_conditional_start ? "CONDITIONAL START" : "NO START",
      benched: (Array.isArray(day.benched_starters) ? day.benched_starters : []).map(nameOf),
      drop_started: Boolean(day.drop_started_baseline),
      fp: finite(day.baseline_value_total) && finite(day.scenario_value_total)
        ? `${day.baseline_value_total.toFixed(1)} → ${day.scenario_value_total.toFixed(1)}${finite(day.activated_value) && day.activated_value > 0 ? ` (activated player ${day.activated_value.toFixed(1)})` : ""}`
        : "Not estimable",
    })),
    gate_state: gate?.state ?? "NOT_EVALUATED",
    gate: `${gate?.state ?? "NOT_EVALUATED"}${gate?.detail ? ` — ${gate.detail}` : ""}`,
    points: estimated
      ? { available: true, label: "HISTORICAL-RATE SCENARIO ESTIMATE", text: confirmedText, confirmed: confirmedText,
        conditional: conditionalText, status_label: conditionalText ? statusLabel : null, missing: [] }
      : { available: false, label: null, text: "HISTORICAL-RATE SCENARIO ESTIMATE NOT AVAILABLE", confirmed: null, conditional: null,
        status_label: null, missing },
    uncertainty: Array.isArray(scenario?.uncertainty) ? scenario.uncertainty : [],
    limitations: Array.isArray(scenario?.limitations) ? scenario.limitations : [],
  };
}

/** Per-player per-date view from a backend lineup/plan day: slot, game, usable-start status and the reason (no frontend optimizer). */
export function playerDayView(day, playerId) {
  const id = normalizeId(playerId);
  if (!day) return { date: null, slot: "NOT LOADED", game: "Not loaded", start: "NOT LOADED", reason: "The backend plan for this date is not loaded." };
  const starter = (day.recommended_starters ?? []).find((row) => normalizeId(row?.player_id) === id);
  const row = starter ?? (day.recommended_bench ?? []).find((item) => normalizeId(item?.player_id) === id) ?? null;
  const date = day.fantasy_date ?? null;
  if (!row) return { date, slot: "NOT IN PLAN", game: "Unknown", start: "UNKNOWN", reason: "The player is not in the backend plan for this date." };
  if (day.optimization_status === "INCOMPLETE") {
    return { date, slot: "UNAVAILABLE", game: playerGamesText(row), start: "LINEUP RECOMMENDATION UNAVAILABLE", reason: "The backend plan for this date is INCOMPLETE." };
  }
  const explanation = scheduleExplanation(row);
  const games = row.known_scheduled_games;
  let start;
  let reason = null;
  if (starter && typeof games === "number" && games > 0) start = "USABLE START";
  else if (typeof games !== "number") { start = "START NOT VERIFIED"; reason = explanation?.inline ?? "Schedule unknown (not zero)."; }
  else if (games === 0) { start = "NO GAME"; reason = scheduleLabel(row).label; }
  else { start = "NOT STARTED"; reason = row.slot === "IL" ? "In an injury slot." : benchReason(row); }
  return { date, slot: row.slot ?? "?", game: playerGamesText(row), start, reason };
}

const EXCLUDED_YAHOO_CODES = new Set(["O", "OFS", "NA"]);

/** D-2: a bench row excluded by its saved Yahoo status (backend EXCLUDED classification or O/OFS/NA) names that status; no return date is inferred. */
function benchReason(row) {
  const code = String(row?.yahoo_status ?? "").trim().toUpperCase();
  if (row?.status_state === "EXCLUDED" || EXCLUDED_YAHOO_CODES.has(code)) {
    return code
      ? `Not started: saved Yahoo status ${code} excludes this player from lineup recommendations.`
      : "Not started: the saved Yahoo status classification excludes this player from lineup recommendations.";
  }
  return "Benched by the backend optimizer for a better valid assignment.";
}
