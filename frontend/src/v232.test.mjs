// V2.3.2 Phase O — compact MODEL PERFORMANCE section on /matchup (synthetic fixtures; no network).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

import {
  EVIDENCE_LABELS,
  METRIC_ROWS,
  PERIOD_ORDER,
  asOfText,
  formatMetric,
  hasNumericEvidence,
  metricHint,
  periodSpanText,
  responseHeadline,
} from "./modelPerformance.js";

const require = createRequire(import.meta.url);
const componentSource = readFileSync(new URL("./ModelPerformance.tsx", import.meta.url), "utf8");
const matchupSource = readFileSync(new URL("./DailyMatchupCommandCenter.tsx", import.meta.url), "utf8");
const apiSource = readFileSync(new URL("./api.ts", import.meta.url), "utf8");

const insufficient = (extra = {}) => ({ label: "INSUFFICIENT EVIDENCE", value: null, ...extra });
const backtest = (value, n, extra = {}) => ({ label: "HISTORICAL BACKTEST", value, n, ...extra });

function period(name, mae, bias, n) {
  const enough = n >= 300;
  return {
    period: name, start: "2026-12-21", end: "2026-12-27",
    metrics: {
      predictions_evaluated: backtest(n, n, { kind: "count" }),
      game_level_mae: enough ? backtest(mae, n, { unit: "FP" }) : insufficient({ n }),
      recent_bias: enough ? backtest(bias, n, { unit: "FP" }) : insufficient({ n }),
      minutes_accuracy: insufficient({ note: "Model D minutes component not persisted" }),
      matchup_adjustment_effect: enough
        ? backtest(-0.0446, n, { unit: "FP", status: "MATCHUP MODEL NOT VALIDATED" })
        : insufficient({ n, status: "MATCHUP MODEL NOT VALIDATED" }),
      lineup_decision_quality: insufficient({ status: "OUTCOME NOT VERIFIABLE" }),
      add_drop_outcome_quality: insufficient({ status: "OUTCOME NOT VERIFIABLE" }),
    },
  };
}

function summary(n = 901) {
  return {
    schema_version: "v232-model-performance-1",
    sha256: "a".repeat(64),
    created_at: "2026-12-28T00:00:00+00:00",
    latest_evaluated_game_date: "2026-12-27",
    min_player_games: 300,
    active_model: { name: "A", version: "waiver-season-blend-phase8", description: "Waiver Center season blend" },
    last_evaluation: { latest_game_date: "2026-12-27", data_as_of: "2026-12-28T11:54:43+00:00" },
    current_challenger: { challenger: null, verdict: "KEEP CHAMPION", matchup_model: "MATCHUP MODEL NOT VALIDATED" },
    promotion_status: "No automatic promotion; owner review required",
    drift: { status: "HEALTHY", window: 8, label: "HISTORICAL BACKTEST" },
    live_frozen_predictions: { label: "LIVE FROZEN PREDICTION", value: null, status: "NONE RECORDED" },
    periods: PERIOD_ORDER.map((name) => period(name, 7.2125, 0.1468, n)),
    counterfactual: {
      lineup: { label: "COUNTERFACTUAL — current roster held constant; not a historical decision outcome",
        challenger: "E", challenger_minus_a_realized_fp: -387.1, common_coverage_challenger_minus_a_realized_fp: 11.8 },
      add_drop: null,
    },
    data_completeness: [{ item: "Game-level FP", status: "READY", detail: "10505/10505 rows" }],
    formulas: { game_level_mae: "mean |actual FP − predicted FP|" },
  };
}

test("PO-F1 helpers expose the four evidence labels, the §18 rows and the four periods", () => {
  assert.deepEqual([...EVIDENCE_LABELS], ["HISTORICAL BACKTEST", "LIVE FROZEN PREDICTION", "UNVALIDATED ESTIMATE",
    "INSUFFICIENT EVIDENCE"]);
  assert.deepEqual([...PERIOD_ORDER], ["LAST 7 DAYS", "LAST 14 DAYS", "LAST 30 DAYS", "SEASON TO DATE"]);
  const labels = METRIC_ROWS.map((row) => row.title);
  for (const title of ["PREDICTIONS EVALUATED", "GAME-LEVEL MAE", "RECENT BIAS", "MINUTES ACCURACY",
    "MATCHUP ADJUSTMENT EFFECT", "LINEUP DECISION QUALITY", "ADD/DROP OUTCOME QUALITY"]) {
    assert.ok(labels.includes(title), title);
  }
});

