// V2.3 — Hybrid Dashboard presentation helpers for /matchup. Display only: every count, state, classification and
// estimate comes from the backend payloads already read by the page (lineup, plan, transactions, scenarios). Nothing
// here scores, ranks, re-orders or gates a move; the gates stay in matchupView.js / transactionEligibility.js.

import { ANALYSIS_WINDOWS, formatFantasyDate, formatTimestamp, gameLabel, normalizeId, normalizeSlot, pointsView, usableStartsView } from "./matchupView.js";

const signedCount = (value) => (value > 0 ? `+${value}` : value < 0 ? `−${Math.abs(value)}` : "0");

/** V2.3 §6: the page opens on NEXT 7 DAYS. */
export const DEFAULT_WINDOW = "next_7_days";
export const INITIAL_MOVE_CARDS = 3;
export const EXPANDED_MOVE_CARDS = 5;
export const LINEUP_UNAVAILABLE_TEXT = "Lineup recommendation unavailable. Some schedule or player information needs verification.";

const WINDOW_IDS = new Set(ANALYSIS_WINDOWS.map((item) => item.id));

/** Initial window: an optional ?window=<id> deep link (unknown ids ignored), else the NEXT 7 DAYS default. */
export function initialWindow(search) {
  let value = null;
  try {
    value = new URLSearchParams(typeof search === "string" ? search : "").get("window");
  } catch {
    value = null;
  }
  return value && WINDOW_IDS.has(value) ? value : DEFAULT_WINDOW;
}

/** How many compact move cards are shown (3 initially, 5 after "Show 5 moves"); never more than the backend list. */
export function visibleMoveCount(total, expanded) {
  const count = Number.isInteger(total) && total > 0 ? total : 0;
  return Math.min(count, expanded ? EXPANDED_MOVE_CARDS : INITIAL_MOVE_CARDS);
}

// --- Move status (text + tone; never colour only) -------------------------------------------------------------------
export const MOVE_STATUS = {
  SUPPORTED: { code: "SUPPORTED", label: "Supported", tone: "supported" },
  YAHOO_CHECK: { code: "YAHOO_CHECK", label: "Yahoo Check Required", tone: "yahoo" },
  // V2.3.3.4: Category U — the backend model supports the pair but the weekly lineup impact is not verified.
  MODEL_ONLY: { code: "MODEL_ONLY", label: "Model Supported — Lineup Impact Unverified", tone: "unverified" },
  WATCH: { code: "WATCH", label: "Watch", tone: "watch" },
  BLOCKED: { code: "BLOCKED", label: "Blocked", tone: "blocked" },
  UNAVAILABLE: { code: "UNAVAILABLE", label: "Unavailable", tone: "unavailable" },
};

/**
 * Status of one backend move card from its opportunity row (category from opportunityRows) and its card gate
 * (cardActionability). Supported only when the gate is actionable; a Yahoo-check row is never Supported.
 */
export function moveStatus({ row = null, gate = null, pending = false } = {}) {
  if (gate?.actionable && row?.category === "A") return MOVE_STATUS.SUPPORTED;
  if (!row) return MOVE_STATUS.UNAVAILABLE;
  if (row.category === "U") return MOVE_STATUS.MODEL_ONLY;
  if (row.category === "H") return MOVE_STATUS.YAHOO_CHECK;
  if (row.category === "C") return MOVE_STATUS.BLOCKED;
  if (row.category === "A") return MOVE_STATUS.BLOCKED;
  if (pending || /^LINEUP CHECK NOT VERIFIED/.test(row.status ?? "")) return MOVE_STATUS.UNAVAILABLE;
  return MOVE_STATUS.WATCH;
}

