// V2.3.3.2 independent QA (not the implementer): evaluationSectionsView against the PUBLISHED shape.
// The two literals below are copied verbatim from qa-work/v232-predictive-learning/report/learning-summary.json
// (inner sha256 2d9f27f5...), which deep-equals preview GET /api/v1/learning/learning-summary.
// Expected strings are written by hand. Known gaps are node:test `todo` (finding QA-F6).
// Updated to the V2.3.3.2 Fix Round 1 freshness contract (state/as_of/assessed_at/expires_at/
// outcome_data_predates_tipoffs/label; "<label> · FRESH AS ASSESSED AT <ts>" or EXPIRED). The PRE-FIX published
// freshness shape {state, as_of} is now refused -> the published summary must be regenerated before release (QA-FE0).
import assert from "node:assert/strict";
import { test } from "node:test";

import { evaluationSectionsView } from "./learningSummary.js";

const PUBLISHED_DETAIL = {
  evaluation_version: "v2332-genuine-evaluation-1",
  genuine: { bias: null, champion_status: "KEEP CHAMPION - PROMOTION NOT JUSTIFIED", evaluated: 0, excluded: 0,
    label: "GENUINE PREGAME", last_evaluated_game_date: null, mae: null, participation_only: 0, pending: 359, recorded: 359,
    source_freshness: { as_of: "2026-12-28T11:35:12.273688+00:00", state: "FRESH" } },
  historical_backtest: { champion_mae: 7.4432, label: "HISTORICAL BACKTEST",
    note: "Model A replay W4-W8 - historical backtest, not genuine pregame accuracy" },
  shadow: { comparison_status: "INSUFFICIENT EVIDENCE", evaluated: 0, excluded: 0, label: "SHADOW PREDICTION",
    participation_only: 0, pending: 1436, promotion: "NONE - promotion is an explicit owner action", recorded: 1436 },
};
const PUBLISHED_LIVE = {
  captured_at: "2026-12-28T23:59:38.057565+00:00", evaluated_text: "0 GENUINE PREDICTIONS EVALUATED",
  evaluation: { evaluation_cutoff: "2026-12-29T03:39:01.199495Z", label: "GENUINE PREGAME", store_id: "v233-pregame-store-2",
    store_path: "qa-work/v233-learning-from-mistakes/runs/pregame-store-2/pregame.jsonl",
    store_sha256: "b3d77198fb414aa3727f62676dd3d33fbcbcec84aa5de7944c9bd13d70bb4b9b" },
  first_tipoff: "2026-12-29T00:30:00+00:00", genuine_evaluated: 0, genuine_excluded: 0, genuine_participation_only: 0,
  genuine_pending: 359, genuine_recorded: 359, headline: "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED",
  label: "GENUINE PREGAME", last_tipoff: "2026-12-30T03:30:00+00:00", shadow_recorded: 1436,
  status: "GENUINE PREGAME PREDICTIONS RECORDED - OUTCOMES PENDING",
};
const clone = (v) => JSON.parse(JSON.stringify(v));
// Fix Round 1 freshness block (hand-made, synthetic): oldest sync 11:35:12Z, assessed 03:39:01Z, lapses +24 h.
const NEW_FRESHNESS = { state: "FRESH", as_of: "2026-12-28T11:35:12+00:00", assessed_at: "2026-12-29T03:39:01+00:00",
  expires_at: "2026-12-29T11:35:12+00:00", outcome_data_predates_tipoffs: true,
  label: "SYNC FRESHNESS - outcome data predates all store-2 tipoffs" };
const BEFORE_EXPIRY = Date.parse("2026-12-29T04:00:00Z");
const AFTER_EXPIRY = Date.parse("2026-12-29T11:35:12Z");          // == expires_at -> expired (>=)
const prefix = (mutate = () => {}) => {
  const s = { synthetic: false, evaluation_detail: clone(PUBLISHED_DETAIL), live_predictions: clone(PUBLISHED_LIVE) };
  mutate(s);
  return s;
};
const published = (mutate = () => {}) => prefix((s) => {
  s.evaluation_detail.genuine.source_freshness = clone(NEW_FRESHNESS);
  mutate(s);
});
const view = (s, now = BEFORE_EXPIRY) => evaluationSectionsView(s, now);

test("QA-FE0 the PRE-FIX published freshness shape {state: FRESH, as_of} is refused (published summary must be regenerated)", () => {
  assert.equal(view(prefix()).available, false);
});
const rowsOf = (section) => Object.fromEntries(section.rows.map((r) => [r.title, r.text]));

test("QA-FE1 published summary renders 359 / 0 / 359 with no genuine accuracy and replay MAE only in HISTORICAL", () => {
  const v = view(published());
  assert.equal(v.available, true);
  const [hist, genuine, shadow] = v.sections;
  assert.equal(hist.label, "HISTORICAL BACKTEST");
  assert.equal(rowsOf(hist)["MODEL A MAE (REPLAY)"], "7.44 FP");
  assert.equal(genuine.label, "GENUINE PREGAME");
  assert.equal(genuine.headline, "359 RECORDED · 0 EVALUATED · 359 PENDING");
  const g = rowsOf(genuine);
  assert.equal(g.RECORDED, "359"); assert.equal(g.EVALUATED, "0"); assert.equal(g.PENDING, "359"); assert.equal(g.EXCLUDED, "0");
  assert.equal(g.MAE, "not available — 0 genuine predictions evaluated");
  assert.equal(g.BIAS, "not available — 0 genuine predictions evaluated");
  assert.equal(g["LAST EVALUATED GAME"], "none yet");
  assert.equal(g["CHAMPION STATUS"], "KEEP CHAMPION - PROMOTION NOT JUSTIFIED");
  assert.ok(!JSON.stringify(genuine).includes("7.44"), "replay MAE must never appear in the genuine section");
  assert.equal(shadow.headline, "1436 RECORDED · 0 EVALUATED · 1436 PENDING");
  assert.equal(rowsOf(shadow).PROMOTION, "NONE - promotion is an explicit owner action");
  // QA-F4 fix: never a bare FRESH; qualified by label, assessment instant and lapse instant.
  assert.equal(g["SOURCE FRESHNESS"], "SYNC FRESHNESS - outcome data predates all store-2 tipoffs · FRESH AS ASSESSED AT "
    + "2026-12-29T03:39:01+00:00 (oldest sync 2026-12-28T11:35:12+00:00; lapses 2026-12-29T11:35:12+00:00)");
});

