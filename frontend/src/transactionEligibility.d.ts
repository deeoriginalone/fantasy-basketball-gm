import type { RosterCapacity, TransactionEligibility, TransactionTypeName } from "./waiverTypes";

export const OWNER_BASIS: "OWNER_OBSERVED_RULE";
export const TRANSACTION_TYPES: TransactionTypeName[];
export const TRANSACTION_TYPE_LABELS: Record<TransactionTypeName, string>;
export const OWNER_CHIP: string;
export const OWNER_ALTERNATIVE_CHIP: string;
export const WEEKLY_LIMIT_TEXT: string;
export type TypeStatusState = "CLEAR" | "OWNER_OBSERVED_RULE" | "ADDITIONAL_CHECK_REQUIRED" | "BLOCKED" | "NOT_REPORTED";
export interface TypeStatus {
  type: string;
  label: string;
  state: TypeStatusState;
  state_text: string;
  chip: string;
  capacity: string;
  capacity_text: string;
  basis: string;
  actionable: boolean;
  owner: boolean;
  reasons: string[];
  unverified_checks: string[];
}
type Eligibility = TransactionEligibility | null | undefined;
export function eligibilityOf(payload: { transaction_eligibility?: TransactionEligibility | null; roster_capacity?: { transaction_eligibility?: TransactionEligibility | null } | null } | null | undefined): TransactionEligibility | null;
export function typeStatus(eligibility: Eligibility, type: string | null | undefined): TypeStatus;
export function transactionClear(eligibility: Eligibility): boolean;
export function typeActionable(eligibility: Eligibility, type: string | null | undefined): boolean;
export function rowChip(eligibility: Eligibility, type: string | null | undefined): string;
export interface TransactionStatusStrip { entries: TypeStatus[]; weeklyAdds: string; ownerRule: string | null; ownerNote: string | null; alternative: boolean }
export function transactionStatusStrip(eligibility: Eligibility, ownerCount?: number): TransactionStatusStrip;
export function weeklyLimitReached(eligibility: Eligibility): boolean;
export function ownerRuleCount(...payloads: unknown[]): number;
export function ownerAlternatives(eligibility: Eligibility, ownerCount?: number): { limit: number | null; count: number; alternative: boolean; note: string | null };
export function noticeSummary(eligibility: Eligibility): string;
export interface IlNotice { state: string; summary: string; ownerRule: string | null; strip: TransactionStatusStrip; reasons: string[] }
export function ilNotice(eligibility: Eligibility, ownerCount?: number): IlNotice | null;
export function displayVerdict(verdict: string | null | undefined, basis: string | null | undefined, eligibility: Eligibility,
  options?: { alternative?: boolean }): { code: string; text: string };
export interface Flexibility { R: number | null; I: number | null; M: number | null; adds: number | null; text: string }
export function rosterFlexibility(capacity: Partial<RosterCapacity> | null | undefined): Flexibility;
export function activationFlexibility(capacity: Partial<RosterCapacity> | null | undefined,
  input?: { activateId?: string | number | null; dropId?: string | number | null }): { keep: Flexibility; activate: Flexibility; delta: number | null };
