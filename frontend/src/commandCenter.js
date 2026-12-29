// V2.3.3.5 — Integrated usability: the decision-first /matchup command center (pure view helpers).
// Display-only: every figure comes from a backend response or an existing matchupView / matchupDashboard helper
// (estimableFpDelta, knownDatesView, acquisitionView, opportunitySummary, savedVsRecommended, permanentDropText).
// Nothing here scores, ranks or executes anything; the page never re-ranks backend moves.
import { knownDatesView } from "./matchupDashboard.js";
import {
  acquisitionView, estimableFpDelta, formatFantasyDate, isStartingSlot, normalizeId, normalizeSlot, opportunitySummary, permanentDropText,
  savedVsRecommended, shiftDate,
} from "./matchupView.js";

const PACIFIC = "America/Los_Angeles";
const isNum = (value) => typeof value === "number" && Number.isFinite(value);

export const DECISION_LABELS = {
  READY: "READY FOR YAHOO CONFIRMATION", CONDITIONAL: "CONDITIONAL", HOLD: "HOLD", BLOCKED: "BLOCKED",
};
export const YAHOO_LEGALITY_NOTE = "Yahoo legality still requires confirmation";
export const READINESS_FOOTNOTE = "Readiness describes data readiness, not Yahoo transaction legality.";
export const FP_NOT_ESTIMABLE_TEXT = "FP IMPACT NOT ESTIMABLE";
export const ACQ_NEED_VERIFICATION = "ACQUISITIONS NEED VERIFICATION";
export const HISTORICAL_FP_NOTE = "Historical-rate FP is descriptive, not a calibrated prediction.";
export const ROLLING_WEEK_LABEL = "NEXT 7 DAYS (rolling; Yahoo matchup week not verified)";
export const REFRESH_TEXT = {
  CONTROLS: "Refresh is not enabled on this server.",
  BACKUP: "Refresh unavailable: a verified database backup is required.",
  RUNNING: "A refresh is already running.",
  NOT_LOADED: "Refresh status is not loaded yet.",
  UNAVAILABLE: "Refresh is unavailable on this server right now.",
  STILL_RUNNING: "Still running on the server… this page keeps checking; the refresh is not cancelled.",
};
export const SYNTHETIC_ACTIVE_TEXT = "Refresh unavailable: synthetic preview providers are active on this server, so live provider imports are refused.";
export const REFRESH_SCOPES = { EVERYTHING: "YAHOO_THEN_NBA", YAHOO: "YAHOO_ONLY", NBA: "NBA_ONLY" };

// --- Timestamps ----------------------------------------------------------------------------------------------------
/** "Dec 28, 2026, 3:35 AM PT"; a missing or unreadable value is "Never". */
export function formatPacificTimestamp(value) {
  if (!value) return "Never";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "Never";
  return `${new Intl.DateTimeFormat("en-US", { timeZone: PACIFIC, month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" })
    .format(parsed)} PT`;
}

function ageText(value, nowMs) {
  const at = value ? Date.parse(value) : Number.NaN;
  if (!isNum(at) || !isNum(nowMs)) return null;
  const minutes = Math.max(0, Math.round((nowMs - at) / 60000));
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? `${hours} h ago` : `${Math.round(hours / 24)} days ago`;
}

// --- 1. DATA STATUS & REFRESH -------------------------------------------------------------------------------------
const READINESS = { CURRENT: "CURRENT", PARTIAL: "PARTIAL", REFRESH_REQUIRED: "REFRESH REQUIRED", ERROR: "ERROR" };
const SOURCE_LABEL = { YAHOO: "Yahoo", NBA: "NBA" };

// V2.3.3.5A: owner-only authorization (server-side signed HttpOnly cookie + exact-Origin check). The secret is never
// read from or written to the bundle or browser storage; these strings only explain the server's decision.
export const OWNER_TEXT = {
  LOCKED: "Owner controls are locked. Unlock owner controls to refresh.",
  REQUIRED: "Owner authorization is required — unlock owner controls, then try again. No data changed.",
  ORIGIN: "Request rejected: it did not come from the configured owner address. Open the app from its configured URL. No data changed.",
  RATE_LIMITED: "Too many unlock attempts. Wait 15 minutes, then try again.",
  NOT_CONFIGURED: "Owner controls are not configured on this server; refresh stays disabled.",
  INVALID: "That owner secret was not accepted. Try again.",
};
const OWNER_CODE_TEXT = {
  OWNER_AUTH_REQUIRED: OWNER_TEXT.REQUIRED, OWNER_ORIGIN_REJECTED: OWNER_TEXT.ORIGIN, OWNER_AUTH_RATE_LIMITED: OWNER_TEXT.RATE_LIMITED,
  OWNER_AUTH_NOT_CONFIGURED: OWNER_TEXT.NOT_CONFIGURED, OWNER_AUTH_INVALID: OWNER_TEXT.INVALID,
};
// V2.3.3.5A Personal-Use Access: FBGM_ACCESS_MODE. In PERSONAL_PRIVATE there is no unlock, secret or lock; the server
// decides from the requesting device's private address. A missing access_mode is OWNER_SESSION (older server, unchanged UI);
// any other value fails closed. Texts are concise, never a path or config name, and never use owner/unlock wording.
export const ACCESS_MODES = { OWNER_SESSION: "OWNER_SESSION", PERSONAL_PRIVATE: "PERSONAL_PRIVATE" };
export const PRIVATE_ACCESS_TEXT = {
  DENIED: "Refresh is available only from your private devices (this device is not on the allowed list). No data changed.",
  UNVERIFIED: "Refresh is unavailable: this device's private network address could not be verified. No data changed.",
  NOT_CONFIGURED: "Private-device refresh is not configured on this server; refresh stays disabled.",
  MODE_INVALID: "Refresh access is not configured correctly on this server; refresh stays disabled.",
  SESSION_DISABLED: "This server uses private-device access; refresh works from your private devices without a code.",
  ORIGIN: "Request rejected: it did not come from the app's configured address. Open the app from its configured URL. No data changed.",
  MISMATCH: "Refresh access could not be verified on this server; reload the page, then try again. No data changed.",
};
const ACCESS_CODE_TEXT = {
  PRIVATE_ACCESS_DENIED: PRIVATE_ACCESS_TEXT.DENIED, PRIVATE_ACCESS_UNVERIFIED: PRIVATE_ACCESS_TEXT.UNVERIFIED,
  PRIVATE_ACCESS_NOT_CONFIGURED: PRIVATE_ACCESS_TEXT.NOT_CONFIGURED, ACCESS_MODE_INVALID: PRIVATE_ACCESS_TEXT.MODE_INVALID,
  OWNER_SESSION_DISABLED: PRIVATE_ACCESS_TEXT.SESSION_DISABLED,
};
/** "OWNER_SESSION" | "PERSONAL_PRIVATE" | "INVALID" from the session read, falling back to the refresh controls. */
export function accessModeOf(session, controls) {
  const raw = session?.access_mode ?? controls?.access_mode;
  if (raw === undefined || raw === null) return ACCESS_MODES.OWNER_SESSION;
  return raw === ACCESS_MODES.OWNER_SESSION || raw === ACCESS_MODES.PERSONAL_PRIVATE ? raw : "INVALID";
}
/** PERSONAL_PRIVATE: an owner-session code would only come from a mismatched server; never show owner/unlock wording. */
function privateOwnerCodeText(code) {
  return code === "OWNER_ORIGIN_REJECTED" ? PRIVATE_ACCESS_TEXT.ORIGIN : PRIVATE_ACCESS_TEXT.MISMATCH;
}
/** PERSONAL_PRIVATE readiness from GET controls: null when this device passes the private check (fail closed otherwise). */
function privateAccessReason(controls) {
  const code = controls?.blocked_code;
  if (code === "PRIVATE_ACCESS_DENIED" || code === "PRIVATE_ACCESS_UNVERIFIED" || code === "PRIVATE_ACCESS_NOT_CONFIGURED") return ACCESS_CODE_TEXT[code];
  if (controls?.owner_configured === false) return PRIVATE_ACCESS_TEXT.NOT_CONFIGURED;
  if (controls?.owner_authorized !== true) return PRIVATE_ACCESS_TEXT.DENIED;
  return null;
}
/** The /matchup roster-changed banner's refresh-source line: no owner wording in PERSONAL_PRIVATE; otherwise unchanged. */
export function rosterRefreshSourceText(accessMode) {
  return accessMode === ACCESS_MODES.PERSONAL_PRIVATE ? "Source to refresh: Yahoo roster (Yahoo-only refresh)."
    : "Source to refresh: Yahoo roster (owner-authorized Yahoo-only refresh).";
}
/** Waiver Center: the same GET-controls decision (one denied line, refresh disabled); nothing in OWNER_SESSION / missing mode. */
export function waiverAccessView(controls) {
  const mode = accessModeOf(null, controls);
  if (controls?.blocked_code === "ACCESS_MODE_INVALID" || mode === "INVALID") return { privateMode: false, blockedText: PRIVATE_ACCESS_TEXT.MODE_INVALID };
  if (mode !== ACCESS_MODES.PERSONAL_PRIVATE) return { privateMode: false, blockedText: null };
  return { privateMode: true, blockedText: privateAccessReason(controls) };
}
// Fail-closed backup gate codes (never a path).
const BACKUP_CODE_TEXT = {
  BACKUP_DUMP_MISSING: "Refresh unavailable: the verified backup file is missing. Run the backup readiness script again.",
  BACKUP_DUMP_PERMISSIONS: "Refresh unavailable: the backup file permissions are too open (owner-only 0600 is required).",
  BACKUP_NOT_CUSTOM_FORMAT: "Refresh unavailable: the backup file is not a PostgreSQL custom-format dump.",
  BACKUP_CHECKSUM_MISMATCH: "Refresh unavailable: the backup file does not match its recorded checksum.",
  BACKUP_RESTORE_UNVERIFIED: "Refresh unavailable: the backup has no recorded restore validation.",
  // Fix Round 1b: the remaining backend gate codes (matchup_refresh.py _not_ready); concise and never a path.
  BACKUP_GATE_MISCONFIGURED: "Refresh unavailable: the backup gate is not configured correctly on this server.",
  BACKUP_IN_FUTURE: "Refresh unavailable: the backup timestamp is in the future. Check the server clock, then re-run the backup readiness script.",
  BACKUP_TOO_OLD: "Refresh unavailable: the verified backup is too old. Run the backup readiness script again.",
  MANIFEST_MISSING: "Refresh unavailable: no verified backup manifest was found. Run the backup readiness script.",
  MANIFEST_INVALID: "Refresh unavailable: the backup manifest is invalid. Run the backup readiness script again.",
  MANIFEST_PERMISSIONS: "Refresh unavailable: the backup manifest permissions are too open (owner-only is required).",
  MANIFEST_UNREADABLE: "Refresh unavailable: the backup manifest could not be read. Run the backup readiness script again.",
  RESTORE_NOT_VALIDATED: "Refresh unavailable: the backup restore was not validated. Run the backup readiness script again.",
};
// Structured provider failures on a refresh stage (the job never retries automatically).
const PROVIDER_CODE_TEXT = {
  // Fix Round 1 F2: source-neutral (the stage label says which provider); "restarted", not "retried".
  PROVIDER_AUTH_FAILED: "The provider rejected the credentials (401/403); reconnect that provider's account before refreshing again. Not restarted automatically.",
  PROVIDER_RATE_LIMITED: "The provider rate limit was reached (429); not restarted automatically — try again later.",
  PROVIDER_UNAVAILABLE: "The provider was unavailable (502); not restarted automatically.",
  PROVIDER_TIMEOUT: "The provider timed out (504 or no answer); not restarted automatically.",
  PROVIDER_ERROR: "The provider returned an error (500); not restarted automatically.",
  PROVIDER_MALFORMED: "The provider returned a malformed response; not restarted automatically.",
};

