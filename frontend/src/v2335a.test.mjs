// V2.3.3.5A — Refresh activation (frontend): owner session controls, owner/backup/provider error codes, Waiver Center owner
// messages, and the stale-roster rule (a refresh never clears the owner's flag). SYNTHETIC fixtures; expected strings by hand.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as cc from "./commandCenter.js";

const read = (name) => readFileSync(new URL(`./${name}`, import.meta.url), "utf8");
const toolbar = read("MatchupRefreshToolbar.tsx");
const apiSource = read("api.ts");
const types = read("waiverTypes.ts");
const waiverCenter = read("WaiverCenter.tsx");
const page = read("DailyMatchupCommandCenter.tsx");
const NOW = Date.parse("2026-12-29T12:00:00Z");

const READY = { enabled: true, available: true, blocked_code: null, backup: { state: "READY", code: null }, owner_configured: true, owner_authorized: true };
const statusWith = (controls) => ({ sources: [], controls });
const providerButtons = (view) => view.buttons.filter((button) => !button.clientOnly);

// --- A/C: refresh controls disabled without owner authorization ------------------------------------------------------
test("V2335A-1: provider refresh buttons are enabled only when the existing rule holds AND owner_authorized === true", () => {
  const ok = cc.refreshToolbarView(statusWith(READY), NOW);
  assert.equal(ok.disabledReason, null);
  assert.ok(providerButtons(ok).every((button) => !button.disabled));
  const cases = {
    notAuthorized: [{ ...READY, owner_authorized: false }, cc.OWNER_TEXT.LOCKED],
    blockedOwnerRequired: [{ ...READY, owner_authorized: false, available: false, blocked_code: "OWNER_AUTH_REQUIRED" }, cc.OWNER_TEXT.LOCKED],
    // An older backend that does not report owner fields fails closed.
    ownerFieldsMissing: [{ enabled: true, available: true, blocked_code: null, backup: { state: "READY" } }, cc.OWNER_TEXT.LOCKED],
    authorizedNotBoolean: [{ ...READY, owner_authorized: "true" }, cc.OWNER_TEXT.LOCKED],
    notConfigured: [{ ...READY, owner_configured: false, owner_authorized: false }, cc.OWNER_TEXT.NOT_CONFIGURED],
    notConfiguredCode: [{ ...READY, owner_authorized: false, blocked_code: "OWNER_AUTH_NOT_CONFIGURED" }, cc.OWNER_TEXT.NOT_CONFIGURED],
    // Authorization never overrides the existing gates.
    authorizedButDisabled: [{ ...READY, enabled: false, blocked_code: "REFRESH_CONTROLS_DISABLED" }, cc.REFRESH_TEXT.CONTROLS],
    authorizedButBackup: [{ ...READY, backup: { state: "NOT_READY", code: "BACKUP_STALE" }, blocked_code: "BACKUP_STALE" }, cc.REFRESH_TEXT.BACKUP],
    authorizedButUnavailable: [{ ...READY, available: false }, cc.REFRESH_TEXT.UNAVAILABLE],
  };
  for (const [name, [controls, reason]] of Object.entries(cases)) {
    const view = cc.refreshToolbarView(statusWith(controls), NOW);
    assert.ok(providerButtons(view).every((button) => button.disabled), name);
    assert.equal(view.disabledReason, reason, name);
    assert.ok(view.buttons.filter((button) => button.clientOnly).every((button) => !button.disabled), `${name}: RECALCULATE stays enabled`);
  }
});

