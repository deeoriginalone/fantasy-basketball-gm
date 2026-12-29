// V2.3.1 — Roster Visibility and Lineup Reliability: pure presentation helpers for the /matchup page.
// The saved Yahoo roster (GET /api/v1/rosters) is shown independently of the lineup optimizer; every lineup / plan /
// waiver failure is explained once with its own reason. No scoring, ranking, eligibility or gate logic lives here — the
// helpers only read existing backend fields; unknown values stay null (never zero).
import { formatTimestamp, normalizeId, protectionFor } from "./matchupView.js";

const INJURY_SLOT = /^IL\+?$/;
const text = (value) => (typeof value === "string" && value.trim() ? value.trim() : null);

// --- Saved roster state ---------------------------------------------------------------------------------------------
/**
 * State of the saved Yahoo roster for the configured team: LOADING (also before the read starts — never a premature
 * NOT IMPORTED), READ_FAILED (targeted retry), NOT_IMPORTED (never shown as empty), EMPTY (an import with no players),
 * then the backend freshness verdict only: STALE (/rosters roster_data_status "stale", or the backend roster verdict from
 * the waiver context data_quality.roster / the lineup 409 roster_state), AVAILABLE (backend verdict "available"),
 * CHECKING while that verdict is still loading, UNVERIFIED when it cannot arrive. The /rosters "available" status is an
 * import-order status, not a freshness verdict. No client-side freshness policy. Always a dated snapshot, never live.
 * `freshness` is the one phrase the data-quality panel shows, so both places read the same state.
 */
export function savedRosterState({ loading = false, failure = null, team = null, found = null, quality = null, qualityPending = true, ownerFlag = null } = {}) {
  if (failure) {
    const status = typeof failure.status === "number" && failure.status ? `HTTP ${failure.status}` : failure.code ?? "request failed";
    return { code: "READ_FAILED", label: "SAVED ROSTER READ FAILED", retry: true, freshness: "saved roster read failed",
      text: `The saved Yahoo roster could not be read (${status}). Retry the saved roster read; lineup and waiver reads are separate.` };
  }
  // QA F6: before the read has completed (loading, or not yet started: found unknown), the roster is LOADING.
  if (!team && (loading || found === null)) {
    return { code: "LOADING", label: "LOADING SAVED ROSTER", retry: false, freshness: "loading", text: "Loading the saved Yahoo roster…" };
  }
  if (found === false || !team || team.roster_data_status === "not_imported") {
    return { code: "NOT_IMPORTED", label: "ROSTER NOT IMPORTED", retry: false, freshness: "not imported",
      text: "No saved Yahoo roster import exists for the configured team. This is not an empty roster — the owner must import the Yahoo roster." };
  }
  const asOf = formatTimestamp(team.roster_as_of);
  const players = Array.isArray(team.players) ? team.players : [];
  if (!players.length) {
    return { code: "EMPTY", label: "EMPTY SAVED ROSTER", retry: false, freshness: `imported with no players (as of ${asOf})`,
      text: `The saved Yahoo roster import as of ${asOf} has no players.` };
  }
  // V2.3.3.4: the owner reported Yahoo roster changes since this import (browser-local flag; precedes the backend verdict).
  if (ownerFlag) {
    return { code: "OWNER_REPORTED_STALE", label: "STALE ROSTER — CHANGED IN YAHOO SINCE THIS IMPORT", retry: false,
      freshness: `stale — owner reported Yahoo roster changes (saved import as of ${asOf})`,
      text: `Saved Yahoo roster import as of ${asOf} — you reported roster changes in Yahoo since this import (flagged ${formatTimestamp(ownerFlag.flagged_at)}). Lineup, IL and move output is based on the saved import and is NOT ACTIONABLE until reconciled.` };
  }
  const verdict = text(quality?.state);
  if (team.roster_data_status === "stale" || verdict === "stale") {
    return { code: "STALE", label: "STALE SAVED ROSTER", retry: false, freshness: `stale — backend verdict (saved import as of ${asOf})`,
      text: `Saved Yahoo roster import as of ${asOf} — STALE (older than the backend freshness policy). A dated snapshot, not live Yahoo data.` };
  }
  if (verdict === "available") {
    return { code: "AVAILABLE", label: "SAVED YAHOO ROSTER", retry: false, freshness: `available — backend verdict (saved import as of ${asOf})`,
      text: `Saved Yahoo roster import as of ${asOf} (snapshot; not live Yahoo data).` };
  }
  if (!verdict && qualityPending) {
    return { code: "CHECKING", label: "SAVED ROSTER — freshness being checked", retry: false,
      freshness: `freshness being checked (saved import as of ${asOf})`,
      text: `Saved Yahoo roster import as of ${asOf}. A dated snapshot, not live Yahoo data.` };
  }
  return { code: "UNVERIFIED", label: "SAVED ROSTER — freshness not verified", retry: false,
    freshness: `freshness not verified (saved import as of ${asOf})`,
    text: `Saved Yahoo roster import as of ${asOf}. The backend did not report a roster freshness verdict${verdict ? ` (state ${verdict})` : ""}, so it is not labelled current. A dated snapshot, not live Yahoo data.` };
}

