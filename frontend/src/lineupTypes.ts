// Read-only Daily Lineup contracts (backend/app/features/lineup/contracts.py). Fields added after the deployed API
// (schedule_completeness, nba_team, games) are optional so an older API still renders with honest "unknown" states.

import type { IlState, TransactionEligibility } from "./waiverTypes";

export type OptimizationStatus = "EXACT" | "QUALIFIED" | "INCOMPLETE";
export type ScheduleCoverageState = "COMPLETE" | "PARTIAL" | "UNKNOWN" | "STALE" | "UNAVAILABLE";

export interface LineupContext {
  league_key: string;
  team_key: string;
  team_name: string | null;
  league_name: string | null;
  timezone: string;
  pacific_today: string;
  ownership_verified: false;
  ownership_note: string;
}

export interface ScheduleCompletenessSummary {
  version: string;
  state: "COMPLETE" | "INCOMPLETE" | "NOT_EVALUATED";
  season: string | null;
  regular_season_games: number;
  expected_regular_season_games: number;
  teams: number;
  expected_teams: number;
  snapshot_imported_at: string | null;
  reasons: string[];
  verified_team_assignments: number;
  unverified_team_assignments: number;
}

export interface LineupGame {
  game_id: string;
  game_date: string;
  home_team: string | null;
  away_team: string | null;
  opponent: string | null;
  home_away: "HOME" | "AWAY" | null;
  status_label: string | null;
}

export interface LineupAssignment {
  player_id: string;
  player_name: string;
  slot: string;
  eligible_positions: string[];
  yahoo_status: string | null;
  status_state: string;
  status_label: string | null;
  status_detail: string | null;
  historical_fp_g: number | null;
  historical_fp_g_state: string;
  historical_fp_g_as_of: string | null;
  model_production_value: number | null;
  model_production_label: string;
  historical_value_detail: string;
  historical_value_state: string;
  historical_value_as_of: string | null;
  scheduled_opportunity_games: number | null;
  actual_recorded_points: number | null;
  actual_recorded_points_state: "NOT_LOADED";
  projection_status: "UNAVAILABLE_PROJECTION";
  valuation_label: "HISTORICAL_FP_G" | "UNAVAILABLE_PROJECTION";
  schedule_state: string;
  known_scheduled_games: number | null;
  completed_games: number;
  uncertain: boolean;
  explanation: string[];
  nba_team?: string | null;
  games?: LineupGame[];
  /** V2.2: why a listed team game is not (yet) a verified player game, e.g. a future-tip-off today game. */
  schedule_note?: string | null;
}

/** V2.2: per injury-slot occupant IL classification (VERIFIED_IL_HOLDOVER is never produced: no history store). */
export interface LineupIlState {
  player_id: number;
  player_name: string;
  roster_slot: string | null;
  il_state: IlState;
}

export interface OpenStartingSlot { slot: string; reason: string }

export interface SuggestedChange {
  player_id: string;
  player_name: string;
  action: "START" | "BENCH";
  slot: string | null;
  reason: string;
}

export interface LineupResponse {
  model_version: string;
  valuation_model_version: string;
  schedule_status_version: string;
  schedule_completeness_version?: string;
  league_key: string;
  team_key: string;
  fantasy_date: string;
  timezone: string;
  generated_at: string;
  plan_kind: "CONDITIONAL";
  executable: false;
  optimization_status: OptimizationStatus;
  objective: string;
  current_lineup: LineupAssignment[] | null;
  current_lineup_state: "UNAVAILABLE" | "DATE_SPECIFIC_SAVED_ASSIGNMENT";
  recommended_starters: LineupAssignment[];
  recommended_bench: LineupAssignment[];
  open_starting_slots: OpenStartingSlot[];
  suggested_changes: SuggestedChange[];
  known_playable_starts: number;
  confirmed_open_slot_count?: number;
  unresolved_open_slot_count?: number;
  historical_value_basis: string;
  known_value_total: number | null;
  value_complete: boolean;
  schedule_coverage: ScheduleCoverageState;
  schedule_completeness?: ScheduleCompletenessSummary;
  game_status_uncertainty: string[];
  source_freshness: Record<string, string | null>;
  uncertainty: string[];
  blockers: string[];
  limitations: string[];
  /** V2.2: the shared capacity transaction eligibility, the IL states and the slot-assignment snapshot time. */
  transaction_eligibility?: TransactionEligibility | null;
  il_states?: LineupIlState[];
  slot_assignment_as_of?: string | null;
}

