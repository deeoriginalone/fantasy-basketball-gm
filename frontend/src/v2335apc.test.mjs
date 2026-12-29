// V2.3.3.5A Personal-Use Access follow-up 2: the STALE ROSTER row "unblock" text (matchupView ROSTER_CHANGED_UNBLOCK) has no
// owner wording in PERSONAL_PRIVATE; OWNER_SESSION / missing access_mode keep the existing text. SYNTHETIC; strings by hand.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as view from "./matchupView.js";

const read = (name) => readFileSync(new URL(`./${name}`, import.meta.url), "utf8");
const OWNER = "Reconcile your roster (owner-authorized Yahoo-only roster refresh, or I HAVE RECONCILED MY ROSTER).";

test("PC-1: rosterChangedUnblockText — private drops owner wording; default / OWNER_SESSION / missing / invalid unchanged", () => {
  assert.equal(view.rosterChangedUnblockText("PERSONAL_PRIVATE"), "Reconcile your roster (Yahoo-only roster refresh, or I HAVE RECONCILED MY ROSTER).");
  assert.doesNotMatch(view.rosterChangedUnblockText("PERSONAL_PRIVATE"), /owner/i);
  for (const mode of [undefined, null, "OWNER_SESSION", "INVALID"]) assert.equal(view.rosterChangedUnblockText(mode), OWNER, String(mode));
});

test("PC-2: opportunityRows takes accessMode (default unchanged) and the page passes the toolbar-reported mode", () => {
  const source = read("matchupView.js");
  assert.match(source, /unblock: rosterChangedUnblockText\(accessMode\)/);
  assert.match(source, /rosterChanged = false, accessMode = null \} = \{\}\)/);
  assert.match(read("matchupView.d.ts"), /accessMode\?: string \| null/);
  assert.match(read("DailyMatchupCommandCenter.tsx"), /opportunityRows\(\{ \.\.\.rowInput, scenarios, rosterChanged, accessMode \}\)/);
});
