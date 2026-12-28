// SYNTHETIC FIXTURES ONLY: every API response below is fabricated test data served through page.route.
// No real league, roster, schedule or provider data is used, and no request leaves the browser.
import { expect, test, type Page, type Route } from "@playwright/test";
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
      detail: "Synthetic: current rolling priority and transaction evidence are unverified." } },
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
};
type Recorder = { lineupDates: string[]; methods: string[]; unexpected: string[]; transactionModes: string[]; scenarios: string[];
  scenarioBatches: string[]; events: string[]; boardModes: string[]; replacementCalls: string[]; activations: string[] };

async function mock(page: Page, options: Options = {}): Promise<Recorder> {
  const recorder: Recorder = { lineupDates: [], methods: [], unexpected: [], transactionModes: [], scenarios: [], scenarioBatches: [], events: [],
    boardModes: [], replacementCalls: [], activations: [] };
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
    if (url.pathname === `/api/v1/leagues/${LEAGUE}/teams/${TEAM}/lineup/plan`) return json(200, plan());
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
    if (url.pathname === "/api/v1/rosters") return json(200, rosters);
    recorder.unexpected.push(`${request.method()} ${url.pathname}`);
    return json(404, { detail: "Synthetic fixture: unexpected request" });
  });
  return recorder;
}

const region = (page: Page, name: string) => page.getByRole("region", { name, exact: true });

// V1 assertions live inside the collapsed ADVANCED DETAILS disclosure, so V1 tests expand it first.
async function open(page: Page, { advanced = true }: { advanced?: boolean } = {}) {
  await page.clock.setFixedTime(new Date("2026-12-26T20:00:00Z"));
  await page.goto("/matchup");
  await expect(page.getByRole("heading", { level: 1, name: "WEEKLY POINTS MAXIMIZER" })).toBeVisible();
  if (advanced) await page.getByText("ADVANCED DETAILS", { exact: true }).click();
}

test("full EXACT render shows every section with honest labels (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await open(page);
  for (const name of ["Daily overview", "My daily lineup", "Today's games", "Decision support", "Matchup", "Upcoming schedule", "Data quality"]) {
    await expect(page.getByRole("heading", { level: 2, name, exact: true })).toBeVisible();
  }
  await expect(page.getByText("Configured analysis team — ownership not verified.")).toBeVisible();
  await expect(region(page, "Daily overview")).not.toContainText("Yahoo authenticated ownership is not verified");
  await expect(region(page, "Daily overview").getByText("EXACT — every input verified for this date")).toBeVisible();
  await expect(page.getByText("CURRENT SAVED LINEUP", { exact: true })).toBeVisible();
  await expect(page.getByText("RECOMMENDED LINEUP", { exact: true })).toBeVisible();
  await expect(page.getByText("conditional, not executed (executable=false)", { exact: false })).toBeVisible();
  const table = page.getByRole("table", { name: /My daily lineup/ });
  await expect(table.getByRole("columnheader", { name: /Saved Yahoo slot \(as of roster import Dec 26, 2026/ })).toBeVisible();
  const guard = table.getByRole("row", { name: /Synthetic Guard/ });
  await expect(guard).toContainText("BN");  // saved Yahoo slot
  await expect(guard).toContainText("PG");  // recommended slot
  await expect(guard).toContainText("vs LAL · 7:00 pm ET");
  await expect(guard).toContainText("SYN");
  await expect(table.getByRole("row", { name: /Synthetic Wing/ })).toContainText("@ BOS");
  await expect(page.getByRole("columnheader", { name: /Historical FP\/G \(historical, not a projection\)/ })).toBeVisible();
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
  const table = page.getByRole("table", { name: /My daily lineup/ });
  const resting = table.getByRole("row", { name: /Synthetic Resting Center/ });
  const unknown = table.getByRole("row", { name: /Synthetic Unknown Forward/ });
  await expect(resting).toContainText("VERIFIED ZERO GAMES");
  await expect(resting).toContainText("No game (verified)");
  await expect(unknown).toContainText("SCHEDULE UNKNOWN");
  await expect(unknown).not.toContainText("VERIFIED ZERO");
  await expect(unknown).toContainText("Not in roster import");
  await expect(unknown).toContainText("Status unknown");
  const finished = table.getByRole("row", { name: /Synthetic Finished Big/ });
  await expect(finished).toContainText("GAME COMPLETED (no remaining games)");
  await expect(finished).toContainText("vs IND · Final");
  await expect(finished).not.toContainText("ZERO");
  const games = region(page, "Today's games");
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
  const guard = page.getByRole("table", { name: /My daily lineup/ }).getByRole("row", { name: /Synthetic Guard/ });
  await expect(guard).toContainText("Game details not provided by this API version");
  await expect(guard).toContainText("Unknown");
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
  await expect(page.getByRole("table", { name: /My daily lineup/ })).toBeVisible();
  expect(recorder.lineupDates).toEqual([TODAY, TODAY]);
});