test("V2335A-2: owner, backup and provider codes have clear messages; unknown codes fall back (null)", () => {
  assert.match(cc.refreshBlockedText("OWNER_AUTH_REQUIRED"), /unlock owner controls/i);
  assert.match(cc.refreshBlockedText("OWNER_ORIGIN_REJECTED"), /configured owner address/i);
  assert.match(cc.refreshBlockedText("OWNER_AUTH_NOT_CONFIGURED"), /not configured/i);
  assert.match(cc.ownerErrorText("OWNER_AUTH_RATE_LIMITED"), /too many/i);
  assert.match(cc.ownerErrorText("OWNER_AUTH_INVALID"), /not accepted/i);
  assert.match(cc.ownerErrorText("OWNER_AUTH_REQUIRED"), /unlock owner controls/i);
  assert.equal(cc.ownerErrorText("SOMETHING_ELSE"), null);
  assert.equal(cc.ownerErrorText(null), null);
  // Status-only fallbacks when the body has no code.
  assert.match(cc.ownerErrorText(null, 429), /too many/i);
  assert.match(cc.ownerErrorText(null, 401), /not accepted|unlock/i);
  assert.match(cc.ownerErrorText(null, 503), /not configured/i);
  const backup = {
    BACKUP_DUMP_MISSING: /missing/i, BACKUP_DUMP_PERMISSIONS: /permission/i, BACKUP_NOT_CUSTOM_FORMAT: /custom-format/i,
    BACKUP_CHECKSUM_MISMATCH: /checksum/i, BACKUP_RESTORE_UNVERIFIED: /restore/i,
  };
  for (const [code, pattern] of Object.entries(backup)) {
    const text = cc.refreshBlockedText(code);
    assert.match(text, pattern, code);
    assert.match(text, /^Refresh unavailable/, code);
    assert.doesNotMatch(text, /\/|\.dump|backups/i, `${code}: never a path`);
    const view = cc.refreshToolbarView(statusWith({ ...READY, available: false, blocked_code: code, backup: { state: "NOT_READY", code } }), NOW);
    assert.equal(view.disabledReason, text, `${code}: the specific reason is the disabled reason`);
  }
  // Existing generic backup codes keep the generic text.
  for (const code of ["BACKUP_NOT_READY", "BACKUP_NOT_CONFIGURED", "BACKUP_STALE"]) assert.equal(cc.refreshBlockedText(code), cc.REFRESH_TEXT.BACKUP);
  const provider = {
    PROVIDER_AUTH_FAILED: /401\/403/, PROVIDER_RATE_LIMITED: /429/, PROVIDER_UNAVAILABLE: /502/, PROVIDER_TIMEOUT: /timed out/i,
    PROVIDER_ERROR: /500/, PROVIDER_MALFORMED: /malformed/i,
  };
  for (const [code, pattern] of Object.entries(provider)) {
    assert.match(cc.refreshCodeText(code), pattern, code);
    if (code !== "PROVIDER_AUTH_FAILED") assert.match(cc.refreshCodeText(code), /not restarted automatically/i, code);
  }
  assert.equal(cc.refreshCodeText("SOME_NEW_PROVIDER_CODE"), null);
  assert.equal(cc.refreshBlockedText("SOME_NEW_CODE"), null);
});

test("V2335A-3: a failed stage with a provider code shows the readable code text; the backend message still wins", () => {
  const stage = (state, error_code, message = null) => ({ stage: "yahoo_rosters", label: "Yahoo rosters", source: "YAHOO", state, error_code, message });
  const failed = cc.jobResultView({ job_id: "j", state: "FAILED", active: false, message: null, stages: [stage("FAILED", "PROVIDER_RATE_LIMITED")] });
  assert.equal(failed.tone, "failed");
  assert.match(failed.stages[0].message, /429/);
  assert.match(failed.detail, /429/);
  const withMessage = cc.jobResultView({ job_id: "j", state: "FAILED", active: false, message: null, stages: [stage("FAILED", "PROVIDER_TIMEOUT", "Synthetic NBA timeout.")] });
  assert.equal(withMessage.stages[0].message, "Synthetic NBA timeout.");
  const unknown = cc.jobResultView({ job_id: "j", state: "FAILED", active: false, message: "Synthetic.", stages: [stage("FAILED", "WHATEVER_NEW")] });
  assert.equal(unknown.stages[0].message, null);
  assert.equal(unknown.detail, "Synthetic.");
});

