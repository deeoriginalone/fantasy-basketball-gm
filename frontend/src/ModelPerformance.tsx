// V2.3.2 Phase O — compact MODEL PERFORMANCE section for the existing /matchup page.
// Read-only: it shows an offline, checksum-verified summary and never changes a recommendation.
import { useEffect, useState } from "react";
import { api } from "./api";
import { METRIC_ROWS, asOfText, formatMetric, hasNumericEvidence, metricHint, orderedPeriods, periodSpanText, responseHeadline } from "./modelPerformance.js";
import type { ModelPerformanceResponse, ModelPerformanceSummary, PerformanceMetric } from "./modelPerformance.js";
import { COMPACT_ITEMS, ciText, compactParts, evaluationSectionsView, fetchLearningSummary, genuineCountsView, liveStatusText, pacificText, signedFp } from "./learningSummary.js";
import type { LearningResponse, LearningSummary } from "./learningSummary.js";

function MetricCell({ item, signed }: { item: PerformanceMetric | undefined; signed: boolean }) {
  const text = formatMetric(item, { signed });
  if (!hasNumericEvidence(item)) return <td className="v232-mp-none">{text}</td>;
  return <td>{text} <span className="v232-mp-label">{item?.label}</span></td>;
}

function fmtFp(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value) ? `${value > 0 ? "+" : ""}${value.toFixed(1)} FP` : "not reported";
}

function Counterfactual({ summary }: { summary: ModelPerformanceSummary }) {
  const lineup = summary.counterfactual?.lineup as Record<string, unknown> | null | undefined;
  const addDrop = summary.counterfactual?.add_drop as Record<string, unknown> | null | undefined;
  const gains = (addDrop?.realized_gain_vs_hold_by_model ?? {}) as Record<string, number>;
  return <details className="matchup-details v232-counterfactual"><summary>COUNTERFACTUAL decision details (not historical outcomes)</summary>
    <p className="muted">LINEUP DECISION QUALITY and ADD/DROP OUTCOME QUALITY are OUTCOME NOT VERIFIABLE: saved lineups, waiver pools and
      owner transactions by date are not persisted. The numbers below are counterfactual scenarios, not results.</p>
    {lineup ? <>
      <h4>Lineups</h4>
      <p className="v232-mp-cf-label">{String(lineup.label ?? "COUNTERFACTUAL")}</p>
      <ul>
        <li>Challenger {String(lineup.challenger ?? "none")} minus Model A, realized FP of the optimizer-chosen lineups: {fmtFp(lineup.challenger_minus_a_realized_fp)}</li>
        {"common_coverage_challenger_minus_a_realized_fp" in lineup
          && <li>Same comparison with challenger values limited to players Model A also values: {fmtFp(lineup.common_coverage_challenger_minus_a_realized_fp)}</li>}
        <li>Team-weeks compared: {String(lineup.team_weeks ?? "not reported")}</li>
      </ul>
    </> : <p>Lineup counterfactual: not provided.</p>}
    {addDrop ? <>
      <h4>Add/drop</h4>
      <p className="v232-mp-cf-label">{String(addDrop.label ?? "COUNTERFACTUAL")}</p>
      <ul>
        {Object.entries(gains).map(([model, gain]) => <li key={model}>Model {model}: top recommended move vs holding, realized {fmtFp(gain)} over {String(addDrop.windows ?? "?")} weeks</li>)}
        {addDrop.pool_note ? <li>{String(addDrop.pool_note)}</li> : null}
      </ul>
    </> : <p>Add/drop counterfactual: not provided.</p>}
  </details>;
}