export interface BenchedOpportunity {
  player_id: string;
  player_name: string;
  eligible_positions: string[];
  known_scheduled_games: number;
}

export interface LineupPlanDay {
  fantasy_date: string;
  optimization_status: OptimizationStatus;
  recommended_starters: LineupAssignment[];
  recommended_bench: LineupAssignment[];
  open_starting_slots: OpenStartingSlot[];
  known_playable_starts: number;
  benched_players_with_games: BenchedOpportunity[];
  known_unstarted_games: number;
  unfilled_starting_opportunities: number;
  confirmed_open_slot_count?: number;
  unresolved_open_slot_count?: number;
  known_scheduled_games: number;
  players_with_unknown_schedule: number;
  historical_value_basis: string;
  known_value_total: number | null;
  value_complete: boolean;
  schedule_coverage: ScheduleCoverageState;
  game_status_uncertainty: string[];
  source_freshness: Record<string, string | null>;
  uncertainty: string[];
  blockers: string[];
}

export interface LineupPlanSummary {
  days: number;
  days_by_optimization_status: Record<string, number>;
  days_by_schedule_coverage: Record<string, number>;
  total_known_playable_starts: number;
  total_open_starting_slots: number;
  total_confirmed_open_slots?: number;
  total_unresolved_open_slots?: number;
  total_known_unstarted_games: number;
  days_with_open_starting_slots: string[];
  days_with_confirmed_open_slots?: string[];
  days_with_unknown_game_status: string[];
}

export interface LineupPlanResponse {
  model_version: string;
  lineup_model_version: string;
  valuation_model_version: string;
  schedule_status_version: string;
  schedule_completeness_version?: string;
  league_key: string;
  team_key: string;
  timezone: string;
  generated_at: string;
  window_start: string;
  window_end: string;
  window_days: number;
  plan_kind: "CONDITIONAL";
  executable: false;
  overall_status: OptimizationStatus;
  objective: string;
  days: LineupPlanDay[];
  summary: LineupPlanSummary;
  schedule_completeness?: ScheduleCompletenessSummary;
  source_freshness: Record<string, string | null>;
  uncertainty: string[];
  blockers: string[];
  limitations: string[];
}

/** Read-only add/drop lineup scenario (GET /lineup/scenario): baseline vs scenario usable starts per date. */
export type ScenarioWindow = "today" | "tomorrow" | "this_week" | "next_7_days" | "next_14_days";

export interface LineupScenarioDay {
  date: string;
  baseline_usable_starts: number;
  scenario_usable_starts: number;
  baseline_scheduled_games: number;
  scenario_scheduled_games: number;
  baseline_open_slots: number;
  scenario_open_slots: number;
  baseline_confirmed_open_slots: number;
  scenario_confirmed_open_slots: number;
  baseline_unknown_schedule_players: number;
  scenario_unknown_schedule_players: number;
  baseline_status: OptimizationStatus;
  scenario_status: OptimizationStatus;
  baseline_value_complete: boolean;
  scenario_value_complete: boolean;
  baseline_value_total: number | null;
  scenario_value_total: number | null;
  add_starts: boolean;
  drop_starts: boolean;
}

export interface LineupScenarioTotals {
  state: "COMPLETE" | "INCOMPLETE";
  baseline_usable_starts: number;
  scenario_usable_starts: number;
  usable_starts_delta: number;
  baseline_scheduled_games: number;
  scenario_scheduled_games: number;
  scheduled_games_delta: number;
  add_usable_starts: number;
  drop_usable_starts: number;
  incomplete_dates: string[];
  reasons: string[];
}

export interface HistoricalRateEstimate {
  state: "AVAILABLE" | "NOT_ESTIMABLE";
  label: string;
  baseline: number | null;
  scenario: number | null;
  delta: number | null;
  basis: string;
  reasons: string[];
}

