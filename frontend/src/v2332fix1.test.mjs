// V2.3.3.2 Fix Round 1 — Guardian G-M2 (+ DQ L4) sync-freshness expiry and Guardian G-L1 exact allowlists.
// Written test-first (RED on the pre-fix learningSummary.js). SYNTHETIC fixtures; expected strings written by hand.
import assert from "node:assert/strict";
import { test } from "node:test";

import { CHAMPION_STATUSES, SHADOW_PROMOTIONS, compactParts, evaluationSectionsView } from "./learningSummary.js";

const AS_OF = "2026-12-28T11:35:12+00:00";          // oldest required sync (league_settings)
const ASSESSED = "2026-12-29T02:39:00+00:00";
const EXPIRES = "2026-12-29T11:35:12+00:00";        // AS_OF + 24 h (Yahoo threshold)
const LABEL = "SYNC FRESHNESS - outcome data predates all store-2 tipoffs";
const fresh = (over = {}) => ({ state: "FRESH", as_of: AS_OF, assessed_at: ASSESSED, expires_at: EXPIRES,
  outcome_data_predates_tipoffs: true, label: LABEL, ...over });
const live = { label: "GENUINE PREGAME", genuine_recorded: 359, genuine_evaluated: 0, genuine_pending: 359, genuine_excluded: 0,
  genuine_participation_only: 0, shadow_recorded: 1436, headline: "GENUINE OUTCOMES PENDING; AUTHORIZED NBA REFRESH REQUIRED",
  evaluation: { label: "GENUINE PREGAME", store_id: "v233-pregame-store-2", evaluation_cutoff: ASSESSED } };
const summary = ({ freshness = fresh(), champion = "KEEP CHAMPION - PROMOTION NOT JUSTIFIED",
  promotion = "NONE - promotion is an explicit owner action" } = {}) => ({
  synthetic: false, live_predictions: live,
  evaluation_detail: { evaluation_version: "v2332-genuine-evaluation-2",
    historical_backtest: { label: "HISTORICAL BACKTEST", champion_mae: 7.4432, note: "replay" },
    genuine: { label: "GENUINE PREGAME", recorded: 359, evaluated: 0, pending: 359, excluded: 0, participation_only: 0, mae: null,
      bias: null, last_evaluated_game_date: null, source_freshness: freshness, champion_status: champion },
    shadow: { label: "SHADOW PREDICTION", recorded: 1436, evaluated: 0, pending: 1436, excluded: 0, participation_only: 0,
      comparison_status: "INSUFFICIENT EVIDENCE", promotion } } });
const freshnessRow = (view) => view.sections[1].rows.find((r) => r.title === "SOURCE FRESHNESS").text;
const BARE_FRESH = /(^|[^A-Z])FRESH([^A-Z]|$)/;     // "FRESH" not part of FRESHNESS
const QUALIFIED = /FRESH AS ASSESSED AT /;

test("G-M2 before expiry: qualified by the assessment instant and the DQ L4 qualifier", () => {
  const text = freshnessRow(evaluationSectionsView(summary(), Date.parse("2026-12-29T04:00:00Z")));
  assert.equal(text, `${LABEL} · FRESH AS ASSESSED AT ${ASSESSED} (oldest sync ${AS_OF}; lapses ${EXPIRES})`);
  assert.doesNotMatch(text.replace(QUALIFIED, ""), BARE_FRESH);
});

test("G-M2 now > as_of + 24 h: never a FRESH word, expiry stated", () => {
  for (const now of ["2026-12-29T11:35:12Z", "2026-12-29T11:35:13Z", "2026-12-30T12:00:00Z", "2027-02-01T00:00:00Z"]) {
    const text = freshnessRow(evaluationSectionsView(summary(), Date.parse(now)));
    assert.doesNotMatch(text, BARE_FRESH, now);
    assert.equal(text, `SYNC FRESHNESS EXPIRED at ${EXPIRES} — oldest sync ${AS_OF}; re-assessment required`);
  }
});

test("G-M2 an invalid clock fails safe to EXPIRED", () => {
  for (const now of [Number.NaN, "2026-12-29", null]) {
    assert.match(freshnessRow(evaluationSectionsView(summary(), now)), /^SYNC FRESHNESS EXPIRED/);
  }
});

