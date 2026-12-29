// SYNTHETIC FIXTURES ONLY: every API response below is fabricated test data served through page.route.
// No real league, roster, schedule or provider data is used, and no request leaves the browser.
import { expect, test, type Locator, type Page, type Route } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const LEAGUE = "478.l.50505";
const TEAM = "478.l.50505.t.9";
const TODAY = "2026-12-26";
const SNAPSHOT = "2026-12-26T15:17:30Z";

const completeness = {
  version: "nba-team-schedule-completeness-v1", state: "COMPLETE", season: "2026-27", regular_season_games: 1230,
  expected_regular_season_games: 1230, teams: 30, expected_teams: 30, snapshot_imported_at: SNAPSHOT,
  reasons: [], verified_team_assignments: 3, unverified_team_assignments: 1,
};

type Row = Record<string, unknown>;
const player = (id: string, name: string, slot: string, overrides: Row = {}): Row => ({
  player_id: id, player_name: name, slot, eligible_positions: ["PG", "G"], yahoo_status: null,
  status_state: "NO_CURRENT_YAHOO_DESIGNATION", status_label: null, status_detail: null,
  historical_fp_g: 31.25, historical_fp_g_state: "available", historical_fp_g_as_of: SNAPSHOT,
  model_production_value: 30.1, model_production_label: "Synthetic historical blend", historical_value_detail: "Synthetic",
  historical_value_state: "available", historical_value_as_of: null, scheduled_opportunity_games: 1,
  actual_recorded_points: null, actual_recorded_points_state: "NOT_LOADED", projection_status: "UNAVAILABLE_PROJECTION",
  valuation_label: "HISTORICAL_FP_G", schedule_state: "COMPLETE", known_scheduled_games: 1, completed_games: 0,
  uncertain: false, explanation: [`Synthetic explanation for ${name}.`], nba_team: "SYN",
  games: [{ game_id: `00226${id.padStart(5, "0")}`, game_date: TODAY, home_team: "SYN", away_team: "LAL",
    opponent: "LAL", home_away: "HOME", status_label: "7:00 pm ET" }],
  ...overrides,
});

function lineup(date: string, overrides: Row = {}): Row {
  const starters = [
    player("101", "Synthetic Guard", "PG"),
    player("102", "Synthetic Wing", "SF", { eligible_positions: ["SF"], games: [{ game_id: "0022600999", game_date: date,
      home_team: "BOS", away_team: "SYN", opponent: "BOS", home_away: "AWAY", status_label: "4:30 pm ET" }] }),
    player("105", "Synthetic Util Forward", "UTIL", { eligible_positions: ["PF", "UTIL"] }),
  ];
  const bench = [
    player("103", "Synthetic Resting Center", "BN", { eligible_positions: ["C"], schedule_state: "COMPLETE",
      known_scheduled_games: 0, scheduled_opportunity_games: 0, games: [] }),
    player("104", "Synthetic Unknown Forward", "BN", { eligible_positions: ["PF"], schedule_state: "UNKNOWN",
      known_scheduled_games: null, scheduled_opportunity_games: null, games: [], nba_team: null, uncertain: true,
      status_state: "UNKNOWN" }),
    player("106", "Synthetic Finished Big", "BN", { schedule_state: "COMPLETE", known_scheduled_games: 0, completed_games: 1,
      scheduled_opportunity_games: 0, games: [{ game_id: "0022600777", game_date: date, home_team: "SYN", away_team: "IND",
        opponent: "IND", home_away: "HOME", status_label: "Final" }] }),
  ];
  return {
    model_version: "daily-lineup-exact-assignment-v1", valuation_model_version: "waiver-season-blend-phase8",
    schedule_status_version: "nba-schedule-status-code-v1", schedule_completeness_version: "nba-team-schedule-completeness-v1",
    league_key: LEAGUE, team_key: TEAM, fantasy_date: date, timezone: "America/Los_Angeles", generated_at: "2026-12-26T20:00:00Z",
    plan_kind: "CONDITIONAL", executable: false, optimization_status: "EXACT", objective: "Synthetic objective",
    current_lineup: null, current_lineup_state: "UNAVAILABLE", recommended_starters: starters, recommended_bench: bench,
    open_starting_slots: [{ slot: "C", reason: "Synthetic: no eligible player with a game." }],
    // Backend-shaped: START for every recommended starter (the date-specific saved lineup is unavailable), BENCH only for
    // unselected players with a playable game (none here).
    suggested_changes: starters.map((row) => ({ player_id: row.player_id, player_name: row.player_name, action: "START",
      slot: row.slot, reason: "Exact roster-wide slot assignment under persisted Yahoo position eligibility." })),
    known_playable_starts: 2, confirmed_open_slot_count: 1, unresolved_open_slot_count: 0,
    historical_value_basis: "Historical Yahoo-rule fantasy points per game; not a future projection.",
    known_value_total: 62.5, value_complete: true, schedule_coverage: "PARTIAL", schedule_completeness: completeness,
    game_status_uncertainty: [], source_freshness: { schedule: SNAPSHOT, roster: "2026-12-26T14:00:00Z" },
    uncertainty: ["Synthetic uncertainty note."], blockers: [], limitations: ["Synthetic limitation: conditional, read-only plan."],
    ...overrides,
  };
}

function plan(): Row {
  const days = Array.from({ length: 14 }, (_, index) => {
    const date = new Date(`${TODAY}T00:00:00Z`);
    date.setUTCDate(date.getUTCDate() + index);
    const day = date.toISOString().slice(0, 10);
    // V2: the rest-of-week days (Sat + Sun) carry assignments and complete historical values; later days do not.
    const assigned = index < 2 ? lineup(day) as { recommended_starters: Row[]; recommended_bench: Row[] } : null;
    return {
      fantasy_date: day, optimization_status: index % 3 ? "QUALIFIED" : "EXACT",
      recommended_starters: assigned?.recommended_starters ?? [], recommended_bench: assigned?.recommended_bench ?? [],
      open_starting_slots: [], known_playable_starts: 5, known_unstarted_games: index === 0 ? 1 : 0,
      benched_players_with_games: index === 0 ? [{ player_id: "106", player_name: "Synthetic Finished Big", eligible_positions: ["PG"], known_scheduled_games: 1 }] : [],
      unfilled_starting_opportunities: 0, confirmed_open_slot_count: index === 0 ? 1 : 0, unresolved_open_slot_count: index % 2,
      known_scheduled_games: 6, players_with_unknown_schedule: index % 2, historical_value_basis: "Historical",
      known_value_total: index < 2 ? 62.5 + index * 7.5 : null, value_complete: index < 2, schedule_coverage: index % 2 ? "PARTIAL" : "COMPLETE",
      game_status_uncertainty: [], source_freshness: {}, uncertainty: [], blockers: [],
    };
  });
  return {
    model_version: "lineup-14-day-conditional-plan-v1", lineup_model_version: "daily-lineup-exact-assignment-v1",
    valuation_model_version: "waiver-season-blend-phase8", schedule_status_version: "nba-schedule-status-code-v1",
    league_key: LEAGUE, team_key: TEAM, timezone: "America/Los_Angeles", generated_at: "2026-12-26T20:00:00Z",
    window_start: days[0].fantasy_date, window_end: days[13].fantasy_date, window_days: 14, plan_kind: "CONDITIONAL",
    executable: false, overall_status: "QUALIFIED", objective: "Synthetic", days,
    summary: { days: 14, days_by_optimization_status: { EXACT: 5, QUALIFIED: 9, INCOMPLETE: 0 }, days_by_schedule_coverage: {},
      total_known_playable_starts: 70, total_open_starting_slots: 0, total_confirmed_open_slots: 0, total_unresolved_open_slots: 7,
      total_known_unstarted_games: 0, days_with_open_starting_slots: [], days_with_confirmed_open_slots: [], days_with_unknown_game_status: [] },
    schedule_completeness: completeness, source_freshness: {}, uncertainty: [], blockers: [], limitations: [],
  };
}

const rosters = [{
  league_key: LEAGUE, team_key: TEAM, team_name: "Synthetic Box Score Team", roster_data_status: "available",
  roster_source: "yahoo", roster_as_of: "2026-12-26T14:00:00Z",
  players: [
    { id: 101, yahoo_player_id: "y101", player_name: "Synthetic Guard", team: "SYN", position: "PG,G", status: null, roster_position: "BN" },
    { id: 102, yahoo_player_id: "y102", player_name: "Synthetic Wing", team: "SYN", position: "SF", status: null, roster_position: "SF" },
    { id: 103, yahoo_player_id: "y103", player_name: "Synthetic Resting Center", team: "SYN", position: "C", status: null, roster_position: "C" },
    { id: 105, yahoo_player_id: "y105", player_name: "Synthetic Util Forward", team: "SYN", position: "PF", status: null, roster_position: "Util" },
    { id: 106, yahoo_player_id: "y106", player_name: "Synthetic Finished Big", team: "SYN", position: "PG,G", status: null, roster_position: "BN" },
  ],
}, { league_key: LEAGUE, team_key: `${LEAGUE}.t.1`, team_name: "Other Synthetic Team", roster_data_status: "available",
  roster_source: "yahoo", roster_as_of: null, players: [] }];

// --- V2 Weekly Points Maximizer synthetic fixtures (fabricated; no real player, league or provider data) ---
const IMPORTED = "2026-12-26T15:17:04Z";
const production = (value: number, current: number | null) => ({ value, current_season_value: current, basis: "CURRENT_SEASON_BLENDED",
  label: "Synthetic blend", math: "Synthetic" });
const candidate = (id: number, name: string, overrides: Row = {}): Row => ({
  player_id: id, player_name: name, roster_decision: "unavailable",
  availability_classification: "UNROSTERED_FROM_COMPLETE_ROSTER_SNAPSHOT",
  availability_evidence: { classification: "UNROSTERED_FROM_COMPLETE_ROSTER_SNAPSHOT", label: "UNROSTERED — CONFIRM FA/WAIVER STATE IN YAHOO",
    actionable: true, source: "Yahoo rosters", imported_at: IMPORTED, detail: "Synthetic availability detail." },
  ...overrides,
});
const seasonEvidence = (value: number, games: number) => ({ value, games, season: "2026-27", label: "Synthetic season evidence" });
const SCHEDULE_OMITTED = "synthetic stale schedule for at least one comparable player (unknown, never zero), so schedule is omitted for every pair.";
function swap(addId: number, addName: string, dropId: number, dropName: string, options: { decision?: string; explanation?: Row; drop?: Row } = {}): Row {
  return {
    add_player: candidate(addId, addName, { ros: seasonEvidence(24.2, 19), schedule: { rest_of_season_games: 50 } }),
    drop_player: candidate(dropId, dropName, { availability_classification: "ROSTERED_BY_MANAGER",
      roster_decision: "review_replacement", ros: seasonEvidence(19.6, 30), schedule: { rest_of_season_games: 52 }, ...options.drop }),
    mode: "this_week", decision: options.decision ?? "ADD", reasons: [`Synthetic backend reason for ${addName}.`], limitations: [],
    comparison: { explanation: {
      horizon: "Rest of Week", window_start: TODAY, window_end: "2026-12-27", comparison_type: "ADD_DROP", add_player_id: addId,
      add_name: addName, drop_player_id: dropId, drop_name: dropName, add_production: production(23.7, 24.2), drop_production: production(19.0, 19.6),
      production_gap: 4.7, add_games: 2, drop_games: 1, add_window_points: 47.4, drop_window_points: 19, window_points_gap: 28.4,
      statement: `Synthetic statement for ${addName}.`, primary_reason: `Synthetic production lead for ${addName}`, omitted: {},
      permanent_drop: null, ...options.explanation,
    } },
  };
}
const permanentBase: Row = { horizon: "Rest of Week", window_gain: 12.5, add_value: 22, drop_value: 15, add_current_season_value: 21,
  drop_current_season_value: 14, replacement_player_id: 900, replacement_name: "Synthetic Replacement Big", replacement_value: 16.2,
  drop_excess: 0, drop_rest_of_season_games: 40, drop_window_games: 2, drop_games_after_window: 38, permanent_cost: 0, supported: true,
  lower_cost_drop: null, detail: "Synthetic permanent-drop detail." };
const acquisition = (overrides: Row = {}): Row => ({
  state: "available", source: "Synthetic league teams resource", as_of: "2026-12-26T15:16:44Z", weekly_adds_used: 1,
  weekly_adds_remaining: 3, weekly_add_limit: 4, yahoo_week: 9, current_priority: 4, claim_clear_at: null, rules: ["Synthetic rule"],
  detail: "Synthetic: 1 of 4 weekly adds used in Yahoo week 9.",
  data_quality: { state: "available", source: "Synthetic", as_of: "2026-12-26T15:16:44Z", detail: "Synthetic acquisition evidence." },
  ...overrides,
});
// V2.1: roster capacity is reported with every waiver payload; "available" + a determined shape is the only open gate.
const availableCapacity: Row = { state: "available", transaction_shape: "ADD_DROP", headline: "Synthetic: roster capacity verified.",
  short_reason: null, blockers: [], assignments: [], assignment_as_of: "2026-12-26T15:17:04Z",
  // V2.2: the shared transaction eligibility; only CLEAR can make a pair actionable.
  transaction_eligibility: { state: "CLEAR", label: "CLEAR", headline: "Synthetic: no IL holdover.", reasons: [], il_holdovers: [],
    by_transaction_type: ["ADD_ONLY", "ADD_DROP", "MOVE_TO_IL_THEN_ADD"].map((transaction_type) => ({ transaction_type, capacity: transaction_type === "ADD_ONLY" ? "SUPPORTED" : "REQUIRES_DROP", state: "CLEAR", basis: "PERSISTED_EVIDENCE", label: "CLEAR", reasons: [] as string[], unverified_checks: [] as string[] })) } };
function transactions(mode: string, overrides: Row = {}): Row {
  return {
    league_key: LEAGUE, team_key: TEAM, team_name: "Synthetic Box Score Team", mode, generated_at: "2026-12-26T20:00:00Z",
    model_version: "synthetic", decision: "ADD", decision_reasons: ["Synthetic decision reason."],
    top_supported_transactions: [
      swap(201, "Synthetic Sharpshooter", 103, "Synthetic Resting Center", { explanation: {
        statement: "Synthetic production. Schedule is not part of this comparison: synthetic.", omitted: { schedule: SCHEDULE_OMITTED } } }),
      swap(202, "Synthetic Comeback Guard", 103, "Synthetic Resting Center", { explanation: {
        add_production: production(22.51, 19.03), drop_production: production(19.04, 21.6) } }),
      swap(209, "Synthetic Hold Candidate", 104, "Synthetic Unknown Forward", { decision: "INSUFFICIENT EVIDENCE" }),
      swap(203, "Synthetic Stream Wing", 106, "Synthetic Finished Big", { decision: "STREAM", explanation: { permanent_drop: permanentBase } }),
      swap(204, "Synthetic Rim Runner", 105, "Synthetic Util Forward", { explanation: { permanent_drop: { ...permanentBase, drop_value: 25,
        replacement_value: 20, drop_excess: 5, permanent_cost: 190, supported: false,
        lower_cost_drop: { player_id: 103, player_name: "Synthetic Resting Center", net: 0.2, window_points_gap: 3, permanent_cost: 0 } } } }),
      swap(205, "Synthetic Sixth Option", 103, "Synthetic Resting Center"),
    ],
    watch_transactions: [swap(208, "Synthetic Watch Wing", 104, "Synthetic Unknown Forward", { decision: "WATCH" })],
    evaluated_pair_count: 7, supported_pair_count: 6, watch_pair_count: 1, excluded_pair_count: 0, excluded_pair_reasons: {},
    data_quality: { acquisition_value: { state: "missing", source: "Synthetic", as_of: null,
      detail: "Synthetic: current rolling priority and transaction evidence are unverified." },
      // V2.3.1 FR1: the backend roster freshness verdict (the real transactions read always reports it).
      roster: { state: "available", source: "Synthetic Yahoo rosters", as_of: "2026-12-26T14:00:00Z", detail: "Synthetic roster freshness." } },
    acquisition_context: acquisition(), limitations: ["Synthetic waiver limitation."], roster_capacity: availableCapacity,
    ...overrides,
  };
}
// r2 F6: the scenario's window_start is the window's first Pacific date (TOMORROW starts the day after TODAY).
const startFor = (window: string) => (window === "tomorrow" ? "2026-12-27" : TODAY);
function scenario(addId: number, dropId: number, window: string, custom?: { starts: number; delta: number }): Row {
  if (custom) {
    const base = scenario(201, dropId, window);
    return { ...base, add_player_id: addId, add_player_name: `Synthetic ${addId}`,
      totals: { ...(base.totals as Row), scenario_usable_starts: 10 + custom.starts, usable_starts_delta: custom.starts },
      historical_rate_estimate: { ...(base.historical_rate_estimate as Row), scenario: 300 + custom.delta, delta: custom.delta } };
  }
  const available = addId === 201;
  return {
    model_version: "lineup-add-drop-scenario-v1", league_key: LEAGUE, team_key: TEAM, generated_at: "2026-12-26T20:00:00Z",
    plan_kind: "CONDITIONAL", executable: false, add_player_id: addId, add_player_name: `Synthetic ${addId}`, drop_player_id: dropId,
    drop_player_name: `Synthetic ${dropId}`, window, window_start: startFor(window), window_end: "2026-12-27",
    label: "ROLLING WINDOW (not the Yahoo matchup week)", days: [],
    totals: { state: available ? "COMPLETE" : "INCOMPLETE", baseline_usable_starts: 10, scenario_usable_starts: available ? 11 : 10,
      usable_starts_delta: available ? 1 : 0, baseline_scheduled_games: 12, scenario_scheduled_games: 13, scheduled_games_delta: 1,
      add_usable_starts: 2, drop_usable_starts: 1, incomplete_dates: available ? [] : ["2026-12-27"],
      reasons: available ? [] : ["Synthetic: eligibility missing for the added player."] },
    historical_rate_estimate: available
      ? { state: "AVAILABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", baseline: 300, scenario: 312.5, delta: 12.5, basis: "Synthetic basis.", reasons: [] }
      : { state: "NOT_ESTIMABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", baseline: null, scenario: null, delta: null, basis: "Synthetic basis.",
        reasons: ["Synthetic: value incomplete on 2026-12-27."] },
    uncertainty: [], blockers: [], limitations: [],
  };
}

// V2.1 named waiver candidates (board) and per-drop comparisons (replacements). Synthetic only.
const boardCandidate = (id: number, name: string, overrides: Row = {}): Row => ({
  player_id: id, player_name: name, recommended_action: "WATCH", verdict: "WATCH", verdict_text: `Synthetic board verdict for ${name}.`,
  decision_rank: null, decision_support_class: "SYNTHETIC", evidence_blockers: [], reasons: [], comparison: null, ...overrides,
});
function board(mode: string, overrides: Row = {}): Row {
  return { mode, generated_at: "2026-12-26T20:00:00Z", roster_capacity: availableCapacity,
    candidates: [boardCandidate(210, "Synthetic Board Prospect", { decision_rank: 1 })], roster: [], ...overrides };
}
function replacementPayload(dropId: number, mode: string, overrides: Row = {}): Row {
  return { mode, generated_at: "2026-12-26T20:00:00Z", selected_drop_player_id: dropId, roster_capacity: availableCapacity,
    drop_summary: null, candidates: [], roster: [], ...overrides };
}

type Options = {
  lineupFor?: (date: string, call: number) => { status: number; body: unknown };
  transactionsFor?: (mode: string, call: number) => { status: number; body: unknown };
  /** Per pair inside the batch: 200 -> OK with body; anything else -> inline ERROR with body.detail. */
  scenarioFor?: (addId: number, dropId: number, window: string) => { status: number; body: unknown };
  /** Whole-batch HTTP status; a function receives the 1-based batch call number. */
  scenarioBatchStatus?: number | ((call: number) => number);
  transactionsDelayMs?: (mode: string) => number;
  /** V2.1: abort the transactions read at the network layer (NETWORK_ERROR). */
  transactionsAbort?: boolean;
  boardFor?: (mode: string) => { status: number; body: unknown };
  replacementsFor?: (dropId: number, mode: string) => { status: number; body: unknown };
  /** r2: delay every scenario batch response (pending lineup check). */
  scenarioDelayMs?: number;
  /** r2: delay every replacements response (in-flight dedupe). */
  replacementsDelayMs?: number;
  /** V2.2: activation variant inside the scenario batch (activate=ACT[:DROP]). */
  activationFor?: (activateId: number, dropId: number | null, window: string) => { status: number; body: unknown };
  /** V2.3 FR2: override the 14-day plan response. */
  planFor?: () => { status: number; body: unknown };
  /** V2.3.1: override the saved-roster read (GET /api/v1/rosters); the call number is 1-based. */
  rostersFor?: (call: number) => { status: number; body: unknown };
  /** V2.3.3.5: GET/POST /api/v1/matchup/refresh; receives the method, the POST body (or null) and the 1-based call number. */
  refreshFor?: (method: string, body: Row | null, call: number) => { status: number; body: unknown } | undefined;
  /** V2.3.3.5A: GET/POST/DELETE /api/v1/owner/session; default = configured and authorized. */
  ownerFor?: (method: string, body: Row | null, call: number) => { status: number; body: unknown } | undefined;
  /** Fix Round 1 F1: abort this refresh request at the network level (no answer), after recording it. */
  refreshAbort?: (method: string, call: number) => boolean;
};
type Recorder = { lineupDates: string[]; methods: string[]; unexpected: string[]; transactionModes: string[]; scenarios: string[];
  scenarioBatches: string[]; events: string[]; boardModes: string[]; replacementCalls: string[]; activations: string[];
  /** V2.3.1: per-endpoint call counters (kept out of events so the ordering assertions are unchanged). */
  planCalls: number; rosterCalls: number;
  /** V2.3.3.5: matchup refresh reads/starts (never the waiver refresh route). */
  refreshGets: number; refreshPosts: Row[]; refreshCalls: number;
  /** V2.3.3.5A: owner session calls as "METHOD" (POST bodies are synthetic and never asserted on their value). */
  ownerCalls: string[] };

/** V2.3.3.5: synthetic GET /api/v1/matchup/refresh payload (controls available, both sources CURRENT, no job). */
function refreshStatus(overrides: Row = {}): Row {
  return { job: null, already_running: false, duplicate_request: false, evidence: [], needs_refresh: false, stale_stages: [],
    last_complete_refresh_at: "2026-12-26T11:35:00Z", last_complete_refresh_source: "matchup_refresh", checked_at: "2026-12-26T20:00:00Z",
    controls: { enabled: true, backup: { state: "READY", code: null, created_at: "2026-12-26T10:00:00Z", age_hours: 10 }, available: true, blocked_code: null,
      scopes: ["YAHOO_ONLY", "NBA_ONLY", "YAHOO_THEN_NBA"], owner_configured: true, owner_authorized: true },
    sources: [
      { source: "YAHOO", readiness: "CURRENT", last_success_at: "2026-12-26T11:35:00Z", last_success_source: "yahoo_import", detail: null },
      { source: "NBA", readiness: "CURRENT", last_success_at: "2026-12-26T11:40:00Z", last_success_source: "nba_import", detail: null },
    ], ...overrides };
}

async function mock(page: Page, options: Options = {}): Promise<Recorder> {
  const recorder: Recorder = { lineupDates: [], methods: [], unexpected: [], transactionModes: [], scenarios: [], scenarioBatches: [], events: [],
    boardModes: [], replacementCalls: [], activations: [], planCalls: 0, rosterCalls: 0, refreshGets: 0, refreshPosts: [], refreshCalls: 0,
    ownerCalls: [] };
  await page.route("**/api/**", async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    recorder.methods.push(request.method());
    const json = (status: number, body: unknown) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (url.pathname === "/api/v1/lineup/context") {
      return json(200, { league_key: LEAGUE, team_key: TEAM, team_name: "Synthetic Box Score Team", league_name: "Synthetic League",
        timezone: "America/Los_Angeles", pacific_today: TODAY, ownership_verified: false,
        ownership_note: "Configured analysis team; Yahoo authenticated ownership is not verified." });
    }
    if (url.pathname === `/api/v1/leagues/${LEAGUE}/teams/${TEAM}/lineup`) {
      const date = url.searchParams.get("date") ?? "";
      recorder.lineupDates.push(date);
      const result = options.lineupFor?.(date, recorder.lineupDates.length) ?? { status: 200, body: lineup(date) };
      return json(result.status, result.body);
    }
    if (url.pathname === `/api/v1/leagues/${LEAGUE}/teams/${TEAM}/lineup/plan`) {
      recorder.planCalls += 1;
      const custom = options.planFor?.();
      return custom ? json(custom.status, custom.body) : json(200, plan());
    }
    if (url.pathname === `/api/v1/leagues/${LEAGUE}/teams/${TEAM}/lineup/scenarios`) {
      const window = url.searchParams.get("window") ?? "";
      const pairs = (url.searchParams.get("pairs") ?? "").split(",").filter(Boolean).map((item) => item.split(":").map(Number));
      const activate = (url.searchParams.get("activate") ?? "").split(",").filter(Boolean).map((item) => item.split(":"));
      for (const [act, drop] of activate) recorder.activations.push(`${act}:${drop ?? ""}:${window}`);
      recorder.scenarioBatches.push(`${url.searchParams.get("pairs")}:${window}`);
      recorder.events.push(`scenarios:${window}`);
      for (const [add, drop] of pairs) recorder.scenarios.push(`${add}:${drop}:${window}`);
      const batchStatus = typeof options.scenarioBatchStatus === "function"
        ? options.scenarioBatchStatus(recorder.scenarioBatches.length) : options.scenarioBatchStatus;
      if (options.scenarioDelayMs) await new Promise((resolve) => setTimeout(resolve, options.scenarioDelayMs));
      if (batchStatus && batchStatus !== 200) return json(batchStatus, { detail: "Synthetic: scenario batch busy" });
      return json(200, { model_version: "lineup-add-drop-scenario-v1", league_key: LEAGUE, team_key: TEAM, timezone: "America/Los_Angeles",
        generated_at: "2026-12-26T20:00:00Z", plan_kind: "CONDITIONAL", executable: false, window, window_start: startFor(window), window_end: "2026-12-27",
        label: "ROLLING WINDOW (not the Yahoo matchup week)",
        results: pairs.map(([add, drop]) => {
          const result = options.scenarioFor?.(add, drop, window) ?? { status: 200, body: scenario(add, drop, window) };
          return result.status === 200
            ? { add_player_id: add, drop_player_id: drop, status: "OK", scenario: result.body, error: null }
            : { add_player_id: add, drop_player_id: drop, status: "ERROR", scenario: null,
              error: { status_code: result.status, detail: (result.body as Row).detail } };
        }),
        activations: activate.map(([act, drop]) => {
          const dropId = drop ? Number(drop) : null;
          const result = options.activationFor?.(Number(act), dropId, window) ?? { status: 200, body: activation(Number(act), dropId, window) };
          return result.status === 200
            ? { activate_player_id: Number(act), drop_player_id: dropId, status: "OK", scenario: result.body, error: null }
            : { activate_player_id: Number(act), drop_player_id: dropId, status: "ERROR", scenario: null,
              error: { status_code: result.status, detail: (result.body as Row).detail } };
        }) });
    }
    if (url.pathname === "/api/v1/waivers") {
      const mode = url.searchParams.get("mode") ?? "";
      recorder.boardModes.push(mode);
      const result = options.boardFor?.(mode) ?? { status: 200, body: board(mode) };
      return json(result.status, result.body);
    }
    if (url.pathname === "/api/v1/waivers/replacements") {
      const mode = url.searchParams.get("mode") ?? "";
      const dropId = Number(url.searchParams.get("drop_player_id"));
      recorder.replacementCalls.push(`${dropId}:${mode}`);
      const result = options.replacementsFor?.(dropId, mode) ?? { status: 200, body: replacementPayload(dropId, mode) };
      if (options.replacementsDelayMs) await new Promise((resolve) => setTimeout(resolve, options.replacementsDelayMs));
      return json(result.status, result.body);
    }
    if (url.pathname === "/api/v1/waivers/transactions") {
      const mode = url.searchParams.get("mode") ?? "";
      recorder.transactionModes.push(mode);
      recorder.events.push(`transactions-requested:${mode}`);
      if (options.transactionsAbort) return route.abort("failed");
      const result = options.transactionsFor?.(mode, recorder.transactionModes.length) ?? { status: 200, body: transactions(mode) };
      const delay = options.transactionsDelayMs?.(mode) ?? 0;
      if (delay) await new Promise((resolve) => setTimeout(resolve, delay));
      recorder.events.push(`transactions-served:${mode}`);
      return json(result.status, result.body);
    }
    if (url.pathname === "/api/v1/matchup/refresh") {
      recorder.refreshCalls += 1;
      const body = request.method() === "POST" ? JSON.parse(request.postData() ?? "null") as Row : null;
      if (body) recorder.refreshPosts.push(body); else recorder.refreshGets += 1;
      if (options.refreshAbort?.(request.method(), recorder.refreshCalls)) return route.abort("timedout");
      const custom = options.refreshFor?.(request.method(), body, recorder.refreshCalls);
      return custom ? json(custom.status, custom.body) : json(request.method() === "POST" ? 202 : 200, refreshStatus());
    }
    if (url.pathname === "/api/v1/owner/session") {
      recorder.ownerCalls.push(request.method());
      const body = request.method() === "POST" ? JSON.parse(request.postData() ?? "null") as Row : null;
      const custom = options.ownerFor?.(request.method(), body, recorder.ownerCalls.length);
      return custom ? json(custom.status, custom.body) : json(200, { configured: true, authorized: true, insecure_preview: false });
    }
    if (url.pathname === "/api/v1/rosters") {
      recorder.rosterCalls += 1;
      const custom = options.rostersFor?.(recorder.rosterCalls);
      return custom ? json(custom.status, custom.body) : json(200, rosters);
    }
    recorder.unexpected.push(`${request.method()} ${url.pathname}`);
    return json(404, { detail: "Synthetic fixture: unexpected request" });
  });
  return recorder;
}

const region = (page: Page, name: string) => page.getByRole("region", { name, exact: true });

// V1 assertions live inside the collapsed ADVANCED ANALYSIS disclosure (V2.3; was ADVANCED DETAILS), so V1 tests expand it first.
// V2.3: the page now opens on NEXT 7 DAYS; the pre-V2.3 tests were written for the REST OF WEEK (this_week) default, so they
// open that window explicitly through the ?window= deep link and keep their original window semantics.
async function open(page: Page, { advanced = true, all = false }: { advanced?: boolean; all?: boolean } = {}) {
  await page.clock.setFixedTime(new Date("2026-12-26T20:00:00Z"));
  await page.goto("/matchup?window=this_week");
  await expect(page.getByRole("heading", { level: 1, name: "WEEKLY POINTS MAXIMIZER" })).toBeVisible();
  // V2.3.3.5: VIEW ALL OPPORTUNITIES moved into ADVANCED ANALYSIS, so `all` opens ADVANCED first.
  if (advanced || all) await page.locator("details.v23-advanced > summary").click();
  if (all) await page.locator("details.v23-all-opportunities > summary").click();
}

// V2.3.3.5: INJURED LIST STRATEGY, VIEW ALL OPPORTUNITIES and MODEL PERFORMANCE moved into the collapsed ADVANCED ANALYSIS.
async function openAdvanced(page: Page) {
  const advanced = page.locator("details.v23-advanced");
  if ((await advanced.getAttribute("open")) === null) await advanced.locator("> summary").click();
  await expect(advanced).toHaveAttribute("open", "");
}
// V2.3.3.5: the TODAY column replaced YAHOO SLOT / LINEUP / ACTION; those facts are in the expandable row details.
async function rosterDetail(page: Page, name: string) {
  const table = page.getByRole("table", { name: /My roster and lineup|My roster/ });
  const toggle = table.getByRole("button", { name: `Details for ${name}` });
  if ((await toggle.getAttribute("aria-expanded")) !== "true") await toggle.click();
  return table.locator(`tr.roster-detail[data-player="${name}"]`);
}
async function manageIl(page: Page) {
  await openAdvanced(page);
  await page.locator("details.v23-manage-il > summary").click();
  await expect(page.locator("details.v23-manage-il")).toHaveAttribute("open", "");
}
// V2.3.3.5: backend moves 4-5 are always shown as compact ALTERNATIVES cards (no Show-5 button), so this is a no-op kept for
// the call sites; the five-card assertions still hold for article.v23-move-card (3 primary + 2 alternatives).
async function showFive(page: Page) {
  await expect(page.locator("article.v23-move-card.v2335-alt-card").first()).toBeAttached();
}

test("full EXACT render shows every section with honest labels (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await open(page);
  for (const name of ["Daily overview", "Today's games", "Decision support", "Matchup", "Upcoming schedule", "Data quality"]) {
    await expect(page.getByRole("heading", { level: 3, name, exact: true })).toBeVisible();
  }
  await expect(page.getByText("Configured analysis team — ownership not verified.")).toBeVisible();
  await expect(region(page, "Daily overview")).not.toContainText("Yahoo authenticated ownership is not verified");
  await expect(region(page, "Daily overview").getByText("EXACT — every input verified for this date")).toBeVisible();
  await expect(page.getByText("CURRENT SAVED LINEUP", { exact: true })).toBeVisible();
  await expect(page.getByText("RECOMMENDED LINEUP", { exact: true })).toBeVisible();
  await expect(page.getByText("conditional, not executed (executable=false)", { exact: false })).toBeVisible();
  // V2.3: the separate "My daily lineup" table is removed (no duplicate roster table); the ONE roster table carries
  // saved vs recommended, and the NBA team / Yahoo status / schedule state are in Advanced → Today's games.
  await expect(region(page, "MY ROSTER")).toContainText("saved Yahoo slot from the roster import (as of Dec 26, 2026");
  const table = page.getByRole("table", { name: /My roster and lineup/ });
  const guard = table.getByRole("row", { name: /Synthetic Guard/ }).first();
  // V2.3.3.5: TODAY column (2nd cell) carries the recommended slot; the saved Yahoo slot is in the row details.
  await expect(guard.locator("td").nth(1)).toContainText("START · PG");  // recommended slot
  await expect(await rosterDetail(page, "Synthetic Guard")).toContainText(/Saved Yahoo slot\s*BN/);  // saved Yahoo slot
  await expect(guard).toContainText("vs LAL · 7:00 pm ET");
  await expect(region(page, "Today's games").getByRole("listitem").filter({ hasText: "Synthetic Guard" })).toContainText("SYN");
  await expect(table.getByRole("row", { name: /Synthetic Wing/ }).first()).toContainText("@ BOS");
  await expect(page.getByRole("table", { name: /My daily lineup/ })).toHaveCount(0);
  // V2.3.3.5: the Recommended starters table duplicated roster rows and was folded into MY ROSTER's TODAY column.
  await expect(page.getByRole("columnheader", { name: /Historical FP\/G \(historical, not a projection\)/ })).toHaveCount(0);
  const decisions = region(page, "Decision support");
  await expect(decisions).not.toContainText("Suggested changes");
  await expect(decisions.getByRole("heading", { level: 3, name:
    "Recommended assignments (backend lists every starter because the date-specific saved Yahoo lineup is unavailable)" })).toBeVisible();
  // V2.2.1 D-06: the duplicate saved-vs-recommended table is removed; the ONE primary roster table carries saved vs recommended.
  await expect(decisions).not.toContainText("Compared with saved Yahoo slot as of roster import");
  await expect(decisions.getByRole("table", { name: /Saved Yahoo slot .* compared with the recommended slot/ })).toHaveCount(0);
  await expect(decisions).toContainText("START Synthetic Guard at PG");
  // Backend START lines for unchanged slots are annotated, never bare.
  await expect(decisions.getByRole("listitem").filter({ hasText: "START Synthetic Wing at SF" }))
    .toContainText("Saved-slot comparison: SAME — already saved at SF");
  await expect(region(page, "Decision support")).toContainText("confirmed 1 · unresolved 0");
  await expect(page.getByRole("table", { name: "14-day conditional schedule plan" }).getByRole("row")).toHaveCount(15);
  await page.getByText("Diagnostics").click();
  await expect(region(page, "Data quality")).toContainText("Synthetic uncertainty note.");
  await expect(region(page, "Data quality")).toContainText("1230 of 1230");
  await expect(page.getByRole("button", { name: /add|drop|submit|save to yahoo|execute/i })).toHaveCount(0);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
  expect(recorder.lineupDates).toEqual([TODAY]);
});