test("V2335A-4: ownerSessionView — unlock form only when configured and not authorized; lock when authorized", () => {
  assert.deepEqual(cc.ownerSessionView({ configured: true, authorized: false, insecure_preview: false }, null),
    { configured: true, authorized: false, showUnlock: true, showLock: false, notConfigured: false, insecurePreview: false });
  assert.deepEqual(cc.ownerSessionView({ configured: true, authorized: true, insecure_preview: true }, null),
    { configured: true, authorized: true, showUnlock: false, showLock: true, notConfigured: false, insecurePreview: true });
  assert.deepEqual(cc.ownerSessionView({ configured: false, authorized: false, insecure_preview: false }, null),
    { configured: false, authorized: false, showUnlock: false, showLock: false, notConfigured: true, insecurePreview: false });
  // Session not readable: fall back to the refresh controls.
  assert.equal(cc.ownerSessionView(null, { owner_configured: true, owner_authorized: false }).showUnlock, true);
  assert.equal(cc.ownerSessionView(null, { owner_configured: true, owner_authorized: true }).showLock, true);
  // Nothing known: neither form (no guessing).
  assert.deepEqual(cc.ownerSessionView(null, null),
    { configured: null, authorized: false, showUnlock: false, showLock: false, notConfigured: false, insecurePreview: false });
  // Non-boolean values never unlock anything.
  assert.equal(cc.ownerSessionView({ configured: "yes", authorized: "yes" }, null).showLock, false);
});