/** The roster table note: describes the LINEUP column as a conditional assignment only when a lineup actually loaded. */
export const ROSTER_CHANGED_NOTE = "You reported Yahoo roster changes since the saved import: lineup and IL output here is based on the saved import and NOT ACTIONABLE until reconciled.";
export function rosterNoteText({ lineupLoaded = false, lineupLoading = false, savedSource = "saved Yahoo slot", dateLabel = "the selected date", rosterChanged = false } = {}) {
  const lineup = lineupLoaded
    ? `LINEUP is the backend's conditional assignment for ${dateLabel} — not executed and not saved in Yahoo.`
    : lineupLoading ? "LINEUP is loading; no lineup assignment is shown yet."
      : "LINEUP shows LINEUP UNAVAILABLE because the lineup analysis did not load; no lineup assignment is shown.";
  return `${rosterChanged ? `${ROSTER_CHANGED_NOTE} ` : ""}YAHOO SLOT is the ${savedSource}. ${lineup} A team game is not a verified player game unless the player's schedule state is COMPLETE or QUALIFIED. Select a row for details. Protection is a private browser preference for this team.`;
}

// --- Saved roster rows ----------------------------------------------------------------------------------------------
const LINEUP_TEXT = { FAILED: "LINEUP UNAVAILABLE", UNAVAILABLE: "LINEUP UNAVAILABLE", LOADING: "Loading…", LOADED: "Not in the lineup read" };

function currentSeasonForm(boardRoster, id) {
  const entry = (Array.isArray(boardRoster) ? boardRoster : []).find((row) => normalizeId(row?.player_id) === id);
  if (!entry) return { value: null, state: "Not available in the loaded reads" };
  const windows = Array.isArray(entry?.form?.windows) ? entry.form.windows : [];
  const season = windows.find((row) => row?.key === "CURRENT_SEASON");
  if (season && typeof season.fantasy_ppg === "number" && Number.isFinite(season.fantasy_ppg)) return { value: season.fantasy_ppg, state: null };
  return { value: null, state: text(season?.reason_label) ?? "Not available in the loaded reads" };
}

function dropCandidateText(transactions, id) {
  const pairs = [...(transactions?.top_supported_transactions ?? []), ...(transactions?.watch_transactions ?? [])];
  const count = pairs.filter((move) => normalizeId(move?.drop_player?.player_id) === id).length;
  return count ? `Drop candidate in ${count} backend move(s)` : "Not evaluated here — see Waiver Center";
}

/**
 * RosterRow-shaped rows from the saved Yahoo roster for players not already in the lineup rows. The lineup columns say
 * why they are empty; FP/G is the waiver board's current-season historical rate only when it is a number.
 */
export function savedRosterRows({ players = [], excludeIds = [], protections = {}, boardRoster = null, transactions = null, lineupStatus = "FAILED" } = {}) {
  const excluded = new Set((excludeIds ?? []).map(normalizeId));
  const lineupText = LINEUP_TEXT[lineupStatus] ?? LINEUP_TEXT.FAILED;
  const missing = lineupStatus === "LOADED" ? "Not in the lineup read" : lineupStatus === "LOADING" ? "Lineup analysis loading" : "Lineup analysis unavailable";
  const seen = new Set();
  const out = [];
  for (const player of Array.isArray(players) ? players : []) {
    const id = normalizeId(player?.id ?? player?.player_id);
    if (id === null || excluded.has(id) || seen.has(id)) continue;
    seen.add(id);
    const slot = text(player.roster_position);
    const form = currentSeasonForm(boardRoster, id);
    const status = text(player.status);
    out.push({
      player_id: id,
      player_name: text(player.player_name) ?? `player ${id}`,
      positions: text(player.position)?.split(",").map((value) => value.trim()).filter(Boolean).join(", ") || "Unknown",
      saved_slot: slot,
      recommended_slot: null,
      change: "UNKNOWN",
      historical_fp_g: form.value,
      historical_fp_g_state: form.state,
      blended_fp_g: null,
      blended_label: null,
      window_games: null,
      unknown_days: null,
      usable_starts: null,
      next_game: `Not available — ${missing.toLowerCase()}`,
      drop_candidate: dropCandidateText(transactions, id),
      protection: protectionFor(protections, id),
      action_code: "LINEUP_UNAVAILABLE",
      action: lineupText,
      status: status ? `Yahoo status ${status}` : "No Yahoo designation in the saved roster",
      schedule: "Not loaded",
      explanation: [],
      recommended_text: lineupText,
      // Live finding (D-02 rule): compact cell; the reason is stated once in the roster notice and in schedule_note.
      game_today: "Not available",
      schedule_state: "UNKNOWN",
      schedule_explanation: null,
      schedule_note: `${missing}; no schedule evidence is shown for this player.`,
      il_status: slot && INJURY_SLOT.test(slot) ? "In an injury slot (IL state not reported)" : "—",
      team: text(player.team),
      days: [],
      saved_only: true,
    });
  }
  return out;
}

