import type { AnalysisWindowId, OpportunityRow } from "./matchupView.js";
import type { LineupScenarioResponse } from "./lineupTypes";
import type { AcquisitionContext, SwapAnalysis } from "./waiverTypes";

export const DEFAULT_WINDOW: "next_7_days";
export const INITIAL_MOVE_CARDS: 3;
export const EXPANDED_MOVE_CARDS: 5;
export const LINEUP_UNAVAILABLE_TEXT: string;
export function initialWindow(search: string | null | undefined): AnalysisWindowId;
export function visibleMoveCount(total: number, expanded: boolean): number;

export type MoveStatusCode = "SUPPORTED" | "MODEL_ONLY" | "YAHOO_CHECK" | "WATCH" | "BLOCKED" | "UNAVAILABLE";
export interface MoveStatus { code: MoveStatusCode; label: string; tone: "supported" | "unverified" | "yahoo" | "watch" | "blocked" | "unavailable" }
export const MODEL_ONLY_NEXT_STEP: string;
export const FP_NOT_ESTIMABLE: "WEEKLY FP IMPACT NOT ESTIMABLE";
export const OWNER_ROSTER_CHANGED_ACQ_CAVEAT: string;
export function knownDatesView(scenario: Partial<LineupScenarioResponse> | { error: string } | null | undefined):
  { verified: false; partial: true; delta: number; text: string } | null;
export const MOVE_STATUS: Record<MoveStatusCode, MoveStatus>;
export function moveStatus(input: { row?: OpportunityRow | null; gate?: { actionable: boolean; reason: string | null } | null; pending?: boolean }): MoveStatus;
export interface MoveCardView {
  add: string;
  drop: string;
  status: MoveStatus;
  classification: string;
  primary: { verified: boolean; text: string; delta?: number | null; partial?: boolean };
  secondary: { available: boolean; text: string; label: string | null };
  why: string;
  nextStep: string;
  badge: string | null;
  actionable: boolean;
}
export function moveCardView(input: {
  move: SwapAnalysis | null | undefined; row?: OpportunityRow | null;
  scenario?: LineupScenarioResponse | { error: string } | null; gate?: { actionable: boolean; reason: string | null } | null; pending?: boolean;
}): MoveCardView;

export interface WindowLineupState { state: string; available: boolean; unavailableDays: string[]; reasons: string[] }
export function windowLineupState(input: {
  daily?: boolean;
  lineup?: { optimization_status?: string; fantasy_date?: string } | null;
  planDays?: { fantasy_date: string; optimization_status?: string }[] | null;
  dates?: string[];
}): WindowLineupState;
export interface SummaryLike {
  days: number; usable_starts: number; confirmed_open: number; unresolved_open: number; gaps: string[]; missing_dates: string[];
  bench_conflicts: { date: string; player_name: string; games: number | null }[];
}
export function lineupOpportunityCard(summary: SummaryLike | null | undefined, state: WindowLineupState | null | undefined): { value: string; detail: string; partial: boolean };
export function benchConflictCard(summary: SummaryLike | null | undefined, state?: { state: string } | null): { value: string; detail: string; count: number | null };
export function acquisitionCard(context: AcquisitionContext | null | undefined, view: { state: string; weekNote?: string | null } | null | undefined,
  options?: { ownerRosterChanged?: boolean }): {
  value: string; week: string; source: string; asOf: string; state: string; caveat: string | null; stale: string | null;
};
export interface CoverageDay { date: string | null; coverage: string | null }
export function windowCoverage(input: {
  daily?: boolean;
  lineup?: { fantasy_date?: string; schedule_coverage?: string | null } | null;
  planDays?: { fantasy_date: string; schedule_coverage?: string | null }[] | null;
  dates?: string[];
}): CoverageDay[];
/** Fix Round 2: schedule completeness for the selected window (daily → /lineup, multi-day → /lineup/plan); null when not loaded. */
export function windowCompleteness<T extends { state: string }>(input: {
  daily?: boolean;
  lineup?: { schedule_completeness?: T | null } | null;
  plan?: { schedule_completeness?: T | null } | null;
}): T | null;
export function dataConfidence(input: {
  lineupState?: WindowLineupState | null; completeness?: { state: string } | null; summary?: { gaps?: string[] } | null;
  acquisitionState?: string | null; qualified?: boolean; coverage?: CoverageDay[] | null; ownerRosterChanged?: boolean;
}): { level: "COMPLETE" | "QUALIFIED" | "PARTIAL" | "STALE" | "UNAVAILABLE"; label: string; reasons: string[] };
export function tipOffPacific(game: { tip_off_utc?: string | null } | null | undefined): string | null;
export function rosterGameText(assignment: { games?: { opponent?: string | null; home_away?: string | null; status_label?: string | null; tip_off_utc?: string | null }[] | null } | null | undefined): string | null;
export function lineupCellText(input: { available: boolean; recommendedSlot: string | null | undefined; savedSlot: string | null | undefined }): { text: string; detail: string | null };
export function nextGameView(input: { lineup?: unknown; plan?: { days?: unknown[] } | null; playerId?: string | number | null }): {
  verified: boolean; label: string; text: string;
};
export function dayGameText(input: { lineup?: unknown; plan?: { days?: unknown[] } | null; playerId?: string | number | null; date?: string | null }): string | null;
export const SCENARIO_ESTIMATE_LABEL: string;
