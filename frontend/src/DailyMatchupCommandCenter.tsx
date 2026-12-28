import { useEffect, useMemo, useRef, useState } from "react";
import type { MutableRefObject, ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "./api";
import type { LineupActivationScenario, LineupAssignment, LineupContext, LineupPlanResponse, LineupResponse, LineupScenarioResponse, ScheduleCompletenessSummary } from "./lineupTypes";
import type { ScenarioWindow } from "./lineupTypes";
import type { SwapAnalysis, TransactionAnalysis, WaiverBoard } from "./waiverTypes";
import type { YahooRosterBaseline } from "./types";
import {
  analysisWindow,
  coverageText,
  formatFantasyDate,
  formatTimestamp,
  gamesHeading,
  isInWindow,
  isIsoDate,
  optimizationStatusText,
  pacificToday,
  playerGamesText,
  savedVsRecommended,
  scheduleCounts,
  scheduleImportedAt,
  scheduleLabel,
  shiftDate,
  statusText,
  ANALYSIS_WINDOWS,
  SINGLE_DATE_LABEL,
  TIMING_NOT_VERIFIED,
  apiFailureText,
  cardActionability,
  compareRowBlocker,
  scenarioKeyFor,
  scenarioMatchesDate,
  capacityGate,
  compareTargets,
  createLimiter,
  activationDropRequirement,
  formatAsOfDate,
  dropCandidates,
  fpDifferenceText,
  ilBlockerCards,
  lineupRecommendationState,
  noMoveReason,
  opportunityRows,
  postMoveDays,
  protectionFor,
  windowRequest,
  PROTECTION_OPTIONS,
  ROSTER_FILTERS,
  POINTS_BASIS,
  acquisitionView,
  addsConsumedNote,
  allHiddenText,
  availabilityCaveat,
  bestMoves,
  cautionBadge,
  filterRosterRows,
  gamesView,
  hiddenProtectedText,
  moveActionability,
  horizonStrategyLabel,
  opportunitySummary,
  permanentDropText,
  pointsView,
  readProtections,
  rosComparison,
  rosterRows,
  scenarioConflict,
  scenarioKeysToFetch,
  invalidateScenarioMode,
  sortRosterRows,
  usableStartsView,
  writeProtection,
  activationDropChoices,
  activationErrorView,
  activationRequestKey,
  activationScenarioReady,
  activationView,
  eligibilityBanner,
  eligibilityView,
  ilHoldoverRows,
  ACTIVATION_TIMING_NOT_VERIFIED,
  MODEL_SUPPORTED_HEADLINE,
} from "./matchupView.js";
import type { ActivationErrorView } from "./matchupView.js";
import { HORIZON_DEBOUNCE_MS, boundedCache, createDebouncer, createLatestGuard } from "./loadControl.js";
import { activationFlexibility, ownerRuleCount, transactionStatusStrip } from "./transactionEligibility.js";
import type { TransactionEligibility } from "./waiverTypes";
import type { AcquisitionView, AnalysisWindowId, OpportunityRow, HorizonMode, IlBlockerCard, Limiter, Protection, Protections, RosterRow, SavedVsRecommendedRow, StorageLike } from "./matchupView.js";

type Load<T> = { data: T | null; error: string | null; loading: boolean };
const idle = <T,>(): Load<T> => ({ data: null, error: null, loading: false });

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    const status = error.status ? ` (HTTP ${error.status})` : "";
    const request = error.requestId ? ` Request ID: ${error.requestId}.` : "";
    return `${error.message}${status}.${request}`;
  }
  return "The request failed unexpectedly.";
}

const isAbort = (error: unknown) => error instanceof ApiError && error.code === "ABORTED";

function Failure({ title, message, onRetry }: { title: string; message: string; onRetry: () => void }) {
  return <div className="notice notice-error matchup-failure" role="alert">
    <p><strong>{title}</strong> {message} Saved data was not changed.</p>
    <button type="button" className="button button-quiet" onClick={onRetry}>Retry</button>
  </div>;
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return <section className="panel waiver-panel matchup-section" aria-labelledby={id}>
    <h2 id={id}>{title}</h2>
    {children}
  </section>;
}

function List({ items, empty }: { items: string[]; empty: string }) {
  return items.length ? <ul className="matchup-list">{items.map((item, index) => <li key={`${index}-${item}`}>{item}</li>)}</ul> : <p className="muted">{empty}</p>;
}

function fpg(row: LineupAssignment): string {
  return row.historical_fp_g === null || row.historical_fp_g === undefined
    ? `Unavailable (${row.historical_fp_g_state})` : row.historical_fp_g.toFixed(2);
}

function comparisonDetail(row: SavedVsRecommendedRow | undefined): string {
  if (!row || row.change === "UNKNOWN" || row.saved_slot === null) return "saved slot not in the roster import";
  if (row.change === "SAME") return `already saved at ${row.saved_slot}`;
  return `saved ${row.saved_slot}, recommended ${row.recommended_slot}`;
}

const comparisonText = (row: SavedVsRecommendedRow | undefined) => `${row?.change ?? "UNKNOWN"} — ${comparisonDetail(row)}`;

function DateControls({ date, today, onDate, disabled }: {
  date: string; today: string; onDate: (value: string) => void; disabled: boolean;
}) {
  const range = analysisWindow(today);
  const prev = isIsoDate(date) ? shiftDate(date, -1) : today;
  const next = isIsoDate(date) ? shiftDate(date, 1) : today;
  return <div className="matchup-date-controls" role="group" aria-label="Fantasy date">
    <button type="button" className="button button-quiet" onClick={() => onDate(prev)} disabled={disabled || !isInWindow(prev, today)}>Previous day</button>
    <button type="button" className="button button-quiet" onClick={() => onDate(today)} disabled={disabled || date === today}>Today</button>
    <button type="button" className="button button-quiet" onClick={() => onDate(next)} disabled={disabled || !isInWindow(next, today)}>Next day</button>
    <label className="matchup-date-input">Fantasy date (Pacific)
      <input type="date" value={date} min={range.start} max={range.end} onChange={(event) => onDate(event.target.value)} />
    </label>
  </div>;
}

function CompletenessDetails({ completeness }: { completeness: ScheduleCompletenessSummary | undefined }) {
  if (!completeness) return <p>Schedule completeness: <strong>Not reported by this API version</strong> — zero-game days are treated as unknown.</p>;
  return <dl className="matchup-facts">
    <div><dt>Schedule completeness</dt><dd>{completeness.state}</dd></div>
    <div><dt>Season</dt><dd>{completeness.season ?? "Unknown"}</dd></div>
    <div><dt>Regular-season games</dt><dd>{completeness.regular_season_games} of {completeness.expected_regular_season_games}</dd></div>
    <div><dt>Teams</dt><dd>{completeness.teams} of {completeness.expected_teams}</dd></div>
    <div><dt>Schedule snapshot</dt><dd>{formatTimestamp(completeness.snapshot_imported_at)}</dd></div>
    <div><dt>Verified team assignments</dt><dd>{completeness.verified_team_assignments}</dd></div>
    <div><dt>Unverified team assignments</dt><dd>{completeness.unverified_team_assignments}</dd></div>
  </dl>;
}

type ScenarioEntry = { data?: LineupScenarioResponse; error?: string };

function browserStorage(): StorageLike | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function fp(value: number | null | undefined): string {
  return typeof value === "number" && Number.isFinite(value) ? value.toFixed(2) : "unknown";
}

/**
 * V2.2 R-DEV-01: the development preview identifier. VITE_FBGM_ENV_LABEL / VITE_FBGM_SOURCE_MARKER are set only for the
 * local preview container; production builds do not define them, so nothing renders there.
 */
const DEV_ENV_LABEL = import.meta.env.VITE_FBGM_ENV_LABEL;
const DEV_SOURCE_MARKER = import.meta.env.VITE_FBGM_SOURCE_MARKER;

function DevPreviewBanner() {
  if (!DEV_ENV_LABEL) return null;
  return <p className="wpm-dev-banner" data-testid="dev-preview-banner" role="note">
    <strong>{DEV_ENV_LABEL}</strong> · source {DEV_SOURCE_MARKER || "marker not set"} · not production
  </p>;
}

/** V2.2: the shared IL / transaction-eligibility issue, shown ONCE; full reasons in a keyboard-operable <details>. */
function EligibilityBanner({ banner }: { banner: NonNullable<ReturnType<typeof eligibilityBanner>> }) {
  return <div className="notice notice-warning wpm-eligibility-banner" data-testid="transaction-eligibility-banner" data-state={banner.state}>
    <p><strong>{banner.label}</strong> — {banner.summary}</p>
    {banner.owner_rule && <p className="wpm-owner-rule" data-testid="transaction-owner-rule">{banner.owner_rule}</p>}
    <details className="matchup-details"><summary>Why Yahoo confirmation is required ({banner.reasons.length || 1} reason(s))</summary>
      <List items={banner.reasons} empty={banner.headline} />
      <p><strong>Next check:</strong> {banner.next_check}</p>
    </details>
  </div>;
}

/** V2.2.1: the per-type transaction status (ADD ONLY / ADD + DROP / MOVE TO IL THEN ADD) and weekly adds, from the SAME object. */
function TransactionStatusStrip({ eligibility, ownerCount = 0 }: { eligibility: TransactionEligibility | null | undefined; ownerCount?: number }) {
  const strip = transactionStatusStrip(eligibility, ownerCount);
  return <div className="wpm-transaction-strip" data-testid="transaction-status-strip" aria-label="Transaction status by type">
    <ul>{strip.entries.map((entry) => <li key={entry.type} className={`is-${entry.state.toLowerCase()}`} data-type={entry.type} data-state={entry.state}>
      <strong>{entry.label} status</strong> — {entry.state_text} · {entry.capacity_text}</li>)}
      <li data-type="WEEKLY_ADDS">{strip.weeklyAdds}</li></ul>
    {strip.ownerNote && <p className="wpm-owner-note" data-testid="transaction-owner-alternatives" role="note">{strip.ownerNote}</p>}
  </div>;
}

/**
 * Fix round 1 (nit): a ref whose initial value is built once (React's useRef(factory()) would call the factory on
 * every render and discard the result).
 */
function useLazyRef<T>(factory: () => T): MutableRefObject<T> {
  const ref = useRef<T | null>(null);
  if (ref.current === null) ref.current = factory();
  return ref as MutableRefObject<T>;
}

/** V2.2.1 (D-05): a per-pair activation error is a typed state (HTTP 200 batch with an inline typed error). */
type ActivationEntry = { data?: LineupActivationScenario; error?: string; typed?: ActivationErrorView; loading?: boolean };

// V2.2.1 PERF-08: bounded client caches (LRU); sizes cover every window/mode of one page session.
const TX_CACHE_SIZE = 8;
const BOARD_CACHE_SIZE = 8;
const REPLACEMENT_CACHE_SIZE = 24;
const SCENARIO_CACHE_SIZE = 48;
const ACTIVATION_CACHE_SIZE = 16;

