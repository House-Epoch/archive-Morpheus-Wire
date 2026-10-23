import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { studio } from './api';
import './balances.css';

type Entry = { seq: number; hold_id?: string; ref?: string; at: number | string; type: 'seed' | 'hold' | 'debit' | 'release'; label: string; amount: number };
type Wallet = { balance: number; available: number; held: number; entries: Entry[]; requested_at?: string | null };
type Higgs = { configured: boolean; connected: boolean; use_subscription: boolean };

export const refreshWallet = () => window.dispatchEvent(new Event('studio:wallet'));
/** Opens the header's Video status popover (for example from the video editor's paused notice). */
export const openVideoStatus = () => window.dispatchEvent(new Event('studio:video-open'));

/** The last balance this person saw in this browser, shown while the wallet loads so the header looks the same on every screen. */
const lastKey = (token: string) => {
  try { const sub = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).sub; return typeof sub === 'string' && sub ? 'studio.wallet.last.' + sub : ''; } catch { return ''; }
};
const lastWallet = (token: string): Wallet | null => {
  try {
    const k = lastKey(token), v = k ? localStorage.getItem(k) : null, n = Number(v);
    return v !== null && Number.isFinite(n) ? { balance: n, available: n, held: 0, entries: [] } : null;
  } catch { return null; }
};

/** The one Higgsfield status the page shows: the header pill reads it, and every other view (the video editor) follows it. */
let higgsShared: Higgs | null = null;
const higgsSubs = new Set<(h: Higgs | null) => void>();
const publishHiggs = (h: Higgs | null) => { higgsShared = h; higgsSubs.forEach(f => f(h)); };
export type VideoStatus = 'unknown' | 'paused' | 'disconnected' | 'ready';
const videoStatusOf = (h: Higgs | null): VideoStatus => !h ? 'unknown' : !h.configured ? 'paused' : h.connected ? 'ready' : 'disconnected';
export function useVideoStatus(): VideoStatus {
  const [h, setH] = useState<Higgs | null>(higgsShared);
  useEffect(() => { higgsSubs.add(setH); setH(higgsShared); return () => { higgsSubs.delete(setH); }; }, []);
  return videoStatusOf(h);
}

const num = (n: number) => String(Number(n.toFixed(2)));
const when = (at: number | string) => {
  const d = new Date(typeof at === 'number' && at < 1e12 ? at * 1000 : at);
  return isNaN(d.getTime()) ? '' : d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
};
const MINUS = '−';
const relTime = (at: string, now: number) => {
  const t = new Date(at).getTime();
  if (isNaN(t)) return 'just now';
  const m = Math.floor(Math.max(0, now - t) / 60000);
  if (m < 1) return 'just now';
  if (m < 60) return m + ' min ago';
  const h = Math.floor(m / 60);
  if (h < 24) return h === 1 ? '1 hour ago' : h + ' hours ago';
  const d = Math.floor(h / 24);
  return d === 1 ? '1 day ago' : d + ' days ago';
};
/** Plain work label; never an id or code. */
const plain = (l: string) => {
  const t = (l || '').trim().replace(/^held for (an? )?/i, '');
  if (!t || /[0-9a-f]{8,}|[_/\\]|\d{4,}/i.test(t)) return 'Image';
  return t.charAt(0).toUpperCase() + t.slice(1);
};
type Row = { key: number; at: number | string; label: string; amount: string; kind: 'spend' | 'add' | 'open'; sub?: string };
/** One row per piece of work: a hold with the debit/release that settle it (by hold_id when present, else FIFO by amount). */
function toRows(entries: Entry[]): Row[] {
  type Job = { hold: Entry; remaining: number; parts: Entry[] };
  const EPS = 1e-9;
  const sorted = [...entries].sort((a, b) => a.seq - b.seq);
  const jobs: Job[] = [];
  const out: { sort: number; row: Row }[] = [];
  const standalone = (o: Entry) => {
    const a = num(Math.abs(o.amount));
    out.push({ sort: o.seq, row: o.type === 'seed' ? { key: o.seq, at: o.at, label: 'Credits added', amount: '+' + a, kind: 'add' }
      : o.type === 'release' ? { key: o.seq, at: o.at, label: 'Credits returned', amount: '+' + a, kind: 'add' }
      : { key: o.seq, at: o.at, label: plain(o.label), amount: MINUS + a, kind: 'spend' } });
  };
  for (const e of sorted) {
    if (e.type === 'seed') { standalone(e); continue; }
    if (e.type === 'hold') { jobs.push({ hold: e, remaining: Math.abs(e.amount), parts: [] }); continue; }
    const amt = Math.abs(e.amount);
    const key = e.hold_id || e.ref;
    const job = (key ? jobs.find(j => (j.hold.hold_id || j.hold.ref) === key) : undefined)
      || jobs.find(j => j.remaining > EPS && j.remaining + EPS >= amt);
    if (!job) { standalone(e); continue; }
    job.parts.push(e);
    job.remaining -= amt;
  }
  for (const j of jobs) {
    const latest = j.parts.reduce((m, e) => Math.max(m, e.seq), j.hold.seq);
    const at = (j.parts.find(e => e.seq === latest) || j.hold).at;
    const debit = j.parts.filter(e => e.type === 'debit').reduce((n, e) => n + Math.abs(e.amount), 0);
    const label = plain(j.parts.find(e => e.type === 'debit')?.label || j.hold.label);
    if (!j.parts.length && j.remaining > EPS) out.push({ sort: latest, row: { key: latest, at, label, amount: num(Math.abs(j.hold.amount)) + ' on hold', kind: 'open' } });
    else out.push({ sort: latest, row: { key: latest, at, label, amount: debit > 0 ? MINUS + num(debit) : 'No charge', kind: debit > 0 ? 'spend' : 'add' } });
  }
  return out.sort((a, b) => b.sort - a.sort).map(o => o.row);
}