test("verified zero games is distinct from unknown schedule (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page);
  // V2.3: the per-player schedule labels moved from the removed "My daily lineup" table to the Today's games list.
  const games = region(page, "Today's games");
  const item = (name: string) => games.getByRole("listitem").filter({ hasText: name });
  const resting = item("Synthetic Resting Center");
  const unknown = item("Synthetic Unknown Forward");
  await expect(resting).toContainText("VERIFIED ZERO GAMES");
  await expect(resting).toContainText("No game (verified)");
  await expect(unknown).toContainText("SCHEDULE UNKNOWN");
  await expect(unknown).not.toContainText("VERIFIED ZERO");
  await expect(await rosterDetail(page, "Synthetic Unknown Forward")).toContainText("Not in roster import");  // V2.3.3.5: saved slot in details
  await expect(unknown).toContainText("Status unknown");
  const finished = item("Synthetic Finished Big");
  await expect(finished).toContainText("GAME COMPLETED (no remaining games)");
  await expect(finished).toContainText("vs IND · Final");
  await expect(finished).not.toContainText("ZERO");
  await expect(games).toContainText(
    "3 player(s) with a known remaining game · 1 game completed · 1 verified zero-game · 1 schedule unknown.");
  await expect(games).toContainText("NBA source status label as of the last schedule import");
  await expect(games).not.toContainText("Tip-off times are not shown");
});

test("INCOMPLETE status shows the recommendation as unavailable with blockers (synthetic)", async ({ page }) => {
  await mock(page, { lineupFor: (date) => ({ status: 200, body: lineup(date, {
    optimization_status: "INCOMPLETE", schedule_coverage: "UNKNOWN",
    blockers: ["Synthetic blocker: unresolved identity mapping."],
  }) }) });
  await open(page);
  await expect(page.getByText(/Recommendation unavailable as a final answer/)).toBeVisible();
  await expect(region(page, "Daily overview")).toContainText("INCOMPLETE — required evidence is unknown");
  await expect(region(page, "Decision support")).toContainText("Synthetic blocker: unresolved identity mapping.");
});

test("an older API without schedule_completeness, games or nba_team renders honest unknowns (synthetic)", async ({ page }) => {
  await mock(page, { lineupFor: (date) => {
    const body = lineup(date) as Row & { recommended_starters: Row[]; recommended_bench: Row[] };
    delete body.schedule_completeness;
    delete body.schedule_completeness_version;
    for (const row of [...body.recommended_starters, ...body.recommended_bench]) { delete row.games; delete row.nba_team; }
    return { status: 200, body };
  } });
  await open(page);
  await expect(region(page, "Data quality")).toContainText("Not reported by this API version");
  // V2.3.3.5: today's game text is in the row details (NEXT GAME column shows the next listed game).
  await expect(await rosterDetail(page, "Synthetic Guard")).toContainText("Game details not provided by this API version");
  await expect(region(page, "Today's games").getByRole("listitem").filter({ hasText: "Synthetic Guard" })).toContainText("NBA team unknown");
});

test("lineup 503 shows an alert and Retry recovers (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { lineupFor: (date, call) => call === 1
    ? { status: 503, body: { detail: "Synthetic: analysis capacity is busy" } }
    : { status: 200, body: lineup(date) } });
  await open(page);
  const alert = page.getByRole("alert").filter({ hasText: "Daily lineup could not be loaded." });
  await expect(alert).toContainText("Synthetic: analysis capacity is busy");
  await expect(alert).toContainText("HTTP 503");
  await alert.getByRole("button", { name: "Retry" }).click();
  await expect(alert).toHaveCount(0);
  await expect(page.getByRole("table", { name: /My roster and lineup/ })).toBeVisible();
  expect(recorder.lineupDates).toEqual([TODAY, TODAY]);
});

test("date navigation requests the new date and respects the analysis window (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await open(page);
  await expect(page.getByRole("table", { name: /My roster and lineup/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Previous day" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Today", exact: true })).toBeDisabled();
  await expect(page.getByRole("heading", { level: 3, name: "Today's games", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Next day" }).click();
  await expect(page.getByRole("table", { name: /My roster and lineup — Sun, Dec 27, 2026/ })).toBeVisible();
  await expect(page.getByRole("heading", { level: 3, name: "Games on Sun, Dec 27, 2026", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { level: 3, name: "Today's games", exact: true })).toHaveCount(0);
  expect(recorder.lineupDates).toContain("2026-12-27");
  await page.getByLabel("Fantasy date (Pacific)").fill("2027-01-08");
  await expect(page.getByRole("table", { name: /My roster and lineup — Fri, Jan 8, 2027/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Next day" })).toBeDisabled();
  await page.getByLabel("Fantasy date (Pacific)").fill("");
  await expect(page.getByRole("alert").filter({ hasText: "Enter a fantasy date (Pacific) from 2026-12-26 through 2027-01-08" })).toBeVisible();
  await page.getByRole("button", { name: "Today", exact: true }).click();
  await expect(page.getByRole("table", { name: /My roster and lineup — Sat, Dec 26, 2026/ })).toBeVisible();
  expect(recorder.lineupDates).toEqual([TODAY, "2026-12-27", "2027-01-08", TODAY]);
});

test("matchup panel states the data is not verified (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page);
  const panel = region(page, "Matchup");
  await expect(panel).toContainText("MATCHUP DATA NOT YET VERIFIED");
  await expect(panel).toContainText("opponent fantasy team, score and matchup week are not shown");
});

test("axe finds no serious or critical violations (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page);
  await expect(page.getByRole("table", { name: "14-day conditional schedule plan" })).toBeVisible();
  await page.getByText("Diagnostics").click();
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((violation) => violation.impact === "serious" || violation.impact === "critical");
  expect(serious.map((violation) => `${violation.id}: ${violation.help}`), JSON.stringify(serious.map((v) => v.nodes.map((n) => [n.target, n.failureSummary])))).toEqual([]);
  // Keyboard: the date controls are reachable and operable.
  await page.getByRole("button", { name: "Next day" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("table", { name: /My roster and lineup — Sun, Dec 27, 2026/ })).toBeVisible();
});

test("games note falls back to schedule_completeness.snapshot_imported_at when source_freshness has no schedule key (synthetic)", async ({ page }) => {
  // Mirrors the real lineup response shape: source_freshness keys are league/roster/settings/availability/... (no "schedule").
  await mock(page, { lineupFor: (date) => ({ status: 200, body: lineup(date, { source_freshness: {
    league: "2026-12-26T15:16:44Z", roster: "2026-12-26T15:17:04Z", settings: "2026-12-26T15:16:44Z",
    availability: "2026-12-26T15:17:04Z", category_scoring: null, acquisition_value: null } }) }) });
  await open(page);
  const games = region(page, "Today's games");
  await expect(games).toContainText("as of the last schedule import (Dec 26, 2026, 7:17 AM PT)");
  await expect(games).not.toContainText("import time not reported");
});

test("games note says import time not reported when neither source reports it (synthetic)", async ({ page }) => {
  await mock(page, { lineupFor: (date) => {
    const body = lineup(date, { source_freshness: { roster: "2026-12-26T15:17:04Z" } }) as Row;
    delete body.schedule_completeness;
    return { status: 200, body };
  } });
  await open(page);
  await expect(region(page, "Today's games")).toContainText("(import time not reported)");
});


// ---------------------------------------------------------------------------------------------------------------
// V2 Weekly Points Maximizer acceptance (synthetic fixtures only)
// ---------------------------------------------------------------------------------------------------------------

// V2.1: the unified opportunity table (V2.3: inside BEST MOVES → VIEW ALL OPPORTUNITIES); backend move cards are the compact cards.
const bestMoves = (page: Page) => region(page, "BEST MOVES THIS WEEK");  // V2.3.3.5 rename (was BEST MOVES)
const windowGroup = (page: Page) => page.getByRole("radiogroup", { name: "Analysis window" });
// V2.3: the full table sits in the collapsed VIEW ALL OPPORTUNITIES disclosure; a CSS locator keeps row/text assertions
// working while it is closed (visibility assertions open it first).
// V2.3.3.5: the table moved from BEST MOVES into ADVANCED ANALYSIS → All opportunities (still one table on the page).
const opportunityTable = (page: Page) => page.locator("table.wpm-opportunity-table");
const categoryRows = (page: Page, category: "A" | "U" | "H" | "B" | "C") => opportunityTable(page).locator(`tbody tr[data-category="${category}"]`);
// V2.3.3.4 (V2334-D1): of the five default top pairs only 201/103 has a COMPLETE scenario with a positive historical-rate
// estimate (Category A); the four INCOMPLETE / NOT_ESTIMABLE scenarios are Category U (model supported, lineup impact
// unverified). Previously all five were A — that was the defect. This replaces the old "A has 5 rows" loaded check.
const expectDefaultSplit = async (page: Page, options: { timeout?: number } = {}) => {
  await expect(categoryRows(page, "A")).toHaveCount(1, options);
  await expect(categoryRows(page, "U")).toHaveCount(4, options);
};
const moveCards = (page: Page) => bestMoves(page).locator("article.v23-move-card");
// V2.3.3.5: the top 3 backend moves are the primary cards; later backend moves are compact alternatives.
const primaryCards = (page: Page) => bestMoves(page).locator("article.v23-move-card:not(.v2335-alt-card)");

test("V2 header, horizon framing and waiver link (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await open(page, { advanced: false });
  await expect(page.getByText("Daily Matchup Command Center", { exact: true })).toBeVisible();
  const link = page.getByRole("link", { name: "OPEN FULL WAIVER COMMAND CENTER" });
  await expect(link).toHaveAttribute("href", "/waivers");
  const horizon = windowGroup(page);
  for (const name of ["TODAY", "TOMORROW", "REST OF WEEK", "NEXT 7 DAYS", "NEXT 14 DAYS"]) await expect(horizon.getByRole("radio", { name })).toBeVisible();
  await expect(horizon.getByRole("radio", { name: "REST OF WEEK" })).toBeChecked();
  await expect(page.getByText(/REST-OF-WEEK STRATEGY/)).toBeVisible();
  await expect(horizon).not.toContainText(/Yahoo matchup week/);
  await expect(page.locator(".matchup-horizon")).not.toContainText(/Yahoo matchup week/);
  await horizon.getByRole("radio", { name: "NEXT 7 DAYS" }).check();
  await expect(page.getByText("ROLLING 7-DAY STRATEGY", { exact: true })).toBeVisible();
  await expect(page.getByText(/matchup-week bounds are not verified/)).toBeVisible();
  await expect(moveCards(page).first()).toBeVisible();
  expect(recorder.transactionModes).toEqual(["this_week", "next_7_days"]);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
});

test("V2 best moves: backend order, max 5, cards with every required fact (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await open(page, { advanced: false });
  const cards = moveCards(page);
  await expect(primaryCards(page)).toHaveCount(3);  // V2.3.3.5: 3 primary cards + 2 compact alternatives (no Show-5 button)
  await showFive(page);
  await expect(cards).toHaveCount(5);
  await expect(cards.nth(0)).toContainText("DROP Synthetic Resting Center");
  await expect(cards.nth(0)).toContainText("ADD Synthetic Sharpshooter");
  await expect(cards.nth(1)).toContainText("ADD Synthetic Comeback Guard");
  await expect(cards.nth(2)).toContainText("ADD Synthetic Stream Wing");
  await expect(cards.nth(3)).toContainText("ADD Synthetic Rim Runner");
  await expect(cards.nth(4)).toContainText("ADD Synthetic Sixth Option");
  await expect(cards.filter({ hasText: "ADD Synthetic Hold Candidate" })).toHaveCount(0);
  await expect(categoryRows(page, "B").filter({ hasText: "Synthetic Hold Candidate" })).toContainText("NOT ACTIONABLE — backend decision INSUFFICIENT EVIDENCE");
  const first = cards.nth(0);
  await expect(first).toContainText("Backend decision: ADD");
  await expect(first).toContainText("Synthetic production lead for Synthetic Sharpshooter");
  await expect(first).toContainText("2 vs 1 scheduled games (add vs drop)");
  await expect(first).toContainText("EVIDENCE GAP: schedule is not part of the backend comparison");
  await expect(first).toContainText("+1 usable start(s) (10 → 11)");
  await expect(first).toContainText("HISTORICAL-RATE SCENARIO ESTIMATE");
  await expect(first).toContainText("+12.5 Yahoo FP over the window — historical-rate (backend blended FP/G × usable starts); not a projection");
  await expect(first).toContainText("FP/G — backend blended value (estimate basis):");
  await expect(first).toContainText("Long-term drop check not applied (production-led move); compare season FP/G shown");
  await expect(first).toContainText("Not on any league roster as of Dec 26, 2026, 7:17 AM PT. Free-agent vs waiver status and claim timing are not verified — confirm in Yahoo before acting.");
  await expect(first).toContainText("Uses 1 of the 3 remaining weekly adds (Yahoo week 9).");
  await expect(first).not.toContainText("47.4");
  await expect(first).not.toContainText("28.4");
  const second = cards.nth(1);
  await expect(second).toContainText("USABLE STARTS NOT VERIFIED");
  // V2.3.3.4 FIX1 F1: INCOMPLETE totals -> the owner wording (was POINTS GAIN NOT YET ESTIMABLE); never a number.
  await expect(second).toContainText("WEEKLY FP IMPACT NOT ESTIMABLE");
  await expect(second).not.toContainText("Yahoo FP over the window");
  await expect(second).toContainText("Synthetic: value incomplete on 2026-12-27.");
  // Scenario reads only for the displayed moves: ONE batched request for the selected window.
  await expect.poll(() => recorder.scenarios.length).toBe(5);
  expect(recorder.scenarios).toEqual(["201:103:this_week", "202:103:this_week", "203:106:this_week", "204:105:this_week", "205:103:this_week"]);
  expect(recorder.scenarioBatches).toEqual(["201:103,202:103,203:106,204:105,205:103:this_week"]);
  // V2.1: the watch list is part of the unified table as Category B (it used to be a collapsed group).
  await expect(categoryRows(page, "B").filter({ hasText: "Synthetic Watch Wing" })).toContainText("WATCH — backend decision WATCH");
  await expect(bestMoves(page).getByRole("button", { name: /add|drop|claim|execute|submit/i })).toHaveCount(0);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
});

test("V2 long-term drop: null vs break-even 0.0 vs cost > 0, and the caution badge (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page, { advanced: false });
  await showFive(page);
  const cards = moveCards(page);
  await expect(cards.nth(0)).toContainText("Long-term drop check not applied (production-led move)");
  await expect(cards.nth(0)).not.toContainText("Break-even");
  await expect(cards.nth(2)).toContainText("Break-even check: Synthetic Finished Big 15.0 FP/G is not above best available (Synthetic Replacement Big, 16.2). Long-term points given up: 0.0 — arithmetic, not a forecast; assumes replacement is obtainable (FA/waiver unconfirmed)");
  await expect(cards.nth(3)).toContainText("5.0 FP/G above replacement × 38 games after window = 190.0 Yahoo FP given up (arithmetic, not a projection)");
  await expect(cards.nth(3)).toContainText("Synthetic Resting Center");
  await expect(cards.nth(1)).toContainText("CAUTION: Synthetic Comeback Guard current-season 19.03 FP/G is below Synthetic Resting Center 21.60 FP/G");
  await expect(cards.nth(0)).not.toContainText("CAUTION");
  await expect(page.locator("main")).not.toContainText(/risk-free|safe drop|no downside|probabilit|no long-term cost/i);
});

test("V2 scenario failure shows USABLE STARTS NOT VERIFIED without breaking the card (synthetic)", async ({ page }) => {
  await mock(page, { scenarioFor: (add, drop, window) => add === 201
    ? { status: 503, body: { detail: "Synthetic: busy" } } : { status: 200, body: scenario(add, drop, window) } });
  await open(page, { advanced: false });
  const first = moveCards(page).nth(0);
  await expect(first).toContainText("USABLE STARTS NOT VERIFIED");
  await expect(first).toContainText("POINTS GAIN NOT YET ESTIMABLE");
  await expect(moveCards(page).nth(2)).toContainText("ADD Synthetic Stream Wing");
});

test("V2 protection hides PROTECTED drops with a count and persists per team (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page, { advanced: false });
  const table = page.getByRole("table", { name: /My roster and lineup/ });
  const select = table.getByRole("combobox", { name: "Protection for Synthetic Resting Center" });
  await expect(select).toHaveValue("UNDECIDED");
  await select.selectOption("PROTECTED");
  await expect(bestMoves(page)).toContainText("3 move(s) hidden because the drop is PROTECTED");
  await expect(moveCards(page)).toHaveCount(2);
  await expect(moveCards(page).filter({ hasText: "DROP Synthetic Resting Center" })).toHaveCount(0);
  // V2.1: protected pairs stay visible in the table as Category C with the reason (never silently removed).
  await expect(categoryRows(page, "C").filter({ hasText: "BLOCKED: PROTECTED DROP" })).toHaveCount(3);
  // V2.3.3.4: the two remaining pairs (203/106, 204/105) have INCOMPLETE scenarios, so they are Category U, not A.
  await expect(categoryRows(page, "A")).toHaveCount(0);
  await expect(categoryRows(page, "U")).toHaveCount(2);
  const stored = await page.evaluate((team) => window.localStorage.getItem(`fbgm.weeklyMaximizer.protection.v1:${team}`), TEAM);
  expect(JSON.parse(stored ?? "{}")).toEqual({ "103": "PROTECTED" });
  await page.reload();
  await expect(page.getByRole("table", { name: /My roster and lineup/ })
    .getByRole("combobox", { name: "Protection for Synthetic Resting Center" })).toHaveValue("PROTECTED");
  await expect(bestMoves(page)).toContainText("3 move(s) hidden because the drop is PROTECTED");
});

test("V2 roster table: merged columns, sort, filter, search and expandable rows (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page, { advanced: false });
  const section = region(page, "MY ROSTER");
  const table = section.getByRole("table", { name: /My roster and lineup/ });
  // V2.2: one consolidated roster and lineup table (uppercase owner columns); backend moves live in the row details.
  // V2.3: the owner's compact column set; NEXT GAME / USABLE STARTS / IL STATUS moved into the row details panel.
  // V2.3.3.5: the owner's decision-first column set; saved slot, FP/G and the suggested action are in the row details.
  for (const name of ["PLAYER", "POSITION", "TODAY", "NEXT GAME", "WEEKLY OPPORTUNITY", "STATUS", "PROTECTION"]) {
    await expect(table.getByRole("columnheader", { name: new RegExp(`^${name}`) })).toBeVisible();
  }
  const guard = table.getByRole("row", { name: /Synthetic Guard/ }).first();
  await expect(guard).toContainText("PG");
  await expect(guard).toContainText("START");
  await expect(await rosterDetail(page, "Synthetic Guard")).toContainText(/Saved Yahoo slot\s*BN/);
  await table.getByRole("button", { name: "Details for Synthetic Guard" }).click();
  await expect(await rosterDetail(page, "Synthetic Resting Center")).toContainText("REVIEW DROP — top move adds Synthetic Sharpshooter");
  await table.getByRole("button", { name: "Details for Synthetic Resting Center" }).click();
  await expect(table).not.toContainText("Review replacement");
  const unknown = table.getByRole("row", { name: /Synthetic Unknown Forward/ }).first();
  await expect(unknown).toContainText("unknown");
  await expect(unknown).not.toContainText("0 games");
  // Search
  await section.getByLabel("Search players").fill("wing");
  await expect(table.locator("tbody > tr.roster-row")).toHaveCount(1);
  await section.getByLabel("Search players").fill("");
  // Filter
  await section.getByLabel("Show").selectOption("REVIEW_DROP");
  await expect(table.locator("tbody > tr.roster-row")).toHaveCount(3);
  await section.getByLabel("Show").selectOption("ALL");
  await expect(table.locator("tbody > tr.roster-row")).toHaveCount(6);
  // Sort
  await table.getByRole("button", { name: /^PLAYER/ }).click();
  await expect(table.getByRole("columnheader", { name: /^PLAYER/ })).toHaveAttribute("aria-sort", "ascending");
  await expect(table.locator("tbody > tr.roster-row").first()).toContainText("Synthetic Finished Big");
  await table.getByRole("button", { name: /^PLAYER/ }).click();
  await expect(table.getByRole("columnheader", { name: /^PLAYER/ })).toHaveAttribute("aria-sort", "descending");
  await expect(table.locator("tbody > tr.roster-row").first()).toContainText("Synthetic Wing");
  // Expandable details
  const toggle = table.getByRole("button", { name: "Details for Synthetic Guard" });
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(table).toContainText("Synthetic explanation for Synthetic Guard.");
  await expect(table).toContainText("Not evaluated here — see Waiver Center");
  await table.getByRole("button", { name: "Details for Synthetic Resting Center" }).click();
  await expect(table).toContainText("Drop candidate in 3 backend move(s)");
});

test("V2 weekly points opportunities from the window's plan days (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page);  // V2.3: WEEKLY POINTS OPPORTUNITIES moved into ADVANCED ANALYSIS
  const section = region(page, "WEEKLY POINTS OPPORTUNITIES");
  await expect(section).toContainText("Scheduled games: 12");
  await expect(section).toContainText("Usable starts (confirmed): 10");
  await expect(section).toContainText("Games not started: 1");
  await expect(section).toContainText("confirmed 1 · unresolved 1");
  await expect(section).toContainText("Synthetic Finished Big");
  await expect(section).toContainText("HISTORICAL-RATE ESTIMATE");
  await expect(section).toContainText("132.5");
  await windowGroup(page).getByRole("radio", { name: "NEXT 7 DAYS" }).check();
  await expect(section).toContainText("Scheduled games: 42");
  await expect(section).toContainText("HISTORICAL-RATE ESTIMATE NOT AVAILABLE");
  await expect(section).toContainText("player(s) with unknown schedule");
});

test("V2 ADVANCED ANALYSIS (was ADVANCED DETAILS) is collapsed by default and holds the V1 daily detail (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page, { advanced: false });
  const details = page.locator("details.matchup-advanced");
  await expect(details).not.toHaveAttribute("open", "");
  await expect(page.getByRole("heading", { level: 3, name: "Daily overview", exact: true })).toBeHidden();
  await page.getByText("ADVANCED ANALYSIS", { exact: true }).click();
  await expect(page.getByRole("heading", { level: 3, name: "Daily overview", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { level: 3, name: "Data quality", exact: true })).toBeVisible();
});

test("V2 acquisitions: zero remaining, stale and unverified make moves non-actionable (synthetic)", async ({ page }) => {
  let variant = acquisition({ weekly_adds_used: 4, weekly_adds_remaining: 0 });
  await mock(page, { transactionsFor: (mode) => ({ status: 200, body: transactions(mode, { acquisition_context: variant }) }) });
  await open(page, { advanced: false });
  const section = bestMoves(page);
  await expect(section).toContainText("4 of 4 weekly adds used · 0 remaining (Yahoo week 9)");
  await expect(section).toContainText("as of Dec 26, 2026, 7:16 AM PT (last league import)");
  await expect(section).toContainText("Synthetic: current rolling priority and transaction evidence are unverified.");
  await expect(moveCards(page).first()).toContainText("NOT ACTIONABLE");
  await expect(moveCards(page).first()).toContainText("No weekly adds remaining in Yahoo week 9");
  variant = acquisition({ as_of: "2026-12-25T10:00:00Z" });
  await windowGroup(page).getByRole("radio", { name: "NEXT 7 DAYS" }).check();
  await expect(section).toContainText("STALE — 1 of 4 weekly adds used");
  await expect(section).toContainText("This window can cross into the next Yahoo week; the counts apply only to Yahoo week 9.");
  await expect(moveCards(page).first()).toContainText("NOT ACTIONABLE");
  variant = acquisition({ state: "missing", weekly_adds_remaining: null });
  await windowGroup(page).getByRole("radio", { name: "NEXT 14 DAYS" }).check();
  await expect(section).toContainText("ACQUISITION AVAILABILITY NOT VERIFIED");
  await expect(moveCards(page).first()).toContainText("NOT ACTIONABLE");
});

test("V2 NO SAFE MOVE state and transactions error keep the rest of the page working (synthetic)", async ({ page }) => {
  await mock(page, { transactionsFor: (mode, call) => call === 1
    ? { status: 200, body: transactions(mode, { decision: "HOLD", decision_reasons: ["Synthetic: nothing clears the bar."],
      top_supported_transactions: [] }) }
    : { status: 503, body: { detail: "Synthetic: waiver analysis busy" } } });
  await open(page);  // V2.3: WEEKLY POINTS OPPORTUNITIES is inside ADVANCED ANALYSIS
  // V2.1: NO SAFE MOVE became NO VERIFIED ACTIONABLE MOVE with one of five distinct reasons + the backend decision.
  const noMove = bestMoves(page).locator(".wpm-no-move");
  await expect(noMove).toContainText("NO VERIFIED ACTIONABLE MOVE");
  await expect(noMove).toHaveAttribute("data-reason", "NO_BENEFICIAL_MOVE");
  await expect(noMove).toContainText("Backend decision: HOLD. Synthetic: nothing clears the bar.");
  await expect(moveCards(page)).toHaveCount(0);
  await windowGroup(page).getByRole("radio", { name: "NEXT 7 DAYS" }).check();
  const alert = page.getByRole("alert").filter({ hasText: "Best moves could not be loaded." });
  await expect(alert).toContainText("HTTP 503");
  await expect(page.getByRole("table", { name: /My roster and lineup/ })).toBeVisible();
  await expect(region(page, "WEEKLY POINTS OPPORTUNITIES")).toContainText("Scheduled games");
  await expect(bestMoves(page).locator(".wpm-no-move")).toHaveAttribute("data-reason", "API_FAILED");
});

test("V2 axe finds no serious or critical violations with details expanded (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page, { advanced: true, all: true });
  await showFive(page);
  await expect(moveCards(page)).toHaveCount(5);
  await page.getByRole("table", { name: /My roster and lineup/ }).getByRole("button", { name: "Details for Synthetic Guard" }).click();
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((violation) => violation.impact === "serious" || violation.impact === "critical");
  expect(serious.map((violation) => `${violation.id}: ${violation.help}`), JSON.stringify(serious.map((v) => v.nodes.map((n) => [n.target, n.failureSummary])))).toEqual([]);
});

// ---- Director fix round r2 (synthetic) ------------------------------------------------------------------------

test("r2 D-01: every supported move hidden by protection is its own state, not NO SAFE MOVE (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page, { advanced: false });
  const table = page.getByRole("table", { name: /My roster and lineup/ });
  for (const name of ["Synthetic Resting Center", "Synthetic Finished Big", "Synthetic Util Forward"]) {
    await table.getByRole("combobox", { name: `Protection for ${name}` }).selectOption("PROTECTED");
  }
  const section = bestMoves(page);
  await expect(section).toContainText("ALL 5 SUPPORTED MOVES ARE HIDDEN BY YOUR PROTECTION SETTINGS");
  await expect(section).toContainText("Backend decision: ADD (context only; each hidden move drops a PROTECTED player)");
  await expect(section).not.toContainText("NO SAFE MOVE");
  await expect(section).not.toContainText("Synthetic decision reason.");
  await expect(section.locator(".wpm-no-move")).toHaveAttribute("data-reason", "NONE_PASSED_ELIGIBILITY");
  await expect(categoryRows(page, "C").filter({ hasText: "BLOCKED: PROTECTED DROP" })).toHaveCount(5);
  await expect(moveCards(page)).toHaveCount(0);
});

test("r2 D-02: a lineup scenario that contradicts the backend is flagged in place, order unchanged (synthetic)", async ({ page }) => {
  await mock(page, { scenarioFor: (add, drop, window) => add === 202 ? { status: 200, body: scenario(add, drop, window, { starts: -1, delta: -18 }) }
    : add === 205 ? { status: 200, body: scenario(add, drop, window, { starts: -1, delta: 4.5 }) }
      : { status: 200, body: scenario(add, drop, window) } });
  await open(page, { advanced: false });
  await showFive(page);
  const cards = moveCards(page);
  await expect(cards).toHaveCount(5);
  await expect(cards.nth(1)).toContainText("ADD Synthetic Comeback Guard");
  await expect(cards.nth(1)).toContainText("LINEUP SCENARIO CONFLICT: backend decision ADD, but the lineup scenario for this window shows −1 usable start(s) (10 → 9) and −18.0 Yahoo FP historical-rate scenario estimate; the backend pair score is not a usable-start projection; review before acting.");
  await expect(cards.nth(1)).toContainText("NOT ACTIONABLE — Historical-rate scenario estimate is not positive (−18.0 Yahoo FP); see LINEUP SCENARIO CONFLICT.");
  await expect(cards.nth(1)).toHaveAttribute("data-actionable", "false");
  await expect(cards.nth(4)).toContainText("ADD Synthetic Sixth Option");
  await expect(cards.nth(4)).toContainText("LINEUP SCENARIO CONFLICT");
  await expect(cards.nth(4)).toContainText("+4.5 Yahoo FP historical-rate scenario estimate");
  await expect(cards.nth(4)).not.toContainText("NOT ACTIONABLE");
  await expect(cards.nth(4)).toHaveAttribute("data-actionable", "true");
  await expect(cards.nth(0)).not.toContainText("LINEUP SCENARIO CONFLICT");
  await expect(cards.nth(0)).toHaveAttribute("data-actionable", "true");
});

test("r2 D-03: a horizon switch never fires a scenario read for the stale pair before the new moves arrive (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { transactionsDelayMs: (mode) => (mode === "next_7_days" ? 700 : 0) });
  await open(page, { advanced: false });
  await expect.poll(() => recorder.scenarioBatches.length).toBe(1);
  await windowGroup(page).getByRole("radio", { name: "NEXT 7 DAYS" }).check();
  await expect.poll(() => recorder.scenarioBatches.length).toBe(2);
  await expect(primaryCards(page)).toHaveCount(3);  // V2.3: 3 compact cards initially (was 5); V2.3.3.5 + alternatives
  expect(recorder.events).toEqual([
    "transactions-requested:this_week", "transactions-served:this_week", "scenarios:this_week",
    "transactions-requested:next_7_days", "transactions-served:next_7_days", "scenarios:next_7_days",
  ]);
  expect(recorder.unexpected).toEqual([]);
});

test("r2 scenario batch failure leaves every card NOT VERIFIED and the page working (synthetic)", async ({ page }) => {
  await mock(page, { scenarioBatchStatus: 503 });
  await open(page, { advanced: false });
  await showFive(page);
  await expect(moveCards(page)).toHaveCount(5);
  // V2.1 r2 F1: a pair whose lineup check failed to load is never Category A and no card is actionable.
  await expect(bestMoves(page).getByRole("button", { name: "RETRY LINEUP SCENARIO" })).toBeVisible();
  await expect(categoryRows(page, "A")).toHaveCount(0);
  // A failed (ERROR) lineup check is Category C per 04; a pending or missing one is B (see the r2 F1 pending test).
  await expect(categoryRows(page, "C").filter({ hasText: "BLOCKED: LINEUP CHECK FAILED" })).toHaveCount(5);
  await expect(bestMoves(page).locator(".wpm-no-move")).toHaveAttribute("data-reason", "NONE_PASSED_ELIGIBILITY");
  await expect(moveCards(page).and(page.locator('[data-actionable="true"]'))).toHaveCount(0);
  for (const index of [0, 4]) {
    await expect(moveCards(page).nth(index)).toContainText("USABLE STARTS NOT VERIFIED");
    await expect(moveCards(page).nth(index)).toContainText("POINTS GAIN NOT YET ESTIMABLE");
  }
  await expect(page.getByRole("table", { name: /My roster and lineup/ })).toBeVisible();
});

test("r2 D-05/D-07: points basis named and the long-term (ROS) comparison shown separately (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page, { advanced: false });
  const cards = moveCards(page);
  // V2.3: the ROS comparison is inside each compact card's collapsed "Move details".
  await cards.nth(0).locator("details.v23-move-details > summary").click();
  await cards.nth(2).locator("details.v23-move-details > summary").click();
  const ros = cards.nth(0).getByRole("group", { name: /LONG-TERM \(ROS\) PROTECTION/ });
  await expect(ros).toContainText("Drop Synthetic Resting Center: season FP/G 19.60 (30 games, 2026-27) · rest-of-season games 52");
  await expect(ros).toContainText("Add Synthetic Sharpshooter: season FP/G 24.20 (19 games, 2026-27) · rest-of-season games 50");
  await expect(ros).toContainText("season-to-date, not a projection");
  const checked = cards.nth(2).getByRole("group", { name: /LONG-TERM \(ROS\) PROTECTION/ });
  await expect(checked).toContainText("rest-of-season games 40");
  await expect(checked).toContainText("Backend permanent-drop check: 38 games after the window");
  const table = page.getByRole("table", { name: /My roster and lineup/ });
  await table.getByRole("button", { name: "Details for Synthetic Guard" }).click();
  await expect(table).toContainText("Backend blended FP/G (basis of the historical-rate estimates):");
});