function Available({ summary }: { summary: ModelPerformanceSummary }) {
  const periods = orderedPeriods(summary);
  const challenger = summary.current_challenger;
  return <>
    <dl className="matchup-facts v232-mp-facts">
      <div><dt>ACTIVE MODEL</dt><dd>Model {summary.active_model.name}{summary.active_model.description ? ` — ${summary.active_model.description}` : ""}</dd></div>
      <div><dt>MODEL VERSION</dt><dd>{summary.active_model.version}</dd></div>
      <div><dt>LAST EVALUATION</dt><dd>Games through {summary.last_evaluation.latest_game_date}{summary.last_evaluation.data_as_of ? `; data as of ${summary.last_evaluation.data_as_of}` : ""}</dd></div>
      <div><dt>CURRENT CHALLENGER</dt><dd>{challenger.challenger ?? "None"} — {challenger.verdict ?? "INSUFFICIENT EVIDENCE"}{challenger.matchup_model ? ` (${challenger.matchup_model})` : ""}</dd></div>
      <div><dt>PROMOTION STATUS</dt><dd>{summary.promotion_status}</dd></div>
      <div><dt>LIVE FROZEN PREDICTION</dt><dd>{formatMetric(summary.live_frozen_predictions)}</dd></div>
      {summary.drift && <div><dt>DRIFT</dt><dd>{summary.drift.status} <span className="v232-mp-label">{summary.drift.label ?? "HISTORICAL BACKTEST"}</span></dd></div>}
    </dl>
    <div className="table-wrap">
      <table className="v232-mp-table">
        <caption>Model {summary.active_model.name} accuracy by period — {asOfText(summary)} (fantasy points per player-game)</caption>
        <thead><tr><th scope="col">Metric</th>{periods.map((period, index) => <th scope="col" key={index}>{period?.period ?? "—"}
          {period ? <span className="v232-mp-span">Backtest {periodSpanText(period)}</span> : null}</th>)}</tr></thead>
        <tbody>{METRIC_ROWS.map((row) => { const hint = metricHint(row, periods); return <tr key={row.key}>
          <th scope="row">{row.title}{hint ? <span className="v232-mp-hint"> ({hint})</span> : null}</th>
          {periods.map((period, index) => <MetricCell key={index} item={period?.metrics?.[row.key]} signed={row.signed} />)}
        </tr>; })}</tbody>
      </table>
    </div>
    <p className="muted v232-mp-scope">{asOfText(summary)}, not today. Each column states the backtest windows it covers;
      SEASON TO DATE includes the tuning windows, while the pre-registered champion comparison pools the evaluation
      windows {summary.evaluation_window_span || "only"} — so the two MAEs differ by design.</p>
    <h3>DATA COMPLETENESS</h3>
    <ul className="v232-mp-completeness">{(summary.data_completeness ?? []).map((row) =>
      <li key={row.item}><strong>{row.status}</strong> {row.item} — {row.detail}</li>)}</ul>
    <details className="matchup-details"><summary>Formulas</summary>
      <dl>{Object.entries(summary.formulas ?? {}).map(([key, text]) => <div key={key}><dt>{key.replace(/_/g, " ")}</dt><dd>{text}</dd></div>)}</dl>
    </details>
    <details className="matchup-details"><summary>Sample counts and validation</summary>
      <p>Values are shown only with at least {summary.min_player_games} evaluated player-games; otherwise INSUFFICIENT EVIDENCE.</p>
      <ul>{periods.map((period, index) => period && <li key={index}>{period.period} ({period.start} to {period.end}):{" "}
        {METRIC_ROWS.filter((row) => typeof period.metrics?.[row.key]?.n === "number").map((row) =>
          `${row.title.toLowerCase()} n=${period.metrics[row.key].n}`).join("; ") || "no samples"}</li>)}</ul>
      <ul>
        <li>Checksum (sha256): <code>{summary.sha256}</code></li>
        <li>Summary created: {summary.created_at}</li>
        {summary.validation && Object.entries(summary.validation).map(([key, value]) =>
          <li key={key}>{key.replace(/_/g, " ")}: {typeof value === "object" ? JSON.stringify(value) : String(value)}</li>)}
        {(challenger.challengers ?? []).map((row) => <li key={row.model}>Challenger {row.model}: {row.status}</li>)}
      </ul>
    </details>
    <Counterfactual summary={summary} />
  </>;
}

export function ModelPerformanceView({ response, loading = false, error = null, headingLevel = 2 }:
    { response: ModelPerformanceResponse | null; loading?: boolean; error?: string | null; headingLevel?: 2 | 3 }) {
  // V2.3.3.5 Fix Round 1 UX-10: inside /matchup's ADVANCED ANALYSIS the heading is an h3 (default h2 unchanged).
  const Heading = headingLevel === 3 ? "h3" : "h2";
  return <section className="v232-mp" aria-labelledby="v232-model-performance-heading">
    <Heading id="v232-model-performance-heading">MODEL PERFORMANCE</Heading>
    <p className="muted">Offline evaluation of the projection behind the waiver and lineup values. It never changes a recommendation;
      no model is promoted automatically.</p>
    {loading ? <p role="status">Loading model performance…</p>
      : error ? <p className="v232-mp-status"><strong>INSUFFICIENT EVIDENCE</strong> — model performance could not be loaded ({error}).</p>
        : response?.status === "AVAILABLE" && response.summary ? <>
          <p className="v232-mp-status">{responseHeadline(response)}</p>
          <Available summary={response.summary} />
        </> : <p className="v232-mp-status"><strong>{response?.status === "NOT CONFIGURED" ? "NOT CONFIGURED" : "INSUFFICIENT EVIDENCE"}</strong>
          {response?.reason ? ` — ${response.reason}` : ""}</p>}
  </section>;
}

