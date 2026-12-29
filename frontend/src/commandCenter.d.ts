// V2.3.3.5 — types for commandCenter.js (pure view helpers for the decision-first /matchup command center).
import type { MatchupRefreshScope, MatchupRefreshStatus, RefreshJob } from "./waiverTypes";

export type DecisionCode = "READY" | "CONDITIONAL" | "HOLD" | "BLOCKED";
export interface DecisionReadiness { code: DecisionCode; label: string; reason: string }

export const DECISION_LABELS: Record<DecisionCode, string>;
export const YAHOO_LEGALITY_NOTE: string;
export const READINESS_FOOTNOTE: string;
export const FP_NOT_ESTIMABLE_TEXT: string;
export const ACQ_NEED_VERIFICATION: string;
export const HISTORICAL_FP_NOTE: string;
export const ROLLING_WEEK_LABEL: string;
export const REFRESH_TEXT: Record<"CONTROLS" | "BACKUP" | "RUNNING" | "NOT_LOADED" | "UNAVAILABLE" | "STILL_RUNNING", string>;
export const REFRESH_SCOPES: { EVERYTHING: "YAHOO_THEN_NBA"; YAHOO: "YAHOO_ONLY"; NBA: "NBA_ONLY" };

export function formatPacificTimestamp(value: string | null | undefined): string;
export function refreshBlockedText(code: string | null | undefined, status?: number, accessMode?: AccessMode | null): string | null;

// V2.3.3.5A Personal-Use Access
export type AccessMode = "OWNER_SESSION" | "PERSONAL_PRIVATE" | "INVALID";
export const ACCESS_MODES: { OWNER_SESSION: "OWNER_SESSION"; PERSONAL_PRIVATE: "PERSONAL_PRIVATE" };
export const PRIVATE_ACCESS_TEXT: Record<"DENIED" | "UNVERIFIED" | "NOT_CONFIGURED" | "MODE_INVALID" | "SESSION_DISABLED" | "ORIGIN" | "MISMATCH", string>;
export function accessModeOf(session: { access_mode?: unknown } | null | undefined, controls: { access_mode?: unknown } | null | undefined): AccessMode;
export function rosterRefreshSourceText(accessMode: AccessMode | string | null | undefined): string;
export function waiverAccessView(controls: { access_mode?: unknown; owner_configured?: unknown; owner_authorized?: unknown; blocked_code?: unknown } | null | undefined):
  { privateMode: boolean; blockedText: string | null };

// V2.3.3.5A — owner session and structured error codes
export const OWNER_TEXT: Record<"LOCKED" | "REQUIRED" | "ORIGIN" | "RATE_LIMITED" | "NOT_CONFIGURED" | "INVALID", string>;
export function refreshCodeText(code: string | null | undefined): string | null;
export function ownerErrorText(code: string | null | undefined, status?: number): string | null;
export function waiverRefreshOwnerText(code: string | null | undefined): string | null;
export function waiverRefreshBlockedText(code: string | null | undefined, status?: number, accessMode?: AccessMode | null): string | null;
export const WAIVER_REFRESH_FAILED_TEXT: string;
export const SYNTHETIC_ACTIVE_TEXT: string;
export const SYNTHETIC_BADGE_TEXT: string;
export function syntheticProvidersView(controls: { synthetic_providers?: unknown } | null | undefined): { show: boolean; text: string | null };
export const REFRESH_START_TEXT: { UNCONFIRMED: string; NOT_FOUND: string; UNREAD: string };
export function isAmbiguousStartError(status: number, code: string | null | undefined): boolean;
export function matchingRefreshJob<J extends { state?: string | null; active?: boolean | null; client_request_id?: string | null }>(
  status: { job?: J | null } | null | undefined, clientRequestId: string | null | undefined): { outcome: "RUNNING" | "FINISHED" | "NOT_FOUND"; job: J | null };
export interface OwnerSessionView { configured: boolean | null; authorized: boolean; showUnlock: boolean; showLock: boolean; notConfigured: boolean;
  insecurePreview: boolean; accessMode?: AccessMode; privateMode?: boolean }
export function ownerSessionView(session: { configured?: unknown; authorized?: unknown; insecure_preview?: unknown; access_mode?: unknown } | null | undefined,
  controls: { owner_configured?: unknown; owner_authorized?: unknown; access_mode?: unknown } | null | undefined): OwnerSessionView;
export const ROSTER_REIMPORT_PROMPT: string;
export function staleRosterFlagView(input?: { flagPresent?: boolean; verifiedNewerImport?: boolean; flaggedRosterAsOf?: string | null }): {
  active: boolean; showReimportPrompt: boolean; flaggedRosterAsOf: string | null };

export interface JobStageView { key: string; label: string; state: string; message: string | null }
export interface JobResultView { active: boolean; tone: "running" | "failed" | "partial" | "success"; text: string; detail: string | null;
  stages: JobStageView[]; failed: string[] }
export function jobResultView(job: RefreshJob | null | undefined): JobResultView | null;

export interface ToolbarSource { source: string; label: string; readinessCode: string; readiness: string; lastSuccessText: string; age: string | null;
  detail: string | null; timeLabel: "last saved import" | "last refresh" | "last success"; detailShort: string | null; detailFull: string | null }
export interface ToolbarButton { id: string; label: string; scope: MatchupRefreshScope | null; primary: boolean; clientOnly: boolean; disabled: boolean;
  reason: string | null; hint?: string }
export interface RefreshToolbarView { sources: ToolbarSource[]; overall: { code: string; text: string; label: string }; buttons: ToolbarButton[];
  disabledReason: string | null; job: JobResultView | null; lastComplete: string; checkedText: string; footnote: string }