// V2.3.3.1 §14: the compact FP figure names its analysis window and the window's own dates (from the scenario
// response, never hard-coded); without a known window and valid dates it falls back to the old wording.
export const SCENARIO_ESTIMATE_LABEL = "HISTORICAL-RATE SCENARIO — NOT A VALIDATED PROJECTION";
const ESTIMATE_FALLBACK_LABEL = "historical-rate estimate, not a projection; analysis window not reported";
const RANGE_WINDOWS = { this_week: "REST OF WEEK", next_7_days: "NEXT 7 DAYS", next_14_days: "NEXT 14 DAYS" };
const SINGLE_WINDOWS = { today: "TODAY", tomorrow: "TOMORROW" };

function estimateWording(delta, scenario) {
  const fallback = { available: true, text: `${delta} Yahoo FP`, label: ESTIMATE_FALLBACK_LABEL };
  const window = scenario?.window;
  const start = scenario?.window_start;
  const end = scenario?.window_end;
  if (!RANGE_WINDOWS[window] && !SINGLE_WINDOWS[window]) return fallback;
  const startText = formatFantasyDate(start);
  const endText = formatFantasyDate(end);
  if (startText === "Unknown date" || endText === "Unknown date" || end < start) return fallback;
  if (SINGLE_WINDOWS[window]) {
    if (start !== end) {
      return { available: true, label: SCENARIO_ESTIMATE_LABEL,
        text: `ESTIMATED ${delta} YAHOO FP — ANALYSIS DATES INCONSISTENT (${SINGLE_WINDOWS[window]} reported ${startText} – ${endText}, Pacific)` };
    }
    return { available: true, label: SCENARIO_ESTIMATE_LABEL, text: `ESTIMATED ${delta} YAHOO FP ${SINGLE_WINDOWS[window]} (${startText}, Pacific)` };
  }
  return { available: true, label: SCENARIO_ESTIMATE_LABEL,
    text: `ESTIMATED ${delta} YAHOO FP OVER ${RANGE_WINDOWS[window]} (${startText} – ${endText}, Pacific)` };
}

const SUPPORTED_NEXT_STEP = "Confirm the player is still available and the timing in Yahoo, then make the move yourself in Yahoo.";
export const MODEL_ONLY_NEXT_STEP = "Conditional analysis only: confirm availability, timing and your current roster in Yahoo; the weekly lineup impact is not verified.";
export const FP_NOT_ESTIMABLE = "WEEKLY FP IMPACT NOT ESTIMABLE";

/**
 * V2.3.3.4: usable starts on the KNOWN dates of an incomplete scenario (never labelled verified); null when the totals
 * are complete, missing, or carry no numeric start counts.
 */
export function knownDatesView(scenario) {
  const totals = scenario?.totals;
  if (!totals || scenario?.error || totals.state === "COMPLETE") return null;
  const { usable_starts_delta: delta, baseline_usable_starts: baseline, scenario_usable_starts: after } = totals;
  if (![delta, baseline, after].every((value) => typeof value === "number" && Number.isFinite(value))) return null;
  const incomplete = (Array.isArray(totals.incomplete_dates) ? totals.incomplete_dates : []).filter((date) => typeof date === "string");
  const total = Array.isArray(scenario.days) ? scenario.days.length : null;
  const of = total ? ` on ${Math.max(total - incomplete.length, 0)} of ${total} dates` : "";
  const missing = incomplete.length ? incomplete.map(formatFantasyDate).join(", ") : "some dates";
  return { verified: false, partial: true, delta,
    text: `KNOWN DATES ONLY: ${signedCount(delta)} usable start(s) (${baseline} → ${after})${of} — ${missing} unverified` };
}

