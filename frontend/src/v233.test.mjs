// V2.3.3 Phase M — LEARNING FROM MISTAKES summary inside MODEL PERFORMANCE (SYNTHETIC fixtures; no network).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

import {
  COMPACT_ITEMS,
  DECISION_NOT_VERIFIABLE,
  LEARNING_LABELS,
  LEARNING_SUMMARY_PATH,
  NO_LIVE,
  compactText,
  fetchLearningSummary,
  liveStatusText,
  normaliseResponse,
  pacificText,
  summaryProblem,
} from "./learningSummary.js";

const require = createRequire(import.meta.url);
const componentSource = readFileSync(new URL("./ModelPerformance.tsx", import.meta.url), "utf8");
const moduleSource = readFileSync(new URL("./learningSummary.js", import.meta.url), "utf8");

const item = (label, text, value = null) => ({ label, text, value });

function synthetic(live = { genuine_recorded: 0, genuine_evaluated: 0, shadow_recorded: 0 }) {
  return {
    schema: "v233-learning-summary-1", sha256: "c".repeat(64), created_at: "2026-12-28T22:00:00Z", champion: "A",
    promotion: "NONE - promotion is an explicit owner action", banner: "SYNTHETIC TEST - not real results", synthetic: true,
    labels: LEARNING_LABELS.slice(),
    compact: {
      active_champion: item("SYNTHETIC TEST", "Model A (synthetic-champion) - unchanged", "A"),
      last_evaluation: item("SYNTHETIC TEST", "replay through 2026-12-20", "2026-12-20"),
      predictions_evaluated: item("SYNTHETIC TEST", "1111 synthetic replay predictions", 1111),
      recent_prediction_error: item("SYNTHETIC TEST", "MAE 5.55 FP, mean error +0.11 FP", 5.55),
      recurring_error_patterns: item("SYNTHETIC TEST", "3 synthetic recurring segment errors", 3),
      challenger_status: item("SYNTHETIC TEST", "KEEP CHAMPION - no challenger promoted", "KEEP CHAMPION"),
      learning_experiments: item("SYNTHETIC TEST", "2 REJECTED", 2),
      decision_outcome_coverage: item("INSUFFICIENT EVIDENCE", DECISION_NOT_VERIFIABLE, 0),
    },
    live_predictions: { label: "GENUINE PREGAME", status: "x", ...live },
    details: {
      error_patterns: [{ model: "A", dimension: "rest", value: "back-to-back", n: 444, bias: 1.234, label: "SUPPORTED CONTRIBUTING FACTOR" }],
      experiment_results: [{ id: "SYN-EXP-1", hypothesis: "synthetic hypothesis", mae_difference: 0.0123,
        mae_difference_ci: [0.001, 0.02], promotion_verdict: "REJECTED", reason: "synthetic reason" }],
      model_errors: [{ model: "A", n: 1111, mae: 5.55, rmse: 7.77, bias: 0.11 }],
      unavailable_dimensions: ["position"],
    },
    sources: { "error-intelligence": { file: "error-intelligence.json", sha256: "d".repeat(64) } },
  };
}