test("QA-FE1b freshness lapses exactly at expires_at and when the clock is unusable", () => {
  const expired = "SYNC FRESHNESS EXPIRED at 2026-12-29T11:35:12+00:00 — oldest sync 2026-12-28T11:35:12+00:00; re-assessment required";
  for (const now of [AFTER_EXPIRY, AFTER_EXPIRY + 1, Number.NaN, "2026-12-29"]) {
    const v = view(published(), now);
    assert.equal(rowsOf(v.sections[1])["SOURCE FRESHNESS"], expired, String(now));
  }
  assert.ok(!/(^|[^A-Z])FRESH([^A-Z]|$)/.test(rowsOf(view(published(), AFTER_EXPIRY).sections[1])["SOURCE FRESHNESS"]));
});

const UNAVAILABLE_CASES = {
  "NaN genuine MAE with evaluated > 0": (s) => { Object.assign(s.evaluation_detail.genuine, { evaluated: 1, pending: 358, mae: NaN,
    bias: 0, last_evaluated_game_date: "2026-12-29" }); Object.assign(s.live_predictions, { genuine_evaluated: 1, genuine_pending: 358 }); },
  "Infinity bias": (s) => { Object.assign(s.evaluation_detail.genuine, { evaluated: 1, pending: 358, mae: 3, bias: Infinity,
    last_evaluated_game_date: "2026-12-29" }); Object.assign(s.live_predictions, { genuine_evaluated: 1, genuine_pending: 358 }); },
  "timestamp instead of a date": (s) => { Object.assign(s.evaluation_detail.genuine, { evaluated: 1, pending: 358, mae: 3, bias: 0,
    last_evaluated_game_date: "2026-12-29T03:00:00Z" }); Object.assign(s.live_predictions, { genuine_evaluated: 1, genuine_pending: 358 }); },
  "MAE shown while 0 evaluated": (s) => { s.evaluation_detail.genuine.mae = 7.4432; },
  "negative count": (s) => { s.evaluation_detail.genuine.excluded = -1; s.live_predictions.genuine_excluded = -1; },
  "fractional count": (s) => { s.evaluation_detail.genuine.pending = 358.5; s.live_predictions.genuine_pending = 358.5; },
  "genuine counts differ from live block": (s) => { s.evaluation_detail.genuine.pending = 358; },
  "shadow counts do not sum": (s) => { s.evaluation_detail.shadow.pending = 1435; },
  "shadow promotion claimed": (s) => { s.evaluation_detail.shadow.promotion = "PROMOTE B"; },
  "champion change claimed": (s) => { s.evaluation_detail.genuine.champion_status = "PROMOTE CHALLENGER B"; },
  "synthetic summary": (s) => { s.synthetic = true; },
  "live block not GENUINE": (s) => { s.live_predictions.label = "SYNTHETIC TEST"; },
  "swapped section labels": (s) => { s.evaluation_detail.genuine.label = "HISTORICAL BACKTEST"; },
  "missing freshness": (s) => { delete s.evaluation_detail.genuine.source_freshness; },
  "FRESH without expiry": (s) => { s.evaluation_detail.genuine.source_freshness.expires_at = null; },
  "unlabelled freshness": (s) => { s.evaluation_detail.genuine.source_freshness.label = "FRESH"; },
  "predates flag contradicts label": (s) => { s.evaluation_detail.genuine.source_freshness.outcome_data_predates_tipoffs = false; },
  "extra freshness key": (s) => { s.evaluation_detail.genuine.source_freshness.note = "x"; },
  "unparseable assessed_at": (s) => { s.evaluation_detail.genuine.source_freshness.assessed_at = "yesterday"; },
  "champion status with a KEEP CHAMPION prefix but foreign text (QA-F7)": (s) => {
    s.evaluation_detail.genuine.champion_status = "KEEP CHAMPION - but B promoted"; },
};
for (const [name, mutate] of Object.entries(UNAVAILABLE_CASES)) {
  test(`QA-FE2 unavailable: ${name}`, () => {
    assert.equal(view(published()).available, true, "base fixture must be valid so this case is not vacuous");
    const v = view(published(mutate));
    assert.equal(v.available, false);
    assert.ok(v.sections.every((s) => s.rows.length === 0));
  });
}

test("QA-FE3 never throws on hostile input", () => {
  for (const s of [null, undefined, 42, "x", [], { evaluation_detail: null }, { evaluation_detail: { genuine: 1 } },
    published((x) => { x.evaluation_detail.genuine = new Proxy({}, { get() { throw new Error("boom"); } }); })]) {
    assert.equal(view(s).available, false);
  }
});

test("QA-FE4 genuine + live counts that do not sum to recorded are rejected (QA-F6, backend validator rejects; frontend does not)",
  () => {
    const v = view(published((s) => {
      s.evaluation_detail.genuine.pending = 300; s.live_predictions.genuine_pending = 300;   // 0 + 300 + 0 + 0 != 359
    }));
    assert.equal(v.available, false);
  });
