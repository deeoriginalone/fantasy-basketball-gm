// V2.3.3.5A Personal-Use Access (PERSONAL_PRIVATE): no unlock form / secret / lock / owner wording, buttons follow
// owner_authorized + readiness, concise path-free access texts, missing access_mode = OWNER_SESSION. SYNTHETIC; strings by hand.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as cc from "./commandCenter.js";

const read = (name) => readFileSync(new URL(`./${name}`, import.meta.url), "utf8");
const DENIED = "Refresh is available only from your private devices (this device is not on the allowed list). No data changed.";
const ACCESS_CODES = ["PRIVATE_ACCESS_DENIED", "PRIVATE_ACCESS_UNVERIFIED", "PRIVATE_ACCESS_NOT_CONFIGURED", "ACCESS_MODE_INVALID", "OWNER_SESSION_DISABLED"];
const ready = (over = {}) => ({ controls: { enabled: true, available: true, backup: { state: "READY" }, owner_configured: true, owner_authorized: true,
  blocked_code: null, ...over }, sources: [], job: null });
const OWNER_WORDING = /owner|unlock|secret|sign[- ]?in|log ?in|password/i;

test("PA-1: the denied text is the contract text; every access code has a concise, path-free text without owner/unlock wording", () => {
  assert.equal(cc.PRIVATE_ACCESS_TEXT.DENIED, DENIED);
  for (const code of ACCESS_CODES) {
    const text = cc.refreshBlockedText(code, 0, "PERSONAL_PRIVATE");
    assert.equal(typeof text, "string", code);
    assert.ok(text.length > 20 && text.length < 160, `${code}: ${text}`);
    assert.doesNotMatch(text, /\/[a-z]|\\|\.env|FBGM_|CIDR|X-Forwarded/i, `${code} path/config-free`);
    assert.doesNotMatch(text, OWNER_WORDING, `${code} no owner wording`);
    // The same codes are mapped regardless of the mode passed (a response code is authoritative).
    assert.equal(cc.refreshBlockedText(code), text, `${code} mode-independent`);
  }
  assert.equal(cc.refreshBlockedText("PRIVATE_ACCESS_DENIED"), DENIED);
  // Mapped 403/503 access codes are definitive, never an ambiguous start.
  for (const [status, code] of [[403, "PRIVATE_ACCESS_DENIED"], [403, "PRIVATE_ACCESS_UNVERIFIED"], [503, "PRIVATE_ACCESS_NOT_CONFIGURED"], [503, "ACCESS_MODE_INVALID"]]) {
    assert.equal(cc.isAmbiguousStartError(status, code), false, `${status} ${code}`);
  }
});

test("PA-2: accessModeOf — missing => OWNER_SESSION; PERSONAL_PRIVATE from session or controls; any other value fails closed as INVALID", () => {
  assert.equal(cc.accessModeOf(null, null), "OWNER_SESSION");
  assert.equal(cc.accessModeOf({ configured: true }, { owner_configured: true }), "OWNER_SESSION");
  assert.equal(cc.accessModeOf(null, { access_mode: "PERSONAL_PRIVATE" }), "PERSONAL_PRIVATE");
  assert.equal(cc.accessModeOf({ access_mode: "PERSONAL_PRIVATE" }, null), "PERSONAL_PRIVATE");
  assert.equal(cc.accessModeOf({ access_mode: "OWNER_SESSION" }, { access_mode: "OWNER_SESSION" }), "OWNER_SESSION");
  assert.equal(cc.accessModeOf(null, { access_mode: "personal_private" }), "INVALID");
  assert.equal(cc.accessModeOf(null, { access_mode: 7 }), "INVALID");
});