function CloseButton({ onClick, btnRef }: { onClick: () => void; btnRef: RefObject<HTMLButtonElement | null> }) {
  return (
    <button type="button" className="st-pop-close" aria-label="Close" ref={btnRef} onClick={onClick}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
    </button>
  );
}

/** Closes a popover on Escape or a click outside its wrapper. */
function useDismiss(open: boolean, close: (refocus: boolean) => void) {
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') close(true); };
    const down = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) close(false); };
    document.addEventListener('keydown', key);
    document.addEventListener('mousedown', down);
    return () => { document.removeEventListener('keydown', key); document.removeEventListener('mousedown', down); };
  }, [open, close]);
  return ref;
}

/** The two balances in the top bar: the credit wallet and the Higgsfield connection. */
export function Balances({ token, showVideo = false }: { token: string; showVideo?: boolean }) {
  const [wallet, setWallet] = useState<Wallet | null>(null);
  const [lastSeen] = useState<Wallet | null>(() => lastWallet(token));
  const [walletOpen, setWalletOpen] = useState(false);
  const [higgs, setHiggsLocal] = useState<Higgs | null>(higgsShared);
  const setHiggs = useCallback((h: Higgs | null) => { setHiggsLocal(h); publishHiggs(h); }, []);
  const [higgsOpen, setHiggsOpen] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const [checkedAt, setCheckedAt] = useState<Date | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const walletPill = useRef<HTMLButtonElement>(null);
  const higgsPill = useRef<HTMLButtonElement>(null);

  const loadWallet = useCallback(() => {
    studio<Wallet>(token, '/wallet').then(w => { setWallet(w); try { const k = lastKey(token); if (k) localStorage.setItem(k, String(w.balance)); } catch { /* storage unavailable */ } }).catch(() => setWallet(null));
  }, [token]);
  const loadHiggs = useCallback(() => {
    // A failed status read means connections are unavailable right now, not that the person is disconnected.
    studio<Higgs>(token, '/higgsfield').then(setHiggs).catch(() => setHiggs({ configured: false, connected: false, use_subscription: false }))
      .finally(() => setCheckedAt(new Date()));
  }, [token, setHiggs]);

  useEffect(() => {
    loadWallet();
    window.addEventListener('studio:wallet', loadWallet);
    return () => window.removeEventListener('studio:wallet', loadWallet);
  }, [loadWallet]);
  useEffect(() => {
    loadHiggs();
    window.addEventListener('focus', loadHiggs);
    return () => window.removeEventListener('focus', loadHiggs);
  }, [loadHiggs]);
  useEffect(() => {
    if (!showVideo) return;
    const open = () => { setWalletOpen(false); setHiggsOpen(true); loadHiggs(); };
    window.addEventListener('studio:video-open', open);
    return () => window.removeEventListener('studio:video-open', open);
  }, [showVideo, loadHiggs]);

  const closeWallet = useCallback((refocus = true) => { setWalletOpen(false); if (refocus) walletPill.current?.focus(); }, []);
  const closeHiggs = useCallback((refocus = true) => { setHiggsOpen(false); if (refocus) higgsPill.current?.focus(); }, []);
  useEffect(() => {
    if (!higgsOpen) return;
    setNow(Date.now());
    const t = window.setInterval(() => setNow(Date.now()), 15000);
    return () => window.clearInterval(t);
  }, [higgsOpen]);
  const walletRef = useDismiss(walletOpen, closeWallet);
  const higgsRef = useDismiss(higgsOpen, closeHiggs);
  const walletClose = useRef<HTMLButtonElement>(null);
  const higgsClose = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (walletOpen) walletClose.current?.focus(); }, [walletOpen]);
  useEffect(() => { if (higgsOpen) higgsClose.current?.focus(); }, [higgsOpen]);
  const [requesting, setRequesting] = useState(false);
  const [requestFailed, setRequestFailed] = useState(false);
  const [requestedAt, setRequestedAt] = useState<string | null>(null);
  useEffect(() => { if (wallet?.requested_at) setRequestedAt(wallet.requested_at); }, [wallet]);
  useEffect(() => {
    if (!walletOpen) return;
    setNow(Date.now());
    const t = window.setInterval(() => setNow(Date.now()), 30000);
    return () => window.clearInterval(t);
  }, [walletOpen]);
  const requestCredits = () => {
    setRequesting(true); setRequestFailed(false);
    studio<{ at: string }>(token, '/wallet/request', { method: 'POST' })
      .then(r => { setRequestedAt(r.at || new Date().toISOString()); setNow(Date.now()); })
      .catch(() => setRequestFailed(true))
      .finally(() => setRequesting(false));
  };
  const [checking, setChecking] = useState(false);
  const retry = () => {
    setChecking(true);
    studio<Higgs>(token, '/higgsfield').then(setHiggs).catch(() => setHiggs({ configured: false, connected: false, use_subscription: false }))
      .finally(() => { setChecking(false); setCheckedAt(new Date()); });
  };

  const connect = () => {
    const w = window.open('', '_blank');
    setNote(''); setBusy(true);
    studio<{ url: string }>(token, '/higgsfield/connect', { method: 'POST' })
      .then(r => { if (w) w.location.href = r.url; setWaiting(true); })
      .catch(() => { w?.close(); setNote('Could not open the sign-in.'); })
      .finally(() => setBusy(false));
  };
  const prefer = (use_subscription: boolean) => {
    setBusy(true); setNote('');
    studio<Higgs>(token, '/higgsfield/preference', { method: 'POST', body: JSON.stringify({ use_subscription }) })
      .then(setHiggs).catch(() => setNote('That did not save. Try again.'))
      .finally(() => setBusy(false));
  };

  const rows = wallet ? toRows(wallet.entries) : [];
  const hState = !higgs || checking ? 'unknown' : !higgs.configured ? 'unavailable' : higgs.connected ? 'connected' : 'disconnected';
  const hText = hState === 'unavailable' ? 'Paused' : hState === 'connected' ? 'Ready' : hState === 'disconnected' ? 'Not connected' : 'Checking';
  const pillWord = hText.toLowerCase();
  const ago = (() => {
    if (!checkedAt) return '';
    const m = Math.floor(Math.max(0, now - checkedAt.getTime()) / 60000);
    return m < 1 ? 'Checked just now' : m === 1 ? 'Checked 1 min ago' : m < 60 ? 'Checked ' + m + ' min ago' : 'Checked over an hour ago';
  })();
  const low = !!wallet && wallet.balance < 5;
  return (
    <div className="st-balances" data-testid="balances">
      <span className="st-pop" ref={walletRef}>
        <button type="button" className="st-pill" data-testid="wallet-pill" ref={walletPill} aria-expanded={walletOpen} aria-label={wallet ? 'Wallet: ' + num(wallet.balance) + ' credits' : 'Wallet'}
          onClick={() => { const next = !walletOpen; setWalletOpen(next); if (next) loadWallet(); }}>
          {wallet || lastSeen ? <b>{num((wallet ?? lastSeen)!.balance)}<span className="st-cr-word"> credits</span><span className="st-cr-short" aria-hidden="true"> cr</span></b> : <><span className="st-pill-skel" aria-hidden="true" /><span className="cc-sr">Loading credits</span></>}
          <span className="cc-sr">Wallet</span>
        </button>
        {walletOpen ? <div className="st-backdrop" data-testid="wallet-backdrop" onClick={() => closeWallet()} /> : null}
        {walletOpen ? (
          <div className="st-popover st-wallet" role="dialog" aria-label="Wallet activity" data-testid="wallet-panel">
            <div className="st-pop-head"><h2 className="st-pop-title">Wallet</h2><CloseButton onClick={() => closeWallet()} btnRef={walletClose} /></div>
            <p className="st-balance">{wallet ? num(wallet.balance) : '—'} <span>credits</span></p>
            <p className="st-muted st-pop-note">Credits pay for images and video. You only pay for what is made.</p>
            {low ? <p className="st-low" role="status">Your balance is low.</p> : null}
            <div className="st-request">
              {requestedAt ? (
                <p className="st-muted st-pop-note" role="status">Request sent · {relTime(requestedAt, now)}. We'll add credits soon.</p>
              ) : (
                <small>The team adds credits to your account.</small>
              )}
              <button type="button" className="cc-btn-quiet" data-testid="request-credits" disabled={requesting || !!requestedAt} onClick={requestCredits}>
                {requesting ? 'Sending…' : 'Request credits'}
              </button>
              {requestFailed ? <p role="alert" className="splash-error">That didn't go through. Try again.</p> : null}
            </div>
            {wallet && wallet.held > 0 ? <small>Available {num(wallet.available)} · Reserved {num(wallet.held)}</small> : null}
            <h3 className="st-pop-label">Activity</h3>
            {rows.length ? (
              <>
                <ul className={'st-ledger' + (showAll ? ' is-all' : '')}>
                  {(showAll ? rows : rows.slice(0, 6)).map(r => (
                    <li key={r.key}>
                      <span className="st-led-main">{r.label}<small>{when(r.at)}</small></span>
                      <span className="st-led-amt"><b className={'st-amt ' + (r.kind === 'open' ? 'is-hold' : r.kind === 'add' ? 'is-add' : 'is-spend')}>{r.amount}</b>{r.sub ? <small>{r.sub}</small> : null}</span>
                    </li>
                  ))}
                </ul>
                {rows.length > 6 ? <button type="button" className="st-link" aria-expanded={showAll} onClick={() => setShowAll(!showAll)}>{showAll ? 'Show fewer' : 'See all activity'}</button> : null}
              </>
            ) : <p className="st-muted">No activity yet.</p>}
          </div>
        ) : null}
      </span>
      {showVideo ? <span className="st-pop" ref={higgsRef}>
        <button type="button" className="st-pill st-pill-higgs" data-testid="higgsfield-pill" ref={higgsPill} aria-expanded={higgsOpen} aria-label={'Video: ' + hText}
          onClick={() => { const next = !higgsOpen; setHiggsOpen(next); if (next) loadHiggs(); }}>
          {hState === 'unknown' ? <i className="st-spin" aria-hidden="true" /> : <i className={'st-dot is-' + hState} aria-hidden="true" />}
          <b className="st-hname">Video</b>
          <span className={'st-hstate is-' + hState} aria-hidden="true"><span className="st-hsep">· </span>{pillWord}</span>
        </button>
        {higgsOpen ? <div className="st-backdrop" data-testid="higgsfield-backdrop" onClick={() => closeHiggs()} /> : null}
        {higgsOpen ? (
          <div className="st-popover" role="dialog" aria-label="Video status" data-testid="higgsfield-panel">
            <div className="st-pop-head"><h2 className="st-pop-title">Video</h2><CloseButton onClick={() => closeHiggs()} btnRef={higgsClose} /></div>
            <p className={'st-muted st-hstatus is-' + hState}>{hState === 'unknown' ? <i className="st-spin" aria-hidden="true" /> : <i className={'st-dot is-' + hState} aria-hidden="true" />}<b>{hText}</b></p>
            {higgs && !higgs.configured ? (
              <>
                <p>Making new video clips is paused. Our video service (Higgsfield) isn't responding.</p>
                <p className="st-muted st-pop-note">Pictures in the chat still work, and you can still edit and export videos. Nothing is charged meanwhile.</p>
                <div className="cc-actions"><button type="button" className="cc-btn-quiet" disabled={checking} onClick={retry}>{checking ? <><i className="st-spin" aria-hidden="true" /> Checking…</> : 'Check again'}</button></div>
              </>
            ) : null}
            {higgs && higgs.configured && !higgs.connected ? (
              <>
                <p>Connect your Higgsfield account to make new video clips.</p>
                <p className="st-muted st-pop-note">Pictures in the chat still work without it.</p>
                <div className="cc-actions">
                  <button type="button" className="splash-button" disabled={busy} onClick={connect}>Connect</button>
                  {waiting ? <button type="button" className="cc-btn-quiet" onClick={loadHiggs}>Check again</button> : null}
                </div>
                {waiting ? <p>Finish signing in on the new tab, then come back.</p> : null}
              </>
            ) : null}
            {higgs && higgs.configured && higgs.connected ? (
              <>
                <p>Your Higgsfield account is connected. New video clips can be made now.</p>
                <label className="st-check">
                  <input type="checkbox" checked={higgs.use_subscription} disabled={busy} onChange={e => prefer(e.target.checked)} />
                  Use my own subscription
                </label>
              </>
            ) : null}
            {note ? <p role="alert" className="splash-error">{note}</p> : null}
            {ago ? <small className="st-checked" role="status">{ago}</small> : null}
          </div>
        ) : null}
      </span> : null}
    </div>
  );
}