test("G-M2 a bare or inconsistent freshness block renders INSUFFICIENT EVIDENCE only", () => {
  const bad = [
    { state: "FRESH", as_of: AS_OF },                                     // the pre-fix (7f7b8ec7) shape
    fresh({ label: "FRESH" }), fresh({ assessed_at: null }), fresh({ expires_at: null }), fresh({ state: "BRAND NEW" }),
    fresh({ outcome_data_predates_tipoffs: "true" }), fresh({ outcome_data_predates_tipoffs: false }),
    fresh({ assessed_at: "yesterday" }), { ...fresh(), extra: 1 },
  ];
  for (const freshness of bad) {
    const view = evaluationSectionsView(summary({ freshness }), Date.parse("2026-12-29T04:00:00Z"));
    assert.equal(view.available, false, JSON.stringify(freshness));
    assert.ok(view.sections.every((s) => s.label === "INSUFFICIENT EVIDENCE" && s.rows.length === 0));
  }
});

test("G-L1 champion status and shadow promotion are exact allowlists (prefix look-alikes refused)", () => {
  assert.deepEqual([...CHAMPION_STATUSES], ["KEEP CHAMPION - PROMOTION NOT JUSTIFIED",
    "KEEP CHAMPION - PROMOTION PENDING DECISION VALIDATION"]);
  assert.deepEqual([...SHADOW_PROMOTIONS], ["NONE - promotion is an explicit owner action"]);
  const now = Date.parse("2026-12-29T04:00:00Z");
  for (const champion of CHAMPION_STATUSES) assert.equal(evaluationSectionsView(summary({ champion }), now).available, true);
  for (const champion of ["KEEP CHAMPION - but B wins", "KEEP CHAMPION", "KEEP CHAMPIONB PROMOTED"]) {
    assert.equal(evaluationSectionsView(summary({ champion }), now).available, false, champion);
  }
  for (const promotion of ["NONE yet but B wins", "NONE", "NONE - no challenger promoted"]) {
    assert.equal(evaluationSectionsView(summary({ promotion }), now).available, false, promotion);
  }
});

// ---------------------------------------------------------------- QA-F6 / QA-F8 (contained QA items, test-first)

test("QA-F6 genuine counts that do not sum to recorded are rejected even when they agree with the live block", () => {
  const doc = summary();
  doc.live_predictions = { ...live, genuine_pending: 300 };          // 0 + 300 + 0 + 0 = 300 != 359
  doc.evaluation_detail.genuine.pending = 300;
  assert.equal(evaluationSectionsView(doc, Date.parse("2026-12-29T04:00:00Z")).available, false);
  const ok = summary();                                              // control: 0 + 359 + 0 + 0 = 359
  assert.equal(evaluationSectionsView(ok, Date.parse("2026-12-29T04:00:00Z")).available, true);
});

test("QA-F8 the compact PREDICTIONS EVALUATED item never shows genuine counts under the replay label", () => {
  const item = { label: "HISTORICAL BACKTEST", value: 4428,
    text: "4428 Model A replay predictions; genuine pregame: 0 evaluated, 359 pending" };
  assert.deepEqual(compactParts(item, false), [
    { text: "4428 Model A replay predictions", label: "HISTORICAL BACKTEST" },
    { text: "genuine pregame: 0 evaluated, 359 pending", label: "GENUINE PREGAME" }]);
  assert.deepEqual(compactParts(item, true)[1], { text: "genuine pregame: 0 evaluated, 359 pending", label: "SYNTHETIC TEST" });
  assert.deepEqual(compactParts(item, "false")[1].label, "SYNTHETIC TEST");          // only a real boolean false is genuine
  const none = { label: "INSUFFICIENT EVIDENCE", value: 0, text: "no replay evaluation; genuine pregame: 0 evaluated, 359 pending" };
  assert.deepEqual(compactParts(none, false).map((p) => p.label), ["INSUFFICIENT EVIDENCE", "GENUINE PREGAME"]);
  const plain = { label: "HISTORICAL BACKTEST", value: 2, text: "2 REJECTED" };
  assert.deepEqual(compactParts(plain, false), [{ text: "2 REJECTED", label: "HISTORICAL BACKTEST" }]);
  for (const bad of [null, 7, { label: "MADE UP", text: "x" }, { label: "HISTORICAL BACKTEST", text: 3 }]) {
    assert.deepEqual(compactParts(bad, false), [{ text: "INSUFFICIENT EVIDENCE", label: "INSUFFICIENT EVIDENCE" }]);
  }
});
