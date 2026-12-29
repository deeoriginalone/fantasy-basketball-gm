// V2.3.3 Phase M — pure helpers for the compact LEARNING FROM MISTAKES summary inside MODEL PERFORMANCE on /matchup.
// Read-only: the summary is produced offline (learning-summary CLI), verified by its sha256 on the server and only
// displayed here. Nothing in this module changes a recommendation, a model, a lineup or a transaction.
// A value is shown as a number only when its item carries an allowed evidence label other than INSUFFICIENT EVIDENCE.

export const LEARNING_SUMMARY_PATH = "/api/v1/learning/learning-summary";
export const LEARNING_SCHEMA = "v233-learning-summary-1";
export const LEARNING_LABELS = Object.freeze(["HISTORICAL BACKTEST", "GENUINE PREGAME", "SHADOW PREDICTION",
  "SYNTHETIC TEST", "INSUFFICIENT EVIDENCE"]);
export const NO_LIVE = "NO LIVE PREDICTIONS RECORDED";
export const DECISION_NOT_VERIFIABLE = "DECISION LEARNING NOT YET VERIFIABLE";
export const INSUFFICIENT = "INSUFFICIENT EVIDENCE";

export const COMPACT_ITEMS = Object.freeze([
  { key: "active_champion", title: "ACTIVE CHAMPION" },
  { key: "last_evaluation", title: "LAST EVALUATION" },
  { key: "predictions_evaluated", title: "PREDICTIONS EVALUATED" },
  { key: "recent_prediction_error", title: "RECENT PREDICTION ERROR" },
  { key: "recurring_error_patterns", title: "RECURRING ERROR PATTERNS" },
  { key: "challenger_status", title: "CHALLENGER STATUS" },
  { key: "learning_experiments", title: "LEARNING EXPERIMENTS" },
  { key: "decision_outcome_coverage", title: "DECISION OUTCOME COVERAGE" },
]);

const SHA = /^[0-9a-f]{64}$/;
const isObject = (value) => typeof value === "object" && value !== null && !Array.isArray(value);

/** Client-side shape check (the server already verified the checksum); anything unexpected fails closed. */
export function summaryProblem(summary) {
  if (!isObject(summary)) return "summary missing";
  if (summary.schema !== LEARNING_SCHEMA) return "unknown summary schema";
  if (typeof summary.sha256 !== "string" || !SHA.test(summary.sha256)) return "summary checksum missing";
  if (!isObject(summary.compact)) return "compact summary missing";
  for (const { key } of COMPACT_ITEMS) {
    const item = summary.compact[key];
    if (!isObject(item)) return `compact item ${key} missing`;
    if (!LEARNING_LABELS.includes(item.label)) return `compact item ${key} has an unknown label`;
    if (typeof item.text !== "string") return `compact item ${key} has no text`;
  }
  if (!isObject(summary.live_predictions)) return "live prediction status missing";
  return detailsProblem(summary.details);
}

// Fix Round 1 (Guardian F2): the details block is type-checked too (the server validates the same shape).
const finite = (value) => typeof value === "number" && Number.isFinite(value);
const finiteOrNull = (value) => value === null || value === undefined || finite(value);
const count = (value) => Number.isInteger(value) && value >= 0;
const text = (value) => typeof value === "string";
const textOrNull = (value) => value === null || value === undefined || typeof value === "string";
const rowsOk = (rows, check) => Array.isArray(rows) && rows.every((row) => isObject(row) && check(row));

/** Problem with the details block, or null. Any non-conforming value fails closed (INSUFFICIENT EVIDENCE). */
export function detailsProblem(details) {
  if (!isObject(details)) return "details missing";
  if (!rowsOk(details.model_errors, (r) => text(r.model) && count(r.n) && finite(r.mae) && finiteOrNull(r.rmse) && finite(r.bias))) {
    return "details.model_errors malformed";
  }
  if (!rowsOk(details.error_patterns, (r) => text(r.model) && text(r.dimension) && text(r.value) && text(r.label)
      && count(r.n) && finiteOrNull(r.bias))) {
    return "details.error_patterns malformed";
  }
  if (!rowsOk(details.experiment_results, (r) => text(r.id) && textOrNull(r.hypothesis) && textOrNull(r.reason)
      && finiteOrNull(r.mae_difference) && (r.mae_difference_ci === null || r.mae_difference_ci === undefined
        || (Array.isArray(r.mae_difference_ci) && r.mae_difference_ci.length === 2 && r.mae_difference_ci.every(finite))))) {
    return "details.experiment_results malformed";
  }
  if (!Array.isArray(details.unavailable_dimensions) || !details.unavailable_dimensions.every(text)) {
    return "details.unavailable_dimensions malformed";
  }
  return null;
}

