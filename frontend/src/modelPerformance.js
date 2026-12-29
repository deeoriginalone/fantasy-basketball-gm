// V2.3.2 Phase O — pure view helpers for the compact MODEL PERFORMANCE section on /matchup.
// A number is shown only when the item carries an allowed evidence label other than INSUFFICIENT EVIDENCE and the
// value is a finite number; everything else renders as words.

export const EVIDENCE_LABELS = Object.freeze(["HISTORICAL BACKTEST", "LIVE FROZEN PREDICTION", "UNVALIDATED ESTIMATE",
  "INSUFFICIENT EVIDENCE"]);
export const INSUFFICIENT = "INSUFFICIENT EVIDENCE";
export const PERIOD_ORDER = Object.freeze(["LAST 7 DAYS", "LAST 14 DAYS", "LAST 30 DAYS", "SEASON TO DATE"]);
export const METRIC_ROWS = Object.freeze([
  { key: "predictions_evaluated", title: "PREDICTIONS EVALUATED", signed: false },
  { key: "game_level_mae", title: "GAME-LEVEL MAE", signed: false },
  { key: "recent_bias", title: "RECENT BIAS", signed: true, hint: "actual − predicted; positive = under-predicted" },
  { key: "minutes_accuracy", title: "MINUTES ACCURACY", signed: false },
  { key: "matchup_adjustment_effect", title: "MATCHUP ADJUSTMENT EFFECT", signed: true,
    hint: "Model E MAE − recorded base model MAE; MATCHUP MODEL NOT VALIDATED" },
  { key: "lineup_decision_quality", title: "LINEUP DECISION QUALITY", signed: false },
  { key: "add_drop_outcome_quality", title: "ADD/DROP OUTCOME QUALITY", signed: false },
]);

const isFiniteNumber = (value) => typeof value === "number" && Number.isFinite(value);

export function hasNumericEvidence(item) {
  return Boolean(item) && typeof item === "object" && EVIDENCE_LABELS.includes(item.label)
    && item.label !== INSUFFICIENT && isFiniteNumber(item.value);
}

export function formatMetric(item, { signed = false } = {}) {
  if (!item || typeof item !== "object" || !EVIDENCE_LABELS.includes(item.label)) return INSUFFICIENT;
  if (item.status === "OUTCOME NOT VERIFIABLE") return "OUTCOME NOT VERIFIABLE";
  if (!hasNumericEvidence(item)) {
    if (item.label === "LIVE FROZEN PREDICTION") return item.status || "NONE RECORDED";
    return INSUFFICIENT;
  }
  if (item.kind === "count") return Math.round(item.value).toLocaleString("en-US");
  const text = item.value.toFixed(2);
  const sign = signed && item.value > 0 ? "+" : "";
  return `${sign}${text}${item.unit ? ` ${item.unit}` : ""}`;
}

export function responseHeadline(response) {
  if (!response || typeof response !== "object") return `${INSUFFICIENT} — model performance could not be read`;
  if (response.status === "AVAILABLE" && response.summary) {
    const s = response.summary;
    const model = s.active_model ?? {};
    const verdict = s.current_challenger?.verdict ?? INSUFFICIENT;
    return `Model ${model.name ?? "A"} (${model.version ?? "version not reported"}) — ${verdict}`;
  }
  const status = response.status === "NOT CONFIGURED" ? "NOT CONFIGURED" : INSUFFICIENT;
  return response.reason ? `${status} — ${response.reason}` : status;
}

export function orderedPeriods(summary) {
  const periods = Array.isArray(summary?.periods) ? summary.periods : [];
  return PERIOD_ORDER.map((name) => periods.find((period) => period?.period === name) ?? null);
}

export const AS_OF_PREFIX = "Historical backtest as of latest evaluated game ";

// The dashboard is a historical backtest anchored to the latest evaluated game, not to today.
export function asOfText(summary) {
  if (typeof summary?.as_of_label === "string" && summary.as_of_label) return summary.as_of_label;
  return `${AS_OF_PREFIX}${summary?.latest_evaluated_game_date ?? "not reported"}`;
}

// The backtest windows a period covers, so SEASON TO DATE (all windows, including tuning) cannot be confused with the
// pre-registered pooled comparison (evaluation windows only).
export function periodSpanText(period) {
  const span = typeof period?.window_span === "string" && period.window_span ? period.window_span : null;
  if (!span) return "windows not reported";
  return period.includes_tuning_windows && period.tuning_window_span
    ? `${span}, includes tuning ${period.tuning_window_span}` : span;
}

// Row hint; the matchup row names the base model recorded in the summary instead of assuming one.
export function metricHint(row, periods) {
  if (!row || row.key !== "matchup_adjustment_effect") return row?.hint;
  const bases = new Set();
  for (const period of Array.isArray(periods) ? periods : []) {
    const names = period?.metrics?.matchup_adjustment_effect?.base_models;
    if (Array.isArray(names)) names.forEach((name) => typeof name === "string" && bases.add(name));
  }
  const base = bases.size ? `base Model ${[...bases].sort().join("/")}` : "recorded base model";
  return `Model E MAE − ${base} MAE; evaluation windows only; MATCHUP MODEL NOT VALIDATED`;
}