export function refreshToolbarView(status: MatchupRefreshStatus | null | undefined, nowMs?: number, options?: { busy?: boolean }): RefreshToolbarView;

export function confirmationText(scope: MatchupRefreshScope | string): { title: string; body: string[] };
export function isValidClientRequestId(value: unknown): boolean;
export function newClientRequestId(generate?: () => string | undefined): string;

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Row = any;
export function decisionReadiness(row: Row | null, gate?: { actionable?: boolean; reason?: string | null; protectedDrop?: boolean; limitReached?: boolean },
  rosterChanged?: boolean): DecisionReadiness;

export interface SignedFigure { before: number | null; after: number | null; diff: number | null; sign: "GAIN" | "LOSS" | "NO CHANGE" | "UNKNOWN"; text: string }
export interface ImpactComparison { complete: boolean; starts: SignedFigure; fp: SignedFigure; incompleteDates: string[]; note: string }
export function impactComparison(scenario: Row | null | undefined): ImpactComparison;

export interface AcquisitionStrategy { verified: boolean; limitReached: boolean; headline: string; limit: number | null; used: number | null;
  remaining: number | null; week: number | null; asOf: string; costText: string; reason: string | null; advice: string }
export function acquisitionStrategy(context: Row | null | undefined, options?: { nowMs?: number; readyMove?: boolean }): AcquisitionStrategy;

export interface MoveCardModel { key: string; index: number | null; move: Row | null; row: Row | null; add: string; drop: string;
  readiness: DecisionReadiness; impact: ImpactComparison; cost?: string; dropRisk?: string;
  dropRiskLabel?: string; next?: string }
export interface AlternativeModel extends MoveCardModel { startsText: string; fpText: string; lowerReason: string }
export interface BestMovesView { primary: MoveCardModel[]; alternatives: AlternativeModel[]; hold: { label: string; code?: string | null; text: string } | null }
export function bestMovesView(input: { moves?: Row[]; rows?: Row[]; scenarios?: Record<string, Row>; acquisition?: AcquisitionStrategy | null;
  rosterChanged?: boolean; noMove?: { text: string } | null }): BestMovesView;

export interface ActionCard { kind: "LINEUP" | "WAIVER MOVE" | "INJURY / IL"; id: string; action: string; players: string[];
  impact: { starts: string; fp: string }; reason: string; readiness: DecisionReadiness; next: string;
  summary?: boolean; link?: string; technical?: Array<{ label: string; value: string }> }
export function actionCenterCards(input: { lineup?: { data?: Row | null; loading?: boolean; error?: string | null; failure?: LineupFailureLike | null }; today: string;
  rosterPlayers?: Row[]; rows?: Row[]; scenarios?: Record<string, Row>; acquisition?: AcquisitionStrategy | null; noMove?: { text: string } | null;
  rosterChanged?: boolean; holdoverRows?: Row[]; capacity?: Row | null }): ActionCard[];

export interface OpportunityGroup { id: string; label: string; dates: string[]; usableStarts: string; confirmedOpen: string; unresolvedOpen: string;
  benchConflicts: string; incomplete: string[]; incompleteCount: number; partial: boolean }
export function weeklyOpportunitiesView(plan: Row | null | undefined, options: { today: string; yahooWeekDates?: string[] | null }): { groups: OpportunityGroup[]; note: string };

export function slotFits(slot: string | null | undefined, positions: string[] | null | undefined): boolean;
export interface TodayCell { code: "START" | "BENCH" | "HOLD" | "VERIFY"; text: string; reason: string }
export type RosterViewRow<T> = T & { today: TodayCell; today_sort: number; weekly: string; weekly_sort: number | null; status: string; next_game: string;
  protection: string; positions: string; next_game_badge: string | null; next_game_note: string | null;
  status_label: string; status_full: string | null };
export function rosterRowsView<T>(input: { rows?: T[]; lineup?: Row | null; today?: string | null; rosterChanged?: boolean }): RosterViewRow<T>[];
export function filterRosterView<T extends { player_name?: string }>(rows: T[], query?: string): T[];

export function analysisEvidenceText(confidence: { label?: string | null; reasons?: unknown[] | null } | null | undefined): string;
export function dropRiskLabel(explanation: Row | null | undefined): string;
export function bestMovesHeader(input: { view?: BestMovesView | null; acquisition?: AcquisitionStrategy | null; rosterChanged?: boolean }):
  { code: "READY" | "HOLD" | "BLOCKED" | "CONDITIONAL"; notice: string; acquisitionLine: string };
export function scrubNoDataChanged(message: string | null | undefined): string | null;
export function sharedTodayReason(rows: Array<{ today?: TodayCell }>): string | null;
export function analysisEvidenceParts(confidence: { label?: string | null; reasons?: unknown[] | null } | null | undefined): { prefix: string; label: string; gaps: string };

// Fix Round 2 (S-1, S-2, S-6)
export interface LineupFailureLike { status?: number | null; code?: string | null; message?: string | null; requestId?: string | null;
  details?: Record<string, unknown> | null }
export function displayText(value: unknown): string;
export function lineupFailureSummary(failure: LineupFailureLike | null, error?: string | null): { reason: string; technical: Array<{ label: string; value: string }> };
export function staleSavedDataText(input?: { lineupFailure?: LineupFailureLike | null; planFailure?: LineupFailureLike | null; rosterState?: string | null;
  rosterAsOf?: string | null }): string | null;
export function dedupeEvidence(items: string[] | null | undefined): string[];

// Fix Round 3 (DQ-1, DQ-4)
export function firstSentences(text: unknown, count?: number): string;
export const FAILED_REFRESH_TEXT: string;