/** One compact card: names, status, the verified usable-start change, the historical-rate FP difference (only when provided). */
export function moveCardView({ move, row = null, scenario = null, gate = null, pending = false } = {}) {
  const status = moveStatus({ row, gate, pending });
  const starts = usableStartsView(scenario);
  const points = pointsView(scenario);
  const waiting = pending && !scenario;
  const startsDelta = scenario?.totals?.usable_starts_delta;
  let primary = waiting ? { verified: false, text: "Checking usable starts…" }
    : starts.verified ? { verified: true, text: `${starts.text}`, delta: typeof startsDelta === "number" ? startsDelta : null }
      : { verified: false, text: "Usable starts not verified" };
  const deltaMatch = points.available ? /^([+−]?[\d.]+) Yahoo FP/.exec(points.text) : null;
  const modelOnly = status.code === "MODEL_ONLY";
  const known = modelOnly && !waiting ? knownDatesView(scenario) : null;
  if (known) primary = known;
  const secondary = points.available && deltaMatch
    ? estimateWording(deltaMatch[1], scenario)
    // FIX1 F1: totals that are not COMPLETE always read WEEKLY FP IMPACT NOT ESTIMABLE (never a number), on every card.
    : { available: false, text: modelOnly || points.text === FP_NOT_ESTIMABLE ? FP_NOT_ESTIMABLE : "FP difference not estimable", label: null };
  const why = move?.comparison?.explanation?.primary_reason ?? row?.why ?? "No reason reported.";
  let nextStep;
  if (status.code === "SUPPORTED") nextStep = SUPPORTED_NEXT_STEP;
  else if (modelOnly) nextStep = MODEL_ONLY_NEXT_STEP;
  else if (status.code === "UNAVAILABLE") nextStep = row ? (row.unblock ?? "Wait for the lineup check for this pair.") : "Wait for the lineup check for this pair.";
  else if (row?.category === "A") nextStep = gate?.reason ?? row?.unblock ?? "Review the details.";
  else nextStep = row?.unblock ?? row?.next_check ?? gate?.reason ?? "Review the details.";
  return {
    add: move?.add_player?.player_name ?? row?.add_name ?? "unknown",
    drop: move?.drop_player?.player_name ?? row?.drop_name ?? "unknown",
    status,
    classification: row?.status ?? "Not in the opportunity table for this window",
    primary,
    secondary,
    why,
    nextStep,
    badge: status.code === "YAHOO_CHECK" ? "IL / Yahoo check" : null,
    actionable: status.code === "SUPPORTED",
  };
}

// --- Dashboard summary cards ------------------------------------------------------------------------------------------
const isNum = (value) => typeof value === "number" && Number.isFinite(value);

/** Lineup state for the selected window: daily windows use the daily lineup; multi-day windows the window's plan days. */
export function windowLineupState({ daily = false, lineup = null, planDays = null, dates = [] } = {}) {
  if (daily) {
    if (!lineup) return { state: "NOT_LOADED", available: false, unavailableDays: [], reasons: [] };
    if (lineup.optimization_status === "INCOMPLETE") {
      return { state: "UNAVAILABLE", available: false, unavailableDays: [lineup.fantasy_date].filter(Boolean),
        reasons: [`${lineup.fantasy_date ? formatFantasyDate(lineup.fantasy_date) : "Selected date"}: lineup INCOMPLETE — required schedule, status or identity evidence is unknown (or its games are already in progress or final).`,
          ...(Array.isArray(lineup.blockers) ? lineup.blockers.filter((item) => typeof item === "string" && item) : [])] };
    }
    return { state: lineup.optimization_status ?? "UNKNOWN", available: true, unavailableDays: [], reasons: [] };
  }
  if (!Array.isArray(planDays)) return { state: "NOT_LOADED", available: false, unavailableDays: [], reasons: [] };
  const byDate = new Map(planDays.map((day) => [day.fantasy_date, day]));
  const unavailableDays = [];
  const reasons = [];
  for (const date of dates ?? []) {
    const day = byDate.get(date);
    if (!day) { unavailableDays.push(date); reasons.push(`${formatFantasyDate(date)}: not in the loaded plan.`); continue; }
    if (day.optimization_status === "INCOMPLETE") {
      unavailableDays.push(date);
      reasons.push(`${formatFantasyDate(date)}: lineup INCOMPLETE — required schedule, status or identity evidence is unknown (or its games are already in progress or final).`);
    }
  }
  const total = (dates ?? []).length;
  if (!total) return { state: "NOT_LOADED", available: false, unavailableDays, reasons };
  if (unavailableDays.length === total) return { state: "UNAVAILABLE", available: false, unavailableDays, reasons };
  if (unavailableDays.length) return { state: "PARTIAL", available: true, unavailableDays, reasons };
  return { state: "AVAILABLE", available: true, unavailableDays, reasons };
}

