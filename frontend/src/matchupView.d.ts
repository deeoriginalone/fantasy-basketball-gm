import type { LineupAssignment, LineupGame, LineupPlanDay, LineupPlanResponse, LineupResponse, LineupScenarioResponse } from "./lineupTypes";
import type { AcquisitionContext, PairExplanation, RosterCapacity, SwapAnalysis, TransactionAnalysis, TransactionEligibility, WaiverBoard, WaiverCandidate, WaiverEvidence } from "./waiverTypes";
import type { LineupActivationScenario } from "./lineupTypes";

export const PACIFIC_TIME_ZONE: "America/Los_Angeles";
export const PLAN_WINDOW_DAYS: 14;
export type ScheduleLabelCode = "VERIFIED_ZERO" | "VERIFIED_GAMES" | "KNOWN_GAMES" | "COMPLETED" | "NO_PLAYABLE_LISTED" | "UNKNOWN";
export interface ScheduleLabel { code: ScheduleLabelCode; label: string; verified: boolean; state: string }
export interface StatusGroup { key: string; label: string; players: LineupAssignment[] }
export interface SavedVsRecommendedRow {
  player_id: string;
  player_name: string;
  saved_slot: string | null;
  recommended_slot: string;
  starter: boolean;
  change: "SAME" | "START" | "BENCH" | "MOVE" | "UNKNOWN";
}
export interface RosterSlotRow { id: number; roster_position: string | null }

export function isIsoDate(value: unknown): value is string;
export function pacificToday(now?: Date): string;
export function shiftDate(isoDate: string, days: number): string;
export function analysisWindow(today: string): { start: string; end: string };
export function isInWindow(isoDate: string, today: string): boolean;
export function formatFantasyDate(isoDate: string): string;
export function formatTimestamp(value: string | null | undefined): string;
export function scheduleLabel(
  assignment: (Pick<LineupAssignment, "schedule_state" | "known_scheduled_games"> & Partial<Pick<LineupAssignment, "completed_games" | "games">>) | null | undefined,
): ScheduleLabel;
export function gameLabel(game: LineupGame | null | undefined): string;
export function playerGamesText(assignment: LineupAssignment): string;
export function statusText(
  assignment: Partial<Pick<LineupAssignment, "status_label" | "yahoo_status" | "status_state">> | null | undefined,
): string;
export function groupByStatus(assignments: LineupAssignment[] | null | undefined): StatusGroup[];
export function scheduleImportedAt(
  response: { source_freshness?: Record<string, string | null> | null; schedule_completeness?: { snapshot_imported_at: string | null } | null } | null | undefined,
): string | null;
export function gamesHeading(selectedDate: string, today: string): string;
export function scheduleCounts(assignments: LineupAssignment[] | null | undefined): Record<ScheduleLabelCode, number>;
export function normalizeSlot(slot: string | null | undefined): string | null;
export function isStartingSlot(slot: string | null | undefined): boolean;
export function savedVsRecommended(
  rosterPlayers: RosterSlotRow[] | null | undefined,
  starters: LineupAssignment[] | null | undefined,
  bench: LineupAssignment[] | null | undefined,
): SavedVsRecommendedRow[];
export function optimizationStatusText(status: string): string;
export function coverageText(coverage: string): string;

// --- Weekly Points Maximizer (V2) ---

export type HorizonMode = "this_week" | "next_7_days" | "next_14_days";
export type Protection = "UNDECIDED" | "PROTECTED" | "OPEN_TO_DROP";
export type Protections = Record<string, Protection>;
export interface StorageLike { getItem(key: string): string | null; setItem(key: string, value: string): void; removeItem?(key: string): void }

// ---- V2.3.3.4 owner roster-changed flag (browser-local) ----
export interface RosterChangeFlag { flagged_at: string; roster_as_of: string | null }
export function rosterChangeFlagKey(teamKey: string): string;
export function readRosterChangeFlag(storage: StorageLike | null | undefined, teamKey: string): RosterChangeFlag | null;
export function writeRosterChangeFlag(storage: StorageLike | null | undefined, teamKey: string, input?: { rosterAsOf?: string | null; now?: Date }): RosterChangeFlag;
export function clearRosterChangeFlag(storage: StorageLike | null | undefined, teamKey: string): null;
export function rosterChangeFlagState(input?: { flag?: RosterChangeFlag | null; rosterAsOf?: string | null; verdict?: string | null;
  /** FIX1 F2: the backend verdict's as_of; must be parseable and >= rosterAsOf for a refresh clear. */
  verdictAsOf?: string | null }):
  { active: boolean; clearedByRefresh: boolean };
