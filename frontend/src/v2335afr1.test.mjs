// V2.3.3.5A Fix Round 1 (frontend F1–F6): ambiguous refresh-start outcome, failure wording, stale-roster "as of",
// doc comments, synthetic-provider badge, and Waiver Center backup-gate codes. SYNTHETIC fixtures; expected strings by hand.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as cc from "./commandCenter.js";

const read = (name) => readFileSync(new URL(`./${name}`, import.meta.url), "utf8");
const toolbar = read("MatchupRefreshToolbar.tsx");
const types = read("waiverTypes.ts");
const waiverCenter = read("WaiverCenter.tsx");
const page = read("DailyMatchupCommandCenter.tsx");
const matchupView = read("matchupView.js");
const NOW = Date.parse("2026-12-29T12:00:00Z");
const READY = { enabled: true, available: true, blocked_code: null, backup: { state: "READY", code: null }, owner_configured: true, owner_authorized: true };

// --- F1: ambiguous POST outcome ------------------------------------------------------------------------------------
test("FR1-F1a: status 0 / TIMEOUT / NETWORK_ERROR / proxy 502 / 504 are ambiguous; real rejections are not", () => {
  for (const [status, code] of [[0, "TIMEOUT"], [0, "NETWORK_ERROR"], [502, "BAD_GATEWAY"], [504, "GATEWAY_TIMEOUT"], [0, null]]) {
    assert.equal(cc.isAmbiguousStartError(status, code), true, `${status} ${code}`);
  }
  for (const [status, code] of [[401, "OWNER_AUTH_REQUIRED"], [403, "OWNER_ORIGIN_REJECTED"], [412, "BACKUP_NOT_READY"], [409, "REFRESH_ALREADY_RUNNING"],
    [429, "HTTP_429"], [503, "OWNER_AUTH_NOT_CONFIGURED"], [0, "ABORTED"]]) { // Fix Round 1c: 500 / unmapped 503 are ambiguous (FR1C-2)
    assert.equal(cc.isAmbiguousStartError(status, code), false, `${status} ${code}`);
  }
});

test("FR1-F1b: only a job whose client_request_id matches settles or attaches; anything else is NOT_FOUND", () => {
  const id = "synthetic-request-abc1";
  const running = { job: { state: "RUNNING", active: true, client_request_id: id } };
  assert.equal(cc.matchingRefreshJob(running, id).outcome, "RUNNING");
  const done = { job: { state: "SUCCEEDED", active: false, client_request_id: id } };
  assert.equal(cc.matchingRefreshJob(done, id).outcome, "FINISHED");
  assert.equal(cc.matchingRefreshJob(done, id).job, done.job);
  for (const other of [{ job: { state: "RUNNING", active: true, client_request_id: "someone-else-0001" } },
    { job: { state: "SUCCEEDED", active: false, client_request_id: null } }, { job: { state: "SUCCEEDED" } }, { job: null }, {}, null]) {
    assert.equal(cc.matchingRefreshJob(other, id).outcome, "NOT_FOUND");
  }
  assert.equal(cc.matchingRefreshJob(running, "").outcome, "NOT_FOUND");
});