/** LINEUP OPPORTUNITIES card: usable starts and open slots from the plan summary; unknown is never shown as zero. */
export function lineupOpportunityCard(summary, state) {
  if (!summary || !summary.days) return { value: "Not available", detail: "The lineup plan for this window is not loaded.", partial: true };
  if (state && state.state === "UNAVAILABLE") return { value: "Unavailable", detail: "No qualified lineup for this window — see the notice below.", partial: true };
  const partial = (summary.gaps?.length ?? 0) > 0 || (summary.missing_dates?.length ?? 0) > 0;
  // Fix Round 1 m1: the backend sum can include INCOMPLETE days; say so (labelling only, the value is unchanged).
  const incomplete = (summary.gaps ?? []).filter((gap) => /plan INCOMPLETE/.test(gap)).length;
  return {
    value: `${summary.usable_starts} usable start(s)${partial ? " known" : ""}${incomplete ? ` · includes ${incomplete} incomplete day(s)` : ""}`,
    detail: `Open slots: confirmed ${summary.confirmed_open} · unresolved ${summary.unresolved_open}${partial ? ` · partial evidence (${summary.gaps.length} gap(s))` : ""}`,
    partial,
  };
}

/** BENCH CONFLICTS card: players with a game who are not started in the window's plan days. */
export function benchConflictCard(summary, state = null) {
  if (!summary || !summary.days) return { value: "Not available", detail: "The lineup plan for this window is not loaded.", count: null };
  // An unavailable window has no qualified lineup, so "0 benched" would be an unknown shown as zero.
  if (state && state.state === "UNAVAILABLE") return { value: "Unavailable", detail: "No qualified lineup for this window, so bench conflicts are unknown.", count: null };
  // Fix Round 1 m6: the card counts unique players; the player-day total is named in the detail.
  const conflicts = Array.isArray(summary.bench_conflicts) ? summary.bench_conflicts : [];
  const partial = (summary.gaps?.length ?? 0) > 0;
  const names = [...new Set(conflicts.map((item) => item.player_name).filter(Boolean))];
  const count = names.length;
  return {
    value: `${count} player(s) known${partial ? " (partial evidence)" : ""}`,
    detail: count ? names.slice(0, 3).join(", ") + (names.length > 3 ? ` +${names.length - 3} more` : "") + ` (${conflicts.length} player-day(s))`
      : "No benched player with a known game in this window.",
    count,
  };
}