test("PO-F2 formatMetric never shows a number under INSUFFICIENT EVIDENCE or an unknown label", () => {
  assert.equal(formatMetric(backtest(7.21253, 914, { unit: "FP" })), "7.21 FP");
  assert.equal(formatMetric(backtest(0.1468, 914, { unit: "FP" }), { signed: true }), "+0.15 FP");
  assert.equal(formatMetric(backtest(-0.0446, 914, { unit: "FP" }), { signed: true }), "-0.04 FP");
  assert.equal(formatMetric(backtest(914, 914, { kind: "count" })), "914");
  assert.equal(formatMetric(insufficient({ n: 70 })), "INSUFFICIENT EVIDENCE");
  assert.equal(formatMetric({ label: "INSUFFICIENT EVIDENCE", value: 3.2 }), "INSUFFICIENT EVIDENCE");
  assert.equal(formatMetric({ label: "MADE UP", value: 3.2 }), "INSUFFICIENT EVIDENCE");
  assert.equal(formatMetric(insufficient({ status: "OUTCOME NOT VERIFIABLE" })), "OUTCOME NOT VERIFIABLE");
  assert.equal(formatMetric({ label: "LIVE FROZEN PREDICTION", value: null }), "NONE RECORDED");
  assert.equal(formatMetric(undefined), "INSUFFICIENT EVIDENCE");
  assert.equal(hasNumericEvidence(insufficient()), false);
  assert.equal(hasNumericEvidence(backtest(1, 400)), true);
});

test("PO-F3 response headline covers NOT CONFIGURED, INSUFFICIENT EVIDENCE and AVAILABLE", () => {
  assert.match(responseHeadline({ status: "NOT CONFIGURED", reason: "x", summary: null }), /NOT CONFIGURED/);
  assert.match(responseHeadline({ status: "INSUFFICIENT EVIDENCE", reason: "checksum", summary: null }),
    /INSUFFICIENT EVIDENCE/);
  assert.match(responseHeadline({ status: "AVAILABLE", summary: summary() }), /Model A/);
  assert.match(responseHeadline(null), /INSUFFICIENT EVIDENCE/);
});

function render(props) {
  const output = ts.transpileModule(componentSource, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  }).outputText;
  const exports = {};
  const load = (name) => name === "./api" ? { api: {} }
    : name === "./modelPerformance.js" ? require("./modelPerformance.js") : require(name);
  new Function("require", "exports", output)(load, exports);
  return renderToStaticMarkup(React.createElement(exports.ModelPerformanceView, props));
}

