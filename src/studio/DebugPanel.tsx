import { useCallback, useEffect, useRef, useState } from 'react';
import { refOf, StudioError, studio } from './api';
import { RefNote } from './ChatMessage';
import './debug.css';

/** One record from the operator's log, as GET /studio-api/debug/errors returns it (newest first). */
export type DebugError = { ts: string | number; ref?: string; svc?: string; ev?: string; lvl?: string; error?: string; code?: string | number; status?: number; tool?: string; path?: string; trace?: string; step?: string | number };

const clock = (ts: string | number) => {
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? '--:--:--' : d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' });
};

/**
 * Owner-only: the recent errors of this project from the operator's log. For anyone who is not a debug owner the
 * endpoint answers 404 and this renders nothing.
 */
export function DebugPanel({ token, project }: { token: string; project: string }) {
  // null while the first probe runs; false when the person is not a debug owner.
  const [allowed, setAllowed] = useState<boolean | null>(null);
  const [open, setOpen] = useState(false);
  const [list, setList] = useState<DebugError[] | null>(null);
  const [err, setErr] = useState<{ message: string; ref: string | null } | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState<number | null>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLElement>(null);

  const load = useCallback(() => {
    setBusy(true); setErr(null);
    studio<{ errors?: DebugError[] }>(token, '/debug/errors?project=' + encodeURIComponent(project))
      .then(r => { setAllowed(true); setList(Array.isArray(r.errors) ? r.errors : []); })
      .catch(e => {
        if (e instanceof StudioError && e.status === 404) { setAllowed(false); return; }
        setAllowed(true);
        setErr({ message: "Couldn't load the recent errors.", ref: refOf(e) });
      })
      .finally(() => setBusy(false));
  }, [token, project]);

  // A new project (or a new person) starts from a fresh probe.
  useEffect(() => {
    setAllowed(null); setList(null); setErr(null); setOpen(false);
    load();
  }, [load]);

  const close = () => { setOpen(false); toggle.current?.focus(); };
  const show = () => { setOpen(true); load(); requestAnimationFrame(() => panel.current?.focus()); };

  // Escape closes the panel.
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', esc);
    return () => document.removeEventListener('keydown', esc);
  }, [open]);

  // The command to find a record by its ref; a record without one copies its trace id.
  const copy = (e: DebugError, i: number) => {
    const text = e.ref ? `node tools/trace.mjs ${e.ref}` : e.trace ?? '';
    if (!text || !navigator.clipboard?.writeText) return;
    navigator.clipboard.writeText(text).then(() => {
      setCopied(i);
      window.setTimeout(() => setCopied(c => (c === i ? null : c)), 1500);
    }, () => undefined);
  };

  if (allowed !== true) return null;
  return (
    <>
      <button ref={toggle} type="button" className="cc-btn-quiet st-debug-toggle" aria-expanded={open} aria-haspopup="dialog" data-testid="debug-toggle"
        onClick={() => (open ? close() : show())}>Debug</button>
      {open ? (
        <aside ref={panel} className="st-debug-panel" role="dialog" aria-label="Debug: recent errors" data-testid="debug-panel" tabIndex={-1}>
          <header className="st-debug-head">
            <strong>Recent errors (this project)</strong>
            <div className="st-debug-actions">
              <button type="button" className="cc-btn-quiet" onClick={load} disabled={busy} data-testid="debug-refresh">{busy ? 'Refreshing…' : 'Refresh'}</button>
              <button type="button" className="cc-btn-quiet" onClick={close}>Close</button>
            </div>
          </header>
          {err ? <p role="alert" className="st-debug-err">{err.message}{err.ref ? <>{' '}<RefNote code={err.ref} /></> : null}</p> : null}
          {list === null && !err ? <p role="status" className="st-debug-empty">Loading…</p> : null}
          {list && list.length === 0 ? <p className="st-debug-empty">No errors recorded for this project.</p> : null}
          {list && list.length ? (
            <ol className="st-debug-list">
              {list.map((x, i) => (
                <li key={i} className="st-debug-row" data-testid="debug-row">
                  <div className="st-debug-top">
                    <time dateTime={String(x.ts)} className="st-debug-time">{clock(x.ts)}</time>
                    <code className="st-debug-ref">{x.ref ?? 'no ref'}</code>
                    <span className="st-debug-ev">{[x.svc, x.ev].filter(Boolean).join(' · ')}</span>
                    <button type="button" className="cc-btn-quiet st-debug-copy" data-testid="debug-copy" onClick={() => copy(x, i)} disabled={!x.ref && !x.trace}>
                      {copied === i ? 'Copied' : 'Copy'}
                    </button>
                  </div>
                  <div className="st-debug-msg">{x.error || 'No message'}</div>
                  <div className="st-debug-meta">{[x.tool, x.path, x.status ? 'HTTP ' + x.status : '', x.code ? 'code ' + x.code : ''].filter(Boolean).join(' · ')}</div>
                </li>
              ))}
            </ol>
          ) : null}
        </aside>
      ) : null}
    </>
  );
}
