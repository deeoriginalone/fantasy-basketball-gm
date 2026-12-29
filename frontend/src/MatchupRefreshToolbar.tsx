// V2.3.3.5 — DATA STATUS & REFRESH toolbar for /matchup. Reads GET /api/v1/matchup/refresh; starts an owner-confirmed
// provider refresh with POST /api/v1/matchup/refresh (reads Yahoo/NBA, writes only the app database, never a Yahoo
// transaction). It never calls the waiver refresh route. RECALCULATE is client-only (re-reads this page's analysis).
// V2.3.3.5A: provider refresh additionally requires the server-side owner session (GET/POST/DELETE /api/v1/owner/session).
// The owner secret lives only in this component's input state until submit; it is never stored, logged or bundled.
// Personal-Use Access: in PERSONAL_PRIVATE there is no unlock form, secret input or lock control; the server decides from
// the device's private address (GET controls.owner_authorized) and the texts never use owner/unlock wording.
import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent as ReactKeyboardEvent } from "react";
import { ApiError, api } from "./api";
import { accessModeOf, confirmationText, isAmbiguousStartError, isValidClientRequestId, jobResultView, matchingRefreshJob, newClientRequestId, ownerErrorText,
  ownerSessionView, refreshBlockedText, refreshToolbarView, REFRESH_START_TEXT, REFRESH_TEXT, syntheticProvidersView } from "./commandCenter.js";
import type { AccessMode } from "./commandCenter.js";
import type { MatchupRefreshScope, MatchupRefreshStatus, OwnerSession, RefreshJob } from "./waiverTypes";

export const REFRESH_SESSION_KEY = "fbgm.matchup.refresh.v1";
export const REFRESH_POLL_MS = 3000;
// After this long the page says the job is still running on the server; it keeps polling (the job is never abandoned).
export const REFRESH_CLIENT_TIMEOUT_MS = 5 * 60 * 1000;

// Fix Round 1 F1: `unconfirmed` marks a POST whose outcome was unknown; such an id settles only on an exactly matching job.
type Stored = { client_request_id: string; scope: MatchupRefreshScope; started_ms: number; unconfirmed?: boolean };

function readStored(): Stored | null {
  try {
    const raw = window.sessionStorage.getItem(REFRESH_SESSION_KEY);
    if (!raw) return null;
    const value = JSON.parse(raw) as Partial<Stored>;
    if (!isValidClientRequestId(value.client_request_id) || typeof value.started_ms !== "number") return null;
    return value as Stored;
  } catch {
    return null;
  }
}
function writeStored(value: Stored | null) {
  try {
    if (value) window.sessionStorage.setItem(REFRESH_SESSION_KEY, JSON.stringify(value));
    else window.sessionStorage.removeItem(REFRESH_SESSION_KEY);
  } catch {
    // Session storage unavailable: polling still works for this page view.
  }
}

const isActive = (job: RefreshJob | null | undefined) => Boolean(job && (job.active || job.state === "RUNNING"));