/** WEEKLY ACQUISITIONS card from the transactions acquisition_context (+ acquisitionView state). */
export const OWNER_ROSTER_CHANGED_ACQ_CAVEAT = "Owner reported roster changes; the saved weekly add count may be outdated.";
export function acquisitionCard(context, view, { ownerRosterChanged = false } = {}) {
  // Fix Round 1 m2: a short caveat when the window can cross into the next Yahoo week (acquisitionView.weekNote).
  const weekCaveat = typeof view?.weekNote === "string" && view.weekNote
    ? `May cross into the next Yahoo week — counts are for ${isNum(context?.yahoo_week) ? `Yahoo week ${context.yahoo_week}` : "the reported Yahoo week"} only.`
    : null;
  // V2.3.3.4: the owner's roster-changed flag makes the saved count possibly outdated (display only; the gate is unchanged).
  const caveat = [ownerRosterChanged ? OWNER_ROSTER_CHANGED_ACQ_CAVEAT : null, weekCaveat].filter(Boolean).join(" ") || null;
  if (!context) return { value: "Not verified", week: "Yahoo week not reported", source: "Not loaded", asOf: "Not loaded", state: "NOT_VERIFIED", caveat, stale: null };
  const used = isNum(context.weekly_adds_used) ? context.weekly_adds_used : null;
  const remaining = isNum(context.weekly_adds_remaining) ? context.weekly_adds_remaining : null;
  const limit = isNum(context.weekly_add_limit) ? context.weekly_add_limit : null;
  const verified = view?.state === "AVAILABLE" || view?.state === "STALE";
  const value = !verified || remaining === null ? "Not verified"
    : `${used === null ? "? used" : `${used}${limit === null ? "" : ` of ${limit}`} used`} · ${remaining} remaining`;
  return {
    // V2.3.1 (R231-18): stale saved counts are dated and say weekly adds are unverified (the gate itself is unchanged).
    // Live finding: the backend can itself mark the context "stale" (acquisitionView then reports NOT_VERIFIED); both are dated.
    stale: view?.state === "STALE" || context.state === "stale"
      ? `Weekly adds unverified — saved counts as of ${formatTimestamp(context.as_of)} are older than 24 hours.` : null,
    value: view?.state === "STALE" ? `STALE — ${value}` : value,
    week: isNum(context.yahoo_week) ? `Yahoo week ${context.yahoo_week}` : "Yahoo week not reported",
    source: typeof context.source === "string" && context.source ? context.source : "Source not reported",
    asOf: formatTimestamp(context.as_of),
    state: view?.state ?? "NOT_VERIFIED",
    caveat,
  };
}

const CONFIDENCE = {
  COMPLETE: "Complete",
  QUALIFIED: "Qualified",
  PARTIAL: "Partial",
  STALE: "Stale",
  UNAVAILABLE: "Unavailable",
};

/** DATA CONFIDENCE card: schedule completeness, window lineup state, unknown schedules and acquisition freshness. */
/**
 * Fix Round 1 M2: backend schedule_coverage for the in-window days — the daily /lineup response for TODAY/TOMORROW,
 * else the plan days inside the window. Missing days are left to windowLineupState ("not in the loaded plan").
 */
/**
 * Fix Round 2 (guardian MINOR-2): the schedule completeness that describes the selected window. Daily windows read the
 * /lineup response; multi-day windows read the /lineup/plan response and never fall back to the daily read. Null when the
 * relevant read is not loaded (DATA CONFIDENCE then reports "Schedule completeness not reported.").
 */
export function windowCompleteness({ daily = false, lineup = null, plan = null } = {}) {
  const source = daily ? lineup : plan;
  return source?.schedule_completeness ?? null;
}

export function windowCoverage({ daily = false, lineup = null, planDays = null, dates = [] } = {}) {
  if (daily) return lineup ? [{ date: lineup.fantasy_date ?? null, coverage: lineup.schedule_coverage ?? null }] : [];
  if (!Array.isArray(planDays)) return [];
  const byDate = new Map(planDays.map((day) => [day.fantasy_date, day]));
  return (dates ?? []).filter((date) => byDate.has(date)).map((date) => ({ date, coverage: byDate.get(date).schedule_coverage ?? null }));
}