// V2.3.3.5: PROTECTION is now the last column (the ACTION column moved into the row details); the no-clipping check is kept.
test("r2 D-06: the roster table fits 1440px without clipping the last (PROTECTION, was ACTION) column (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await mock(page);
  await open(page, { advanced: false });
  const table = page.getByRole("table", { name: /My roster and lineup/ });
  await expect(table).toBeVisible();
  const scroll = table.locator("xpath=..");
  const { scrollWidth, clientWidth } = await scroll.evaluate((node) => ({ scrollWidth: node.scrollWidth, clientWidth: node.clientWidth }));
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  const header = table.getByRole("columnheader", { name: /^PROTECTION/ });
  const box = await header.boundingBox();
  const container = await scroll.boundingBox();
  expect(box && container && box.x + box.width <= container.x + container.width + 1).toBeTruthy();
});

// ---- r3: failed scenario reads can be retried; successes are re-read when the horizon's moves reload ----------

test("r3 a failed scenario batch is not cached: RETRY LINEUP SCENARIO re-reads it (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { scenarioBatchStatus: (call) => (call === 1 ? 503 : 200) });
  await open(page, { advanced: false });
  await showFive(page);
  await expect(moveCards(page)).toHaveCount(5);
  await expect(moveCards(page).nth(0)).toContainText("USABLE STARTS NOT VERIFIED");
  await expect(categoryRows(page, "A")).toHaveCount(0);
  await page.getByRole("button", { name: "RETRY LINEUP SCENARIO" }).click();
  await expect.poll(() => recorder.scenarioBatches.length).toBe(2);
  await expect(moveCards(page).nth(0)).not.toContainText("USABLE STARTS NOT VERIFIED");
  await expectDefaultSplit(page);
  await expect(page.getByRole("button", { name: "RETRY LINEUP SCENARIO" })).toHaveCount(0);
  expect(recorder.scenarioBatches[1]).toBe(recorder.scenarioBatches[0]);
  expect(recorder.unexpected).toEqual([]);
});

// V2.1 r2 D-02: a successful transactions read is reused per waiver mode for the page session, so re-selecting a horizon
// no longer re-reads its moves; failed scenario reads are still never cached and are re-read on re-select.
test("r3 re-selecting a horizon re-reads only failed scenarios and reuses its session transactions (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { scenarioBatchStatus: (call) => (call === 1 ? 503 : 200) });
  await open(page, { advanced: false, all: true });  // V2.3: table under VIEW ALL OPPORTUNITIES
  await expect.poll(() => recorder.scenarioBatches.length).toBe(1);
  await expect(moveCards(page).nth(0)).toContainText("USABLE STARTS NOT VERIFIED");
  const horizon = windowGroup(page);
  await horizon.getByRole("radio", { name: "NEXT 7 DAYS" }).check();
  await expect.poll(() => recorder.scenarioBatches.length).toBe(2);
  await horizon.getByRole("radio", { name: "REST OF WEEK" }).check();
  await expect.poll(() => recorder.scenarioBatches.length).toBe(3);
  await expect(moveCards(page).nth(0)).not.toContainText("USABLE STARTS NOT VERIFIED");
  await expectDefaultSplit(page);
  await horizon.getByRole("radio", { name: "NEXT 7 DAYS" }).check();
  await expectDefaultSplit(page);
  await expect(opportunityTable(page)).toHaveAccessibleName(/NEXT 7 DAYS/);
  // V2.3.3.5: the data-timestamp line moved from the window control into ADVANCED ANALYSIS → Data timestamps.
  await expect(page.locator(".wpm-freshness")).toContainText("reused for this waiver mode this session");
  // The next_7_days moves were not re-read, so its earlier successful scenarios are reused (same transactions response).
  await page.waitForTimeout(300);
  expect(recorder.scenarioBatches.map((item) => item.split(":").pop())).toEqual(["this_week", "next_7_days", "this_week"]);
  expect(recorder.transactionModes).toEqual(["this_week", "next_7_days"]);
  expect(recorder.unexpected).toEqual([]);
});

// ---- V2.1: daily strategy + visible waiver recommendations (synthetic fixtures only) ----------------------------

// Conflict snapshot: an injury-slot occupant whose persisted eligibility no longer lists the slot makes capacity
// CONFLICTING / UNDETERMINED. Transactions say INSUFFICIENT EVIDENCE, the board still names candidates and the
// per-drop comparison still says STREAM/ADD. The page must show C (blocked) rows, never A.
const conflictCapacity: Row = { state: "conflicting", transaction_shape: "UNDETERMINED",
  headline: "Synthetic: roster capacity is conflicting.", short_reason: "Synthetic conflict",
  blockers: ["Synthetic IL Star occupies IL but persisted Yahoo eligibility does not list IL."],
  assignment_as_of: "2026-12-26T15:17:04Z", evidence: { as_of: "2026-12-27T03:35:14.400022Z" },
  assignments: [{ player_id: 120, player_name: "Synthetic IL Star", roster_slot: "IL", slot_kind: "injury", eligible_positions_known: true,
    eligible_injury_slots: [], positions: "PG,SG", yahoo_status: null, status_label: null, injury_note: null }] };
const conflictOptions = (): Options => ({
  transactionsFor: (mode) => ({ status: 200, body: transactions(mode, { decision: "INSUFFICIENT EVIDENCE",
    decision_reasons: ["Synthetic: roster capacity could not be determined."], top_supported_transactions: [], watch_transactions: [],
    evaluated_pair_count: 0, supported_pair_count: 0, watch_pair_count: 0, roster_capacity: conflictCapacity }) }),
  boardFor: (mode) => ({ status: 200, body: board(mode, { roster_capacity: conflictCapacity,
    roster: [{ player_id: 103, player_name: "Synthetic Resting Center", roster_decision: "review_replacement" }],
    candidates: [
      boardCandidate(310, "Synthetic Board Wing", { decision_rank: 2, recommended_action: "WATCH",
        evidence_blockers: ["Synthetic blocker: role not verified."] }),
      boardCandidate(311, "Synthetic Board Guard", { decision_rank: 1, recommended_action: "ADD",
        evidence_blockers: ["Synthetic blocker: roster capacity conflicting."] }),
    ] }) }),
  replacementsFor: (dropId, mode) => ({ status: 200, body: replacementPayload(dropId, mode, { roster_capacity: conflictCapacity,
    drop_summary: { drop_player_id: dropId, drop_player_name: "Synthetic Resting Center", result: "ADD",
      headline: "Synthetic per-drop headline: stream upgrade.", best_valid_replacement_id: 301 },
    candidates: [
      boardCandidate(301, "Synthetic Stream Target", { recommended_action: "STREAM", verdict: "SUPPORTED_ADD" }),
      boardCandidate(302, "Synthetic Add Target", { recommended_action: "ADD", verdict: "SUPPORTED_ADD" }),
      boardCandidate(303, "Synthetic Watch Target", { recommended_action: "WATCH" }),
      boardCandidate(304, "Synthetic Pass Target", { recommended_action: "PASS" }),
    ] }) }),
});

test("V2.1 conflict snapshot: IL blocker card, blocked C rows (never A) and named B candidates (synthetic)", async ({ page }) => {
  const recorder = await mock(page, conflictOptions());
  await open(page, { advanced: false, all: true });
  const section = bestMoves(page);
  await expect(opportunityTable(page)).toBeVisible();
  const card = section.getByRole("article", { name: "ROSTER BLOCKER: Synthetic IL Star in IL" });
  await expect(card).toContainText("Persisted Yahoo eligibility (PG,SG) no longer lists IL");
  await expect(card).toContainText("move Synthetic IL Star out of IL");
  await expect(card).toContainText("Synthetic IL Star occupies IL but persisted Yahoo eligibility does not list IL.");
  // r2 D-03: the full import timestamp, Pacific time plus the UTC instant.
  await expect(card).toContainText(/Yahoo roster import .*PT \(2026-12-27T03:35:14Z\)/);
  await expect(categoryRows(page, "A")).toHaveCount(0);
  const c = categoryRows(page, "C");
  await expect(c).toHaveCount(2);
  await expect(c.nth(0)).toContainText("Synthetic Stream Target");
  await expect(c.nth(0)).toContainText("BLOCKED: ROSTER LEGALITY");
  await expect(c.nth(0)).toContainText("Unblock:");
  await expect(c.nth(1)).toContainText("Synthetic Add Target");
  const b = categoryRows(page, "B");
  // Board candidates in backend decision_rank order; the per-drop WATCH target is B too. PASS is never listed.
  await expect(b.filter({ hasText: "Synthetic Board Guard" })).toContainText("Synthetic blocker: roster capacity conflicting.");
  await expect(b.filter({ hasText: "Synthetic Board Wing" })).toContainText("Synthetic blocker: role not verified.");
  await expect(b.filter({ hasText: "Synthetic Watch Target" })).toHaveCount(1);
  await expect(opportunityTable(page)).not.toContainText("Synthetic Pass Target");
  const ranks = await opportunityTable(page).locator("tbody tr[data-category]").evaluateAll((rows) => rows.map((row) => row.getAttribute("data-category")));
  expect(ranks.join("")).toMatch(/^B+C+$/);
  const noMove = section.locator(".wpm-no-move");
  await expect(noMove).toContainText("NO VERIFIED ACTIONABLE MOVE");
  await expect(noMove).toHaveAttribute("data-reason", "ENGINE_COULD_NOT_EVALUATE");
  await expect(noMove).toContainText("Backend decision: INSUFFICIENT EVIDENCE.");
  // Every row has a reason; unsupported FP is text, never a number.
  for (const row of await opportunityTable(page).locator("tbody tr[data-category]").all()) {
    await expect(row.locator("td").nth(7)).not.toBeEmpty();
    await expect(row.locator("td").nth(7)).not.toHaveText("");
  }
  await expect(c.nth(0).locator("td").nth(5)).toContainText("NOT ESTIMABLE");
  await expect(section.getByRole("button", { name: /add|drop|claim|execute|submit/i })).toHaveCount(0);
  // Bounded reads: <= 3 per-drop comparisons; scenario batches read <= 5 pairs each.
  expect(recorder.replacementCalls.length).toBeLessThanOrEqual(3);
  expect(recorder.replacementCalls).toContain("103:this_week");
  for (const batch of recorder.scenarioBatches) expect(batch.split(":")[0].split(",").length).toBeLessThanOrEqual(5);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
});

test("V2.1 actionable snapshot: A rows in backend order with the historical-rate FP difference (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await open(page, { advanced: false });
  const a = categoryRows(page, "A");
  await expectDefaultSplit(page);
  await expect(a.nth(0)).toContainText("A1");
  await expect(a.nth(0)).toContainText("Synthetic Sharpshooter");
  await expect(a.nth(0)).toContainText("ACTIONABLE — ADD");
  await expect(a.nth(0)).toContainText("+12.5 Yahoo FP");
  await expect(a.nth(0)).toContainText("HISTORICAL-RATE SCENARIO ESTIMATE");
  await expect(a.nth(0)).toContainText("+1 (10 → 11)");
  // V2.3.3.4: the INCOMPLETE pair is U1 (lineup impact unverified), never A2.
  const u = categoryRows(page, "U");
  await expect(u.nth(0)).toContainText("U1");
  await expect(u.nth(0)).toContainText("Synthetic Comeback Guard");
  await expect(u.nth(0)).toContainText("MODEL SUPPORTED — LINEUP IMPACT UNVERIFIED");
  await expect(u.nth(0)).toContainText("NOT ESTIMABLE");
  await expect(u.nth(0)).not.toContainText("Yahoo FP");
  await expect(bestMoves(page).locator(".wpm-no-move")).toHaveCount(0);
  await expect(categoryRows(page, "B").filter({ hasText: "Synthetic Board Prospect" })).toContainText("POTENTIAL TARGET — WATCH");
  const ranks = await opportunityTable(page).locator("tbody tr[data-category]").evaluateAll((rows) => rows.map((row) => row.getAttribute("data-category")));
  expect(ranks.join("")).toMatch(/^A+U+B+C*$/);
  await expect(bestMoves(page).getByText(TIMING_TEXT)).toHaveCount(0);
  expect(recorder.boardModes).toEqual(["this_week"]);
  expect(recorder.replacementCalls.length).toBeLessThanOrEqual(3);
  expect(recorder.unexpected).toEqual([]);
});
const TIMING_TEXT = "TRANSACTION TIMING NOT VERIFIED";

for (const [name, offset, date] of [["TODAY", 0, TODAY], ["TOMORROW", 1, "2026-12-27"]] as const) {
  test(`V2.1 ${name} window: single-date lineup + scenario, this_week waiver reads, timing not verified (synthetic)`, async ({ page }) => {
    const recorder = await mock(page);
    await open(page, { advanced: false });
    await expectDefaultSplit(page);
    await windowGroup(page).getByRole("radio", { name }).check();
    await expect(page.locator(".matchup-horizon")).toContainText(`${name} — SINGLE PACIFIC DATE — not the Yahoo matchup week`);
    await expect(bestMoves(page).locator(".wpm-timing")).toContainText(TIMING_TEXT);
    await expect.poll(() => recorder.scenarioBatches.some((batch) => batch.endsWith(`:${name.toLowerCase()}`))).toBe(true);
    // Daily windows never yield an actionable row or card.
    await expect(categoryRows(page, "A")).toHaveCount(0);
    await expect(categoryRows(page, "B").first()).toContainText(TIMING_TEXT);
    await expect(moveCards(page).first()).toContainText(`NOT ACTIONABLE — ${TIMING_TEXT}`);
    // V2.2: the consolidated roster table carries the selected Pacific date (the separate daily table was removed).
    await expect(region(page, "MY ROSTER").getByRole("table", { name: /My roster and lineup/ }))
      .toHaveAccessibleName(new RegExp(offset ? "Sun, Dec 27, 2026" : "Sat, Dec 26, 2026"));
    expect(recorder.lineupDates.at(-1)).toBe(date);
    expect(recorder.transactionModes.every((mode) => mode === "this_week")).toBe(true);
    expect(recorder.boardModes).toEqual(["this_week"]);
    expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
    expect(recorder.unexpected).toEqual([]);
  });
}

test("V2.1 window selection changes the request params (lineup date, scenario window, waiver mode) (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await open(page, { advanced: false, all: true });  // V2.3: table under VIEW ALL OPPORTUNITIES
  await expect.poll(() => recorder.scenarioBatches.length).toBe(1);
  await windowGroup(page).getByRole("radio", { name: "NEXT 14 DAYS" }).check();
  await expect.poll(() => recorder.scenarioBatches.some((batch) => batch.endsWith(":next_14_days"))).toBe(true);
  expect(recorder.transactionModes).toEqual(["this_week", "next_14_days"]);
  expect(recorder.boardModes).toEqual(["this_week", "next_14_days"]);
  expect(recorder.replacementCalls.some((call) => call.endsWith(":next_14_days"))).toBe(true);
  await expect(opportunityTable(page)).toHaveAccessibleName(/NEXT 14 DAYS/);
});

const ERROR_CASES: [number, string][] = [[404, "NOT FOUND (HTTP 404)"], [409, "CONFLICT (HTTP 409)"], [422, "REQUEST REJECTED (HTTP 422)"],
  [500, "SERVER ERROR (HTTP 500)"], [502, "BAD GATEWAY (HTTP 502)"], [504, "GATEWAY TIMEOUT (HTTP 504)"]];
for (const [status, text] of ERROR_CASES) {
  test(`V2.1 transactions HTTP ${status} maps to a distinct error, never to "no move" (synthetic)`, async ({ page }) => {
    await mock(page, { transactionsFor: () => ({ status, body: { detail: `Synthetic ${status} detail` } }) });
    await open(page, { advanced: false });
    const alert = page.getByRole("alert").filter({ hasText: "Best moves could not be loaded." });
    await expect(alert).toContainText(text);
    await expect(alert).toContainText("This is not evidence that no useful move exists.");
    await expect(alert.getByRole("button", { name: "Retry" })).toBeVisible();
    await expect(bestMoves(page).locator(".wpm-no-move")).toHaveAttribute("data-reason", "API_FAILED");
    await expect(categoryRows(page, "A")).toHaveCount(0);
    await expect(page.getByRole("table", { name: /My roster and lineup/ })).toBeVisible();
  });
}

test("V2.1 network failure and a board error are explicit and retryable (synthetic)", async ({ page }) => {
  let boardStatus = 502;
  const recorder = await mock(page, { transactionsAbort: true,
    boardFor: (mode) => (boardStatus === 200 ? { status: 200, body: board(mode) } : { status: boardStatus, body: { detail: "Synthetic board down" } }) });
  await open(page, { advanced: false });
  await expect(page.getByRole("alert").filter({ hasText: "Best moves could not be loaded." })).toContainText("NETWORK ERROR");
  const boardAlert = page.getByRole("alert").filter({ hasText: "Named waiver candidates could not be loaded." });
  await expect(boardAlert).toContainText("BAD GATEWAY (HTTP 502)");
  boardStatus = 200;
  await boardAlert.getByRole("button", { name: "Retry" }).click();
  await expect(boardAlert).toHaveCount(0);
  await expect.poll(() => recorder.boardModes.length).toBe(2);
});

test("V2.1 COMPARE A PLAYER: per-drop targets with scenario cells and index never labelled FP (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { replacementsFor: (dropId, mode) => ({ status: 200, body: replacementPayload(dropId, mode, dropId === 101 ? {
    drop_summary: { drop_player_id: 101, drop_player_name: "Synthetic Guard", result: "ADD", headline: "Synthetic compare headline.", best_valid_replacement_id: 201 },
    candidates: [
      boardCandidate(201, "Synthetic Compare Target", { recommended_action: "ADD", verdict: "SUPPORTED_ADD", comparison: { net_improvement: 0.125 } }),
      boardCandidate(305, "Synthetic Second Target", { recommended_action: "PASS", verdict: "PASS" }),
    ] } : {}) }) });
  await open(page);  // V2.3: COMPARE A PLAYER is inside ADVANCED ANALYSIS
  const section = region(page, "COMPARE A PLAYER");
  await expectDefaultSplit(page);
  const before = recorder.replacementCalls.length;
  expect(before).toBeLessThanOrEqual(3);
  await section.getByLabel("Roster player to compare").selectOption({ label: "Synthetic Guard" });
  const table = section.getByRole("table", { name: /Compare a player/ });
  await expect(table.getByRole("columnheader", { name: "Roster-index change (backend model index, not FP)" })).toBeVisible();
  await expect(section).toContainText("Synthetic compare headline.");
  const row = table.getByRole("row", { name: /Synthetic Compare Target/ });
  await expect(row).toContainText("+12.5 Yahoo FP");
  await expect(row).toContainText("+1 (10 → 11)");
  await expect(row).toContainText("0.125");
  await expect(row).not.toContainText("0.125 Yahoo FP");
  await expect(table.getByRole("row", { name: /Synthetic Second Target/ })).toContainText("NOT ESTIMABLE");
  await expect.poll(() => recorder.scenarioBatches.some((batch) => batch.startsWith("201:101,305:101:"))).toBe(true);
  expect(recorder.replacementCalls).toContain("101:this_week");
  expect(recorder.replacementCalls.length).toBe(before + 1);
  expect(recorder.unexpected).toEqual([]);
});

test("V2.1 INCOMPLETE lineup shows LINEUP RECOMMENDATION UNAVAILABLE, never a start/bench answer (synthetic)", async ({ page }) => {
  await mock(page, { lineupFor: (date) => ({ status: 200, body: lineup(date, { optimization_status: "INCOMPLETE" }) }) });
  await open(page, { advanced: false });
  const section = region(page, "MY ROSTER");
  await expect(section).toContainText("LINEUP RECOMMENDATION UNAVAILABLE");
  const daily = section.getByRole("table", { name: /My roster and lineup/ });
  const guard = daily.getByRole("row", { name: /Synthetic Guard/ }).first();
  // V2.3.3.5: the TODAY column (second data cell) replaced LINEUP/ACTION: VERIFY, never a slot or a start/bench answer;
  // the row details keep "Lineup recommendation unavailable" as the suggested action.
  await expect(guard.locator("td").nth(1)).toContainText("VERIFY");
  await expect(guard.locator("td").nth(1)).not.toContainText(/START|BENCH/);
  const detail = await rosterDetail(page, "Synthetic Guard");
  await expect(detail).toContainText(/Suggested action:\s*Lineup recommendation unavailable/);
  await expect(detail.locator("dd").filter({ hasText: /^START|^BENCH/ })).toHaveCount(0);
});

test("V2.1 axe: conflict snapshot with comparison open has no serious or critical violations (synthetic)", async ({ page }) => {
  await mock(page, conflictOptions());
  await open(page);  // V2.3: COMPARE A PLAYER is inside ADVANCED ANALYSIS
  await expect(categoryRows(page, "C")).toHaveCount(2);
  await region(page, "COMPARE A PLAYER").getByLabel("Roster player to compare").selectOption({ label: "Synthetic Resting Center" });
  await expect(region(page, "COMPARE A PLAYER").getByRole("table", { name: /Compare a player/ })).toBeVisible();
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((violation) => violation.impact === "serious" || violation.impact === "critical");
  expect(serious.map((violation) => `${violation.id}: ${violation.help}`), JSON.stringify(serious.map((v) => v.nodes.map((n) => [n.target, n.failureSummary])))).toEqual([]);
});

// ---- V2.1 fix round r2 (synthetic) -----------------------------------------------------------------------------

test("V2.1 r2 F1: while the lineup check is pending nothing is ACTIONABLE (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { scenarioDelayMs: 2500 });
  await open(page, { advanced: false });
  await showFive(page);
  await expect(moveCards(page)).toHaveCount(5);
  await expect.poll(() => recorder.scenarioBatches.length).toBe(1);
  await expect(bestMoves(page)).toContainText("Checking the lineup scenario for the listed pairs");
  await expect(categoryRows(page, "A")).toHaveCount(0);
  const statuses = await opportunityTable(page).locator("tbody tr[data-category]").evaluateAll((rows) =>
    rows.map((row) => row.textContent ?? ""));
  expect(statuses.filter((text) => /(?<!NOT )ACTIONABLE —/.test(text))).toEqual([]);
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(0);
  await expect(bestMoves(page).locator(".wpm-no-move")).toHaveCount(0);
  await expect(categoryRows(page, "B").first()).toContainText("LINEUP CHECK NOT VERIFIED");
  // Once the read lands, the verified pairs become Category A.
  await expectDefaultSplit(page, { timeout: 10000 });
  await expect(categoryRows(page, "A").first()).toContainText("ACTIONABLE — ADD");
});

test("V2.1 r2 F2: transactions without roster_capacity never yield an actionable card (synthetic)", async ({ page }) => {
  await mock(page, { transactionsFor: (mode) => ({ status: 200, body: transactions(mode, { roster_capacity: undefined }) }) });
  await open(page, { advanced: false });
  await showFive(page);
  await expect(moveCards(page)).toHaveCount(5);
  await expect.poll(() => moveCards(page).evaluateAll((cards) => cards.map((card) => card.getAttribute("data-actionable"))))
    .toEqual(["false", "false", "false", "false", "false"]);
  await expect(categoryRows(page, "A")).toHaveCount(0);
});

test("V2.1 r2 F5: a watch (B) row whose drop is PROTECTED says so (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page, { advanced: false });
  await expectDefaultSplit(page);
  await page.getByRole("table", { name: /My roster and lineup/ })
    .getByRole("combobox", { name: "Protection for Synthetic Unknown Forward" }).selectOption("PROTECTED");
  await expect(categoryRows(page, "B").filter({ hasText: "Synthetic Watch Wing" })).toContainText("drop is PROTECTED");
});

test("V2.1 r2 F4: COMPARE rows show timing on a daily window and the protected-drop blocker (synthetic)", async ({ page }) => {
  await mock(page, { replacementsFor: (dropId, mode) => ({ status: 200, body: replacementPayload(dropId, mode, dropId === 101 ? {
    candidates: [boardCandidate(201, "Synthetic Compare Target", { recommended_action: "ADD", verdict: "SUPPORTED_ADD" })] } : {}) }) });
  await open(page);  // V2.3: COMPARE A PLAYER is inside ADVANCED ANALYSIS
  await expectDefaultSplit(page);
  await windowGroup(page).getByRole("radio", { name: "TODAY" }).check();
  const section = region(page, "COMPARE A PLAYER");
  await section.getByLabel("Roster player to compare").selectOption({ label: "Synthetic Guard" });
  const row = section.getByRole("table", { name: /Compare a player/ }).getByRole("row", { name: /Synthetic Compare Target/ });
  await expect(row).toContainText(`ADD — ${TIMING_TEXT}`);
  await page.getByRole("table", { name: /My roster and lineup/ }).getByRole("combobox", { name: "Protection for Synthetic Guard" }).selectOption("PROTECTED");
  await expect(row).toContainText("ADD — BLOCKED: PROTECTED DROP");
});

test("V2.1 r2 F4: COMPARE rows show the roster-capacity blocker when the gate is closed (synthetic)", async ({ page }) => {
  await mock(page, conflictOptions());
  await open(page);  // V2.3: COMPARE A PLAYER is inside ADVANCED ANALYSIS
  const section = region(page, "COMPARE A PLAYER");
  await section.getByLabel("Roster player to compare").selectOption({ label: "Synthetic Resting Center" });
  const row = section.getByRole("table", { name: /Compare a player/ }).getByRole("row", { name: /Synthetic Stream Target/ });
  await expect(row).toContainText("STREAM — BLOCKED: ROSTER LEGALITY");
  // r2 F3: the blocked per-drop headline is never presented as advice.
  await expect(categoryRows(page, "C").first()).toContainText("Per-drop summary (blocked by roster legality):");
});

test("V2.1 r2 D-01: COMPARE shares the in-flight replacements read of a drop candidate (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { replacementsDelayMs: 1500 });
  await open(page);  // V2.3: COMPARE A PLAYER is inside ADVANCED ANALYSIS
  await expect.poll(() => recorder.replacementCalls).toContain("103:this_week");
  await region(page, "COMPARE A PLAYER").getByLabel("Roster player to compare").selectOption({ label: "Synthetic Resting Center" });
  await expect(region(page, "COMPARE A PLAYER").getByRole("table", { name: /Compare a player/ })).toBeVisible({ timeout: 10000 });
  expect(recorder.replacementCalls.filter((call) => call === "103:this_week")).toHaveLength(1);
  expect(recorder.unexpected).toEqual([]);
});

test("V2.1 r2 D-02: TODAY / TOMORROW / REST OF WEEK reuse one transactions read (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await open(page, { advanced: false });
  await expectDefaultSplit(page);
  for (const name of ["TODAY", "TOMORROW", "REST OF WEEK"]) {
    await windowGroup(page).getByRole("radio", { name }).check();
    await expect.poll(() => recorder.scenarioBatches.some((batch) => batch.endsWith(`:${name === "REST OF WEEK" ? "this_week" : name.toLowerCase()}`))).toBe(true);
  }
  await expectDefaultSplit(page);
  await expect(page.locator(".matchup-horizon")).toContainText("2026");
  expect(recorder.transactionModes).toEqual(["this_week"]);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
});

test("V2.1 r2 F6: a scenario computed for another date is NOT VERIFIED, never Category A (synthetic)", async ({ page }) => {
  await mock(page, { scenarioFor: (add, drop, window) => ({ status: 200, body: { ...scenario(add, drop, window), window_start: "2026-12-20" } }) });
  await open(page, { advanced: false });
  await showFive(page);
  await expect(moveCards(page)).toHaveCount(5);
  await expect(categoryRows(page, "B").first()).toContainText("LINEUP CHECK NOT VERIFIED");
  await expect(categoryRows(page, "A")).toHaveCount(0);
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(0);
});

// ---- V2.2: IL holdover strategy, shared transaction eligibility, schedule explanations, dev identifier (synthetic) ----

const HOLDOVER_REASON = "Synthetic IL Star occupies IL, but persisted Yahoo eligibility (PG, SG) no longer lists IL (status D): a possible IL holdover. Yahoo may block adds until resolved; not verified.";
const holdoverEligibility: Row = { state: "YAHOO_CHECK_REQUIRED", label: "YAHOO CHECK REQUIRED",
  headline: "Model-supported comparison; Yahoo transaction eligibility is not verified.", reasons: [HOLDOVER_REASON],
  il_holdovers: [{ player_id: 120, player_name: "Synthetic IL Star", roster_slot: "IL", yahoo_status: "D", eligible_positions: ["PG", "SG"], il_state: "POSSIBLE_IL_HOLDOVER" }] };
const holdoverCapacity: Row = { ...availableCapacity, warnings: [HOLDOVER_REASON], transaction_eligibility: holdoverEligibility, requires_drop: true,
  open_roster_spots: 0, evidence: { as_of: "2026-12-26T15:17:04Z" },
  assignments: [{ player_id: 120, player_name: "Synthetic IL Star", roster_slot: "IL", slot_kind: "injury", eligible_positions_known: true,
    eligible_injury_slots: [], positions: "PG,SG", yahoo_status: "D", status_label: "D", injury_note: "Synthetic knee", il_state: "POSSIBLE_IL_HOLDOVER" }] };
const gate = (row: Row): Row => ({ ...row, decision: row.decision === "INSUFFICIENT EVIDENCE" ? row.decision : "HYPOTHETICAL - YAHOO CHECK REQUIRED",
  model_decision: row.decision === "INSUFFICIENT EVIDENCE" ? undefined : row.decision });
function holdoverLineup(date: string): Row {
  const base = lineup(date) as Row & { recommended_bench: Row[] };
  return { ...base, transaction_eligibility: holdoverEligibility, slot_assignment_as_of: "2026-12-26",
    il_states: [{ player_id: 120, player_name: "Synthetic IL Star", roster_slot: "IL", il_state: "POSSIBLE_IL_HOLDOVER" }],
    recommended_bench: [...base.recommended_bench, player("120", "Synthetic IL Star", "IL", { yahoo_status: "D", status_state: "YAHOO_DESIGNATION",
      status_label: "D", eligible_positions: ["PG", "SG"], games: [{ game_id: "0022600120", game_date: "2026-12-27", home_team: "SYN", away_team: "NYK",
        opponent: "NYK", home_away: "HOME", status_label: "7:00 pm ET" }] })] };
}
const holdoverOptions = (): Options => ({
  lineupFor: (date) => ({ status: 200, body: holdoverLineup(date) }),
  transactionsFor: (mode) => {
    const base = transactions(mode) as Row & { top_supported_transactions: Row[] };
    return { status: 200, body: { ...base, decision: "HYPOTHETICAL - YAHOO CHECK REQUIRED", model_decision: "ADD",
      roster_capacity: holdoverCapacity, transaction_eligibility: holdoverEligibility,
      top_supported_transactions: base.top_supported_transactions.map(gate) } };
  },
  boardFor: (mode) => ({ status: 200, body: board(mode, { roster_capacity: holdoverCapacity, transaction_eligibility: holdoverEligibility }) }),
  replacementsFor: (dropId, mode) => ({ status: 200, body: replacementPayload(dropId, mode, { roster_capacity: holdoverCapacity,
    transaction_eligibility: holdoverEligibility }) }),
});
function activation(activateId: number, dropId: number | null, window: string): Row {
  return { model_version: "lineup-activation-scenario-v1", activate_player_id: activateId, activate_player_name: "Synthetic IL Star",
    activate_yahoo_status: "D", drop_player_id: dropId, drop_player_name: dropId ? `Synthetic ${dropId}` : null, requires_drop: true,
    activation_timing: "ACTIVATION TIMING NOT VERIFIED", window, window_start: startFor(window), window_end: "2026-12-27",
    days: [
      { date: "2026-12-26", baseline_usable_starts: 5, scenario_usable_starts: 5, baseline_status: "EXACT", scenario_status: "EXACT",
        activated_conditional_start: false, activated_confirmed_start: false, benched_starters: [], drop_started_baseline: false,
        baseline_value_total: 50, scenario_value_total: 50, activated_value: 0 },
      { date: "2026-12-27", baseline_usable_starts: 5, scenario_usable_starts: 5, baseline_status: "EXACT", scenario_status: "QUALIFIED",
        activated_conditional_start: true, activated_confirmed_start: false, benched_starters: [105], drop_started_baseline: false,
        baseline_value_total: 50, scenario_value_total: 81.5, activated_value: 39.5 },
    ],
    historical_rate_estimate: { state: "AVAILABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", baseline: 100, confirmed_estimate: 92,
      conditional_estimate: 131.5, confirmed_delta: -8, conditional_delta: 31.5, delta: -8, activated_conditional_value: 39.5,
      status_label: "GAME STATUS UNCERTAIN (D)", basis: "Synthetic basis.", reasons: [] },
    totals: { state: "COMPLETE", conditional_starts: 1, confirmed_starts: 0, baseline_usable_starts: 10, scenario_usable_starts: 10,
      usable_starts_delta: 0, benched_starter_dates: 1, incomplete_dates: [],
      reasons: ["Synthetic: current designation D, so starts are conditional on playing; none is confirmed."] },
    permanent_drop_gate: { state: "PASSED", detail: "Synthetic permanent-drop gate detail.", check: null, net_improvement: 0.4 },
    uncertainty: ["Synthetic activation uncertainty."], limitations: ["Synthetic: read-only, conditional."] };
}

test("V2.2 RED 3: a possible IL holdover makes every model-supported pair HYPOTHETICAL, never actionable or SUPPORTED ADD (synthetic)", async ({ page }) => {
  const recorder = await mock(page, holdoverOptions());
  await open(page, { advanced: false, all: true });
  await expect(opportunityTable(page)).toBeVisible();
  const hypothetical = opportunityTable(page).locator('tbody tr[data-category="H"]');
  await expect(hypothetical).toHaveCount(5);
  await expect(categoryRows(page, "A")).toHaveCount(0);
  await expect(hypothetical.first()).toContainText("HYPOTHETICAL - YAHOO CHECK REQUIRED");
  await expect(hypothetical.first()).toContainText("Yahoo check required — see IL issue");
  await expect(hypothetical.first()).toContainText("ADD");
  const banner = page.getByTestId("transaction-eligibility-banner");
  await expect(banner).toHaveCount(1);
  await expect(banner).toContainText("HYPOTHETICAL - YAHOO CONFIRMATION REQUIRED");
  await expect(banner).toContainText("Synthetic IL Star");
  await expect(bestMoves(page)).toContainText("Model-supported comparison; Yahoo transaction eligibility is not verified.");
  await expect(bestMoves(page)).not.toContainText("SUPPORTED ADD");
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(0);
  await expect(moveCards(page).first()).toContainText("Underlying model verdict: ADD");
  await expect(bestMoves(page).locator(".wpm-no-move")).toHaveAttribute("data-reason", "YAHOO_CHECK_REQUIRED");
  // RED 7: the full IL reason is shown once (banner details), never visibly in every pair row.
  await expect(opportunityTable(page).getByText(HOLDOVER_REASON).filter({ visible: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /add|drop|claim|execute|submit|activate/i })).toHaveCount(0);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
});