function render(props) {
  const output = ts.transpileModule(componentSource, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  }).outputText;
  const exports = {};
  const load = (name) => name === "./api" ? { api: {} } : require(name);
  new Function("require", "exports", output)(load, exports);
  assert.equal(typeof exports.LearningSummaryView, "function", "LearningSummaryView must be exported");
  return renderToStaticMarkup(React.createElement(exports.LearningSummaryView, props));
}
const textOf = (html) => html.replace(/<[^>]+>/g, " ").replace(/&[a-z#0-9]+;/g, " ").replace(/\s+/g, " ");

test("V233-M1 eight compact items in the owner's order with the five evidence labels", () => {
  assert.deepEqual(COMPACT_ITEMS.map((row) => row.title), ["ACTIVE CHAMPION", "LAST EVALUATION", "PREDICTIONS EVALUATED",
    "RECENT PREDICTION ERROR", "RECURRING ERROR PATTERNS", "CHALLENGER STATUS", "LEARNING EXPERIMENTS", "DECISION OUTCOME COVERAGE"]);
  assert.deepEqual([...LEARNING_LABELS], ["HISTORICAL BACKTEST", "GENUINE PREGAME", "SHADOW PREDICTION", "SYNTHETIC TEST",
    "INSUFFICIENT EVIDENCE"]);
});

test("V233-M2 live status: none recorded, recorded-but-pending is never 'evaluated', evaluated counts", () => {
  assert.equal(liveStatusText(null), NO_LIVE);
  assert.equal(liveStatusText({ genuine_recorded: 0, genuine_evaluated: 0 }), "NO LIVE PREDICTIONS RECORDED");
  const pending = liveStatusText({ genuine_recorded: 7, genuine_evaluated: 0 });
  assert.match(pending, /NO LIVE PREDICTIONS EVALUATED YET/);
  assert.match(pending, /7 GENUINE PREGAME predictions recorded/);
  assert.match(pending, /outcomes pending/);
  assert.equal(liveStatusText({ genuine_recorded: 7, genuine_evaluated: 3 }), "3 of 7 GENUINE PREGAME predictions evaluated");
});

test("V233-M3 fail closed: wrong schema, bad checksum, unknown label or missing item never render numbers", () => {
  assert.equal(summaryProblem(synthetic()), null);
  const bad = [
    { ...synthetic(), schema: "other" },
    { ...synthetic(), sha256: "nope" },
    { ...synthetic(), compact: { ...synthetic().compact, learning_experiments: item("LIVE ACCURACY", "9 PROMOTED", 9) } },
    { ...synthetic(), compact: { ...synthetic().compact, challenger_status: undefined } },
    { ...synthetic(), live_predictions: null },
  ];
  for (const doc of bad) {
    assert.ok(summaryProblem(doc));
    const res = normaliseResponse({ status: "AVAILABLE", summary: doc });
    assert.equal(res.status, "INSUFFICIENT EVIDENCE");
    assert.equal(res.summary, null);
  }
  assert.equal(normaliseResponse(null).status, "INSUFFICIENT EVIDENCE");
  assert.equal(normaliseResponse({ status: "NOT CONFIGURED", reason: "x" }).status, "NOT CONFIGURED");
  assert.equal(normaliseResponse({ status: "INSUFFICIENT EVIDENCE", reason: "checksum mismatch" }).reason, "checksum mismatch");
  assert.equal(compactText(item("WHATEVER", "42 FP")), "INSUFFICIENT EVIDENCE");
});

test("V233-M4 fetch is a single read-only GET of the fixed path; HTTP errors and bad JSON degrade", async () => {
  const calls = [];
  const ok = async (path, init) => { calls.push([path, init.method]); return { ok: true, status: 200,
    text: async () => JSON.stringify({ status: "AVAILABLE", reason: "r", summary: synthetic() }) }; };
  const res = await fetchLearningSummary(undefined, ok);
  assert.equal(res.status, "AVAILABLE");
  assert.deepEqual(calls, [[LEARNING_SUMMARY_PATH, "GET"]]);
  assert.equal(LEARNING_SUMMARY_PATH, "/api/v1/learning/learning-summary");
  assert.equal((await fetchLearningSummary(undefined, async () => ({ ok: false, status: 500, text: async () => "" }))).status,
    "INSUFFICIENT EVIDENCE");
  assert.equal((await fetchLearningSummary(undefined, async () => ({ ok: true, status: 200, text: async () => "<html>" }))).status,
    "INSUFFICIENT EVIDENCE");
  assert.equal((await fetchLearningSummary(undefined, async () => { throw new TypeError("network"); })).status,
    "INSUFFICIENT EVIDENCE");
  // no write verbs, no transaction or Yahoo endpoints anywhere in the module
  assert.ok(!/POST|PUT|PATCH|DELETE|transactions|yahoo/i.test(moduleSource.replace(/\/\/.*$/gm, "")));
});

test("V233-M5 compact view: eight items, labels, synthetic banner, pending live status, decision not verifiable", () => {
  const html = render({ response: { status: "AVAILABLE", reason: "", summary: synthetic({ genuine_recorded: 5, genuine_evaluated: 0,
    shadow_recorded: 20, captured_at: "2026-12-28T22:30:16Z", first_tipoff: "2026-12-29T00:30:00Z" }) } });
  const text = textOf(html);
  for (const { title } of COMPACT_ITEMS) assert.ok(text.includes(title), title);
  for (const expected of ["SYNTHETIC TEST", "SYNTHETIC TEST - not real results", "KEEP CHAMPION - no challenger promoted",
    "2 REJECTED", DECISION_NOT_VERIFIABLE, "NO LIVE PREDICTIONS EVALUATED YET", "5 GENUINE PREGAME", "GENUINE PREGAME",
    "SHADOW PREDICTION", "NONE - promotion is an explicit owner action"]) {
    assert.ok(text.includes(expected), expected);
  }
  // details (patterns, experiments, per-model errors, checksum) live in a collapsed nested details element
  assert.match(html, /<details[^>]*class="[^"]*v233-learning-details[^"]*"/);
  assert.ok(!/<details[^>]*v233-learning-details[^>]*\bopen\b/.test(html));
  for (const expected of ["SYN-EXP-1", "back-to-back", "+1.23 FP", "c".repeat(64), "position"]) assert.ok(text.includes(expected), expected);
  // held-out MAE differences are small: four decimals, never rounded to +0.01
  assert.ok(text.includes("+0.0123 FP"), "MAE difference precision");
  // every state renders inside the existing v232-mp contrast rules (axe color-contrast on the preview)
  assert.match(html, /^<div class="v232-mp v233-learning-body">/);
});

test("V233-M6 no recorded genuine predictions shows NO LIVE PREDICTIONS RECORDED", () => {
  const text = textOf(render({ response: { status: "AVAILABLE", reason: "", summary: synthetic() } }));
  assert.ok(text.includes("NO LIVE PREDICTIONS RECORDED"));
  assert.ok(!text.includes("EVALUATED YET"));
});

test("V233-M7 unavailable states show words only, never numbers", () => {
  for (const response of [{ status: "NOT CONFIGURED", reason: "LEARNING_REPORT_DIR is not set", summary: null },
    { status: "INSUFFICIENT EVIDENCE", reason: "learning summary rejected: checksum", summary: null }]) {
    const text = textOf(render({ response }));
    assert.ok(text.includes(response.status));
    assert.ok(!/\bFP\b|\d+\.\d+/.test(text.replace(response.reason, "")), text);
  }
  assert.match(textOf(render({ response: null, loading: true })), /Loading learning summary/);
  assert.match(textOf(render({ response: null, error: "boom" })), /INSUFFICIENT EVIDENCE/);
  for (const props of [{ response: null, loading: true }, { response: null, error: "boom" },
    { response: { status: "NOT CONFIGURED", reason: "x", summary: null } }]) {
    assert.match(render(props), /^<div class="v232-mp v233-learning-body">/);
  }
});

test("V233-M8 component: learning summary is a collapsed nested details fetched only on open; never a write", () => {
  assert.match(componentSource, /<details[^>]*className="v233-learning"/);
  assert.ok(!/<details[^>]*className="v233-learning"[^>]*\bopen\b/.test(componentSource));
  assert.match(componentSource, /fetchLearningSummary\(/);
  assert.match(componentSource, /from "\.\/learningSummary\.js"/);
  // the pre-existing MODEL PERFORMANCE fetch is unchanged
  assert.match(componentSource, /api\.modelPerformance\(controller\.signal\)/);
  assert.ok(!/method:\s*"(POST|PUT|PATCH|DELETE)"/.test(componentSource));
});

test("V233-M9 Pacific display helper", () => {
  assert.equal(pacificText("2026-12-29T00:30:00Z"), "Dec 28, 4:30 PM PT");
  assert.equal(pacificText("garbage"), "unknown time");
});

// ---- Fix Round 1 (Guardian F2): a malformed AVAILABLE payload must never throw and must fail closed
const MALFORMED_DETAILS = [
  (d) => { d.model_errors = [{ mae: null }]; },
  (d) => { d.model_errors = [{ model: "A", n: 1, mae: "7.4", rmse: 1, bias: 0 }]; },
  (d) => { d.model_errors[0].rmse = "x"; },
  (d) => { d.error_patterns = [{ model: "A", dimension: 5, value: null, n: "x", bias: "y", label: 3 }]; },
  (d) => { d.error_patterns = "not a list"; },
  (d) => { d.experiment_results = [{ id: 1, mae_difference: "0.1", mae_difference_ci: "[0,1]" }]; },
  (d) => { d.unavailable_dimensions = [1, { x: 1 }]; },
  (d) => { delete d.model_errors; },
];

test("V233-M10 malformed AVAILABLE details: normaliseResponse returns INSUFFICIENT EVIDENCE", () => {
  MALFORMED_DETAILS.forEach((mutate, index) => {
    const doc = synthetic();
    mutate(doc.details);
    const res = normaliseResponse({ status: "AVAILABLE", summary: doc });
    assert.equal(res.status, "INSUFFICIENT EVIDENCE", `case ${index}`);
    assert.equal(res.summary, null, `case ${index}`);
  });
  const notObject = synthetic();
  notObject.details = [];
  assert.equal(normaliseResponse({ status: "AVAILABLE", summary: notObject }).status, "INSUFFICIENT EVIDENCE");
});

test("V233-M11 component renders malformed AVAILABLE details without throwing (defensive guards)", () => {
  MALFORMED_DETAILS.forEach((mutate, index) => {
    const doc = synthetic();
    mutate(doc.details);
    let html = "";
    assert.doesNotThrow(() => { html = render({ response: { status: "AVAILABLE", reason: "", summary: doc } }); }, `case ${index}`);
    assert.match(html, /^<div class="v232-mp v233-learning-body">/, `case ${index}`);
  });
  const nullDetails = synthetic();
  nullDetails.details = null;
  assert.doesNotThrow(() => render({ response: { status: "AVAILABLE", reason: "", summary: nullDetails } }));
});