/** Normalise any server response (or failure) into {status, reason, summary}; never throws. */
export function normaliseResponse(body) {
  if (!isObject(body)) return { status: INSUFFICIENT, reason: "learning summary response was not an object", summary: null };
  if (body.status === "NOT CONFIGURED") return { status: "NOT CONFIGURED", reason: String(body.reason ?? ""), summary: null };
  if (body.status !== "AVAILABLE") return { status: INSUFFICIENT, reason: String(body.reason ?? "learning summary unavailable"), summary: null };
  const problem = summaryProblem(body.summary);
  if (problem) return { status: INSUFFICIENT, reason: `learning summary rejected: ${problem}`, summary: null };
  return { status: "AVAILABLE", reason: String(body.reason ?? ""), summary: body.summary };
}

/** Read-only GET of the offline learning summary (same relative-path convention as api.ts). */
export async function fetchLearningSummary(signal, fetchImpl = globalThis.fetch, timeoutMs = 30_000) {
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener("abort", abort, { once: true });
  }
  const timer = globalThis.setTimeout(abort, timeoutMs);
  try {
    const response = await fetchImpl(LEARNING_SUMMARY_PATH, { method: "GET", signal: controller.signal });
    if (!response.ok) return { status: INSUFFICIENT, reason: `learning summary request failed (HTTP ${response.status})`, summary: null };
    let body;
    try { body = JSON.parse(await response.text()); } catch { return { status: INSUFFICIENT, reason: "learning summary was not valid JSON", summary: null }; }
    return normaliseResponse(body);
  } catch {
    if (signal?.aborted) throw new Error("cancelled");
    return { status: INSUFFICIENT, reason: "learning summary could not be loaded", summary: null };
  } finally {
    globalThis.clearTimeout(timer);
    signal?.removeEventListener("abort", abort);
  }
}

/** Compact item text: INSUFFICIENT EVIDENCE items never show a number, only words. */
export function compactText(item) {
  if (!isObject(item) || !LEARNING_LABELS.includes(item.label)) return INSUFFICIENT;
  return typeof item.text === "string" && item.text ? item.text : INSUFFICIENT;
}

// Fix Round 1 (QA-F8): the compact PREDICTIONS EVALUATED text carries replay counts and, after "; genuine pregame: ",
// the genuine counts. Each part is shown under its own label - genuine counts never sit under HISTORICAL BACKTEST, and
// they are GENUINE PREGAME only in a summary whose synthetic flag is the boolean false.
const GENUINE_PART = "; genuine pregame: ";
export function compactParts(item, synthetic) {
  const whole = compactText(item);
  if (whole === INSUFFICIENT && !(isObject(item) && item.text === INSUFFICIENT)) return [{ text: INSUFFICIENT, label: INSUFFICIENT }];
  const at = whole.indexOf(GENUINE_PART);
  if (at < 0) return [{ text: whole, label: item.label }];
  return [{ text: whole.slice(0, at), label: item.label },
    { text: whole.slice(at + 2), label: synthetic === false ? "GENUINE PREGAME" : "SYNTHETIC TEST" }];
}

/** Live (genuine pregame) status line. Pending outcomes are "recorded", never "evaluated". */
export function liveStatusText(live) {
  if (!isObject(live)) return NO_LIVE;
  const recorded = Number.isInteger(live.genuine_recorded) ? live.genuine_recorded : 0;
  const evaluated = Number.isInteger(live.genuine_evaluated) ? live.genuine_evaluated : 0;
  if (recorded <= 0) return NO_LIVE;
  if (evaluated <= 0) {
    return `NO LIVE PREDICTIONS EVALUATED YET — ${recorded} GENUINE PREGAME predictions recorded before tipoff; outcomes pending`;
  }
  return `${evaluated} of ${recorded} GENUINE PREGAME predictions evaluated`;
}