export function dataConfidence({ lineupState = null, completeness = undefined, summary = null, acquisitionState = null, qualified = false,
  coverage = null, ownerRosterChanged = false } = {}) {
  const reasons = [];
  // V2.3.3.4: the owner reported Yahoo roster changes since the saved import (browser-local flag).
  if (ownerRosterChanged) reasons.push("Owner reported Yahoo roster changes since the saved import.");
  if (completeness === undefined || completeness === null) reasons.push("Schedule completeness not reported.");
  else if (completeness.state !== "COMPLETE") reasons.push(`Schedule completeness ${completeness.state}.`);
  for (const reason of lineupState?.reasons ?? []) reasons.push(reason);
  // Plan INCOMPLETE / missing-day gaps are already in the lineup-state reasons; unknown-schedule gaps are added here.
  for (const gap of summary?.gaps ?? []) if (!/plan INCOMPLETE|not in the plan/.test(gap)) reasons.push(gap);
  if (acquisitionState === "STALE") reasons.push("Weekly acquisition counts are older than 24 hours.");
  else if (!acquisitionState) reasons.push("Weekly acquisition counts are not loaded.");
  else if (acquisitionState !== "AVAILABLE") reasons.push("Weekly acquisition counts are not verified.");
  const days = Array.isArray(coverage) ? coverage : [];
  let staleCoverage = false;
  let unavailableCoverage = 0;
  for (const day of days) {
    const when = day?.date ? formatFantasyDate(day.date) : "Selected date";
    const state = typeof day?.coverage === "string" && day.coverage ? day.coverage : null;
    if (state === "COMPLETE") continue;
    if (state === "STALE") { staleCoverage = true; reasons.push(`${when}: schedule coverage STALE — the schedule import is older than the backend freshness limit.`); }
    else if (state === "UNAVAILABLE") { unavailableCoverage += 1; reasons.push(`${when}: schedule coverage UNAVAILABLE — no usable schedule evidence.`); }
    else reasons.push(`${when}: schedule coverage ${state ?? "not reported"}.`);
  }
  let level;
  if (!lineupState || lineupState.state === "NOT_LOADED") level = "UNAVAILABLE";
  else if (lineupState.state === "UNAVAILABLE") level = "UNAVAILABLE";
  else if (days.length && unavailableCoverage === days.length) level = "UNAVAILABLE";
  else if (acquisitionState === "STALE" || staleCoverage || ownerRosterChanged) level = "STALE";
  else if (reasons.length) level = "PARTIAL";
  else if (qualified) level = "QUALIFIED";
  else level = "COMPLETE";
  return { level, label: CONFIDENCE[level], reasons };
}

// --- Roster table presentation ----------------------------------------------------------------------------------------
const PT_TIME = new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", hour: "numeric", minute: "2-digit" });

/** A game's tip-off in Pacific time from the backend tip_off_utc (null when not reported; never parsed from a label). */
export function tipOffPacific(game) {
  const value = game?.tip_off_utc;
  if (typeof value !== "string" || !value) return null;
  const time = new Date(value);
  if (Number.isNaN(time.getTime())) return null;
  return `${PT_TIME.format(time).replace(/\s+/g, " ")} PT`;
}

/**
 * GAME column for the selected date: opponent plus the Pacific tip-off from tip_off_utc. A final / in-progress status
 * label is kept as is; an ET source label without tip_off_utc is shown as the source label, never relabelled as PT.
 * Returns null when no game is listed (the caller keeps the schedule wording: verified zero vs unknown).
 */
export function rosterGameText(assignment) {
  const games = Array.isArray(assignment?.games) ? assignment.games : null;
  if (!games || !games.length) return null;
  return games.map((game) => {
    const label = typeof game.status_label === "string" && game.status_label.trim() ? game.status_label.trim() : null;
    const tip = tipOffPacific(game);
    const when = label && !/\bET$/.test(label) ? label : tip ?? (label ? `${label} (source label)` : "tip-off not reported");
    return `${gameLabel(game)} · ${when}`;
  }).join("; ");
}

/**
 * LINEUP column: the backend's conditional start / bench / IL assignment for the selected date (never shown when the
 * recommendation is unavailable), with the saved Yahoo slot kept separate in the detail text.
 */
export function lineupCellText({ available, recommendedSlot, savedSlot }) {
  if (!available) return { text: "UNAVAILABLE", detail: null };
  if (!recommendedSlot) return { text: "Not in plan", detail: null };
  const text = recommendedSlot === "BN" ? "BENCH" : /^IL/.test(recommendedSlot) ? "IL" : `START ${recommendedSlot}`;
  if (savedSlot && normalizeSlot(savedSlot) === normalizeSlot(recommendedSlot)) return { text, detail: "same as saved Yahoo slot" };
  if (savedSlot) return { text, detail: `conditional; saved ${savedSlot}` };
  return { text, detail: "conditional" };
}