// --- Lineup / plan failure explanation -------------------------------------------------------------------------------
/** DQ NIT-1: the backend's freshness_policy ("24 hours" -> "the 24-hour freshness policy"); no number when absent. */
function policyPhrase(policy) {
  const value = text(policy);
  if (!value) return "the backend freshness policy";
  const hours = /^(\d+)\s+hours?$/i.exec(value);
  return hours ? `the ${hours[1]}-hour freshness policy` : `the backend freshness policy (${value})`;
}

/** Sanitized, length-bounded backend message for display (control characters removed, whitespace collapsed). */
function backendMessageText(value) {
  if (typeof value !== "string") return "";
  // eslint-disable-next-line no-control-regex
  const text = value.replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/\s+/g, " ").trim().replace(/[.\s]+$/, "");
  return text.length > 200 ? `${text.slice(0, 199)}…` : text;
}

/** The specific reason a lineup analysis read failed (structured 409 detail when present; string detail compatible). */
export function analysisFailureReason(failure) {
  if (!failure) return null;
  const details = failure.details ?? {};
  if (failure.code === "SLOT_SETTINGS_STALE") {
    const imported = details.settings_imported_at ? ` (imported ${formatTimestamp(details.settings_imported_at)})` : "";
    return `the saved Yahoo starting-slot settings are older than ${policyPhrase(details.freshness_policy)}${imported}`;
  }
  if (failure.code === "SLOT_SETTINGS_MISSING") return "there are no saved Yahoo league settings (starting-slot configuration) for this league";
  if (failure.code === "SLOT_SETTINGS_INVALID") return "the saved starting-slot settings could not be validated";
  // V2.3.1 FR2: an uncoded 409 (e.g. a persisted league contract mismatch) is not a slot-settings problem.
  if (failure.status === 409) {
    const message = backendMessageText(failure.message);
    return message ? `lineup analysis was blocked by the backend: ${message}` : "lineup analysis was blocked by the backend (HTTP 409)";
  }
  if (failure.code === "TIMEOUT") return "the lineup analysis request timed out in the browser";
  if (failure.code === "NETWORK_ERROR") return "the API could not be reached";
  return `the lineup analysis read failed (HTTP ${failure.status ?? "unknown"})`;
}

/** One SAVED ROSTER AVAILABLE notice (or LINEUP ANALYSIS UNAVAILABLE when no roster is shown). Never a success state. */
export function lineupFailureView(failure, { rosterVisible = false } = {}) {
  if (!failure) return null;
  const reason = analysisFailureReason(failure);
  return {
    title: rosterVisible ? "SAVED ROSTER AVAILABLE" : "LINEUP ANALYSIS UNAVAILABLE",
    text: rosterVisible ? `Your saved Yahoo roster is displayed below. Lineup recommendations are unavailable because ${reason}.`
      : `Lineup recommendations are unavailable because ${reason}.`,
    nextStep: nextStepFor(failure),
    success: false,
  };
}

/** DQ MINOR-3: MISSING settings are imported; STALE settings are refreshed; anything else is retried. */
function nextStepFor(failure) {
  if (failure?.code === "SLOT_SETTINGS_MISSING") return "The owner imports the Yahoo league settings, then use RETRY LINEUP ANALYSIS.";
  if (failure?.code === "SLOT_SETTINGS_STALE") return "The owner refreshes the Yahoo league settings import, then use RETRY LINEUP ANALYSIS.";
  return "Use RETRY LINEUP ANALYSIS; if it keeps failing, see VIEW TECHNICAL DETAILS.";
}