// V2.3.3.1 Phase J (§15): genuine pregame prediction counts from the approved store's evaluation block.
export const GENUINE_ZERO_EVALUATED = "0 GENUINE PREDICTIONS EVALUATED";
const GENUINE_ROW_TITLES = ["PREDICTIONS RECORDED", "PREDICTIONS EVALUATED", "PREDICTIONS PENDING"];

/** Rows for PREDICTIONS RECORDED / EVALUATED / PENDING (+ EXCLUDED / PARTICIPATION ONLY when non-zero). The counts
 * must be non-negative integers that add up to the recorded total and agree with the evaluated text, and the block
 * must name its store; anything else shows INSUFFICIENT EVIDENCE words only (never a number). Never throws. */
export function genuineCountsView(live, synthetic = false) {
  const unavailable = { available: false, label: INSUFFICIENT, headline: INSUFFICIENT, storeId: null, cutoff: null,
    rows: GENUINE_ROW_TITLES.map((title) => ({ title, text: INSUFFICIENT })) };
  // V2.3.3.1 Fix Round 1 (QA-L2): a synthetic summary, or a live block not itself labelled GENUINE PREGAME,
  // never renders genuine counts.
  if (synthetic !== false || !isObject(live) || live.label !== "GENUINE PREGAME") return unavailable;
  const recorded = live.genuine_recorded;
  const evaluated = live.genuine_evaluated;
  const pending = live.genuine_pending;
  const excluded = live.genuine_excluded;
  const participation = live.genuine_participation_only;
  if (![recorded, evaluated, pending, excluded, participation].every(count)) return unavailable;
  if (evaluated + pending + excluded + participation !== recorded) return unavailable;
  if (live.evaluated_text !== `${evaluated} GENUINE PREDICTIONS EVALUATED` || !text(live.headline)) return unavailable;
  const evaluation = live.evaluation;
  if (!isObject(evaluation) || !text(evaluation.store_id) || evaluation.label !== "GENUINE PREGAME") return unavailable;
  const rows = [
    { title: "PREDICTIONS RECORDED", text: `${recorded} GENUINE PREGAME` },
    { title: "PREDICTIONS EVALUATED", text: `${evaluated} GENUINE PREDICTIONS EVALUATED` },
    { title: "PREDICTIONS PENDING", text: `${pending} awaiting final NBA results` },
  ];
  if (excluded > 0) rows.push({ title: "PREDICTIONS EXCLUDED", text: `${excluded} excluded (reason recorded per prediction)` });
  if (participation > 0) rows.push({ title: "PARTICIPATION ONLY", text: `${participation} did not play (no production error)` });
  return { available: true, label: "GENUINE PREGAME", headline: live.headline, storeId: evaluation.store_id,
    cutoff: text(evaluation.evaluation_cutoff) ? evaluation.evaluation_cutoff : null, rows };
}

// V2.3.3.2 Phase K: HISTORICAL BACKTEST / GENUINE PREGAME EVALUATION / SHADOW MODEL COMPARISON. The genuine counts
// must equal the live evaluation block; no accuracy is shown before any genuine prediction is evaluated; no section
// ever claims a promotion. Anything malformed renders INSUFFICIENT EVIDENCE words only (never throws).
const SECTION_TITLES = ["HISTORICAL BACKTEST", "GENUINE PREGAME EVALUATION", "SHADOW MODEL COMPARISON"];
const DETAIL_COUNTS = ["recorded", "evaluated", "pending", "excluded", "participation_only"];
const NO_ACCURACY = "not available — 0 genuine predictions evaluated";
const DATE_ONLY = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;
// V2.3.3.2 Fix Round 1 (Guardian G-L1): EXACT allowlists, mirrored from the backend learning_summary constants
// (CHAMPION_STATUSES / SHADOW_PROMOTIONS, themselves equal to the engine constants).
export const CHAMPION_STATUSES = Object.freeze(["KEEP CHAMPION - PROMOTION NOT JUSTIFIED",
  "KEEP CHAMPION - PROMOTION PENDING DECISION VALIDATION"]);