/**
 * One-line reason for a refresh API code (401 / 403 / 412 / 409 / 503), or null when the code is not a known block.
 * Fix Round 1b: any HTTP 412 is the backup gate, so an unknown or missing code falls back to the generic backup text.
 */
export function refreshBlockedText(code, status = 0, accessMode = null) {
  const known = knownBlockedText(code, accessMode);
  if (known) return known;
  return status === 412 ? REFRESH_TEXT.BACKUP : null;
}
function knownBlockedText(code, accessMode = null) {
  if (!code) return null;
  if (ACCESS_CODE_TEXT[code]) return ACCESS_CODE_TEXT[code];
  if (accessMode === ACCESS_MODES.PERSONAL_PRIVATE && OWNER_CODE_TEXT[code]) return privateOwnerCodeText(code);
  if (code === "REFRESH_CONTROLS_DISABLED") return REFRESH_TEXT.CONTROLS;
  if (code === "SYNTHETIC_PROVIDERS_ACTIVE") return SYNTHETIC_ACTIVE_TEXT;
  if (OWNER_CODE_TEXT[code]) return OWNER_CODE_TEXT[code];
  if (BACKUP_CODE_TEXT[code]) return BACKUP_CODE_TEXT[code];
  if (/BACKUP/i.test(code)) return REFRESH_TEXT.BACKUP;
  if (code === "PROVIDER_IMPORT_IN_PROGRESS" || code === "BUSY" || code === "REFRESH_ALREADY_RUNNING") return REFRESH_TEXT.RUNNING;
  return null;
}

/** Readable text for a structured stage/job code (provider or backup), or null for an unknown code. */
export function refreshCodeText(code) {
  if (!code || typeof code !== "string") return null;
  return PROVIDER_CODE_TEXT[code] ?? BACKUP_CODE_TEXT[code] ?? null;
}

/** Message for an owner-session failure (unlock/lock/refresh); the HTTP status is a fallback when no code was sent. */
export function ownerErrorText(code, status = 0) {
  if (typeof code === "string" && OWNER_CODE_TEXT[code]) return OWNER_CODE_TEXT[code];
  if (status === 429) return OWNER_TEXT.RATE_LIMITED;
  if (status === 401) return OWNER_TEXT.INVALID;
  if (status === 503) return OWNER_TEXT.NOT_CONFIGURED;
  return null;
}

/** Waiver Center refresh: an owner rejection points to the unlock control on /matchup (no second unlock form). */
export function waiverRefreshOwnerText(code) {
  if (code === "OWNER_AUTH_REQUIRED") return "Owner authorization is required to refresh. Unlock owner controls on the Daily Matchup page (/matchup), then try again. No data changed.";
  if (code === "OWNER_ORIGIN_REJECTED") return `${OWNER_TEXT.ORIGIN} Unlock owner controls on the Daily Matchup page (/matchup) from the configured address.`;
  if (code === "OWNER_AUTH_NOT_CONFIGURED") return `${OWNER_TEXT.NOT_CONFIGURED} See the Daily Matchup page (/matchup) for refresh status.`;
  return null;
}

/**
 * Fix Round 1 F6: Waiver Center refresh rejection text — owner codes point to /matchup; backup-gate 412 codes use the
 * same messages as /matchup (never a path). Null for anything else (the caller keeps its normal failure message).
 */
export function waiverRefreshBlockedText(code, status = 0, accessMode = null) {
  if (typeof code === "string" && ACCESS_CODE_TEXT[code]) return ACCESS_CODE_TEXT[code];
  if (accessMode === ACCESS_MODES.PERSONAL_PRIVATE && typeof code === "string" && OWNER_CODE_TEXT[code]) return privateOwnerCodeText(code);
  const owner = waiverRefreshOwnerText(code);
  if (owner) return owner;
  if (typeof code === "string" && BACKUP_CODE_TEXT[code]) return BACKUP_CODE_TEXT[code];
  if ((typeof code === "string" && /BACKUP/i.test(code)) || status === 412) return REFRESH_TEXT.BACKUP;
  return null;
}
export const WAIVER_REFRESH_FAILED_TEXT = "The refresh failed. Reload before relying on the data.";

// Fix Round 1 F5: synthetic provider mode (local preview only). Only a strict boolean true shows the badge.
export const SYNTHETIC_BADGE_TEXT = "SYNTHETIC PROVIDER DATA — preview only; not real Yahoo/NBA data";
export function syntheticProvidersView(controls) {
  const show = controls?.synthetic_providers === true;
  return { show, text: show ? SYNTHETIC_BADGE_TEXT : null };
}

// Fix Round 1 F1: a POST whose outcome is unknown (no answer, timeout, proxy 502/504) may still have started a job on the
// server. The page keeps the client_request_id, re-reads status, and settles only on a job carrying that id; it never re-POSTs.
export const REFRESH_START_TEXT = {
  UNCONFIRMED: "Refresh start not confirmed — checking status…",
  NOT_FOUND: "Refresh start not confirmed; no matching job found. Check status before trying again.",
  UNREAD: "Refresh start not confirmed; the refresh status could not be read. Check status before trying again.",
};
export function isAmbiguousStartError(status, code) {
  if (code === "ABORTED") return false;
  if (status === 502 || status === 504) return true;
  // Fix Round 1c: a 500, or a 503 without a mapped code, may have happened after the job started: reconcile, never claim.
  if ((status === 500 || status === 503) && !knownBlockedText(code)) return true;
  if (status === 0) return true;
  return code === "TIMEOUT" || code === "NETWORK_ERROR" || code === "GATEWAY_TIMEOUT" || code === "BAD_GATEWAY";
}
export function matchingRefreshJob(status, clientRequestId) {
  const job = status?.job ?? null;
  if (!job || typeof clientRequestId !== "string" || !clientRequestId || job.client_request_id !== clientRequestId) return { outcome: "NOT_FOUND", job: null };
  return { outcome: job.active || job.state === "RUNNING" ? "RUNNING" : "FINISHED", job };
}