test("V2.2 RED 7: the conflict blocker text is not repeated in every blocked pair row (synthetic)", async ({ page }) => {
  await mock(page, conflictOptions());
  await open(page, { advanced: false });
  await expect(categoryRows(page, "C")).toHaveCount(2);
  const long = (conflictCapacity.blockers as string[])[0];
  await expect(opportunityTable(page).getByText(long).filter({ visible: true })).toHaveCount(0);
  await expect(categoryRows(page, "C").first()).toContainText("BLOCKED: ROSTER LEGALITY");
});

test("V2.2 RED 4: a team game label beside an UNKNOWN participation state is explained (synthetic)", async ({ page }) => {
  await mock(page, { lineupFor: (date) => {
    const body = lineup(date) as Row & { recommended_starters: Row[] };
    body.recommended_starters = body.recommended_starters.map((row) => row.player_id === "105"
      ? { ...row, schedule_state: "UNKNOWN", known_scheduled_games: null, uncertain: true,
        schedule_note: "Synthetic: game status not refreshed since the schedule import." } : row);
    return { status: 200, body };
  } });
  await open(page, { advanced: false });
  const table = page.getByRole("table", { name: /My roster and lineup/ });
  const util = table.getByRole("row", { name: /Synthetic Util Forward/ }).first();
  await expect(util).toContainText("vs LAL");
  await expect(util).toContainText("TEAM GAME LISTED");
  await expect(util).toContainText("participation NOT ESTABLISHED");
  // V2.3.3.5: the decision-first column set (saved slot / FP/G / action are in the row details panel).
  for (const name of ["PLAYER", "POSITION", "TODAY", "NEXT GAME", "WEEKLY OPPORTUNITY", "STATUS", "PROTECTION"]) {
    await expect(table.getByRole("columnheader", { name: new RegExp(`^${name.replace(/[/()]/g, "\\$&")}`) })).toBeVisible();
  }
  await table.getByRole("button", { name: "Details for Synthetic Util Forward" }).click();
  await expect(table).toContainText("Synthetic: game status not refreshed since the schedule import.");
  await expect(region(page, "MY ROSTER").getByRole("table", { name: /Saved vs recommended lineup for/ })).toHaveCount(0);
});

test("V2.2 IL HOLDOVER STRATEGY: occupant row, KEEP IN IL vs ACTIVATE with a user-chosen drop (synthetic)", async ({ page }) => {
  const recorder = await mock(page, holdoverOptions());
  await open(page, { advanced: false });
  const section = region(page, "INJURED LIST STRATEGY");
  await manageIl(page);  // V2.3: the A/B/C strategy is inside the collapsed MANAGE IL STRATEGY disclosure.
  const table = section.getByRole("table", { name: /Injury-slot occupants/ });
  const star = table.getByRole("row", { name: /Synthetic IL Star/ });
  await expect(star).toContainText("POSSIBLE IL HOLDOVER");
  // Fix round 1 (Guardian 8): short neutral row status; the owner-observed explanation is only in the shared notice
  // and only when the rule applies (this fixture has no open regular spot, so every move needs a Yahoo check).
  await expect(star).toContainText("every move: Yahoo check required");
  await expect(star).not.toContainText(/owner-observed/i);
  await expect(star).not.toContainText("Yahoo may block");
  await expect(star).toContainText("IL");
  // QA D-03: the date-only slot_assignment_as_of is a calendar date, never a shifted timestamp.
  await expect(section).toContainText("slot assignments as of Sat, Dec 26, 2026)");
  await expect(section).not.toContainText("Dec 25, 2026");
  const drop = section.getByLabel("Drop for activation");
  // Never pre-selected without an OPEN TO DROP setting; the activated player is never a drop option.
  await expect(drop).toHaveValue("");
  await expect(drop.locator("option", { hasText: "Synthetic IL Star" })).toHaveCount(0);
  expect(recorder.activations).toEqual([]);
  await page.getByRole("table", { name: /My roster and lineup/ }).getByRole("combobox", { name: "Protection for Synthetic Wing" }).selectOption("PROTECTED");
  await expect(drop.locator("option", { hasText: "Synthetic Wing" })).toHaveCount(0);
  // V2.2.1 IL-21: roster flexibility per scenario; the activation scenario waits for an explicit drop choice.
  await expect(section.getByTestId("flexibility-keep")).toContainText("Roster flexibility");
  await expect(section.getByTestId("flexibility-activate")).toContainText("Choose a drop");
  await drop.selectOption({ label: "Synthetic Resting Center" });
  await expect.poll(() => recorder.activations).toEqual(["120:103:this_week"]);
  await expect(section).toContainText("SCENARIO A — KEEP IN IL");
  await expect(section).toContainText("SCENARIO B — ACTIVATE");
  await expect(section).toContainText("ACTIVATION TIMING NOT VERIFIED");
  await expect(section).toContainText("1 conditional");
  await expect(section).toContainText("0 confirmed");
  await expect(section).toContainText("Synthetic Util Forward");
  await expect(section).toContainText("PASSED");
  const confirmed = section.getByTestId("activation-fp-confirmed");
  await expect(confirmed).toContainText("HISTORICAL-RATE SCENARIO ESTIMATE");
  await expect(confirmed).toContainText("−8.0 Yahoo FP");
  await expect(confirmed).not.toContainText("31.5");
  const conditional = section.getByTestId("activation-fp-conditional");
  await expect(conditional).toContainText("HISTORICAL-RATE SCENARIO ESTIMATE");
  await expect(conditional).toContainText("GAME STATUS UNCERTAIN (D)");
  await expect(conditional).toContainText("+31.5 Yahoo FP");
  await expect(section).toContainText("50.0 → 81.5 (activated player 39.5)");
  await expect(section).not.toContainText("HISTORICAL-RATE SCENARIO ESTIMATE NOT AVAILABLE");
  await expect(section.getByRole("button", { name: /add|drop|claim|execute|submit|activate/i })).toHaveCount(0);
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((violation) => violation.impact === "serious" || violation.impact === "critical");
  expect(serious.map((violation) => `${violation.id}: ${violation.help}`), JSON.stringify(serious.map((v) => v.nodes.map((n) => [n.target, n.failureSummary])))).toEqual([]);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
});

test("V2.2 activation estimate NOT_ESTIMABLE lists the missing inputs and shows no FP figure (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { ...holdoverOptions(), activationFor: (act, drop, window) => {
    const body = activation(act, drop, window);
    body.historical_rate_estimate = { state: "NOT_ESTIMABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", baseline: null,
      confirmed_estimate: null, conditional_estimate: null, confirmed_delta: null, conditional_delta: null, delta: null,
      activated_conditional_value: null, status_label: "GAME STATUS UNCERTAIN (D)",
      reasons: ["Synthetic 2026-12-27 current roster: INCOMPLETE evidence (schedule, eligibility, status or identity)."] };
    body.days = (body.days as Row[]).map((day) => ({ ...day, baseline_value_total: null, scenario_value_total: null, activated_value: null }));
    return { status: 200, body };
  } });
  await open(page, { advanced: false });
  const section = region(page, "INJURED LIST STRATEGY");
  await manageIl(page);
  await section.getByLabel("Drop for activation").selectOption({ label: "Synthetic Resting Center" });
  await expect.poll(() => recorder.activations).toEqual(["120:103:this_week"]);
  await expect(section).toContainText("HISTORICAL-RATE SCENARIO ESTIMATE NOT AVAILABLE");
  await expect(section).toContainText("Synthetic 2026-12-27 current roster: INCOMPLETE evidence");
  await expect(section.getByTestId("activation-fp-confirmed")).toHaveCount(0);
  await expect(section.getByTestId("activation-fp-conditional")).toHaveCount(0);
  await expect(section).toContainText("Not estimable");
});

test("V2.2 RED 8: the development preview banner shows the env label and source marker (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page, { advanced: false });
  const banner = page.getByTestId("dev-preview-banner");
  await expect(banner).toHaveCount(1);
  await expect(banner).toContainText("SYNTHETIC DEV PREVIEW");
  await expect(banner).toContainText("synthetic-source-marker");
});

// ---------------------------------------------------------------------------------------------------------------
// V2.3 Hybrid Dashboard (synthetic fixtures only). These open /matchup WITHOUT a window parameter (default NEXT 7 DAYS).
// ---------------------------------------------------------------------------------------------------------------

const UNAVAILABLE_TEXT = "Lineup recommendation unavailable. Some schedule or player information needs verification.";
// V2.3.3.5: the dashboard header became DATA STATUS & REFRESH and BEST MOVES became BEST MOVES THIS WEEK (same content).
const V2335_REGION = { "MY FANTASY DASHBOARD": "DATA STATUS & REFRESH", "BEST MOVES": "BEST MOVES THIS WEEK", "MY ROSTER": "MY ROSTER",
  "INJURED LIST STRATEGY": "INJURED LIST STRATEGY" } as const;
const v23Region = (page: Page, name: keyof typeof V2335_REGION) => region(page, V2335_REGION[name]);
const v23Cards = (page: Page) => v23Region(page, "BEST MOVES").locator("article.v23-move-card:not(.v2335-alt-card)");
async function v23Open(page: Page, query = "") {
  await page.clock.setFixedTime(new Date("2026-12-26T20:00:00Z"));
  await page.goto(`/matchup${query}`);
  await expect(page.getByRole("heading", { level: 1, name: "WEEKLY POINTS MAXIMIZER" })).toBeVisible();
}

// V2.3.3.5: the primary sections are now DATA STATUS & REFRESH, TODAY'S ACTION CENTER, BEST MOVES THIS WEEK, MY ROSTER and
// WEEKLY OPPORTUNITIES; INJURED LIST STRATEGY moved into ADVANCED ANALYSIS (asserted collapsed below).
test("V2.3 [owner UX-03] (was UX-01/UX-29): primary sections in order, then a collapsed ADVANCED ANALYSIS; dev banner kept (synthetic)", async ({ page }) => {
  const recorder = await mock(page, holdoverOptions());
  await v23Open(page);
  const names = ["DATA STATUS & REFRESH", "TODAY'S ACTION CENTER", "BEST MOVES THIS WEEK", "MY ROSTER", "WEEKLY OPPORTUNITIES"];
  const tops: number[] = [];
  for (const name of names) {
    await expect(region(page, name)).toBeVisible();
    tops.push((await region(page, name).boundingBox())!.y);
  }
  await expect(region(page, "INJURED LIST STRATEGY")).toBeHidden();
  const advanced = page.locator("details.v23-advanced");
  await expect(advanced).toHaveCount(1);
  await expect(advanced).not.toHaveAttribute("open", "");
  await expect(advanced.locator(":scope > summary")).toContainText("ADVANCED ANALYSIS");
  tops.push((await advanced.boundingBox())!.y);
  expect([...tops].sort((a, b) => a - b)).toEqual(tops);
  // V2.3.3.5: the h1 / team header sits above the DATA STATUS & REFRESH toolbar.
  await expect(page.getByRole("heading", { level: 1, name: "WEEKLY POINTS MAXIMIZER" })).toBeVisible();
  await expect(page.locator("header.v2335-topbar")).toContainText("Synthetic Box Score Team");
  await expect(page.getByTestId("dev-preview-banner")).toContainText("SYNTHETIC DEV PREVIEW");
  // Legacy numbered sections and the old ADVANCED DETAILS label are gone; nothing technical is open by default.
  await expect(region(page, "1 · BEST ADD/DROP OPPORTUNITIES")).toHaveCount(0);
  await expect(page.getByText("ADVANCED DETAILS", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("heading", { level: 3, name: "Data quality", exact: true })).toHaveCount(0);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
});

test("V2.3 [owner UX-01/UX-02/UX-27] (was UX-02): the default window is NEXT 7 DAYS and the reads follow it (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await v23Open(page);
  const horizon = windowGroup(page);
  await expect(horizon.getByRole("radio", { name: "NEXT 7 DAYS" })).toBeChecked();
  await expect(v23Region(page, "MY FANTASY DASHBOARD").locator(".matchup-horizon")).toContainText("ROLLING 7-DAY STRATEGY");
  await expect.poll(() => recorder.scenarioBatches.length).toBe(1);
  expect(recorder.transactionModes).toEqual(["next_7_days"]);
  expect(recorder.boardModes).toEqual(["next_7_days"]);
  expect(recorder.scenarioBatches[0].endsWith(":next_7_days")).toBe(true);
  // The rolling window is never called the Yahoo matchup week.
  await expect(v23Region(page, "MY FANTASY DASHBOARD")).toContainText("Yahoo matchup-week bounds are not verified");
  await horizon.getByRole("radio", { name: "REST OF WEEK" }).check();
  await expect.poll(() => recorder.transactionModes).toEqual(["next_7_days", "this_week"]);
});

test("V2.3 [owner UX-03/UX-08] (was UX-03/UX-04/UX-06/UX-27): compact summary cards with honest values (synthetic)", async ({ page }) => {
  await mock(page);
  await v23Open(page);
  const dashboard = v23Region(page, "MY FANTASY DASHBOARD");
  // V2.3.3.5: LINEUP OPPORTUNITIES / BENCH CONFLICTS moved to WEEKLY OPPORTUNITIES; confidence stays in section 1.
  // V2.3.3.5 Fix Round 1 UX-4/UX-8: WEEKLY ACQUISITIONS moved into the BEST MOVES header (details collapsed, same text).
  const weekly = region(page, "WEEKLY OPPORTUNITIES");
  const card = (name: string) => (name === "LINEUP OPPORTUNITIES" || name === "BENCH CONFLICTS" ? weekly
    : name === "WEEKLY ACQUISITIONS" ? v23Region(page, "BEST MOVES") : dashboard).getByRole("group", { name });
  await expect(card("LINEUP OPPORTUNITIES")).toContainText("35 usable start(s) known");
  await expect(card("LINEUP OPPORTUNITIES")).toContainText("partial evidence");
  // Fix Round 1 m6: the card counts unique players (the player-day total is in the detail).
  await expect(card("BENCH CONFLICTS")).toContainText("1 player(s) known (partial evidence)");
  await expect(card("BENCH CONFLICTS")).toContainText("Synthetic Finished Big");
  await expect(card("WEEKLY ACQUISITIONS")).toContainText("1 of 4 used · 3 remaining");
  await expect(card("WEEKLY ACQUISITIONS")).toContainText("Yahoo week 9");
  await expect(card("WEEKLY ACQUISITIONS")).toContainText("Synthetic league teams resource");
  await expect(card("WEEKLY ACQUISITIONS")).toContainText("Dec 26, 2026, 7:16 AM PT");
  await expect(card("DATA CONFIDENCE")).toContainText("Partial");
  await expect(dashboard).not.toContainText(UNAVAILABLE_TEXT);
});

test("V2.3 [owner UX-08] (was UX-04/UX-27): unverified acquisitions are 'Not verified', never zero (synthetic)", async ({ page }) => {
  await mock(page, { transactionsFor: (mode) => ({ status: 200, body: transactions(mode, { acquisition_context: acquisition({ state: "missing",
    weekly_adds_used: null, weekly_adds_remaining: null, yahoo_week: null }) }) }) });
  await v23Open(page);
  const acq = v23Region(page, "BEST MOVES").getByRole("group", { name: "WEEKLY ACQUISITIONS" });  // Fix Round 1 UX-4/UX-8: moved
  await expect(acq).toContainText("Not verified");
  await expect(acq).toContainText("Yahoo week not reported");
  await expect(acq).not.toContainText(/\b0 remaining|0 used/);
});

test("V2.3 [owner UX-02/UX-19] (was UX-05): an INCOMPLETE single-date lineup shows the exact unavailable text and VIEW MISSING INFORMATION (synthetic)", async ({ page }) => {
  await mock(page, { lineupFor: (date) => ({ status: 200, body: lineup(date, { optimization_status: "INCOMPLETE",
    blockers: ["Synthetic blocker: unresolved identity mapping."] }) }) });
  await v23Open(page, "?window=today");
  const dashboard = v23Region(page, "MY FANTASY DASHBOARD");
  await expect(windowGroup(page).getByRole("radio", { name: "TODAY" })).toBeChecked();
  await expect(dashboard.getByText(UNAVAILABLE_TEXT, { exact: true })).toBeVisible();
  const toggle = dashboard.getByRole("button", { name: "VIEW MISSING INFORMATION" });
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(dashboard).toContainText("lineup INCOMPLETE");
  await expect(dashboard).toContainText("Synthetic blocker: unresolved identity mapping.");
  // V2.3.3.5: LINEUP OPPORTUNITIES / BENCH CONFLICTS moved to WEEKLY OPPORTUNITIES (same assertions).
  const weekly = region(page, "WEEKLY OPPORTUNITIES");
  await expect(weekly.getByRole("group", { name: "LINEUP OPPORTUNITIES" })).toContainText("Unavailable");
  await expect(dashboard.getByRole("group", { name: "DATA CONFIDENCE" })).toContainText("Unavailable");
  await expect(weekly.getByRole("group", { name: "BENCH CONFLICTS" })).toContainText("Unavailable");
  await expect(weekly.getByRole("group", { name: "BENCH CONFLICTS" })).not.toContainText("0 known");
  // No start/bench answer is fabricated in the roster table.
  const table = v23Region(page, "MY ROSTER").getByRole("table", { name: /My roster and lineup/ });
  await expect(table.getByRole("row", { name: /Synthetic Guard/ }).first()).toContainText("VERIFY");  // V2.3.3.5 TODAY column
  await expect(table).not.toContainText("START PG");
  await expect(table).not.toContainText("START · PG");
});

// V2.3.3.5: the Show-5 toggle became an always-visible compact ALTERNATIVES list (backend moves 4-5), and VIEW ALL
// OPPORTUNITIES moved from BEST MOVES into ADVANCED ANALYSIS → All opportunities.
test("V2.3 [owner UX-04/UX-05/UX-06/UX-27] (was UX-07/UX-08): 3 compact cards + alternatives, VIEW ALL OPPORTUNITIES holds the full list (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await v23Open(page);
  await expect(v23Cards(page)).toHaveCount(3);
  await expect(v23Cards(page).nth(0)).toContainText("Synthetic Sharpshooter");
  await expect(v23Cards(page).nth(2)).toContainText("Synthetic Stream Wing");
  const alternatives = v23Region(page, "BEST MOVES").locator("article.v2335-alt-card");
  await expect(alternatives).toHaveCount(2);
  await expect(alternatives.nth(1)).toContainText("Synthetic Sixth Option");
  await openAdvanced(page);
  const section = region(page, "All opportunities");
  // The full opportunity table is behind one disclosure, collapsed by default.
  const all = section.locator("details.v23-all-opportunities");
  await expect(all).not.toHaveAttribute("open", "");
  await expect(section.getByRole("table", { name: /^Best add\/drop opportunities/ })).toBeHidden();
  await all.locator("summary").click();
  await expect(section.getByRole("table", { name: /^Best add\/drop opportunities/ })).toBeVisible();
  await expect(section.locator('tbody tr[data-category="A"]')).toHaveCount(1);
  await expect(section.locator('tbody tr[data-category="U"]')).toHaveCount(4);
  // Expanding is presentation only: no extra read.
  expect(recorder.scenarioBatches).toHaveLength(1);
  expect(recorder.transactionModes).toEqual(["next_7_days"]);
  await expect(section.getByRole("button", { name: /add|drop|claim|execute|submit/i })).toHaveCount(0);
});

test("V2.3 [owner UX-07/UX-08/UX-30] (was UX-09/UX-10/UX-11/UX-13/UX-14): card status text, usable starts first, FP only when provided, why + next step (synthetic)", async ({ page }) => {
  await mock(page);
  await v23Open(page);
  const first = v23Cards(page).nth(0);
  await expect(first.locator(".v23-move-add")).toHaveText("ADD Synthetic Sharpshooter");
  await expect(first.locator(".v23-move-drop")).toHaveText("DROP Synthetic Resting Center");
  await expect(first.locator(".v23-status")).toHaveText("Supported");
  await expect(first.locator(".v23-status")).toHaveClass(/v23-status-supported/);
  await expect(first).toHaveAttribute("data-actionable", "true");
  await expect(first.locator(".v23-move-primary")).toContainText("+1 usable start(s) (10 → 11)");
  await expect(first.locator(".v23-move-secondary")).toContainText("ESTIMATED +12.5 YAHOO FP OVER NEXT 7 DAYS");
  await expect(first.locator(".v23-move-secondary")).toContainText("HISTORICAL-RATE SCENARIO — NOT A VALIDATED PROJECTION");
  await expect(first.locator(".v23-move-why")).toContainText("WHY THIS MOVE");
  await expect(first.locator(".v23-move-why")).toContainText("Synthetic production lead for Synthetic Sharpshooter");
  await expect(first.locator(".v23-move-next")).toContainText("NEXT STEP");
  const second = v23Cards(page).nth(1);
  // V2.3.3.4 (V2334-D1): an INCOMPLETE scenario is not a conflict, but it is no longer Category A either. The pair is
  // Category U: model supported, lineup impact unverified, never "Supported" and never actionable.
  await expect(second.locator(".v23-status")).toHaveText("Model Supported — Lineup Impact Unverified");
  await expect(second).toHaveAttribute("data-actionable", "false");
  await expect(second.locator(".v23-move-primary")).toContainText("KNOWN DATES ONLY");
  await expect(second.locator(".v23-move-secondary")).toContainText("WEEKLY FP IMPACT NOT ESTIMABLE");
  await expect(second.locator(".v23-move-secondary")).not.toContainText(/\b0(\.0)? Yahoo FP/);
  // Technical evidence is collapsed; the exact backend classification is inside.
  const details = first.locator("details.v23-move-details");
  await expect(details).not.toHaveAttribute("open", "");
  await expect(first.getByText("Backend decision:", { exact: false })).toBeHidden();
  await details.locator("summary").click();
  await expect(details).toContainText("Backend classification: ACTIONABLE — ADD");
  await expect(details).toContainText("Backend decision: ADD");
  await expect(details).toContainText("HISTORICAL-RATE SCENARIO ESTIMATE");
});

test("V2.3 [owner UX-09/UX-10/UX-18/UX-24] (was UX-12/UX-15): Yahoo check required — one shared notice with VIEW IL DETAILS, short card badge, never actionable (synthetic)", async ({ page }) => {
  const recorder = await mock(page, holdoverOptions());
  await v23Open(page);
  const section = v23Region(page, "BEST MOVES");
  const banner = page.getByTestId("transaction-eligibility-banner");
  await expect(banner).toHaveCount(1);
  await expect(banner).toContainText("Synthetic IL Star");
  await expect(v23Cards(page)).toHaveCount(3);
  for (const index of [0, 1, 2]) {
    const card = v23Cards(page).nth(index);
    await expect(card.locator(".v23-status")).toHaveText("Yahoo Check Required");
    await expect(card.locator(".v23-status")).toHaveClass(/v23-status-yahoo/);
    await expect(card.locator(".v23-move-badge")).toHaveText("IL / Yahoo check");
    await expect(card).toHaveAttribute("data-actionable", "false");
    // The full IL reason is not repeated visibly in every card.
    await expect(card.getByText(HOLDOVER_REASON).filter({ visible: true })).toHaveCount(0);
  }
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(0);
  await section.getByRole("button", { name: "VIEW IL DETAILS" }).click();
  await openAdvanced(page);  // V2.3.3.5: INJURED LIST STRATEGY moved into ADVANCED ANALYSIS
  const il = v23Region(page, "INJURED LIST STRATEGY");
  await expect(il.locator("details.v23-manage-il")).toHaveAttribute("open", "");
  await expect(il.getByRole("heading", { name: "INJURED LIST STRATEGY" })).toBeFocused();
  // Every independent blocker stays in the card's expanded details.
  const details = v23Cards(page).nth(0).locator("details.v23-move-details");
  await details.locator("summary").click();
  await expect(details).toContainText("HYPOTHETICAL - YAHOO CHECK REQUIRED");
  await expect(details).toContainText("NOT ACTIONABLE");
  expect(recorder.activations).toEqual([]);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
});

test("V2.3 [owner UX-11/UX-20/UX-21] (was UX-16/UX-17/UX-18/UX-19): one primary roster table with the owner columns, Pacific game time, saved vs conditional slot (synthetic)", async ({ page }) => {
  await mock(page, { lineupFor: (date) => {
    const body = lineup(date) as Row & { recommended_starters: Row[] };
    body.recommended_starters = body.recommended_starters.map((row) => row.player_id === "101"
      ? { ...row, games: [{ ...(row.games as Row[])[0], tip_off_utc: "2026-12-27T00:00:00Z" }] } : row);
    return { status: 200, body };
  } });
  await v23Open(page);
  const section = v23Region(page, "MY ROSTER");
  await expect(section.getByRole("table")).toHaveCount(1);
  const table = section.getByRole("table", { name: /My roster and lineup/ });
  const headers = await table.locator("thead th").allInnerTexts();
  // V2.3.3.5: decision-first columns; saved slot, FP/G, today's game and the conditional slot are in the row details.
  expect(headers.map((text) => text.replace(/[▲▼]/g, "").trim())).toEqual(["PLAYER", "POSITION", "TODAY", "NEXT GAME", "WEEKLY OPPORTUNITY", "STATUS", "PROTECTION"]);
  const guard = table.getByRole("row", { name: /Synthetic Guard/ }).first();
  await expect(guard.locator("td").nth(1)).toContainText("START · PG");
  const guardDetail = await rosterDetail(page, "Synthetic Guard");
  await expect(guardDetail).toContainText(/Saved Yahoo slot\s*BN/);
  await expect(guardDetail).toContainText("vs LAL · 4:00 PM PT");
  await expect(guardDetail).toContainText(/Current-season FP\/G \(historical, not a projection\)\s*31\.25/);
  await expect(guardDetail).toContainText("START PG");
  await expect(guardDetail).toContainText("conditional; saved BN");
  // Without tip_off_utc the ET source label is kept as a source label, never relabelled as PT.
  await expect(await rosterDetail(page, "Synthetic Wing")).toContainText("@ BOS · 4:30 pm ET (source label)");
  // Verified zero vs unknown stay distinct.
  await expect(await rosterDetail(page, "Synthetic Resting Center")).toContainText("No game (verified)");
  await expect(await rosterDetail(page, "Synthetic Unknown Forward")).toContainText("Schedule unknown");
  // No duplicate roster table anywhere on the page, even with ADVANCED ANALYSIS open.
  await page.locator("details.v23-advanced > summary").click();
  await expect(page.getByRole("table", { name: /My daily lineup/ })).toHaveCount(0);
  await expect(page.getByRole("table", { name: /^My roster/ })).toHaveCount(1);
});

test("V2.3 [owner UX-12/UX-13/UX-14/UX-15/UX-16] (was UX-20/UX-21): keyboard and click expansion, details from existing data, protection still works (synthetic)", async ({ page }) => {
  await mock(page);
  await v23Open(page);
  const section = v23Region(page, "MY ROSTER");
  const table = section.getByRole("table", { name: /My roster and lineup/ });
  const toggle = table.getByRole("button", { name: "Details for Synthetic Guard" });
  await toggle.focus();
  await page.keyboard.press("Enter");
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  const panel = table.locator("tr.roster-detail").first();
  for (const label of ["Saved Yahoo slot", "Recommended lineup (conditional)", "Eligible positions", "Selected date", "Next date", "Next verified game",
    "Current-season FP/G", "Games played", "Usable starts this window", "Potential replacements"]) {
    await expect(panel).toContainText(label);
  }
  await expect(panel).toContainText("Backend blended FP/G (basis of the historical-rate estimates):");
  await page.keyboard.press("Enter");
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  // Clicking the row (not a control) expands it too.
  await table.getByRole("row", { name: /Synthetic Wing/ }).first().locator("td").nth(0).click();
  await expect(table.getByRole("button", { name: "Details for Synthetic Wing" })).toHaveAttribute("aria-expanded", "true");
  // Sort + search.
  await table.getByRole("button", { name: /^PLAYER/ }).click();
  await expect(table.getByRole("columnheader", { name: /^PLAYER/ })).toHaveAttribute("aria-sort", "ascending");
  await section.getByLabel("Search players").fill("guard");
  await expect(table.locator("tbody > tr.roster-row")).toHaveCount(1);
  await section.getByLabel("Search players").fill("");
  // PROTECTED is never suggested as a drop (browser-local).
  await table.getByRole("combobox", { name: "Protection for Synthetic Resting Center" }).selectOption("PROTECTED");
  await expect(v23Cards(page).filter({ hasText: "DROP Synthetic Resting Center" })).toHaveCount(0);
  const stored = await page.evaluate((team) => window.localStorage.getItem(`fbgm.weeklyMaximizer.protection.v1:${team}`), TEAM);
  expect(JSON.parse(stored ?? "{}")).toEqual({ "103": "PROTECTED" });
  // ACTION: compare replacements opens the comparison tool in ADVANCED ANALYSIS with that player chosen
  // (V2.3.3.5: the button is in the row details).
  await (await rosterDetail(page, "Synthetic Guard")).getByRole("button", { name: "Compare replacements for Synthetic Guard" }).click();
  await expect(page.locator("details.v23-advanced")).toHaveAttribute("open", "");
  await expect(region(page, "COMPARE A PLAYER").getByLabel("Roster player to compare")).toHaveValue("101");
});

test("V2.3 [owner UX-26] (was UX-24/UX-26): no horizontal overflow at 1440x1000 (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await mock(page, holdoverOptions());
  await v23Open(page);
  await expect(v23Cards(page)).toHaveCount(3);
  const table = v23Region(page, "MY ROSTER").getByRole("table", { name: /My roster and lineup/ });
  await table.getByRole("button", { name: "Details for Synthetic Guard" }).click();
  const scroll = table.locator("xpath=..");
  const { scrollWidth, clientWidth } = await scroll.evaluate((node) => ({ scrollWidth: node.scrollWidth, clientWidth: node.clientWidth }));
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  const doc = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
  expect(doc.scroll).toBeLessThanOrEqual(doc.client);
});

test("V2.3 [owner UX-10/UX-17/UX-18] (was UX-22/UX-23): compact IL summary; MANAGE IL STRATEGY holds A/B/C read-only scenarios with no drop preselected (synthetic)", async ({ page }) => {
  const recorder = await mock(page, holdoverOptions());
  await v23Open(page);
  await openAdvanced(page);  // V2.3.3.5: INJURED LIST STRATEGY moved into ADVANCED ANALYSIS
  const il = v23Region(page, "INJURED LIST STRATEGY");
  const summary = il.locator(".v23-il-summary li").filter({ hasText: "Synthetic IL Star" });
  await expect(summary).toHaveCount(1);
  await expect(summary).toContainText("POSSIBLE IL HOLDOVER");
  await expect(summary).toContainText("Activation analysis");
  const manage = il.locator("details.v23-manage-il");
  await expect(manage).not.toHaveAttribute("open", "");
  await expect(il.getByLabel("Drop for activation")).toBeHidden();
  await manage.locator("summary").click();
  await expect(il).toContainText("SCENARIO A — KEEP IN IL");
  await expect(il).toContainText("SCENARIO B — ACTIVATE");
  await expect(il).toContainText("SCENARIO C — COMPARE ACTIVATION WITH A SELECTED DROP");
  await expect(il.getByLabel("Drop for activation")).toHaveValue("");
  expect(recorder.activations).toEqual([]);
  await expect(il.getByRole("button", { name: /add|drop|claim|execute|submit|activate/i })).toHaveCount(0);
});

test("V2.3 [owner UX-06/UX-27] (was UX-25): ADVANCED ANALYSIS is lazy and keeps every supported tool (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await v23Open(page);
  await expect.poll(() => recorder.scenarioBatches.length).toBe(1);
  const before = { tx: recorder.transactionModes.length, lineup: recorder.lineupDates.length, batches: recorder.scenarioBatches.length,
    replacements: recorder.replacementCalls.length, board: recorder.boardModes.length };
  // V2.3.3.5: the legacy technical sections stay unmounted until opened (IL / all opportunities / timestamps / model
  // performance are mounted hidden so their state survives; asserted by heading id below).
  for (const id of ["matchup-limitations", "matchup-overview", "wpm-compare", "wpm-opportunities", "matchup-quality"]) {
    await expect(page.locator(`details.v23-advanced section[aria-labelledby="${id}"]`)).toHaveCount(0);
  }
  await page.locator("details.v23-advanced > summary").click();
  for (const name of ["Limitations and sources", "COMPARE A PLAYER", "WEEKLY POINTS OPPORTUNITIES", "Post-move lineup", "Transaction eligibility",
    "Daily overview", "Today's games", "Decision support", "Matchup", "Upcoming schedule", "Data quality"]) {
    await expect(page.getByRole("heading", { level: 3, name, exact: true })).toBeVisible();
  }
  await page.locator("details.v23-advanced > summary").click();
  await page.locator("details.v23-advanced > summary").click();
  await page.waitForTimeout(300);
  // Opening / closing the details never re-reads anything.
  expect({ tx: recorder.transactionModes.length, lineup: recorder.lineupDates.length, batches: recorder.scenarioBatches.length,
    replacements: recorder.replacementCalls.length, board: recorder.boardModes.length }).toEqual(before);
});

test("V2.3 [owner UX-24 + V2.2.1 wording rules] (was UX-28): no banned wording and no execution controls on the default page (synthetic)", async ({ page }) => {
  await mock(page, holdoverOptions());
  await v23Open(page);
  await expect(v23Cards(page)).toHaveCount(3);
  const main = page.locator("main");
  await expect(main).not.toContainText(/risk-free|safe drop|no downside|probabilit|no long-term cost|guaranteed|\bprojected\b|\ballowed\b|\blegal\b|yahoo permits|safe until|will play/i);
  await expect(page.getByRole("button", { name: /add|drop|submit|save to yahoo|execute|activate/i })).toHaveCount(0);
});

test("V2.3 [owner UX-25] (was UX-30): axe — default dashboard and expanded states have no serious or critical violations (synthetic)", async ({ page }) => {
  await mock(page, holdoverOptions());
  await v23Open(page);
  await expect(v23Cards(page)).toHaveCount(3);
  await v23Cards(page).nth(0).locator("details.v23-move-details > summary").click();
  await v23Region(page, "MY ROSTER").getByRole("button", { name: "Details for Synthetic Guard" }).click();
  await openAdvanced(page);  // V2.3.3.5: INJURED LIST STRATEGY moved into ADVANCED ANALYSIS
  await v23Region(page, "INJURED LIST STRATEGY").locator("details.v23-manage-il > summary").click();
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((violation) => violation.impact === "serious" || violation.impact === "critical");
  expect(serious.map((violation) => `${violation.id}: ${violation.help}`), JSON.stringify(serious.map((v) => v.nodes.map((n) => [n.target, n.failureSummary])))).toEqual([]);
});