export function MatchupRefreshToolbar({ onRecalculate, onAccessMode }: { onRecalculate: () => void; onAccessMode?: (mode: AccessMode) => void }) {
  const [status, setStatus] = useState<MatchupRefreshStatus | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [blockedCode, setBlockedCode] = useState<string | null>(null);
  const [startError, setStartError] = useState<string | null>(null);
  const [stillRunning, setStillRunning] = useState(false);
  const [posting, setPosting] = useState(false);
  const [dialogScope, setDialogScope] = useState<MatchupRefreshScope | null>(null);
  const [finished, setFinished] = useState<RefreshJob | null>(null);
  const [recalcNote, setRecalcNote] = useState<string | null>(null);
  const [polling, setPolling] = useState<boolean>(() => readStored() !== null);
  const [owner, setOwner] = useState<OwnerSession | null>(null);
  const [secret, setSecret] = useState("");
  const [ownerBusy, setOwnerBusy] = useState(false);
  const [ownerError, setOwnerError] = useState<string | null>(null);
  const [ownerNote, setOwnerNote] = useState<string | null>(null);
  const [unconfirmedId, setUnconfirmedId] = useState<string | null>(() => { const stored = readStored(); return stored?.unconfirmed ? stored.client_request_id : null; });
  const inflight = useRef(false);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const confirmRef = useRef<HTMLButtonElement | null>(null);
  const cancelRef = useRef<HTMLButtonElement | null>(null);
  const recalcRef = useRef(onRecalculate);
  recalcRef.current = onRecalculate;

  /** A finished job: show its result once, drop the stored id, and re-read the analysis when data was persisted. */
  const settle = useCallback((job: RefreshJob) => {
    writeStored(null);
    setPolling(false);
    setStillRunning(false);
    setFinished(job);
    if (job.board_reload_recommended) {
      setRecalcNote("Recalculated from the refreshed data.");
      recalcRef.current();
    }
  }, []);

  const apply = useCallback((next: MatchupRefreshStatus) => {
    setStatus(next);
    setStatusError(null);
    const stored = readStored();
    if (isActive(next.job)) {
      setPolling(true);
      if (stored && Date.now() - stored.started_ms > REFRESH_CLIENT_TIMEOUT_MS) setStillRunning(true);
      return;
    }
    if (stored?.unconfirmed) {
      // Fix Round 1 F1: an unconfirmed start settles only on its own job; otherwise the id is kept for a later status check.
      const match = matchingRefreshJob(next, stored.client_request_id);
      if (match.outcome === "FINISHED" && match.job) { setUnconfirmedId(null); setStartError(null); settle(match.job); }
      else setPolling(false);
      return;
    }
    if (stored) {
      if (next.job && (!next.job.client_request_id || next.job.client_request_id === stored.client_request_id)) settle(next.job);
      else { writeStored(null); setPolling(false); }
    } else setPolling(false);
  }, [settle]);

  /** Re-read the refresh status and the owner session (buttons follow GET owner_authorized, never a local guess). */
  const readStatus = useCallback((signal?: AbortSignal) => {
    api.getMatchupRefresh(signal).then(apply).catch((error) => {
      if (error instanceof ApiError && error.code === "ABORTED") return;
      setStatusError(error instanceof ApiError ? `${error.message}${error.status ? ` (HTTP ${error.status})` : ""}` : "The refresh status could not be read.");
    });
    // A failed session read (for example an older server) leaves the owner state to the refresh controls.
    api.getOwnerSession(signal).then(setOwner).catch(() => { if (!signal?.aborted) setOwner(null); });
  }, [apply]);

  // Initial status read (and resume after a reload while a stored job is running).
  useEffect(() => {
    const controller = new AbortController();
    readStatus(controller.signal);
    return () => controller.abort();
  }, [readStatus]);

  const unlock = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (ownerBusy || !secret) return;
    const value = secret;
    setSecret("");
    setOwnerBusy(true);
    setOwnerError(null);
    setOwnerNote(null);
    api.unlockOwner(value).then((session) => {
      setOwner(session);
      setBlockedCode(null);
      setStartError(null);
      setOwnerNote(session.authorized ? "Owner controls unlocked." : "Owner controls are still locked.");
      readStatus();
    }).catch((error) => {
      const code = error instanceof ApiError ? error.code : null;
      const httpStatus = error instanceof ApiError ? error.status : 0;
      setOwnerError(ownerErrorText(code, httpStatus) ?? (error instanceof ApiError
        ? `Unlock failed — ${error.message}${httpStatus ? ` (HTTP ${httpStatus})` : ""}.` : "Unlock failed."));
    }).finally(() => setOwnerBusy(false));
  };

  const lock = () => {
    if (ownerBusy) return;
    setOwnerBusy(true);
    setOwnerError(null);
    setOwnerNote(null);
    api.lockOwner().then(() => {
      setOwnerNote("Owner controls locked.");
      readStatus();
    }).catch((error) => {
      const code = error instanceof ApiError ? error.code : null;
      setOwnerError(ownerErrorText(code) ?? (error instanceof ApiError ? `Lock failed — ${error.message}.` : "Lock failed."));
      readStatus();
    }).finally(() => setOwnerBusy(false));
  };

  // Poll every ~3 s while a job is active; a slow or failed poll never abandons the job.
  useEffect(() => {
    if (!polling) return;
    let cancelled = false;
    let controller: AbortController | null = null;
    const timer = window.setTimeout(() => {
      controller = new AbortController();
      api.getMatchupRefresh(controller.signal).then((next) => { if (!cancelled) apply(next); }).catch((error) => {
        if (cancelled || (error instanceof ApiError && error.code === "ABORTED")) return;
        setStillRunning(true);
        // Keep polling: re-arm by toggling the state (same value would not re-run the effect).
        setPolling(false);
        window.setTimeout(() => { if (!cancelled) setPolling(true); }, 0);
      });
    }, REFRESH_POLL_MS);
    return () => { cancelled = true; window.clearTimeout(timer); controller?.abort(); };
  }, [polling, status, apply]);

  useEffect(() => { if (dialogScope) confirmRef.current?.focus(); }, [dialogScope]);

  const closeDialog = () => {
    setDialogScope(null);
    window.setTimeout(() => triggerRef.current?.focus(), 0);
  };

  /**
   * Fix Round 1 F1: after an ambiguous POST, read status (GET only) and attach to the job with this client_request_id.
   * Never re-POSTs; never says "No data changed" (the server may have started the job).
   */
  const confirmStart = async (id: string) => {
    setStartError(REFRESH_START_TEXT.UNCONFIRMED);
    try {
      const next = await api.getMatchupRefresh();
      setStatus(next);
      setStatusError(null);
      const match = matchingRefreshJob(next, id);
      if (match.outcome === "RUNNING") {
        setUnconfirmedId(null);
        setStartError(null);
        const stored = readStored();
        if (stored && stored.client_request_id === id) writeStored({ ...stored, unconfirmed: false });
        setPolling(true);
      } else if (match.outcome === "FINISHED" && match.job) {
        setUnconfirmedId(null);
        setStartError(null);
        settle(match.job);
      } else {
        setUnconfirmedId(id);
        setStartError(REFRESH_START_TEXT.NOT_FOUND);
        if (isActive(next.job)) setPolling(true);
      }
    } catch {
      setUnconfirmedId(id);
      setStartError(REFRESH_START_TEXT.UNREAD);
    }
  };

  const checkUnconfirmed = async () => {
    if (!unconfirmedId || inflight.current) return;
    inflight.current = true;
    setPosting(true);
    try { await confirmStart(unconfirmedId); } finally { setPosting(false); inflight.current = false; }
  };

  const start = async (scope: MatchupRefreshScope) => {
    if (inflight.current) return;
    inflight.current = true;
    setDialogScope(null);
    setPosting(true);
    setStartError(null);
    setFinished(null);
    setRecalcNote(null);
    setStillRunning(false);
    setUnconfirmedId(null);
    const id = newClientRequestId();
    writeStored({ client_request_id: id, scope, started_ms: Date.now() });
    try {
      const next = await api.startMatchupRefresh({ scope, client_request_id: id, confirm: true });
      setBlockedCode(null);
      setStatus(next);
      if (isActive(next.job)) setPolling(true);
      else if (next.job) settle(next.job);
      else { writeStored(null); }
    } catch (error) {
      const code = error instanceof ApiError ? error.code ?? null : null;
      const httpStatus = error instanceof ApiError ? error.status : 0;
      if (isAmbiguousStartError(httpStatus, code)) {
        // Fix Round 1 F1: the server may have started the job: keep the stored id and check status (never re-POST).
        writeStored({ client_request_id: id, scope, started_ms: Date.now(), unconfirmed: true });
        await confirmStart(id);
      } else if (httpStatus === 409) {
        setStartError(REFRESH_TEXT.RUNNING);
        writeStored(null);
        setPolling(true);
      } else if (httpStatus === 401 && accessMode === "OWNER_SESSION") {
        // V2.3.3.5A: the owner session expired or was never set: re-read it so the unlock form appears.
        writeStored(null);
        setStartError(`${refreshBlockedText(code) ?? refreshBlockedText("OWNER_AUTH_REQUIRED")} (HTTP 401)`);
        readStatus();
      } else {
        writeStored(null);
        // Fix Round 1b: any 412 is the backup gate; an unknown code still blocks the buttons (generic backup text).
        if (httpStatus === 403 || httpStatus === 412 || code === "OWNER_AUTH_NOT_CONFIGURED" || code === "PRIVATE_ACCESS_NOT_CONFIGURED"
          || code === "ACCESS_MODE_INVALID") {
          setBlockedCode(httpStatus === 412 && !refreshBlockedText(code) ? "BACKUP_NOT_READY" : code ?? (httpStatus === 403 ? "REFRESH_CONTROLS_DISABLED" : "BACKUP_NOT_READY"));
        }
        const blocked = code ? refreshBlockedText(code, httpStatus, accessMode)
          : refreshBlockedText(httpStatus === 403 ? "REFRESH_CONTROLS_DISABLED" : null, httpStatus, accessMode);
        const message = error instanceof ApiError ? `${error.message}${httpStatus ? ` (HTTP ${httpStatus})` : ""}` : "The refresh could not be started.";
        setStartError(blocked ?? `Refresh could not start — ${message}. No data changed.`);
      }
    } finally {
      setPosting(false);
      inflight.current = false;
      window.setTimeout(() => triggerRef.current?.focus(), 0);
    }
  };

  const busy = posting || polling;
  const ownerView = ownerSessionView(owner, status?.controls ?? null);
  const accessMode = accessModeOf(owner, status?.controls ?? null);
  // Personal-Use Access: the page's roster-changed banner follows the same mode (no owner wording in PERSONAL_PRIVATE).
  useEffect(() => { onAccessMode?.(accessMode); }, [accessMode, onAccessMode]);
  const view = refreshToolbarView(status, Date.now(), { busy });
  const blockedText = blockedCode ? refreshBlockedText(blockedCode, 0, accessMode) : null;
  const disabledReason = blockedText ?? view.disabledReason;
  const job = status?.job ?? null;
  const running = isActive(job) ? jobResultView(job) : null;
  const result = running ?? (finished ? jobResultView(finished) : null);
  const confirm = dialogScope ? confirmationText(dialogScope) : null;
  const synthetic = syntheticProvidersView(status?.controls ?? null);

  const onDialogKey = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") { event.preventDefault(); closeDialog(); return; }
    if (event.key === "Tab") {
      const first = cancelRef.current;
      const last = confirmRef.current;
      if (!first || !last) return;
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    }
  };

  return <div className="v2335-toolbar" data-testid="refresh-toolbar">
    {synthetic.show && <p className="v2335a-synthetic" data-testid="synthetic-badge" role="note"><strong>{synthetic.text}</strong></p>}
    <div className="v2335-sources">
      <p className="v2335-overall"><span className="v2335-label">{view.overall.label}</span>
        <strong className="v2335-readiness" data-readiness={view.overall.code}>{view.overall.text}</strong></p>
      {view.sources.map((source) => <p key={source.source} className="v2335-source" data-source={source.source}>
        <span className="v2335-label">{source.label}</span>
        <strong className="v2335-readiness" data-readiness={source.readinessCode}>{source.readiness}</strong>
        <span className="muted"> · {source.timeLabel} {source.lastSuccessText}</span>
        {/* Fix Round 3 DQ-5: the backend's per-source detail, one short line (full text in the title). */}
        {source.detailShort && <span className="v2335-source-detail muted" title={source.detailFull ?? undefined}>{source.detailShort}</span>}
      </p>)}
      {statusError && <p className="v2335-status-error" role="alert">Refresh status could not be read: {statusError}</p>}
    </div>
    <div className="v2335-actions" role="group" aria-label="Refresh controls">
      {view.buttons.map((button) => {
        const disabled = button.clientOnly ? false : Boolean(disabledReason) || busy;
        return <button key={button.id} type="button" className={`button${button.primary ? " v2335-primary" : " button-quiet"}`} disabled={disabled}
          aria-describedby={!button.clientOnly && disabled ? "v2335-refresh-disabled-reason" : undefined}
          title={button.clientOnly ? button.hint : undefined}
          onClick={(event) => {
            if (button.clientOnly) { setRecalcNote("Recalculated from saved data (no provider was contacted)."); onRecalculate(); return; }
            if (!button.scope || disabled || inflight.current) return;
            triggerRef.current = event.currentTarget;
            setDialogScope(button.scope);
          }}>{button.label}</button>;
      })}
    </div>
    {ownerView.showUnlock && <form className="v2335a-owner" data-testid="owner-unlock" aria-label="Unlock owner controls" onSubmit={unlock}>
      <label htmlFor="v2335a-owner-secret">Owner secret</label>
      <input id="v2335a-owner-secret" type="password" name="owner-secret" autoComplete="current-password" spellCheck={false} maxLength={512} required
        value={secret} onChange={(event) => setSecret(event.target.value)} disabled={ownerBusy} aria-describedby={ownerError ? "v2335a-owner-error" : undefined} />
      <button type="submit" className="button" disabled={ownerBusy || !secret}>UNLOCK OWNER CONTROLS</button>
    </form>}
    {ownerError && <p id="v2335a-owner-error" className="v2335-status-error" role="alert" data-testid="owner-error">{ownerError}</p>}
    <p id="v2335-refresh-reason" className="v2335-reason" role="status" aria-live="polite">
      {result ? <span className={`v2335-result v2335-result-${result.tone}`} data-testid="refresh-result">{result.text}{result.tone === "failed" && result.detail ? ` — ${result.detail}` : ""}</span>
        : startError ? <span className="v2335-result v2335-result-failed" data-testid="refresh-result">{startError}</span>
          : null}
      {/* Fix Round 3b: the disabled reason always renders while refresh is disabled, so aria-describedby never dangles; when a
          result is already shown it stays for assistive technology only (no duplicated visible text). */}
      {disabledReason && <span id="v2335-refresh-disabled-reason" data-testid="refresh-disabled-reason"
        className={result || startError ? "sr-only" : undefined}>{result || startError ? ` ${disabledReason}` : disabledReason}</span>}
      {result && startError && <span className="v2335-result v2335-result-failed"> {startError}</span>}
      {stillRunning && <span className="v2335-still" data-testid="refresh-still-running"> {REFRESH_TEXT.STILL_RUNNING}</span>}
      {recalcNote && !busy && <span className="muted" data-testid="recalc-note"> {recalcNote}</span>}
      {ownerNote && <span className="muted" data-testid="owner-note"> {ownerNote}</span>}
    </p>
    {unconfirmedId && !busy && <p className="v2335a-unconfirmed">
      <button type="button" className="button button-quiet" data-testid="check-refresh-status" onClick={() => { void checkUnconfirmed(); }}>CHECK REFRESH STATUS</button>
      <span className="muted"> Reads status only; never starts a refresh.</span></p>}
    {/* V2.3.3.5A: the lock control shares the footnote line so the unlocked toolbar adds no height (UX-11 first viewport). */}
    <p className="v2335-footnote muted">{view.footnote}
      {ownerView.showLock && <span className="v2335a-owner" data-testid="owner-lock">
        {" "}· Owner controls unlocked{ownerView.insecurePreview ? " (preview over plain HTTP)" : ""}.{" "}
        <button type="button" className="button button-quiet v2335a-lock" disabled={ownerBusy} onClick={lock}>LOCK OWNER CONTROLS</button>
      </span>}
    </p>
    {result && result.stages.length > 0 && <details className="matchup-details v2335-progress"><summary>Refresh progress</summary>
      <ul className="matchup-list">{result.stages.map((stage) => <li key={stage.key} data-state={stage.state}>
        <strong>{stage.label}</strong>: {stage.state}{stage.message ? ` — ${stage.message}` : ""}</li>)}</ul>
    </details>}
    {confirm && dialogScope && <div className="v2335-backdrop">
      <div className="v2335-dialog" role="dialog" aria-modal="true" aria-labelledby="v2335-dialog-title" aria-describedby="v2335-dialog-body" onKeyDown={onDialogKey}>
        <h3 id="v2335-dialog-title">{confirm.title}</h3>
        <div id="v2335-dialog-body">{confirm.body.map((line) => <p key={line}>{line}</p>)}</div>
        <div className="v2335-dialog-actions">
          <button type="button" className="button button-quiet" ref={cancelRef} onClick={closeDialog}>CANCEL</button>
          <button type="button" className="button v2335-primary" ref={confirmRef} onClick={() => { void start(dialogScope); }}>START REFRESH</button>
        </div>
      </div>
    </div>}
  </div>;
}