/** Owner session state from GET /api/v1/owner/session, falling back to the refresh controls; only strict booleans count. */
export function ownerSessionView(session, controls) {
  const pick = (primary, fallback) => (typeof primary === "boolean" ? primary : typeof fallback === "boolean" ? fallback : null);
  const configured = pick(session?.configured, controls?.owner_configured);
  const authorized = pick(session?.authorized, controls?.owner_authorized) === true;
  const accessMode = accessModeOf(session, controls);
  // Personal-Use Access: PERSONAL_PRIVATE (and a fail-closed unknown mode) never offers a secret input or a lock control.
  if (accessMode !== ACCESS_MODES.OWNER_SESSION) {
    return { configured, authorized: authorized && configured === true && accessMode === ACCESS_MODES.PERSONAL_PRIVATE, showUnlock: false, showLock: false,
      notConfigured: configured === false, insecurePreview: false, accessMode, privateMode: accessMode === ACCESS_MODES.PERSONAL_PRIVATE };
  }
  // OWNER_SESSION (and a missing access_mode): the existing view, field for field.
  return { configured, authorized: authorized && configured === true, showUnlock: configured === true && !authorized,
    showLock: configured === true && authorized, notConfigured: configured === false, insecurePreview: session?.insecure_preview === true };
}

// V2.3.3.5A (owner section 12): the owner's roster-changed flag is cleared only by the owner's explicit confirmation. A
// verified newer Yahoo import (for example after a completed refresh) only prompts the owner; elapsed time never clears it.
export const ROSTER_REIMPORT_PROMPT = "Yahoo roster re-imported and verified — confirm roster matches Yahoo to clear";
// Fix Round 1 F3: the banner's "as of" is the saved import the owner flagged against (flag.roster_as_of), not the current one.
export function staleRosterFlagView({ flagPresent = false, verifiedNewerImport = false, flaggedRosterAsOf = null } = {}) {
  if (flagPresent !== true) return { active: false, showReimportPrompt: false, flaggedRosterAsOf: null };
  return { active: true, showReimportPrompt: verifiedNewerImport === true,
    flaggedRosterAsOf: typeof flaggedRosterAsOf === "string" && flaggedRosterAsOf ? flaggedRosterAsOf : null };
}

function disabledReasonOf(status, busy) {
  if (busy || status?.job?.active || status?.job?.state === "RUNNING" || status?.already_running) return REFRESH_TEXT.RUNNING;
  const controls = status?.controls;
  if (!status || !controls) return REFRESH_TEXT.NOT_LOADED;
  // Fix Round 3b QA-F2: fail closed on any contradiction — every condition must hold, `available` alone is not trusted.
  if (controls.blocked_code === "REFRESH_CONTROLS_DISABLED" || controls.enabled !== true) return REFRESH_TEXT.CONTROLS;
  if (/BACKUP/i.test(controls.blocked_code ?? "") || controls.backup?.state !== "READY") {
    return BACKUP_CODE_TEXT[controls.blocked_code] ?? BACKUP_CODE_TEXT[controls.backup?.code] ?? REFRESH_TEXT.BACKUP;
  }
  // Personal-Use Access: an invalid mode fails closed; PERSONAL_PRIVATE uses the private-device check (no owner wording).
  const accessMode = accessModeOf(null, controls);
  if (controls.blocked_code === "ACCESS_MODE_INVALID" || accessMode === "INVALID") return PRIVATE_ACCESS_TEXT.MODE_INVALID;
  if (accessMode === ACCESS_MODES.PERSONAL_PRIVATE) {
    const reason = privateAccessReason(controls);
    if (reason) return reason;
    if (controls.blocked_code) return refreshBlockedText(controls.blocked_code, 0, accessMode) ?? REFRESH_TEXT.UNAVAILABLE;
    return controls.available === true ? null : REFRESH_TEXT.UNAVAILABLE;
  }
  // V2.3.3.5A: owner authorization is required on top of every existing gate (missing fields fail closed).
  if (controls.blocked_code === "OWNER_AUTH_NOT_CONFIGURED" || controls.owner_configured === false) return OWNER_TEXT.NOT_CONFIGURED;
  if (controls.blocked_code === "OWNER_AUTH_REQUIRED" || controls.owner_authorized !== true) return OWNER_TEXT.LOCKED;
  if (controls.blocked_code) return refreshBlockedText(controls.blocked_code) ?? REFRESH_TEXT.UNAVAILABLE;
  if (controls.available !== true) return REFRESH_TEXT.UNAVAILABLE;
  return null;
}

// Fix Round 3 DQ-4: a FAILED job never claims "no data changed". Fix Round 1 F2: each stage reports what it kept.
export const FAILED_REFRESH_TEXT = "Refresh failed — reload before relying on the data; each stage below says what was kept";
/** The result line of a refresh job. Never claims success when any in-scope stage failed. */
export function jobResultView(job) {
  if (!job) return null;
  const stages = Array.isArray(job.stages) ? job.stages : [];
  const failed = stages.filter((stage) => stage?.state === "FAILED");
  const labels = failed.map((stage) => stage.label ?? stage.stage ?? "a stage");
  // V2.3.3.5A: a structured provider/backup code fills in a readable message when the backend sent none.
  const details = stages.map((stage) => ({ key: stage.stage ?? stage.label, label: stage.label ?? stage.stage ?? "Stage", state: stage.state ?? "UNKNOWN",
    message: stage.message ?? refreshCodeText(stage.error_code) }));
  const failedDetail = details.find((stage) => stage.state === "FAILED")?.message ?? null;
  if (job.state === "RUNNING" || job.active) {
    const current = stages.find((stage) => stage?.state === "RUNNING") ?? stages.find((stage) => stage?.state === "PENDING");
    return { active: true, tone: "running", text: `Refreshing…${current ? ` ${current.label ?? current.stage}` : ""}`, detail: null, stages: details, failed: labels };
  }
  if (job.state === "FAILED") {
    return { active: false, tone: "failed", text: FAILED_REFRESH_TEXT, detail: scrubNoDataChanged(job.message ?? failedDetail), stages: details, failed: labels };
  }
  if (job.state === "PARTIAL_FAILURE" || failed.length) {
    return { active: false, tone: "partial", text: `PARTIAL SUCCESS — ${labels.length ? labels.join(", ") : "one or more stages"} failed; earlier sources were saved`,
      detail: scrubNoDataChanged(job.message), stages: details, failed: labels };
  }
  if (job.state === "SUCCEEDED") return { active: false, tone: "success", text: "Refresh complete", detail: job.message ?? null, stages: details, failed: [] };
  return { active: false, tone: "failed", text: `Refresh state ${job.state ?? "unknown"}`, detail: job.message ?? null, stages: details, failed: labels };
}

// Fix Round 4 R2: a failed/partial result already says "some data may have changed", so a backend sentence claiming that no
// data changed would contradict it. Display only: such sentences are removed; the stage/failure detail is kept.
// Fix Round 1c: only the legacy "No data (was) changed" / "No changes were made" sentences; the backend's stage-scoped
// "Nothing was saved by this stage; its previous snapshot was kept." is accurate and stays.
const NO_DATA_CHANGED = /\bno data\b(?:\s+(?:was|has been))?\s+changed\b|\bno changes? (?:was|were) (?:made|saved)\b/i;
export function scrubNoDataChanged(message) {
  if (typeof message !== "string") return null;
  const kept = (message.match(/[^.!?]+[.!?]*/g) ?? []).map((part) => part.trim()).filter((part) => part && !NO_DATA_CHANGED.test(part));
  return kept.length ? kept.join(" ") : null;
}

function detailLine(detail) {
  const full = typeof detail === "string" ? detail.replace(/\s+/g, " ").trim() : "";
  if (!full) return { detailShort: null, detailFull: null };
  return { detailShort: full.length > 120 ? `${full.slice(0, 119).trimEnd()}…` : full, detailFull: full };
}

