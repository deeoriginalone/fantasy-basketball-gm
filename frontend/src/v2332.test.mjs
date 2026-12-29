// V2.3.3.2 Phase K — MODEL PERFORMANCE: HISTORICAL BACKTEST / GENUINE PREGAME EVALUATION / SHADOW MODEL COMPARISON
// (owner tests AA, AB, AC, AD). SYNTHETIC fixtures only; expected strings are written out by hand.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

import { LEARNING_LABELS, evaluationSectionsView } from "./learningSummary.js";

const require = createRequire(import.meta.url);
const componentSource = readFileSync(new URL("./ModelPerformance.tsx", import.meta.url), "utf8");
function render(props) {
  const output = ts.transpileModule(componentSource, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
  const exports = {};
  new Function("require", "exports", output)((name) => (name === "./api" ? { api: {} } : require(name)), exports);
  return renderToStaticMarkup(React.createElement(exports.LearningSummaryView, props));
}
const textOf = (html) => html.replace(/<[^>]+>/g, " ").replace(/&[a-z#0-9]+;/g, " ").replace(/\s+/g, " ");
const item = (label, text, value = null) => ({ label, text, value });
const evaluation = { store_id: "v233-pregame-store-2", store_path: "qa-work/x/pregame.jsonl", store_sha256: "b".repeat(64),
  label: "GENUINE PREGAME", evaluation_cutoff: "2026-12-29T02:00:00Z" };
const live = (evaluated = 0, pending = 359) => ({ label: "GENUINE PREGAME", status: "x", genuine_recorded: 359,
  genuine_evaluated: evaluated, genuine_pending: pending, genuine_excluded: 359 - evaluated - pending, genuine_participation_only: 0,
  shadow_recorded: 1436, evaluated_text: `${evaluated} GENUINE PREDICTIONS EVALUATED`,
  headline: evaluated === 0 ? "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED" : "GENUINE OUTCOMES EVALUATED", evaluation });
const detail = (over = {}) => ({
  evaluation_version: "v2332-genuine-evaluation-1",
  historical_backtest: { label: "HISTORICAL BACKTEST", champion_mae: 7.4432, note: "Model A replay W4-W8 - historical backtest, not genuine pregame accuracy" },
  genuine: { label: "GENUINE PREGAME", recorded: 359, evaluated: 0, pending: 359, excluded: 0, participation_only: 0, mae: null, bias: null,
    last_evaluated_game_date: null, source_freshness: { state: "FRESH", as_of: "2026-12-28T11:35:12+00:00",
      assessed_at: "2026-12-29T02:39:00+00:00", expires_at: "2026-12-29T11:35:12+00:00", outcome_data_predates_tipoffs: true,
      label: "SYNC FRESHNESS - outcome data predates all store-2 tipoffs" },
    champion_status: "KEEP CHAMPION - PROMOTION NOT JUSTIFIED", ...(over.genuine ?? {}) },
  shadow: { label: "SHADOW PREDICTION", recorded: 1436, evaluated: 0, pending: 1436, excluded: 0, participation_only: 0,
    comparison_status: "INSUFFICIENT EVIDENCE", promotion: "NONE - promotion is an explicit owner action", ...(over.shadow ?? {}) },
  ...(over.top ?? {}),
});
const summary = (liveBlock, evaluationDetail, synthetic = false) => ({ schema: "v233-learning-summary-1", sha256: "c".repeat(64),
  created_at: "2026-12-29T03:00:00Z", champion: "A", promotion: "NONE - promotion is an explicit owner action", banner: null,
  synthetic, labels: LEARNING_LABELS.slice(),
  compact: { active_champion: item("HISTORICAL BACKTEST", "Model A - unchanged", "A"),
    last_evaluation: item("HISTORICAL BACKTEST", "replay through 2026-12-27"),
    predictions_evaluated: item("HISTORICAL BACKTEST", "8000 replay predictions; genuine pregame: 0 evaluated, 359 pending", 8000),
    recent_prediction_error: item("HISTORICAL BACKTEST", "MAE 7.44 FP", 7.44),
    recurring_error_patterns: item("HISTORICAL BACKTEST", "4 supported", 4),
    challenger_status: item("HISTORICAL BACKTEST", "KEEP CHAMPION - PROMOTION PENDING DECISION VALIDATION", "KEEP CHAMPION"),
    learning_experiments: item("HISTORICAL BACKTEST", "4 REJECTED", 4),
    decision_outcome_coverage: item("INSUFFICIENT EVIDENCE", "DECISION LEARNING NOT YET VERIFIABLE", 0) },
  live_predictions: liveBlock, details: { model_errors: [], error_patterns: [], experiment_results: [], unavailable_dimensions: [] },
  sources: {}, ...(evaluationDetail === undefined ? {} : { evaluation_detail: evaluationDetail }) });
const rowsOf = (section) => section.rows.map((r) => [r.title, r.text]);

test("V2332-AC three separate sections; genuine shows 359 RECORDED / 0 EVALUATED / 359 PENDING and no accuracy", () => {
  const view = evaluationSectionsView(summary(live(), detail()), Date.parse("2026-12-29T04:00:00Z"));
  assert.equal(view.available, true);
  assert.deepEqual(view.sections.map((s) => [s.title, s.label]), [["HISTORICAL BACKTEST", "HISTORICAL BACKTEST"],
    ["GENUINE PREGAME EVALUATION", "GENUINE PREGAME"], ["SHADOW MODEL COMPARISON", "SHADOW PREDICTION"]]);
  const genuine = view.sections[1];
  assert.deepEqual(genuine.headline, "359 RECORDED · 0 EVALUATED · 359 PENDING");
  assert.deepEqual(rowsOf(genuine), [
    ["RECORDED", "359"], ["EVALUATED", "0"], ["PENDING", "359"], ["EXCLUDED", "0"],
    ["MAE", "not available — 0 genuine predictions evaluated"], ["BIAS", "not available — 0 genuine predictions evaluated"],
    ["LAST EVALUATED GAME", "none yet"], ["SOURCE FRESHNESS", "SYNC FRESHNESS - outcome data predates all store-2 tipoffs · FRESH AS ASSESSED AT 2026-12-29T02:39:00+00:00 (oldest sync 2026-12-28T11:35:12+00:00; lapses 2026-12-29T11:35:12+00:00)"],
    ["EVALUATION VERSION", "v2332-genuine-evaluation-1"], ["CHAMPION STATUS", "KEEP CHAMPION - PROMOTION NOT JUSTIFIED"]]);
  const hist = view.sections[0];
  assert.deepEqual(rowsOf(hist), [["MODEL A MAE (REPLAY)", "7.44 FP"],
    ["NOTE", "Model A replay W4-W8 - historical backtest, not genuine pregame accuracy"]]);
  const shadow = view.sections[2];
  assert.deepEqual(rowsOf(shadow), [["RECORDED", "1436"], ["EVALUATED", "0"], ["PENDING", "1436"], ["EXCLUDED", "0"],
    ["COMPARISON", "INSUFFICIENT EVIDENCE"], ["PROMOTION", "NONE - promotion is an explicit owner action"]]);
});

test("V2332-AC evaluated genuine counts show MAE and bias only when evaluated > 0", () => {
  const view = evaluationSectionsView(summary(live(100, 259), detail({ genuine: { evaluated: 100, pending: 259, mae: 6.9123,
    bias: -0.456, last_evaluated_game_date: "2026-12-29" } })));
  const genuine = view.sections[1];
  assert.equal(genuine.headline, "359 RECORDED · 100 EVALUATED · 259 PENDING");
  assert.deepEqual(rowsOf(genuine).slice(4, 7), [["MAE", "6.91 FP"], ["BIAS", "-0.46 FP"], ["LAST EVALUATED GAME", "2026-12-29"]]);
});

test("V2332-AA/AB/AD malformed, inconsistent, synthetic or promoting blocks show INSUFFICIENT EVIDENCE words only", () => {
  const bad = [
    summary(live(), detail(), true),                                        // synthetic summary
    summary(live(), detail({ genuine: { mae: 7.1 } })),                      // accuracy with 0 evaluated
    summary(live(), detail({ genuine: { pending: 358 } })),                  // disagrees with live counts
    summary(live(), detail({ genuine: { label: "HISTORICAL BACKTEST" } })),  // historical shown as genuine
    summary(live(), detail({ historical_backtest: { label: "GENUINE PREGAME" } })),
    summary(live(), detail({ shadow: { label: "GENUINE PREGAME" } })),
    summary(live(), detail({ shadow: { promotion: "B PROMOTED" } })),
    summary(live(), detail({ genuine: { champion_status: "PROMOTED B" } })),
    summary(live(), detail({ genuine: { recorded: "359" } })),
    summary(live(), detail({ top: { evaluation_version: 3 } })),
    summary({ ...live(), label: "SYNTHETIC TEST" }, detail()),
    summary(live(), null),
    summary(live(), []),
    null,
  ];
  bad[4].evaluation_detail.historical_backtest = { ...bad[4].evaluation_detail.historical_backtest, label: "GENUINE PREGAME" };
  for (const doc of bad) {
    let view;
    assert.doesNotThrow(() => { view = evaluationSectionsView(doc); });
    assert.equal(view.available, false);
    assert.equal(view.sections.length, 3);
    for (const section of view.sections) {
      assert.equal(section.label, "INSUFFICIENT EVIDENCE");
      assert.equal(section.rows.length, 0);
      assert.doesNotMatch(section.headline, /[0-9]/);
    }
  }
});

test("V2332-AC old summaries without the block render no evaluation sections (compact layout unchanged)", () => {
  const view = evaluationSectionsView(summary(live(), undefined));
  assert.equal(view.available, false);
  assert.equal(view.present, false);
  const html = render({ response: { status: "AVAILABLE", reason: "", summary: summary(live(), undefined) } });
  assert.doesNotMatch(textOf(html), /GENUINE PREGAME EVALUATION/);
});

test("V2332-AC/AA rendered MODEL PERFORMANCE learning section shows the three labelled sections", () => {
  const html = render({ response: { status: "AVAILABLE", reason: "", summary: summary(live(), detail()) } });
  const text = textOf(html);
  for (const heading of ["HISTORICAL BACKTEST", "GENUINE PREGAME EVALUATION", "SHADOW MODEL COMPARISON"]) assert.match(text, new RegExp(heading));
  assert.match(text, /359 RECORDED · 0 EVALUATED · 359 PENDING/);
  assert.match(text, /KEEP CHAMPION - PROMOTION NOT JUSTIFIED/);
  assert.match(text, /not available — 0 genuine predictions evaluated/);
  // replay MAE never labelled genuine (Fix Round 1 / QA-F8: the compact item now carries a separate GENUINE PREGAME
  // label for its genuine part, so the check is on the label that follows the number, not on any earlier label)
  assert.match(text, /MAE 7\.44 FP HISTORICAL BACKTEST/);
  assert.doesNotMatch(text, /7\.44 FP (GENUINE PREGAME|SHADOW PREDICTION)/);
  assert.match(text, /8000 replay predictions HISTORICAL BACKTEST · genuine pregame: 0 evaluated, 359 pending GENUINE PREGAME/);
  assert.match(html, /class="v2332-evaluation"/);
});