// V2.3.3 Phase M — LEARNING FROM MISTAKES: compact offline learning summary (read-only, checksum-verified on the server).
function maeDiffText(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value) ? `${value > 0 ? "+" : ""}${value.toFixed(4)} FP` : "not reported";
}

// Fix Round 1 (Guardian F2): details are rendered through type guards so a malformed payload can never throw.
type Row = Record<string, unknown>;
const isRow = (value: unknown): value is Row => typeof value === "object" && value !== null && !Array.isArray(value);
const asRows = (value: unknown): Row[] => (Array.isArray(value) ? value.filter(isRow) : []);
const asStrings = (value: unknown): string[] => (Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : []);
const asText = (value: unknown): string =>
  typeof value === "string" ? value : typeof value === "number" && Number.isFinite(value) ? String(value) : "not reported";
const fixedFp = (value: unknown): string =>
  typeof value === "number" && Number.isFinite(value) ? `${value.toFixed(2)} FP` : "not reported";
const dimensionText = (value: unknown): string => (typeof value === "string" ? value.replace(/_/g, " ") : "not reported");

function LearningDetails({ summary }: { summary: LearningSummary }) {
  const details: Row = isRow(summary.details) ? (summary.details as unknown as Row) : {};
  const unavailable = asStrings(details.unavailable_dimensions);
  const sources: Row = isRow(summary.sources) ? (summary.sources as unknown as Row) : {};
  return <details className="matchup-details v233-learning-details"><summary>Learning details</summary>
    <h4>Model errors (HISTORICAL BACKTEST, evaluation windows)</h4>
    <ul>{asRows(details.model_errors).map((row, index) => <li key={index}>Model {asText(row.model)}: MAE {fixedFp(row.mae)},
      RMSE {fixedFp(row.rmse)}, mean error {signedFp(row.bias)} (n={asText(row.n)})</li>)}</ul>
    <h4>Recurring error patterns for the champion (associations, not proven causes)</h4>
    <ul>{asRows(details.error_patterns).map((row, index) => <li key={index}><strong>{asText(row.label)}</strong> Model {asText(row.model)},
      {" "}{dimensionText(row.dimension)} = {asText(row.value)}: mean error {signedFp(row.bias)} (n={asText(row.n)})</li>)}</ul>
    {unavailable.length > 0
      && <p>Segments not evaluable (inputs not recorded): {unavailable.join(", ")} — INSUFFICIENT EVIDENCE.</p>}
    <h4>Learning experiments (pre-registered; failed experiments are kept)</h4>
    <ul>{asRows(details.experiment_results).map((row, index) => <li key={index}><strong>{asText(row.promotion_verdict)}</strong> {asText(row.id)}:
      {" "}{typeof row.hypothesis === "string" ? row.hypothesis : ""} Held-out MAE difference vs Model A {maeDiffText(row.mae_difference)}, 95% CI {ciText(row.mae_difference_ci)}.
      {typeof row.reason === "string" && row.reason ? ` ${row.reason}` : ""}</li>)}</ul>
    <ul>
      <li>Promotion: {asText(summary.promotion)}</li>
      <li>Checksum (sha256): <code>{asText(summary.sha256)}</code></li>
      <li>Summary created: {asText(summary.created_at)}</li>
      {Object.entries(sources).map(([name, source]) => <li key={name}>Source {name}: {asText(isRow(source) ? source.file : null)}
        {" "}<code>{asText(isRow(source) ? source.sha256 : null)}</code></li>)}
    </ul>
  </details>;
}

// V2.3.3.1 Phase J (§15): genuine pregame predictions recorded / evaluated / pending from the approved store.
function GenuineCounts({ live, synthetic }: { live: unknown; synthetic: unknown }) {
  const view = genuineCountsView(live, synthetic);
  return <div className="v2331-genuine">
    <p className="v232-mp-status"><strong>{view.headline}</strong> <span className="v232-mp-label">{view.label}</span></p>
    <dl className="matchup-facts v232-mp-facts">
      {view.rows.map((row) => <div key={row.title}><dt>{row.title}</dt><dd>{row.text}
        {" "}<span className="v232-mp-label">{view.available ? "GENUINE PREGAME" : "INSUFFICIENT EVIDENCE"}</span></dd></div>)}
    </dl>
    {view.available && <p className="muted">Prediction store {view.storeId} (verified checksum)
      {view.cutoff ? `; results checked ${pacificText(view.cutoff)}` : ""}. Replay accuracy above is HISTORICAL BACKTEST, not genuine evidence.</p>}
  </div>;
}