export const SHADOW_PROMOTIONS = Object.freeze(["NONE - promotion is an explicit owner action"]);
// Fix Round 1 (DQ L4 / Guardian G-M2): sync freshness is valid only as assessed and until it expires.
const FRESHNESS_STATES = ["FRESH", "STALE", "SOURCE FRESHNESS UNVERIFIED"];
const FRESHNESS_FIELDS = ["state", "as_of", "assessed_at", "expires_at", "outcome_data_predates_tipoffs", "label"];
const instantMs = (value) => (text(value) ? Date.parse(value) : Number.NaN);

function freshnessOk(fresh) {
  if (!isObject(fresh) || Object.keys(fresh).length !== FRESHNESS_FIELDS.length) return false;
  if (!FRESHNESS_FIELDS.every((k) => Object.prototype.hasOwnProperty.call(fresh, k))) return false;
  if (!FRESHNESS_STATES.includes(fresh.state) || !text(fresh.label) || !fresh.label.startsWith("SYNC FRESHNESS")) return false;
  if (typeof fresh.outcome_data_predates_tipoffs !== "boolean"
    || fresh.outcome_data_predates_tipoffs !== fresh.label.includes("predates")) return false;
  if (!textOrNull(fresh.as_of) || !textOrNull(fresh.expires_at) || !Number.isFinite(instantMs(fresh.assessed_at))) return false;
  if (fresh.as_of !== null && !Number.isFinite(instantMs(fresh.as_of))) return false;
  if (fresh.expires_at !== null && !Number.isFinite(instantMs(fresh.expires_at))) return false;
  return !(fresh.state === "FRESH" && fresh.expires_at === null);
}

/** Never a bare FRESH: the statement is qualified by its assessment instant and lapses at expires_at. */
export function freshnessText(fresh, now = Date.now()) {
  const at = typeof now === "number" && Number.isFinite(now) ? now : Number.NaN;
  const expires = instantMs(fresh.expires_at);
  if (!Number.isFinite(at) || (Number.isFinite(expires) && at >= expires) || (fresh.expires_at === null && fresh.state !== "STALE"
    && fresh.state !== "SOURCE FRESHNESS UNVERIFIED")) {
    return `SYNC FRESHNESS EXPIRED${fresh.expires_at ? ` at ${fresh.expires_at}` : ""} — oldest sync ${fresh.as_of ?? "unknown"}; re-assessment required`;
  }
  return `${fresh.label} · ${fresh.state} AS ASSESSED AT ${fresh.assessed_at} (oldest sync ${fresh.as_of ?? "unknown"}`
    + `${fresh.expires_at ? `; lapses ${fresh.expires_at}` : ""})`;
}

function evaluationDetailOk(summary) {
  const detail = summary.evaluation_detail;
  const live = summary.live_predictions;
  if (summary.synthetic !== false || !isObject(detail) || !isObject(live) || live.label !== "GENUINE PREGAME") return false;
  if (!isObject(live.evaluation) || live.evaluation.label !== "GENUINE PREGAME") return false;
  const { historical_backtest: hist, genuine, shadow } = detail;
  if (!text(detail.evaluation_version) || !detail.evaluation_version.trim()) return false;
  if (!isObject(hist) || !isObject(genuine) || !isObject(shadow)) return false;
  if (hist.label !== "HISTORICAL BACKTEST" || !finite(hist.champion_mae) || !text(hist.note)) return false;
  if (genuine.label !== "GENUINE PREGAME" || shadow.label !== "SHADOW PREDICTION") return false;
  const liveKey = { recorded: "genuine_recorded", evaluated: "genuine_evaluated", pending: "genuine_pending",
    excluded: "genuine_excluded", participation_only: "genuine_participation_only" };
  if (!DETAIL_COUNTS.every((k) => count(genuine[k]) && genuine[k] === live[liveKey[k]])) return false;
  // Fix Round 1 (QA-F6): the genuine counts must add up to recorded (mirrors the backend validator).
  if (genuine.evaluated + genuine.pending + genuine.excluded + genuine.participation_only !== genuine.recorded) return false;
  if (genuine.evaluated === 0) {
    if (["mae", "bias", "last_evaluated_game_date"].some((k) => genuine[k] !== null && genuine[k] !== undefined)) return false;
  } else if (!finite(genuine.mae) || !finite(genuine.bias) || !text(genuine.last_evaluated_game_date)
    || !DATE_ONLY.test(genuine.last_evaluated_game_date)) return false;
  if (!freshnessOk(genuine.source_freshness)) return false;
  if (!CHAMPION_STATUSES.includes(genuine.champion_status)) return false;
  if (!DETAIL_COUNTS.every((k) => count(shadow[k])) || shadow.recorded !== live.shadow_recorded) return false;
  if (shadow.evaluated + shadow.pending + shadow.excluded + shadow.participation_only !== shadow.recorded) return false;
  return text(shadow.comparison_status) && SHADOW_PROMOTIONS.includes(shadow.promotion);
}