function MoveCard({ move, index, scenario, loading, acquisition, daily, row }: {
  move: SwapAnalysis; index: number; scenario: ScenarioEntry | undefined; loading: boolean; acquisition: AcquisitionView; daily: boolean;
  row: OpportunityRow | null;
}) {
  const explanation = move.comparison?.explanation ?? null;
  const add = move.add_player;
  const drop = move.drop_player;
  const games = gamesView(explanation);
  const scenarioState = scenario?.data ?? (scenario?.error ? { error: scenario.error } : null);
  const starts = usableStartsView(scenarioState);
  const points = pointsView(scenarioState);
  const longTerm = permanentDropText(explanation);
  const caution = cautionBadge(explanation);
  const conflict = scenarioConflict(move, scenarioState);
  // r2 F2: actionability comes from the card's opportunity row (Category A only), never from the card's own subset of gates.
  const gate = cardActionability({ row, baseGate: moveActionability(acquisition, conflict), daily });
  const ros = rosComparison(move);
  const headingId = `wpm-move-${index}`;
  return <article className="wpm-move" aria-labelledby={headingId} data-actionable={gate.actionable ? "true" : "false"}>
    <h3 id={headingId}>Move {index + 1}: DROP {drop.player_name} → ADD {add.player_name}</h3>
    {!gate.actionable && <p className="notice notice-warning"><strong>NOT ACTIONABLE</strong> — {gate.reason}</p>}
    {conflict && <p className={`wpm-badge ${conflict.blocking ? "wpm-conflict" : "wpm-caution"}`}>{conflict.text}</p>}
    {caution && <p className="wpm-badge wpm-caution">{caution}</p>}
    <p><strong>Backend decision:</strong> {move.decision}</p>
    {move.model_decision && move.model_decision !== move.decision && <p className="wpm-model-line">{MODEL_SUPPORTED_HEADLINE} Underlying model verdict: {move.model_decision}</p>}
    <p><strong>Why:</strong> {explanation?.primary_reason ?? "No reason reported."}</p>
    <p><strong>FP/G — backend blended value (estimate basis):</strong> {add.player_name} {fp(explanation?.add_production?.value)} vs {drop.player_name} {fp(explanation?.drop_production?.value)}
      {" "}· <strong>current season:</strong> {add.player_name} {fp(explanation?.add_production?.current_season_value)} vs {drop.player_name} {fp(explanation?.drop_production?.current_season_value)}</p>
    <p><strong>Games:</strong> {games.text}</p>
    {games.gap && <p className="wpm-gap">{games.gap}</p>}
    <p><strong>Usable starts (lineup scenario):</strong> {loading && !scenario ? "Checking the lineup scenario..." : starts.text}</p>
    {starts.detail && <p className="muted">{starts.detail}</p>}
    <p><strong>Points:</strong> {points.available ? <><strong>{points.label}</strong>: {points.text}</> : points.text}</p>
    {points.reasons.length > 0 && <ul className="matchup-list">{points.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>}
    <p><strong>Long-term cost:</strong> {longTerm.text}</p>
    {longTerm.extra.length > 0 && <ul className="matchup-list">{longTerm.extra.map((line) => <li key={line}>{line}</li>)}</ul>}
    <div className="wpm-ros" role="group" aria-label={`${ros.title} for ${drop.player_name}`}>
      <p><strong>{ros.title}</strong> <span className="muted">(separate from this window)</span></p>
      <ul className="matchup-list">{ros.lines.map((line) => <li key={line}>{line}</li>)}</ul>
      {ros.permanent && <p>{ros.permanent}</p>}
      <p className="muted">{ros.note}</p>
    </div>
    <p><strong>Availability:</strong> {availabilityCaveat(add)}</p>
    <p><strong>Weekly adds:</strong> {addsConsumedNote(acquisition)}</p>
    <details className="matchup-details"><summary>Evidence</summary>
      <p>{explanation?.statement ?? "No backend statement reported."}</p>
      <List items={move.reasons ?? []} empty="No backend reasons reported." />
      <List items={move.limitations ?? []} empty="No pair limitations reported." />
    </details>
  </article>;
}

// V2.2: ONE consolidated roster and lineup table (replaces the separate saved-vs-recommended table).
const SORT_COLUMNS: { key: keyof RosterRow; label: string }[] = [
  { key: "player_name", label: "PLAYER" },
  { key: "positions", label: "POSITION" },
  { key: "saved_slot", label: "SAVED SLOT" },
  { key: "recommended_slot", label: "RECOMMENDED SLOT" },
  { key: "game_today", label: "GAME TODAY" },
  { key: "next_game", label: "NEXT GAME" },
  { key: "historical_fp_g", label: "FP/G (current season)" },
  { key: "usable_starts", label: "USABLE STARTS" },
  { key: "il_status", label: "IL STATUS" },
  { key: "protection", label: "PROTECTION" },
  { key: "action", label: "RECOMMENDED ACTION" },
];

function windowGamesText(row: RosterRow): string {
  if (row.window_games === null) return "Plan not loaded";
  if (row.unknown_days && row.window_games === 0) return `unknown (${row.unknown_days} day(s) unverified)`;
  return row.unknown_days ? `${row.window_games} known (+${row.unknown_days} day(s) unknown)` : String(row.window_games);
}

function usableStartsText(row: RosterRow): string {
  if (row.usable_starts === null) return "Plan not loaded";
  return row.unknown_days ? `${row.usable_starts} known (+${row.unknown_days} day(s) unknown)` : String(row.usable_starts);
}

type WaiverLoad<T> = Load<T> & { key: string | null; failure: unknown };
const idleWaiver = <T,>(): WaiverLoad<T> => ({ ...idle<T>(), key: null, failure: null });
type ReplacementEntry = { data?: WaiverBoard; error?: string; loading?: boolean };

function signedCount(value: number | null | undefined): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "unknown";
  return value > 0 ? `+${value}` : value < 0 ? `−${Math.abs(value)}` : "0";
}

function scenarioCells(entry: ScenarioEntry | undefined, key: string | null, loading: boolean) {
  if (!key) return { games: "Not checked (no drop determined)", starts: "Not checked (no drop determined)", fp: { available: false, label: null, text: "NOT ESTIMABLE", reasons: ["No drop is determined for this target."] } };
  if (!entry) {
    // QA D3: rows outside the checked 5-pair scenario batch are not failures; point to the per-player comparison.
    const text = loading ? "Checking..." : "Not in checked batch — use Compare a player";
    return { games: text, starts: text, fp: { available: false, label: null, text: "NOT ESTIMABLE", reasons: [] as string[] } };
  }
  const state = entry.data ?? { error: entry.error };
  const fp = fpDifferenceText(state);
  if (entry.error || !entry.data) return { games: "NOT VERIFIED", starts: "NOT VERIFIED", fp };
  const totals = entry.data.totals;
  if (totals.state !== "COMPLETE") return { games: `${signedCount(totals.scheduled_games_delta)} known (incomplete)`, starts: "USABLE STARTS NOT VERIFIED", fp };
  return { games: signedCount(totals.scheduled_games_delta), starts: `${signedCount(totals.usable_starts_delta)} (${totals.baseline_usable_starts} → ${totals.scenario_usable_starts})`, fp };
}

function FpCell({ fp }: { fp: ReturnType<typeof fpDifferenceText> }) {
  return fp.available ? <><strong>{fp.text}</strong><small>{fp.label}</small></>
    : <><strong>{fp.text}</strong>{fp.reasons.length > 0 && <small>{fp.reasons[0]}</small>}</>;
}

function IlCard({ card }: { card: IlBlockerCard }) {
  const title = card.player_name ? `ROSTER BLOCKER: ${card.player_name} in ${card.slot}` : "ROSTER BLOCKER: ROSTER CAPACITY NOT AVAILABLE";
  return <article className="wpm-il-card" aria-label={title}>
    <h3>{title}</h3>
    <dl className="matchup-facts">
      {card.player_name && <div><dt>Player</dt><dd>{card.player_name}</dd></div>}
      {card.slot && <div><dt>Slot</dt><dd>{card.slot}</dd></div>}
      <div><dt>Status</dt><dd>{card.status}</dd></div>
      <div><dt>Eligibility</dt><dd>{card.eligibility}</dd></div>
      <div><dt>Snapshot</dt><dd>{card.snapshot}</dd></div>
    </dl>
    <p><strong>Rule:</strong> {card.rule}</p>
    <p><strong>Unblock:</strong> {card.unblock}</p>
    {card.blocker && <p className="muted">Backend blocker: {card.blocker}</p>}
  </article>;
}

