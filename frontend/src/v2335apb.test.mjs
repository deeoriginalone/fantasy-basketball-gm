// V2.3.3.5A Personal-Use Access follow-up: the /matchup roster-changed banner's refresh-source line has no owner wording in
// PERSONAL_PRIVATE; OWNER_SESSION and a missing access_mode keep the existing text. SYNTHETIC; strings by hand.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as cc from "./commandCenter.js";

const read = (name) => readFileSync(new URL(`./${name}`, import.meta.url), "utf8");

test("PB-1: rosterRefreshSourceText — private mode drops owner wording; OWNER_SESSION / missing / invalid unchanged", () => {
  assert.equal(cc.rosterRefreshSourceText("PERSONAL_PRIVATE"), "Source to refresh: Yahoo roster (Yahoo-only refresh).");
  for (const mode of ["OWNER_SESSION", undefined, null, "INVALID"]) {
    assert.equal(cc.rosterRefreshSourceText(mode), "Source to refresh: Yahoo roster (owner-authorized Yahoo-only refresh).", String(mode));
  }
  assert.doesNotMatch(cc.rosterRefreshSourceText("PERSONAL_PRIVATE"), /owner/i);
});

test("PB-2: the banner uses the helper with the toolbar-reported access mode (no hard-coded owner text)", () => {
  const page = read("DailyMatchupCommandCenter.tsx");
  assert.doesNotMatch(page, /owner-authorized Yahoo-only refresh/);
  assert.match(page, /rosterRefreshSourceText\(accessMode\)/);
  assert.match(page, /<MatchupRefreshToolbar[^>]*onAccessMode=/);
  const toolbar = read("MatchupRefreshToolbar.tsx");
  assert.match(toolbar, /onAccessMode\?\.\(accessMode\)/);
});