export function evaluationSectionsView(summary, now = Date.now()) {
  const present = isObject(summary) && Object.prototype.hasOwnProperty.call(summary, "evaluation_detail");
  const unavailable = { available: false, present,
    sections: SECTION_TITLES.map((title) => ({ title, label: INSUFFICIENT, headline: INSUFFICIENT, rows: [] })) };
  try {
    if (!present || !evaluationDetailOk(summary)) return unavailable;
  } catch {
    return unavailable;
  }
  const { historical_backtest: hist, genuine, shadow } = summary.evaluation_detail;
  const fp = (value) => `${value.toFixed(2)} FP`;
  const counts = (block) => [["RECORDED", block.recorded], ["EVALUATED", block.evaluated], ["PENDING", block.pending],
    ["EXCLUDED", block.excluded]].map(([title, value]) => ({ title, text: String(value) }));
  const evaluated = genuine.evaluated > 0;
  const fresh = genuine.source_freshness;
  return { available: true, present, sections: [
    { title: SECTION_TITLES[0], label: "HISTORICAL BACKTEST", headline: "REPLAY OF PAST WEEKS — not genuine pregame accuracy",
      rows: [{ title: "MODEL A MAE (REPLAY)", text: fp(hist.champion_mae) }, { title: "NOTE", text: hist.note }] },
    { title: SECTION_TITLES[1], label: "GENUINE PREGAME",
      headline: `${genuine.recorded} RECORDED · ${genuine.evaluated} EVALUATED · ${genuine.pending} PENDING`,
      rows: [...counts(genuine),
        { title: "MAE", text: evaluated ? fp(genuine.mae) : NO_ACCURACY },
        { title: "BIAS", text: evaluated ? fp(genuine.bias) : NO_ACCURACY },
        { title: "LAST EVALUATED GAME", text: evaluated ? genuine.last_evaluated_game_date : "none yet" },
        { title: "SOURCE FRESHNESS", text: freshnessText(fresh, now) },
        { title: "EVALUATION VERSION", text: summary.evaluation_detail.evaluation_version },
        { title: "CHAMPION STATUS", text: genuine.champion_status }] },
    { title: SECTION_TITLES[2], label: "SHADOW PREDICTION",
      headline: `${shadow.recorded} RECORDED · ${shadow.evaluated} EVALUATED · ${shadow.pending} PENDING`,
      rows: [...counts(shadow), { title: "COMPARISON", text: shadow.comparison_status },
        { title: "PROMOTION", text: shadow.promotion }] },
  ] };
}

export function signedFp(value) {
  return typeof value === "number" && Number.isFinite(value) ? `${value > 0 ? "+" : ""}${value.toFixed(2)} FP` : "not reported";
}

export function ciText(ci) {
  return Array.isArray(ci) && ci.length === 2 && ci.every((v) => typeof v === "number" && Number.isFinite(v))
    ? `[${ci[0] > 0 ? "+" : ""}${ci[0].toFixed(3)}, ${ci[1] > 0 ? "+" : ""}${ci[1].toFixed(3)}]` : "not reported";
}

/** Pacific display of a UTC timestamp (UTC is stored; Pacific is display only). */
export function pacificText(iso) {
  const date = typeof iso === "string" ? new Date(iso) : null;
  if (!date || Number.isNaN(date.getTime())) return "unknown time";
  return `${date.toLocaleString("en-US", { timeZone: "America/Los_Angeles", month: "short", day: "numeric",
    hour: "numeric", minute: "2-digit" })} PT`;
}
