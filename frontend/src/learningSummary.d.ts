export type LearningLabel = "HISTORICAL BACKTEST" | "GENUINE PREGAME" | "SHADOW PREDICTION" | "SYNTHETIC TEST" | "INSUFFICIENT EVIDENCE";

export interface LearningCompactItem { label: LearningLabel | string; text: string; value: unknown }

export interface LearningLive {
  label?: string; status?: string; genuine_recorded?: number; genuine_evaluated?: number; shadow_recorded?: number;
  captured_at?: string | null; first_tipoff?: string | null; last_tipoff?: string | null;
  genuine_pending?: number; genuine_excluded?: number; genuine_participation_only?: number;
  evaluated_text?: string; headline?: string;
  evaluation?: { store_id: string; store_path: string; store_sha256: string; label: string; evaluation_cutoff: string };
}

export interface LearningErrorPattern { model: string; dimension: string; value: string; n: number; bias: number; label: string }
export interface LearningExperimentResult {
  id: string; hypothesis?: string; mae_difference?: number | null; mae_difference_ci?: number[] | null;
  promotion_verdict: string; reason?: string;
}
export interface LearningModelError { model: string; n: number; mae: number; rmse: number; bias: number }

export interface LearningSummary {
  schema: string;
  sha256: string;
  created_at: string;
  champion: string;
  promotion: string;
  banner: string | null;
  synthetic: boolean;
  labels: string[];
  compact: Record<string, LearningCompactItem>;
  live_predictions: LearningLive;
  details: {
    error_patterns?: LearningErrorPattern[];
    experiment_results?: LearningExperimentResult[];
    model_errors?: LearningModelError[];
    unavailable_dimensions?: string[];
  };
  sources?: Record<string, { file: string; sha256: string }>;
}

export interface LearningResponse { status: "AVAILABLE" | "NOT CONFIGURED" | "INSUFFICIENT EVIDENCE" | string; reason: string; summary: LearningSummary | null }

export const LEARNING_SUMMARY_PATH: string;
export const LEARNING_SCHEMA: string;
export const LEARNING_LABELS: readonly string[];
export const NO_LIVE: string;
export const DECISION_NOT_VERIFIABLE: string;
export const INSUFFICIENT: string;
export const COMPACT_ITEMS: readonly { key: string; title: string }[];
export function summaryProblem(summary: unknown): string | null;
export function detailsProblem(details: unknown): string | null;
export function normaliseResponse(body: unknown): LearningResponse;
export function fetchLearningSummary(signal?: AbortSignal, fetchImpl?: typeof fetch, timeoutMs?: number): Promise<LearningResponse>;
export function compactText(item: unknown): string;
export function liveStatusText(live: unknown): string;
export function signedFp(value: unknown): string;
export function ciText(ci: unknown): string;
export function pacificText(iso: unknown): string;
export const GENUINE_ZERO_EVALUATED: string;
export interface GenuineCountsView {
  available: boolean; label: string; headline: string; storeId: string | null; cutoff: string | null;
  rows: { title: string; text: string }[];
}
export function genuineCountsView(live: unknown, synthetic?: unknown): GenuineCountsView;
export interface EvaluationSection {
  title: string; label: string; headline: string; rows: { title: string; text: string }[];
}
export interface EvaluationSectionsView { available: boolean; present: boolean; sections: EvaluationSection[]; }
export function evaluationSectionsView(summary: unknown, now?: number): EvaluationSectionsView;
export const CHAMPION_STATUSES: readonly string[];
export const SHADOW_PROMOTIONS: readonly string[];
export function freshnessText(fresh: { state: string; as_of: string | null; assessed_at: string; expires_at: string | null;
  outcome_data_predates_tipoffs: boolean; label: string }, now?: number): string;
export function compactParts(item: unknown, synthetic: unknown): { text: string; label: string }[];
