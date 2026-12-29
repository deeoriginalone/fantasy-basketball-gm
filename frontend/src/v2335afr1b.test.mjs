// V2.3.3.5A Fix Round 1b: every backend backup-gate code (matchup_refresh.py _not_ready + dump checks) has a concise,
// path-free message; any 412 falls back to the generic backup text even with an unknown code. SYNTHETIC; strings by hand.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as cc from "./commandCenter.js";

const toolbar = readFileSync(new URL("./MatchupRefreshToolbar.tsx", import.meta.url), "utf8");
const CODES = ["BACKUP_GATE_MISCONFIGURED", "BACKUP_IN_FUTURE", "BACKUP_RESTORE_UNVERIFIED", "BACKUP_TOO_OLD", "MANIFEST_INVALID", "MANIFEST_MISSING",
  "MANIFEST_PERMISSIONS", "MANIFEST_UNREADABLE", "RESTORE_NOT_VALIDATED", "BACKUP_DUMP_MISSING", "BACKUP_DUMP_PERMISSIONS", "BACKUP_NOT_CUSTOM_FORMAT",
  "BACKUP_CHECKSUM_MISMATCH"];
const READY = { enabled: true, available: true, blocked_code: null, backup: { state: "READY", code: null }, owner_configured: true, owner_authorized: true };

test("FR1B-1: every backend backup-gate code has its own concise, path-free 'Refresh unavailable' text", () => {
  const seen = new Set();
  for (const code of CODES) {
    const text = cc.refreshBlockedText(code);
    assert.ok(text, code);
    assert.match(text, /^Refresh unavailable: /, code);
    assert.notEqual(text, cc.REFRESH_TEXT.BACKUP, `${code} has a specific message`);
    assert.doesNotMatch(text, /\/|\\|\.json|\.dump/i, `${code} never shows a path or file name`);
    assert.ok(text.length <= 140, `${code} is concise`);
    assert.equal(cc.refreshCodeText(code), text, code);
    assert.equal(cc.waiverRefreshBlockedText(code, 412), text, code);
    seen.add(text);
  }
  assert.equal(seen.size, CODES.length);
  assert.equal(cc.refreshBlockedText("MANIFEST_MISSING"), "Refresh unavailable: no verified backup manifest was found. Run the backup readiness script.");
  assert.equal(cc.refreshBlockedText("BACKUP_TOO_OLD"), "Refresh unavailable: the verified backup is too old. Run the backup readiness script again.");
});

test("FR1B-2: GET controls with a NOT_READY backup and any of these codes disable refresh with that code's text", () => {
  for (const code of CODES) {
    const view = cc.refreshToolbarView({ sources: [], controls: { ...READY, available: false, blocked_code: code, backup: { state: "NOT_READY", code } } }, 0);
    assert.equal(view.disabledReason, cc.refreshBlockedText(code), code);
  }
});

test("FR1B-3: any 412 falls back to the generic backup text, even with an unknown or missing code", () => {
  assert.equal(cc.refreshBlockedText("SOME_FUTURE_GATE_CODE", 412), cc.REFRESH_TEXT.BACKUP);
  assert.equal(cc.refreshBlockedText(null, 412), cc.REFRESH_TEXT.BACKUP);
  assert.equal(cc.refreshBlockedText("HTTP_412", 412), cc.REFRESH_TEXT.BACKUP);
  assert.equal(cc.refreshBlockedText("MANIFEST_MISSING", 412), cc.refreshBlockedText("MANIFEST_MISSING"));
  assert.equal(cc.refreshBlockedText("SOME_FUTURE_GATE_CODE"), null);
  assert.equal(cc.refreshBlockedText("SOME_FUTURE_GATE_CODE", 500), null);
  assert.equal(cc.waiverRefreshBlockedText("SOME_FUTURE_GATE_CODE", 412), cc.REFRESH_TEXT.BACKUP);
  // The toolbar's POST-412 path passes the HTTP status, and an unknown 412 code still blocks the buttons.
  assert.match(toolbar, /refreshBlockedText\(code, httpStatus(?:, accessMode)?\)/); // Personal-Use Access: optional mode argument
  assert.match(toolbar, /httpStatus === 412 && !refreshBlockedText\(code\) \? "BACKUP_NOT_READY"/);
});