// --- Fix Round 1 M1/m5: next game wording ----------------------------------------------------------------------------
const ESTABLISHED = new Set(["COMPLETE", "QUALIFIED"]);
const dayAssignment = (day, id) => [...(day?.recommended_starters ?? []), ...(day?.recommended_bench ?? [])]
  .find((row) => normalizeId(row?.player_id) === id) ?? null;

/**
 * Next game for a roster or IL row. "Next verified game" only when that player's day row has schedule_state
 * COMPLETE/QUALIFIED and known_scheduled_games > 0; any other listed game is the TEAM's game (participation not
 * established). Without a loaded plan the label is neutral ("Next game listed"). Times are Pacific from tip_off_utc.
 */
/** Fix Round 1b: Yahoo statuses that rule out calling a listed game "verified" (no shared frontend classification exists; explicit Director list). */
const UNAVAILABLE_YAHOO_STATUSES = new Set(["O", "INJ", "OUT", "SUSP", "NA"]);
function unavailableYahooStatus(status) {
  const normalized = typeof status === "string" ? status.trim().toUpperCase() : "";
  return UNAVAILABLE_YAHOO_STATUSES.has(normalized) ? normalized : null;
}

export function nextGameView({ lineup = null, plan = null, playerId = null } = {}) {
  const id = normalizeId(playerId);
  const hasPlan = Array.isArray(plan?.days);
  const start = typeof lineup?.fantasy_date === "string" ? lineup.fantasy_date : null;
  const candidates = [];
  if (lineup) candidates.push(lineup);
  if (hasPlan) {
    for (const day of [...plan.days].sort((a, b) => String(a?.fantasy_date).localeCompare(String(b?.fantasy_date)))) {
      if (start && String(day?.fantasy_date) < start) continue;
      if (start && day?.fantasy_date === start) continue;
      candidates.push(day);
    }
  }
  for (const day of candidates) {
    const row = dayAssignment(day, id);
    const games = Array.isArray(row?.games) ? row.games : [];
    const known = typeof row?.known_scheduled_games === "number" ? row.known_scheduled_games : null;
    if (!games.length) continue;
    const unavailableStatus = unavailableYahooStatus(row?.yahoo_status);
    const game = games[0];
    const tip = tipOffPacific(game);
    const label0 = typeof game.status_label === "string" && game.status_label.trim() ? game.status_label.trim() : null;
    const when = label0 && !/\bET$/.test(label0) ? label0 : tip ?? (label0 ? `${label0} (source label)` : "tip-off not reported");
    const text = `${formatFantasyDate(game.game_date ?? day.fantasy_date)} · ${gameLabel(game)} · ${when}`;
    const verified = hasPlan && !unavailableStatus && ESTABLISHED.has(row?.schedule_state) && known !== null && known > 0;
    const label = verified ? "Next verified game"
      : unavailableStatus ? `${hasPlan ? "Next team game listed" : "Next game listed"} (status ${unavailableStatus}; participation not established)`
      : hasPlan ? "Next team game listed (participation not established)" : "Next game listed";
    return { verified, label, text };
  }
  return { verified: false, label: hasPlan ? "Next team game listed (participation not established)" : "Next game listed",
    text: "No game listed in the loaded data (unknown, not zero)" };
}

/** Fix Round 1 m5: GAME text (Pacific tip-off) for one date from that date's own lineup/plan row; null when not listed. */
export function dayGameText({ lineup = null, plan = null, playerId = null, date = null } = {}) {
  const id = normalizeId(playerId);
  if (!id || !date) return null;
  const day = lineup?.fantasy_date === date ? lineup : (Array.isArray(plan?.days) ? plan.days.find((item) => item?.fantasy_date === date) : null);
  return day ? rosterGameText(dayAssignment(day, id)) : null;
}