test("PA-3: ownerSessionView in PERSONAL_PRIVATE never shows unlock or lock; OWNER_SESSION and missing mode are unchanged", () => {
  const priv = cc.ownerSessionView({ access_mode: "PERSONAL_PRIVATE", configured: true, authorized: false, insecure_preview: false },
    { access_mode: "PERSONAL_PRIVATE", owner_configured: true, owner_authorized: false });
  assert.equal(priv.privateMode, true);
  assert.equal(priv.showUnlock, false);
  assert.equal(priv.showLock, false);
  assert.equal(priv.authorized, false);
  const privOk = cc.ownerSessionView(null, { access_mode: "PERSONAL_PRIVATE", owner_configured: true, owner_authorized: true });
  assert.equal(privOk.showUnlock, false);
  assert.equal(privOk.showLock, false);
  assert.equal(privOk.authorized, true);
  const invalid = cc.ownerSessionView(null, { access_mode: "BOGUS", owner_configured: true, owner_authorized: false });
  assert.equal(invalid.showUnlock, false, "an invalid mode never offers a secret input");
  assert.equal(invalid.showLock, false);
  // Unchanged OWNER_SESSION behaviour (explicit and missing access_mode).
  for (const mode of [undefined, "OWNER_SESSION"]) {
    const locked = cc.ownerSessionView({ configured: true, authorized: false, ...(mode ? { access_mode: mode } : {}) }, null);
    assert.equal(locked.showUnlock, true, String(mode));
    assert.notEqual(locked.privateMode, true, "OWNER_SESSION keeps the existing view shape (no private flag)");
    const open = cc.ownerSessionView({ configured: true, authorized: true }, { ...(mode ? { access_mode: mode } : {}) });
    assert.equal(open.showLock, true, String(mode));
  }
});

test("PA-4: toolbar buttons in PERSONAL_PRIVATE follow owner_authorized + readiness; denied/unverified/not-configured/invalid show their texts", () => {
  const P = { access_mode: "PERSONAL_PRIVATE" };
  const enabled = cc.refreshToolbarView(ready(P));
  assert.equal(enabled.disabledReason, null);
  assert.ok(enabled.buttons.every((button) => !button.disabled));
  const denied = cc.refreshToolbarView(ready({ ...P, owner_authorized: false, blocked_code: "PRIVATE_ACCESS_DENIED" }));
  assert.equal(denied.disabledReason, DENIED);
  assert.ok(denied.buttons.filter((b) => !b.clientOnly).every((b) => b.disabled));
  assert.equal(denied.buttons.find((b) => b.clientOnly).disabled, false, "RECALCULATE stays available (provider-free)");
  // Fail closed without a blocked_code: denied text, never "Owner controls are locked".
  assert.equal(cc.refreshToolbarView(ready({ ...P, owner_authorized: false })).disabledReason, DENIED);
  assert.equal(cc.refreshToolbarView(ready({ ...P, owner_authorized: undefined })).disabledReason, DENIED);
  assert.equal(cc.refreshToolbarView(ready({ ...P, owner_authorized: false, blocked_code: "PRIVATE_ACCESS_UNVERIFIED" })).disabledReason,
    cc.refreshBlockedText("PRIVATE_ACCESS_UNVERIFIED"));
  assert.equal(cc.refreshToolbarView(ready({ ...P, owner_configured: false, owner_authorized: false })).disabledReason, cc.refreshBlockedText("PRIVATE_ACCESS_NOT_CONFIGURED"));
  assert.equal(cc.refreshToolbarView(ready({ ...P, owner_configured: false, owner_authorized: false, blocked_code: "PRIVATE_ACCESS_NOT_CONFIGURED" })).disabledReason,
    cc.refreshBlockedText("PRIVATE_ACCESS_NOT_CONFIGURED"));
  assert.equal(cc.refreshToolbarView(ready({ owner_configured: false, owner_authorized: false, blocked_code: "ACCESS_MODE_INVALID" })).disabledReason,
    cc.refreshBlockedText("ACCESS_MODE_INVALID"));
  assert.equal(cc.refreshToolbarView(ready({ access_mode: "BOGUS" })).disabledReason, cc.refreshBlockedText("ACCESS_MODE_INVALID"), "unknown mode fails closed");
  for (const over of [{ ...P, owner_authorized: false }, { ...P, owner_configured: false }]) {
    assert.doesNotMatch(cc.refreshToolbarView(ready(over)).disabledReason, OWNER_WORDING);
  }
  // Existing gates still come first in private mode.
  assert.equal(cc.refreshToolbarView(ready({ ...P, enabled: false })).disabledReason, cc.REFRESH_TEXT.CONTROLS);
  assert.equal(cc.refreshToolbarView(ready({ ...P, backup: { state: "BLOCKED" }, blocked_code: "MANIFEST_MISSING" })).disabledReason,
    cc.refreshBlockedText("MANIFEST_MISSING"));
  // OWNER_SESSION (missing access_mode) unchanged.
  assert.equal(cc.refreshToolbarView(ready({ owner_authorized: false })).disabledReason, cc.OWNER_TEXT.LOCKED);
  assert.equal(cc.refreshToolbarView(ready({ owner_configured: false })).disabledReason, cc.OWNER_TEXT.NOT_CONFIGURED);
});