test("date navigation requests the new date and respects the analysis window (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await open(page);
  await expect(page.getByRole("table", { name: /My daily lineup/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Previous day" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Today", exact: true })).toBeDisabled();
  await expect(page.getByRole("heading", { level: 2, name: "Today's games", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Next day" }).click();
  await expect(page.getByRole("table", { name: /My daily lineup for Sun, Dec 27, 2026/ })).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "Games on Sun, Dec 27, 2026", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "Today's games", exact: true })).toHaveCount(0);
  expect(recorder.lineupDates).toContain("2026-12-27");
  await page.getByLabel("Fantasy date (Pacific)").fill("2027-01-08");
  await expect(page.getByRole("table", { name: /My daily lineup for Fri, Jan 8, 2027/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Next day" })).toBeDisabled();
  await page.getByLabel("Fantasy date (Pacific)").fill("");
  await expect(page.getByRole("alert").filter({ hasText: "Enter a fantasy date (Pacific) from 2026-12-26 through 2027-01-08" })).toBeVisible();
  await page.getByRole("button", { name: "Today", exact: true }).click();
  await expect(page.getByRole("table", { name: /My daily lineup for Sat, Dec 26, 2026/ })).toBeVisible();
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
  await expect(page.getByRole("table", { name: /My daily lineup for Sun, Dec 27, 2026/ })).toBeVisible();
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

// V2.1: section 1 is the unified BEST ADD/DROP OPPORTUNITIES table; backend MoveCards stay below it as evidence.
const bestMoves = (page: Page) => region(page, "1 · BEST ADD/DROP OPPORTUNITIES");
const windowGroup = (page: Page) => page.getByRole("radiogroup", { name: "Analysis window" });
const opportunityTable = (page: Page) => bestMoves(page).getByRole("table", { name: /^Best add\/drop opportunities/ });
const categoryRows = (page: Page, category: "A" | "B" | "C") => opportunityTable(page).locator(`tbody tr[data-category="${category}"]`);
const moveCards = (page: Page) => bestMoves(page).getByRole("article");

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
  await expect(second).toContainText("POINTS GAIN NOT YET ESTIMABLE");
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
  await expect(categoryRows(page, "A")).toHaveCount(2);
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
  const section = region(page, "2 · MY ROSTER AND DAILY LINEUP");
  const table = section.getByRole("table", { name: /My roster and lineup/ });
  // V2.2: one consolidated roster and lineup table (uppercase owner columns); backend moves live in the row details.
  for (const name of ["PLAYER", "POSITION", "SAVED SLOT", "RECOMMENDED SLOT", "GAME TODAY", "NEXT GAME", "FP\\/G \\(current season\\)", "USABLE STARTS",
    "IL STATUS", "PROTECTION", "RECOMMENDED ACTION"]) {
    await expect(table.getByRole("columnheader", { name: new RegExp(`^${name}`) })).toBeVisible();
  }
  const guard = table.getByRole("row", { name: /Synthetic Guard/ }).first();
  await expect(guard).toContainText("BN");
  await expect(guard).toContainText("PG");
  await expect(guard).toContainText("START");
  const resting = table.getByRole("row", { name: /Synthetic Resting Center/ }).first();
  await expect(resting).toContainText("REVIEW DROP — top move adds Synthetic Sharpshooter");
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
  await open(page, { advanced: false });
  const section = region(page, "4 · WEEKLY POINTS OPPORTUNITIES");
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

test("V2 ADVANCED DETAILS is collapsed by default and holds the V1 daily detail (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page, { advanced: false });
  const details = page.locator("details.matchup-advanced");
  await expect(details).not.toHaveAttribute("open", "");
  await expect(page.getByRole("heading", { level: 2, name: "Daily overview", exact: true })).toBeHidden();
  await page.getByText("ADVANCED DETAILS", { exact: true }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Daily overview", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "Data quality", exact: true })).toBeVisible();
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
  await open(page, { advanced: false });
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
  await expect(region(page, "4 · WEEKLY POINTS OPPORTUNITIES")).toContainText("Scheduled games");
  await expect(bestMoves(page).locator(".wpm-no-move")).toHaveAttribute("data-reason", "API_FAILED");
});

test("V2 axe finds no serious or critical violations with details expanded (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page, { advanced: true });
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
  await expect(moveCards(page)).toHaveCount(5);
  expect(recorder.events).toEqual([
    "transactions-requested:this_week", "transactions-served:this_week", "scenarios:this_week",
    "transactions-requested:next_7_days", "transactions-served:next_7_days", "scenarios:next_7_days",
  ]);
  expect(recorder.unexpected).toEqual([]);
});

test("r2 scenario batch failure leaves every card NOT VERIFIED and the page working (synthetic)", async ({ page }) => {
  await mock(page, { scenarioBatchStatus: 503 });
  await open(page, { advanced: false });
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

test("r2 D-06: the roster table fits 1440px without clipping Recommended action (synthetic)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 });
  await mock(page);
  await open(page, { advanced: false });
  const table = page.getByRole("table", { name: /My roster and lineup/ });
  await expect(table).toBeVisible();
  const scroll = table.locator("xpath=..");
  const { scrollWidth, clientWidth } = await scroll.evaluate((node) => ({ scrollWidth: node.scrollWidth, clientWidth: node.clientWidth }));
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
  const header = table.getByRole("columnheader", { name: /^RECOMMENDED ACTION/ });
  const box = await header.boundingBox();
  const container = await scroll.boundingBox();
  expect(box && container && box.x + box.width <= container.x + container.width + 1).toBeTruthy();
});

// ---- r3: failed scenario reads can be retried; successes are re-read when the horizon's moves reload ----------

test("r3 a failed scenario batch is not cached: RETRY LINEUP SCENARIO re-reads it (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { scenarioBatchStatus: (call) => (call === 1 ? 503 : 200) });
  await open(page, { advanced: false });
  await expect(moveCards(page)).toHaveCount(5);
  await expect(moveCards(page).nth(0)).toContainText("USABLE STARTS NOT VERIFIED");
  await expect(categoryRows(page, "A")).toHaveCount(0);
  await page.getByRole("button", { name: "RETRY LINEUP SCENARIO" }).click();
  await expect.poll(() => recorder.scenarioBatches.length).toBe(2);
  await expect(moveCards(page).nth(0)).not.toContainText("USABLE STARTS NOT VERIFIED");
  await expect(categoryRows(page, "A")).toHaveCount(5);
  await expect(page.getByRole("button", { name: "RETRY LINEUP SCENARIO" })).toHaveCount(0);
  expect(recorder.scenarioBatches[1]).toBe(recorder.scenarioBatches[0]);
  expect(recorder.unexpected).toEqual([]);
});

// V2.1 r2 D-02: a successful transactions read is reused per waiver mode for the page session, so re-selecting a horizon
// no longer re-reads its moves; failed scenario reads are still never cached and are re-read on re-select.
test("r3 re-selecting a horizon re-reads only failed scenarios and reuses its session transactions (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { scenarioBatchStatus: (call) => (call === 1 ? 503 : 200) });
  await open(page, { advanced: false });
  await expect.poll(() => recorder.scenarioBatches.length).toBe(1);
  await expect(moveCards(page).nth(0)).toContainText("USABLE STARTS NOT VERIFIED");
  const horizon = windowGroup(page);
  await horizon.getByRole("radio", { name: "NEXT 7 DAYS" }).check();
  await expect.poll(() => recorder.scenarioBatches.length).toBe(2);
  await horizon.getByRole("radio", { name: "REST OF WEEK" }).check();
  await expect.poll(() => recorder.scenarioBatches.length).toBe(3);
  await expect(moveCards(page).nth(0)).not.toContainText("USABLE STARTS NOT VERIFIED");
  await expect(categoryRows(page, "A")).toHaveCount(5);
  await horizon.getByRole("radio", { name: "NEXT 7 DAYS" }).check();
  await expect(categoryRows(page, "A")).toHaveCount(5);
  await expect(opportunityTable(page)).toHaveAccessibleName(/NEXT 7 DAYS/);
  await expect(page.locator(".matchup-horizon")).toContainText("reused for this waiver mode this session");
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
  await open(page, { advanced: false });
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
  await expect(a).toHaveCount(5);
  await expect(a.nth(0)).toContainText("A1");
  await expect(a.nth(0)).toContainText("Synthetic Sharpshooter");
  await expect(a.nth(0)).toContainText("ACTIONABLE — ADD");
  await expect(a.nth(0)).toContainText("+12.5 Yahoo FP");
  await expect(a.nth(0)).toContainText("HISTORICAL-RATE SCENARIO ESTIMATE");
  await expect(a.nth(0)).toContainText("+1 (10 → 11)");
  await expect(a.nth(1)).toContainText("Synthetic Comeback Guard");
  await expect(a.nth(1)).toContainText("NOT ESTIMABLE");
  await expect(a.nth(1)).not.toContainText("Yahoo FP");
  await expect(bestMoves(page).locator(".wpm-no-move")).toHaveCount(0);
  await expect(categoryRows(page, "B").filter({ hasText: "Synthetic Board Prospect" })).toContainText("POTENTIAL TARGET — WATCH");
  const ranks = await opportunityTable(page).locator("tbody tr[data-category]").evaluateAll((rows) => rows.map((row) => row.getAttribute("data-category")));
  expect(ranks.join("")).toMatch(/^A+B+C*$/);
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
    await expect(categoryRows(page, "A")).toHaveCount(5);
    await windowGroup(page).getByRole("radio", { name }).check();
    await expect(page.locator(".matchup-horizon")).toContainText(`${name} — SINGLE PACIFIC DATE — not the Yahoo matchup week`);
    await expect(bestMoves(page).locator(".wpm-timing")).toContainText(TIMING_TEXT);
    await expect.poll(() => recorder.scenarioBatches.some((batch) => batch.endsWith(`:${name.toLowerCase()}`))).toBe(true);
    // Daily windows never yield an actionable row or card.
    await expect(categoryRows(page, "A")).toHaveCount(0);
    await expect(categoryRows(page, "B").first()).toContainText(TIMING_TEXT);
    await expect(moveCards(page).first()).toContainText(`NOT ACTIONABLE — ${TIMING_TEXT}`);
    // V2.2: the consolidated roster table carries the selected Pacific date (the separate daily table was removed).
    await expect(region(page, "2 · MY ROSTER AND DAILY LINEUP").getByRole("table", { name: /My roster and lineup/ }))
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
  await open(page, { advanced: false });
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
  await open(page, { advanced: false });
  const section = region(page, "3 · COMPARE A PLAYER");
  await expect(categoryRows(page, "A")).toHaveCount(5);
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
  const section = region(page, "2 · MY ROSTER AND DAILY LINEUP");
  await expect(section).toContainText("LINEUP RECOMMENDATION UNAVAILABLE");
  const daily = section.getByRole("table", { name: /My roster and lineup/ });
  const guard = daily.getByRole("row", { name: /Synthetic Guard/ }).first();
  // RECOMMENDED SLOT (third data cell) and RECOMMENDED ACTION never give a slot or a start/bench answer.
  await expect(guard.locator("td").nth(2)).toHaveText("UNAVAILABLE");
  await expect(guard.locator("td").nth(9)).toHaveText("LINEUP RECOMMENDATION UNAVAILABLE");
});

test("V2.1 axe: conflict snapshot with comparison open has no serious or critical violations (synthetic)", async ({ page }) => {
  await mock(page, conflictOptions());
  await open(page, { advanced: false });
  await expect(categoryRows(page, "C")).toHaveCount(2);
  await region(page, "3 · COMPARE A PLAYER").getByLabel("Roster player to compare").selectOption({ label: "Synthetic Resting Center" });
  await expect(region(page, "3 · COMPARE A PLAYER").getByRole("table", { name: /Compare a player/ })).toBeVisible();
  const results = await new AxeBuilder({ page }).analyze();
  const serious = results.violations.filter((violation) => violation.impact === "serious" || violation.impact === "critical");
  expect(serious.map((violation) => `${violation.id}: ${violation.help}`), JSON.stringify(serious.map((v) => v.nodes.map((n) => [n.target, n.failureSummary])))).toEqual([]);
});

// ---- V2.1 fix round r2 (synthetic) -----------------------------------------------------------------------------

test("V2.1 r2 F1: while the lineup check is pending nothing is ACTIONABLE (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { scenarioDelayMs: 2500 });
  await open(page, { advanced: false });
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
  await expect(categoryRows(page, "A")).toHaveCount(5, { timeout: 10000 });
  await expect(categoryRows(page, "A").first()).toContainText("ACTIONABLE — ADD");
});

test("V2.1 r2 F2: transactions without roster_capacity never yield an actionable card (synthetic)", async ({ page }) => {
  await mock(page, { transactionsFor: (mode) => ({ status: 200, body: transactions(mode, { roster_capacity: undefined }) }) });
  await open(page, { advanced: false });
  await expect(moveCards(page)).toHaveCount(5);
  await expect.poll(() => moveCards(page).evaluateAll((cards) => cards.map((card) => card.getAttribute("data-actionable"))))
    .toEqual(["false", "false", "false", "false", "false"]);
  await expect(categoryRows(page, "A")).toHaveCount(0);
});

test("V2.1 r2 F5: a watch (B) row whose drop is PROTECTED says so (synthetic)", async ({ page }) => {
  await mock(page);
  await open(page, { advanced: false });
  await expect(categoryRows(page, "A")).toHaveCount(5);
  await page.getByRole("table", { name: /My roster and lineup/ })
    .getByRole("combobox", { name: "Protection for Synthetic Unknown Forward" }).selectOption("PROTECTED");
  await expect(categoryRows(page, "B").filter({ hasText: "Synthetic Watch Wing" })).toContainText("drop is PROTECTED");
});

test("V2.1 r2 F4: COMPARE rows show timing on a daily window and the protected-drop blocker (synthetic)", async ({ page }) => {
  await mock(page, { replacementsFor: (dropId, mode) => ({ status: 200, body: replacementPayload(dropId, mode, dropId === 101 ? {
    candidates: [boardCandidate(201, "Synthetic Compare Target", { recommended_action: "ADD", verdict: "SUPPORTED_ADD" })] } : {}) }) });
  await open(page, { advanced: false });
  await expect(categoryRows(page, "A")).toHaveCount(5);
  await windowGroup(page).getByRole("radio", { name: "TODAY" }).check();
  const section = region(page, "3 · COMPARE A PLAYER");
  await section.getByLabel("Roster player to compare").selectOption({ label: "Synthetic Guard" });
  const row = section.getByRole("table", { name: /Compare a player/ }).getByRole("row", { name: /Synthetic Compare Target/ });
  await expect(row).toContainText(`ADD — ${TIMING_TEXT}`);
  await page.getByRole("table", { name: /My roster and lineup/ }).getByRole("combobox", { name: "Protection for Synthetic Guard" }).selectOption("PROTECTED");
  await expect(row).toContainText("ADD — BLOCKED: PROTECTED DROP");
});

test("V2.1 r2 F4: COMPARE rows show the roster-capacity blocker when the gate is closed (synthetic)", async ({ page }) => {
  await mock(page, conflictOptions());
  await open(page, { advanced: false });
  const section = region(page, "3 · COMPARE A PLAYER");
  await section.getByLabel("Roster player to compare").selectOption({ label: "Synthetic Resting Center" });
  const row = section.getByRole("table", { name: /Compare a player/ }).getByRole("row", { name: /Synthetic Stream Target/ });
  await expect(row).toContainText("STREAM — BLOCKED: ROSTER LEGALITY");
  // r2 F3: the blocked per-drop headline is never presented as advice.
  await expect(categoryRows(page, "C").first()).toContainText("Per-drop summary (blocked by roster legality):");
});

test("V2.1 r2 D-01: COMPARE shares the in-flight replacements read of a drop candidate (synthetic)", async ({ page }) => {
  const recorder = await mock(page, { replacementsDelayMs: 1500 });
  await open(page, { advanced: false });
  await expect.poll(() => recorder.replacementCalls).toContain("103:this_week");
  await region(page, "3 · COMPARE A PLAYER").getByLabel("Roster player to compare").selectOption({ label: "Synthetic Resting Center" });
  await expect(region(page, "3 · COMPARE A PLAYER").getByRole("table", { name: /Compare a player/ })).toBeVisible({ timeout: 10000 });
  expect(recorder.replacementCalls.filter((call) => call === "103:this_week")).toHaveLength(1);
  expect(recorder.unexpected).toEqual([]);
});

test("V2.1 r2 D-02: TODAY / TOMORROW / REST OF WEEK reuse one transactions read (synthetic)", async ({ page }) => {
  const recorder = await mock(page);
  await open(page, { advanced: false });
  await expect(categoryRows(page, "A")).toHaveCount(5);
  for (const name of ["TODAY", "TOMORROW", "REST OF WEEK"]) {
    await windowGroup(page).getByRole("radio", { name }).check();
    await expect.poll(() => recorder.scenarioBatches.some((batch) => batch.endsWith(`:${name === "REST OF WEEK" ? "this_week" : name.toLowerCase()}`))).toBe(true);
  }
  await expect(categoryRows(page, "A")).toHaveCount(5);
  await expect(page.locator(".matchup-horizon")).toContainText("2026");
  expect(recorder.transactionModes).toEqual(["this_week"]);
  expect(new Set(recorder.methods)).toEqual(new Set(["GET"]));
  expect(recorder.unexpected).toEqual([]);
});

test("V2.1 r2 F6: a scenario computed for another date is NOT VERIFIED, never Category A (synthetic)", async ({ page }) => {
  await mock(page, { scenarioFor: (add, drop, window) => ({ status: 200, body: { ...scenario(add, drop, window), window_start: "2026-12-20" } }) });
  await open(page, { advanced: false });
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
  await open(page, { advanced: false });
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
  for (const name of ["PLAYER", "POSITION", "SAVED SLOT", "RECOMMENDED SLOT", "GAME TODAY", "NEXT GAME", "FP/G", "USABLE STARTS",
    "IL STATUS", "PROTECTION", "RECOMMENDED ACTION"]) {
    await expect(table.getByRole("columnheader", { name: new RegExp(`^${name.replace("/", "\\/")}`) })).toBeVisible();
  }
  await table.getByRole("button", { name: "Details for Synthetic Util Forward" }).click();
  await expect(table).toContainText("Synthetic: game status not refreshed since the schedule import.");
  await expect(region(page, "2 · MY ROSTER AND DAILY LINEUP").getByRole("table", { name: /Saved vs recommended lineup for/ })).toHaveCount(0);
});

test("V2.2 IL HOLDOVER STRATEGY: occupant row, KEEP IN IL vs ACTIVATE with a user-chosen drop (synthetic)", async ({ page }) => {
  const recorder = await mock(page, holdoverOptions());
  await open(page, { advanced: false });
  const section = region(page, "IL HOLDOVER STRATEGY");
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
  const section = region(page, "IL HOLDOVER STRATEGY");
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