/**
 * QA F1: one notice that names exactly which analysis read failed — the daily lineup (selected date), the weekly plan
 * (window totals), or both — so a shown lineup is never described as unavailable. Null when neither failed.
 */
export function analysisNoticeView({ lineupFailure = null, planFailure = null, rosterVisible = false } = {}) {
  if (!lineupFailure && !planFailure) return null;
  if (lineupFailure && planFailure) {
    return { ...lineupFailureView(lineupFailure, { rosterVisible }),
      scope: "Daily lineup could not be loaded. The weekly plan could not be loaded either, so window totals are unavailable." };
  }
  if (lineupFailure) {
    const reason = analysisFailureReason(lineupFailure);
    return {
      title: rosterVisible ? "SAVED ROSTER AVAILABLE" : "DAILY LINEUP UNAVAILABLE",
      scope: "Daily lineup could not be loaded. Weekly plan shown — window totals come from the weekly plan.",
      text: rosterVisible ? `Your saved Yahoo roster is displayed below. The daily lineup for the selected date is unavailable because ${reason}.`
        : `The daily lineup for the selected date is unavailable because ${reason}.`,
      nextStep: nextStepFor(lineupFailure),
      success: false,
    };
  }
  const reason = analysisFailureReason(planFailure);
  return {
    title: "WEEKLY PLAN UNAVAILABLE",
    scope: "Weekly plan unavailable; daily lineup shown. The table below uses the daily lineup for the selected date.",
    text: `Window totals across the selected dates are unavailable because ${reason}.`,
    nextStep: nextStepFor(planFailure),
    success: false,
  };
}

/** The window lineup state when the read that describes the window failed: UNAVAILABLE with the specific reason. */
export function analysisFailureState(state, failure) {
  if (!failure) return state;
  return { state: "UNAVAILABLE", available: false, unavailableDays: state?.unavailableDays ?? [],
    reasons: [`Lineup analysis failed: ${analysisFailureReason(failure)}.`] };
}

const DETAIL_FIELDS = [
  ["field", "Field"],
  ["settings_state", "Settings state"],
  ["settings_imported_at", "Settings imported at", true],
  ["roster_state", "Roster state"],
  ["roster_as_of", "Roster import as of", true],
  ["freshness_policy", "Freshness policy"],
];
const SOURCE_FIELDS = [
  ["rosterAsOf", "Saved roster import"],
  ["settingsAsOf", "League settings import"],
  ["scheduleAsOf", "Schedule import"],
  ["acquisitionAsOf", "Weekly acquisition counts"],
];

/** VIEW TECHNICAL DETAILS rows: whitelisted failure fields and source timestamps only (no tokens, no raw payloads). */
export function technicalDetails(entries = [], sources = {}) {
  const rows = [];
  for (const { label, error } of entries ?? []) {
    if (!error) continue;
    const details = error.details ?? {};
    rows.push({ label: `${label} · HTTP status`, value: typeof error.status === "number" && error.status ? String(error.status) : "not reported" });
    rows.push({ label: `${label} · Error code`, value: text(error.code) ?? "not reported" });
    rows.push({ label: `${label} · Request ID`, value: text(error.requestId) ?? "not reported" });
    for (const [key, name, isTime] of DETAIL_FIELDS) {
      const value = details[key];
      if (value === null || value === undefined || value === "") continue;
      rows.push({ label: `${label} · ${name}`, value: isTime ? formatTimestamp(value) : String(value) });
    }
    rows.push({ label: `${label} · Backend blocker`, value: text(error.message) ?? "not reported" });
  }
  for (const [key, name] of SOURCE_FIELDS) {
    if (sources?.[key]) rows.push({ label: `Source · ${name}`, value: formatTimestamp(sources[key]) });
  }
  return rows;
}