const textOf = (html) => html.replace(/<[^>]+>/g, " ").replace(/&[a-z#0-9]+;/g, " ");

test("PO-F4 available summary renders labelled values, KEEP CHAMPION and owner-review status", () => {
  const html = render({ response: { status: "AVAILABLE", summary: summary() } });
  assert.match(html, /<h2[^>]*>MODEL PERFORMANCE<\/h2>/);
  for (const text of ["ACTIVE MODEL", "MODEL VERSION", "waiver-season-blend-phase8", "LAST EVALUATION",
    "CURRENT CHALLENGER", "KEEP CHAMPION", "PROMOTION STATUS", "No automatic promotion; owner review required",
    "DATA COMPLETENESS", "HISTORICAL BACKTEST", "MATCHUP MODEL NOT VALIDATED", "OUTCOME NOT VERIFIABLE",
    "LIVE FROZEN PREDICTION", "LAST 7 DAYS", "SEASON TO DATE", "7.21 FP"]) {
    assert.ok(html.includes(text), text);
  }
  // formulas, samples, validation and counterfactual numbers live in expandable details only
  assert.match(html, /<details[^>]*><summary[^>]*>Formulas/);
  assert.match(html, /<details[^>]*><summary[^>]*>Sample counts and validation/);
  const cfStart = html.indexOf("COUNTERFACTUAL —");
  assert.ok(cfStart > 0);
  assert.ok(html.lastIndexOf("<details", cfStart) > 0, "counterfactual must sit inside a details element");
  assert.match(html, /<caption[^>]*>/);
  assert.match(html, /scope="col"/);
});

test("PO-F5 INSUFFICIENT EVIDENCE periods render no accuracy number", () => {
  const html = render({ response: { status: "AVAILABLE", summary: summary(70) } });
  const table = html.slice(html.indexOf("<table"), html.indexOf("</table>"));
  assert.ok(table.includes("INSUFFICIENT EVIDENCE"));
  assert.ok(!/\d+\.\d+ FP/.test(textOf(table)), "no FP value may be shown for a 70-game sample");
});

test("PO-F6 not configured / unreadable responses render no numbers at all", () => {
  for (const response of [{ status: "NOT CONFIGURED", reason: "LEARNING_REPORT_DIR is not set", summary: null },
    { status: "INSUFFICIENT EVIDENCE", reason: "summary checksum mismatch", summary: null }]) {
    const html = render({ response });
    assert.ok(html.includes(response.status));
    assert.ok(!/\d/.test(textOf(html).replace("MODEL PERFORMANCE", "")), `numbers shown for ${response.status}`);
  }
  const loading = render({ response: null, loading: true });
  assert.match(loading, /Loading model performance/);
  const failed = render({ response: null, error: "Request failed" });
  assert.match(failed, /INSUFFICIENT EVIDENCE/);
});

test("PO-F7 /matchup adds a collapsed section after the primary content and fetches only when opened", () => {
  assert.match(apiSource, /modelPerformance: \(signal\?: AbortSignal\) =>\s*request<ModelPerformanceResponse>\("\/api\/v1\/learning\/model-performance"/);
  assert.match(matchupSource, /import \{ ModelPerformanceSection \} from "\.\/ModelPerformance";/);
  const advanced = matchupSource.indexOf("ADVANCED ANALYSIS");
  const section = matchupSource.indexOf("<ModelPerformanceSection");
  assert.ok(advanced > 0 && section > advanced, "section must come after the primary decision content");
  assert.match(componentSource, /<details[^>]*className="v232-model-performance"/);
  assert.ok(!/<details[^>]*className="v232-model-performance"[^>]*\bopen\b/.test(componentSource),
    "collapsed by default");
  assert.match(componentSource, /onToggle=/);
});

// ---------------------------------------------------------------- final review fixes (D2, D3/C8, R-F2)
function summaryV2(n = 901, base = "C") {
  const s = summary(n);
  const spans = { "LAST 7 DAYS": [[7, 8], false, ""], "LAST 14 DAYS": [[6, 7, 8], false, ""],
    "LAST 30 DAYS": [[4, 5, 6, 7, 8], false, ""], "SEASON TO DATE": [[1, 2, 3, 4, 5, 6, 7, 8], true, "W1–W3"] };
  for (const p of s.periods) {
    const [windows, tuning, tuningSpan] = spans[p.period];
    Object.assign(p, { windows, window_span: `W${windows[0]}–W${windows[windows.length - 1]}`,
      includes_tuning_windows: tuning, tuning_window_span: tuningSpan });
    p.metrics.matchup_adjustment_effect.base_models = [base];
  }
  return { ...s, schema_version: "v232-model-performance-2", as_of_label: "Historical backtest as of latest evaluated game 2026-12-27",
    evaluation_window_span: "W4–W8" };
}

test("PO-F8 every period states the historical as-of date and its backtest window span", () => {
  assert.equal(asOfText(summaryV2()), "Historical backtest as of latest evaluated game 2026-12-27");
  assert.equal(asOfText({ latest_evaluated_game_date: "2026-12-20" }), "Historical backtest as of latest evaluated game 2026-12-20");
  const periods = summaryV2().periods;
  assert.equal(periodSpanText(periods[0]), "W7–W8");
  assert.equal(periodSpanText(periods[3]), "W1–W8, includes tuning W1–W3");
  assert.equal(periodSpanText({}), "windows not reported");
  const html = render({ response: { status: "AVAILABLE", summary: summaryV2() } });
  const text = textOf(html);
  assert.ok(text.includes("Historical backtest as of latest evaluated game 2026-12-27"));
  const head = html.slice(html.indexOf("<thead"), html.indexOf("</thead>"));
  for (const span of ["W7–W8", "W6–W8", "W4–W8", "W1–W8, includes tuning W1–W3"]) assert.ok(head.includes(span), span);
  assert.ok(text.includes("evaluation windows W4–W8"), "pooled champion comparison scope must be stated");
});

test("PO-F9 matchup hint names the recorded base model, never a hard-coded C", () => {
  const row = METRIC_ROWS.find((r) => r.key === "matchup_adjustment_effect");
  assert.match(metricHint(row, summaryV2(901, "D").periods), /base Model D/);
  assert.doesNotMatch(metricHint(row, summaryV2(901, "D").periods), /Model C/);
  assert.match(metricHint(row, summaryV2(901, "C").periods), /base Model C/);
  assert.match(metricHint(row, [null]), /recorded base model/);
  // the matchup row pools evaluation windows only, even in the SEASON TO DATE (W1–W8) column
  assert.match(metricHint(row, summaryV2(901, "C").periods), /evaluation windows only/);
  const html = render({ response: { status: "AVAILABLE", summary: summaryV2(901, "D") } });
  assert.ok(html.includes("base Model D"));
  assert.ok(!html.includes("base Model C"));
});