/** The compact DATA STATUS & REFRESH toolbar from GET /api/v1/matchup/refresh. */
export function refreshToolbarView(status, nowMs = Date.now(), { busy = false } = {}) {
  const sources = (Array.isArray(status?.sources) ? status.sources : []).map((row) => ({
    source: row.source, label: SOURCE_LABEL[row.source] ?? String(row.source ?? "Source"),
    readinessCode: row.readiness ?? "UNKNOWN", readiness: READINESS[row.readiness] ?? "NOT CHECKED",
    lastSuccessText: formatPacificTimestamp(row.last_success_at), age: ageText(row.last_success_at, nowMs), detail: row.detail ?? null,
    // Fix Round 3 DQ-5: the time label follows the backend's last_success_source; the backend detail is one short line.
    timeLabel: row.last_success_source === "persisted_evidence" ? "last saved import" : row.last_success_source === "refresh_job" ? "last refresh" : "last success",
    ...detailLine(row.detail),
  }));
  const codes = sources.map((row) => row.readinessCode);
  const overallCode = !sources.length ? "NOT_CHECKED" : codes.includes("ERROR") ? "ERROR" : codes.includes("REFRESH_REQUIRED") ? "REFRESH_REQUIRED"
    : codes.every((code) => code === "CURRENT") ? "CURRENT" : "PARTIAL";
  const disabledReason = disabledReasonOf(status, busy);
  const refresh = (label, scope, primary = false) => ({ id: scope, label, scope, primary, clientOnly: false, disabled: disabledReason !== null, reason: disabledReason });
  return {
    sources,
    overall: { code: overallCode, text: READINESS[overallCode] ?? "NOT CHECKED", label: "Source refresh" },
    buttons: [refresh("REFRESH EVERYTHING", REFRESH_SCOPES.EVERYTHING, true), refresh("REFRESH YAHOO", REFRESH_SCOPES.YAHOO), refresh("REFRESH NBA", REFRESH_SCOPES.NBA),
      { id: "RECALCULATE", label: "RECALCULATE", scope: null, primary: false, clientOnly: true, disabled: false,
        reason: null, hint: "Re-reads this page's analysis from saved data; never contacts Yahoo or NBA." }],
    disabledReason,
    job: jobResultView(status?.job ?? null),
    lastComplete: status?.last_complete_refresh_at ? formatPacificTimestamp(status.last_complete_refresh_at) : "Never",
    checkedText: status?.checked_at ? formatPacificTimestamp(status.checked_at) : "Not checked",
    footnote: READINESS_FOOTNOTE,
  };
}

/** Fix Round 1 UX-8: the analysis-evidence summary (distinct from the source-refresh readiness). */
export function analysisEvidenceParts(confidence) {
  const gaps = Array.isArray(confidence?.reasons) ? confidence.reasons.length : 0;
  return { prefix: "Analysis evidence:", label: String(confidence?.label ?? "Unknown"), gaps: gaps ? `${gaps} gap${gaps === 1 ? "" : "s"}` : "no gaps reported" };
}
export function analysisEvidenceText(confidence) {
  const parts = analysisEvidenceParts(confidence);
  return `${parts.prefix} ${parts.label.toUpperCase()} — ${parts.gaps}`;
}

const COMMON_CONFIRM = "It reads the provider data and writes only this app's database; it never changes anything in Yahoo (no roster, lineup or transaction changes).";
/** Plain-English scope explanation for the refresh confirmation dialog. */
export function confirmationText(scope) {
  if (scope === REFRESH_SCOPES.YAHOO) {
    return { title: "Refresh Yahoo data?", body: ["Reads your Yahoo league settings, the player pool, and all rosters, slots and statuses.", COMMON_CONFIRM] };
  }
  if (scope === REFRESH_SCOPES.NBA) {
    return { title: "Refresh NBA data?", body: ["Reads NBA teams and players, the schedule, game logs, and season stats (30 recent days).", COMMON_CONFIRM] };
  }
  return { title: "Refresh everything?", body: [
    "Refreshes Yahoo first, then NBA: Yahoo league settings, the player pool and all rosters, slots and statuses; then NBA teams and players, the schedule, game logs and season stats (30 recent days).",
    "It stops if the Yahoo refresh fails, so NBA data is not refreshed on top of a failed Yahoo import.", COMMON_CONFIRM] };
}

const CLIENT_ID = /^[A-Za-z0-9_-]{8,64}$/;
export function isValidClientRequestId(value) { return typeof value === "string" && CLIENT_ID.test(value); }
/** A client_request_id: crypto.randomUUID without dashes (fallback: random base-36). */
export function newClientRequestId(generate = () => globalThis.crypto?.randomUUID?.()) {
  const raw = String(generate() ?? "").replaceAll("-", "");
  if (isValidClientRequestId(raw)) return raw;
  let out = "";
  while (out.length < 32) out += Math.random().toString(36).slice(2);
  return out.slice(0, 32);
}

