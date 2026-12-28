// V2.2.1 fix round 1 (Guardian review-r1 conditions 4, 5, 6, 7, 8, 9, 10; QA D1-D3). Synthetic fixtures only.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as tx from "./transactionEligibility.js";
import * as view from "./matchupView.js";

const source = (name) => readFileSync(new URL(`./${name}`, import.meta.url), "utf8");
const page = source("DailyMatchupCommandCenter.tsx");
const waiver = source("WaiverCenter.tsx");

const CHECKS = ["Transaction timing (roster locks and the Yahoo transaction deadline) is not verified."];
const entry = (type, state, capacity, basis = "NONE", reasons = [`Synthetic ${type} reason.`]) => ({ transaction_type: type, state,
  capacity, basis, label: `${type}: ${state}`, reasons, unverified_checks: CHECKS });
const OWNER_TEXT = "Owner-observed (not provider-verified): with an open regular roster spot, an ADD was accepted while a player stayed in IL after losing IL eligibility. This app has not verified the rule, and Yahoo may apply it differently.";
const LIMIT_REASON = "Weekly acquisition limit reached: Yahoo reports 4 of 4 adds used for the current week.";
const HOLDOVER = { player_id: 10140, player_name: "Synthetic Holdover", roster_slot: "IL", yahoo_status: "D", eligible_positions: ["PG"], il_state: "POSSIBLE_IL_HOLDOVER" };
const UNKNOWN = { player_id: 10141, player_name: "Synthetic Unknown", roster_slot: "IL", yahoo_status: "O", eligible_positions: null, il_state: "IL_ELIGIBILITY_UNKNOWN" };

const ownerElig = (limit = 1) => ({ state: "YAHOO_CHECK_REQUIRED", label: "YAHOO CHECK REQUIRED", headline: "h", reasons: ["Synthetic holdover reason."],
  il_holdovers: [HOLDOVER],
  by_transaction_type: [entry("ADD_ONLY", "OWNER_OBSERVED_RULE", "SUPPORTED", "OWNER_OBSERVED_RULE"), entry("ADD_DROP", "ADDITIONAL_CHECK_REQUIRED", "REQUIRES_DROP"),
    entry("MOVE_TO_IL_THEN_ADD", "ADDITIONAL_CHECK_REQUIRED", "NOT_AVAILABLE")],
  owner_observed_rule: OWNER_TEXT, owner_rule_add_limit: limit, weekly_adds_remaining: 3, weekly_add_limit: 4, weekly_adds_state: "available" });
const fullElig = () => ({ ...ownerElig(), owner_observed_rule: null, owner_rule_add_limit: null,
  by_transaction_type: [entry("ADD_ONLY", "ADDITIONAL_CHECK_REQUIRED", "NOT_AVAILABLE"), entry("ADD_DROP", "ADDITIONAL_CHECK_REQUIRED", "REQUIRES_DROP"),
    entry("MOVE_TO_IL_THEN_ADD", "ADDITIONAL_CHECK_REQUIRED", "NOT_AVAILABLE")] });
const limitElig = (holdovers = [HOLDOVER]) => ({ state: "BLOCKED", label: "BLOCKED",
  headline: "Yahoo reports the weekly acquisition limit is reached; no add is actionable this week.",
  reasons: [LIMIT_REASON, "Synthetic holdover reason."], il_holdovers: holdovers,
  by_transaction_type: ["ADD_ONLY", "ADD_DROP", "MOVE_TO_IL_THEN_ADD"].map((type) => entry(type, "BLOCKED", type === "ADD_ONLY" ? "SUPPORTED" : "REQUIRES_DROP", "NONE", [LIMIT_REASON])),
  owner_observed_rule: null, owner_rule_add_limit: null, weekly_adds_remaining: 0, weekly_add_limit: 4, weekly_adds_state: "available" });
const unknownElig = () => ({ ...fullElig(), il_holdovers: [UNKNOWN], reasons: ["Synthetic unknown reason."] });

test("FIX1-04 (Guardian 4): BLOCKED leads the IL notice with the weekly-limit reason; no owner wording under BLOCKED", () => {
  for (const notice of [tx.ilNotice(limitElig()), tx.ilNotice(limitElig([]))]) {
    assert.match(notice.summary, /^BLOCKED — weekly acquisition limit reached/);
    assert.doesNotMatch(notice.summary, /activation is not required|owner-observed/i);
    assert.equal(notice.ownerRule, null);
  }
  const banner = view.eligibilityBanner(view.eligibilityView({ transaction_eligibility: limitElig() }));
  assert.match(banner.summary, /^BLOCKED — weekly acquisition limit reached/);
  assert.match(tx.ilNotice({ ...limitElig(), weekly_adds_remaining: null, reasons: ["Roster capacity is undetermined."] }).summary, /^BLOCKED/);
});