export const ROSTER_CHANGED_STATUS: "BLOCKED: SAVED ROSTER CHANGED";
export const FP_IMPACT_NOT_ESTIMABLE: "WEEKLY FP IMPACT NOT ESTIMABLE";
export function estimableFpDelta(scenario: unknown): number | null;
export const NO_MOVE_REASONS: Record<string, string | ((count: number) => string)>;
export function lineupImpactGap(scenario: Partial<LineupScenarioResponse> | null | undefined):
  { incompleteDates: string[]; estimateReasons: string[]; blocker: string; unblock: string } | null;

export const HORIZONS: { mode: HorizonMode; label: string }[];
export const BEST_MOVE_LIMIT: 5;
export const PROTECTION_OPTIONS: { value: Protection; label: string }[];
export const ROSTER_FILTERS: { value: string; label: string }[];

export function horizonStrategyLabel(mode: HorizonMode): string;
export function horizonDates(today: string, mode: HorizonMode): string[];
export function normalizeId(value: unknown): string | null;
export function bestMoves(payload: TransactionAnalysis | null | undefined, protections: Protections | null | undefined, limit?: number): {
  moves: SwapAnalysis[]; hiddenProtected: number; excludedNonActionable: number; watch: SwapAnalysis[];
};
export function hiddenProtectedText(count: number): string;
export function noMoveText(payload: Pick<TransactionAnalysis, "decision" | "decision_reasons"> | null | undefined): string;
export function allHiddenText(count: number, payload: Pick<TransactionAnalysis, "decision"> | null | undefined): string;
export const POINTS_BASIS: string;
export interface ScenarioConflict {
  blocking: boolean;
  starts_delta: number;
  points_delta: number | null;
  text: string;
}
export function scenarioConflict(
  move: Pick<SwapAnalysis, "decision"> | null | undefined,
  scenario: Pick<LineupScenarioResponse, "totals" | "historical_rate_estimate"> | { error: string } | null | undefined,
): ScenarioConflict | null;
export function moveActionability(acquisition: AcquisitionView | null | undefined, conflict: ScenarioConflict | null):
  { actionable: boolean; reason: string | null };
export interface RosComparison { title: string; lines: string[]; note: string; permanent: string | null }
export function rosComparison(move: SwapAnalysis | null | undefined): RosComparison;
export function protectionStorageKey(teamKey: string): string;
export function protectionFor(protections: Protections | null | undefined, playerId: unknown): Protection;
export function readProtections(storage: StorageLike | null | undefined, teamKey: string): Protections;
export function writeProtection(storage: StorageLike | null | undefined, teamKey: string, protections: Protections, playerId: unknown, value: Protection): Protections;

export interface AcquisitionView {
  state: "AVAILABLE" | "STALE" | "NOT_VERIFIED";
  actionable: boolean;
  headline: string;
  asOfText: string;
  weekNote: string | null;
  caveats: string[];
  remaining: number | null;
  week: number | null;
  blockReason: string | null;
}
export function acquisitionView(context: AcquisitionContext | null | undefined, mode: HorizonMode, now?: Date,
  dataQuality?: Record<string, WaiverEvidence> | null): AcquisitionView;
export function addsConsumedNote(view: AcquisitionView | null | undefined): string;

export function permanentDropText(explanation: Partial<PairExplanation> | null | undefined): {
  code: "NOT_APPLIED" | "BREAK_EVEN" | "COST"; text: string; extra: string[];
};
export function cautionBadge(explanation: Partial<PairExplanation> | null | undefined): string | null;
export function gamesView(explanation: Partial<PairExplanation> | null | undefined): { text: string; gap: string | null };
export type ScenarioState = LineupScenarioResponse | { error: string } | null | undefined;
export function usableStartsView(scenario: ScenarioState): { verified: boolean; text: string; detail: string | null };
export function pointsView(scenario: ScenarioState): { available: boolean; label: string | null; text: string; reasons: string[] };
export function availabilityCaveat(candidate: Partial<WaiverCandidate> | null | undefined): string;

