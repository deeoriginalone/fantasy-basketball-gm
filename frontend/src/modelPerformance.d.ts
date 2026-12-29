export type EvidenceLabel = "HISTORICAL BACKTEST" | "LIVE FROZEN PREDICTION" | "UNVALIDATED ESTIMATE" | "INSUFFICIENT EVIDENCE";

export interface PerformanceMetric {
  label: EvidenceLabel | string;
  value: number | null;
  n?: number;
  unit?: string;
  kind?: string;
  status?: string;
  note?: string;
  [key: string]: unknown;
}

export interface PerformancePeriod {
  period: string;
  start: string;
  end: string;
  windows?: number[];
  window_span?: string;
  includes_tuning_windows?: boolean;
  tuning_window_span?: string;
  metrics: Record<string, PerformanceMetric>;
}

export interface CompletenessRow { item: string; status: string; detail: string; basis?: string }

export interface ModelPerformanceSummary {
  schema_version: string;
  sha256: string;
  created_at: string;
  latest_evaluated_game_date: string;
  as_of_label?: string;
  evaluation_window_span?: string;
  min_player_games: number;
  active_model: { name: string; version: string; description?: string; label?: string };
  last_evaluation: { latest_game_date: string; data_as_of?: string | null; summary_created_at?: string };
  current_challenger: { challenger: string | null; verdict: string | null; matchup_model?: string;
    challengers?: { model: string; status: string }[] };
  promotion_status: string;
  drift?: { status: string; window?: number | null; label?: string; rule?: string };
  live_frozen_predictions: PerformanceMetric;
  periods: PerformancePeriod[];
  counterfactual?: { lineup?: Record<string, unknown> | null; add_drop?: Record<string, unknown> | null };
  data_completeness?: CompletenessRow[];
  formulas?: Record<string, string>;
  validation?: Record<string, unknown>;
}

export interface ModelPerformanceResponse {
  status: "AVAILABLE" | "NOT CONFIGURED" | "INSUFFICIENT EVIDENCE" | string;
  reason?: string;
  source?: { file: string; sha256: string } | null;
  summary: ModelPerformanceSummary | null;
}

export interface MetricRow { key: string; title: string; signed: boolean; hint?: string }

export const EVIDENCE_LABELS: readonly EvidenceLabel[];
export const INSUFFICIENT: "INSUFFICIENT EVIDENCE";
export const PERIOD_ORDER: readonly string[];
export const METRIC_ROWS: readonly MetricRow[];
export function hasNumericEvidence(item: PerformanceMetric | null | undefined): boolean;
export function formatMetric(item: PerformanceMetric | null | undefined, options?: { signed?: boolean }): string;
export function responseHeadline(response: ModelPerformanceResponse | null | undefined): string;
export function orderedPeriods(summary: ModelPerformanceSummary | null | undefined): (PerformancePeriod | null)[];
export const AS_OF_PREFIX: string;
export function asOfText(summary: Partial<ModelPerformanceSummary> | null | undefined): string;
export function periodSpanText(period: Partial<PerformancePeriod> | null | undefined): string;
export function metricHint(row: MetricRow | null | undefined, periods: (PerformancePeriod | null)[] | null | undefined): string | undefined;