// --- IL rows with the saved roster -----------------------------------------------------------------------------------
/** Keeps every saved-roster injury-slot occupant visible; capacity-classified rows (backend il_state) win. */
export function ilRowsWithSavedRoster({ rows = [], players = [] } = {}) {
  const out = [...(rows ?? [])];
  const known = new Set(out.map((row) => normalizeId(row?.player_id)));
  for (const player of Array.isArray(players) ? players : []) {
    const id = normalizeId(player?.id ?? player?.player_id);
    const slot = text(player?.roster_position);
    if (id === null || known.has(id) || !slot || !INJURY_SLOT.test(slot)) continue;
    known.add(id);
    const name = text(player.player_name) ?? `player ${id}`;
    const status = text(player.status);
    out.push({
      player_id: id,
      player_name: name,
      slot,
      il_state: null,
      classification: "IL classification not loaded — roster capacity unavailable",
      status: `Yahoo status ${status ?? "none"} (saved roster)`,
      eligibility: `Positions ${text(player.position) ?? "unknown"}; injury slots not loaded`,
      transaction_status: "Not verified — roster capacity not loaded",
      next_game: "Not available — lineup analysis not loaded",
      lineup_impact: `In ${slot}: not an active roster spot, so no usable starts while there.`,
      next_check: `Re-check ${name}'s Yahoo status before the next game; activation timing is not verified.`,
      holdover: false,
      saved_only: true,
    });
  }
  return out;
}

// --- Potential moves -------------------------------------------------------------------------------------------------
export const POTENTIAL_MOVES_HEADING = "POTENTIAL MOVES — YAHOO CHECK REQUIRED";
export const CANNOT_EVALUATE_TEXT = "Potential moves cannot be evaluated from the saved evidence.";

/**
 * Model-supported pairs that Yahoo eligibility does not clear stay visible under POTENTIAL MOVES (non-actionable). When
 * the loaded transaction read evaluated no pair, say so and list the backend's missing evidence instead.
 */
export function potentialMovesView({ transactions = null, moves = [], rows = [], eligibility = null } = {}) {
  const hasMoves = Array.isArray(moves) && moves.length > 0;
  const heading = hasMoves && !eligibility?.clear ? POTENTIAL_MOVES_HEADING : null;
  const evaluated = transactions?.evaluated_pair_count;
  const pairRows = (rows ?? []).some((row) => row?.category === "A" || row?.category === "U" || row?.category === "H");
  const cannotEvaluate = Boolean(transactions) && !(typeof evaluated === "number" && evaluated > 0) && !hasMoves && !pairRows;
  const missing = [];
  if (cannotEvaluate) {
    for (const reason of transactions?.transaction_eligibility?.reasons ?? []) if (text(reason)) missing.push(text(reason));
    for (const reason of transactions?.decision_reasons ?? []) if (text(reason)) missing.push(text(reason));
    for (const [key, entry] of Object.entries(transactions?.data_quality ?? {})) {
      const state = text(entry?.state);
      if (!state || state === "available") continue;
      missing.push(`${text(entry?.source) ?? key}: ${state}${entry?.as_of ? ` (as of ${formatTimestamp(entry.as_of)})` : ""}`);
    }
  }
  return { heading, cannotEvaluate, text: cannotEvaluate ? CANNOT_EVALUATE_TEXT : null, missing: [...new Set(missing)].slice(0, 8) };
}

export const YAHOO_CONFIRMATION_TEXT = "YAHOO CONFIRMATION REQUIRED — player availability, waiver/free-agent state, transaction timing and your current Yahoo roster";
/**
 * Distinct evidence labels for a move card: MODEL SUPPORTED, LINEUP IMPACT VERIFIED / UNVERIFIED, WEEKLY FP IMPACT,
 * YAHOO confirmation, BLOCKER. Labels only — no gate. A Category U card (MODEL_ONLY) is never "lineup impact verified".
 */
export function moveEvidenceLabels({ move = null, statusCode = null, primary = null, secondary = null, row = null, gate = null } = {}) {
  const verdict = text(move?.model_decision) ?? text(move?.decision) ?? "not reported";
  const modelOnly = statusCode === "MODEL_ONLY" || row?.category === "U";
  const pointsAvailable = Boolean(secondary?.available) && Boolean(text(secondary?.text));
  const lineup = primary?.verified && !modelOnly ? `LINEUP IMPACT VERIFIED — ${primary.text}`
    : `LINEUP IMPACT UNVERIFIED — ${primary?.text ?? "Usable starts not verified"}${modelOnly && primary?.verified && !pointsAvailable ? "; the weekly FP impact is not estimable" : ""}`;
  const points = pointsAvailable ? `WEEKLY FP IMPACT: ${secondary.text}` : "WEEKLY FP IMPACT NOT ESTIMABLE";
  const blocker = text(row?.blocker) ?? (gate && !gate.actionable ? text(gate.reason) : null)
    ?? (statusCode === "SUPPORTED" ? "None" : "Yahoo transaction permission is not verified");
  return { model: `MODEL SUPPORTED — backend model verdict ${verdict}`, lineup, points, yahoo: YAHOO_CONFIRMATION_TEXT, blocker };
}