// --- Frontend wiring (source checks) ----------------------------------------------------------------------------------
test("V2335A-5: api — credentials same-origin on every request; owner session GET / POST / DELETE", () => {
  assert.match(apiSource, /credentials: "same-origin"/);
  assert.match(apiSource, /getOwnerSession: \(signal\?: AbortSignal\) =>\s*request<OwnerSession>\("\/api\/v1\/owner\/session", \{ signal \}/);
  assert.match(apiSource, /unlockOwner: \(secret: string\) =>\s*request<OwnerSession>\("\/api\/v1\/owner\/session", \{ method: "POST", body: JSON\.stringify\(\{ secret \}\) \}/);
  assert.match(apiSource, /lockOwner: \(\) =>\s*request<OwnerSession>\("\/api\/v1\/owner\/session", \{ method: "DELETE" \}/);
  assert.doesNotMatch(apiSource, /console\./);
  assert.match(types, /owner_authorized\?: boolean/);
  assert.match(types, /owner_configured\?: boolean/);
  assert.match(types, /export interface OwnerSession \{ configured: boolean; authorized: boolean; insecure_preview: boolean(?:; access_mode\?: string \| null)? \}/); // Personal-Use Access: optional access_mode
});

test("V2335A-6: toolbar — labelled password input, cleared on submit, never stored or logged; lock action; owner text in a live region", () => {
  assert.match(toolbar, /<label htmlFor="v2335a-owner-secret"/);
  assert.match(toolbar, /id="v2335a-owner-secret" type="password"/);
  assert.match(toolbar, /<button type="submit"[^>]*>UNLOCK OWNER CONTROLS<\/button>/);
  assert.match(toolbar, />LOCK OWNER CONTROLS<\/button>/);
  // Cleared before the request resolves.
  assert.match(toolbar, /const value = secret;\s*setSecret\(""\);/);
  assert.doesNotMatch(toolbar, /localStorage/);
  assert.doesNotMatch(toolbar, /console\./);
  assert.doesNotMatch(toolbar, /writeStored\([^)]*secret/);
  assert.doesNotMatch(toolbar, /sessionStorage\.setItem\([^)]*secret/);
  // Owner status announced through the existing polite live region.
  assert.match(toolbar, /aria-live="polite"[\s\S]*data-testid="owner-note"/);
  // Owner state is re-read after unlock/lock (buttons follow GET owner_authorized).
  assert.match(toolbar, /api\.unlockOwner\(value\)/);
  assert.match(toolbar, /api\.lockOwner\(\)/);
  assert.match(toolbar, /api\.getOwnerSession\(/);
  // A browser timeout never starts another job: start() is only reachable from the confirmation button.
  assert.equal((toolbar.match(/\bstart\(/g) ?? []).length, 1);
  assert.match(toolbar, /onClick=\{\(\) => \{ void start\(dialogScope\); \}\}/);
});

test("V2335A-7: Waiver Center refresh surfaces owner rejections with a pointer to unlock on /matchup", () => {
  for (const code of ["OWNER_AUTH_REQUIRED", "OWNER_ORIGIN_REJECTED", "OWNER_AUTH_NOT_CONFIGURED"]) {
    const text = cc.waiverRefreshOwnerText(code);
    assert.ok(text, code);
    assert.match(text, /Daily Matchup page \(\/matchup\)/, code);
  }
  assert.match(cc.waiverRefreshOwnerText("OWNER_AUTH_REQUIRED"), /Unlock owner controls/);
  assert.equal(cc.waiverRefreshOwnerText("REFRESH_ALREADY_RUNNING"), null);
  assert.equal(cc.waiverRefreshOwnerText(null), null);
  // Fix Round 1 F6: wired through waiverRefreshBlockedText, which returns the owner text first.
  assert.match(waiverCenter, /waiverRefreshBlockedText\(/);
  assert.equal(cc.waiverRefreshBlockedText("OWNER_AUTH_REQUIRED", 401), cc.waiverRefreshOwnerText("OWNER_AUTH_REQUIRED"));
});

// --- AA: stale-roster flag ---------------------------------------------------------------------------------------------
test("V2335A-8: the roster-changed flag is never cleared by a refresh or elapsed time — only by the owner's confirmation", () => {
  assert.deepEqual(cc.staleRosterFlagView({ flagPresent: false, verifiedNewerImport: true }), { active: false, showReimportPrompt: false, flaggedRosterAsOf: null });
  assert.deepEqual(cc.staleRosterFlagView({ flagPresent: true, verifiedNewerImport: false }), { active: true, showReimportPrompt: false, flaggedRosterAsOf: null });
  // A verified newer import (completed refresh) only PROMPTS; the flag stays active.
  assert.deepEqual(cc.staleRosterFlagView({ flagPresent: true, verifiedNewerImport: true }), { active: true, showReimportPrompt: true, flaggedRosterAsOf: null });
  assert.deepEqual(cc.staleRosterFlagView({ flagPresent: true, verifiedNewerImport: "true" }), { active: true, showReimportPrompt: false, flaggedRosterAsOf: null });
  assert.equal(cc.ROSTER_REIMPORT_PROMPT, "Yahoo roster re-imported and verified — confirm roster matches Yahoo to clear");
  // Page wiring: no automatic clear; the only clearRosterChangeFlag call is the owner's CONFIRM RECONCILIATION handler.
  const calls = page.match(/clearRosterChangeFlag\(browserStorage\(\)/g) ?? [];
  assert.equal(calls.length, 1);
  assert.match(page, /const confirmReconciliation = \(\) => \{\s*if \(!ctx\) return;\s*setRosterFlag\(clearRosterChangeFlag\(browserStorage\(\), ctx\.team_key\)\);/);
  assert.match(page, /staleRosterFlagView\(\{ flagPresent: rosterFlag !== null, verifiedNewerImport: flagState\.clearedByRefresh,/);
  assert.doesNotMatch(page, /if \(!ctx \|\| !flagState\.clearedByRefresh\) return;/);
  assert.match(page, /data-testid="roster-reimport-prompt"/);
});