export interface OpportunitySummary {
  team_games_listed: number | null;
  days: number;
  scheduled_games: number;
  usable_starts: number;
  unstarted_games: number;
  confirmed_open: number;
  unresolved_open: number;
  bench_conflicts: { date: string; player_name: string; games: number }[];
  estimate: { available: boolean; total: number | null; reasons: string[] };
  gaps: string[];
  missing_dates: string[];
}
export function opportunitySummary(days: LineupPlanDay[] | null | undefined, dates: string[]): OpportunitySummary;

export interface RosterRow {
  player_id: string | null;
  player_name: string;
  positions: string;
  saved_slot: string | null;
  // V2.3.1: null for a saved-roster row without a lineup read.
  recommended_slot: string | null;
  change: SavedVsRecommendedRow["change"];
  historical_fp_g: number | null;
  historical_fp_g_state: string | null;
  blended_fp_g: number | null;
  blended_label: string | null;
  window_games: number | null;
  unknown_days: number | null;
  usable_starts: number | null;
  next_game: string;
  drop_candidate: string;
  protection: Protection;
  action_code: "REVIEW_DROP" | "LINEUP_UNAVAILABLE" | SavedVsRecommendedRow["change"];
  action: string;
  status: string;
  schedule: string;
  explanation: string[];
  // V2.2
  recommended_text: string;
  game_today: string;
  schedule_state: string;
  schedule_note: string | null;
  schedule_explanation: ScheduleExplanation | null;
  il_status: string;
  days: (PlayerDayView & { label: string })[];
  // V2.3.1: rows built from the saved Yahoo roster read only (no lineup assignment).
  saved_only?: boolean;
  team?: string | null;
}
export function rosterRows(input?: {
  lineup?: (Pick<LineupResponse, "recommended_starters" | "recommended_bench"> & Partial<Pick<LineupResponse, "fantasy_date" | "optimization_status" | "il_states">>) | null;
  eligibility?: EligibilityView | null;
  plan?: Pick<LineupPlanResponse, "days"> | null;
  dates?: string[];
  rosterPlayers?: RosterSlotRow[] | null;
  protections?: Protections;
  moves?: SwapAnalysis[];
  transactions?: TransactionAnalysis | null;
}): RosterRow[];
export function sortRosterRows<T>(rows: T[], key: keyof T & string, direction?: "asc" | "desc"): T[];
export function filterRosterRows<T extends { player_name?: string; action_code?: string; protection?: string }>(
  rows: T[], options?: { query?: string; action?: string }): T[];

export function scenarioKeysToFetch<T extends { data?: unknown; error?: string }>(keys: string[], cache: Record<string, T>): string[];
export function invalidateScenarioMode<T>(cache: Record<string, T>, mode: string): Record<string, T>;

// ---- V2.1 ----
export type AnalysisWindowId = "today" | "tomorrow" | "this_week" | "next_7_days" | "next_14_days";
export const ANALYSIS_WINDOWS: { id: AnalysisWindowId; label: string }[];
export const SINGLE_DATE_LABEL: string;
export const TIMING_NOT_VERIFIED: string;
export const NO_VERIFIED_MOVE: string;
export const BOARD_CANDIDATE_LIMIT: number;
export interface WindowRequest {
  id: AnalysisWindowId;
  label: string;
  lineupDate: string;
  scenarioWindow: AnalysisWindowId;
  waiverMode: HorizonMode;
  daily: boolean;
  dates: string[];
  note: string;
}
export function windowRequest(id: string, today: string): WindowRequest | null;
export function capacityGate(capacity: RosterCapacity | null | undefined): { open: boolean; reason: string | null; detail: string | null; unblock: string | null };
export interface IlBlockerCard {
  player_id: number | null;
  player_name: string | null;
  slot: string | null;
  status: string;
  eligibility: string;
  snapshot: string;
  rule: string;
  unblock: string;
  blocker: string;
}
export function ilBlockerCards(capacity: RosterCapacity | null | undefined): IlBlockerCard[];
export function fpDifferenceText(scenario: Partial<LineupScenarioResponse> & { error?: string } | null | undefined):
  { available: boolean; label: string | null; text: string; reasons: string[] };
