// V2.3.3.5 Fix Round 3b — independent QA findings QA-F1 (QA-06), QA-F2 (QA-10) and the disabled-reason aria-describedby note.
// SYNTHETIC fixtures; ported from qa-work/v2335-integrated-usability/qa/v2335.qa.test.mjs (QA's file is not edited).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as cc from "./commandCenter.js";

const toolbar = readFileSync(new URL("./MatchupRefreshToolbar.tsx", import.meta.url), "utf8");
const TODAY = "2026-12-29";
const NOW = Date.parse("2026-12-29T20:00:00Z");
const lineupCard = (lineup, rosterChanged) => cc.actionCenterCards({ lineup, today: TODAY, rows: [], rosterChanged, rosterPlayers: [] })
  .find((item) => item.kind === "LINEUP");

test("FIX3B-QA-F1: roster-changed forces BLOCKED on the LINEUP card for every lineup state", () => {
  const states = {
    notLoaded: { data: null },
    loading: { data: null, loading: true },
    failed: { data: null, failure: { status: 503, code: "X", message: "synthetic" } },
    incomplete: { data: { fantasy_date: TODAY, optimization_status: "INCOMPLETE" } },
    otherDate: { data: { fantasy_date: "2026-12-30", optimization_status: "EXACT" } },
    loaded: { data: { fantasy_date: TODAY, optimization_status: "EXACT", recommended_starters: [], recommended_bench: [] } },
  };
  for (const [name, lineup] of Object.entries(states)) {
    const blocked = lineupCard(lineup, true);
    assert.equal(blocked.readiness.code, "BLOCKED", name);
    assert.match(blocked.readiness.reason, /roster changed/i, name);
    // Without the flag the same states are never BLOCKED-by-flag and never READY when unverified.
    const open = lineupCard(lineup, false);
    assert.notEqual(open.readiness.code, "READY", name);
  }
  // The failure card keeps its technical details behind the BLOCKED badge.
  assert.ok(lineupCard(states.failed, true).technical, "technical details kept");
});

const statusWith = (controls) => ({ sources: [], controls });
const providerButtons = (view) => view.buttons.filter((button) => !button.clientOnly);

test("FIX3B-QA-F2: refresh enabled only when enabled === true, available === true, backup READY and no blocked_code", () => {
  // V2.3.3.5A: the existing rule plus an authorized owner session.
  const ready = { enabled: true, available: true, blocked_code: null, backup: { state: "READY" }, owner_configured: true, owner_authorized: true };
  const ok = cc.refreshToolbarView(statusWith(ready), NOW);
  assert.equal(ok.disabledReason, null);
  assert.ok(providerButtons(ok).every((button) => !button.disabled));
  const cases = {
    enabledFalse: [{ ...ready, enabled: false }, cc.REFRESH_TEXT.CONTROLS],
    enabledMissing: [{ ...ready, enabled: undefined }, cc.REFRESH_TEXT.CONTROLS],
    backupNotReady: [{ ...ready, backup: { state: "NOT_READY", code: "BACKUP_TOO_OLD" } }, cc.refreshBlockedText("BACKUP_TOO_OLD")], // Fix Round 1b: specific gate text
    backupMissing: [{ ...ready, backup: null }, cc.REFRESH_TEXT.BACKUP],
    blockedCode: [{ ...ready, blocked_code: "SOMETHING_NEW" }, null],
    availableFalse: [{ ...ready, available: false }, cc.REFRESH_TEXT.UNAVAILABLE],
  };
  for (const [name, [controls, reason]] of Object.entries(cases)) {
    const view = cc.refreshToolbarView(statusWith(controls), NOW);
    assert.ok(providerButtons(view).every((button) => button.disabled), name);
    assert.ok(view.disabledReason, name);
    if (reason) assert.equal(view.disabledReason, reason, name);
    assert.ok(view.buttons.filter((button) => button.clientOnly).every((button) => !button.disabled), `${name}: RECALCULATE stays enabled`);
  }
});

test("FIX3B-QA-note: disabled buttons describe themselves by a dedicated reason element that renders even when a result is shown", () => {
  assert.match(toolbar, /aria-describedby=\{!button\.clientOnly && disabled \? "v2335-refresh-disabled-reason"/);
  assert.match(toolbar, /id="v2335-refresh-disabled-reason"/);
});