export function DailyMatchupCommandCenter() {
  const [context, setContext] = useState<Load<LineupContext>>({ ...idle<LineupContext>(), loading: true });
  const [contextRetry, setContextRetry] = useState(0);
  const [date, setDate] = useState<string>("");
  const [lineup, setLineup] = useState<Load<LineupResponse>>(idle<LineupResponse>());
  const [lineupRetry, setLineupRetry] = useState(0);
  const [plan, setPlan] = useState<Load<LineupPlanResponse>>(idle<LineupPlanResponse>());
  const [planRetry, setPlanRetry] = useState(0);
  const [roster, setRoster] = useState<Load<YahooRosterBaseline>>(idle<YahooRosterBaseline>());
  const [rosterRetry, setRosterRetry] = useState(0);
  const [windowId, setWindowId] = useState<AnalysisWindowId>("this_week");
  // V2.2.1 PERF-07: the radio shows the pending choice at once; the window (and its reads) commit after the debounce.
  const [pendingWindow, setPendingWindow] = useState<AnalysisWindowId>("this_week");
  // V2.2.1 PERF-06: each new read supersedes the previous one; a slower older response is never applied.
  const txGuard = useLazyRef(createLatestGuard).current;
  const boardGuard = useLazyRef(createLatestGuard).current;
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [transactions, setTransactions] = useState<Load<TransactionAnalysis> & { mode: AnalysisWindowId | null; failure: unknown }>({ ...idle<TransactionAnalysis>(), mode: null, failure: null });
  const [transactionsRetry, setTransactionsRetry] = useState(0);
  // r2 D-02: one successful transactions response per waiver mode for this page session (failures are never cached;
  // Retry forces a re-read). TODAY / TOMORROW / REST OF WEEK share mode this_week, so switching among them never re-reads.
  const txCache = useLazyRef(() => boundedCache<TransactionAnalysis>(TX_CACHE_SIZE));
  const txForce = useRef(false);
  const [txFromCache, setTxFromCache] = useState(false);
  const [board, setBoard] = useState<WaiverLoad<WaiverBoard>>(idleWaiver<WaiverBoard>());
  const [boardRetry, setBoardRetry] = useState(0);
  const boardCache = useLazyRef(() => boundedCache<WaiverBoard>(BOARD_CACHE_SIZE));
  const [replacements, setReplacements] = useState<Record<string, ReplacementEntry>>({});
  const replacementCache = useLazyRef(() => boundedCache<ReplacementEntry>(REPLACEMENT_CACHE_SIZE));
  // r2 D-01: one in-flight replacements read per drop+mode, shared by the drop-candidate list and COMPARE A PLAYER.
  const replacementInflight = useLazyRef(() => new Map<string, { promise: Promise<WaiverBoard>; controller: AbortController; users: number }>());
  const [replacementRetry, setReplacementRetry] = useState(0);
  const [scenarios, setScenarios] = useState<Record<string, ScenarioEntry>>({});
  const [scenarioLoading, setScenarioLoading] = useState<string | null>(null);
  const scenarioCache = useLazyRef(() => boundedCache<ScenarioEntry>(SCENARIO_CACHE_SIZE));
  // Bumped by RETRY LINEUP SCENARIO and whenever a window's moves reload, so failed or stale reads are re-read.
  const [scenarioEpoch, setScenarioEpoch] = useState(0);
  const [protections, setProtections] = useState<Protections>({});
  const [query, setQuery] = useState("");
  const [rosterFilter, setRosterFilter] = useState("ALL");
  const [sort, setSort] = useState<{ key: keyof RosterRow; direction: "asc" | "desc" } | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  const [postMoveKey, setPostMoveKey] = useState<string>("");
  const [compareDrop, setCompareDrop] = useState<string>("");
  const [compareRetry, setCompareRetry] = useState(0);
  const [compareScenarios, setCompareScenarios] = useState<Load<Record<string, ScenarioEntry>> & { key: string | null }>({ ...idle<Record<string, ScenarioEntry>>(), key: null });
  // At most two heavy waiver/scenario reads run at once; the rest queue (aborted reads release their slot).
  const limiter = useRef<Limiter>(createLimiter(2)).current;
  const sharedReplacements = (key: string) => {
    let entry = replacementInflight.current.get(key);
    if (!entry) {
      const controller = new AbortController();
      const [dropId, mode] = key.split(":");
      const promise = limiter(() => api.getWaiverReplacements(Number(dropId), mode as HorizonMode, controller.signal));
      const created = { promise, controller, users: 0 };
      entry = created;
      replacementInflight.current.set(key, created);
      promise.then(() => undefined, () => undefined).finally(() => {
        if (replacementInflight.current.get(key) === created) replacementInflight.current.delete(key);
      });
    }
    const shared = entry;
    shared.users += 1;
    let released = false;
    // The read is aborted only when its last consumer lets go of it.
    const release = () => {
      if (released) return;
      released = true;
      shared.users -= 1;
      if (shared.users <= 0 && replacementInflight.current.get(key) === shared) {
        replacementInflight.current.delete(key);
        shared.controller.abort();
      }
    };
    return { promise: shared.promise, release };
  };

  const ctx = context.data;
  const today = ctx?.pacific_today && isIsoDate(ctx.pacific_today) ? ctx.pacific_today : pacificToday();
  const req = windowRequest(windowId, today) ?? windowRequest("this_week", today)!;
  const waiverMode = req.waiverMode;

  useEffect(() => {
    const controller = new AbortController();
    setContext({ data: null, error: null, loading: true });
    api.getLineupContext(controller.signal).then((data) => {
      setContext({ data, error: null, loading: false });
      setDate((current) => current || data.pacific_today);
    }).catch((error) => {
      if (!isAbort(error)) setContext({ data: null, error: errorText(error), loading: false });
    });
    return () => controller.abort();
  }, [contextRetry]);

  // A window change moves the daily lineup to the window's lineup date (TOMORROW reads today + 1).
  // V2.2.1 PERF-07: rapid switches commit once (the last choice) after HORIZON_DEBOUNCE_MS.
  const commitWindow = useRef<(id: AnalysisWindowId) => void>(() => undefined);
  commitWindow.current = (id: AnalysisWindowId) => {
    setWindowId(id);
    const next = windowRequest(id, today);
    if (next) setDate(next.lineupDate);
  };
  const debouncedWindow = useLazyRef(() => createDebouncer<AnalysisWindowId>((id) => commitWindow.current(id), HORIZON_DEBOUNCE_MS)).current;
  useEffect(() => () => debouncedWindow.cancel(), [debouncedWindow]);
  const selectWindow = (id: AnalysisWindowId) => {
    setPendingWindow(id);
    debouncedWindow(id);
  };

  const dateValid = isInWindow(date, today);

  // V2.2.1 PERF-01: the daily lineup, the 14-day plan and the waiver reads start together (none needs another's data);
  // the backend admits one heavy read at a time and shares one cached waiver context across them.
  useEffect(() => {
    if (!ctx || !dateValid) return;
    const controller = new AbortController();
    setLineup((current) => ({ data: current.data, error: null, loading: true }));
    api.getLineup(ctx.league_key, ctx.team_key, date, controller.signal).then((data) => {
      setLineup({ data, error: null, loading: false });
    }).catch((error) => {
      if (isAbort(error)) return;
      setLineup({ data: null, error: errorText(error), loading: false });
    });
    return () => controller.abort();
  }, [ctx, date, dateValid, lineupRetry]);

  useEffect(() => {
    if (!ctx) return;
    const controller = new AbortController();
    setPlan({ data: null, error: null, loading: true });
    api.getLineupPlan(ctx.league_key, ctx.team_key, controller.signal).then((data) => {
      setPlan({ data, error: null, loading: false });
    }).catch((error) => {
      if (isAbort(error)) return;
      setPlan({ data: null, error: errorText(error), loading: false });
    });
    return () => controller.abort();
  }, [ctx, planRetry]);

  // Supported pairs: one waiver transactions read per window selection (daily windows read this_week); it does not wait for the plan.
  useEffect(() => {
    if (!ctx) return;
    const token = txGuard.begin(`${windowId}:${waiverMode}`);
    const cached = txCache.current.get(waiverMode);
    if (cached && !txForce.current) {
      setTxFromCache(true);
      setTransactions({ data: cached, error: null, loading: false, mode: windowId, failure: null });
      return;
    }
    txForce.current = false;
    const controller = new AbortController();
    setTransactions({ data: null, error: null, loading: true, mode: windowId, failure: null });
    limiter(() => api.getWaiverTransactions(waiverMode, controller.signal)).then((data) => {
      if (!txGuard.isCurrent(token)) return;
      txCache.current.set(waiverMode, data);
      setTxFromCache(false);
      // The mode's moves reloaded: cached scenario reads (successes included) for every window on this mode are no longer trusted.
      for (const item of ANALYSIS_WINDOWS) {
        if (windowRequest(item.id, today)?.waiverMode !== waiverMode) continue;
        const kept = invalidateScenarioMode(scenarioCache.current.snapshot(), item.id);
        for (const key of scenarioCache.current.keys()) if (!(key in kept)) scenarioCache.current.delete(key);
      }
      setScenarioEpoch((value) => value + 1);
      setTransactions({ data, error: null, loading: false, mode: windowId, failure: null });
    }).catch((error) => {
      if (!isAbort(error) && txGuard.isCurrent(token)) setTransactions({ data: null, error: apiFailureText(error), loading: false, mode: windowId, failure: error });
    });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ctx, windowId, waiverMode, transactionsRetry, limiter]);

  // Named candidates: the waiver board for the window's waiver mode (cached per mode; failures are not cached).
  useEffect(() => {
    if (!ctx) return;
    const token = boardGuard.begin(waiverMode);
    const cached = boardCache.current.get(waiverMode);
    if (cached) {
      setBoard({ data: cached, error: null, loading: false, key: waiverMode, failure: null });
      return;
    }
    const controller = new AbortController();
    setBoard({ data: null, error: null, loading: true, key: waiverMode, failure: null });
    limiter(() => api.getWaivers(waiverMode, controller.signal)).then((data) => {
      if (!boardGuard.isCurrent(token)) return;
      boardCache.current.set(waiverMode, data);
      setBoard({ data, error: null, loading: false, key: waiverMode, failure: null });
    }).catch((error) => {
      if (!isAbort(error) && boardGuard.isCurrent(token)) setBoard({ data: null, error: apiFailureText(error), loading: false, key: waiverMode, failure: error });
    });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ctx, waiverMode, boardRetry, limiter]);

  useEffect(() => {
    if (ctx) setProtections(readProtections(browserStorage(), ctx.team_key));
  }, [ctx]);

  useEffect(() => {
    if (!ctx) return;
    const controller = new AbortController();
    setRoster({ data: null, error: null, loading: true });
    api.getRosters(ctx.league_key, controller.signal).then((rows) => {
      const team = rows.find((row) => row.team_key === ctx.team_key) ?? null;
      setRoster({ data: team, error: team ? null : "The configured team has no persisted Yahoo roster.", loading: false });
    }).catch((error) => {
      if (!isAbort(error)) setRoster({ data: null, error: errorText(error), loading: false });
    });
    return () => controller.abort();
  }, [ctx, rosterRetry]);

  const data = lineup.data && lineup.data.fantasy_date === date ? lineup.data : null;
  const allRows = useMemo(() => data ? [...data.recommended_starters, ...data.recommended_bench] : [], [data]);
  const diff = useMemo(() => data ? savedVsRecommended(roster.data?.players ?? null, data.recommended_starters, data.recommended_bench) : [],
    [data, roster.data]);
  const diffById = new Map(diff.map((row) => [row.player_id, row]));
  const counts = scheduleCounts(allRows);
  const scheduleImport = scheduleImportedAt(data);
  const rosterAsOf = roster.data ? formatTimestamp(roster.data.roster_as_of) : "unknown";
  const range = analysisWindow(today);

  // Data is used only for the window it was read for, so a window switch never pairs old moves with the new window.
  const txData = transactions.mode === windowId ? transactions.data : null;
  const txSettled = transactions.mode === windowId && !transactions.loading;
  const boardData = board.key === waiverMode ? board.data : null;
  const boardSettled = board.key === waiverMode && !board.loading;
  const best = useMemo(() => bestMoves(txData, protections), [txData, protections]);
  const acquisition = acquisitionView(txData?.acquisition_context ?? null, waiverMode, new Date(), txData?.data_quality ?? null);
  const windowDates = req.dates;
  const rosterNames = useMemo(() => allRows.map((row) => ({ player_id: row.player_id, player_name: row.player_name })), [allRows]);

  // Drop candidates (<= 3) from backend data + protection settings; each gets one per-drop replacements read.
  const drops = useMemo(() => (txSettled && boardSettled)
    ? dropCandidates({ board: boardData, transactions: txData, protections, roster: rosterNames, limit: 3 }) : [],
  [txSettled, boardSettled, boardData, txData, protections, rosterNames]);
  const dropKeys = drops.map((drop) => `${drop.player_id}:${waiverMode}`).join("|");

  useEffect(() => {
    if (!ctx || !dropKeys) return;
    const keys = dropKeys.split("|");
    const cache = replacementCache.current;
    for (const key of keys) if (cache.peek(key)?.error) cache.delete(key);
    const missing = keys.filter((key) => !cache.has(key));
    for (const key of missing) cache.set(key, { loading: true });
    setReplacements(cache.snapshot());
    const releases: (() => void)[] = [];
    for (const key of missing) {
      const shared = sharedReplacements(key);
      releases.push(shared.release);
      shared.promise.then((data) => {
        cache.set(key, { data });
        setReplacements(cache.snapshot());
      }).catch((error) => {
        if (isAbort(error)) {
          cache.delete(key);
          return;
        }
        cache.set(key, { error: apiFailureText(error) });
        setReplacements(cache.snapshot());
      });
    }
    return () => {
      for (const release of releases) release();
      for (const key of missing) if (cache.peek(key)?.loading) cache.delete(key);
    };
  }, [ctx, dropKeys, replacementRetry, limiter]);

  const replacementList = dropKeys ? dropKeys.split("|").map((key) => replacements[key]) : [];
  const waiverSettled = txSettled && boardSettled && replacementList.every((entry) => entry && !entry.loading);
  const replacementData = replacementList.map((entry) => entry?.data ?? null);
  const scenarioDate = req.dates[0] ?? null;
  const rowInput = { windowId, transactions: txData, board: boardData, replacements: replacementData, protections, acquisition, scenarioDate };
  // Pairs to check come from the rows before any scenario is known, so a scenario result never changes which pairs are read.
  const plannedRows = useMemo(() => waiverSettled ? opportunityRows({ ...rowInput, scenarios: {}, planning: true }) : [],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [waiverSettled, windowId, scenarioDate, txData, boardData, replacementData.map((item) => (item ? "1" : "0")).join(""), protections, acquisition.actionable]);
  const scenarioKeys = plannedRows.map((row) => row.scenarioKey).filter((key): key is string => key !== null).slice(0, 5).join("|");

  // Lineup scenario: ONE batched read (<= 5 pairs) for the table's first pairs in the current window; cached per add/drop/window.
  useEffect(() => {
    if (!ctx || !scenarioKeys) return;
    // Failed reads are never cached: they are cleared here and read again (retry, window re-select, reload).
    const cache = scenarioCache.current;
    const missing = scenarioKeysToFetch(scenarioKeys.split("|"), cache.snapshot());
    for (const key of missing) cache.delete(key);
    setScenarios(cache.snapshot());
    if (!missing.length) return;
    const window = missing[0].split(":")[2] as ScenarioWindow;
    const pairs = missing.map((key) => ({ add: Number(key.split(":")[0]), drop: Number(key.split(":")[1]) }));
    const controller = new AbortController();
    setScenarioLoading(scenarioKeys);
    limiter(() => api.getLineupScenarios(ctx.league_key, ctx.team_key, pairs, window, controller.signal)).then((batch) => {
      for (const key of missing) {
        const [add, drop] = key.split(":").map(Number);
        const result = batch.results.find((item) => item.add_player_id === add && item.drop_player_id === drop);
        cache.set(key, result?.scenario ? { data: result.scenario }
          : { error: result?.error ? `${result.error.detail} (HTTP ${result.error.status_code}).` : "The pair was not returned by the scenario read." });
      }
      setScenarios(cache.snapshot());
      setScenarioLoading(null);
    }).catch((error) => {
      if (isAbort(error)) return;
      for (const key of missing) cache.set(key, { error: apiFailureText(error) });
      setScenarios(cache.snapshot());
      setScenarioLoading(null);
    });
    return () => {
      controller.abort();
      setScenarioLoading(null);
    };
  }, [ctx, scenarioKeys, scenarioEpoch, limiter]);

  // V2.2.1 PERF-05: the table renders as soon as the transactions read settles; board and replacement rows join as they
  // arrive. Which pairs get a lineup check is still planned only once every waiver read has settled (plannedRows).
  const replacementState = replacementList.map((entry) => (entry?.data ? "d" : entry?.error ? "e" : "l")).join("");
  const rows = useMemo(() => txSettled ? opportunityRows({ ...rowInput, scenarios }) : [],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [txSettled, windowId, scenarioDate, txData, boardData, dropKeys, replacementState, protections, acquisition.actionable, scenarios]);
  const capacity = txData?.roster_capacity ?? boardData?.roster_capacity ?? null;
  const ilCards = useMemo(() => ilBlockerCards(capacity), [capacity]);
  // r2 F1: while a listed pair's lineup check is still pending, no "no move" verdict is given either.
  const scenarioPending = Boolean(scenarioKeys) && scenarioKeys.split("|").some((key) => !scenarios[key]);
  const noMove = waiverSettled && !scenarioPending ? noMoveReason({ rows, transactions: txData, board: boardData, failed: Boolean(transactions.error) }) : null;
  const rowByPair = new Map(rows.filter((row) => row.source === "top").map((row) => [row.key, row]));
  const scenarioRows = rows.filter((row) => row.scenarioKey && scenarios[row.scenarioKey]?.data);
  const postMove = (postMoveKey && scenarios[postMoveKey]?.data) || (scenarioRows[0]?.scenarioKey ? scenarios[scenarioRows[0].scenarioKey]?.data : null) || null;
  const postMoveRows = postMoveDays(postMove);

  // COMPARE A PLAYER: one replacements read for the chosen roster player + one scenario batch for its top <= 5 targets.
  const compareKey = compareDrop ? `${compareDrop}:${waiverMode}` : "";
  const [compare, setCompare] = useState<Load<WaiverBoard> & { key: string | null }>({ ...idle<WaiverBoard>(), key: null });
  useEffect(() => {
    if (!ctx || !compareKey) return;
    const cached = replacementCache.current.get(compareKey)?.data;
    if (cached) {
      setCompare({ data: cached, error: null, loading: false, key: compareKey });
      return;
    }
    setCompare({ data: null, error: null, loading: true, key: compareKey });
    const shared = sharedReplacements(compareKey);
    let active = true;
    shared.promise.then((data) => {
      replacementCache.current.set(compareKey, { data });
      if (active) setCompare({ data, error: null, loading: false, key: compareKey });
    }).catch((error) => {
      if (active && !isAbort(error)) setCompare({ data: null, error: apiFailureText(error), loading: false, key: compareKey });
    });
    return () => {
      active = false;
      shared.release();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ctx, compareKey, compareRetry, limiter]);
  const compareData = compare.key === compareKey ? compare.data : null;
  const targets = useMemo(() => compareTargets(compareData, 5), [compareData]);
  const compareScenarioKey = targets.length && compareDrop ? `${targets.map((t) => `${t.player_id}:${compareDrop}`).join(",")}:${windowId}:${scenarioDate ?? ""}` : "";
  useEffect(() => {
    if (!ctx || !compareScenarioKey) return;
    const controller = new AbortController();
    const pairs = targets.map((target) => ({ add: target.player_id, drop: Number(compareDrop) }));
    setCompareScenarios({ data: null, error: null, loading: true, key: compareScenarioKey });
    limiter(() => api.getLineupScenarios(ctx.league_key, ctx.team_key, pairs, req.scenarioWindow, controller.signal)).then((batch) => {
      const map: Record<string, ScenarioEntry> = {};
      for (const result of batch.results) {
        map[String(result.add_player_id)] = result.scenario && scenarioMatchesDate(result.scenario, scenarioDate) ? { data: result.scenario }
          : result.scenario ? { error: `The lineup scenario is for ${result.scenario.window_start ?? "an unknown date"}, not ${scenarioDate}.` }
          : { error: result.error ? `${result.error.detail} (HTTP ${result.error.status_code}).` : "Not returned." };
      }
      setCompareScenarios({ data: map, error: null, loading: false, key: compareScenarioKey });
    }).catch((error) => {
      if (!isAbort(error)) setCompareScenarios({ data: null, error: apiFailureText(error), loading: false, key: compareScenarioKey });
    });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ctx, compareScenarioKey, compareRetry, limiter]);
  const compareScenarioMap = compareScenarios.key === compareScenarioKey ? compareScenarios.data : null;
  const compareGate = capacityGate(compareData?.roster_capacity ?? null);
  const compareChoices = useMemo(() => {
    const seen = new Set<string>();
    const list: { id: string; name: string }[] = [];
    for (const row of allRows) if (!seen.has(row.player_id)) { seen.add(row.player_id); list.push({ id: row.player_id, name: row.player_name }); }
    for (const player of roster.data?.players ?? []) {
      const id = player.id === null || player.id === undefined ? null : String(player.id);
      if (id && !seen.has(id)) { seen.add(id); list.push({ id, name: player.player_name ?? id }); }
    }
    return list;
  }, [allRows, roster.data]);

  // ---- V2.2 IL HOLDOVER STRATEGY: KEEP IN IL (baseline) vs ACTIVATE (backend activation scenario; GET only) ----
  const eligibility = useMemo(() => eligibilityView(txData ?? (capacity ? { roster_capacity: capacity } : data)), [txData, capacity, data]);
  // Shown once, only when roster capacity itself is open (a closed capacity gate already has its own roster-blocker cards).
  const eligibilityNotice = capacity && capacityGate(capacity).open ? eligibilityBanner(eligibility) : null;
  const holdoverRows = useMemo(() => ilHoldoverRows({ lineup: data, capacity, plan: plan.data }), [data, capacity, plan.data]);
  const [activateChoice, setActivateChoice] = useState<string>("");
  const activateId = holdoverRows.some((row) => row.player_id === activateChoice) ? activateChoice
    : (holdoverRows.find((row) => row.holdover) ?? holdoverRows[0])?.player_id ?? "";
  const namesById = useMemo(() => Object.fromEntries(compareChoices.map((choice) => [choice.id, choice.name])), [compareChoices]);
  const requiresDrop = activationDropRequirement(capacity);
  const activationChoices = useMemo(() => activationDropChoices({
    roster: compareChoices.map((choice) => ({ player_id: choice.id, player_name: choice.name })),
    activateId, injuryIds: holdoverRows.map((row) => row.player_id), protections, requiresDrop,
  }), [compareChoices, activateId, holdoverRows, protections, requiresDrop]);
  // V2.2.1: null = the user has not chosen. Nothing is ever pre-selected, even when a drop is required.
  const [activationDropChoice, setActivationDropChoice] = useState<string | null>(null);
  const requestedDrop = activationDropChoice ?? "";
  const activationDrop = requiresDrop === true && activationChoices.options.some((option) => option.player_id === requestedDrop) ? requestedDrop : "";
  // Guardian r1 MINOR-5: the same signal the backend activation validation uses (open non-injury roster spots).
  // V2.2.1: the scenario runs only once ready (a required drop picked explicitly; no drop sent when none is needed).
  const activationReady = activationScenarioReady({ activateId, drop: activationDrop, requiresDrop });
  // MINOR-7: a canonical request key, so an identical activate:drop request is never read twice.
  const activationKey = activationReady ? `${activationRequestKey([{ activate: activateId, drop: activationDrop || null }])}|${req.scenarioWindow}` : "";
  const flexibility = useMemo(() => activationFlexibility(capacity, { activateId, dropId: activationDrop || null }), [capacity, activateId, activationDrop]);
  const activationCache = useLazyRef(() => boundedCache<ActivationEntry>(ACTIVATION_CACHE_SIZE));
  const [activations, setActivations] = useState<Record<string, ActivationEntry>>({});
  const [activationRetry, setActivationRetry] = useState(0);
  useEffect(() => {
    if (!ctx || !activationKey) return;
    const cache = activationCache.current;
    if (cache.get(activationKey)?.data || cache.peek(activationKey)?.typed) {
      setActivations(cache.snapshot());
      return;
    }
    const act = activateId;
    const dropId = activationDrop;
    const window = req.scenarioWindow;
    const controller = new AbortController();
    cache.set(activationKey, { loading: true });
    setActivations(cache.snapshot());
    limiter(() => api.getLineupScenarios(ctx.league_key, ctx.team_key, [], window as ScenarioWindow, controller.signal,
      [{ activate: Number(act), drop: dropId ? Number(dropId) : null }])).then((batch) => {
      const result = (batch.activations ?? []).find((item) => String(item.activate_player_id) === act);
      // D-05: a per-pair activation error is a typed state (deterministic validation; not retried).
      cache.set(activationKey, result?.scenario ? { data: result.scenario }
        : result?.error ? { typed: activationErrorView(result.error) }
          : { error: "The activation was not returned by the scenario read." });
      setActivations(cache.snapshot());
    }).catch((error) => {
      if (isAbort(error)) {
        cache.delete(activationKey);
        return;
      }
      // Failures are never cached as results; RETRY re-reads.
      cache.set(activationKey, { error: apiFailureText(error) });
      setActivations(cache.snapshot());
    });
    return () => {
      controller.abort();
      if (cache.peek(activationKey)?.loading) cache.delete(activationKey);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ctx, activationKey, activationRetry, limiter]);
  const activationEntry = activationKey ? activations[activationKey] : undefined;
  const activation = activationEntry?.data ? activationView(activationEntry.data, namesById) : null;
  const activationRow = holdoverRows.find((row) => row.player_id === activateId) ?? null;

  const opportunities = useMemo(() => opportunitySummary(plan.data?.days ?? null, windowDates), [plan.data, windowDates]);
  const tableRows = useMemo(() => {
    const rows = rosterRows({ lineup: data, plan: plan.data, dates: windowDates, rosterPlayers: roster.data?.players ?? null,
      protections, moves: best.moves, transactions: txData, eligibility });
    const filtered = filterRosterRows(rows, { query, action: rosterFilter });
    return sort ? sortRosterRows(filtered, sort.key, sort.direction) : filtered;
  }, [data, plan.data, windowDates, roster.data, protections, best.moves, txData, capacity, eligibility, query, rosterFilter, sort]);

  const setProtection = (playerId: string | null, value: Protection) => {
    if (!ctx || playerId === null) return;
    setProtections((current) => writeProtection(browserStorage(), ctx.team_key, current, playerId, value));
  };
  const toggleSort = (key: keyof RosterRow) => setSort((current) =>
    current?.key === key ? { key, direction: current.direction === "asc" ? "desc" : "asc" } : { key, direction: "asc" });
  const toggleExpanded = (id: string) => setExpanded((current) => {
    const next = new Set(current);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const horizonLabel = req.label;
  const recommendation = lineupRecommendationState(data);
  const savedById = new Map((data?.current_lineup_state === "DATE_SPECIFIC_SAVED_ASSIGNMENT" ? data.current_lineup ?? [] : []).map((row) => [row.player_id, row.slot]));
  const savedSource = data?.current_lineup_state === "DATE_SPECIFIC_SAVED_ASSIGNMENT"
    ? `date-specific saved Yahoo lineup for ${formatFantasyDate(data.fantasy_date)}`
    : `saved Yahoo slot from the roster import (as of ${rosterAsOf}; not date-specific)`;
  const anyReplacementError = replacementList.some((entry) => entry?.error);

  const loadingMessage = context.loading ? "Loading the configured analysis team..."
    : lineup.loading ? `Loading the daily lineup for ${formatFantasyDate(date)} (this read can queue behind other analyses)...`
      : plan.loading ? "Loading the 14-day schedule plan..."
        : (transactions.loading || board.loading) ? `Loading best moves (${horizonLabel})...`
          : replacementList.some((entry) => entry?.loading) ? "Comparing replacements for the drop candidates..."
            : scenarioLoading ? "Checking usable starts for the listed pairs..." : "";

  return <main className="waiver-center matchup-center">
    <DevPreviewBanner />
    <header className="waiver-heading wpm-topbar"><div>
      <nav className="matchup-nav" aria-label="Pages"><Link to="/">Court IQ · Draft desk</Link><Link to="/waivers">Waiver Center</Link></nav>
      <h1>WEEKLY POINTS MAXIMIZER</h1>
      <p className="wpm-subtitle">Daily Matchup Command Center</p>
      <p className="waiver-team">{ctx?.team_name ?? "Configured team"}</p></div>
      <Link className="button wpm-waiver-link" to="/waivers">OPEN FULL WAIVER COMMAND CENTER</Link>
    </header>
    <p className="waiver-intro">Read-only weekly lineup and roster-move analysis from saved Yahoo and NBA data. Nothing is ever executed in Yahoo; every recommendation is conditional and every move is made by you in Yahoo. Dates use Pacific Time.</p>
    <p className="matchup-live" aria-live="polite" role="status">{loadingMessage}</p>

    {context.error && <Failure title="Configured team could not be loaded." message={context.error} onRetry={() => setContextRetry((value) => value + 1)} />}

    {ctx && <>
      <div className="matchup-horizon">
        <div role="radiogroup" aria-labelledby="wpm-horizon-label" className="wpm-horizon-options">
          <span id="wpm-horizon-label" className="wpm-horizon-label">Analysis window</span>
          {ANALYSIS_WINDOWS.map((item) => <label key={item.id} className="wpm-horizon-option">
            <input type="radio" name="wpm-horizon" value={item.id} checked={pendingWindow === item.id} onChange={() => selectWindow(item.id)} />
            {item.label}
          </label>)}
        </div>
        <p><strong>{req.daily ? `${req.label} — ${SINGLE_DATE_LABEL}` : horizonStrategyLabel(req.waiverMode)}</strong></p>
        <p className="muted">{windowDates.length ? `${formatFantasyDate(windowDates[0])} – ${formatFantasyDate(windowDates[windowDates.length - 1])}` : "Window unknown"} · {req.note}</p>
        <p className="muted wpm-freshness">Data as of: roster import {rosterAsOf} · waiver analysis {txData ? `${formatTimestamp(txData.generated_at)}${txFromCache ? " (reused for this waiver mode this session)" : ""}` : "not loaded"} · waiver board {boardData ? formatTimestamp(boardData.generated_at) : "not loaded"} · lineup {data ? formatTimestamp(data.generated_at) : "not loaded"}</p>
      </div>

      {holdoverRows.length > 0 && <Section id="wpm-il-strategy" title="IL HOLDOVER STRATEGY">
        <p className="muted">Every injury-slot occupant from the backend roster capacity (IL classification from persisted Yahoo eligibility; slot assignments as of {formatAsOfDate(data?.slot_assignment_as_of ?? capacity?.assignment_as_of)}). Read-only: nothing is activated, added or dropped here.</p>
        <div className="waiver-table-scroll"><table className="waiver-table matchup-table matchup-compact wpm-il-table">
          <caption>Injury-slot occupants and their IL classification</caption>
          <thead><tr>{["PLAYER", "CURRENT SLOT", "STATUS", "ELIGIBILITY", "CLASSIFICATION", "NEXT VERIFIED GAME", "TRANSACTION STATUS", "LINEUP IMPACT", "RECOMMENDED NEXT CHECK"].map((name) =>
            <th key={name} scope="col">{name}</th>)}</tr></thead>
          <tbody>{holdoverRows.map((row) => <tr key={row.player_id} data-il-state={row.il_state ?? "UNKNOWN"}>
            <th scope="row">{row.player_name}</th>
            <td>{row.slot}</td>
            <td>{row.status}</td>
            <td>{row.eligibility}</td>
            <td><strong>{row.classification}</strong></td>
            <td>{row.next_game}</td>
            <td>{row.transaction_status}</td>
            <td>{row.lineup_impact}</td>
            <td>{row.next_check}</td>
          </tr>)}</tbody>
        </table></div>
        <div className="wpm-activation-controls">
          {holdoverRows.length > 1 && <label>Injury-slot player to analyze <select value={activateId} onChange={(event) => setActivateChoice(event.target.value)}>
            {holdoverRows.map((row) => <option key={row.player_id} value={row.player_id}>{row.player_name} ({row.classification.split(" — ")[0]})</option>)}
          </select></label>}
          {requiresDrop === false ? <p><strong>No drop needed</strong> — a non-injury spot is open.</p>
            : <label>Drop for activation <select value={activationDrop} onChange={(event) => setActivationDropChoice(event.target.value)}>
              <option value="">Choose a drop (none selected)</option>
              {activationChoices.options.map((option) => <option key={option.player_id} value={option.player_id}>{option.player_name}{option.protection === "OPEN_TO_DROP" ? " (OPEN TO DROP)" : ""}</option>)}
            </select></label>}
          <p className="muted">Drop options exclude PROTECTED players, {activationRow?.player_name ?? "the activated player"} and other injury-slot occupants (they do not free a non-injury spot). {requiresDrop === true ? "Roster capacity says every non-injury spot is full, so activation needs a drop." : requiresDrop === false ? "Roster capacity reports an open non-injury spot, so no drop is needed." : "Roster capacity does not say whether a drop is needed."}</p>
        </div>
        <div className="wpm-scenarios">
          <article className="wpm-scenario" aria-labelledby="wpm-scenario-a">
            <h3 id="wpm-scenario-a">SCENARIO A — KEEP IN IL (baseline)</h3>
            <p>{activationRow?.player_name ?? "The player"} stays in {activationRow?.slot ?? "the injury slot"}: no usable starts from {activationRow?.player_name ?? "the player"}; the current lineup plan is unchanged{activation ? ` (${activation.days.map((day) => day.starts.split(" → ")[0]).join(" + ")} usable starts over the window)` : ""}.</p>
            <p><strong>Transaction status:</strong> {activationRow?.transaction_status ?? "Not verified"}</p>
            <p data-testid="flexibility-keep"><strong>Roster flexibility:</strong> {flexibility.keep.text}</p>
          </article>
          <article className="wpm-scenario" aria-labelledby="wpm-scenario-b">
            <h3 id="wpm-scenario-b">SCENARIO B — ACTIVATE {activationRow?.player_name ?? ""}{activationDrop ? ` (drop ${namesById[activationDrop] ?? activationDrop})` : ""}</h3>
            <p className="wpm-timing"><strong>{activation?.timing ?? ACTIVATION_TIMING_NOT_VERIFIED}</strong></p>
            <p>Next game: {activationRow?.next_game ?? "not verified"}</p>
            <p data-testid="flexibility-activate"><strong>Roster flexibility:</strong> {flexibility.activate.adds === null ? (requiresDrop === true && !activationDrop ? "Choose a drop to compute it." : flexibility.activate.text)
              : `${flexibility.activate.text} (${flexibility.delta !== null && flexibility.delta > 0 ? "+" : ""}${flexibility.delta ?? "unknown"} vs KEEP)`}</p>
            {!activationKey && <p className="muted">{requiresDrop === null ? "Roster capacity does not say whether a drop is needed, so the activation is not compared." : "Choose a drop to compare the activation; no drop is pre-selected (OPEN TO DROP players are listed first)."}</p>}
            {activationEntry?.loading && <p className="muted">Checking the activation scenario...</p>}
            {activationEntry?.typed && <div className="notice notice-error matchup-failure" role="alert" data-testid="activation-error" data-code={activationEntry.typed.code}>
              <p><strong>{activationEntry.typed.title}</strong> {activationEntry.typed.detail}</p>
              <p>{activationEntry.typed.hint}</p>
            </div>}
            {activationEntry?.error && <Failure title="The activation scenario could not be loaded." message={activationEntry.error} onRetry={() => setActivationRetry((value) => value + 1)} />}
            {activation && <>
              <p><strong>Starts for {activationRow?.player_name ?? "the activated player"}:</strong> {activation.startsText}{activation.status ? ` (Yahoo status ${activation.status}; a D/Q/unknown designation is never a confirmed start)` : ""}</p>
              <p><strong>Usable starts:</strong> {activation.usable}</p>
              <p><strong>Permanent-drop gate (Phase 9, backend):</strong> {activation.gate}</p>
              {activation.points.available ? <>
                <p data-testid="activation-fp-confirmed"><strong>Points — {activation.points.label} (confirmed starts only):</strong> {activation.points.confirmed}</p>
                {activation.points.conditional && <p data-testid="activation-fp-conditional"><strong>{activation.points.label} — {activation.points.status_label ?? "GAME STATUS UNCERTAIN"} (if he plays):</strong> {activation.points.conditional}</p>}
              </> : <p><strong>Points:</strong> <strong>{activation.points.text}</strong></p>}
              {activation.points.missing.length > 0 && <><p className="muted">Missing inputs:</p><List items={activation.points.missing} empty="" /></>}
              <div className="waiver-table-scroll"><table className="waiver-table matchup-table matchup-compact">
                <caption>Activation scenario per date: who loses a start</caption>
                <thead><tr><th scope="col">Date</th><th scope="col">Usable starts (A → B)</th><th scope="col">Status</th><th scope="col">Activated player</th><th scope="col">Loses a start</th><th scope="col">Historical-rate FP (A → B)</th></tr></thead>
                <tbody>{activation.days.map((day) => <tr key={day.date}>
                  <th scope="row">{formatFantasyDate(day.date)}</th><td>{day.starts}</td><td>{day.status}</td><td>{day.activated}</td>
                  <td>{day.benched.length ? day.benched.join(", ") : "Nobody"}{day.drop_started ? " · the drop started here in Scenario A" : ""}</td>
                  <td>{day.fp}</td>
                </tr>)}</tbody>
              </table></div>
              <details className="matchup-details"><summary>Activation scenario reasons and limitations</summary>
                <List items={[...activation.reasons, ...activation.uncertainty, ...activation.limitations]} empty="None reported." />
              </details>
            </>}
          </article>
        </div>
      </Section>}

      <Section id="wpm-best-moves" title="1 · BEST ADD/DROP OPPORTUNITIES">
        {req.daily && <p className="notice notice-warning wpm-timing"><strong>{TIMING_NOT_VERIFIED}</strong> — {req.label} is a single Pacific date. The Yahoo add/drop effective date, waiver period and game locks are not checked, so no move is actionable for this window; pairs come from the rest-of-week waiver analysis and are re-checked by the lineup scenario for {formatFantasyDate(req.lineupDate)}.</p>}
        <div className="wpm-acquisition">
          <p><strong>{acquisition.headline}</strong></p>
          <p className="muted">{acquisition.asOfText}{txData?.acquisition_context?.source ? ` · source: ${txData.acquisition_context.source}` : ""}</p>
          {acquisition.weekNote && <p className="muted">{acquisition.weekNote}</p>}
          {acquisition.blockReason && txData && <p className="notice notice-warning">Moves are NOT ACTIONABLE: {acquisition.blockReason}</p>}
          {acquisition.caveats.length > 0 && <ul className="matchup-list">{acquisition.caveats.map((caveat) => <li key={caveat}>{caveat}</li>)}</ul>}
        </div>
        {(txData || capacity) && <TransactionStatusStrip eligibility={txData?.transaction_eligibility ?? capacity?.transaction_eligibility} ownerCount={ownerRuleCount(txData, boardData)} />}
        {eligibilityNotice && <EligibilityBanner banner={eligibilityNotice} />}
        {ilCards.length > 0 && <div className="wpm-il-cards">{ilCards.map((card) => <IlCard key={`${card.player_id ?? "capacity"}`} card={card} />)}</div>}
        {transactions.error && <Failure title="Best moves could not be loaded." message={transactions.error} onRetry={() => { txForce.current = true; setTransactionsRetry((value) => value + 1); }} />}
        {board.error && board.key === waiverMode && <Failure title="Named waiver candidates could not be loaded." message={board.error} onRetry={() => setBoardRetry((value) => value + 1)} />}
        {anyReplacementError && <Failure title="One or more drop-candidate comparisons could not be loaded." message={replacementList.find((entry) => entry?.error)?.error ?? ""}
          onRetry={() => setReplacementRetry((value) => value + 1)} />}
        {!waiverSettled && !transactions.error && <p className="muted">{transactions.loading ? `Loading best moves for ${horizonLabel}...` : board.loading ? "Loading named waiver candidates..." : "Comparing drop candidates..."}</p>}
        {txSettled && <>
          {noMove && <div className="notice notice-warning wpm-no-move" data-reason={noMove.code}>
            <p><strong>{noMove.header}</strong> — {noMove.text}</p>
            {/* When every supported pair drops a PROTECTED player, the backend verdict is context only (shown in the notice below). */}
            {noMove.backend && !(best.moves.length === 0 && best.hiddenProtected > 0) && <p className="muted">{noMove.backend}</p>}
          </div>}
          <p className="muted">One table, backend order inside each category: <strong>A</strong> actionable (transaction-analysis supported pair passing every gate, Yahoo transaction eligibility CLEAR), <strong>H</strong> HYPOTHETICAL - YAHOO CHECK REQUIRED (model-supported comparison; Yahoo transaction eligibility is not verified), <strong>B</strong> watchlist / potential targets, <strong>C</strong> blocked. C never outranks A. FP DIFFERENCE is the lineup scenario's historical-rate estimate (not a projection); waiver indexes are never shown as FP.</p>
          {best.hiddenProtected > 0 && best.moves.length > 0 && <p className="notice notice-warning">{hiddenProtectedText(best.hiddenProtected)}</p>}
          {best.moves.length === 0 && best.hiddenProtected > 0 && <p className="notice notice-warning"><strong>{allHiddenText(best.hiddenProtected, txData)}</strong></p>}
          {scenarioPending && <p className="muted">Checking the lineup scenario for the listed pairs; no pair is actionable until its lineup check is read.</p>}
          {scenarioLoading === null && rows.some((row) => row.scenarioKey && scenarios[row.scenarioKey]?.error) && <p className="notice notice-warning">
            The lineup scenario could not be read for one or more pairs; their usable starts are NOT VERIFIED.{" "}
            <button type="button" onClick={() => setScenarioEpoch((value) => value + 1)}>RETRY LINEUP SCENARIO</button>
          </p>}
          <div className="waiver-table-scroll"><table className="waiver-table matchup-table wpm-opportunity-table">
            <caption>Best add/drop opportunities — {horizonLabel}</caption>
            <thead><tr>{["RANK", "ADD PLAYER", "DROP PLAYER", "STATUS", "GAMES GAINED", "USABLE STARTS GAINED", "FP DIFFERENCE", "WHY", "WHY NOT ACTIONABLE / NEXT CHECK", "UNDERLYING VERDICT", "TRANSACTION STATUS"].map((name) =>
              <th key={name} scope="col">{name}</th>)}</tr></thead>
            <tbody>{rows.length ? rows.map((row) => {
              const cells = scenarioCells(row.scenarioKey ? scenarios[row.scenarioKey] : undefined, row.scenarioKey, scenarioLoading !== null);
              return <tr key={row.key} className={`wpm-opportunity wpm-category-${row.category.toLowerCase()}`} data-category={row.category}>
                <th scope="row">{row.rank}</th>
                <td>{row.add_name}</td>
                <td>{row.drop_name}</td>
                <td><strong>{row.status}</strong><small>{row.origin}</small></td>
                <td>{cells.games}</td>
                <td>{cells.starts}</td>
                <td><FpCell fp={cells.fp} /></td>
                <td>{row.why}</td>
                <td>{row.category === "A" ? (row.blocker === "None" ? "None" : row.blocker) : <>{row.blocker}<small>Unblock: {row.unblock}</small></>}
                  {row.detail && <details className="matchup-details wpm-row-details"><summary>Details<span className="sr-only"> (row {row.rank})</span></summary><p>{row.detail}</p>
                    {row.next_check && row.next_check !== row.unblock && <p>Next check: {row.next_check}</p>}</details>}</td>
                <td>{row.underlying}</td>
                <td>{row.transaction_status}</td>
              </tr>;
            }) : <tr><td colSpan={11}>No pairs or named candidates were returned for this window.</td></tr>}</tbody>
          </table></div>
          {drops.length > 0 && <p className="muted">Drop candidates compared (backend roster decisions, backend pairs and your OPEN TO DROP settings; PROTECTED never): {drops.map((drop) => `${drop.player_name} (${drop.source})`).join(" · ")}.</p>}
          {best.moves.length > 0 && <h3>Backend evidence for supported pairs</h3>}
          <div className="wpm-moves">{best.moves.map((move, index) => {
            const key = scenarioKeyFor(move.add_player.player_id, move.drop_player.player_id, windowId, scenarioDate);
            const entry = scenarios[key];
            // r2 F6: a scenario computed for another date is NOT VERIFIED, never shown as this window's check.
            const checked = entry?.data && !scenarioMatchesDate(entry.data, scenarioDate)
              ? { error: `The lineup scenario is for ${entry.data.window_start ?? "an unknown date"}, not ${scenarioDate}.` } : entry;
            const row = rowByPair.get(`${move.add_player.player_id}:${move.drop_player.player_id}`) ?? null;
            return <MoveCard key={key} move={move} index={index} scenario={checked} loading={scenarioLoading !== null} acquisition={acquisition} daily={req.daily} row={row} />;
          })}</div>
        </>}
      </Section>

      <Section id="wpm-roster" title="2 · MY ROSTER AND DAILY LINEUP">
        {lineup.error && <Failure title="Daily lineup could not be loaded." message={lineup.error} onRetry={() => setLineupRetry((value) => value + 1)} />}
        {data && <p className={recommendation.available ? "muted" : "notice notice-warning"}><strong>{recommendation.available ? `Recommended lineup: ${recommendation.text}` : recommendation.text}</strong></p>}
        <h3>Post-move lineup (lineup scenario)</h3>
        {scenarioRows.length ? <>
          <label className="wpm-postmove-select">Pair <select value={postMoveKey || scenarioRows[0].scenarioKey || ""} onChange={(event) => setPostMoveKey(event.target.value)}>
            {scenarioRows.map((row) => <option key={row.key} value={row.scenarioKey ?? ""}>{row.rank}: ADD {row.add_name} / DROP {row.drop_name}</option>)}
          </select></label>
          <div className="waiver-table-scroll"><table className="waiver-table matchup-table matchup-compact">
            <caption>Post-move lineup per date: current roster → roster after the selected move (usable starts, games, open slots)</caption>
            <thead><tr><th scope="col">Date</th><th scope="col">Usable starts</th><th scope="col">Scheduled games</th><th scope="col">Open slots</th><th scope="col">Status</th><th scope="col">Added player</th><th scope="col">Dropped player</th></tr></thead>
            <tbody>{postMoveRows.map((day) => <tr key={day.date}>
              <th scope="row">{formatFantasyDate(day.date)}</th><td>{day.starts}</td><td>{day.games}</td><td>{day.open}</td><td>{day.status}</td><td>{day.add}</td><td>{day.drop}</td>
            </tr>)}</tbody>
          </table></div>
          <p className="muted">Counts from the read-only lineup scenario ({postMove?.label ?? "label not reported"}); the backend reports per-date counts, not per-player slots.</p>
        </> : <p className="muted">No lineup scenario is loaded for a listed pair yet, so no post-move lineup is shown.</p>}
        <h3>Roster</h3>
        <p className="muted">One table: SAVED SLOT is the {savedSource}; RECOMMENDED SLOT is the backend optimizer's conditional lineup for {isIsoDate(date) ? formatFantasyDate(date) : "the selected date"} (not executed). GAME TODAY is the team's listed game; a team game is not a verified player game unless the player's schedule state is COMPLETE or QUALIFIED. Usable starts cover the {horizonLabel.toLowerCase()} window from the conditional lineup plan. Expand a row for the selected date and the next date, the schedule note and evidence. Protection is a private browser preference for this team; it persists across windows and only affects moves here.</p>
        <div className="wpm-table-controls">
          <label>Search players <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
          <label>Show <select value={rosterFilter} onChange={(event) => setRosterFilter(event.target.value)}>
            {ROSTER_FILTERS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
          </select></label>
        </div>
        {!data && <p className="muted">{lineup.loading ? "Loading the lineup..." : lineup.error ? "The lineup is unavailable, so the roster table cannot be built." : "No lineup loaded."}</p>}
        {data && <div className="waiver-table-scroll"><table className="waiver-table matchup-table wpm-roster-table">
          <caption>My roster and lineup — {formatFantasyDate(data.fantasy_date)} · {horizonLabel} window</caption>
          <thead><tr>{SORT_COLUMNS.map((column) => <th key={column.key} scope="col"
            aria-sort={sort?.key === column.key ? (sort.direction === "asc" ? "ascending" : "descending") : undefined}>
            <button type="button" className="wpm-sort" onClick={() => toggleSort(column.key)}>{column.label}{sort?.key === column.key ? (sort.direction === "asc" ? " ▲" : " ▼") : ""}</button>
          </th>)}</tr></thead>
          <tbody>{tableRows.length ? tableRows.flatMap((row) => {
            const id = row.player_id ?? row.player_name;
            const open = expanded.has(id);
            const detailId = `wpm-row-detail-${id}`;
            const cells = <tr key={id} className="roster-row">
              <th scope="row"><button type="button" className="wpm-expand" aria-expanded={open} aria-controls={open ? detailId : undefined}
                aria-label={`Details for ${row.player_name}`} onClick={() => toggleExpanded(id)}>{open ? "−" : "+"}</button> {row.player_name}</th>
              <td>{row.positions}</td>
              <td>{row.player_id !== null && savedById.has(row.player_id) ? savedById.get(row.player_id) : roster.data ? (row.saved_slot ?? "Not in roster import") : roster.loading ? "Loading..." : "Roster unavailable"}</td>
              <td>{recommendation.available ? row.recommended_slot : "UNAVAILABLE"}</td>
              <td>{row.game_today}{row.schedule_explanation?.inline && <small className="wpm-schedule-explanation">{row.schedule_explanation.inline}</small>}</td>
              <td>{row.next_game}</td>
              <td>{row.historical_fp_g === null ? `Unavailable (${row.historical_fp_g_state ?? "unknown"})` : row.historical_fp_g.toFixed(2)}</td>
              <td>{usableStartsText(row)}<small>Games this window: {windowGamesText(row)}</small></td>
              <td>{row.il_status}</td>
              <td><select aria-label={`Protection for ${row.player_name}`} value={row.protection}
                onChange={(event) => setProtection(row.player_id, event.target.value as Protection)}>
                {PROTECTION_OPTIONS.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
              </select></td>
              <td>{recommendation.available ? row.action : "LINEUP RECOMMENDATION UNAVAILABLE"}</td>
            </tr>;
            return open ? [cells, <tr key={`${id}-detail`} id={detailId} className="roster-detail"><td colSpan={SORT_COLUMNS.length}>
              <p>Status: {row.status} · schedule today: {row.schedule} · schedule state: {row.schedule_state}</p>
              {row.schedule_note && <p><strong>Schedule note:</strong> {row.schedule_note}</p>}
              {row.schedule_explanation?.inline && <p>{row.schedule_explanation.inline}</p>}
              <dl className="matchup-facts">{row.days.map((day) => <div key={day.label}><dt>{day.label}{day.date ? ` (${formatFantasyDate(day.date)})` : ""}</dt>
                <dd>Slot {day.slot} · {day.game} · <strong>{day.start}</strong>{day.reason ? ` — ${day.reason}` : ""}</dd></div>)}</dl>
              <p>Backend moves: {row.drop_candidate}</p>
              <p>Backend blended FP/G (basis of the historical-rate estimates): {row.blended_fp_g === null ? "unavailable" : row.blended_fp_g.toFixed(2)}{row.blended_label ? ` — ${row.blended_label}` : ""}</p>
              <List items={row.explanation} empty="No backend explanation reported." />
            </td></tr>] : [cells];
          }) : <tr><td colSpan={SORT_COLUMNS.length}>No players match.</td></tr>}</tbody>
        </table></div>}
      </Section>

      <Section id="wpm-compare" title="3 · COMPARE A PLAYER">
        <p className="muted">Choose one of your players to see the backend's per-drop replacement comparison for the {horizonLabel} window ({waiverMode} waiver mode) and the lineup scenario for its top 5 targets. Read-only; comparisons are not recommendations unless they also appear as Category A above.</p>
        <label className="wpm-compare-select">Roster player to compare <select value={compareDrop} onChange={(event) => setCompareDrop(event.target.value)}>
          <option value="">Choose a player</option>
          {compareChoices.map((choice) => <option key={choice.id} value={choice.id}>{choice.name}{protectionFor(protections, choice.id) === "PROTECTED" ? " (PROTECTED)" : ""}</option>)}
        </select></label>
        {compareDrop && compare.error && <Failure title="The comparison could not be loaded." message={compare.error} onRetry={() => setCompareRetry((value) => value + 1)} />}
        {compareDrop && compare.loading && <p className="muted">Loading the replacement comparison...</p>}
        {compareData && <>
          {!compareGate.open && <p className="notice notice-warning"><strong>{compareGate.reason}</strong> Comparison only — not actionable. Unblock: {compareGate.unblock}</p>}
          {protectionFor(protections, compareDrop) === "PROTECTED" && <p className="notice notice-warning">You marked this player PROTECTED; this comparison is information only.</p>}
          {compareData.drop_summary && <p><strong>Backend per-drop summary:</strong> {compareData.drop_summary.headline}{!compareGate.open ? " (BLOCKED: ROSTER LEGALITY)" : ""}</p>}
          {compareScenarios.error && compareScenarios.key === compareScenarioKey && <Failure title="The comparison lineup scenario could not be loaded." message={compareScenarios.error} onRetry={() => setCompareRetry((value) => value + 1)} />}
          <div className="waiver-table-scroll"><table className="waiver-table matchup-table matchup-compact wpm-compare-table">
            <caption>Compare a player: top {targets.length} backend replacement target(s) for the selected drop — {horizonLabel}</caption>
            <thead><tr><th scope="col">Target</th><th scope="col">Backend action</th><th scope="col">Verdict</th><th scope="col">Roster-index change (backend model index, not FP)</th>
              <th scope="col">GAMES GAINED</th><th scope="col">USABLE STARTS GAINED</th><th scope="col">FP DIFFERENCE</th><th scope="col">Blocker</th></tr></thead>
            <tbody>{targets.length ? targets.map((target) => {
              const entry = compareScenarioMap?.[String(target.player_id)];
              const cells = scenarioCells(entry, "compare", compareScenarios.loading);
              // r2 F4: capacity, then PROTECTED drop, then daily timing.
              const blocked = compareRowBlocker({ action: target.recommended_action, gate: compareGate, daily: req.daily,
                protectedDrop: protectionFor(protections, compareDrop) === "PROTECTED",
                eligibility: compareData.transaction_eligibility ?? compareData.roster_capacity?.transaction_eligibility ?? null });
              return <tr key={target.player_id}>
                <th scope="row">{target.player_name}</th>
                <td>{blocked ? `${target.recommended_action} — ${blocked.status}` : target.recommended_action ?? "unknown"}</td>
                <td>{target.verdict ?? "not reported"}{target.verdict_text && <small>{target.verdict_text}</small>}</td>
                <td>{target.roster_index_delta === null ? "not reported" : target.roster_index_delta.toFixed(3)}</td>
                <td>{cells.games}</td><td>{cells.starts}</td><td><FpCell fp={cells.fp} /></td>
                <td>{blocked ? blocked.blocker : target.blocker ?? "None reported"}</td>
              </tr>;
            }) : <tr><td colSpan={8}>The backend returned no replacement targets for this player.</td></tr>}</tbody>
          </table></div>
        </>}
      </Section>

      <Section id="wpm-opportunities" title="4 · WEEKLY POINTS OPPORTUNITIES">
        {plan.error && <p className="muted">The lineup plan is unavailable, so weekly opportunities cannot be summarized.</p>}
        {!plan.data && !plan.error && <p className="muted">{plan.loading ? "Loading the lineup plan..." : "Opportunities appear after the lineup plan loads."}</p>}
        {plan.data && <>
          <dl className="matchup-facts">
            <div><dt>Window</dt><dd>{horizonLabel} ({opportunities.days} plan day(s))</dd></div>
            <div><dt>Team games</dt><dd>Scheduled team games listed: {opportunities.team_games_listed ?? "not reported by the plan"}</dd></div>
            <div><dt>Roster games</dt><dd>Scheduled games: {opportunities.scheduled_games}</dd></div>
            <div><dt>Evidence</dt><dd>Player games with evidence: {opportunities.scheduled_games} (team games whose participation is not established are not counted, and are not zero)</dd></div>
            <div><dt>Lineup</dt><dd>Usable starts (confirmed): {opportunities.usable_starts} (from the backend optimizer)</dd></div>
            <div><dt>Bench</dt><dd>Games not started: {opportunities.unstarted_games}</dd></div>
            <div><dt>Open slots</dt><dd>confirmed {opportunities.confirmed_open} · unresolved {opportunities.unresolved_open}</dd></div>
          </dl>
          <p>{opportunities.estimate.available
            ? <><strong>HISTORICAL-RATE ESTIMATE</strong> (sum of starters' backend blended FP/G × playable games; not a projection): {opportunities.estimate.total?.toFixed(1)} Yahoo FP</>
            : <><strong>HISTORICAL-RATE ESTIMATE NOT AVAILABLE</strong> — {opportunities.estimate.reasons.join(" ")}</>}</p>
          <h3>Bench conflicts (players with a game who are not started)</h3>
          <List items={opportunities.bench_conflicts.map((item) => `${formatFantasyDate(item.date)}: ${item.player_name} (${item.games} game(s))`)} empty="No bench conflicts in this window." />
          <h3>Evidence gaps</h3>
          <List items={opportunities.gaps} empty="No evidence gaps reported for this window." />
        </>}
      </Section>

      {/* V2.2.1 PERF-05: the collapsed ADVANCED DETAILS content is not rendered until opened. */}
      <details className="matchup-advanced" open={advancedOpen} onToggle={(event) => setAdvancedOpen(event.currentTarget.open)}><summary>ADVANCED DETAILS</summary>
      {advancedOpen && <>
      <Section id="matchup-limitations" title="Limitations and sources">
        <List items={[
          "Best moves are the backend waiver transaction analysis in backend order; this page never re-scores or re-ranks them.",
          "Usable starts and the historical-rate scenario estimate come from the read-only lineup scenario (a rolling window or a single Pacific date, never a Yahoo matchup).",
          "Category A comes only from the transaction analysis' supported pairs that pass every gate (roster capacity available, drop not PROTECTED, acquisitions verified, no blocking lineup scenario conflict, not a daily window). Named board candidates and watch pairs are Category B; per-drop comparisons under a roster-capacity blocker, and other hard-blocked pairs, are Category C.",
          `Daily windows (TODAY, TOMORROW) use the rest-of-week waiver analysis; ${TIMING_NOT_VERIFIED}, so no daily move is actionable.`,
          "Drop candidates compared: your OPEN TO DROP players, then backend review/watch replacements, then drops in backend pairs (at most 3; PROTECTED never).",
          `Points basis: ${POINTS_BASIS}. The roster table's Season FP/G column is the current-season value; the blended value is in each row's details.`,
          "LINEUP SCENARIO CONFLICT is a display gate on backend-computed numbers: when the lineup scenario for a pair shows a usable-start loss or a historical-rate estimate that is not positive, the card is flagged (and not actionable when the estimate is not positive). Card order stays the backend order; nothing is re-scored or re-ranked.",
          ...(txData?.limitations ?? []),
        ]} empty="" />
      </Section>
      <Section id="matchup-overview" title="Daily overview">
        <dl className="matchup-facts">
          <div><dt>Team</dt><dd>{ctx.team_name ?? "Team name not imported"}</dd></div>
          <div><dt>League</dt><dd>{ctx.league_name ?? "League name not imported"}</dd></div>
          <div><dt>League key</dt><dd><code>{ctx.league_key}</code></dd></div>
          <div><dt>Team key</dt><dd><code>{ctx.team_key}</code></dd></div>
          <div><dt>Ownership</dt><dd>Configured analysis team — ownership not verified.</dd></div>
          <div><dt>Fantasy date</dt><dd>{dateValid ? formatFantasyDate(date) : "Choose a date in the analysis window"}</dd></div>
          <div><dt>Analysis window</dt><dd>{formatFantasyDate(range.start)} – {formatFantasyDate(range.end)} (Pacific today + 13 days; not a Yahoo matchup week)</dd></div>
          <div><dt>Optimization status</dt><dd>{data ? optimizationStatusText(data.optimization_status) : "Not loaded"}</dd></div>
          <div><dt>Schedule coverage</dt><dd>{data ? coverageText(data.schedule_coverage) : "Not loaded"}</dd></div>
          <div><dt>Analysis generated</dt><dd>{data ? formatTimestamp(data.generated_at) : "Not loaded"}</dd></div>
        </dl>
        <DateControls date={date} today={today} onDate={setDate} disabled={false} />
        {date === "" && <p className="notice notice-warning" role="alert">Enter a fantasy date (Pacific) from {range.start} through {range.end} to load the daily lineup.</p>}
        {!dateValid && date !== "" && <p className="notice notice-warning" role="alert">The date must be from {range.start} through {range.end} (America/Los_Angeles).</p>}
        {data && <details className="matchup-details"><summary>Source freshness</summary>
          <dl className="matchup-facts">{Object.entries(data.source_freshness).map(([key, value]) =>
            <div key={key}><dt>{key.replaceAll("_", " ")}</dt><dd>{formatTimestamp(value)}</dd></div>)}</dl>
        </details>}
      </Section>

      <Section id="matchup-lineup" title="My daily lineup">
        <div className="matchup-legend">
          <p><strong>CURRENT SAVED LINEUP</strong> — the saved Yahoo slot from the latest persisted roster import (as of {rosterAsOf}); it is not date-specific and may differ from what is saved in Yahoo for this date.</p>
          <p><strong>RECOMMENDED LINEUP</strong> — conditional, not executed (executable=false). Make any change yourself in Yahoo.</p>
        </div>
        {roster.error && <Failure title="Saved roster slots could not be loaded." message={roster.error} onRetry={() => setRosterRetry((value) => value + 1)} />}
        {data?.optimization_status === "INCOMPLETE" && <p className="notice notice-warning">Recommendation unavailable as a final answer: required schedule, status or identity evidence is unknown. Review the blockers below.</p>}
        {!data && !lineup.loading && !lineup.error && <p className="muted">No lineup loaded.</p>}
        {data && (allRows.length === 0 ? <p className="muted">The persisted roster has no players for this date.</p> :
          <div className="waiver-table-scroll"><table className="waiver-table matchup-table">
            <caption>My daily lineup for {formatFantasyDate(data.fantasy_date)}: current saved Yahoo slot versus recommended slot</caption>
            <thead><tr>
              <th scope="col">Player</th><th scope="col">Eligible positions</th>
              <th scope="col">CURRENT SAVED LINEUP: Saved Yahoo slot (as of roster import {rosterAsOf})</th>
              <th scope="col">NBA team</th><th scope="col">Status</th><th scope="col">Game / opponent</th>
              <th scope="col">RECOMMENDED LINEUP: Recommended slot</th><th scope="col">Schedule state</th>
            </tr></thead>
            <tbody>{allRows.map((row) => {
              const saved = diffById.get(row.player_id);
              return <tr key={row.player_id}>
                <th scope="row">{row.player_name}</th>
                <td>{row.eligible_positions.length ? row.eligible_positions.join(", ") : "Unknown"}</td>
                <td>{roster.data ? (saved?.saved_slot ?? "Not in roster import") : roster.loading ? "Loading..." : "Roster unavailable"}</td>
                <td>{row.nba_team ?? "Unknown"}</td>
                <td>{statusText(row)}<small>{row.status_state}</small></td>
                <td>{playerGamesText(row)}</td>
                <td>{row.slot}</td>
                <td>{scheduleLabel(row).label}<small>{row.schedule_state}</small></td>
              </tr>;
            })}</tbody>
          </table></div>)}
      </Section>

      <Section id="matchup-games" title={gamesHeading(date, today)}>
        {data ? <>
          <p>{counts.VERIFIED_GAMES + counts.KNOWN_GAMES} player(s) with a known remaining game · {counts.COMPLETED} game completed · {counts.VERIFIED_ZERO} verified zero-game · {counts.UNKNOWN} schedule unknown{counts.NO_PLAYABLE_LISTED ? ` · ${counts.NO_PLAYABLE_LISTED} listed game not playable` : ""}.</p>
          <p className="muted">VERIFIED ZERO GAMES appears only when the complete NBA team schedule verifies the off-day and no game was played; a finished game is GAME COMPLETED and a missing game is otherwise SCHEDULE UNKNOWN. The text after each game is the NBA source status label as of the last schedule import ({scheduleImport ? formatTimestamp(scheduleImport) : "import time not reported"}) and may be outdated.</p>
          <ul className="matchup-games">{allRows.map((row) => <li key={row.player_id} className={`schedule-${scheduleLabel(row).code.toLowerCase()}`}>
            <strong>{row.player_name}</strong> <span>{scheduleLabel(row).label}</span> <span>{playerGamesText(row)}</span>
          </li>)}</ul>
        </> : <p className="muted">Games appear after the daily lineup loads.</p>}
      </Section>

      <Section id="matchup-decisions" title="Decision support">
        {data ? <>
          {/* V2.2.1 D-06: the saved-vs-recommended duplicate table is removed; section 2's roster table is the ONE primary table. */}
          <h3>{data.current_lineup_state === "UNAVAILABLE"
            ? "Recommended assignments (backend lists every starter because the date-specific saved Yahoo lineup is unavailable)"
            : "Recommended assignments (backend)"}</h3>
          {data.suggested_changes.length ? <ul className="matchup-list">{data.suggested_changes.map((change, index) =>
            <li key={`${index}-${change.action}-${change.player_id}`}><strong>{change.action}</strong> {change.player_name}{change.slot ? ` at ${change.slot}` : ""} — {change.reason}
              {roster.data && <span className="muted"> Saved-slot comparison: {comparisonText(diffById.get(change.player_id))}.</span>}</li>)}</ul>
            : <p className="muted">No recommended assignments reported.</p>}
          <h3>Open starting slots</h3>
          <p>{data.open_starting_slots.length} open · confirmed {data.confirmed_open_slot_count ?? "not reported"} · unresolved {data.unresolved_open_slot_count ?? "not reported"} · known playable starts {data.known_playable_starts}</p>
          <List items={data.open_starting_slots.map((slot) => `${slot.slot}: ${slot.reason}`)} empty="No open starting slots." />
          <h3>Recommended starters (historical, not a projection)</h3>
          <div className="waiver-table-scroll"><table className="waiver-table matchup-table matchup-compact">
            <caption>Historical fantasy points per game (historical, not a projection) and explanation for each recommended starter</caption>
            <thead><tr><th scope="col">Player</th><th scope="col">Slot</th><th scope="col">Historical FP/G (historical, not a projection)</th><th scope="col">Explanation</th></tr></thead>
            <tbody>{data.recommended_starters.length ? data.recommended_starters.map((row) => <tr key={row.player_id}>
              <th scope="row">{row.player_name}</th><td>{row.slot}</td><td>{fpg(row)}</td><td>{row.explanation.join(" ") || "No explanation provided."}</td>
            </tr>) : <tr><td colSpan={4}>No recommended starters.</td></tr>}</tbody>
          </table></div>
          <p className="muted">{data.historical_value_basis}</p>
          <h3>Blockers</h3>
          <List items={data.blockers} empty="No blockers reported." />
          <h3>Limitations</h3>
          <List items={data.limitations} empty="No limitations reported." />
        </> : <p className="muted">Decision support appears after the daily lineup loads.</p>}
      </Section>

      <Section id="matchup-panel" title="Matchup">
        <p className="notice notice-warning"><strong>MATCHUP DATA NOT YET VERIFIED</strong></p>
        <p>No Yahoo matchup or scoreboard data is imported, so the opponent fantasy team, score and matchup week are not shown. Nothing is inferred from local dates.</p>
      </Section>

      <Section id="matchup-upcoming" title="Upcoming schedule">
        {plan.error && <Failure title="14-day plan could not be loaded." message={plan.error} onRetry={() => setPlanRetry((value) => value + 1)} />}
        {!plan.data && !plan.error && <p className="muted">{plan.loading ? "Loading the 14-day plan..." : "The 14-day plan loads after the daily lineup."}</p>}
        {plan.data && <>
          <p>Conditional plan {formatFantasyDate(plan.data.window_start)} – {formatFantasyDate(plan.data.window_end)} · overall {plan.data.overall_status} · {plan.data.summary.total_known_playable_starts} known playable starts · {plan.data.summary.total_open_starting_slots} open starting slots (confirmed {plan.data.summary.total_confirmed_open_slots ?? "not reported"}). Daily values are never presented as a prediction.</p>
          <div className="waiver-table-scroll"><table className="waiver-table matchup-table matchup-compact">
            <caption>14-day conditional schedule plan</caption>
            <thead><tr><th scope="col">Date</th><th scope="col">Status</th><th scope="col">Coverage</th><th scope="col">Known games</th><th scope="col">Unknown-schedule players</th><th scope="col">Known playable starts</th><th scope="col">Open slots (confirmed / unresolved)</th><th scope="col">View</th></tr></thead>
            <tbody>{plan.data.days.map((day) => <tr key={day.fantasy_date} aria-current={day.fantasy_date === date ? "date" : undefined}>
              <th scope="row">{formatFantasyDate(day.fantasy_date)}</th><td>{day.optimization_status}</td><td>{day.schedule_coverage}</td>
              <td>{day.known_scheduled_games}</td><td>{day.players_with_unknown_schedule}</td><td>{day.known_playable_starts}</td>
              <td>{day.open_starting_slots.length} ({day.confirmed_open_slot_count ?? "?"} / {day.unresolved_open_slot_count ?? "?"})</td>
              <td><button type="button" className="button button-quiet" onClick={() => setDate(day.fantasy_date)} disabled={day.fantasy_date === date}
                aria-label={`View ${formatFantasyDate(day.fantasy_date)}`}>View</button></td>
            </tr>)}</tbody>
          </table></div>
        </>}
      </Section>

      <Section id="matchup-quality" title="Data quality">
        <dl className="matchup-facts">
          <div><dt>Roster data</dt><dd>{roster.data ? `${roster.data.roster_data_status} (as of ${rosterAsOf})` : roster.error ? "Unavailable" : "Loading"}</dd></div>
          <div><dt>Schedule coverage</dt><dd>{data ? coverageText(data.schedule_coverage) : "Not loaded"}</dd></div>
          <div><dt>Matchup data</dt><dd>UNAVAILABLE</dd></div>
          <div><dt>Projections</dt><dd>None — historical FP/G only</dd></div>
        </dl>
        {data && <>
          <CompletenessDetails completeness={data.schedule_completeness} />
          <details className="matchup-details"><summary>Diagnostics</summary>
            <h3>Schedule completeness reasons</h3>
            <List items={data.schedule_completeness?.reasons ?? []} empty={data.schedule_completeness ? "No completeness issues reported." : "Not reported by this API version."} />
            <h3>Game status uncertainty</h3>
            <List items={data.game_status_uncertainty} empty="None reported." />
            <h3>Uncertainty</h3>
            <List items={data.uncertainty} empty="None reported." />
            <h3>Model versions</h3>
            <List items={[`Lineup: ${data.model_version}`, `Valuation: ${data.valuation_model_version}`, `Schedule status: ${data.schedule_status_version}`,
              `Schedule completeness: ${data.schedule_completeness_version ?? "not reported"}`]} empty="" />
          </details>
        </>}
      </Section>
      </>}
      </details>
    </>}
  </main>;
}