export function apiFailureText(error: unknown): string;
export function boardCandidates(board: Pick<WaiverBoard, "candidates"> | null | undefined, limit?: number): WaiverCandidate[];
export type OpportunityCategory = "A" | "U" | "H" | "B" | "C";
export interface OpportunityRow {
  key: string;
  rank: string;
  category: OpportunityCategory;
  source: "top" | "watch" | "replacements" | "board";
  move?: SwapAnalysis;
  decision: string;
  add_id: number;
  add_name: string;
  drop_id: number | null;
  drop_name: string;
  status: string;
  why: string;
  blocker: string;
  unblock: string;
  evidence: string[];
  origin: string;
  index?: number | null;
  scenarioKey: string | null;
  /** V2.2: the underlying model verdict (model_* fields), the transaction status and the per-row expandable detail. */
  underlying: string;
  transaction_status: string;
  detail: string | null;
  next_check: string;
  eligibility?: EligibilityView;
}
export function rosterChangedUnblockText(accessMode?: string | null): string;
export function opportunityRows(input?: {
  windowId: string;
  transactions?: TransactionAnalysis | null;
  board?: WaiverBoard | null;
  replacements?: (WaiverBoard | null)[];
  scenarios?: Record<string, { data?: LineupScenarioResponse; error?: string }>;
  protections?: Protections;
  /** r2 F6: the window's first date; part of every scenario key and checked against scenario.window_start. */
  scenarioDate?: string | null;
  /** r2 F1: planning mode chooses which pairs to read; a missing scenario does not demote it. Never rendered. */
  planning?: boolean;
  acquisition?: Pick<AcquisitionView, "actionable" | "blockReason"> | null;
  /** V2.3.3.4: the owner reported Yahoo roster changes; every actionable supported pair is C. Never passed with planning. */
  rosterChanged?: boolean;
  /** Personal-Use Access: toolbar-reported access mode; only changes the STALE ROSTER unblock wording. */
  accessMode?: string | null;
}): OpportunityRow[];
export type NoMoveCode = "NO_VERIFIED_LINEUP_GAIN" | "ROSTER_CHANGED" | "YAHOO_CHECK_REQUIRED" | "API_FAILED" | "ENGINE_COULD_NOT_EVALUATE" | "NO_VERIFIED_AVAILABLE_PLAYERS" | "NONE_PASSED_ELIGIBILITY" | "NO_BENEFICIAL_MOVE";
export function noMoveReason(input?: { rows?: OpportunityRow[]; transactions?: TransactionAnalysis | null; board?: WaiverBoard | null; failed?: boolean;
  rosterChanged?: boolean }):
  { code: NoMoveCode; header: string; text: string; backend: string | null } | null;
export interface DropCandidate { player_id: number; player_name: string; source: string }
export function dropCandidates(input?: { board?: WaiverBoard | null; transactions?: TransactionAnalysis | null; protections?: Protections;
  roster?: { player_id: number | string | null; player_name: string }[]; limit?: number }): DropCandidate[];
export interface CompareTarget {
  player_id: number;
  player_name: string;
  recommended_action: string | null;
  verdict: string | null;
  verdict_text: string | null;
  roster_index_delta: number | null;
  blocker: string | null;
}
export function compareTargets(replacements: Pick<WaiverBoard, "candidates"> | null | undefined, limit?: number): CompareTarget[];
export interface PostMoveDay { date: string; starts: string; games: string; open: string; status: string; add: string; drop: string }
export function postMoveDays(scenario: Pick<LineupScenarioResponse, "days"> | null | undefined): PostMoveDay[];
export function lineupRecommendationState(lineup: Pick<LineupResponse, "optimization_status"> | null | undefined): { available: boolean; text: string };
export interface Limiter { <T>(task: () => Promise<T>): Promise<T>; active(): number; pending(): number }
export function createLimiter(max?: number): Limiter;

// ---- V2.1 fix round r2 ----
export function scenarioKeyFor(add: number | string, drop: number | string, windowId: string, startDate?: string | null): string;
export function scenarioMatchesDate(scenario: { window_start?: string | null } | null | undefined, startDate: string | null | undefined): boolean;
export function cardActionability(input?: { row?: Pick<OpportunityRow, "category" | "status" | "blocker"> | null;
  baseGate?: { actionable: boolean; reason: string | null } | null; daily?: boolean }): { actionable: boolean; reason: string | null };
export function compareRowBlocker(input?: { action?: string | null; gate?: { open: boolean; reason: string | null } | null; daily?: boolean;
  protectedDrop?: boolean; eligibility?: TransactionEligibility | null; rosterChanged?: boolean }): { status: string; blocker: string } | null;