test("FIX1-04 (Guardian 4): unknown-eligibility occupants are never described as 'no longer listed'", () => {
  for (const eligibility of [unknownElig(), { ...unknownElig(), il_holdovers: [UNKNOWN, HOLDOVER] }]) {
    const notice = tx.ilNotice(eligibility);
    const banner = view.eligibilityBanner(view.eligibilityView({ transaction_eligibility: eligibility }));
    for (const text of [notice.summary, banner.summary]) {
      assert.match(text, /IL eligibility unknown: Synthetic Unknown/);
      assert.doesNotMatch(text.split("IL eligibility unknown")[1], /no longer list/i);
    }
  }
  const mixed = tx.ilNotice({ ...unknownElig(), il_holdovers: [UNKNOWN, HOLDOVER] }).summary;
  assert.match(mixed, /Possible IL holdover: Synthetic Holdover/);
});

test("FIX1-05 (Guardian 5): a verified exhausted weekly limit reads BLOCKED — WEEKLY ACQUISITION LIMIT REACHED, never 'not verified'", () => {
  assert.equal(tx.weeklyLimitReached(limitElig()), true);
  assert.equal(tx.weeklyLimitReached({ ...limitElig(), weekly_adds_state: "stale" }), false);
  assert.equal(tx.weeklyLimitReached(ownerElig()), false);
  for (const verdict of ["SUPPORTED_ADD", "HYPOTHETICAL_YAHOO_CHECK"]) {
    const shown = tx.displayVerdict(verdict, null, limitElig());
    assert.equal(shown.text, "BLOCKED — WEEKLY ACQUISITION LIMIT REACHED");
    assert.equal(shown.code, "BLOCKED");
  }
  assert.equal(tx.displayVerdict("SUPPORTED_ADD", tx.OWNER_BASIS, limitElig()).text, "BLOCKED — WEEKLY ACQUISITION LIMIT REACHED");
  assert.equal(tx.displayVerdict("WATCH_ONLY", null, limitElig()).text, "WATCH ONLY");
  assert.equal(tx.typeActionable(limitElig(), "ADD_ONLY"), false, "still fail closed");
});

test("FIX1-07 (Guardian 7 / QA D2): R=1 with 4 owner-rule candidates -> one note in the strip and 'alternative' chips", () => {
  const board = { candidates: [11, 12, 13, 14].map((id) => ({ player_id: id, transaction_basis: tx.OWNER_BASIS })),
    decision_support: { options: [{ player_id: 11, transaction_basis: tx.OWNER_BASIS }, { player_id: 15, transaction_basis: null }] } };
  const count = tx.ownerRuleCount(board);
  assert.equal(count, 4);
  const strip = tx.transactionStatusStrip(ownerElig(1), count);
  assert.equal(strip.ownerNote, "Up to 1 add(s) fit the open regular spot(s); choose one");
  const alt = tx.ownerAlternatives(ownerElig(1), count);
  assert.equal(alt.alternative, true);
  const chip = tx.displayVerdict("SUPPORTED_ADD", tx.OWNER_BASIS, ownerElig(1), { alternative: alt.alternative });
  assert.match(chip.text, /ALTERNATIVE/);
  assert.equal(tx.transactionStatusStrip(ownerElig(1), 1).ownerNote, null);
  assert.equal(tx.ownerAlternatives(ownerElig(1), 1).alternative, false);
  assert.equal(tx.transactionStatusStrip(fullElig(), 4).ownerNote, null, "R=0: no owner note");
  assert.equal(tx.transactionStatusStrip(ownerElig(2), 4).ownerNote, "Up to 2 add(s) fit the open regular spot(s); choose up to 2");
  // Fail closed: an owner rule without the backend's limit still marks every owner row as an alternative.
  assert.equal(tx.ownerAlternatives({ ...ownerElig(), owner_rule_add_limit: undefined }, 2).alternative, true);
  assert.match(waiver, /strip\.ownerNote/);
  assert.match(page, /strip\.ownerNote/);
});