// ---- V2.3 Fix Round 1 (data-quality review M1/M2/m2/m6 and QA D-01..D-05). Synthetic fixtures only. ---------------

test("V2.3 FR1 M1: a STALE team game for an IL player is never called a verified game (synthetic)", async ({ page }) => {
  const staleIl = (date: string): Row => {
    const base = holdoverLineup(date) as Row & { recommended_bench: Row[] };
    return { ...base, recommended_bench: base.recommended_bench.map((row) => row.player_id === "120"
      ? { ...row, yahoo_status: "O", status_label: "O", schedule_state: "STALE", known_scheduled_games: null, scheduled_opportunity_games: null,
        games: [{ game_id: "0022600120", game_date: date, home_team: "SYN", away_team: "NYK", opponent: "NYK", home_away: "HOME",
          status_label: "7:00 pm ET", tip_off_utc: `${date}T23:00:00Z` }] } : row) };
  };
  await mock(page, { ...holdoverOptions(), lineupFor: (date) => ({ status: 200, body: staleIl(date) }) });
  await v23Open(page);
  await openAdvanced(page);  // V2.3.3.5: INJURED LIST STRATEGY moved into ADVANCED ANALYSIS
  const summary = v23Region(page, "INJURED LIST STRATEGY").locator(".v23-il-summary li").filter({ hasText: "Synthetic IL Star" });
  await expect(summary).toContainText("Next team game listed (status O; participation not established)");
  await expect(summary).toContainText("3:00 PM PT");
  await expect(summary).not.toContainText(/verified game/i);
  const table = v23Region(page, "MY ROSTER").getByRole("table", { name: /My roster and lineup/ });
  await table.getByRole("button", { name: "Details for Synthetic IL Star" }).click();
  const detail = table.locator("tr.roster-detail");
  await expect(detail).toContainText("Next team game listed (status O; participation not established)");
  await expect(detail).not.toContainText(/verified game/i);
});

test("V2.3 FR1b: a COMPLETE known game for a Yahoo O player is never called a verified game (synthetic)", async ({ page }) => {
  const outIl = (date: string): Row => {
    const base = holdoverLineup(date) as Row & { recommended_bench: Row[] };
    return { ...base, recommended_bench: base.recommended_bench.map((row) => row.player_id === "120"
      ? { ...row, yahoo_status: "O", status_label: "O", schedule_state: "COMPLETE", known_scheduled_games: 1, scheduled_opportunity_games: 1,
        games: [{ game_id: "0022600121", game_date: date, home_team: "SYN", away_team: "NYK", opponent: "NYK", home_away: "HOME",
          status_label: "7:00 pm ET", tip_off_utc: `${date}T23:00:00Z` }] } : row) };
  };
  await mock(page, { ...holdoverOptions(), lineupFor: (date) => ({ status: 200, body: outIl(date) }) });
  await v23Open(page);
  await openAdvanced(page);  // V2.3.3.5: INJURED LIST STRATEGY moved into ADVANCED ANALYSIS
  const summary = v23Region(page, "INJURED LIST STRATEGY").locator(".v23-il-summary li").filter({ hasText: "Synthetic IL Star" });
  await expect(summary).toContainText("Next team game listed (status O; participation not established)");
  await expect(summary).not.toContainText(/verified game/i);
  const table = v23Region(page, "MY ROSTER").getByRole("table", { name: /My roster and lineup/ });
  await table.getByRole("button", { name: "Details for Synthetic IL Star" }).click();
  const detail = table.locator("tr.roster-detail");
  await expect(detail).toContainText("(status O; participation not established)");
  await expect(detail).not.toContainText(/verified game/i);
  await v23Region(page, "INJURED LIST STRATEGY").locator("details.v23-manage-il > summary").click();
  await expect(v23Region(page, "INJURED LIST STRATEGY").locator("details.v23-manage-il")).not.toContainText(/Next verified game/);
});

test("V2.3 FR1 M2: STALE backend schedule coverage makes DATA CONFIDENCE Stale, never Complete/Partial (synthetic)", async ({ page }) => {
  await mock(page, { lineupFor: (date) => ({ status: 200, body: lineup(date, { optimization_status: "EXACT", schedule_coverage: "STALE" }) }) });
  await v23Open(page, "?window=today");
  const card = v23Region(page, "MY FANTASY DASHBOARD").getByRole("group", { name: "DATA CONFIDENCE" });
  await expect(card.locator(".v23-card-value")).toHaveText("Stale");
  await v23Region(page, "MY FANTASY DASHBOARD").getByRole("button", { name: "VIEW MISSING INFORMATION" }).click();
  await expect(page.locator("#v23-missing-list")).toContainText("schedule coverage STALE");
});

test("V2.3 FR1 m2/m6: cross-week caveat on the acquisition card; bench conflicts count unique players (synthetic)", async ({ page }) => {
  await mock(page);
  await v23Open(page);
  // V2.3.3.5: BENCH CONFLICTS moved to WEEKLY OPPORTUNITIES.
  // Fix Round 1 UX-4/UX-8: WEEKLY ACQUISITIONS moved into the BEST MOVES header.
  const card = (name: string) => region(page, name === "BENCH CONFLICTS" ? "WEEKLY OPPORTUNITIES" : "BEST MOVES THIS WEEK").getByRole("group", { name });
  await expect(card("WEEKLY ACQUISITIONS")).toContainText("May cross into the next Yahoo week — counts are for Yahoo week 9 only.");
  await expect(card("BENCH CONFLICTS")).toContainText("1 player(s) known (partial evidence)");
  await expect(card("BENCH CONFLICTS")).toContainText("(1 player-day(s))");
});

test("V2.3 FR1 D-01: axe during the loading state has no serious or critical violations (synthetic)", async ({ page }) => {
  await mock(page, { transactionsDelayMs: () => 8000 });
  await v23Open(page);
  const live = page.locator(".matchup-live");
  await expect(live).toContainText("Loading best moves");
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((violation) => violation.impact === "serious" || violation.impact === "critical");
  expect(serious.map((violation) => `${violation.id}: ${violation.help}`), JSON.stringify(serious.map((v) => v.nodes.map((n) => [n.target, n.failureSummary])))).toEqual([]);
  await expect(live).toContainText("Loading best moves");
});

test("V2.3 FR1 D-02: an unavailable lineup is said once for the table, not in every row (synthetic)", async ({ page }) => {
  await mock(page, { lineupFor: (date) => ({ status: 200, body: lineup(date, { optimization_status: "INCOMPLETE" }) }) });
  await v23Open(page, "?window=today");
  const section = v23Region(page, "MY ROSTER");
  await expect(section.locator(".notice")).toContainText("LINEUP RECOMMENDATION UNAVAILABLE");
  // Fix Round 1 UX-7c: one short sentence (the LINEUP/ACTION columns became TODAY in V2.3.3.5).
  await expect(section.locator(".notice")).toContainText("TODAY gives no start/bench advice");
  const rowsText = await section.getByRole("table", { name: /My roster and lineup/ }).locator("tbody tr.roster-row").allInnerTexts();
  expect(rowsText.length).toBeGreaterThan(2);
  for (const text of rowsText) expect(text).not.toContain("LINEUP RECOMMENDATION UNAVAILABLE");
});

test("V2.3 FR1 D-03: the protection-hidden notice appears once even with VIEW ALL OPPORTUNITIES open (synthetic)", async ({ page }) => {
  await mock(page);
  await v23Open(page);
  await v23Region(page, "MY ROSTER").getByRole("table", { name: /My roster and lineup/ })
    .getByRole("combobox", { name: "Protection for Synthetic Resting Center" }).selectOption("PROTECTED");
  // V2.3.3.5: VIEW ALL OPPORTUNITIES moved into ADVANCED ANALYSIS; the notice must still appear once page-wide.
  await openAdvanced(page);
  await page.locator("details.v23-all-opportunities > summary").click();
  await expect(page.locator("details.v23-all-opportunities")).toHaveAttribute("open", "");
  await expect(page.getByText(/move\(s\) hidden because the drop is PROTECTED/)).toHaveCount(1);
});

test("V2.3 FR1 D-04: the first BEST MOVES card title and status are inside the 1440x1000 first viewport (synthetic)", async ({ page }) => {
  await mock(page);
  await v23Open(page);
  const first = v23Cards(page).first();
  await expect(first.locator(".v23-status")).toBeVisible();
  expect(page.viewportSize()).toEqual({ width: 1440, height: 1000 });
  // V2.3.3.5: measured once the async reads settle (loading lines above the cards collapse); the settled layout must fit.
  await expect.poll(async () => {
    const status = (await first.locator(".v23-status").boundingBox())!;
    const title = (await first.locator(".v23-move-names").boundingBox())!;
    return Math.max(status.y + status.height, title.y + Math.min(title.height, 24));
  }, { timeout: 10_000 }).toBeLessThan(1000);
});

test("V2.3 FR1 D-05: Compare replacements moves keyboard focus to the COMPARE A PLAYER heading (synthetic)", async ({ page }) => {
  await mock(page);
  await v23Open(page);
  // V2.3.3.5: the button is in the row details.
  await (await rosterDetail(page, "Synthetic Resting Center")).getByRole("button", { name: "Compare replacements for Synthetic Resting Center" }).click();
  await expect(page.getByRole("heading", { level: 3, name: "COMPARE A PLAYER" })).toBeFocused();
});

// ---- V2.3 Fix Round 2 (guardian review 09: MINOR-1, MINOR-2, NIT aria-controls). Synthetic fixtures only. ----------

test("V2.3 FR2 MINOR-1: a failed scenario batch with VIEW ALL open shows exactly one RETRY LINEUP SCENARIO (synthetic)", async ({ page }) => {
  await mock(page, { scenarioBatchStatus: 503 });
  await v23Open(page);
  // V2.3.3.5: VIEW ALL OPPORTUNITIES moved into ADVANCED ANALYSIS; still exactly one retry/notice page-wide.
  await openAdvanced(page);
  await page.locator("details.v23-all-opportunities > summary").click();
  await expect(page.locator("details.v23-all-opportunities")).toHaveAttribute("open", "");
  await expect(page.getByRole("button", { name: "RETRY LINEUP SCENARIO" })).toHaveCount(1);
  await expect(page.getByText("The lineup scenario could not be read for one or more pairs")).toHaveCount(1);
});

test("V2.3 FR2 MINOR-1: the pending scenario check notice is shown once with VIEW ALL open (synthetic)", async ({ page }) => {
  await mock(page, { scenarioDelayMs: 6000 });
  await v23Open(page);
  await expect(v23Cards(page).first()).toBeVisible();
  // V2.3.3.5: VIEW ALL OPPORTUNITIES moved into ADVANCED ANALYSIS; the pending notice is still shown once page-wide.
  await openAdvanced(page);
  await page.locator("details.v23-all-opportunities > summary").click();
  await expect(page.getByText("Checking the lineup scenario for the listed pairs").first()).toBeVisible();
  await expect(page.getByText("Checking the lineup scenario for the listed pairs")).toHaveCount(1);
});

test("V2.3 FR2 MINOR-2: NEXT 7 DAYS DATA CONFIDENCE uses the plan's schedule completeness, not the daily read (synthetic)", async ({ page }) => {
  const body = plan() as Row & { days: Row[] };
  const partialPlan = { ...body, schedule_completeness: { ...completeness, state: "PARTIAL", reasons: ["Synthetic partial season schedule"] },
    days: body.days.map((day) => ({ ...day, schedule_coverage: "COMPLETE", players_with_unknown_schedule: 0 })) };
  await mock(page, { planFor: () => ({ status: 200, body: partialPlan }) });
  await v23Open(page, "?window=next_7_days");
  const dashboard = v23Region(page, "MY FANTASY DASHBOARD");
  const card = dashboard.getByRole("group", { name: "DATA CONFIDENCE" });
  await expect(card.locator(".v23-card-value")).not.toHaveText("Complete");
  await dashboard.getByRole("button", { name: "VIEW MISSING INFORMATION" }).click();
  await expect(page.locator("#v23-missing-list")).toContainText("Schedule completeness PARTIAL.");
});

test("V2.3 FR2 NIT: VIEW MISSING INFORMATION aria-controls points only at a rendered list (synthetic)", async ({ page }) => {
  await mock(page, { scenarioBatchStatus: 503 });
  await v23Open(page, "?window=today");
  const button = v23Region(page, "MY FANTASY DASHBOARD").getByRole("button", { name: "VIEW MISSING INFORMATION" });
  await expect(button).toHaveAttribute("aria-expanded", "false");
  await expect(button).not.toHaveAttribute("aria-controls", /.+/);
  await button.click();
  await expect(button).toHaveAttribute("aria-controls", "v23-missing-list");
  await expect(page.locator("#v23-missing-list")).toHaveCount(1);
});

// ---------------------------------------------------------------------------------------------------------------
// V2.3.1 Roster Visibility and Lineup Reliability (SYNTHETIC fixtures; the IL fixture uses observed player names as
// synthetic inputs only — no provider data, no player-specific rule in the source).
// ---------------------------------------------------------------------------------------------------------------
const STALE_409 = { detail: { code: "SLOT_SETTINGS_STALE", message: "The saved Yahoo starting-slot settings are older than the 24-hour freshness policy.",
  field: "league_settings.imported_at", settings_state: "stale", settings_imported_at: "2026-12-24T03:34:55Z", roster_state: "stale",
  roster_as_of: "2026-12-24T03:35:14Z", freshness_policy: "24 hours" } };
const slot409 = () => ({ status: 409, body: STALE_409 });
const failAnalysis = (extra: Options = {}): Options => ({ lineupFor: slot409, planFor: slot409, ...extra });
const rosterSection = (page: Page) => v23Region(page, "MY ROSTER");
const rosterTable = (page: Page) => rosterSection(page).locator("table.v23-roster-table");

test("V2.3.1 R231-01/09: lineup + plan 409 → the saved roster still renders with ONE specific SAVED ROSTER AVAILABLE notice (synthetic)", async ({ page }) => {
  const recorder = await mock(page, failAnalysis());
  await v23Open(page);
  const section = rosterSection(page);
  await expect(rosterTable(page)).toHaveCount(1);
  await expect(rosterTable(page).locator("tbody tr.roster-row")).toHaveCount(5);
  await expect(rosterTable(page)).toContainText("Synthetic Resting Center");
  // V2.3.3.5: TODAY says VERIFY (lineup unavailable), never a start/bench answer.
  await expect(rosterTable(page).locator("tbody tr.roster-row").first()).toContainText("VERIFY");
  await expect(rosterTable(page).locator("tbody tr.roster-row").first()).toContainText("Today's lineup is not available");
  await expect(rosterTable(page).locator("tbody tr.roster-row td.v2335-today").filter({ hasText: /START|BENCH/ })).toHaveCount(0);
  await expect(section.getByText("SAVED ROSTER AVAILABLE")).toHaveCount(1);
  await expect(section).toContainText("Your saved Yahoo roster is displayed below. Lineup recommendations are unavailable because the saved Yahoo starting-slot settings are older than the 24-hour freshness policy");
  await expect(section).toContainText("Daily lineup could not be loaded.");
  await expect(page.locator("main")).not.toContainText("the roster table cannot be built");
  await expect(page.locator("main")).not.toContainText("saved data is changing");
  // FP/G is never shown as zero for a saved-only row.
  await expect(rosterTable(page).locator("tbody tr.roster-row").first()).not.toContainText("0.00");
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
});

test("V2.3.1 R231-02/03/04/05: search, sort, protection and details work on the saved roster without a lineup (synthetic)", async ({ page }) => {
  await mock(page, failAnalysis());
  await v23Open(page);
  const table = rosterTable(page);
  await expect(table.locator("tbody tr.roster-row")).toHaveCount(5);
  await rosterSection(page).getByRole("searchbox").fill("wing");
  await expect(table.locator("tbody tr.roster-row")).toHaveCount(1);
  await expect(table.locator("tbody tr.roster-row")).toContainText("Synthetic Wing");
  await rosterSection(page).getByRole("searchbox").fill("");
  await table.getByRole("button", { name: /^PLAYER/ }).click();
  await expect(table.locator("tbody tr.roster-row").first()).toContainText("Synthetic Finished Big");
  await table.getByRole("combobox", { name: "Protection for Synthetic Wing" }).selectOption("PROTECTED");
  await expect(table.getByRole("combobox", { name: "Protection for Synthetic Wing" })).toHaveValue("PROTECTED");
  await table.getByRole("button", { name: "Details for Synthetic Wing" }).press("Enter");
  const detail = table.locator("tr.roster-detail");
  await expect(detail).toHaveCount(1);
  await expect(detail).toContainText("Saved Yahoo slot");
  await expect(detail).toContainText("SF");
  await expect(detail).toContainText("LINEUP UNAVAILABLE");
});

test("V2.3.1 R231-09/10: VIEW TECHNICAL DETAILS lists status, code, field and timestamps; RETRY LINEUP ANALYSIS re-reads only the failed reads (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { lineupFor: (_date, call) => (call === 1 ? slot409() : { status: 200, body: lineup(_date) }) });
  await v23Open(page, "?window=today");
  const section = rosterSection(page);
  await expect(section.getByText("SAVED ROSTER AVAILABLE")).toHaveCount(1);
  await section.locator("details.v231-technical > summary").click();
  const technical = section.locator("details.v231-technical");
  await expect(technical).toContainText("HTTP status: 409");
  await expect(technical).toContainText("Error code: SLOT_SETTINGS_STALE");
  await expect(technical).toContainText("Request ID: not reported");
  await expect(technical).toContainText("Field: league_settings.imported_at");
  await expect(technical).toContainText("Settings imported at:");
  const planBefore = recorder.planCalls;
  const rostersBefore = recorder.rosterCalls;
  await section.getByRole("button", { name: "RETRY LINEUP ANALYSIS" }).click();
  await expect(section.getByText("SAVED ROSTER AVAILABLE")).toHaveCount(0);
  await expect(rosterTable(page).locator("tbody tr.roster-row").first()).not.toContainText("LINEUP UNAVAILABLE");
  expect(recorder.planCalls).toBe(planBefore);
  expect(recorder.rosterCalls).toBe(rostersBefore);
});

test("V2.3.1 roster READ FAILED is targeted: RETRY SAVED ROSTER re-reads only the roster (synthetic)", async ({ page }) => {
  const recorder = await mock(page, failAnalysis({ rostersFor: (call) => (call === 1 ? { status: 503, body: { detail: "Synthetic busy" } } : { status: 200, body: rosters }) }));
  await v23Open(page);
  const section = rosterSection(page);
  await expect(section).toContainText("SAVED ROSTER READ FAILED");
  const plan = recorder.planCalls;
  await section.getByRole("button", { name: "RETRY SAVED ROSTER" }).click();
  await expect(rosterTable(page).locator("tbody tr.roster-row")).toHaveCount(5);
  await expect(section).not.toContainText("SAVED ROSTER READ FAILED");
  expect(recorder.planCalls).toBe(plan);
});

test("V2.3.1 R231-06: a team with no saved roster import is ROSTER NOT IMPORTED, never an empty roster (synthetic)", async ({ page }) => {
  await mock(page, failAnalysis({ rostersFor: () => ({ status: 200, body: [rosters[1]] }) }));
  await v23Open(page);
  const section = rosterSection(page);
  await expect(section).toContainText("ROSTER NOT IMPORTED");
  await expect(section).toContainText("This is not an empty roster");
  await expect(rosterTable(page)).toHaveCount(0);
});

test("V2.3.1 R231-07: an imported roster with no players is EMPTY SAVED ROSTER (synthetic)", async ({ page }) => {
  await mock(page, failAnalysis({ rostersFor: () => ({ status: 200, body: [{ ...rosters[0], players: [] }] }) }));
  await v23Open(page);
  await expect(rosterSection(page)).toContainText("EMPTY SAVED ROSTER");
  await expect(rosterSection(page)).not.toContainText("ROSTER NOT IMPORTED");
});

test("V2.3.1 R231-08: a stale saved roster is a dated snapshot, never live (synthetic)", async ({ page }) => {
  await mock(page, failAnalysis({ rostersFor: () => ({ status: 200, body: [{ ...rosters[0], roster_data_status: "stale" }] }) }));
  await v23Open(page);
  const section = rosterSection(page);
  await expect(section).toContainText("STALE SAVED ROSTER");
  await expect(section).toContainText("Dec 26, 2026");
  await expect(section).toContainText("not live Yahoo data");
  await expect(rosterTable(page).locator("tbody tr.roster-row")).toHaveCount(5);
});

test("V2.3.1 R231-12: waiver reads failing never hide the saved roster (synthetic)", async ({ page }) => {
  await mock(page, failAnalysis({ transactionsFor: () => ({ status: 503, body: { detail: "Synthetic busy" } }),
    boardFor: () => ({ status: 503, body: { detail: "Synthetic busy" } }) }));
  await v23Open(page);
  await expect(rosterTable(page).locator("tbody tr.roster-row")).toHaveCount(5);
  await expect(v23Region(page, "BEST MOVES")).toContainText("Best moves could not be loaded.");
});

// SYNTHETIC IL fixture with the observed shape: three injury-slot occupants, one possible holdover.
const IL_PLAYERS = [
  { id: 301, yahoo_player_id: "y301", player_name: "Dillon Brooks", team: "SYN", position: "SF,PF", status: "O", roster_position: "IL" },
  { id: 302, yahoo_player_id: "y302", player_name: "Luka Dončić", team: "SYN", position: "PG,SG", status: "D", roster_position: "IL" },
  { id: 303, yahoo_player_id: "y303", player_name: "P.J. Washington", team: "SYN", position: "PF,C", status: "O", roster_position: "IL" },
];
const ilRosters = [{ ...rosters[0], players: [...rosters[0].players, ...IL_PLAYERS] }];
const ilEligibility: Row = { ...holdoverEligibility,
  il_holdovers: [{ player_id: 302, player_name: "Luka Dončić", roster_slot: "IL", yahoo_status: "D", eligible_positions: ["PG", "SG"], il_state: "POSSIBLE_IL_HOLDOVER" }] };
const ilAssignment = (id: number, name: string, status: string, state: string, injury: string[]) => ({ player_id: id, player_name: name, roster_slot: "IL",
  slot_kind: "injury", eligible_positions_known: true, eligible_injury_slots: injury, positions: "SF", yahoo_status: status, status_label: status, il_state: state });
const ilCapacity: Row = { ...availableCapacity, transaction_eligibility: ilEligibility, requires_drop: true, open_roster_spots: 0,
  assignments: [ilAssignment(301, "Dillon Brooks", "O", "CURRENTLY_IL_ELIGIBLE", ["IL"]), ilAssignment(302, "Luka Dončić", "D", "POSSIBLE_IL_HOLDOVER", []),
    ilAssignment(303, "P.J. Washington", "O", "CURRENTLY_IL_ELIGIBLE", ["IL"])] };

test("V2.3.1 R231-13/14: every IL player stays visible from the saved roster when the lineup fails; holdover identified; nothing auto-activated (SYNTHETIC)", async ({ page }) => {
  const recorder = await mock(page, failAnalysis({ rostersFor: () => ({ status: 200, body: ilRosters }),
    transactionsFor: (mode) => ({ status: 200, body: transactions(mode, { roster_capacity: ilCapacity, transaction_eligibility: ilEligibility,
      top_supported_transactions: (transactions(mode) as Row & { top_supported_transactions: Row[] }).top_supported_transactions.map(gate) }) }),
    boardFor: (mode) => ({ status: 200, body: board(mode, { roster_capacity: ilCapacity }) }) }));
  await v23Open(page);
  await openAdvanced(page);  // V2.3.3.5: INJURED LIST STRATEGY moved into ADVANCED ANALYSIS
  const il = v23Region(page, "INJURED LIST STRATEGY");
  for (const name of ["Dillon Brooks", "Luka Dončić", "P.J. Washington"]) await expect(il.locator(".v23-il-summary")).toContainText(name);
  await expect(il.locator(".v23-il-summary li", { hasText: "Luka Dončić" })).toContainText("POSSIBLE IL HOLDOVER");
  await expect(il.locator(".v23-il-summary li", { hasText: "Dillon Brooks" })).toContainText("CURRENTLY IL ELIGIBLE");
  await expect(rosterTable(page).locator("tbody tr.roster-row")).toHaveCount(8);
  await il.locator("details.v23-manage-il > summary").click();
  await expect(il.getByRole("combobox", { name: "Drop for activation" })).toHaveValue("");
  expect(recorder.activations).toEqual([]);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
});

test("V2.3.1 R231-13: with no roster capacity loaded, saved-roster IL players are still listed as not classified (SYNTHETIC)", async ({ page }) => {
  await mock(page, failAnalysis({ rostersFor: () => ({ status: 200, body: ilRosters }),
    transactionsFor: () => ({ status: 503, body: { detail: "Synthetic busy" } }), boardFor: () => ({ status: 503, body: { detail: "Synthetic busy" } }) }));
  await v23Open(page);
  await openAdvanced(page);  // V2.3.3.5: INJURED LIST STRATEGY moved into ADVANCED ANALYSIS
  const il = v23Region(page, "INJURED LIST STRATEGY");
  await expect(il.locator(".v23-il-summary li")).toHaveCount(3);
  await expect(il.locator(".v23-il-summary li").first()).toContainText("IL classification not loaded");
  await expect(il).not.toContainText("No injury-slot occupant");
});

test("V2.3.1 R231-17: zero evaluated pairs → 'Potential moves cannot be evaluated from the saved evidence.' with the missing evidence (synthetic)", async ({ page }) => {
  await mock(page, failAnalysis({ transactionsFor: (mode) => ({ status: 200, body: transactions(mode, { decision: "INSUFFICIENT EVIDENCE",
    decision_reasons: ["Synthetic: roster capacity could not be determined."], top_supported_transactions: [], watch_transactions: [],
    evaluated_pair_count: 0, supported_pair_count: 0, watch_pair_count: 0,
    transaction_eligibility: { state: "BLOCKED", label: "BLOCKED", reasons: ["Synthetic: league settings evidence is stale."], il_holdovers: [], by_transaction_type: [] },
    data_quality: { settings: { state: "stale", source: "Synthetic Yahoo settings", as_of: "2026-12-24T03:34:55Z" } } }) }),
  boardFor: (mode) => ({ status: 200, body: board(mode, { candidates: [] }) }) }));
  await v23Open(page);
  const best = v23Region(page, "BEST MOVES");
  await expect(best.getByText("Potential moves cannot be evaluated from the saved evidence.")).toHaveCount(1);
  await expect(best).toContainText("Synthetic: league settings evidence is stale.");
  await expect(best).toContainText("Synthetic Yahoo settings: stale");
  await expect(v23Cards(page)).toHaveCount(0);
});

test("V2.3.1 live finding: the 'cannot be evaluated' evidence spans the no-move notice instead of a squeezed third column (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await mock(page, failAnalysis({ transactionsFor: (mode) => ({ status: 200, body: transactions(mode, { decision: "INSUFFICIENT EVIDENCE",
    decision_reasons: ["Synthetic: roster capacity could not be determined."], top_supported_transactions: [], watch_transactions: [],
    evaluated_pair_count: 0, supported_pair_count: 0, watch_pair_count: 0 }) }),
  boardFor: (mode) => ({ status: 200, body: board(mode, { candidates: [] }) }) }));
  await v23Open(page);
  const block = v23Region(page, "BEST MOVES").locator(".v231-cannot-evaluate").first();
  await expect(block).toBeVisible();
  const ratio = await block.evaluate((el) => el.getBoundingClientRect().width / (el.parentElement as HTMLElement).getBoundingClientRect().width);
  expect(ratio).toBeGreaterThan(0.9);
});

test("V2.3.1 R231-15/16: model-supported pairs under a Yahoo check are POTENTIAL MOVES — YAHOO CHECK REQUIRED with distinct labels (synthetic)", async ({ page }) => {
  await mock(page, holdoverOptions());
  await v23Open(page);
  const best = v23Region(page, "BEST MOVES");
  await expect(best.getByRole("heading", { name: "POTENTIAL MOVES — YAHOO CHECK REQUIRED" })).toBeVisible();
  const card = v23Cards(page).first();
  await expect(card).toHaveAttribute("data-actionable", "false");
  await expect(card.locator(".v231-move-model")).toContainText("MODEL SUPPORTED");
  await expect(card.locator(".v231-move-lineup")).toContainText(/LINEUP IMPACT (UN)?VERIFIED/); // V2.3.3.4 relabel
  await expect(card.locator(".v231-move-blocker")).toContainText("BLOCKER");
  await expect(card).toContainText("Yahoo Check Required");
});

test("V2.3.1 R231-18: stale acquisition counts show the saved timestamp and 'weekly adds unverified' (synthetic)", async ({ page }) => {
  await mock(page, { transactionsFor: (mode) => ({ status: 200, body: transactions(mode, { acquisition_context: acquisition({ as_of: "2026-12-24T03:34:55Z" }) }) }) });
  await v23Open(page);
  const card = v23Region(page, "BEST MOVES").getByRole("group", { name: "WEEKLY ACQUISITIONS" });  // Fix Round 1 UX-4/UX-8: moved
  await expect(card).toContainText("STALE");
  await expect(card).toContainText("Weekly adds unverified");
  await expect(card).toContainText("Dec 23, 2026");
});

test("V2.3.1 R231-11/19: failure state keeps one roster table, no horizontal overflow at 1440x1000 and one unavailable notice (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await mock(page, failAnalysis());
  await v23Open(page);
  await expect(rosterTable(page).locator("tbody tr.roster-row")).toHaveCount(5);
  await expect(page.locator("table.v23-roster-table")).toHaveCount(1);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
  await expect(page.getByText("SAVED ROSTER AVAILABLE")).toHaveCount(1);
  await expect(page.getByRole("button", { name: "RETRY LINEUP ANALYSIS" })).toHaveCount(1);
});

test("V2.3.1 live finding (D-02 rule): saved rows keep GAME and FP/G cells compact; the reason is stated once, the notice stacks (synthetic)", async ({ page }) => {
  await mock(page, failAnalysis());
  await v23Open(page);
  const rows = rosterTable(page).locator("tbody tr.roster-row");
  await expect(rows).toHaveCount(5);
  // V2.3.3.5: NEXT GAME is the 3rd <td>; WEEKLY OPPORTUNITY the 4th (the FP/G column moved into the row details).
  // No per-row repetition of the analysis-failure reason; missing evidence is "unknown", never zero.
  const games = await rows.evaluateAll((list) => list.map((r) => (r.querySelectorAll("td")[2] as HTMLElement).innerText.trim()));
  expect(games.every((t) => t === "Not available")).toBe(true);
  const weekly = await rows.evaluateAll((list) => list.map((r) => (r.querySelectorAll("td")[3] as HTMLElement).innerText.trim()));
  expect(weekly.every((t) => t === "unknown")).toBe(true);
  expect(weekly.some((t) => /^0(\.0+)?$|^0 usable/.test(t))).toBe(false);
  // The failure notice is one stacked block, not a split flex row.
  await expect(page.locator(".v231-analysis-failure")).toHaveCSS("display", "block");
});

// ---------------------------------------------------------------------------------------------------------------
// V2.3.1 Fix Round 1 (QA F1/F2/F6, data-quality MINOR-1/NIT-4) — SYNTHETIC fixtures.
// ---------------------------------------------------------------------------------------------------------------
/** Records every data-roster-state value the page ever renders (catches one-render flashes). */
async function recordRosterStates(page: Page) {
  await page.addInitScript(() => {
    const seen: string[] = [];
    (window as unknown as { __rosterStates: string[] }).__rosterStates = seen;
    const note = () => document.querySelectorAll("[data-roster-state]").forEach((el) => {
      const value = el.getAttribute("data-roster-state") ?? "";
      if (seen[seen.length - 1] !== value) seen.push(value);
    });
    new MutationObserver(note).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-roster-state"] });
  });
}
const rosterStates = (page: Page) => page.evaluate(() => (window as unknown as { __rosterStates: string[] }).__rosterStates);
const qualityRoster = (page: Page) => page.locator("section[aria-labelledby='matchup-quality'] dt", { hasText: "Roster data" }).locator("xpath=following-sibling::dd");

test("V2.3.1 FR1 F6: the page never renders ROSTER NOT IMPORTED before the saved-roster read completes (synthetic)", async ({ page }) => {
  await recordRosterStates(page);
  await mock(page, failAnalysis());
  await v23Open(page);
  await expect(rosterTable(page).locator("tbody tr.roster-row")).toHaveCount(5);
  await expect(rosterSection(page).locator("[data-roster-state='STALE']")).toHaveCount(1);
  const states = await rosterStates(page);
  expect(states).not.toContain("NOT_IMPORTED");
  expect(states[0]).toBe("LOADING");
});

test("V2.3.1 FR1 F2: before the backend freshness verdict the saved roster reads 'freshness being checked', never AVAILABLE (synthetic)", async ({ page }) => {
  await recordRosterStates(page);
  await mock(page, { transactionsDelayMs: () => 2500 });
  await v23Open(page);
  const state = rosterSection(page).locator("[data-roster-state]");
  await expect(state).toHaveAttribute("data-roster-state", "CHECKING");
  await expect(state).toContainText("SAVED ROSTER — freshness being checked");
  await page.getByText("ADVANCED ANALYSIS", { exact: true }).click();
  await expect(qualityRoster(page)).toContainText("being checked");
  await expect(state).toHaveAttribute("data-roster-state", "AVAILABLE", { timeout: 10_000 });
  const states = await rosterStates(page);
  expect(states.indexOf("AVAILABLE")).toBeGreaterThan(states.indexOf("CHECKING"));
  expect(states).not.toContain("NOT_IMPORTED");
});

test("V2.3.1 FR1 F2: a stale backend verdict is never preceded by AVAILABLE, and the data-quality panel agrees with MY ROSTER (synthetic)", async ({ page }) => {
  await recordRosterStates(page);
  await mock(page, { transactionsDelayMs: () => 1500, transactionsFor: (mode) => ({ status: 200, body: transactions(mode, {
    data_quality: { roster: { state: "stale", source: "Synthetic Yahoo rosters", as_of: "2026-12-24T03:35:14Z", detail: "Synthetic stale roster." } } }) }) });
  await v23Open(page);
  await expect(rosterSection(page).locator("[data-roster-state]")).toHaveAttribute("data-roster-state", "STALE", { timeout: 10_000 });
  expect(await rosterStates(page)).not.toContain("AVAILABLE");
  // MINOR-1: the /rosters import-order status ("available") is not shown as the roster freshness.
  await page.getByText("ADVANCED ANALYSIS", { exact: true }).click();
  await expect(qualityRoster(page)).toContainText(/stale/i);
  await expect(qualityRoster(page)).not.toContainText(/^available/i);
});

