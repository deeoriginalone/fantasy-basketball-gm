// V2.3.3.5A Fix Round 1c: Waiver Center synthetic badge (shared helper), 500 / unmapped 503 starts are ambiguous, and the
// "no data changed" scrub keeps the backend's "Nothing was saved by this stage…" sentence. SYNTHETIC; strings by hand.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as cc from "./commandCenter.js";

const read = (name) => readFileSync(new URL(`./${name}`, import.meta.url), "utf8");
const waiverCenter = read("WaiverCenter.tsx");
const KEPT = "Nothing was saved by this stage; its previous snapshot was kept.";

test("FR1C-1: Waiver Center reuses syntheticProvidersView / SYNTHETIC_BADGE_TEXT (no duplicated badge text) from a GET-only read", () => {
  assert.match(waiverCenter, /syntheticProvidersView\(/);
  assert.match(waiverCenter, /data-testid="waiver-synthetic-badge"/);
  assert.doesNotMatch(waiverCenter, /SYNTHETIC PROVIDER DATA/, "the text lives only in commandCenter.js");
  assert.match(waiverCenter, /api\.getMatchupRefresh\(/);
  assert.doesNotMatch(waiverCenter, /api\.startMatchupRefresh\(/);
  assert.equal(cc.syntheticProvidersView({ synthetic_providers: true }).text, cc.SYNTHETIC_BADGE_TEXT);
  assert.equal(cc.syntheticProvidersView(undefined).show, false);
});

test("FR1C-2: POST 500 and 503 without a mapped code are ambiguous; mapped 503 codes stay definitive", () => {
  for (const [status, code] of [[500, "SERVER_ERROR"], [500, "HTTP_500"], [500, null], [503, "SERVICE_UNAVAILABLE"], [503, "HTTP_503"], [503, null],
    [503, "SOME_UNKNOWN_CODE"]]) {
    assert.equal(cc.isAmbiguousStartError(status, code), true, `${status} ${code}`);
  }
  for (const [status, code] of [[503, "OWNER_AUTH_NOT_CONFIGURED"], [503, "SYNTHETIC_PROVIDERS_ACTIVE"], [503, "MANIFEST_MISSING"],
    [500, "OWNER_AUTH_REQUIRED"], [401, "OWNER_AUTH_REQUIRED"], [412, "SOME_FUTURE_GATE_CODE"], [409, "REFRESH_ALREADY_RUNNING"], [429, "HTTP_429"]]) {
    assert.equal(cc.isAmbiguousStartError(status, code), false, `${status} ${code}`);
  }
  assert.ok(cc.refreshBlockedText("SYNTHETIC_PROVIDERS_ACTIVE"));
  assert.doesNotMatch(cc.refreshBlockedText("SYNTHETIC_PROVIDERS_ACTIVE"), /\//);
});

test("FR1C-3: the scrub removes only legacy 'No data (was) changed' sentences and keeps 'Nothing was saved by this stage…'", () => {
  assert.equal(cc.scrubNoDataChanged(`Refresh failed at NBA schedule: HTTP 502.${" " + KEPT}`), `Refresh failed at NBA schedule: HTTP 502. ${KEPT}`);
  assert.equal(cc.scrubNoDataChanged("NBA schedule failed: HTTP 502. No data was changed."), "NBA schedule failed: HTTP 502.");
  assert.equal(cc.scrubNoDataChanged("No data changed."), null);
  assert.equal(cc.scrubNoDataChanged("Yahoo saved. No data was changed for NBA. NBA schedule failed."), "Yahoo saved. NBA schedule failed.");
  const failed = cc.jobResultView({ state: "FAILED", message: `Refresh failed at NBA schedule: Synthetic outage.${" " + KEPT}`,
    stages: [{ stage: "nba_schedule", label: "NBA schedule", state: "FAILED" }] });
  assert.match(failed.detail, /Nothing was saved by this stage; its previous snapshot was kept\./);
  assert.doesNotMatch(`${failed.text} ${failed.detail}`, /no data (?:was )?changed/i);
});
