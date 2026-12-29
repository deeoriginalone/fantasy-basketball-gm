// V2.3.1 Fix Round 2 — Guardian 12 MINOR-1 (SYNTHETIC inputs only). Namespace import: a missing behaviour fails only its test.
import assert from "node:assert/strict";
import test from "node:test";

import * as R from "./matchupReliability.js";

const apiError = (status, message, code, details = {}) => ({ status, message, code, requestId: null, details });

test("FR2 MINOR-1: an uncoded 409 (league contract mismatch) is never described as a starting-slot settings problem", () => {
  const failure = apiError(409, "Persisted league contract mismatch: scoring_type: persisted 'x', expected 'headpoint'", "HTTP_409");
  const reason = R.analysisFailureReason(failure);
  assert.doesNotMatch(reason, /starting-slot|slot settings|league settings/i);
  assert.match(reason, /lineup analysis was blocked by the backend/i);
  assert.match(reason, /Persisted league contract mismatch/);
  const view = R.lineupFailureView(failure, { rosterVisible: true });
  assert.doesNotMatch(`${view.text} ${view.nextStep}`, /starting-slot|refreshes the Yahoo league settings|imports the Yahoo league settings/i);
  const notice = R.analysisNoticeView({ lineupFailure: failure, planFailure: failure, rosterVisible: true });
  assert.doesNotMatch(notice.text, /starting-slot/i);
});

test("FR2 MINOR-1: an uncoded 409 with no message still gets generic wording; the backend message is length-bounded", () => {
  assert.match(R.analysisFailureReason(apiError(409, "", "HTTP_409")), /^lineup analysis was blocked by the backend \(HTTP 409\)$/i);
  const long = R.analysisFailureReason(apiError(409, "x".repeat(600), "HTTP_409"));
  assert.ok(long.length < 320, `length ${long.length}`);
});

test("FR2 MINOR-1: slot wording stays for SLOT_SETTINGS_* codes only", () => {
  assert.match(R.analysisFailureReason(apiError(409, "m", "SLOT_SETTINGS_INVALID")), /starting-slot settings could not be validated/);
  assert.match(R.analysisFailureReason(apiError(409, "m", "SLOT_SETTINGS_MISSING")), /no saved Yahoo league settings/);
  assert.match(R.analysisFailureReason(apiError(409, "m", "SLOT_SETTINGS_STALE", { freshness_policy: "24 hours" })), /24-hour freshness policy/);
});