test("V2.3.1 FR1 F1: plan-only 409 with the daily lineup loaded names exactly the plan as unavailable (synthetic)", async ({ page }) => {
  await mock(page, { planFor: slot409 });
  await v23Open(page, "?window=today");
  const section = rosterSection(page);
  await expect(rosterTable(page).locator("tbody tr.roster-row").first()).not.toContainText("LINEUP UNAVAILABLE");
  const notice = section.locator(".v231-analysis-failure");
  await expect(notice).toHaveCount(1);
  await expect(notice).toContainText("Weekly plan unavailable; daily lineup shown.");
  await expect(notice).toContainText("WEEKLY PLAN UNAVAILABLE");
  await expect(notice).not.toContainText(/lineup recommendations are unavailable/i);
  await expect(notice).not.toContainText("LINEUP ANALYSIS UNAVAILABLE");
  await expect(notice).not.toContainText("Daily lineup could not be loaded");
});

test("V2.3.1 FR1 F1: lineup-only 409 with the plan loaded names exactly the daily lineup as unavailable (synthetic)", async ({ page }) => {
  await mock(page, { lineupFor: slot409 });
  await v23Open(page);
  const notice = rosterSection(page).locator(".v231-analysis-failure");
  await expect(notice).toHaveCount(1);
  await expect(notice).toContainText("Daily lineup could not be loaded. Weekly plan shown");
  await expect(notice).not.toContainText("could not be loaded either");
  await expect(notice).not.toContainText("could not be read either");
});

test("V2.3.1 FR1 NIT-4: under a lineup 409 the roster note never describes a LINEUP assignment (synthetic)", async ({ page }) => {
  await mock(page, failAnalysis());
  await v23Open(page);
  await expect(rosterTable(page).locator("tbody tr.roster-row")).toHaveCount(5);
  const note = rosterSection(page).locator(".v23-roster-note");
  await expect(note).not.toContainText("conditional assignment");
  await expect(note).toContainText("LINEUP UNAVAILABLE");
});

// ---------------------------------------------------------------------------------------------------------------
// V2.3.1 Fix Round 2 (Guardian 12 MINOR-1/2) — SYNTHETIC fixtures.
// ---------------------------------------------------------------------------------------------------------------
test("V2.3.1 FR2 MINOR-2: a plan 409 with ADVANCED open shows exactly one alert for the plan failure (synthetic)", async ({ page }) => {
  await mock(page, { planFor: slot409 });
  await v23Open(page);
  await page.getByText("ADVANCED ANALYSIS", { exact: true }).click();
  const upcoming = page.locator("section[aria-labelledby='matchup-upcoming']");
  await expect(upcoming).toContainText("see the lineup analysis notice in MY ROSTER");
  await expect(upcoming.getByRole("alert")).toHaveCount(0);
  await expect(upcoming.getByRole("button", { name: /retry/i })).toHaveCount(0);
  await expect(page.getByRole("alert").filter({ hasText: /plan/i })).toHaveCount(1);
  await expect(page.getByRole("button", { name: "RETRY LINEUP ANALYSIS" })).toHaveCount(1);
});

test("V2.3.1 FR2 MINOR-1: an uncoded 409 (league contract mismatch) is not described as a slot-settings problem (synthetic)", async ({ page }) => {
  const mismatch = () => ({ status: 409, body: { detail: "Persisted league contract mismatch: synthetic scoring_type differs" } });
  await mock(page, { lineupFor: mismatch, planFor: mismatch });
  await v23Open(page);
  const notice = rosterSection(page).locator(".v231-analysis-failure");
  await expect(notice).toHaveCount(1);
  await expect(notice).toContainText(/lineup analysis was blocked by the backend/i);
  await expect(notice).toContainText("Persisted league contract mismatch");
  await expect(notice).not.toContainText("starting-slot");
});

// ---------------------------------------------------------------------------------------------------------------
// V2.3.2 Phase O — compact MODEL PERFORMANCE section (SYNTHETIC fixtures; collapsed by default, fetched on open).
// ---------------------------------------------------------------------------------------------------------------
function modelPerformance(n: number): Row {
  const insufficient = (extra: Row = {}) => ({ label: "INSUFFICIENT EVIDENCE", value: null, ...extra });
  const backtest = (value: number, extra: Row = {}) => ({ label: "HISTORICAL BACKTEST", value, n, ...extra });
  const enough = n >= 300;
  const spans: Record<string, [string, boolean, string]> = { "LAST 7 DAYS": ["W7–W8", false, ""],
    "LAST 14 DAYS": ["W6–W8", false, ""], "LAST 30 DAYS": ["W4–W8", false, ""], "SEASON TO DATE": ["W1–W8", true, "W1–W3"] };
  const period = (name: string) => ({ period: name, start: "2026-12-21", end: "2026-12-27", window_span: spans[name][0],
    includes_tuning_windows: spans[name][1], tuning_window_span: spans[name][2], metrics: {
    predictions_evaluated: backtest(n, { kind: "count" }),
    game_level_mae: enough ? backtest(7.2125, { unit: "FP" }) : insufficient({ n }),
    recent_bias: enough ? backtest(0.1468, { unit: "FP" }) : insufficient({ n }),
    minutes_accuracy: insufficient({ note: "Synthetic: minutes not evaluated" }),
    matchup_adjustment_effect: enough ? backtest(-0.0446, { unit: "FP", status: "MATCHUP MODEL NOT VALIDATED", base_models: ["C"] })
      : insufficient({ n, status: "MATCHUP MODEL NOT VALIDATED", base_models: ["C"] }),
    lineup_decision_quality: insufficient({ status: "OUTCOME NOT VERIFIABLE" }),
    add_drop_outcome_quality: insufficient({ status: "OUTCOME NOT VERIFIABLE" }),
  } });
  return { status: "AVAILABLE", reason: "Synthetic summary", source: { file: "model-performance.json", sha256: "b".repeat(64) },
    summary: { schema_version: "v232-model-performance-2", sha256: "b".repeat(64), created_at: "2026-12-28T20:00:00+00:00",
      latest_evaluated_game_date: "2026-12-27", min_player_games: 300,
      as_of_label: "Historical backtest as of latest evaluated game 2026-12-27", evaluation_window_span: "W4–W8",
      active_model: { name: "A", version: "waiver-season-blend-phase8", description: "Synthetic Waiver Center season blend" },
      last_evaluation: { latest_game_date: "2026-12-27", data_as_of: "2026-12-28T11:54:43+00:00" },
      current_challenger: { challenger: null, verdict: "KEEP CHAMPION", matchup_model: "MATCHUP MODEL NOT VALIDATED" },
      promotion_status: "No automatic promotion; owner review required",
      drift: { status: "HEALTHY", window: 8, label: "HISTORICAL BACKTEST" },
      live_frozen_predictions: { label: "LIVE FROZEN PREDICTION", value: null, status: "NONE RECORDED" },
      periods: ["LAST 7 DAYS", "LAST 14 DAYS", "LAST 30 DAYS", "SEASON TO DATE"].map(period),
      counterfactual: { lineup: { label: "COUNTERFACTUAL — current roster held constant; not a historical decision outcome",
        challenger: "E", challenger_minus_a_realized_fp: -387.1 }, add_drop: null },
      data_completeness: [{ item: "Game-level FP", status: "READY", detail: "Synthetic" }],
      formulas: { game_level_mae: "mean |actual FP − predicted FP|" } } };
}

test("V2.3.2 Phase O: MODEL PERFORMANCE is collapsed, fetched only when opened, labelled and honest (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  let reads = 0;
  let body: Row = modelPerformance(901);
  await page.route("**/api/v1/learning/model-performance", async (route: Route) => {
    reads += 1;
    await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  });
  await v23Open(page);
  const section = page.locator("details.v232-model-performance");
  await expect(section).toHaveCount(1);
  await expect(section).not.toHaveAttribute("open", "");
  // below the primary decision content: after ADVANCED ANALYSIS
  const order = await page.evaluate(() => {
    const advanced = document.querySelector("details.v23-advanced");
    const model = document.querySelector("details.v232-model-performance");
    return Boolean(advanced && model && (advanced.compareDocumentPosition(model) & Node.DOCUMENT_POSITION_FOLLOWING));
  });
  expect(order).toBe(true);
  expect(reads).toBe(0);
  await openAdvanced(page);  // V2.3.3.5: MODEL PERFORMANCE moved into ADVANCED ANALYSIS (opening it alone reads nothing)
  expect(reads).toBe(0);
  await section.locator(":scope > summary").click();
  await expect(section.getByRole("heading", { level: 3, name: "MODEL PERFORMANCE" })).toBeVisible();
  expect(reads).toBe(1);
  await expect(section).toContainText("waiver-season-blend-phase8");
  await expect(section).toContainText("KEEP CHAMPION");
  await expect(section).toContainText("No automatic promotion; owner review required");
  await expect(section).toContainText("MATCHUP MODEL NOT VALIDATED");
  await expect(section).toContainText("OUTCOME NOT VERIFIABLE");
  const table = section.getByRole("table");
  await expect(table.getByRole("columnheader", { name: "LAST 7 DAYS" })).toBeVisible();
  await expect(table.getByRole("columnheader", { name: "SEASON TO DATE" })).toBeVisible();
  await expect(table).toContainText("7.21 FP");
  await expect(table).toContainText("HISTORICAL BACKTEST");
  // as-of qualifier and per-period window span (SEASON TO DATE includes tuning windows; pooled comparison is W4–W8)
  await expect(table.locator("caption")).toContainText("Historical backtest as of latest evaluated game 2026-12-27");
  await expect(table.getByRole("columnheader", { name: "LAST 7 DAYS" })).toContainText("Backtest W7–W8");
  await expect(table.getByRole("columnheader", { name: "SEASON TO DATE" })).toContainText("Backtest W1–W8, includes tuning W1–W3");
  await expect(section).toContainText("evaluation windows W4–W8");
  await expect(table).toContainText("base Model C");
  // counterfactual numbers are inside a nested, collapsed details element
  const cf = section.locator("details.v232-counterfactual");
  await expect(cf).not.toHaveAttribute("open", "");
  await expect(cf.locator(":scope > summary")).toContainText("COUNTERFACTUAL");
  expect(recorder.unexpected).toEqual([]);

  // an insufficient sample never shows an accuracy number
  body = modelPerformance(70);
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "WEEKLY POINTS MAXIMIZER" })).toBeVisible();
  await openAdvanced(page);
  await page.locator("details.v232-model-performance > summary").click();
  const small = page.locator("details.v232-model-performance").getByRole("table");
  await expect(small).toContainText("INSUFFICIENT EVIDENCE");
  await expect(small).not.toContainText(" FP");

  // NOT CONFIGURED shows no numbers
  body = { status: "NOT CONFIGURED", reason: "LEARNING_REPORT_DIR is not set", summary: null };
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "WEEKLY POINTS MAXIMIZER" })).toBeVisible();
  await openAdvanced(page);
  await page.locator("details.v232-model-performance > summary").click();
  const empty = page.locator("details.v232-model-performance");
  await expect(empty).toContainText("NOT CONFIGURED");
  await expect(empty.getByRole("table")).toHaveCount(0);
});

test("V2.3.2 Phase O: axe finds no serious or critical violations with MODEL PERFORMANCE expanded (synthetic)", async ({ page }) => {
  await mock(page);
  await page.route("**/api/v1/learning/model-performance", (route: Route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(modelPerformance(901)) }));
  await v23Open(page);
  await openAdvanced(page);  // V2.3.3.5: MODEL PERFORMANCE moved into ADVANCED ANALYSIS
  await page.locator("details.v232-model-performance > summary").click();
  await expect(page.getByRole("heading", { level: 3, name: "MODEL PERFORMANCE" })).toBeVisible();
  for (const summary of await page.locator("details.v232-model-performance details > summary").all()) await summary.click();
  const results = await new AxeBuilder({ page }).include("details.v232-model-performance").analyze();
  const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
});

// ---- V2.3.3.4: lineup-impact gating (V2334-D1) and the owner roster-changed flag (synthetic, desktop 1440x1000) ----------

// Mirrors the live 2026-12-29 shape: totals INCOMPLETE because today's schedule coverage is stale, estimate NOT_ESTIMABLE,
// and a +1 usable-start delta on the known dates only.
function incompleteLiveShape(add: number, drop: number, window: string): Row {
  const base = scenario(add, drop, window);
  return { ...base, days: [{ date: "2026-12-26" }, { date: "2026-12-27" }],
    totals: { ...(base.totals as Row), state: "INCOMPLETE", baseline_usable_starts: 34, scenario_usable_starts: 35, usable_starts_delta: 1,
      incomplete_dates: ["2026-12-26"], reasons: ["Synthetic: schedule coverage for 2026-12-26 is STALE."] },
    historical_rate_estimate: { state: "NOT_ESTIMABLE", label: "HISTORICAL-RATE SCENARIO ESTIMATE", baseline: null, scenario: null, delta: null,
      basis: "Synthetic basis.", reasons: ["Synthetic: value incomplete on 2026-12-26."] } };
}
const FLAG_KEY = `fbgm.weeklyMaximizer.rosterChanged.v1:${TEAM}`;
const rosterToggle = (page: Page) => page.getByTestId("roster-changed-toggle").getByRole("checkbox", { name: "My Yahoo roster changed since this import." });

test("V2.3.3.4 D1: an INCOMPLETE scenario card is Model Supported — Lineup Impact Unverified, never Supported (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const recorder = await mock(page, { scenarioFor: (add, drop, window) => ({ status: 200, body: incompleteLiveShape(add, drop, window) }) });
  await v23Open(page);
  await expect(v23Cards(page)).toHaveCount(3);
  const card = v23Cards(page).first();
  await expect(card.locator(".v23-status")).toHaveText("Model Supported — Lineup Impact Unverified");
  await expect(card.locator(".v23-status")).toHaveClass(/v23-status-unverified/);
  await expect(card).toHaveAttribute("data-actionable", "false");
  await expect(card.locator(".v23-move-primary")).toContainText("KNOWN DATES ONLY: +1 usable start(s) (34 → 35) on 1 of 2 dates — Sat, Dec 26, 2026 unverified");
  await expect(card.locator(".v23-move-secondary")).toContainText("WEEKLY FP IMPACT NOT ESTIMABLE");
  await expect(card.locator(".v23-move-next")).toContainText("Conditional analysis only");
  await expect(card.locator(".v231-move-lineup")).toContainText("LINEUP IMPACT UNVERIFIED");
  await expect(card.locator(".v2334-move-points")).toContainText("WEEKLY FP IMPACT NOT ESTIMABLE");
  await expect(card.locator(".v2334-move-yahoo")).toContainText("YAHOO CONFIRMATION REQUIRED");
  await expect(card).not.toContainText(/Yahoo FP/);
  await expect(v23Region(page, "BEST MOVES").locator(".v23-status").filter({ hasText: /^Supported$/ })).toHaveCount(0);
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(0);
  await expect(v23Region(page, "BEST MOVES").locator(".wpm-no-move")).toHaveAttribute("data-reason", "NO_VERIFIED_LINEUP_GAIN");
  await openAdvanced(page);  // V2.3.3.5: VIEW ALL OPPORTUNITIES moved into ADVANCED ANALYSIS
  await page.locator("details.v23-all-opportunities > summary").click();
  await expect(categoryRows(page, "A")).toHaveCount(0);
  await expect(categoryRows(page, "U")).toHaveCount(5);
  await expect(categoryRows(page, "U").first()).toContainText("MODEL SUPPORTED — LINEUP IMPACT UNVERIFIED (backend ADD)");
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
});

test("V2.3.3.4 roster flag: toggle shows STALE ROSTER, blocks every move, persists across reload, two-step reconcile clears it (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const recorder = await mock(page);
  await v23Open(page);
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(1);
  await expect(page.getByTestId("roster-changed-banner")).toHaveCount(0);
  await rosterToggle(page).check();
  const banner = page.getByTestId("roster-changed-banner");
  await expect(banner).toContainText("STALE ROSTER — you reported changes in Yahoo since the saved import");
  await expect(banner).toContainText("NOT ACTIONABLE until reconciled");
  for (const item of ["MY ROSTER", "DAILY LINEUP", "BEST MOVES", "WEEKLY ACQUISITIONS", "ROSTER CAPACITY", "PLAYER PROTECTION", "REPLACEMENT COMPARISONS"]) {
    await expect(banner).toContainText(item);
  }
  await expect(banner).toContainText("Source to refresh: Yahoo roster (owner-authorized Yahoo-only refresh).");
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(0);
  await expect(v23Region(page, "BEST MOVES").locator(".wpm-no-move")).toHaveAttribute("data-reason", "ROSTER_CHANGED");
  await expect(rosterSection(page).locator("[data-roster-state]")).toHaveAttribute("data-roster-state", "OWNER_REPORTED_STALE");
  const stored = JSON.parse(await page.evaluate((key) => window.localStorage.getItem(key) ?? "null", FLAG_KEY));
  expect(stored.roster_as_of).toBe("2026-12-26T14:00:00Z");
  // Persists across reload (never cleared by time or by re-reading the same import).
  await page.reload();
  await expect(page.getByTestId("roster-changed-banner")).toBeVisible();
  await expect(rosterToggle(page)).toBeChecked();
  await openAdvanced(page);  // V2.3.3.5: VIEW ALL OPPORTUNITIES moved into ADVANCED ANALYSIS
  await page.locator("details.v23-all-opportunities > summary").click();
  await expect(categoryRows(page, "A")).toHaveCount(0);
  await expect(categoryRows(page, "U")).toHaveCount(0);
  await expect(categoryRows(page, "C").filter({ hasText: "BLOCKED: SAVED ROSTER CHANGED" })).toHaveCount(5);
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(0);
  // Two-step reconciliation: the first click only reveals the confirmation; CANCEL keeps the flag.
  const toggle = page.getByTestId("roster-changed-toggle");
  await toggle.getByRole("button", { name: "I HAVE RECONCILED MY ROSTER" }).click();
  await expect(page.getByTestId("roster-changed-banner")).toBeVisible();
  await toggle.getByRole("button", { name: "CANCEL" }).click();
  await expect(page.getByTestId("roster-changed-banner")).toBeVisible();
  await toggle.getByRole("button", { name: "I HAVE RECONCILED MY ROSTER" }).click();
  await toggle.getByRole("button", { name: "CONFIRM RECONCILIATION" }).click();
  await expect(page.getByTestId("roster-changed-banner")).toHaveCount(0);
  await expect(rosterToggle(page)).not.toBeChecked();
  expect(await page.evaluate((key) => window.localStorage.getItem(key), FLAG_KEY)).toBeNull();
  await expect(categoryRows(page, "A")).toHaveCount(1);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
});

test("V2.3.3.4 roster flag: a newer saved import with an available backend verdict only prompts; the owner's confirmation clears it — never elapsed time (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  // Negative 1: flagged 30 days ago against the SAME import (2026-12-26T14:00Z), verdict available -> still active.
  await page.addInitScript(([key]) => {
    if (!window.sessionStorage.getItem("seeded")) {
      window.localStorage.setItem(key, JSON.stringify({ flagged_at: "2026-11-26T14:00:00.000Z", roster_as_of: "2026-12-26T14:00:00.000Z" }));
      window.sessionStorage.setItem("seeded", "1");
    }
  }, [FLAG_KEY]);
  let verdict = "available";
  let verdictAsOf = "2026-12-26T14:00:00Z";
  await mock(page, { transactionsFor: (mode) => ({ status: 200, body: transactions(mode, {
    data_quality: { roster: { state: verdict, source: "Synthetic Yahoo rosters", as_of: verdictAsOf, detail: "Synthetic." } } }) }) });
  await v23Open(page);
  await expect(page.getByTestId("roster-changed-banner")).toBeVisible();
  await page.waitForTimeout(500);
  await expect(page.getByTestId("roster-changed-banner")).toBeVisible();
  await expect(page.getByTestId("roster-flag-cleared")).toHaveCount(0);
  // Negative 2: the saved flag is older than the import, but the backend verdict is stale -> still active.
  await page.evaluate((key) => window.localStorage.setItem(key, JSON.stringify({ flagged_at: "2026-12-25T10:00:00.000Z", roster_as_of: "2026-12-25T10:00:00.000Z" })), FLAG_KEY);
  verdict = "stale";
  await page.reload();
  await expect(page.getByTestId("roster-changed-banner")).toBeVisible();
  await page.waitForTimeout(500);
  await expect(page.getByTestId("roster-changed-banner")).toBeVisible();
  expect(await page.evaluate((key) => window.localStorage.getItem(key), FLAG_KEY)).not.toBeNull();
  // FIX1 F2 negative: a newer import with an "available" verdict whose as_of is OLDER than that import -> still active.
  verdict = "available";
  verdictAsOf = "2026-12-25T12:00:00Z";
  await page.reload();
  await expect(page.getByTestId("roster-changed-banner")).toBeVisible();
  await page.waitForTimeout(500);
  await expect(page.getByTestId("roster-changed-banner")).toBeVisible();
  await expect(page.getByTestId("roster-flag-cleared")).toHaveCount(0);
  expect(await page.evaluate((key) => window.localStorage.getItem(key), FLAG_KEY)).not.toBeNull();
  // V2.3.3.5A (owner section 12): a strictly newer import (2026-12-26T14:00Z > 2026-12-25T10:00Z) verified "available" by
  // the backend for that same import only PROMPTS; the flag stays until the owner confirms.
  verdictAsOf = "2026-12-26T14:00:00Z";
  await page.reload();
  const prompt = page.getByTestId("roster-reimport-prompt");
  await expect(prompt).toContainText("Yahoo roster re-imported and verified — confirm roster matches Yahoo to clear");
  await page.waitForTimeout(500);
  await expect(page.getByTestId("roster-changed-banner")).toBeVisible();
  await expect(page.getByTestId("roster-flag-cleared")).toHaveCount(0);
  expect(await page.evaluate((key) => window.localStorage.getItem(key), FLAG_KEY)).not.toBeNull();
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(0);
  const toggle = page.getByTestId("roster-changed-toggle");
  await toggle.getByRole("button", { name: "I HAVE RECONCILED MY ROSTER" }).click();
  await toggle.getByRole("button", { name: "CONFIRM RECONCILIATION" }).click();
  const cleared = page.getByTestId("roster-flag-cleared");
  await expect(cleared).toContainText("Roster-changed flag cleared: a newer Yahoo roster import (as of");
  await expect(cleared).toContainText("was verified by the backend, and you confirmed it matches Yahoo.");
  await expect(page.getByTestId("roster-changed-banner")).toHaveCount(0);
  await expect(rosterToggle(page)).not.toBeChecked();
  expect(await page.evaluate((key) => window.localStorage.getItem(key), FLAG_KEY)).toBeNull();
});

test("V2.3.3.4 FIX1 F4/F5: the roster flag is keyboard operable with managed focus, announced politely, and axe-clean (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const recorder = await mock(page);
  await v23Open(page);
  const checkbox = rosterToggle(page);
  await checkbox.focus();
  await page.keyboard.press("Space");
  const banner = page.getByTestId("roster-changed-banner");
  await expect(banner).toBeVisible();
  await expect(banner).toHaveAttribute("role", "status");
  await expect(banner).toContainText("This flag is stored in this browser only.");
  await expect(checkbox).toBeChecked();
  // axe with the flag on (banner, toggle, blocked cards).
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((violation) => violation.impact === "serious" || violation.impact === "critical");
  expect(serious.map((violation) => `${violation.id}: ${violation.help}`), JSON.stringify(serious.map((v) => v.nodes.map((n) => [n.target, n.failureSummary])))).toEqual([]);
  // Space on the checked box opens the confirmation and moves focus to CONFIRM RECONCILIATION (no browser dialog).
  await page.keyboard.press("Space");
  const toggle = page.getByTestId("roster-changed-toggle");
  const confirm = toggle.getByRole("button", { name: "CONFIRM RECONCILIATION" });
  await expect(confirm).toBeFocused();
  await expect(toggle.getByRole("group", { name: "Confirm roster reconciliation" }))
    .toContainText("Confirm that the saved import now matches your current Yahoo roster.");
  await expect(toggle).not.toContainText("or that you will refresh it");
  // CANCEL (Enter) keeps the flag and returns focus to the checkbox.
  await toggle.getByRole("button", { name: "CANCEL" }).focus();
  await page.keyboard.press("Enter");
  await expect(checkbox).toBeFocused();
  await expect(banner).toBeVisible();
  // The I HAVE RECONCILED button (Enter) also moves focus to CONFIRM; Enter there clears the flag and focus returns.
  await toggle.getByRole("button", { name: "I HAVE RECONCILED MY ROSTER" }).focus();
  await page.keyboard.press("Enter");
  await expect(confirm).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(banner).toHaveCount(0);
  await expect(checkbox).not.toBeChecked();
  await expect(checkbox).toBeFocused();
  expect(await page.evaluate((key) => window.localStorage.getItem(key), FLAG_KEY)).toBeNull();
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
});

// ---------------------------------------------------------------------------------------------------------------
// V2.3.3.5 Integrated usability: decision-first layout + DATA STATUS & REFRESH (synthetic fixtures; the refresh API is
// mocked — no provider is contacted and nothing is written).
// ---------------------------------------------------------------------------------------------------------------
const V2335_SECTIONS = ["DATA STATUS & REFRESH", "TODAY'S ACTION CENTER", "BEST MOVES THIS WEEK", "MY ROSTER", "WEEKLY OPPORTUNITIES"];
const toolbar = (page: Page) => page.getByTestId("refresh-toolbar");
const refreshButton = (page: Page, name: string) => toolbar(page).getByRole("button", { name, exact: true });
const actionCards = (page: Page) => region(page, "TODAY'S ACTION CENTER").locator("article.v2335-action-card");
const STAGE = (stage: string, label: string, state: string, message: string | null = null) => ({ stage, label, state, message,
  started_at: "2026-12-26T19:59:00Z", completed_at: state === "RUNNING" || state === "PENDING" ? null : "2026-12-26T20:00:00Z", counts: {} });
const refreshJob = (state: string, overrides: Row = {}): Row => ({ job_id: "job-v2335", state, active: state === "RUNNING", scope: "YAHOO_THEN_NBA",
  client_request_id: null, retry_of: null, league_key: LEAGUE, team_key: TEAM, season: "2026", requested_at: "2026-12-26T19:59:00Z",
  started_at: "2026-12-26T19:59:00Z", completed_at: state === "RUNNING" ? null : "2026-12-26T20:00:00Z",
  stages: state === "RUNNING" ? [STAGE("yahoo_rosters", "Yahoo rosters", "RUNNING"), STAGE("nba_schedule", "NBA schedule", "PENDING")]
    : [STAGE("yahoo_rosters", "Yahoo rosters", "SUCCEEDED"), STAGE("nba_schedule", "NBA schedule", "SUCCEEDED")],
  message: "Synthetic refresh message.", yahoo_requests: 0, practice_league_requests_blocked: 0, yahoo_transactions_executed: 0,
  board_reload_recommended: false, ...overrides });
async function collectErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
  return errors;
}

test("V2.3.3.5 layout: six sections in order, one roster table, ADVANCED collapsed, sections 1-2 in the first viewport, no overflow, no console errors (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const errors = await collectErrors(page);
  const recorder = await mock(page);
  await v23Open(page);
  await expect(v23Cards(page)).toHaveCount(3);
  const h2 = await page.locator("main h2").evaluateAll((list) => list.filter((h) => (h as HTMLElement).checkVisibility()).map((h) => h.textContent?.trim()));
  expect(h2).toEqual([...V2335_SECTIONS, "ADVANCED ANALYSIS"]);
  const advanced = page.locator("details.v23-advanced");
  await expect(advanced).toHaveCount(1);
  await expect(advanced).not.toHaveAttribute("open", "");
  await expect(page.locator("table.wpm-roster-table")).toHaveCount(1);
  // Toolbar and Action Center (at most 3 cards) are above the fold.
  const bar = (await toolbar(page).boundingBox())!;
  expect(bar.y + bar.height).toBeLessThan(1000);
  const count = await actionCards(page).count();
  expect(count).toBeGreaterThan(0);
  expect(count).toBeLessThanOrEqual(3);
  for (let index = 0; index < count; index += 1) {
    const box = (await actionCards(page).nth(index).locator(".v2335-action").boundingBox())!;
    expect(box.y + box.height).toBeLessThan(1000);
  }
  const doc = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
  expect(doc.scroll).toBeLessThanOrEqual(doc.client);
  // Opening ADVANCED adds no second per-player roster table and no "Recommended starters" table.
  await openAdvanced(page);
  await expect(page.locator("table.wpm-roster-table")).toHaveCount(1);
  await expect(page.getByRole("table", { name: /Recommended starters/i })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Recommended starters" })).toHaveCount(0);
  const docOpen = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
  expect(docOpen.scroll).toBeLessThanOrEqual(docOpen.client);
  expect(recorder.refreshPosts).toEqual([]);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("V2.3.3.5 toolbar: Pacific last-success times, text readiness labels, four controls and the data-readiness footnote (synthetic)", async ({ page }) => {
  await mock(page, { refreshFor: (method) => method === "GET" ? { status: 200, body: refreshStatus({ sources: [
    { source: "YAHOO", readiness: "CURRENT", last_success_at: "2026-12-26T11:35:00Z", last_success_source: "yahoo_import", detail: null },
    { source: "NBA", readiness: "REFRESH_REQUIRED", last_success_at: null, last_success_source: null, detail: "Synthetic: no NBA import." }] }) } : undefined });
  await v23Open(page);
  const bar = toolbar(page);
  await expect(bar.locator('[data-source="YAHOO"]')).toContainText("Yahoo");
  await expect(bar.locator('[data-source="YAHOO"]')).toContainText("CURRENT");
  await expect(bar.locator('[data-source="YAHOO"]')).toContainText("Dec 26, 2026, 3:35 AM PT");
  await expect(bar.locator('[data-source="NBA"]')).toContainText("REFRESH REQUIRED");
  await expect(bar.locator('[data-source="NBA"]')).toContainText("Never");
  await expect(bar.locator(".v2335-overall")).toContainText("REFRESH REQUIRED");
  for (const name of ["REFRESH EVERYTHING", "REFRESH YAHOO", "REFRESH NBA", "RECALCULATE"]) await expect(refreshButton(page, name)).toBeEnabled();
  await expect(bar).toContainText(/not Yahoo transaction legality/i);
});

test("V2.3.3.5 confirmation dialog: labelled modal, focus moves in, Escape and CANCEL return focus and send nothing (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await v23Open(page);
  const trigger = refreshButton(page, "REFRESH YAHOO");
  await trigger.click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toHaveAttribute("aria-modal", "true");
  await expect(dialog).toHaveAccessibleName(/Yahoo/);
  await expect(dialog).toContainText(/never changes? Yahoo|does not change Yahoo|never .*Yahoo/i);
  await expect(dialog.getByRole("button", { name: "START REFRESH" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(trigger).toBeFocused();
  await refreshButton(page, "REFRESH NBA").click();
  await page.getByRole("dialog").getByRole("button", { name: "CANCEL" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(refreshButton(page, "REFRESH NBA")).toBeFocused();
  expect(recorder.refreshPosts).toEqual([]);
});

for (const [name, scope] of [["REFRESH YAHOO", "YAHOO_ONLY"], ["REFRESH NBA", "NBA_ONLY"], ["REFRESH EVERYTHING", "YAHOO_THEN_NBA"]] as const) {
  test(`V2.3.3.5 ${name} posts scope ${scope} with confirm:true and a valid client_request_id (synthetic)`, async ({ page }) => {
    const recorder = await mock(page, { refreshFor: (method, body) => method === "POST"
      ? { status: 202, body: refreshStatus({ job: refreshJob("SUCCEEDED", { scope: body?.scope, client_request_id: body?.client_request_id }) }) } : undefined });
    await v23Open(page);
    await refreshButton(page, name).click();
    await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
    await expect.poll(() => recorder.refreshPosts.length).toBe(1);
    const body = recorder.refreshPosts[0];
    expect(body.scope).toBe(scope);
    expect(body.confirm).toBe(true);
    expect(String(body.client_request_id)).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
    await expect(page.getByTestId("refresh-result")).toHaveText("Refresh complete");
    expect(recorder.unexpected).toEqual([]);
  });
}

test("V2.3.3.5 duplicate clicks send a single POST and the controls stay disabled while the job runs (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { refreshFor: (method, body) => method === "POST"
    ? { status: 202, body: refreshStatus({ job: refreshJob("RUNNING", { client_request_id: body?.client_request_id }) }) }
    : recorder.refreshPosts.length > 0 ? { status: 200, body: refreshStatus({ job: refreshJob("RUNNING") }) } : undefined });
  await v23Open(page);
  await refreshButton(page, "REFRESH EVERYTHING").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).evaluate((node) => { (node as HTMLButtonElement).click(); (node as HTMLButtonElement).click(); });
  await expect(page.getByTestId("refresh-result")).toContainText("Refreshing… Yahoo rosters");
  for (const name of ["REFRESH EVERYTHING", "REFRESH YAHOO", "REFRESH NBA"]) await expect(refreshButton(page, name)).toBeDisabled();
  await expect(refreshButton(page, "RECALCULATE")).toBeEnabled();
  await refreshButton(page, "REFRESH EVERYTHING").click({ force: true });
  await page.waitForTimeout(500);
  expect(recorder.refreshPosts).toHaveLength(1);
});

test("V2.3.3.5 a reload during a running job resumes polling and then shows the result; completion recalculates the reads (synthetic)", async ({ page }) => {
  let finished = false;
  const recorder = await mock(page, { refreshFor: (method, body) => {
    if (method === "POST") return { status: 202, body: refreshStatus({ job: refreshJob("RUNNING", { client_request_id: body?.client_request_id }) }) };
    if (recorder.refreshPosts.length === 0) return undefined;
    return { status: 200, body: refreshStatus({ job: finished ? refreshJob("SUCCEEDED", { board_reload_recommended: true }) : refreshJob("RUNNING") }) };
  } });
  await v23Open(page);
  await refreshButton(page, "REFRESH YAHOO").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  await expect(page.getByTestId("refresh-result")).toContainText("Refreshing…");
  const stored = await page.evaluate(() => window.sessionStorage.getItem("fbgm.matchup.refresh.v1"));
  expect(JSON.parse(stored ?? "{}").client_request_id).toBe(recorder.refreshPosts[0].client_request_id);
  await page.reload();
  await expect(page.getByTestId("refresh-result")).toContainText("Refreshing…");
  const gets = recorder.refreshGets;
  await expect.poll(() => recorder.refreshGets, { timeout: 8000 }).toBeGreaterThan(gets);
  const planBefore = recorder.planCalls;
  const txBefore = recorder.transactionModes.length;
  finished = true;
  await expect(page.getByTestId("refresh-result")).toHaveText("Refresh complete", { timeout: 8000 });
  await expect(page.getByTestId("recalc-note")).toContainText("Recalculated from the refreshed data.");
  await expect.poll(() => recorder.planCalls).toBeGreaterThan(planBefore);
  await expect.poll(() => recorder.transactionModes.length).toBeGreaterThan(txBefore);
  expect(await page.evaluate(() => window.sessionStorage.getItem("fbgm.matchup.refresh.v1"))).toBeNull();
  expect(recorder.refreshPosts).toHaveLength(1);
});

test("V2.3.3.5 the client timeout says the job is still running on the server and keeps polling (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { refreshFor: (method) => method === "GET" ? { status: 200, body: refreshStatus({ job: refreshJob("RUNNING") }) } : undefined });
  await page.addInitScript(() => window.sessionStorage.setItem("fbgm.matchup.refresh.v1",
    JSON.stringify({ client_request_id: "synthetic-request-0001", scope: "YAHOO_THEN_NBA", started_ms: 0 })));
  await v23Open(page);
  await expect(page.getByTestId("refresh-still-running")).toContainText("Still running on the server");
  const gets = recorder.refreshGets;
  await expect.poll(() => recorder.refreshGets, { timeout: 8000 }).toBeGreaterThan(gets);
  await expect(page.getByTestId("refresh-result")).not.toContainText("Refresh complete");
  expect(recorder.refreshPosts).toEqual([]);
});

// Fix Round 1 F1: a 502/504 is an ambiguous start (the server may have started the job): covered by the V2.3.3.5A FR1 tests.
for (const status of [401, 429]) {
  test(`V2.3.3.5 a POST ${status} shows the failure and never claims success (synthetic)`, async ({ page }) => {
    await mock(page, { refreshFor: (method) => method === "POST" ? { status, body: { detail: `Synthetic HTTP ${status}` } } : undefined });
    await v23Open(page);
    await refreshButton(page, "REFRESH NBA").click();
    await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
    const result = page.getByTestId("refresh-result");
    await expect(result).toContainText(`HTTP ${status}`);
    await expect(result).toContainText("No data changed");
    await expect(result).not.toContainText("Refresh complete");
    await expect(refreshButton(page, "REFRESH NBA")).toBeEnabled();
  });
}

test("V2.3.3.5 PARTIAL_FAILURE shows PARTIAL SUCCESS with the failed stage; FAILED says data may have changed (synthetic)", async ({ page }) => {
  let state = "PARTIAL_FAILURE";
  await mock(page, { refreshFor: (method) => method === "POST" ? { status: 202, body: refreshStatus({ job: state === "PARTIAL_FAILURE"
    ? refreshJob("PARTIAL_FAILURE", { stages: [STAGE("yahoo_rosters", "Yahoo rosters", "SUCCEEDED"), STAGE("nba_schedule", "NBA schedule", "FAILED", "Synthetic NBA outage")] })
    : refreshJob("FAILED", { message: "Synthetic: Yahoo stage failed.", stages: [STAGE("yahoo_rosters", "Yahoo rosters", "FAILED", "Synthetic Yahoo outage")] }) }) } : undefined });
  await v23Open(page);
  await refreshButton(page, "REFRESH EVERYTHING").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  const result = page.getByTestId("refresh-result");
  await expect(result).toContainText("PARTIAL SUCCESS — NBA schedule failed; earlier sources were saved");
  await expect(result).not.toContainText("Refresh complete");
  const progress = toolbar(page).locator("details.v2335-progress");
  await expect(progress).not.toHaveAttribute("open", "");
  await progress.locator("summary").click();
  await expect(progress).toContainText("NBA schedule: FAILED — Synthetic NBA outage");
  state = "FAILED";
  await refreshButton(page, "REFRESH YAHOO").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  // Fix Round 3 DQ-4: a FAILED job never claims "no data changed" (the backend does not report it).
  await expect(result).toContainText("Refresh failed — reload before relying on the data; each stage below says what was kept");
  await expect(result).not.toContainText("no data changed");
  await expect(result).toContainText("Synthetic: Yahoo stage failed.");
  await expect(result).not.toContainText(/complete|PARTIAL SUCCESS/);
});

test("V2.3.3.5 disabled controls (403 controls off) and backup not ready (412) disable refresh with one reason; RECALCULATE stays (synthetic)", async ({ page }) => {
  let mode: "disabled" | "backup" | "post403" = "disabled";
  const recorder = await mock(page, { refreshFor: (method) => {
    if (method === "POST") return { status: 412, body: { detail: { code: "BACKUP_NOT_READY" } } };
    if (mode === "disabled") return { status: 200, body: refreshStatus({ controls: { enabled: false, backup: { state: "NOT_CONFIGURED", code: "BACKUP_NOT_CONFIGURED",
      created_at: null, age_hours: null }, available: false, blocked_code: "REFRESH_CONTROLS_DISABLED", scopes: [] } }) };
    if (mode === "backup") return { status: 200, body: refreshStatus({ controls: { enabled: true, backup: { state: "NOT_READY", code: "BACKUP_STALE",
      created_at: "2026-12-20T10:00:00Z", age_hours: 154 }, available: false, blocked_code: "BACKUP_STALE", scopes: [] } }) };
    return undefined;
  } });
  await v23Open(page);
  await expect(page.getByTestId("refresh-disabled-reason")).toHaveText("Refresh is not enabled on this server.");
  for (const name of ["REFRESH EVERYTHING", "REFRESH YAHOO", "REFRESH NBA"]) await expect(refreshButton(page, name)).toBeDisabled();
  await expect(refreshButton(page, "RECALCULATE")).toBeEnabled();
  mode = "backup";
  await page.reload();
  await expect(page.getByTestId("refresh-disabled-reason")).toHaveText("Refresh unavailable: a verified database backup is required.");
  for (const name of ["REFRESH EVERYTHING", "REFRESH YAHOO", "REFRESH NBA"]) await expect(refreshButton(page, name)).toBeDisabled();
  // A server that reports available but answers 412 on start also ends disabled with the backup reason.
  mode = "post403";
  await page.reload();
  await refreshButton(page, "REFRESH YAHOO").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  await expect(page.getByTestId("refresh-result")).toHaveText("Refresh unavailable: a verified database backup is required.");
  await expect(refreshButton(page, "REFRESH YAHOO")).toBeDisabled();
  expect(recorder.refreshPosts).toHaveLength(1);
});

test("V2.3.3.5 RECALCULATE re-reads the analysis with zero POSTs and never calls the waiver refresh route (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  const urls: string[] = [];
  page.on("request", (request) => urls.push(`${request.method()} ${new URL(request.url()).pathname}`));
  await v23Open(page);
  await expect(v23Cards(page)).toHaveCount(3);
  const before = { plan: recorder.planCalls, tx: recorder.transactionModes.length, lineup: recorder.lineupDates.length };
  await refreshButton(page, "RECALCULATE").click();
  await expect(page.getByTestId("recalc-note")).toContainText("no provider was contacted");
  await expect.poll(() => recorder.planCalls).toBeGreaterThan(before.plan);
  await expect.poll(() => recorder.transactionModes.length).toBeGreaterThan(before.tx);
  await expect.poll(() => recorder.lineupDates.length).toBeGreaterThan(before.lineup);
  await expect(v23Cards(page)).toHaveCount(3);
  expect(recorder.refreshPosts).toEqual([]);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(urls.filter((url) => url.includes("/api/v1/waivers/refresh"))).toEqual([]);
  expect(urls.filter((url) => url.startsWith("POST"))).toEqual([]);
  expect(recorder.unexpected).toEqual([]);
});