test("FR1-F1c: the unconfirmed texts never say 'No data changed'; the toolbar never re-POSTs on an ambiguous outcome", () => {
  assert.equal(cc.REFRESH_START_TEXT.UNCONFIRMED, "Refresh start not confirmed — checking status…");
  assert.equal(cc.REFRESH_START_TEXT.NOT_FOUND, "Refresh start not confirmed; no matching job found. Check status before trying again.");
  for (const text of Object.values(cc.REFRESH_START_TEXT)) assert.doesNotMatch(text, /no data changed/i);
  assert.match(toolbar, /isAmbiguousStartError\(/);
  assert.match(toolbar, /matchingRefreshJob\(/);
  assert.match(toolbar, /REFRESH_START_TEXT\.UNCONFIRMED/);
  assert.match(toolbar, /REFRESH_START_TEXT\.NOT_FOUND/);
  // Exactly one POST call site; the ambiguity path only reads status.
  assert.equal((toolbar.match(/startMatchupRefresh\(/g) ?? []).length, 1);
});

// --- F2: wording --------------------------------------------------------------------------------------------------------
test("FR1-F2: FAILED text, 'not restarted automatically', source-neutral auth text, Waiver Center fallback", () => {
  assert.equal(cc.FAILED_REFRESH_TEXT, "Refresh failed — reload before relying on the data; each stage below says what was kept");
  assert.equal(cc.jobResultView({ state: "FAILED", stages: [] }).text, cc.FAILED_REFRESH_TEXT);
  for (const code of ["PROVIDER_RATE_LIMITED", "PROVIDER_UNAVAILABLE", "PROVIDER_TIMEOUT", "PROVIDER_ERROR", "PROVIDER_MALFORMED"]) {
    assert.match(cc.refreshCodeText(code), /not restarted automatically/, code);
    assert.doesNotMatch(cc.refreshCodeText(code), /retried/, code);
  }
  const auth = cc.refreshCodeText("PROVIDER_AUTH_FAILED");
  assert.ok(auth);
  assert.doesNotMatch(auth, /yahoo|nba/i);
  assert.equal(cc.WAIVER_REFRESH_FAILED_TEXT, "The refresh failed. Reload before relying on the data.");
  assert.match(waiverCenter, /WAIVER_REFRESH_FAILED_TEXT/);
  assert.doesNotMatch(waiverCenter, /The refresh failed\. No data was changed\./);
  assert.doesNotMatch(waiverCenter, /Refresh failed\. No data was changed\./);
});

// --- F3: STALE ROSTER "as of" is the import the owner flagged against ----------------------------------------------------
test("FR1-F3: the stale banner's 'as of' comes from flag.roster_as_of, not the current import", () => {
  const view = cc.staleRosterFlagView({ flagPresent: true, verifiedNewerImport: true, flaggedRosterAsOf: "2026-12-25T14:00:00Z" });
  assert.equal(view.flaggedRosterAsOf, "2026-12-25T14:00:00Z");
  assert.equal(cc.staleRosterFlagView({ flagPresent: true, flaggedRosterAsOf: "" }).flaggedRosterAsOf, null);
  assert.equal(cc.staleRosterFlagView({ flagPresent: false, flaggedRosterAsOf: "2026-12-25T14:00:00Z" }).flaggedRosterAsOf, null);
  assert.match(page, /flaggedRosterAsOf: rosterFlag\?\.roster_as_of/);
  const banner = page.slice(page.indexOf("<strong>STALE ROSTER</strong>"), page.indexOf("<strong>STALE ROSTER</strong>") + 300);
  assert.match(banner, /flaggedAsOf/);
  assert.doesNotMatch(banner, /\(as of \{rosterAsOf\}\)/);
});

// --- F4: doc comments match the owner-confirmation rule -------------------------------------------------------------------
test("FR1-F4: matchupView.js comments no longer say a verified newer import clears the flag", () => {
  assert.doesNotMatch(matchupView, /explicit owner reconciliation or a verified newer import only/);
  assert.doesNotMatch(matchupView, /AND a backend roster verdict "available" clears it/);
  assert.match(matchupView, /only the owner's explicit confirmation clears/i);
});

// --- F5: synthetic provider badge ----------------------------------------------------------------------------------------
test("FR1-F5: synthetic_providers === true shows the badge; missing or non-boolean is treated as false", () => {
  assert.equal(cc.SYNTHETIC_BADGE_TEXT, "SYNTHETIC PROVIDER DATA — preview only; not real Yahoo/NBA data");
  assert.equal(cc.syntheticProvidersView({ ...READY, synthetic_providers: true }).show, true);
  for (const controls of [READY, { ...READY, synthetic_providers: false }, { ...READY, synthetic_providers: "true" }, null, undefined]) {
    assert.equal(cc.syntheticProvidersView(controls).show, false);
  }
  assert.match(types, /synthetic_providers\?: boolean/);
  assert.match(toolbar, /data-testid="synthetic-badge"/);
  assert.match(toolbar, /syntheticProvidersView\(/);
  assert.ok(NOW > 0);
});

// --- F6: Waiver Center backup-gate 412 codes ------------------------------------------------------------------------------
test("FR1-F6: Waiver Center shows the same backup messages as matchup, plus the owner texts", () => {
  for (const code of ["BACKUP_DUMP_MISSING", "BACKUP_DUMP_PERMISSIONS", "BACKUP_NOT_CUSTOM_FORMAT", "BACKUP_CHECKSUM_MISMATCH", "BACKUP_RESTORE_UNVERIFIED"]) {
    const text = cc.waiverRefreshBlockedText(code, 412);
    assert.equal(text, cc.refreshBlockedText(code), code);
    assert.doesNotMatch(text, /\//, `${code} never shows a path`);
  }
  assert.equal(cc.waiverRefreshBlockedText("BACKUP_NOT_READY", 412), cc.REFRESH_TEXT.BACKUP);
  assert.equal(cc.waiverRefreshBlockedText("HTTP_412", 412), cc.REFRESH_TEXT.BACKUP);
  assert.equal(cc.waiverRefreshBlockedText("OWNER_AUTH_REQUIRED", 401), cc.waiverRefreshOwnerText("OWNER_AUTH_REQUIRED"));
  assert.equal(cc.waiverRefreshBlockedText("SERVER_ERROR", 500), null);
  assert.match(waiverCenter, /waiverRefreshBlockedText\(/);
});