// --- Decision readiness -------------------------------------------------------------------------------------------
// Fix Round 3 DQ-1: never split after an initial ("P.J."), a name suffix or common abbreviation ("Jr.", "Sr.", "St.", "vs.",
// "No.") or inside a number ("1.5" has no following space). A sentence that really ends in a single capital letter stays joined.
const NO_SPLIT_BEFORE = /(?:^|[\s.(])(?:[A-Z]|Jr|Sr|St|vs|No|Mr|Mrs|Ms|Dr)\.$/;
export function firstSentences(text, count = 1) {
  const value = String(text ?? "").replace(/\s+/g, " ").trim();
  if (!value) return "";
  const out = [];
  let start = 0;
  const pattern = /[.!?]\s+/g;
  let match;
  while ((match = pattern.exec(value)) && out.length < count) {
    const end = match.index + 1;
    if (value[match.index] === "." && NO_SPLIT_BEFORE.test(value.slice(start, end))) continue;
    out.push(value.slice(start, end).trim());
    start = match.index + match[0].length;
  }
  if (out.length < count && start < value.length) out.push(value.slice(start).trim());
  return out.slice(0, count).join(" ");
}

/** READY FOR YAHOO CONFIRMATION | CONDITIONAL | HOLD | BLOCKED with one concise reason. */
export function decisionReadiness(row, gate = {}, rosterChanged = false) {
  const out = (code, reason) => ({ code, label: DECISION_LABELS[code], reason });
  if (rosterChanged) return out("BLOCKED", "Your Yahoo roster changed since the saved import; reconcile it before acting.");
  if (!row) return out("HOLD", "No supported positive move for this window.");
  if (row.category === "C") return out("BLOCKED", firstSentences(row.blocker, 1) || row.status || "Blocked by a gate.");
  if (gate?.protectedDrop) return out("BLOCKED", `You marked ${row.drop_name ?? "the drop"} PROTECTED.`);
  if (gate?.limitReached) return out("BLOCKED", "No weekly adds remain in this Yahoo week.");
  if (row.category === "A" && gate?.actionable) return out("READY", `Every app check passed; ${YAHOO_LEGALITY_NOTE}.`);
  if (row.category === "A") return out("CONDITIONAL", firstSentences(gate?.reason, 1) || "A remaining check is not verified.");
  if (row.category === "U") return out("CONDITIONAL", "Model supported; the lineup impact is not verified for every date.");
  if (row.category === "H") return out("CONDITIONAL", "Yahoo transaction eligibility is not verified; Yahoo check required.");
  return out("CONDITIONAL", firstSentences(row.blocker, 1) || "Evidence is pending.");
}

// --- Impact comparison --------------------------------------------------------------------------------------------
const MINUS = "−";
function signed(diff, digits, unit = "") {
  if (!isNum(diff)) return { sign: "UNKNOWN", text: "? UNKNOWN" };
  const value = digits === null ? String(Math.abs(diff)) : Math.abs(diff).toFixed(digits);
  const suffix = unit ? ` ${unit}` : "";
  if (diff > 0) return { sign: "GAIN", text: `▲ GAIN +${value}${suffix}` };
  if (diff < 0) return { sign: "LOSS", text: `▼ LOSS ${MINUS}${value}${suffix}` };
  return { sign: "NO CHANGE", text: `= NO CHANGE ${value}${suffix}` };
}
const UNKNOWN_FP = () => ({ before: null, after: null, diff: null, sign: "UNKNOWN", text: FP_NOT_ESTIMABLE_TEXT });

/** CURRENT vs PROPOSED for a lineup scenario: totals only when COMPLETE; FP only via estimableFpDelta. */
export function impactComparison(scenario) {
  const note = HISTORICAL_FP_NOTE;
  const totals = scenario?.totals;
  if (!scenario || scenario.error || !totals) {
    return { complete: false, starts: { before: null, after: null, diff: null, sign: "UNKNOWN", text: "Usable starts not verified" }, fp: UNKNOWN_FP(),
      incompleteDates: [], note };
  }
  const incompleteDates = (Array.isArray(totals.incomplete_dates) ? totals.incomplete_dates : []).filter((date) => typeof date === "string");
  if (totals.state === "COMPLETE") {
    const before = isNum(totals.baseline_usable_starts) ? totals.baseline_usable_starts : null;
    const after = isNum(totals.scenario_usable_starts) ? totals.scenario_usable_starts : null;
    const diff = isNum(totals.usable_starts_delta) ? totals.usable_starts_delta : before !== null && after !== null ? after - before : null;
    const starts = { before, after, diff, ...signed(diff, null) };
    const delta = estimableFpDelta(scenario);
    const estimate = scenario.historical_rate_estimate ?? {};
    const fp = delta === null ? UNKNOWN_FP() : { before: isNum(estimate.baseline) ? estimate.baseline : null,
      after: isNum(estimate.scenario) ? estimate.scenario : null, diff: delta, ...signed(delta, 1, "FP") };
    return { complete: true, starts, fp, incompleteDates, note };
  }
  const known = knownDatesView(scenario);
  return { complete: false, starts: { before: null, after: null, diff: null, sign: "UNKNOWN", text: known?.text ?? "Usable starts not verified" },
    fp: UNKNOWN_FP(), incompleteDates, note };
}

// --- Acquisition strategy -----------------------------------------------------------------------------------------
export function acquisitionStrategy(context, { nowMs = Date.now(), readyMove = false } = {}) {
  const view = acquisitionView(context ?? null, "this_week", new Date(nowMs));
  const week = isNum(context?.yahoo_week) ? context.yahoo_week : null;
  const asOf = formatPacificTimestamp(context?.as_of);
  if (view.state !== "AVAILABLE") {
    return { verified: false, limitReached: false, headline: ACQ_NEED_VERIFICATION, limit: null, used: null, remaining: null, week, asOf,
      costText: ACQ_NEED_VERIFICATION, reason: view.blockReason, advice: "Verify the weekly add count in Yahoo before using an add." };
  }
  const limit = isNum(context.weekly_add_limit) ? context.weekly_add_limit : null;
  const used = isNum(context.weekly_adds_used) ? context.weekly_adds_used : null;
  const remaining = context.weekly_adds_remaining;
  const weekText = week === null ? "this Yahoo week" : `Yahoo week ${week}`;
  if (remaining <= 0) {
    return { verified: true, limitReached: true, headline: view.headline, limit, used, remaining, week, asOf, costText: "No weekly adds remaining",
      reason: view.blockReason, advice: `No weekly adds remain in ${weekText}.` };
  }
  return { verified: true, limitReached: false, headline: view.headline, limit, used, remaining, week, asOf,
    costText: `Uses 1 of ${remaining} remaining adds`, reason: null,
    advice: readyMove ? "A move is ready for Yahoo confirmation, so using 1 add now is supported by this analysis."
      : "No move is ready for Yahoo confirmation; preserving your remaining adds keeps flexibility for later in the week." };
}

// --- Fix Round 2: plain display text -----------------------------------------------------------------------------
/** S-6: strips a leading internal enumeration marker such as "(c) " (backend/helper text is not changed). */
export function displayText(value) {
  // Fix Round 3 DQ-6: only the lower-case markers used by NO_MOVE_REASONS ((a)..(f)); "(O) " or "(C) " are kept.
  return String(value ?? "").replace(/^\s*\([a-f]\)\s+/, "").trim();
}

const policyHours = (policy) => { const match = /^(\d+)\s+hours?$/i.exec(String(policy ?? "").trim()); return match ? Number(match[1]) : null; };

/**
 * S-1: ONE short plain sentence for a failed daily-lineup read (Pacific time when a timestamp is known) plus the technical
 * fields (backend message, HTTP status, code, request ID) that the page shows only inside a collapsed details.
 */
export function lineupFailureSummary(failure, error = null) {
  if (!failure) {
    return { reason: "Today's lineup could not be read — see technical details.", technical: error ? [{ label: "Error", value: String(error) }] : [] };
  }
  const details = failure.details ?? {};
  let reason;
  if (failure.code === "SLOT_SETTINGS_STALE") {
    const hours = policyHours(details.freshness_policy);
    const imported = details.settings_imported_at ? ` (imported ${formatPacificTimestamp(details.settings_imported_at)})` : "";
    reason = `Saved Yahoo lineup settings are older than ${hours === null ? "the backend freshness policy" : `${hours} hours`}${imported} — refresh Yahoo before relying on lineup advice.`;
  } else if (failure.code === "SLOT_SETTINGS_MISSING") reason = "No saved Yahoo league settings — import Yahoo before relying on lineup advice.";
  else if (failure.code === "SLOT_SETTINGS_INVALID") reason = "Saved Yahoo lineup settings could not be validated — refresh Yahoo before relying on lineup advice.";
  else if (failure.status === 409) reason = "The backend blocked lineup analysis — see technical details.";
  else if (failure.code === "TIMEOUT") reason = "Today's lineup request timed out — use RECALCULATE to try again.";
  else if (failure.code === "NETWORK_ERROR") reason = "The API could not be reached — use RECALCULATE to try again.";
  else reason = "Today's lineup could not be read — see technical details.";
  const technical = [];
  if (failure.message) technical.push({ label: "Backend message", value: String(failure.message) });
  if (failure.status) technical.push({ label: "HTTP status", value: String(failure.status) });
  if (failure.code) technical.push({ label: "Code", value: String(failure.code) });
  if (failure.requestId) technical.push({ label: "Request ID", value: String(failure.requestId) });
  return { reason, technical };
}

/** S-2: the one stale saved-data statement (Section 1), from the lineup 409 verdict or the backend roster verdict; else null. */
export function staleSavedDataText({ lineupFailure = null, planFailure = null, rosterState = null, rosterAsOf = null } = {}) {
  const tail = "Refresh Yahoo before relying on lineup or move advice.";
  const failure = [lineupFailure, planFailure].find((item) => item?.code === "SLOT_SETTINGS_STALE") ?? null;
  if (failure) {
    const hours = policyHours(failure.details?.freshness_policy);
    const at = failure.details?.settings_imported_at ? ` of ${formatPacificTimestamp(failure.details.settings_imported_at)}` : "";
    return `SAVED YAHOO DATA IS STALE — the Yahoo import${at} is older than ${hours === null ? "the backend freshness policy" : `${hours} hours`}. ${tail}`;
  }
  if (rosterState === "STALE") {
    const at = rosterAsOf ? ` of ${formatPacificTimestamp(rosterAsOf)}` : "";
    return `SAVED YAHOO DATA IS STALE — the Yahoo roster import${at} is older than the backend freshness policy. ${tail}`;
  }
  return null;
}

/** S-2: exact duplicates removed; "Source: a (as of T)" + "Source: b (as of T)" merged into "Source: a; b (as of T)". */
export function dedupeEvidence(items) {
  const order = [];
  const groups = new Map();
  for (const raw of items ?? []) {
    const item = String(raw ?? "").trim();
    if (!item) continue;
    const match = /^([^:]{1,60}):\s+(.*)$/.exec(item);
    const key = match ? match[1] : item;
    // Fix Round 3 DQ-2: a plain item ("Yahoo roster") and detailed items ("Yahoo roster: stale (...)") share a group; the
    // plain item is only merged into the detailed entry, never the other way round (detail is never dropped).
    if (!groups.has(key)) { groups.set(key, { source: key, plain: null, values: [] }); order.push(key); }
    const group = groups.get(key);
    if (!match) { group.plain = item; continue; }
    if (!group.values.includes(match[2])) group.values.push(match[2]);
  }
  return order.map((key) => {
    const { source, plain, values } = groups.get(key);
    if (!values.length) return plain;
    const tails = values.map((value) => /\s*(\([^()]*\))$/.exec(value)?.[1] ?? null);
    const sameTail = values.length > 1 && tails[0] && tails.every((tail) => tail === tails[0]);
    const body = sameTail ? `${values.map((value) => value.slice(0, value.length - tails[0].length).trim()).join("; ")} ${tails[0]}` : values.join("; ");
    return `${source}: ${body}`;
  });
}

// --- Best moves ---------------------------------------------------------------------------------------------------
const pairKey = (add, drop) => `${normalizeId(add) ?? "?"}:${normalizeId(drop) ?? "?"}`;
const gateFor = (row, acquisition) => ({
  actionable: row?.category === "A" && acquisition?.verified === true && !acquisition?.limitReached,
  reason: acquisition?.verified ? (acquisition.limitReached ? acquisition.reason : null) : ACQ_NEED_VERIFICATION,
  protectedDrop: /PROTECTED DROP/.test(row?.status ?? ""),
  limitReached: Boolean(acquisition?.limitReached),
});
const scenarioOf = (scenarios, row) => {
  const entry = row?.scenarioKey ? scenarios?.[row.scenarioKey] : null;
  return entry?.data ?? (entry?.error ? { error: entry.error } : null);
};

/** Fix Round 1 UX-3: one short long-term drop-risk label (the arithmetic stays in WHY THIS MOVE?). */
export function dropRiskLabel(explanation) {
  const check = explanation?.permanent_drop;
  const view = permanentDropText(explanation ?? null);
  if (view.code === "NOT_APPLIED") return "Drop risk: not checked";
  if (view.code === "BREAK_EVEN") return "Drop risk: none (break-even)";
  const cost = isNum(check?.permanent_cost) ? check.permanent_cost.toFixed(1) : "?";
  return check?.supported === false ? `Drop risk: HIGH (${cost} FP long-term)` : `Drop risk: ${cost} FP long-term`;
}
/** One-line next step from the decision readiness and the row category. */
function nextStepFor(row, readiness) {
  if (readiness?.code === "BLOCKED") return NEXT_BY_CATEGORY.C;
  if (readiness?.code === "READY") return NEXT_BY_CATEGORY.A;
  if (row?.category === "A") return "Verify the remaining check first";
  return NEXT_BY_CATEGORY[row?.category] ?? NEXT_BY_CATEGORY.B;
}

export function bestMovesView({ moves = [], rows = [], scenarios = {}, acquisition = null, rosterChanged = false, noMove = null } = {}) {
  const byPair = new Map();
  for (const row of rows ?? []) {
    const key = pairKey(row.add_id, row.drop_id);
    if (!byPair.has(key)) byPair.set(key, row);
  }
  const used = new Set();
  const cardFor = (move, index) => {
    const key = pairKey(move?.add_player?.player_id, move?.drop_player?.player_id);
    const row = byPair.get(key) ?? null;
    const readiness = decisionReadiness(row ?? { category: "B", blocker: "This pair is not in the opportunity table for this window." },
      gateFor(row, acquisition), rosterChanged);
    const impact = impactComparison(scenarioOf(scenarios, row));
    const explanation = move?.comparison?.explanation ?? null;
    return { key, index, move, row, add: move?.add_player?.player_name ?? "unknown", drop: move?.drop_player?.player_name ?? "unknown", readiness, impact,
      cost: acquisition?.costText ?? ACQ_NEED_VERIFICATION, dropRisk: permanentDropText(explanation).text, dropRiskLabel: dropRiskLabel(explanation),
      next: nextStepFor(row, readiness) };
  };
  const primary = (moves ?? []).slice(0, 3).map(cardFor);
  primary.forEach((card) => used.add(card.key));
  const alternatives = [];
  for (const card of (moves ?? []).slice(3).map((move, offset) => cardFor(move, offset + 3))) {
    if (alternatives.length >= 3 || used.has(card.key)) continue;
    used.add(card.key);
    alternatives.push({ ...card, startsText: card.impact.starts.text, fpText: card.impact.fp.text,
      lowerReason: "Listed after the top 3 in the backend's order." });
  }
  for (const category of ["U", "H", "B"]) {
    for (const row of (rows ?? []).filter((item) => item.category === category)) {
      const key = pairKey(row.add_id, row.drop_id);
      if (alternatives.length >= 3 || used.has(key)) continue;
      used.add(key);
      const impact = impactComparison(scenarioOf(scenarios, row));
      alternatives.push({ key, index: null, move: row.move ?? null, row, add: row.add_name ?? "unknown", drop: row.drop_name ?? "Not determined",
        readiness: decisionReadiness(row, gateFor(row, acquisition), rosterChanged), impact, startsText: impact.starts.text, fpText: impact.fp.text,
        lowerReason: firstSentences(row.blocker, 1) || row.status || "Conditional analysis only." });
    }
  }
  const ready = primary.some((card) => card.readiness.code === "READY");
  return { primary, alternatives, hold: ready ? null : { label: "HOLD", ...(noMove?.code ? { code: noMove.code } : {}), text: firstSentences(displayText(noMove?.text), 2) || "No supported positive move for this window." } };
}

/** Fix Round 1 UX-4: ONE notice line and ONE acquisition line for the BEST MOVES header (details stay collapsed). */
export function bestMovesHeader({ view = null, acquisition = null, rosterChanged = false } = {}) {
  const cards = [...(view?.primary ?? []), ...(view?.alternatives ?? []).filter((alt) => alt.move)];
  const ready = cards.filter((card) => card.readiness?.code === "READY");
  const modelOnly = cards.filter((card) => card.readiness?.code === "CONDITIONAL" && card.row?.category === "U");
  const otherConditional = cards.filter((card) => card.readiness?.code === "CONDITIONAL" && card.row?.category !== "U");
  let code;
  let notice;
  if (rosterChanged) {
    code = "BLOCKED";
    notice = "BLOCKED — your Yahoo roster changed since the saved import; reconcile it before acting on any move.";
  } else if (ready.length) {
    code = "READY";
    notice = `READY — ${ready.length} move${ready.length === 1 ? " is" : "s are"} ready for Yahoo confirmation; ${YAHOO_LEGALITY_NOTE}.`;
  } else if (modelOnly.length || otherConditional.length) {
    const [prefix, prefixCode] = HEADER_PREFIX[view?.hold?.code] ?? ["HOLD", "HOLD"];
    code = prefixCode;
    const parts = [`${prefix} — no move is ready for Yahoo confirmation.`];
    if (modelOnly.length) {
      const dates = [...new Set(modelOnly.flatMap((card) => card.impact?.incompleteDates ?? []))].sort();
      parts.push(`${modelOnly.length} model-supported move${modelOnly.length === 1 ? " is" : "s are"} conditional`
        + (dates.length ? `: lineup impact unverified for ${dates.map((date) => formatFantasyDate(date)).join("; ")}.` : ": lineup impact unverified."));
    }
    if (otherConditional.length) parts.push(`${otherConditional.length} other move${otherConditional.length === 1 ? " needs" : "s need"} a Yahoo or evidence check.`);
    notice = parts.join(" ");
  } else {
    const [prefix, prefixCode] = HEADER_PREFIX[view?.hold?.code] ?? ["HOLD", "HOLD"];
    code = prefixCode;
    notice = `${prefix} — ${view?.hold?.text ?? "No supported positive move for this window."}`;
  }
  let acquisitionLine;
  if (!acquisition || !acquisition.verified) {
    // Fix Round 2 S-7: ONE line (the separate "Moves are NOT ACTIONABLE" box is not repeated beside it).
    acquisitionLine = `${ACQ_NEED_VERIFICATION} — moves are NOT ACTIONABLE until the weekly add count is verified in Yahoo.`;
  } else {
    const tail = acquisition.limitReached ? "no adds remain this week; moves are NOT ACTIONABLE" : code === "READY" ? "using 1 add now is supported" : "keeping adds preserves flexibility";
    const where = [acquisition.week === null ? null : `Yahoo week ${acquisition.week}`, `as of ${acquisition.asOf}`].filter(Boolean).join(", ");
    acquisitionLine = `Acquisitions: ${acquisition.used ?? "?"} of ${acquisition.limit ?? "?"} used · ${acquisition.remaining} remaining (${where}) — ${tail}`;
  }
  return { code, notice, acquisitionLine };
}

// --- Today's Action Center ----------------------------------------------------------------------------------------
const INJURED = new Set(["O", "OUT", "INJ"]);
const isInjured = (status) => INJURED.has(String(status ?? "").trim().toUpperCase());
const isInjurySlot = (slot) => ["IL", "IL+"].includes(normalizeSlot(slot) ?? "");

function lineupCard({ lineup = {}, today, rosterPlayers = [], rosterChanged = false }) {
  // Fix Round 3b QA-F1: the roster-changed flag forces BLOCKED in every lineup state (unavailable, failed, other date,
  // incomplete, loaded), consistent with the waiver/IL cards and Best Moves.
  const verify = (reason, readiness = "CONDITIONAL") => {
    const blocked = rosterChanged ? decisionReadiness(null, {}, true) : null;
    return { kind: "LINEUP", id: "lineup", action: "VERIFY LINEUP", players: [],
      impact: { starts: "Usable starts not verified", fp: FP_NOT_ESTIMABLE_TEXT }, reason,
      readiness: blocked ?? { code: readiness, label: DECISION_LABELS[readiness], reason },
      next: rosterChanged ? "Reconcile your roster, then verify today's lineup in Yahoo" : "Verify today's lineup in Yahoo" };
  };
  const data = lineup?.data ?? null;
  if (!data) {
    // Fix Round 2 S-1: one plain sentence on the card face; the raw backend text is only in the technical details.
    if (lineup?.failure || lineup?.error) {
      const summary = lineupFailureSummary(lineup.failure ?? null, lineup.error ?? null);
      return { ...verify(summary.reason), technical: summary.technical };
    }
    return verify(lineup?.loading ? "Today's lineup is still loading." : "Today's lineup is not loaded.");
  }
  if (data.fantasy_date !== today) return verify(`The loaded lineup is for ${formatFantasyDate(data.fantasy_date)}, not today (Pacific).`);
  if (data.optimization_status === "INCOMPLETE") return verify("Required schedule, status or identity evidence is unknown for today.");
  if (rosterChanged) return verify("Your Yahoo roster changed since the saved import; reconcile it before changing the lineup.", "BLOCKED");
  const diff = savedVsRecommended(rosterPlayers ?? [], data.recommended_starters ?? [], data.recommended_bench ?? []);
  const changes = ["START", "MOVE", "BENCH"].flatMap((code) => diff.filter((row) => row.change === code));
  const unknown = diff.filter((row) => row.change === "UNKNOWN");
  const starts = isNum(data.known_playable_starts) ? `${data.known_playable_starts} known usable start(s) today` : "Usable starts not reported";
  if (!changes.length) {
    if (unknown.length || !diff.length) return verify(`${unknown.length || "Some"} player(s) have no saved Yahoo slot to compare; check in Yahoo.`);
    const reason = "Saved Yahoo slots match the optimized lineup.";
    return { kind: "LINEUP", id: "lineup", action: "LINEUP SET — no changes needed", players: [], impact: { starts, fp: FP_NOT_ESTIMABLE_TEXT }, reason,
      readiness: { code: "HOLD", label: DECISION_LABELS.HOLD, reason }, next: "Re-check before tip-off" };
  }
  const first = changes[0];
  const action = first.change === "START" ? `START ${first.player_name}` : first.change === "MOVE" ? `MOVE ${first.player_name} to ${first.recommended_slot}`
    : `BENCH ${first.player_name}`;
  const what = first.change === "BENCH" ? `Saved in ${first.saved_slot}; the optimized lineup benches him.`
    : `Saved in ${first.saved_slot}; the optimized lineup uses ${first.recommended_slot}.`;
  const more = changes.length > 1 ? ` ${changes.length - 1} more lineup change(s) are in MY ROSTER.` : "";
  const exact = data.optimization_status === "EXACT";
  const readiness = exact ? { code: "READY", label: DECISION_LABELS.READY, reason: `Lineup inputs verified for today; ${YAHOO_LEGALITY_NOTE}.` }
    : { code: "CONDITIONAL", label: DECISION_LABELS.CONDITIONAL, reason: "QUALIFIED lineup: some inputs carry stated uncertainty." };
  return { kind: "LINEUP", id: "lineup", action, players: changes.map((row) => row.player_name), impact: { starts, fp: FP_NOT_ESTIMABLE_TEXT },
    reason: `${what}${more}`, readiness, next: "Confirm in Yahoo" };
}

const NEXT_BY_CATEGORY = { A: "Confirm in Yahoo", U: "Verify the lineup impact before acting", H: "Verify transaction eligibility in Yahoo",
  B: "Verify the evidence before acting", C: "Resolve the blocker first" };

const NOT_EVALUATED_NEXT = { ENGINE_COULD_NOT_EVALUATE: "Refresh Yahoo, then recheck Best Moves", API_FAILED: "Use RECALCULATE, then recheck Best Moves" };
// Fix Round 4 R1: no-move codes where pairs exist but need Yahoo verification, or no verified add could be formed. Neither is
// "no move needed": CONDITIONAL (verify) with a concrete next step.
const VERIFY_NO_MOVE = {
  YAHOO_CHECK_REQUIRED: { action: "VERIFY IN YAHOO", starts: "Not verified", next: "Verify transaction eligibility in Yahoo, then recheck Best Moves" },
  NO_VERIFIED_AVAILABLE_PLAYERS: { action: "NO VERIFIED ADDS", starts: "Not verified", next: "Recheck after the next Yahoo player refresh" },
};
// Fix Round 4 R3: Best Moves header prefix per structured no-move code (HOLD only when pairs were evaluated and none qualified).
const HEADER_PREFIX = { ENGINE_COULD_NOT_EVALUATE: ["NOT EVALUATED", "BLOCKED"], API_FAILED: ["NOT EVALUATED", "BLOCKED"],
  YAHOO_CHECK_REQUIRED: ["VERIFY IN YAHOO", "CONDITIONAL"], NO_VERIFIED_AVAILABLE_PLAYERS: ["NO VERIFIED ADDS", "CONDITIONAL"] };

function waiverCard({ rows = [], scenarios = {}, acquisition = null, rosterChanged = false, noMove = null }) {
  const row = (rows ?? []).find((item) => item.category === "A") ?? (rows ?? []).find((item) => item.category === "U") ?? null;
  if (!row) {
    const readiness = decisionReadiness(null, {}, rosterChanged);
    const reason = firstSentences(displayText(noMove?.text), 1) || "No supported positive move for this window.";
    // Fix Round 3 DQ-3: from the structured noMoveReason code — pairs were NOT evaluated (engine/capacity/evidence, or the
    // waiver read failed), so "HOLD ROSTER / No move needed now" would overstate what is known.
    const notEvaluated = NOT_EVALUATED_NEXT[noMove?.code];
    if (notEvaluated && !rosterChanged) {
      return { kind: "WAIVER MOVE", id: "waiver", action: "MOVES NOT EVALUATED", players: [], impact: { starts: "Not evaluated", fp: FP_NOT_ESTIMABLE_TEXT }, reason,
        readiness: { code: "BLOCKED", label: DECISION_LABELS.BLOCKED, reason }, next: notEvaluated };
    }
    const verifyCase = VERIFY_NO_MOVE[noMove?.code];
    if (verifyCase && !rosterChanged) {
      return { kind: "WAIVER MOVE", id: "waiver", action: verifyCase.action, players: [], impact: { starts: verifyCase.starts, fp: FP_NOT_ESTIMABLE_TEXT }, reason,
        readiness: { code: "CONDITIONAL", label: DECISION_LABELS.CONDITIONAL, reason }, next: verifyCase.next };
    }
    return { kind: "WAIVER MOVE", id: "waiver", action: "HOLD ROSTER", players: [], impact: { starts: "No change", fp: FP_NOT_ESTIMABLE_TEXT }, reason,
      readiness: rosterChanged ? readiness : { ...readiness, reason }, next: rosterChanged ? "Reconcile your roster" : "No move needed now" };
  }
  const readiness = decisionReadiness(row, gateFor(row, acquisition), rosterChanged);
  const impact = impactComparison(scenarioOf(scenarios, row));
  return { kind: "WAIVER MOVE", id: "waiver", action: `ADD ${row.add_name} / DROP ${row.drop_name}`, players: [row.add_name, row.drop_name],
    impact: { starts: impact.complete ? `${impact.starts.text} usable start(s)` : impact.starts.text, fp: impact.fp.text },
    // Fix Round 1 UX-5: a compact summary of the move detailed in BEST MOVES THIS WEEK (the backend reason / index text is not repeated).
    reason: readiness.reason, readiness, summary: true, link: "See Best Moves this week",
    next: readiness.code === "BLOCKED" ? NEXT_BY_CATEGORY.C : NEXT_BY_CATEGORY[row.category] ?? NEXT_BY_CATEGORY.B };
}

// Fix Round 1 UX-1: names come from the saved Yahoo roster (player_name; `name` accepted for older shapes). A missing name
// stays explicit ("Unnamed roster entry <id>"), never the generic word "player".
const rosterName = (row) => {
  const value = String(row?.player_name ?? row?.name ?? "").trim();
  return value || `Unnamed roster entry ${normalizeId(row?.id ?? row?.player_id) ?? "?"}`;
};
const joinNames = (items) => items.length <= 1 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;

function ilCard({ holdoverRows = [], rosterPlayers = [], capacity = null, rosterChanged = false }) {
  const make = (names, reason, next) => ({ kind: "INJURY / IL", id: "il",
    action: `REVIEW IL: ${names[0]}${names.length > 1 ? ` +${names.length - 1} more` : ""}`, players: names,
    impact: { starts: "Usable starts depend on the IL decision", fp: FP_NOT_ESTIMABLE_TEXT }, reason,
    readiness: rosterChanged ? decisionReadiness(null, {}, true) : { code: "CONDITIONAL", label: DECISION_LABELS.CONDITIONAL, reason: "Nothing is moved automatically." },
    next });
  const players = Array.isArray(rosterPlayers) ? rosterPlayers : [];
  const byId = (id) => players.find((row) => normalizeId(row?.id ?? row?.player_id) === normalizeId(id)) ?? null;
  const holdovers = (holdoverRows ?? []).filter((row) => row?.holdover);
  if (holdovers.length) {
    const names = holdovers.map((row) => String(row.player_name ?? "").trim() || rosterName(byId(row.player_id) ?? { id: row.player_id }));
    const first = holdovers[0];
    const reason = holdovers.length === 1
      ? `${names[0]} is in ${first.slot ?? "an IL slot"} as a possible IL holdover; IL eligibility is not verified.`
      : `${joinNames(names)} are in IL slots as possible IL holdovers; IL eligibility is not verified.`;
    return make(names, reason, "Verify IL eligibility in Yahoo");
  }
  const starters = players.filter((row) => isStartingSlot(row?.roster_position) && !isInjurySlot(row?.roster_position) && isInjured(row?.status));
  if (starters.length) {
    const names = starters.map(rosterName);
    const reason = starters.length === 1
      ? `${names[0]} is listed ${String(starters[0].status).trim()} in a starting slot (${starters[0].roster_position}).`
      : `${joinNames(starters.map((row) => `${rosterName(row)} (${row.roster_position})`))} are listed `
        + `${[...new Set(starters.map((row) => String(row.status).trim()))].join("/")} in starting slots.`;
    return make(names, reason, starters.length === 1 ? "Verify the status and slot in Yahoo" : "Verify each status and slot in Yahoo");
  }
  const outside = Array.isArray(capacity?.injured_players_outside_injury_slots) ? capacity.injured_players_outside_injury_slots : [];
  if (isNum(capacity?.open_injury_slots) && capacity.open_injury_slots > 0 && outside.length) {
    const rowsOut = outside.map((id) => byId(id) ?? { id });
    const names = rowsOut.map(rosterName);
    const first = rowsOut[0];
    return make(names, `An IL slot is open and ${names[0]}${first?.status ? ` (${first.status})` : ""} is in an active roster spot.`, "Verify IL eligibility in Yahoo");
  }
  const healthy = players.filter((row) => isInjurySlot(row?.roster_position) && !String(row?.status ?? "").trim());
  if (healthy.length) {
    const names = healthy.map(rosterName);
    return make(names, `${names[0]} is in ${healthy[0].roster_position} with no Yahoo injury designation.`, "Verify IL eligibility in Yahoo");
  }
  return null;
}

/** At most 3 cards (LINEUP, WAIVER MOVE, INJURY / IL), each only when the data supports it. */
export function actionCenterCards(input = {}) {
  return [lineupCard(input), waiverCard(input), ilCard(input)].filter(Boolean).slice(0, 3);
}

// --- Weekly opportunities -----------------------------------------------------------------------------------------
function opportunityGroup(id, label, plan, dates) {
  const days = Array.isArray(plan?.days) ? plan.days : [];
  const summary = opportunitySummary(days, dates);
  if (!summary.days) {
    return { id, label, dates, usableStarts: "unknown", confirmedOpen: "unknown", unresolvedOpen: "unknown", benchConflicts: "unknown",
      incomplete: summary.gaps, incompleteCount: summary.gaps.length, partial: true };
  }
  const partial = summary.gaps.length > 0;
  const known = partial ? " known" : "";
  const names = new Set(summary.bench_conflicts.map((item) => item.player_name).filter(Boolean));
  // Fix Round 3 DQ-7: an open-slot count missing on any window day is unknown, never summed as 0.
  const inWindow = days.filter((day) => dates.includes(day.fantasy_date));
  const counted = (key) => inWindow.every((day) => isNum(day[key]));
  return { id, label, dates, usableStarts: `${summary.usable_starts} usable start(s)${known}`,
    confirmedOpen: counted("confirmed_open_slot_count") ? `${summary.confirmed_open}${known}` : "unknown",
    unresolvedOpen: counted("unresolved_open_slot_count") ? String(summary.unresolved_open) : "unknown", benchConflicts: `${names.size} player(s)${known}`, incomplete: summary.gaps,
    incompleteCount: summary.gaps.length, partial };
}

/** TODAY / (REST OF YAHOO WEEK only when verified matchup dates exist) / NEXT 7 DAYS rolling. */
export function weeklyOpportunitiesView(plan, { today, yahooWeekDates = null } = {}) {
  const groups = [opportunityGroup("TODAY", "TODAY", plan, [today])];
  if (Array.isArray(yahooWeekDates) && yahooWeekDates.length) {
    groups.push(opportunityGroup("YAHOO_WEEK", "REST OF YAHOO WEEK", plan, yahooWeekDates.filter((date) => date >= today)));
  }
  const next7 = Array.from({ length: 7 }, (_, index) => shiftDate(today, index));
  groups.push(opportunityGroup("NEXT_7", ROLLING_WEEK_LABEL, plan, next7));
  return { groups, note: "Missing evidence is shown as unknown, never as zero; completed dates are not counted." };
}

// --- MY ROSTER ----------------------------------------------------------------------------------------------------
/** Whether a lineup slot fits a player's listed positions (unknown positions never fit). */
export function slotFits(slot, positions) {
  const value = normalizeSlot(slot);
  const list = (Array.isArray(positions) ? positions : []).map((item) => normalizeSlot(item)).filter(Boolean);
  if (!value || !list.length) return false;
  if (value === "BN") return true;
  if (value === "UTIL") return true;
  if (list.includes(value)) return true;
  if (value === "G") return list.some((item) => item === "PG" || item === "SG");
  if (value === "F") return list.some((item) => item === "SF" || item === "PF");
  return false;
}

const CHANGE_REASON = { START: "Saved on the bench; start in Yahoo.", MOVE: "Move to this slot in Yahoo.", SAME: "Already in this slot.",
  BENCH: "Bench in Yahoo.", UNKNOWN: "Saved slot not known; compare in Yahoo." };
const NO_DESIGNATION = "No Yahoo designation in the saved roster";
const TODAY_ORDER = { START: 0, BENCH: 1, HOLD: 2, VERIFY: 3 };

export function rosterRowsView({ rows = [], lineup = null, today = null, rosterChanged = false } = {}) {
  const assignments = new Map([...(lineup?.recommended_starters ?? []), ...(lineup?.recommended_bench ?? [])].map((row) => [normalizeId(row.player_id), row]));
  const dateNote = lineup && today && lineup.fantasy_date !== today ? ` (for ${formatFantasyDate(lineup.fantasy_date)})` : "";
  return (rows ?? []).map((row) => {
    const id = normalizeId(row.player_id);
    const assignment = assignments.get(id) ?? null;
    const positions = Array.isArray(assignment?.eligible_positions) ? assignment.eligible_positions
      : String(row.positions ?? "").split(/,\s*/).filter((item) => item && item !== "Unknown");
    const slot = normalizeSlot(row.recommended_slot ?? assignment?.slot ?? null);
    let today_ = null;
    if (row.saved_only || !lineup) today_ = { code: "VERIFY", text: "VERIFY", reason: "Today's lineup is not available; check in Yahoo." };
    else if (lineup.optimization_status === "INCOMPLETE") today_ = { code: "VERIFY", text: "VERIFY", reason: "Required evidence is unknown for this date." };
    else if (!slot) today_ = { code: "VERIFY", text: "VERIFY", reason: "No slot reported for this player." };
    else if (isInjurySlot(slot)) today_ = { code: "HOLD", text: `HOLD · ${slot}`, reason: "In an injury slot; no start from this slot." };
    else if (slot === "BN") today_ = { code: "BENCH", text: "BENCH", reason: CHANGE_REASON[row.change] ?? CHANGE_REASON.UNKNOWN };
    else if (!slotFits(slot, positions)) today_ = { code: "VERIFY", text: "VERIFY", reason: "The slot does not match the listed positions; check in Yahoo." };
    else today_ = { code: "START", text: `START · ${slot}`, reason: CHANGE_REASON[row.change] ?? CHANGE_REASON.UNKNOWN };
    if (dateNote && today_.code !== "VERIFY") today_ = { ...today_, reason: `${today_.reason}${dateNote}` };
    if (rosterChanged) today_ = { ...today_, reason: `${today_.reason} Saved roster reported changed; verify in Yahoo.` };
    const usable = isNum(row.usable_starts) ? row.usable_starts : null;
    // Fix Round 3 DQ-7: a missing unknown_days count is unknown completeness, never 0 unknown days.
    const unknownDays = isNum(row.unknown_days) ? row.unknown_days : null;
    const weekly = usable === null || unknownDays === null || (unknownDays > 0 && usable === 0) ? "unknown"
      : unknownDays > 0 ? `${usable} usable start(s) known (+${unknownDays} day(s) unknown)` : `${usable} usable start(s)`;
    // Fix Round 1 UX-7a: a listed team game whose participation is not established gets a short badge; the full text is in the details.
    const note = row.schedule_explanation?.inline ?? null;
    return { ...row, today: today_, today_sort: TODAY_ORDER[today_.code] ?? 9, weekly, weekly_sort: weekly === "unknown" ? null : usable,
      next_game_badge: note ? "NOT CONFIRMED" : null, next_game_note: note,
      status: row.status ?? "Status unknown",
      // Fix Round 2 S-4: a short STATUS label; the full sentence stays in status_full (title / screen-reader text).
      status_label: row.status === NO_DESIGNATION ? "No designation" : row.status ?? "Status unknown",
      status_full: row.status === NO_DESIGNATION ? NO_DESIGNATION : null, next_game: row.next_game ?? "Not loaded", protection: row.protection ?? "UNDECIDED",
      positions: row.positions ?? (positions.join(", ") || "Unknown") };
  });
}

/** Fix Round 1 UX-7d: the VERIFY reason shared by every VERIFY row (stated once above the table), else null. */
export function sharedTodayReason(rows) {
  const verify = (rows ?? []).filter((row) => row?.today?.code === "VERIFY");
  if (!verify.length || verify.length !== (rows ?? []).length) return null;
  const reasons = new Set(verify.map((row) => row.today.reason));
  return reasons.size === 1 ? [...reasons][0] : null;
}

export function filterRosterView(rows, query = "") {
  const needle = String(query ?? "").trim().toLowerCase();
  return (rows ?? []).filter((row) => !needle || String(row.player_name ?? "").toLowerCase().includes(needle));
}