test("PA-5: in PERSONAL_PRIVATE an origin rejection (and any stray owner code) has no owner/unlock wording; OWNER_SESSION texts unchanged", () => {
  for (const code of ["OWNER_ORIGIN_REJECTED", "OWNER_AUTH_REQUIRED", "OWNER_AUTH_NOT_CONFIGURED"]) {
    const text = cc.refreshBlockedText(code, 403, "PERSONAL_PRIVATE");
    assert.equal(typeof text, "string", code);
    assert.doesNotMatch(text, OWNER_WORDING, code);
    const waiver = cc.waiverRefreshBlockedText(code, 403, "PERSONAL_PRIVATE");
    assert.equal(typeof waiver, "string", code);
    assert.doesNotMatch(waiver, OWNER_WORDING, `waiver ${code}`);
  }
  assert.equal(cc.refreshBlockedText("OWNER_ORIGIN_REJECTED", 403), cc.OWNER_TEXT.ORIGIN);
  assert.equal(cc.refreshBlockedText("OWNER_ORIGIN_REJECTED", 403, "OWNER_SESSION"), cc.OWNER_TEXT.ORIGIN);
  assert.match(cc.waiverRefreshBlockedText("OWNER_AUTH_REQUIRED"), /Unlock owner controls/);
  for (const code of ACCESS_CODES) {
    const waiver = cc.waiverRefreshBlockedText(code, 403, "PERSONAL_PRIVATE");
    assert.equal(waiver, cc.refreshBlockedText(code), `waiver ${code}`);
  }
  assert.equal(cc.waiverRefreshBlockedText("PRIVATE_ACCESS_DENIED", 403), DENIED, "code mapped without a mode too");
});

test("PA-6: waiverAccessView — GET controls decide the Waiver Center denied line; missing mode/OWNER_SESSION => nothing", () => {
  assert.deepEqual(cc.waiverAccessView(null), { privateMode: false, blockedText: null });
  assert.deepEqual(cc.waiverAccessView({ owner_authorized: false, owner_configured: true }), { privateMode: false, blockedText: null });
  assert.deepEqual(cc.waiverAccessView({ access_mode: "PERSONAL_PRIVATE", owner_configured: true, owner_authorized: true }), { privateMode: true, blockedText: null });
  assert.deepEqual(cc.waiverAccessView({ access_mode: "PERSONAL_PRIVATE", owner_configured: true, owner_authorized: false, blocked_code: "PRIVATE_ACCESS_DENIED" }),
    { privateMode: true, blockedText: DENIED });
  assert.equal(cc.waiverAccessView({ access_mode: "PERSONAL_PRIVATE", owner_configured: true, owner_authorized: false }).blockedText, DENIED);
  assert.equal(cc.waiverAccessView({ access_mode: "PERSONAL_PRIVATE", owner_configured: false, owner_authorized: false }).blockedText,
    cc.refreshBlockedText("PRIVATE_ACCESS_NOT_CONFIGURED"));
});

test("PA-7: toolbar/WaiverCenter wiring — mode passed to the text helpers, unlock form gated by showUnlock, waiver button disabled when denied", () => {
  const toolbar = read("MatchupRefreshToolbar.tsx");
  assert.match(toolbar, /ownerView\.showUnlock && <form/);
  assert.match(toolbar, /refreshBlockedText\([^)]*accessMode\)/);
  for (const code of ["PRIVATE_ACCESS_NOT_CONFIGURED", "ACCESS_MODE_INVALID"]) assert.match(toolbar, new RegExp(code), `${code} blocks buttons on 503`);
  const waiver = read("WaiverCenter.tsx");
  assert.match(waiver, /waiverAccessView\(/);
  assert.match(waiver, /data-testid="waiver-access-blocked"/);
  assert.match(waiver, /waiverRefreshBlockedText\([^)]*accessMode/);
  assert.match(waiver, /disabled=\{busy \|\| Boolean\(accessBlocked\)\}/);
  assert.doesNotMatch(waiver, /only from your private devices/, "the text lives only in commandCenter.js");
});

test("PA-8: vite dev/preview proxy appends the real client to X-Forwarded-For (xfwd: true); no other proxy option changed", () => {
  const vite = readFileSync(new URL("../vite.config.ts", import.meta.url), "utf8");
  assert.match(vite, /xfwd:\s*true/);
  assert.match(vite, /changeOrigin:\s*true/);
  assert.match(vite, /secure:\s*false/);
});