test("FIX1-08 (Guardian 8): owner-observed text only in the notice's ownerRule, once, and only when the rule applies", () => {
  const owner = tx.ilNotice(ownerElig());
  assert.equal(owner.ownerRule, OWNER_TEXT);
  assert.doesNotMatch(owner.summary, /Owner-observed \(not provider-verified\)|activation is not required/i);
  const full = tx.ilNotice(fullElig());
  assert.equal(full.ownerRule, null);
  assert.doesNotMatch(full.summary, /owner-observed|activation is not required/i);
  const banner = view.eligibilityBanner(view.eligibilityView({ transaction_eligibility: fullElig() }));
  assert.doesNotMatch(banner.summary, /owner-observed|activation is not required/i);
  assert.equal(banner.owner_rule, null);
  const rows = view.ilHoldoverRows({ capacity: { transaction_eligibility: fullElig(), assignments: [
    { player_id: 10140, player_name: "Synthetic Holdover", slot_kind: "injury", roster_slot: "IL", il_state: "POSSIBLE_IL_HOLDOVER" }] } });
  assert.doesNotMatch(rows[0].transaction_status, /owner-observed/i);
});

// --- FIX1-06: banned user-facing wording in the four frontend sources (string literals and JSX text). ---------------
/** Remove // and /* comments while keeping strings, template literals and JSX text (a small scanner, not a parser). */
function stripComments(text) {
  let out = "";
  let i = 0;
  const stack = [];
  let mode = "code";
  let quote = "";
  while (i < text.length) {
    const c = text[i];
    const n = text[i + 1];
    if (mode === "code") {
      if (c === "/" && n === "/" && !/[:\\]$/.test(out.slice(-1))) { while (i < text.length && text[i] !== "\n") i += 1; continue; }
      if (c === "/" && n === "*") { const end = text.indexOf("*/", i + 2); i = end < 0 ? text.length : end + 2; continue; }
      if (c === "\"" || c === "'") { mode = "string"; quote = c; }
      else if (c === "`") { mode = "template"; }
      else if (c === "{") stack.push("code");
      else if (c === "}" && stack.length && stack[stack.length - 1] === "template") { stack.pop(); mode = "template"; }
      else if (c === "}") stack.pop();
      out += c; i += 1; continue;
    }
    if (mode === "string") {
      if (c === "\\") { out += c + (n ?? ""); i += 2; continue; }
      if (c === quote || c === "\n") mode = "code";
      out += c; i += 1; continue;
    }
    if (c === "\\") { out += c + (n ?? ""); i += 2; continue; }
    if (c === "`") { mode = "code"; out += c; i += 1; continue; }
    if (c === "$" && n === "{") { stack.push("template"); mode = "code"; out += "${"; i += 2; continue; }
    out += c; i += 1;
  }
  return out;
}

const BANNED = [/\ballowed\b/i, /\blegal\b/i, /\byahoo permits\b/i, /\bsafe until\b/i, /\bwill play\b/i, /\bverified il holdover\b/i];
// Allow-list: none needed. Internal identifiers such as the state code VERIFIED_IL_HOLDOVER (underscored, never
// produced by the backend) do not match the spaced user-facing phrase; former `allowed` helper names were renamed.
const ALLOW = [];

test("FIX1-06 (Guardian 6 / QA D1): no banned wording in matchupView.js, DMCC, transactionEligibility.js or WaiverCenter.tsx", () => {
  assert.doesNotMatch(stripComments("const a = 1; // legal\n/* allowed */ const b = 'x';"), /legal|allowed/);
  assert.match(stripComments("const a = \"legal\";"), /legal/);
  for (const name of ["matchupView.js", "DailyMatchupCommandCenter.tsx", "transactionEligibility.js", "WaiverCenter.tsx"]) {
    const code = stripComments(source(name));
    code.split("\n").forEach((line, index) => {
      for (const pattern of BANNED) {
        if (pattern.test(line) && !ALLOW.some((allowed) => allowed.test(line))) assert.fail(`${name}:${index + 1} ${pattern} → ${line.trim()}`);
      }
    });
  }
  assert.match(page, /Usable starts \(confirmed\)/);
  assert.equal(view.ilStateText("VERIFIED_IL_HOLDOVER"), view.ilStateText("POSSIBLE_IL_HOLDOVER"));
});

test("FIX1-09 (QA D3): a row outside the checked scenario batch points to Compare a player", () => {
  assert.match(page, /Not in checked batch — use Compare a player/);
  assert.doesNotMatch(page, /NOT VERIFIED \(not checked\)/);
});

test("FIX1-10 (nit): refs are lazily initialised (no factory call on every render)", () => {
  assert.doesNotMatch(page, /useRef\((createLatestGuard|createDebouncer|boundedCache)/);
  assert.match(page, /useLazyRef/);
});