export interface LineupScenarioResponse {
  model_version: string;
  lineup_model_version: string;
  valuation_model_version: string;
  league_key: string;
  team_key: string;
  timezone: string;
  generated_at: string;
  plan_kind: "CONDITIONAL";
  executable: false;
  add_player_id: number;
  add_player_name: string;
  add_availability_classification: string | null;
  drop_player_id: number;
  drop_player_name: string;
  window: ScenarioWindow;
  window_start: string;
  window_end: string;
  label: string;
  days: LineupScenarioDay[];
  totals: LineupScenarioTotals;
  historical_rate_estimate: HistoricalRateEstimate;
  uncertainty: string[];
  blockers: string[];
  limitations: string[];
}

export interface ScenarioPairError {
  status_code: number;
  detail: string;
  /** V2.2.1 (D-05): typed activation error code (DROP_REQUIRED, DROP_NOT_ALLOWED, INVALID_DROP, ...); default VALIDATION_ERROR. */
  code?: string;
}

export interface LineupScenarioPairResult {
  add_player_id: number;
  drop_player_id: number;
  status: "OK" | "ERROR";
  scenario: LineupScenarioResponse | null;
  error: ScenarioPairError | null;
}

export interface LineupScenarioBatchResponse {
  model_version: string;
  league_key: string;
  team_key: string;
  timezone: string;
  generated_at: string;
  plan_kind: "CONDITIONAL";
  executable: false;
  window: ScenarioWindow;
  window_start: string;
  window_end: string;
  label: string;
  results: LineupScenarioPairResult[];
  /** V2.2: activation variants (same batch, same admission limits). */
  activations?: LineupActivationResult[];
  transaction_eligibility?: TransactionEligibility | null;
}

export interface LineupActivationDay {
  date: string;
  baseline_usable_starts: number | null;
  scenario_usable_starts: number | null;
  baseline_status: OptimizationStatus;
  scenario_status: OptimizationStatus;
  activated_conditional_start: boolean;
  /** Always false under a D / Q / unknown designation. */
  activated_confirmed_start: boolean;
  benched_starters: number[];
  drop_started_baseline: boolean;
  /** The existing per-date known_value_total (historical rate); null when not value-complete. */
  baseline_value_total?: number | null;
  scenario_value_total?: number | null;
  /** The activated player's own term of scenario_value_total (0 when he does not start). */
  activated_value?: number | null;
}

/** V2.2 B4b: confirmed (headline) vs conditional (GAME STATUS UNCERTAIN) historical-rate figures. */
export interface ActivationHistoricalRateEstimate {
  state: "AVAILABLE" | "NOT_ESTIMABLE";
  label: string;
  baseline: number | null;
  confirmed_estimate: number | null;
  conditional_estimate: number | null;
  confirmed_delta: number | null;
  conditional_delta: number | null;
  /** Always equal to confirmed_delta. */
  delta: number | null;
  activated_conditional_value: number | null;
  status_label: string | null;
  basis: string;
  reasons: string[];
}

export interface LineupActivationScenario {
  model_version: string;
  team_key: string;
  generated_at: string;
  plan_kind: "CONDITIONAL";
  executable: false;
  activate_player_id: number;
  activate_player_name: string;
  activate_yahoo_status: string | null;
  activate_status_state: string;
  drop_player_id: number | null;
  drop_player_name: string | null;
  requires_drop: boolean;
  activation_timing: "ACTIVATION TIMING NOT VERIFIED";
  window: ScenarioWindow;
  window_start: string;
  window_end: string;
  label: string;
  days: LineupActivationDay[];
  totals: {
    state: "COMPLETE" | "INCOMPLETE";
    conditional_starts: number;
    confirmed_starts: number;
    baseline_usable_starts: number | null;
    scenario_usable_starts: number | null;
    usable_starts_delta: number | null;
    benched_starter_dates: number;
    incomplete_dates: string[];
    reasons: string[];
  };
  permanent_drop_gate: { state: string; detail: string; check: unknown; net_improvement: number | null } | null;
  historical_rate_estimate?: ActivationHistoricalRateEstimate | null;
  uncertainty: string[];
  limitations: string[];
}

export interface LineupActivationResult {
  activate_player_id: number;
  drop_player_id: number | null;
  status: "OK" | "ERROR";
  scenario: LineupActivationScenario | null;
  error: ScenarioPairError | null;
}