test("V2.3.3.5 action center: at most 3 cards with readiness badges; the waiver card names the A move as READY with Yahoo confirmation (synthetic)", async ({ page }) => {
  await mock(page);
  await v23Open(page);
  const cards = actionCards(page);
  const count = await cards.count();
  expect(count).toBeLessThanOrEqual(3);
  const kinds = await cards.evaluateAll((list) => list.map((node) => node.getAttribute("data-kind")));
  expect(new Set(kinds).size).toBe(kinds.length);
  const waiver = cards.and(page.locator('[data-kind="WAIVER MOVE"]'));
  await expect(waiver).toHaveCount(1);
  await expect(waiver).toContainText("ADD Synthetic Sharpshooter / DROP Synthetic Resting Center");
  await expect(waiver).toContainText("READY FOR YAHOO CONFIRMATION");
  await expect(waiver).toContainText("Yahoo legality still requires confirmation");
  await expect(waiver).toContainText("Confirm in Yahoo");
  await expect(region(page, "TODAY'S ACTION CENTER").getByRole("button", { name: /add|drop|submit|execute|activate|save to yahoo/i })).toHaveCount(0);
  // Each move appears once as a primary card on the page (outside ADVANCED).
  await expect(v23Region(page, "BEST MOVES").locator("article.v23-move-card").filter({ hasText: "ADD Synthetic Sharpshooter" })).toHaveCount(1);
});

test("V2.3.3.5 roster-changed flag forces BLOCKED / NOT ACTIONABLE on the action card and every move (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await v23Open(page);
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(1);
  await rosterToggle(page).check();
  await expect(page.getByTestId("roster-changed-banner")).toContainText("NOT ACTIONABLE until reconciled");
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(0);
  const waiver = actionCards(page).and(page.locator('[data-kind="WAIVER MOVE"]'));
  await expect(waiver).toHaveAttribute("data-readiness", "BLOCKED");
  await expect(actionCards(page).and(page.locator('[data-readiness="READY"]'))).toHaveCount(0);
  await expect(v23Region(page, "BEST MOVES").locator('[data-readiness="READY"]')).toHaveCount(0);
  await expect(page.locator("main")).not.toContainText("READY FOR YAHOO CONFIRMATION");
  expect(recorder.refreshPosts).toEqual([]);
});

test("V2.3.3.5 keyboard: Tab reaches REFRESH EVERYTHING with a visible focus outline (synthetic)", async ({ page }) => {
  await mock(page);
  await v23Open(page);
  const target = refreshButton(page, "REFRESH EVERYTHING");
  let reached = false;
  for (let index = 0; index < 40 && !reached; index += 1) {
    await page.keyboard.press("Tab");
    reached = await target.evaluate((node) => node === document.activeElement);
  }
  expect(reached).toBe(true);
  const outline = await target.evaluate((node) => { const style = getComputedStyle(node); return { style: style.outlineStyle, width: parseFloat(style.outlineWidth) }; });
  expect(outline.style).not.toBe("none");
  expect(outline.width).toBeGreaterThan(0);
});

// ---------------------------------------------------------------------------------------------------------------
// V2.3.3.5 Fix Round 1 (Director visual review UX-1..UX-11) — SYNTHETIC fixtures; nothing is executed or written.
// ---------------------------------------------------------------------------------------------------------------
const visibleText = (locator: Locator) => locator.evaluate((node) => (node as HTMLElement).innerText);

test("V2.3.3.5 FIX1 UX-1: the INJURY / IL card names the real injured starters from the saved roster (+N more), never 'player' (synthetic)", async ({ page }) => {
  const injured = JSON.parse(JSON.stringify(rosters)) as Row[];
  for (const player of injured[0].players as Row[]) {
    if (player.player_name === "Synthetic Wing") player.status = "O";
    if (player.player_name === "Synthetic Resting Center") player.status = "INJ";
  }
  await mock(page, { rostersFor: () => ({ status: 200, body: injured }) });
  await v23Open(page);
  const il = actionCards(page).and(page.locator('[data-kind="INJURY / IL"]'));
  await expect(il).toHaveCount(1);
  await expect(il.locator(".v2335-action")).toHaveText("REVIEW IL: Synthetic Wing +1 more");
  await expect(il.locator(".v2335-reason")).toContainText("Synthetic Wing (SF) and Synthetic Resting Center (C) are listed O/INJ in starting slots.");
  expect(await visibleText(il)).not.toMatch(/\bplayer\b/);
  await expect(il.getByRole("button", { name: /activate|drop|add/i })).toHaveCount(0);
});

test("V2.3.3.5 FIX1 UX-2/UX-3/UX-5: compact card faces — alternatives are one line, evidence and next-step paragraphs live in WHY details (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await mock(page);
  await v23Open(page);
  await expect(v23Cards(page)).toHaveCount(3);
  // Primary: short face; the full reason / NEXT STEP / long-term text are inside WHY THIS MOVE? (collapsed).
  const first = v23Cards(page).nth(0);
  await expect(first.locator(".v23-move-next")).toBeHidden();
  await expect(first.locator(".v23-move-why")).toBeHidden();
  await expect(first.locator(".v2335-next-short")).toHaveText("Next: Confirm in Yahoo");
  await expect(first.locator(".v2335-drop-risk")).toContainText("Drop risk:");
  const face = await visibleText(first);
  expect(face).not.toMatch(/NEXT STEP|index points|Long-term cost/);
  // Alternatives: one line each with names, starts, FP, a ranked-lower reason and a badge; everything else under WHY?.
  const alternatives = v23Region(page, "BEST MOVES").locator("article.v2335-alt-card");
  await expect(alternatives).toHaveCount(2);
  for (const alt of await alternatives.all()) {
    const line = (await alt.locator(".v2335-alt-line").boundingBox())!;
    expect(line.height).toBeLessThan(40);
    await expect(alt.locator(".v2335-badge")).toBeVisible();
    await expect(alt.locator("details.v2335-alt-why")).not.toHaveAttribute("open", "");
    expect(await visibleText(alt)).not.toMatch(/NEXT STEP|Long-term|index/i);
  }
  // Waiver action card: a compact summary with a link that moves focus to BEST MOVES THIS WEEK.
  const waiver = actionCards(page).and(page.locator('[data-kind="WAIVER MOVE"]'));
  await expect(waiver.locator(".v2335-reason")).toHaveCount(0);
  await expect(waiver.locator(".v2335-next")).toHaveCount(0);
  expect(await visibleText(waiver)).not.toMatch(/index points|Synthetic production lead/);
  await waiver.getByRole("link", { name: "See Best Moves this week" }).click();
  await expect(page.getByRole("heading", { level: 2, name: "BEST MOVES THIS WEEK" })).toBeFocused();
});

