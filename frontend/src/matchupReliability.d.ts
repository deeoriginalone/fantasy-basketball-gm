import type { RosterRow } from "./matchupView";

export type ReliabilityFailure = {
  status?: number;
  code?: string | null;
  message?: string;
  requestId?: string | null;
  details?: Record<string, string | number | boolean | null>;
} | null;

export type SavedRosterCode = "LOADING" | "READ_FAILED" | "NOT_IMPORTED" | "EMPTY" | "STALE" | "AVAILABLE" | "CHECKING" | "UNVERIFIED" | "OWNER_REPORTED_STALE";
export function savedRosterState(input: {
  loading?: boolean;
  failure?: ReliabilityFailure;
  team?: { roster_data_status?: string; roster_as_of?: string | null; players?: unknown[] } | null;
  found?: boolean | null;
  quality?: { state?: string | null; as_of?: string | null } | null;
  /** True while the backend roster freshness verdict may still arrive (default true). */
  qualityPending?: boolean;
  /** V2.3.3.4: the active owner roster-changed flag (null when not flagged). */
  ownerFlag?: { flagged_at: string; roster_as_of: string | null } | null;
}): { code: SavedRosterCode; label: string; text: string; retry: boolean; freshness: string };

export const ROSTER_CHANGED_NOTE: string;
export function rosterNoteText(input: { lineupLoaded?: boolean; lineupLoading?: boolean; savedSource?: string; dateLabel?: string; rosterChanged?: boolean }): string;

export type SavedRosterRow = RosterRow;
export function savedRosterRows(input: {
  players?: unknown[];
  excludeIds?: Array<string | number | null>;
  protections?: Record<string, string>;
  boardRoster?: unknown[] | null;
  transactions?: unknown;
  lineupStatus?: "FAILED" | "UNAVAILABLE" | "LOADING" | "LOADED";
}): SavedRosterRow[];

export function analysisFailureReason(failure: ReliabilityFailure): string | null;
export function lineupFailureView(failure: ReliabilityFailure, options?: { rosterVisible?: boolean }):
  { title: string; text: string; nextStep: string; success: false } | null;
export function analysisNoticeView(input: { lineupFailure?: ReliabilityFailure; planFailure?: ReliabilityFailure; rosterVisible?: boolean }):
  { title: string; scope: string; text: string; nextStep: string; success: false } | null;

export type AnalysisState = { state: string; available: boolean; unavailableDays: string[]; reasons: string[] };
export function analysisFailureState<T extends AnalysisState | null>(state: T, failure: ReliabilityFailure): T | AnalysisState;

export function technicalDetails(
  entries?: Array<{ label: string; error: ReliabilityFailure }>,
  sources?: { rosterAsOf?: string | null; settingsAsOf?: string | null; scheduleAsOf?: string | null; acquisitionAsOf?: string | null },
): Array<{ label: string; value: string }>;

export type SavedIlRow = {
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
  saved_only?: boolean;
};
export function ilRowsWithSavedRoster<T extends { player_id: string }>(input: { rows?: T[]; players?: unknown[] }): Array<T | SavedIlRow>;

export const POTENTIAL_MOVES_HEADING: string;
export const CANNOT_EVALUATE_TEXT: string;
export function potentialMovesView(input: {
  transactions?: unknown;
  moves?: unknown[];
  rows?: Array<{ category?: string }>;
  eligibility?: { clear?: boolean } | null;
}): { heading: string | null; cannotEvaluate: boolean; text: string | null; missing: string[] };

export function moveEvidenceLabels(input: {
  move?: unknown;
  statusCode?: string | null;
  primary?: { verified: boolean; text: string } | null;
  secondary?: { available: boolean; text: string } | null;
  row?: { blocker?: string | null; category?: string } | null;
  gate?: { actionable: boolean; reason?: string | null } | null;
}): { model: string; lineup: string; points: string; yahoo: string; blocker: string };
export const YAHOO_CONFIRMATION_TEXT: string;