// V2.3.3.2 Phase K (§16): HISTORICAL BACKTEST / GENUINE PREGAME EVALUATION / SHADOW MODEL COMPARISON, separately
// labelled. Rendered only when the published summary carries the evaluation detail block.
function EvaluationSections({ summary }: { summary: unknown }) {
  const view = evaluationSectionsView(summary);
  if (!view.present) return null;
  return <div className="v2332-evaluation">
    {view.sections.map((section) => <div key={section.title}>
      <h4>{section.title} <span className="v232-mp-label">{section.label}</span></h4>
      <p className="v232-mp-status"><strong>{section.headline}</strong></p>
      {section.rows.length > 0 && <dl className="matchup-facts v232-mp-facts">
        {section.rows.map((row) => <div key={row.title}><dt>{row.title}</dt><dd>{row.text}</dd></div>)}
      </dl>}
    </div>)}
  </div>;
}

export function LearningSummaryView({ response, loading = false, error = null }:
    { response: LearningResponse | null; loading?: boolean; error?: string | null }) {
  // The v232-mp class reuses the existing MODEL PERFORMANCE contrast rules (styles.css is not edited in V2.3.3).
  if (loading) return <div className="v232-mp v233-learning-body"><p role="status">Loading learning summary…</p></div>;
  if (error) return <div className="v232-mp v233-learning-body"><p className="v232-mp-status"><strong>INSUFFICIENT EVIDENCE</strong>
    {" "}— learning summary could not be loaded.</p></div>;
  if (!response || response.status !== "AVAILABLE" || !response.summary) {
    return <div className="v232-mp v233-learning-body"><p className="v232-mp-status">
      <strong>{response?.status === "NOT CONFIGURED" ? "NOT CONFIGURED" : "INSUFFICIENT EVIDENCE"}</strong>
      {response?.reason ? ` — ${response.reason}` : ""}</p></div>;
  }
  const summary = response.summary;
  const live = summary.live_predictions;
  return <div className="v232-mp v233-learning-body">
    {summary.banner && <p className="v232-mp-status"><strong>{summary.banner}</strong></p>}
    <dl className="matchup-facts v232-mp-facts">
      {COMPACT_ITEMS.map(({ key, title }) => { const entry = summary.compact[key]; return <div key={key}><dt>{title}</dt>
        <dd>{compactParts(entry, summary.synthetic).map((part, index) => <span key={index}>{index ? " · " : ""}{part.text} <span className="v232-mp-label">{part.label}</span></span>)}</dd></div>; })}
      <div><dt>LIVE PREDICTIONS</dt><dd>{liveStatusText(live)} <span className="v232-mp-label">{summary.synthetic === false ? "GENUINE PREGAME" : "SYNTHETIC TEST"}</span>
        {typeof live?.shadow_recorded === "number" && live.shadow_recorded > 0 ? <> · {live.shadow_recorded} challenger predictions <span className="v232-mp-label">SHADOW PREDICTION</span></> : null}
        {typeof live?.captured_at === "string" ? ` · captured ${pacificText(live.captured_at)}` : ""}
        {typeof live?.first_tipoff === "string" ? ` · first tipoff ${pacificText(live.first_tipoff)}` : ""}</dd></div>
    </dl>
    <GenuineCounts live={live} synthetic={summary.synthetic} />
    <EvaluationSections summary={summary} />
    <p className="muted">Learning runs offline. It never changes a recommendation, a lineup or a transaction, and no model is promoted
      automatically. A poor outcome is not the same as a wrong decision.</p>
    <LearningDetails summary={summary} />
  </div>;
}

function LearningSection() {
  const [opened, setOpened] = useState(false);
  const [response, setResponse] = useState<LearningResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!opened) return;
    const controller = new AbortController();
    setLoading(true);
    fetchLearningSummary(controller.signal)
      .then((body) => { setResponse(body); setError(null); })
      .catch((reason: unknown) => { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "request failed"); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [opened]);
  return <details className="v233-learning" onToggle={(event) => { if (event.currentTarget.open) setOpened(true); }}>
    <summary>LEARNING FROM MISTAKES — compact learning summary</summary>
    {opened && <LearningSummaryView response={response} loading={loading} error={error} />}
  </details>;
}

export function ModelPerformanceSection({ headingLevel = 2 }: { headingLevel?: 2 | 3 } = {}) {
  const [opened, setOpened] = useState(false);
  const [response, setResponse] = useState<ModelPerformanceResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!opened) return;
    const controller = new AbortController();
    setLoading(true);
    api.modelPerformance(controller.signal)
      .then((body) => { setResponse(body); setError(null); })
      .catch((reason: unknown) => { if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "request failed"); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [opened]);
  return <details className="v232-model-performance" onToggle={(event) => { if (event.currentTarget.open) setOpened(true); }}>
    <summary>MODEL PERFORMANCE</summary>
    {opened && <ModelPerformanceView response={response} loading={loading} error={error} headingLevel={headingLevel} />}
    {opened && <LearningSection />}
  </details>;
}