test("V2.3.3.5 FIX1 UX-4/UX-8: one decision notice + one acquisition line in BEST MOVES; section 1 has no acquisition card or source field names (synthetic)", async ({ page }) => {
  await mock(page);
  await v23Open(page);
  const best = v23Region(page, "BEST MOVES");
  await expect(best.locator(".v2335-best-notice")).toHaveCount(1);
  await expect(best.locator(".v2335-best-notice")).toContainText("READY — 1 move is ready for Yahoo confirmation; Yahoo legality still requires confirmation.");
  await expect(best.locator(".v2335-acq-line")).toContainText(/WEEKLY ACQUISITIONS\s+Acquisitions: 1 of 4 used · 3 remaining \(Yahoo week 9, as of /);
  const details = best.locator("details.v2335-best-details");
  await expect(details).toHaveCount(1);
  await expect(details).not.toHaveAttribute("open", "");
  await expect(details).toContainText("Synthetic league teams resource");
  const status = region(page, "DATA STATUS & REFRESH");
  await expect(status.getByRole("group", { name: "WEEKLY ACQUISITIONS" })).toHaveCount(0);
  expect(await visibleText(status)).not.toMatch(/waiver_priority|roster_adds|max_weekly_adds|source:/);
  await expect(toolbar(page).locator(".v2335-overall")).toContainText("Source refresh");
  await expect(status.getByRole("group", { name: /DATA CONFIDENCE/ })).toContainText(/Analysis evidence: Partial — \d+ gaps?/);
});

test("V2.3.3.5 FIX1 UX-7: NOT CONFIRMED badge, collapsed 'About this table', one short unavailable sentence with the shared VERIFY reason once (synthetic)", async ({ page }) => {
  await mock(page, { lineupFor: (date) => {
    const body = lineup(date, { optimization_status: "INCOMPLETE" }) as Row & { recommended_starters: Row[] };
    body.recommended_starters = body.recommended_starters.map((row) => row.player_id === "105"
      ? { ...row, schedule_state: "UNKNOWN", known_scheduled_games: null, uncertain: true } : row);
    return { status: 200, body };
  } });
  await v23Open(page, "?window=today");
  const section = v23Region(page, "MY ROSTER");
  const util = rosterTable(page).getByRole("row", { name: /Synthetic Util Forward/ }).first();
  const badge = util.locator(".v2335-mini-badge");
  await expect(badge).toBeVisible();
  await expect(badge).toHaveAttribute("title", /TEAM GAME LISTED — participation NOT ESTABLISHED/);
  // The full sentence is for assistive technology (sr-only) and the title; the visible cell shows only the short badge.
  expect(await util.evaluate((node) => { const copy = node.cloneNode(true) as HTMLElement; copy.querySelectorAll(".sr-only").forEach((el) => el.remove());
    return copy.textContent ?? ""; })).not.toContain("participation NOT ESTABLISHED");
  await expect(section.locator("details.v2335-about-table")).not.toHaveAttribute("open", "");
  await expect(section.locator(".v23-roster-note")).toBeHidden();
  const notice = section.locator(".v23-roster-unavailable");
  await expect(notice).toHaveText("LINEUP RECOMMENDATION UNAVAILABLE — Required evidence is unknown for this date. TODAY gives no start/bench advice.");
  // Fix Round 2 S-3: the shared reason stays available to assistive technology (sr-only + title); the visible cell is the badge only.
  const cells = await rosterTable(page).locator("tbody tr.roster-row td.v2335-today").evaluateAll((list) => list.map((node) => {
    const copy = node.cloneNode(true) as HTMLElement; copy.querySelectorAll(".sr-only").forEach((el) => el.remove()); return copy.textContent ?? ""; }));
  for (const text of cells) expect(text).not.toContain("Required evidence is unknown for this date.");
});

test("V2.3.3.5 FIX1 UX-9/UX-10: disabled refresh buttons look disabled (RECALCULATE enabled); only the six section titles are h2 (synthetic)", async ({ page }) => {
  await mock(page, { refreshFor: (method) => method === "GET" ? { status: 200, body: refreshStatus({ controls: { enabled: false,
    backup: { state: "NOT_CONFIGURED", code: "BACKUP_NOT_CONFIGURED", created_at: null, age_hours: null }, available: false,
    blocked_code: "REFRESH_CONTROLS_DISABLED", scopes: [] } }) } : null });
  await v23Open(page);
  const everything = refreshButton(page, "REFRESH EVERYTHING");
  await expect(everything).toBeDisabled();
  const style = await everything.evaluate((node) => { const css = getComputedStyle(node); return { bg: css.backgroundColor, border: css.borderTopStyle, color: css.color }; });
  expect(style).toEqual({ bg: "rgb(238, 241, 239)", border: "dashed", color: "rgb(74, 84, 80)" });
  await expect(refreshButton(page, "RECALCULATE")).toBeEnabled();
  await expect(page.getByTestId("refresh-disabled-reason")).toHaveText("Refresh is not enabled on this server.");
  await openAdvanced(page);
  const h2 = await page.locator("main h2").allTextContents();
  expect(h2.map((text) => text.trim())).toEqual([...V2335_SECTIONS, "ADVANCED ANALYSIS"]);
  await expect(page.getByRole("heading", { level: 3, name: "INJURED LIST STRATEGY" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 3, name: "All opportunities" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 3, name: "Data timestamps" })).toBeVisible();
});

test("V2.3.3.5 FIX1 UX-11: the first Best Moves card's names, FP and usable starts are in the first 1440x1000 viewport (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await mock(page);
  await v23Open(page);
  const first = v23Cards(page).nth(0);
  await expect(first).toBeVisible();
  for (const selector of [".v23-move-names", ".v23-move-secondary", ".v23-move-primary"]) {
    const box = (await first.locator(selector).boundingBox())!;
    expect(box.y + box.height, selector).toBeLessThan(1000);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

// ---------------------------------------------------------------------------------------------------------------
// V2.3.3.5 Fix Round 2 (Director re-review S-1..S-7) — SYNTHETIC stale / lineup-409 fail-closed fixture matching the real
// preview state: stale slot settings (409 with a request ID), stale roster verdict, engine could not evaluate, acquisitions missing.
// ---------------------------------------------------------------------------------------------------------------
const visibleOnly = (locator: Locator) => locator.evaluate((node) => {
  const copy = node.cloneNode(true) as HTMLElement;
  copy.querySelectorAll(".sr-only, details:not([open]) > :not(summary)").forEach((el) => el.remove());
  return (copy.textContent ?? "").replace(/\s+/g, " ").trim();
});
const FIX2_409 = { detail: { ...STALE_409.detail,
  message: "The saved Yahoo starting-slot settings are older than the 24-hour freshness policy (imported 2026-12-24T03:34:55.273688+00:00), so lineup analysis is not run on them." } };
async function fix2Stale(page: Page) {
  const recorder = await mock(page, failAnalysis({ transactionsFor: (mode) => ({ status: 200, body: transactions(mode, { decision: "INSUFFICIENT EVIDENCE",
    decision_reasons: ["Synthetic: roster capacity could not be determined."], top_supported_transactions: [], watch_transactions: [],
    evaluated_pair_count: 0, supported_pair_count: 0, watch_pair_count: 0,
    acquisition_context: acquisition({ state: "missing", weekly_adds_used: null, weekly_adds_remaining: null, yahoo_week: null }),
    data_quality: { settings: { state: "stale", source: "Synthetic Yahoo settings", as_of: "2026-12-24T03:34:55Z" },
      roster: { state: "stale", source: "Synthetic Yahoo rosters", as_of: "2026-12-24T03:35:14Z", detail: "Synthetic stale roster." } } }) }),
  boardFor: (mode) => ({ status: 200, body: board(mode, { candidates: [] }) }) }));
  // The daily lineup 409 carries an x-request-id header (registered after mock(), so it takes precedence for this path).
  await page.route((url) => url.pathname === `/api/v1/leagues/${LEAGUE}/teams/${TEAM}/lineup`, (route) => route.fulfill({ status: 409,
    contentType: "application/json", headers: { "x-request-id": "synthreq0001" }, body: JSON.stringify(FIX2_409) }));
  return recorder;
}

test("V2.3.3.5 FIX2 S-1/S-5/S-6: stale 409 — plain LINEUP sentence (PT), raw text only in collapsed details; no '(c)'; label once (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const errors: string[] = [];
  page.on("console", (msg) => { if (msg.type() === "error" && !/409|Failed to load resource/.test(msg.text())) errors.push(msg.text()); });
  const recorder = await fix2Stale(page);
  await v23Open(page);
  const center = v23Region(page, "TODAY'S ACTION CENTER");
  const lineupCard = center.locator("article[data-kind='LINEUP']");
  await expect(lineupCard).toContainText("Saved Yahoo lineup settings are older than 24 hours (imported Dec 23, 2026, 7:34 PM PT) — refresh Yahoo before relying on lineup advice.");
  const face = await visibleOnly(lineupCard);
  expect(face).not.toMatch(/HTTP \d|Request ID|synthreq0001|2026-12-24T|\+00:00/);
  const tech = lineupCard.locator("details.v2335-card-technical");
  await expect(tech).not.toHaveAttribute("open", "");
  await expect(tech).toContainText("Request ID: synthreq0001");
  await expect(tech).toContainText("HTTP status: 409");
  await tech.locator("summary").click();
  await expect(tech.getByText("Request ID: synthreq0001")).toBeVisible();
  // S-6: no internal enumeration marker in user text.
  await expect(center.locator("article[data-kind='WAIVER MOVE']")).not.toContainText(/\([a-h]\) /);
  await expect(page.getByTestId("best-moves-notice")).not.toContainText(/\([a-h]\) /);
  // Fix Round 4 R3: pairs were not evaluated, so the header leads with NOT EVALUATED (was "HOLD —"); never HOLD here.
  await expect(page.getByTestId("best-moves-notice")).toContainText("NOT EVALUATED — The waiver engine could not evaluate");
  await expect(page.getByTestId("best-moves-notice")).not.toContainText(/^HOLD/);
  // S-5: "Analysis evidence" appears once in the DATA CONFIDENCE card.
  const confidence = v23Region(page, "DATA STATUS").getByRole("group", { name: /DATA CONFIDENCE/ });
  expect((await visibleOnly(confidence)).match(/Analysis evidence/g)?.length).toBe(1);
  expect(recorder.methods.filter((method) => method !== "GET")).toEqual([]);
  expect(errors).toEqual([]);
});

test("V2.3.3.5 FIX2 S-2/S-7: the stale reason is stated once in Section 1; Best Moves keeps one acquisition line; evidence list collapsed + deduplicated (synthetic)", async ({ page }) => {
  await fix2Stale(page);
  await v23Open(page);
  const stale = page.getByTestId("stale-saved-data");
  await expect(stale).toHaveCount(1);
  await expect(v23Region(page, "DATA STATUS").getByTestId("stale-saved-data")).toContainText("SAVED YAHOO DATA IS STALE");
  expect((await visibleOnly(page.locator("main"))).match(/SAVED YAHOO DATA IS STALE/g)?.length).toBe(1);
  const best = v23Region(page, "BEST MOVES");
  await expect(best.locator(".v2335-acq-line")).toContainText("ACQUISITIONS NEED VERIFICATION — moves are NOT ACTIONABLE");
  expect((await visibleOnly(best)).match(/NOT ACTIONABLE/g)?.length).toBe(1);
  await expect(best.getByText("Potential moves cannot be evaluated from the saved evidence.")).toBeVisible();
  const missing = best.locator("details.v2335-missing-evidence");
  await expect(missing).toHaveCount(1);
  await expect(missing).not.toHaveAttribute("open", "");
  const items = (await missing.locator("li").allTextContents()).map((text) => text.trim());
  expect(items.length).toBeGreaterThan(0);
  expect(new Set(items).size).toBe(items.length);
});

test("V2.3.3.5 FIX2 S-2/S-3/S-4: MY ROSTER shows ONE notice (retry + technical kept); rows show VERIFY and short STATUS labels only (synthetic)", async ({ page }) => {
  await fix2Stale(page);
  await v23Open(page);
  const section = rosterSection(page);
  await expect(rosterTable(page).locator("tbody tr.roster-row")).toHaveCount(5);
  await expect(section.locator(".notice")).toHaveCount(1);
  const notice = section.locator(".v231-analysis-failure");
  await expect(notice.locator("[data-roster-state='STALE']")).toHaveCount(1);
  await expect(notice).toContainText("TODAY shows VERIFY for every player: Today's lineup is not available; check in Yahoo.");
  await expect(notice.getByRole("button", { name: "RETRY LINEUP ANALYSIS" })).toBeVisible();
  await expect(notice.locator("summary", { hasText: "VIEW TECHNICAL DETAILS" })).toBeVisible();
  const rows = rosterTable(page).locator("tbody tr.roster-row");
  const today = await rows.evaluateAll((list) => list.map((r) => { const cell = (r.querySelectorAll("td")[1] as HTMLElement).cloneNode(true) as HTMLElement;
    cell.querySelectorAll(".sr-only").forEach((el) => el.remove()); return (cell.textContent ?? "").trim(); }));
  expect(today.every((text) => text === "VERIFY")).toBe(true);
  await expect(rows.first().locator("td").nth(1).locator("strong")).toHaveAttribute("title", "Today's lineup is not available; check in Yahoo.");
  const status = await rows.evaluateAll((list) => list.map((r) => { const cell = (r.querySelectorAll("td")[4] as HTMLElement).cloneNode(true) as HTMLElement;
    cell.querySelectorAll(".sr-only").forEach((el) => el.remove()); return (cell.textContent ?? "").trim(); }));
  expect(status.some((text) => /No Yahoo designation/.test(text))).toBe(false);
  expect(status.every((text) => text === "No designation" || /^Yahoo status \S+$/.test(text) || text === "Status unknown")).toBe(true);
  const designated = rows.locator("td[title='No Yahoo designation in the saved roster']");
  if (status.includes("No designation")) await expect(designated.first()).toContainText("No Yahoo designation in the saved roster");
});

// ---------------------------------------------------------------------------------------------------------------
// V2.3.3.5 Fix Round 3 (Data Quality Guardian DQ-3/DQ-5) — SYNTHETIC fixtures.
// ---------------------------------------------------------------------------------------------------------------
test("V2.3.3.5 FIX3 DQ-3: when the engine could not evaluate pairs the WAIVER card is MOVES NOT EVALUATED, never 'No move needed now' (synthetic)", async ({ page }) => {
  await fix2Stale(page);
  await v23Open(page);
  const card = v23Region(page, "TODAY'S ACTION CENTER").locator("article[data-kind='WAIVER MOVE']");
  await expect(card.getByRole("heading", { name: "MOVES NOT EVALUATED" })).toBeVisible();
  await expect(card).toHaveAttribute("data-readiness", "BLOCKED");
  await expect(card).toContainText("Next: Refresh Yahoo, then recheck Best Moves");
  await expect(card).not.toContainText(/HOLD ROSTER|No move needed now/);
});

test("V2.3.3.5 FIX3 DQ-5: each source shows its one-line backend detail and 'last saved import' for persisted evidence (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const detail = "NBA coverage PARTIAL: game logs missing for 3 rostered players on Dec 27, 2026.";
  await mock(page, { refreshFor: (method) => method === "GET" ? { status: 200, body: refreshStatus({ sources: [
    { source: "YAHOO", readiness: "CURRENT", last_success_at: "2026-12-26T11:35:00Z", last_success_source: "persisted_evidence", detail: null },
    { source: "NBA", readiness: "PARTIAL", last_success_at: "2026-12-26T11:40:00Z", last_success_source: "refresh_job", detail } ] }) } : null });
  await v23Open(page);
  const toolbar = page.getByTestId("refresh-toolbar");
  await expect(toolbar.locator(".v2335-source[data-source='YAHOO']")).toContainText("last saved import Dec 26, 2026, 3:35 AM PT");
  await expect(toolbar.locator(".v2335-source[data-source='NBA']")).toContainText("last refresh Dec 26, 2026, 3:40 AM PT");
  const line = toolbar.locator(".v2335-source[data-source='NBA'] .v2335-source-detail");
  await expect(line).toHaveText(detail);
  await expect(line).toBeVisible();
  await expect(toolbar.locator(".v2335-source[data-source='YAHOO'] .v2335-source-detail")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

// ---- V2.3.3.5 Fix Round 3b (independent QA QA-F1/QA-F2; ported from QA's PWQA-05/PWQA-06, QA files unedited). Synthetic. ----
test("V2.3.3.5 FIX3B QA-F1: roster-changed + lineup unavailable — no READY anywhere and the LINEUP card is BLOCKED (synthetic)", async ({ page }) => {
  await mock(page, { lineupFor: () => ({ status: 503, body: { detail: { code: "SYNTHETIC_503", message: "synthetic" } } }) });
  await v23Open(page);
  await rosterToggle(page).check();
  await expect(page.getByTestId("roster-changed-banner")).toBeVisible();
  await expect(page.locator('[data-readiness="READY"]')).toHaveCount(0);
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(0);
  await expect(actionCards(page).and(page.locator('[data-kind="WAIVER MOVE"]'))).toHaveAttribute("data-readiness", "BLOCKED");
  await expect(actionCards(page).and(page.locator('[data-kind="LINEUP"]'))).toHaveAttribute("data-readiness", "BLOCKED");
});

test("V2.3.3.5 FIX3B QA-F2: contradictory controls (available=true with enabled=false, or backup NOT_READY) keep provider refresh disabled (synthetic)", async ({ page }) => {
  let mode: "enabledFalse" | "backup" = "enabledFalse";
  const recorder = await mock(page, { refreshFor: (method) => method === "GET" ? { status: 200, body: refreshStatus({ controls: mode === "enabledFalse"
    ? { enabled: false, backup: { state: "READY", code: null, created_at: "2026-12-26T10:00:00Z", age_hours: 10 }, available: true, blocked_code: null, scopes: [] }
    : { enabled: true, backup: { state: "NOT_READY", code: "BACKUP_TOO_OLD", created_at: "2026-12-20T10:00:00Z", age_hours: 154 }, available: true, blocked_code: null, scopes: [] } }) }
    : undefined });
  await v23Open(page);
  for (const name of ["REFRESH EVERYTHING", "REFRESH YAHOO", "REFRESH NBA"]) await expect(refreshButton(page, name)).toBeDisabled();
  await expect(page.getByTestId("refresh-disabled-reason")).toHaveText("Refresh is not enabled on this server.");
  await expect(refreshButton(page, "RECALCULATE")).toBeEnabled();
  mode = "backup";
  await page.reload();
  for (const name of ["REFRESH EVERYTHING", "REFRESH YAHOO", "REFRESH NBA"]) await expect(refreshButton(page, name)).toBeDisabled();
  await expect(page.getByTestId("refresh-disabled-reason")).toHaveText("Refresh unavailable: the verified backup is too old. Run the backup readiness script again."); // FR1b: specific BACKUP_TOO_OLD text
  await expect(refreshButton(page, "RECALCULATE")).toBeEnabled();
  expect(recorder.refreshPosts).toEqual([]);
});

test("V2.3.3.5 FIX3B: after a refresh result is shown, disabled buttons are still described by the disabled reason (synthetic)", async ({ page }) => {
  await mock(page, { refreshFor: (method) => method === "POST" ? { status: 412, body: { detail: { code: "BACKUP_NOT_READY" } } } : undefined });
  await v23Open(page);
  await refreshButton(page, "REFRESH YAHOO").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  await expect(page.getByTestId("refresh-result")).toHaveText("Refresh unavailable: a verified database backup is required.");
  for (const name of ["REFRESH EVERYTHING", "REFRESH YAHOO", "REFRESH NBA"]) {
    const button = refreshButton(page, name);
    await expect(button).toBeDisabled();
    await expect(button).toHaveAttribute("aria-describedby", "v2335-refresh-disabled-reason");
    await expect(button).toHaveAccessibleDescription("Refresh unavailable: a verified database backup is required.");
  }
  await expect(page.locator("#v2335-refresh-disabled-reason")).toHaveCount(1);
});

// ---- V2.3.3.5 Fix Round 4 (DQ re-review R1..R3). Synthetic fixtures only. ----
test("V2.3.3.5 FIX4 R1/R3: Yahoo-check-required pairs show VERIFY IN YAHOO (card + header), never HOLD ROSTER / No move needed now (synthetic)", async ({ page }) => {
  const recorder = await mock(page, holdoverOptions());
  await v23Open(page);
  const card = actionCards(page).and(page.locator('[data-kind="WAIVER MOVE"]'));
  await expect(card.getByRole("heading", { name: "VERIFY IN YAHOO" })).toBeVisible();
  await expect(card).toHaveAttribute("data-readiness", "CONDITIONAL");
  await expect(card).toContainText("Verify transaction eligibility in Yahoo, then recheck Best Moves");
  await expect(card).not.toContainText(/HOLD ROSTER|No move needed now/);
  await expect(page.getByTestId("best-moves-notice")).toContainText(/^VERIFY IN YAHOO — /);
  // No waiver move is READY (the LINEUP card may legitimately be READY for verified lineup inputs).
  await expect(bestMoves(page).locator('[data-readiness="READY"]')).toHaveCount(0);
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(0);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
});

test("V2.3.3.5 FIX4 R2: a FAILED refresh never shows a backend 'No data was changed' sentence beside 'some data may have changed' (synthetic)", async ({ page }) => {
  await mock(page, { refreshFor: (method) => method === "POST" ? { status: 202, body: refreshStatus({ job: refreshJob("FAILED", {
    message: "Synthetic: NBA schedule failed. No data was changed.", stages: [STAGE("nba_schedule", "NBA schedule", "FAILED", "Synthetic NBA outage")] }) }) } : undefined });
  await v23Open(page);
  await refreshButton(page, "REFRESH NBA").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  const result = page.getByTestId("refresh-result");
  await expect(result).toContainText("Refresh failed — reload before relying on the data; each stage below says what was kept");
  await expect(result).toContainText("Synthetic: NBA schedule failed.");
  await expect(result).not.toContainText(/no data was changed/i);
  const progress = toolbar(page).locator("details.v2335-progress");
  await progress.locator("summary").click();
  await expect(progress).toContainText("NBA schedule: FAILED — Synthetic NBA outage");
});

// ---- V2.3.3.5A: owner session controls, owner/provider/backup codes, stale-roster rule (synthetic, desktop 1440x1000) ----------
const OWNER_SECRET = "synthetic-owner-secret-not-real-0000000000000000";
/** A stateful synthetic owner: GET refresh controls follow the session; POST unlocks only with OWNER_SECRET; DELETE locks. */
function ownerServer(initial: { authorized: boolean; configured?: boolean }) {
  const state = { authorized: initial.authorized, configured: initial.configured ?? true, unlockReply: null as null | { status: number; body: unknown } };
  const session = () => ({ configured: state.configured, authorized: state.authorized, insecure_preview: false });
  const controls = (over: Row = {}) => ({ enabled: true, backup: { state: "READY", code: null, created_at: "2026-12-26T10:00:00Z", age_hours: 10 },
    available: state.authorized, blocked_code: !state.configured ? "OWNER_AUTH_NOT_CONFIGURED" : state.authorized ? null : "OWNER_AUTH_REQUIRED",
    scopes: ["YAHOO_ONLY", "NBA_ONLY", "YAHOO_THEN_NBA"], owner_configured: state.configured, owner_authorized: state.authorized, ...over });
  const ownerFor = (method: string, body: Row | null) => {
    if (method === "GET") return { status: 200, body: session() };
    if (method === "POST") {
      if (state.unlockReply) return state.unlockReply;
      if (body?.secret !== OWNER_SECRET) return { status: 401, body: { detail: { code: "OWNER_AUTH_INVALID" } } };
      state.authorized = true;
      return { status: 200, body: session() };
    }
    state.authorized = false;
    return { status: 200, body: session() };
  };
  return { state, controls, ownerFor };
}
async function storageText(page: Page) {
  return page.evaluate(() => JSON.stringify({ ...window.localStorage }) + JSON.stringify({ ...window.sessionStorage }) + document.cookie);
}
function trackRequests(page: Page) {
  const nonGet: string[] = [];
  const origins: string[] = [];
  page.on("request", (request) => {
    if (!request.url().includes("/api/") || request.method() === "GET") return;
    nonGet.push(`${request.method()} ${new URL(request.url()).pathname}`);
    origins.push(request.headers()["origin"] ?? "");
  });
  return { nonGet, origins };
}
function expectedErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  // The browser itself logs "Failed to load resource" for the deliberate 401/403/429 replies; nothing else is allowed.
  page.on("console", (message) => { if (message.type() === "error" && !/Failed to load resource/.test(message.text())) errors.push(message.text()); });
  return errors;
}
const PROVIDER_BUTTONS = ["REFRESH EVERYTHING", "REFRESH YAHOO", "REFRESH NBA"];

test("V2.3.3.5A locked: unlock form + disabled refresh; keyboard unlock clears the input and enables refresh; lock re-locks (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const owner = ownerServer({ authorized: false });
  const errors = await collectErrors(page);
  const requests = trackRequests(page);
  const recorder = await mock(page, { ownerFor: owner.ownerFor, refreshFor: (method) => method === "GET" ? { status: 200, body: refreshStatus({ controls: owner.controls() }) } : undefined });
  await v23Open(page);
  const form = toolbar(page).getByRole("form", { name: "Unlock owner controls" });
  await expect(form).toBeVisible();
  for (const name of PROVIDER_BUTTONS) await expect(refreshButton(page, name)).toBeDisabled();
  await expect(refreshButton(page, "RECALCULATE")).toBeEnabled();
  await expect(page.getByTestId("refresh-disabled-reason")).toHaveText("Owner controls are locked. Unlock owner controls to refresh.");
  await expect(toolbar(page).getByRole("button", { name: "LOCK OWNER CONTROLS", exact: true })).toHaveCount(0);
  const input = form.getByLabel("Owner secret");
  await expect(input).toHaveAttribute("type", "password");
  await expect(form.getByRole("button", { name: "UNLOCK OWNER CONTROLS" })).toBeDisabled();
  // Keyboard only: focus, type, Enter.
  await input.focus();
  await page.keyboard.type(OWNER_SECRET);
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("owner-note")).toHaveText("Owner controls unlocked.");
  await expect(page.getByTestId("owner-note")).toHaveAttribute("class", /muted/);
  await expect(page.locator("#v2335-refresh-reason")).toHaveAttribute("aria-live", "polite");
  await expect(form).toHaveCount(0);
  for (const name of PROVIDER_BUTTONS) await expect(refreshButton(page, name)).toBeEnabled();
  await expect(page.getByTestId("refresh-disabled-reason")).toHaveCount(0);
  // The secret is never kept in the page, storage or cookies readable by script.
  expect(await storageText(page)).not.toContain(OWNER_SECRET);
  expect(await page.content()).not.toContain(OWNER_SECRET);
  // Lock again.
  await toolbar(page).getByRole("button", { name: "LOCK OWNER CONTROLS", exact: true }).click();
  await expect(page.getByTestId("owner-note")).toHaveText("Owner controls locked.");
  await expect(toolbar(page).getByRole("form", { name: "Unlock owner controls" })).toBeVisible();
  await expect(toolbar(page).getByLabel("Owner secret")).toHaveValue("");
  for (const name of PROVIDER_BUTTONS) await expect(refreshButton(page, name)).toBeDisabled();
  // Only the intended owner session writes; the browser sent this page's own Origin.
  expect(requests.nonGet).toEqual(["POST /api/v1/owner/session", "DELETE /api/v1/owner/session"]);
  expect(new Set(requests.origins)).toEqual(new Set(["http://127.0.0.1:5181"]));
  expect(recorder.refreshPosts).toEqual([]);
  const doc = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
  expect(doc.scroll).toBeLessThanOrEqual(doc.client);
  const results = await new AxeBuilder({ page }).include('[data-testid="refresh-toolbar"]').analyze();
  expect(results.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => v.id)).toEqual([]);
  expect(recorder.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("V2.3.3.5A unlock errors: wrong secret (401 OWNER_AUTH_INVALID), 429 rate limit and 403 origin are explained; input cleared; still locked (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const owner = ownerServer({ authorized: false });
  const errors = expectedErrors(page);
  const requests = trackRequests(page);
  await mock(page, { ownerFor: owner.ownerFor, refreshFor: (method) => method === "GET" ? { status: 200, body: refreshStatus({ controls: owner.controls() }) } : undefined });
  await v23Open(page);
  const input = toolbar(page).getByLabel("Owner secret");
  const submit = toolbar(page).getByRole("button", { name: "UNLOCK OWNER CONTROLS" });
  await input.fill("synthetic-wrong-secret");
  await submit.click();
  await expect(page.getByTestId("owner-error")).toHaveText("That owner secret was not accepted. Try again.");
  await expect(input).toHaveValue("");
  owner.state.unlockReply = { status: 429, body: { detail: { code: "OWNER_AUTH_RATE_LIMITED" } } };
  await input.fill("synthetic-wrong-secret");
  await submit.click();
  await expect(page.getByTestId("owner-error")).toHaveText("Too many unlock attempts. Wait 15 minutes, then try again.");
  await expect(page.getByTestId("owner-error")).toHaveAttribute("role", "alert");
  owner.state.unlockReply = { status: 403, body: { detail: { code: "OWNER_ORIGIN_REJECTED" } } };
  await input.fill(OWNER_SECRET);
  await submit.click();
  await expect(page.getByTestId("owner-error")).toContainText("did not come from the configured owner address");
  await expect(input).toHaveValue("");
  for (const name of PROVIDER_BUTTONS) await expect(refreshButton(page, name)).toBeDisabled();
  expect(requests.nonGet).toEqual(["POST /api/v1/owner/session", "POST /api/v1/owner/session", "POST /api/v1/owner/session"]);
  expect(errors).toEqual([]);
});

test("V2.3.3.5A refresh POST 401 OWNER_AUTH_REQUIRED shows the owner message and brings back the unlock form; 403 origin disables refresh (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const owner = ownerServer({ authorized: true });
  let postReply = { status: 401, body: { detail: { code: "OWNER_AUTH_REQUIRED" } } as unknown };
  const errors = expectedErrors(page);
  const requests = trackRequests(page);
  const recorder = await mock(page, { ownerFor: owner.ownerFor, refreshFor: (method) => {
    if (method === "POST") { if (postReply.status === 401) owner.state.authorized = false; return postReply; }
    return { status: 200, body: refreshStatus({ controls: owner.controls() }) };
  } });
  await v23Open(page);
  await expect(toolbar(page).getByRole("button", { name: "LOCK OWNER CONTROLS", exact: true })).toBeVisible();
  await refreshButton(page, "REFRESH YAHOO").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  const result = page.getByTestId("refresh-result");
  await expect(result).toContainText("Owner authorization is required — unlock owner controls, then try again. No data changed.");
  await expect(result).toContainText("(HTTP 401)");
  await expect(result).not.toContainText("Refresh complete");
  await expect(toolbar(page).getByRole("form", { name: "Unlock owner controls" })).toBeVisible();
  for (const name of PROVIDER_BUTTONS) await expect(refreshButton(page, name)).toBeDisabled();
  // Unlock, then a 403 origin rejection on the next start.
  await toolbar(page).getByLabel("Owner secret").fill(OWNER_SECRET);
  await toolbar(page).getByRole("button", { name: "UNLOCK OWNER CONTROLS" }).click();
  await expect(refreshButton(page, "REFRESH NBA")).toBeEnabled();
  postReply = { status: 403, body: { detail: { code: "OWNER_ORIGIN_REJECTED" } } };
  await refreshButton(page, "REFRESH NBA").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  await expect(result).toContainText("Request rejected: it did not come from the configured owner address.");
  for (const name of PROVIDER_BUTTONS) await expect(refreshButton(page, name)).toBeDisabled();
  expect(recorder.refreshPosts).toHaveLength(2);
  expect(requests.nonGet).toEqual(["POST /api/v1/matchup/refresh", "POST /api/v1/owner/session", "POST /api/v1/matchup/refresh"]);
  expect(await page.evaluate(() => window.sessionStorage.getItem("fbgm.matchup.refresh.v1"))).toBeNull();
  expect(recorder.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("V2.3.3.5A not configured (503 code) shows no unlock form; specific backup and provider codes are explained (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const owner = ownerServer({ authorized: false, configured: false });
  let backupCode: string | null = null;
  const errors = await collectErrors(page);
  await mock(page, { ownerFor: owner.ownerFor, refreshFor: (method) => {
    if (method === "POST") return { status: 202, body: refreshStatus({ job: refreshJob("FAILED", { message: null,
      stages: [{ ...STAGE("yahoo_rosters", "Yahoo rosters", "FAILED"), error_code: "PROVIDER_RATE_LIMITED" }] }) }) };
    return { status: 200, body: refreshStatus({ controls: backupCode
      ? owner.controls({ backup: { state: "NOT_READY", code: backupCode, created_at: null, age_hours: null }, available: false, blocked_code: backupCode })
      : owner.controls() }) };
  } });
  await v23Open(page);
  await expect(page.getByTestId("refresh-disabled-reason")).toHaveText("Owner controls are not configured on this server; refresh stays disabled.");
  await expect(toolbar(page).getByRole("form", { name: "Unlock owner controls" })).toHaveCount(0);
  await expect(toolbar(page).getByRole("button", { name: "LOCK OWNER CONTROLS", exact: true })).toHaveCount(0);
  for (const name of PROVIDER_BUTTONS) await expect(refreshButton(page, name)).toBeDisabled();
  backupCode = "BACKUP_CHECKSUM_MISMATCH";
  owner.state.configured = true;
  owner.state.authorized = true;
  await page.reload();
  await expect(page.getByTestId("refresh-disabled-reason")).toHaveText("Refresh unavailable: the backup file does not match its recorded checksum.");
  backupCode = null;
  await page.reload();
  await refreshButton(page, "REFRESH YAHOO").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  const result = page.getByTestId("refresh-result");
  await expect(result).toContainText("Refresh failed — reload before relying on the data; each stage below says what was kept");
  await expect(result).toContainText("The provider rate limit was reached (429); not restarted automatically");
  expect(errors).toEqual([]);
});

test("V2.3.3.5A stale roster: a completed refresh never clears the owner flag; it prompts and only the owner's confirmation clears it (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.addInitScript(([key]) => {
    if (!window.sessionStorage.getItem("seeded")) {
      window.localStorage.setItem(key, JSON.stringify({ flagged_at: "2026-12-25T10:00:00.000Z", roster_as_of: "2026-12-25T10:00:00.000Z" }));
      window.sessionStorage.setItem("seeded", "1");
    }
  }, [FLAG_KEY]);
  let verdict = "stale";
  const errors = await collectErrors(page);
  const requests = trackRequests(page);
  const recorder = await mock(page, {
    transactionsFor: (mode) => ({ status: 200, body: transactions(mode, {
      data_quality: { roster: { state: verdict, source: "Synthetic Yahoo rosters", as_of: "2026-12-26T14:00:00Z", detail: "Synthetic." } } }) }),
    refreshFor: (method, body) => {
      if (method !== "POST") return undefined;
      verdict = "available";  // the Yahoo roster stage re-imported and verified the roster
      return { status: 202, body: refreshStatus({ job: refreshJob("SUCCEEDED", { scope: body?.scope, client_request_id: body?.client_request_id,
        board_reload_recommended: true }) }) };
    },
  });
  await v23Open(page);
  const banner = page.getByTestId("roster-changed-banner");
  await expect(banner).toBeVisible();
  await expect(page.getByTestId("roster-reimport-prompt")).toHaveCount(0);
  const txBefore = recorder.transactionModes.length;
  await refreshButton(page, "REFRESH YAHOO").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  await expect(page.getByTestId("refresh-result")).toHaveText("Refresh complete");
  await expect.poll(() => recorder.transactionModes.length).toBeGreaterThan(txBefore);
  await expect(page.getByTestId("roster-reimport-prompt")).toContainText("Yahoo roster re-imported and verified — confirm roster matches Yahoo to clear");
  await page.waitForTimeout(600);
  await expect(banner).toBeVisible();
  await expect(rosterToggle(page)).toBeChecked();
  await expect(page.locator('[data-actionable="true"]')).toHaveCount(0);
  expect(await page.evaluate((key) => window.localStorage.getItem(key), FLAG_KEY)).not.toBeNull();
  // A reload (time passing) does not clear it either.
  await page.reload();
  await expect(banner).toBeVisible();
  await expect(page.getByTestId("roster-reimport-prompt")).toBeVisible();
  // Only the owner's explicit confirmation clears it.
  const toggle = page.getByTestId("roster-changed-toggle");
  await toggle.getByRole("button", { name: "I HAVE RECONCILED MY ROSTER" }).click();
  await toggle.getByRole("button", { name: "CONFIRM RECONCILIATION" }).click();
  await expect(banner).toHaveCount(0);
  await expect(page.getByTestId("roster-flag-cleared")).toContainText("you confirmed it matches Yahoo");
  expect(await page.evaluate((key) => window.localStorage.getItem(key), FLAG_KEY)).toBeNull();
  expect(requests.nonGet).toEqual(["POST /api/v1/matchup/refresh"]);
  const doc = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
  expect(doc.scroll).toBeLessThanOrEqual(doc.client);
  expect(recorder.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

// ---- V2.3.3.5A Fix Round 1 (frontend F1, F5, F7): ambiguous start, synthetic badge, no duplicate heavy analysis (synthetic) ----
for (const mode of ["no answer (network timeout)", "proxy 504"] as const) {
  test(`V2.3.3.5A FR1-F1 ${mode}: the page re-reads status, attaches to the server job with the same client_request_id and never re-POSTs (synthetic)`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    const errors = expectedErrors(page);
    let finished = false;
    const recorder = await mock(page, {
      refreshAbort: (method) => method === "POST" && mode === "no answer (network timeout)",
      refreshFor: (method) => {
        if (method === "POST") return { status: 504, body: { detail: "Synthetic gateway timeout" } };
        const id = recorder.refreshPosts[0]?.client_request_id;
        if (!id) return undefined;
        return { status: 200, body: refreshStatus({ job: finished
          ? refreshJob("SUCCEEDED", { client_request_id: id, board_reload_recommended: true })
          : refreshJob("RUNNING", { client_request_id: id }) }) };
      } });
    await v23Open(page);
    await refreshButton(page, "REFRESH NBA").click();
    await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
    const result = page.getByTestId("refresh-result");
    await expect(result).toContainText("Refreshing…");
    await expect(result).not.toContainText(/no data changed/i);
    for (const name of PROVIDER_BUTTONS) await expect(refreshButton(page, name)).toBeDisabled();
    const stored = JSON.parse(await page.evaluate(() => window.sessionStorage.getItem("fbgm.matchup.refresh.v1")) ?? "{}");
    expect(stored.client_request_id).toBe(recorder.refreshPosts[0].client_request_id);
    finished = true;
    await expect(result).toHaveText("Refresh complete", { timeout: 8000 });
    expect(recorder.refreshPosts).toHaveLength(1);
    expect(recorder.unexpected).toEqual([]);
    expect(errors).toEqual([]);
  });
}

test("V2.3.3.5A FR1-F1 no matching job: 'start not confirmed', never 'No data changed', CHECK REFRESH STATUS only reads, then attaches (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const errors = expectedErrors(page);
  const requests = trackRequests(page);
  let serverJob: Row | null = null;
  const recorder = await mock(page, { refreshFor: (method) => {
    if (method === "POST") return { status: 502, body: { detail: "Synthetic bad gateway" } };
    // An unrelated finished job (no client_request_id) must never be adopted as this start's outcome.
    return { status: 200, body: refreshStatus({ job: serverJob ?? refreshJob("SUCCEEDED", { client_request_id: null, job_id: "someone-else" }) }) };
  } });
  await v23Open(page);
  await refreshButton(page, "REFRESH YAHOO").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  const result = page.getByTestId("refresh-result");
  await expect(result).toHaveText("Refresh start not confirmed; no matching job found. Check status before trying again.");
  await expect(result).not.toContainText(/no data changed|Refresh complete/i);
  const check = page.getByTestId("check-refresh-status");
  await expect(check).toBeVisible();
  const getsBefore = recorder.refreshGets;
  await check.click();
  await expect.poll(() => recorder.refreshGets).toBeGreaterThan(getsBefore);
  await expect(result).toHaveText("Refresh start not confirmed; no matching job found. Check status before trying again.");
  serverJob = refreshJob("SUCCEEDED", { client_request_id: recorder.refreshPosts[0].client_request_id });
  await check.click();
  await expect(result).toHaveText("Refresh complete");
  await expect(check).toHaveCount(0);
  expect(recorder.refreshPosts).toHaveLength(1);
  expect(requests.nonGet).toEqual(["POST /api/v1/matchup/refresh"]);
  expect(errors).toEqual([]);
});

test("V2.3.3.5A FR1-F5: synthetic_providers=true shows the SYNTHETIC PROVIDER DATA badge; missing or false shows none (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  let synthetic: boolean | undefined;
  await mock(page, { refreshFor: (method) => method === "GET"
    ? { status: 200, body: refreshStatus({ controls: { ...(refreshStatus().controls as Row), ...(synthetic === undefined ? {} : { synthetic_providers: synthetic }) } }) }
    : undefined });
  await v23Open(page);
  await expect(toolbar(page)).toBeVisible();
  await expect(page.getByTestId("synthetic-badge")).toHaveCount(0);
  synthetic = false;
  await page.reload();
  await expect(toolbar(page).getByText("Yahoo", { exact: true })).toBeVisible();
  await expect(page.getByTestId("synthetic-badge")).toHaveCount(0);
  synthetic = true;
  await page.reload();
  const badge = page.getByTestId("synthetic-badge");
  await expect(badge).toHaveText("SYNTHETIC PROVIDER DATA — preview only; not real Yahoo/NBA data");
  await expect(badge).toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("V2.3.3.5A FR1-F7: after one completed refresh each heavy analysis endpoint is requested exactly once (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const recorder = await mock(page, { refreshFor: (method, body) => method === "POST"
    ? { status: 202, body: refreshStatus({ job: refreshJob("SUCCEEDED", { client_request_id: body?.client_request_id, board_reload_recommended: true }) }) }
    : undefined });
  await v23Open(page);
  await expect(region(page, "BEST MOVES THIS WEEK")).toBeVisible();
  await page.waitForLoadState("networkidle");
  const before = { plan: recorder.planCalls, tx: recorder.transactionModes.length, board: recorder.boardModes.length,
    scenarios: recorder.scenarioBatches.length, rosters: recorder.rosterCalls, lineups: recorder.lineupDates.length };
  await refreshButton(page, "REFRESH EVERYTHING").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  await expect(page.getByTestId("refresh-result")).toHaveText("Refresh complete");
  await expect(page.getByTestId("recalc-note")).toContainText("Recalculated from the refreshed data.");
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(1500);
  const delta = { plan: recorder.planCalls - before.plan, tx: recorder.transactionModes.length - before.tx,
    board: recorder.boardModes.length - before.board };
  expect(delta).toEqual({ plan: 1, tx: 1, board: 1 });
  // Scenario batches, rosters and per-date lineup reads are re-read at most as on the first load (no duplicate heavy work).
  const scenarioDelta = recorder.scenarioBatches.slice(before.scenarios);
  expect(new Set(scenarioDelta).size).toBe(scenarioDelta.length);
  expect(scenarioDelta.length).toBeLessThanOrEqual(before.scenarios);
  expect(recorder.rosterCalls - before.rosters).toBeLessThanOrEqual(before.rosters);
  const lineupDelta = recorder.lineupDates.slice(before.lineups);
  expect(new Set(lineupDelta).size).toBe(lineupDelta.length);
  expect(recorder.refreshPosts).toHaveLength(1);
  expect(recorder.unexpected).toEqual([]);
});

// ---- V2.3.3.5A Fix Round 1b: live backend backup-gate codes on POST 412 (synthetic) ----------------------------------------
for (const [code, expected] of [
  ["MANIFEST_MISSING", "Refresh unavailable: no verified backup manifest was found. Run the backup readiness script."],
  ["SOME_FUTURE_GATE_CODE", "Refresh unavailable: a verified database backup is required."],
] as const) {
  test(`V2.3.3.5A FR1B POST 412 ${code} shows the backup reason and keeps provider refresh blocked (synthetic)`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    const errors = expectedErrors(page);
    const recorder = await mock(page, { refreshFor: (method) => method === "POST" ? { status: 412, body: { detail: { code } } } : undefined });
    await v23Open(page);
    await refreshButton(page, "REFRESH YAHOO").click();
    await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
    const result = page.getByTestId("refresh-result");
    await expect(result).toHaveText(expected);
    await expect(result).not.toContainText(/\/|manifest\.json/);
    for (const name of PROVIDER_BUTTONS) await expect(refreshButton(page, name)).toBeDisabled();
    await expect(refreshButton(page, "RECALCULATE")).toBeEnabled();
    await expect(page.getByTestId("refresh-disabled-reason")).toContainText(expected);
    await expect(page.getByTestId("check-refresh-status")).toHaveCount(0);
    expect(recorder.refreshPosts).toHaveLength(1);
    expect(errors).toEqual([]);
  });
}

// ---- V2.3.3.5A Fix Round 1c: a POST 500 (or unmapped 503) is an ambiguous start: GET-only reconcile, one POST, no false claim ----
test("V2.3.3.5A FR1C POST 500 reconciles by status: attaches to the job with the same client_request_id, exactly one POST, never 'No data changed' (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const errors = expectedErrors(page);
  const requests = trackRequests(page);
  const recorder = await mock(page, { refreshFor: (method) => {
    if (method === "POST") return { status: 500, body: { detail: "Synthetic internal error" } };
    const id = recorder.refreshPosts[0]?.client_request_id;
    return id ? { status: 200, body: refreshStatus({ job: refreshJob("SUCCEEDED", { client_request_id: id }) }) } : undefined;
  } });
  await v23Open(page);
  await refreshButton(page, "REFRESH NBA").click();
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  const result = page.getByTestId("refresh-result");
  await expect(result).toHaveText("Refresh complete");
  await expect(result).not.toContainText(/no data changed/i);
  await page.waitForTimeout(500);
  expect(recorder.refreshPosts).toHaveLength(1);
  expect(requests.nonGet).toEqual(["POST /api/v1/matchup/refresh"]);
  expect(errors).toEqual([]);
});

// ---- V2.3.3.5A Personal-Use Access (PERSONAL_PRIVATE): no login/unlock/secret; all four controls operate; denied devices ----
const PRIVATE_DENIED = "Refresh is available only from your private devices (this device is not on the allowed list). No data changed.";
const ACCESS_WORDING = /unlock|owner|secret|password|sign in|log in/i;
const privateSession = (authorized: boolean) => ({ configured: true, authorized, insecure_preview: false, access_mode: "PERSONAL_PRIVATE" });
const privateControls = (over: Row = {}) => ({ ...(refreshStatus().controls as Row), access_mode: "PERSONAL_PRIVATE", ...over });
async function expectNoAccessPrompt(page: Page) {
  await expect(toolbar(page).getByRole("form", { name: "Unlock owner controls" })).toHaveCount(0);
  await expect(page.locator("input[type=password]")).toHaveCount(0);
  await expect(toolbar(page).getByRole("button", { name: /LOCK OWNER CONTROLS|UNLOCK/ })).toHaveCount(0);
  await expect(toolbar(page)).not.toContainText(ACCESS_WORDING);
}

test("V2.3.3.5A PA private mode: no login/unlock/secret; YAHOO, NBA and EVERYTHING (confirm + progress) operate; RECALCULATE sends nothing; axe-clean (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const errors = await collectErrors(page);
  const requests = trackRequests(page);
  let job: Row | null = null;
  let pendingFinish = false;
  const recorder = await mock(page, {
    ownerFor: (method) => method === "GET" ? { status: 200, body: privateSession(true) } : { status: 409, body: { detail: { code: "OWNER_SESSION_DISABLED" } } },
    refreshFor: (method, body) => {
      if (method === "POST") {
        const everything = body?.scope === "YAHOO_THEN_NBA";
        job = refreshJob(everything ? "RUNNING" : "SUCCEEDED", { scope: body?.scope, client_request_id: body?.client_request_id });
        pendingFinish = everything;
        return { status: 202, body: refreshStatus({ controls: privateControls(), job }) };
      }
      if (job && pendingFinish && job.state === "RUNNING") {
        const running = job;
        job = refreshJob("SUCCEEDED", { scope: running.scope, client_request_id: running.client_request_id });
        pendingFinish = false;
        return { status: 200, body: refreshStatus({ controls: privateControls(), job: running }) };
      }
      return { status: 200, body: refreshStatus({ controls: privateControls(), job }) };
    } });
  await v23Open(page);
  await expectNoAccessPrompt(page);
  for (const name of [...PROVIDER_BUTTONS, "RECALCULATE"]) await expect(refreshButton(page, name)).toBeEnabled();
  await expect(page.getByTestId("refresh-disabled-reason")).toHaveCount(0);
  const result = page.getByTestId("refresh-result");
  for (const [name, count] of [["REFRESH YAHOO", 1], ["REFRESH NBA", 2]] as const) {
    await refreshButton(page, name).click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
    await expect.poll(() => recorder.refreshPosts.length).toBe(count);
    await expect(result).toHaveText("Refresh complete");
  }
  // REFRESH EVERYTHING: confirmation, then visible progress, then the result.
  await refreshButton(page, "REFRESH EVERYTHING").click();
  await expect(page.getByRole("dialog")).toHaveAccessibleName(/everything/i);
  await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
  await expect(result).toContainText("Refreshing…");
  for (const name of PROVIDER_BUTTONS) await expect(refreshButton(page, name)).toBeDisabled();
  await expect(result).toHaveText("Refresh complete", { timeout: 15_000 });
  expect(recorder.refreshPosts.map((post) => post.scope)).toEqual(["YAHOO_ONLY", "NBA_ONLY", "YAHOO_THEN_NBA"]);
  // RECALCULATE is provider-free: no write of any kind.
  const before = requests.nonGet.length;
  await refreshButton(page, "RECALCULATE").click();
  await expect(page.getByTestId("recalc-note")).toContainText("no provider was contacted");
  await page.waitForTimeout(300);
  expect(requests.nonGet.length).toBe(before);
  expect(requests.nonGet).toEqual(Array(3).fill("POST /api/v1/matchup/refresh"));
  expect(recorder.ownerCalls.every((method) => method === "GET")).toBe(true);
  await expectNoAccessPrompt(page);
  const doc = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
  expect(doc.scroll).toBeLessThanOrEqual(doc.client);
  const results = await new AxeBuilder({ page }).include('[data-testid="refresh-toolbar"]').analyze();
  expect(results.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => v.id)).toEqual([]);
  // Role/label checks for the private-mode toolbar.
  await expect(toolbar(page).getByRole("group", { name: "Refresh controls" })).toBeVisible();
  await expect(page.locator("#v2335-refresh-reason")).toHaveAttribute("aria-live", "polite");
  expect(recorder.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

test("V2.3.3.5A PA private mode, denied device: one denied line, provider buttons disabled, RECALCULATE works, no POST, no secret input (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const errors = await collectErrors(page);
  const requests = trackRequests(page);
  const recorder = await mock(page, {
    ownerFor: (method) => method === "GET" ? { status: 200, body: privateSession(false) } : undefined,
    refreshFor: (method) => method === "GET" ? { status: 200, body: refreshStatus({ controls: privateControls({ owner_authorized: false, available: false,
      blocked_code: "PRIVATE_ACCESS_DENIED" }) }) } : undefined });
  await v23Open(page);
  await expect(page.getByTestId("refresh-disabled-reason")).toHaveText(PRIVATE_DENIED);
  for (const name of PROVIDER_BUTTONS) {
    await expect(refreshButton(page, name)).toBeDisabled();
    await expect(refreshButton(page, name)).toHaveAttribute("aria-describedby", "v2335-refresh-disabled-reason");
  }
  await expect(refreshButton(page, "RECALCULATE")).toBeEnabled();
  await expectNoAccessPrompt(page);
  await refreshButton(page, "REFRESH EVERYTHING").click({ force: true });
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await refreshButton(page, "RECALCULATE").click();
  await expect(page.getByTestId("recalc-note")).toContainText("no provider was contacted");
  await page.waitForTimeout(300);
  expect(requests.nonGet).toEqual([]);
  expect(recorder.refreshPosts).toEqual([]);
  const doc = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
  expect(doc.scroll).toBeLessThanOrEqual(doc.client);
  const results = await new AxeBuilder({ page }).include('[data-testid="refresh-toolbar"]').analyze();
  expect(results.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => v.id)).toEqual([]);
  expect(recorder.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});

for (const [status, code, expected] of [
  [403, "PRIVATE_ACCESS_DENIED", PRIVATE_DENIED],
  [403, "PRIVATE_ACCESS_UNVERIFIED", "Refresh is unavailable: this device's private network address could not be verified. No data changed."],
  [503, "PRIVATE_ACCESS_NOT_CONFIGURED", "Private-device refresh is not configured on this server; refresh stays disabled."],
  [403, "OWNER_ORIGIN_REJECTED", "Request rejected: it did not come from the app's configured address. Open the app from its configured URL. No data changed."],
] as const) {
  test(`V2.3.3.5A PA private mode: a POST ${status} ${code} is definitive — its text, provider buttons blocked, exactly one POST, no owner wording (synthetic)`, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 1000 });
    const errors = expectedErrors(page);
    const requests = trackRequests(page);
    const recorder = await mock(page, {
      ownerFor: (method) => method === "GET" ? { status: 200, body: privateSession(true) } : undefined,
      refreshFor: (method) => method === "POST" ? { status, body: { detail: { code } } } : { status: 200, body: refreshStatus({ controls: privateControls() }) } });
    await v23Open(page);
    await refreshButton(page, "REFRESH YAHOO").click();
    await page.getByRole("dialog").getByRole("button", { name: "START REFRESH" }).click();
    await expect(page.getByTestId("refresh-result")).toHaveText(expected);
    for (const name of PROVIDER_BUTTONS) await expect(refreshButton(page, name)).toBeDisabled();
    await expect(page.getByTestId("check-refresh-status")).toHaveCount(0);
    await expectNoAccessPrompt(page);
    await page.waitForTimeout(500);
    expect(recorder.refreshPosts).toHaveLength(1);
    expect(requests.nonGet).toEqual(["POST /api/v1/matchup/refresh"]);
    expect(errors).toEqual([]);
  });
}

test("V2.3.3.5A PA private mode: the roster-changed banner says 'Yahoo-only refresh' with no owner wording (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  const errors = await collectErrors(page);
  const recorder = await mock(page, {
    ownerFor: (method) => method === "GET" ? { status: 200, body: privateSession(true) } : undefined,
    refreshFor: (method) => method === "GET" ? { status: 200, body: refreshStatus({ controls: privateControls() }) } : undefined });
  await v23Open(page);
  await expect(refreshButton(page, "REFRESH YAHOO")).toBeEnabled();
  await rosterToggle(page).check();
  const banner = page.getByTestId("roster-changed-banner");
  await expect(banner).toContainText("Source to refresh: Yahoo roster (Yahoo-only refresh).");
  await expect(banner).not.toContainText(/owner-authorized/i);
  // The STALE ROSTER row unblock text (VIEW ALL OPPORTUNITIES) has no owner wording either.
  await openAdvanced(page);
  await page.locator("details.v23-all-opportunities > summary").click();
  await expect(page.locator("main")).toContainText("Reconcile your roster (Yahoo-only roster refresh, or I HAVE RECONCILED MY ROSTER).");
  await expect(page.locator("main")).not.toContainText(/owner-authorized/i);
  await expectNoAccessPrompt(page);
  expect(recorder.refreshPosts).toEqual([]);
  expect(recorder.unexpected).toEqual([]);
  expect(errors).toEqual([]);
});