// ---- V2.2 IL holdover strategy / shared transaction eligibility ----
export const HYPOTHETICAL_STATUS: "HYPOTHETICAL - YAHOO CHECK REQUIRED";
export const ELIGIBILITY_BANNER_LABEL: "HYPOTHETICAL - YAHOO CONFIRMATION REQUIRED";
export const MODEL_SUPPORTED_HEADLINE: string;
export const YAHOO_CHECK_SHORT: string;
export const ACTIVATION_TIMING_NOT_VERIFIED: "ACTIVATION TIMING NOT VERIFIED";
export interface EligibilityView {
  state: TransactionEligibility["state"] | "NOT_REPORTED";
  clear: boolean;
  label: string;
  headline: string;
  reasons: string[];
  il_holdovers: TransactionEligibility["il_holdovers"];
  types?: import("./transactionEligibility").TypeStatus[];
  weekly_adds?: string;
  owner_observed_rule?: string | null;
}
export function eligibilityView(payload: { transaction_eligibility?: TransactionEligibility | null; roster_capacity?: RosterCapacity | null } | null | undefined): EligibilityView;
export function eligibilityBanner(view: EligibilityView | null | undefined):
  { label: string; state: string; headline: string; summary: string; reasons: string[]; next_check: string; owner_rule: string | null;
    types: import("./transactionEligibility").TypeStatus[]; weekly_adds: string | null } | null;
export interface ScheduleExplanation { inline: string | null; note: string | null; state: string }
export function scheduleExplanation(assignment: Partial<LineupAssignment> | null | undefined): ScheduleExplanation | null;
export function ilStateText(state: string | null | undefined): string;
export interface IlHoldoverRow {
  player_id: string;
  player_name: string;
  slot: string;
  il_state: string | null;
  classification: string;
  status: string;
  eligibility: string;
  transaction_status: string;
  next_game: string;
  lineup_impact: string;
  next_check: string;
  holdover: boolean;
}
export function ilHoldoverRows(input?: { lineup?: Partial<LineupResponse> | null; capacity?: RosterCapacity | null;
  plan?: Pick<LineupPlanResponse, "days"> | null }): IlHoldoverRow[];
/** QA D-03: a date-only value as a calendar date (no time, no shift); a timestamp in PT; otherwise "unknown". */
export function formatAsOfDate(value: string | null | undefined): string;
export function activationDropChoices(input?: { roster?: { player_id: number | string | null; player_name: string }[];
  activateId?: number | string | null; injuryIds?: (number | string)[]; protections?: Protections; requiresDrop?: boolean | null }):
  { options: { player_id: string; player_name: string; protection: Protection }[]; defaultId: null; requiresDrop: boolean | null };
export function activationScenarioReady(input?: { activateId?: string | number | null; drop?: string | number | null; requiresDrop?: boolean | null }): boolean;
export function activationRequestKey(list: { activate: string | number | null; drop?: string | number | null }[] | null | undefined): string;
export interface ActivationErrorView { code: string; title: string; detail: string; hint: string; status_code: number | null; retryable: false }
export function activationErrorView(error: { status_code?: number; detail?: string; code?: string } | null | undefined): ActivationErrorView;
export interface ActivationView {
  timing: string;
  status: string | null;
  conditional: number | null;
  confirmed: number | null;
  startsText: string;
  usable: string;
  reasons: string[];
  days: { date: string; starts: string; status: string; activated: string; benched: string[]; drop_started: boolean; fp: string }[];
  gate_state: string;
  gate: string;
  points: { available: boolean; label: string | null; text: string; confirmed: string | null; conditional: string | null; status_label: string | null; missing: string[] };
  uncertainty: string[];
  limitations: string[];
}
/** Guardian r1 MINOR-5: drop required for an activation from open_roster_spots (<= 0), null when undetermined. */
export function activationDropRequirement(capacity: { open_roster_spots?: number | null } | null | undefined): boolean | null;
export function activationView(scenario: Partial<LineupActivationScenario> | null | undefined, namesById?: Record<string, string>): ActivationView;
export interface PlayerDayView { date: string | null; slot: string; game: string; start: string; reason: string | null }
export function playerDayView(day: Partial<LineupPlanDay> | null | undefined, playerId: unknown): PlayerDayView;
