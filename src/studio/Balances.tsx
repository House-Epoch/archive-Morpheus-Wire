import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';
import { studio } from './api';
import { SetupDialog } from '../ConnectorGrid';
import { logoFor } from '../hosts';
import { REASONS } from '../MediaProviders';
import { PAYER_NAMES, fmt, payerStatus, type MediaId, type PayerId, type ProviderState } from './payer-status';
import './balances.css';

type Entry = { seq: number; hold_id?: string; ref?: string; at: number | string; type: 'seed' | 'hold' | 'debit' | 'release'; label: string; amount: number };
type Wallet = { balance: number; available: number; held: number; entries: Entry[]; requested_at?: string | null };
type Media = ProviderState['providers'][number];
type Providers = ProviderState & { payer: PayerId };

export const refreshWallet = () => window.dispatchEvent(new Event('studio:wallet'));

/** A missing or non-numeric amount shows as a dash; it never reaches toFixed. */
const num = (n: number) => Number.isFinite(n) ? String(Number(n.toFixed(2))) : '—';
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

/** Where a provider sign-in that started in the Studio returns to; App sends the connectors return back here. */
export const STUDIO_RETURN = 'mw:studio-return';
const TOP_UPS = [100, 250, 500, 1000];
const WALLET_LOGO = '/brand/morpheus-mark.svg';
const NAMES = PAYER_NAMES;

/**
 * The top bar's payer picker: one pill naming who pays for generation (Morpheus Wallet, Higgsfield or Runway) with that
 * balance, a menu to switch, the wallet's activity and top-up, and the connect step for a provider not yet connected.
 */
export function Balances({ token }: { token: string }) {
  const [wallet, setWallet] = useState<Wallet | null>(null);
  const [prov, setProv] = useState<Providers | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [walletOpen, setWalletOpen] = useState(false);
  const [connectId, setConnectId] = useState<Media['id'] | null>(null);
  const [topUp, setTopUp] = useState<{ amount: number; step: 'pick' | 'pay' } | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');
  const [notice, setNotice] = useState<{ text: string; tone: 'on' | 'wait' | 'bad' } | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const pill = useRef<HTMLButtonElement>(null);

  const loadWallet = useCallback(() => {
    studio<Wallet>(token, '/wallet').then(setWallet).catch(() => setWallet(null));
  }, [token]);
  // A failed read means connections are unavailable right now, not that the person is disconnected.
  const loadProviders = useCallback(() => studio<Providers>(token, '/providers').then(p => { setProv(p); return p; })
    .catch(() => { setProv(p => p ?? { payer: 'wallet', available: false, providers: [] }); return null; }), [token]);

  useEffect(() => {
    loadWallet();
    window.addEventListener('studio:wallet', loadWallet);
    return () => window.removeEventListener('studio:wallet', loadWallet);
  }, [loadWallet]);
  useEffect(() => {
    void loadProviders();
    const onFocus = () => void loadProviders();
    window.addEventListener('focus', onFocus);
    return () => window.removeEventListener('focus', onFocus);
  }, [loadProviders]);

  // Live credits for one connected provider; a provider that reports none keeps the plain "Connected" line.
  const loadBalance = useCallback((id: MediaId) => {
    studio<{ credits: number | null }>(token, '/providers/' + id + '/balance')
      .then(b => setProv(p => p ? { ...p, providers: p.providers.map(m => (m.id === id ? { ...m, credits: b.credits } : m)) } : p))
      .catch(() => undefined);
  }, [token]);

  const choose = useCallback((payer: PayerId) => {
    setProv(p => p ? { ...p, payer } : p);
    studio<{ payer: PayerId }>(token, '/providers/payer', { method: 'POST', body: JSON.stringify({ payer }) })
      .then(r => setProv(p => p ? { ...p, payer: r.payer } : p))
      .catch(() => { setNotice({ text: 'That choice did not save. Try again.', tone: 'bad' }); void loadProviders(); });
  }, [token, loadProviders]);

  // Back from a provider's sign-in (?provider=…&status=… on the Studio route): say how it went, and pay with it if connected.
  useEffect(() => {
    const [route, q] = window.location.hash.split('?');
    if (!q) return;
    const query = new URLSearchParams(q);
    const id = query.get('provider'), status = query.get('status');
    if ((id !== 'higgsfield' && id !== 'runway') || !status) return;
    history.replaceState(null, '', window.location.pathname + window.location.search + route);
    const name = NAMES[id];
    if (status === 'denied') { setNotice({ text: name + ' sign-in was cancelled. Nothing changed.', tone: 'wait' }); return; }
    if (status !== 'connected') { setNotice({ text: name + ' did not connect. ' + (REASONS[query.get('reason') || ''] || 'Try again.'), tone: 'bad' }); return; }
    void loadProviders().then(p => {
      if (p?.providers.find(m => m.id === id)?.connected) { choose(id); setNotice({ text: name + ' is connected and now pays for new work.', tone: 'on' }); }
      else setNotice({ text: name + ' was connected to a different account. Connect again from here.', tone: 'wait' });
    });
  }, [loadProviders, choose]);
  useEffect(() => {
    if (!notice || notice.tone === 'bad') return;
    const t = window.setTimeout(() => setNotice(null), 8000);
    return () => window.clearTimeout(t);
  }, [notice]);

  const closeMenu = useCallback((refocus = true) => { setMenuOpen(false); if (refocus) pill.current?.focus(); }, []);
  const closeWallet = useCallback((refocus = true) => { setWalletOpen(false); if (refocus) pill.current?.focus(); }, []);
  const menuRef = useDismiss(menuOpen, closeMenu);
  const walletRef = useDismiss(walletOpen, closeWallet);
  const walletClose = useRef<HTMLButtonElement>(null);
  const firstItem = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (walletOpen) walletClose.current?.focus(); }, [walletOpen]);
  useEffect(() => { if (menuOpen) firstItem.current?.focus(); }, [menuOpen]);
  const [requesting, setRequesting] = useState(false);
  const [requestFailed, setRequestFailed] = useState(false);
  const [requestedAt, setRequestedAt] = useState<string | null>(null);
  useEffect(() => { if (wallet?.requested_at) setRequestedAt(wallet.requested_at); }, [wallet]);
  useEffect(() => {
    if (!walletOpen && !topUp) return;
    setNow(Date.now());
    const t = window.setInterval(() => setNow(Date.now()), 30000);
    return () => window.clearInterval(t);
  }, [walletOpen, topUp]);
  const requestCredits = () => {
    setRequesting(true); setRequestFailed(false);
    studio<{ at: string }>(token, '/wallet/request', { method: 'POST' })
      .then(r => { setRequestedAt(r.at || new Date().toISOString()); setNow(Date.now()); })
      .catch(() => setRequestFailed(true))
      .finally(() => setRequesting(false));
  };

  // The same Morpheus sign-in as the Connectors page; this tab goes to the provider and comes back to this Studio page.
  const signIn = (id: Media['id']) => {
    setNote(''); setBusy(true);
    sessionStorage.setItem(STUDIO_RETURN, window.location.hash.split('?')[0] || '#/studio');
    studio<{ url: string }>(token, '/providers/' + id + '/connect', { method: 'POST' })
      .then(r => {
        const url = new URL(r.url);
        if (url.protocol !== 'https:') throw Error('bad address');
        window.location.assign(url.href);
      })
      .catch(() => { sessionStorage.removeItem(STUDIO_RETURN); setNote('The sign-in did not open. Try again.'); setBusy(false); });
  };

  const pick = (id: PayerId) => {
    closeMenu(false);
    if (id === 'wallet') { choose('wallet'); if (wallet && wallet.balance <= 0) setTopUp({ amount: TOP_UPS[1], step: 'pick' }); return; }
    if (media(id)?.connected) choose(id);
    else { setNote(''); setConnectId(id); }
  };

  const payer = prov?.payer ?? 'wallet';
  function media(id: PayerId) { return prov?.providers.find(p => p.id === id); }
  const status = (id: PayerId): string => payerStatus(id, wallet, prov);
  // The selected connector's credits, read again each time it is chosen (and when the menu opens, for all connected).
  const selectedConnected = payer !== 'wallet' && !!media(payer)?.connected;
  useEffect(() => { if (payer !== 'wallet' && selectedConnected) loadBalance(payer); }, [payer, selectedConnected, loadBalance]);
  const logo = (id: PayerId) => (id === 'wallet' ? WALLET_LOGO : logoFor(id) || '');
  const current = status(payer);
  const rows = wallet ? toRows(wallet.entries) : [];
  const low = !!wallet && wallet.balance < 5;
  const connectName = connectId ? NAMES[connectId] : '';
  const offline = !!prov && (!prov.available || (connectId ? !media(connectId)?.configured : false));
  const openTopUp = () => setTopUp({ amount: TOP_UPS[1], step: 'pick' });

  return (
    <div className="st-balances" data-testid="balances">
      {notice ? (
        <p className={'st-pay-notice is-' + notice.tone} role={notice.tone === 'bad' ? 'alert' : 'status'} data-testid="payer-notice">
          <span>{notice.text}</span>
          <button type="button" className="st-pop-close" aria-label="Dismiss" onClick={() => setNotice(null)}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg></button>
        </p>
      ) : null}
      <span className="st-pop" ref={menuRef}>
        <button type="button" className="st-pill st-payer" data-testid="payer-pill" ref={pill} aria-haspopup="menu" aria-expanded={menuOpen}
          aria-label={'Pay with ' + NAMES[payer] + (current ? ', ' + current : '')}
          onClick={() => { const next = !menuOpen; setMenuOpen(next); setWalletOpen(false); if (next) { loadWallet(); void loadProviders().then(p => p?.providers.filter(m => m.connected).forEach(m => loadBalance(m.id))); } }}>
          <img className="st-payer-logo" src={logo(payer)} alt="" aria-hidden="true" />
          <span className="st-payer-name">{NAMES[payer]}</span>
          {current ? <b className={'st-payer-amt' + (payer === 'wallet' ? (low ? ' is-low' : '') : !media(payer)?.connected ? ' is-off' : '')}>{current}</b>
            : <><span className="st-pill-skel" aria-hidden="true" /><span className="cc-sr">Loading</span></>}
          <svg className="st-payer-chev" viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
        </button>
        {menuOpen ? <div className="st-backdrop" onClick={() => closeMenu()} /> : null}
        {menuOpen ? (
          <div className="st-popover st-payer-menu" role="menu" aria-label="Pay with" data-testid="payer-menu"
            onKeyDown={e => {
              if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
              e.preventDefault();
              const items = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"],[role="menuitem"]'));
              const at = items.indexOf(document.activeElement as HTMLButtonElement);
              items[(at + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length]?.focus();
            }}>
            <h2 className="st-pop-label">Pay with</h2>
            {(['wallet', 'higgsfield', 'runway'] as PayerId[]).map((id, i) => {
              const s = status(id);
              const on = id === 'wallet' || !!media(id)?.connected;
              return (
                <button key={id} type="button" role="menuitemradio" aria-checked={payer === id} className={'st-payer-item' + (payer === id ? ' is-chosen' : '')}
                  ref={i === 0 ? firstItem : undefined} data-testid={'payer-' + id} onClick={() => pick(id)}>
                  <img className="st-payer-logo" src={logo(id)} alt="" aria-hidden="true" />
                  <span className="st-payer-text"><b>{NAMES[id]}</b><small className={on ? 'is-on' : ''}>{s || 'Checking…'}</small></span>
                  {payer === id ? <svg className="st-payer-tick" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 5 5 9-10" /></svg>
                    : !on ? <span className="st-payer-cta" aria-hidden="true">Connect</span> : null}
                </button>
              );
            })}
            <div className="st-payer-foot">
              <button type="button" role="menuitem" className="st-link" data-testid="payer-add-credits" onClick={() => { closeMenu(false); openTopUp(); }}>Add credits</button>
              <button type="button" role="menuitem" className="st-link" data-testid="payer-activity" onClick={() => { closeMenu(false); loadWallet(); setWalletOpen(true); }}>Wallet activity</button>
            </div>
          </div>
        ) : null}
      </span>
      <span className="st-pop" ref={walletRef}>
        {walletOpen ? <div className="st-backdrop" data-testid="wallet-backdrop" onClick={() => closeWallet()} /> : null}
        {walletOpen ? (
          <div className="st-popover st-wallet" role="dialog" aria-label="Wallet activity" data-testid="wallet-panel">
            <div className="st-pop-head"><h2 className="st-pop-title">Morpheus Wallet</h2><CloseButton onClick={() => closeWallet()} btnRef={walletClose} /></div>
            <p className="st-balance">{wallet ? num(wallet.balance) : '—'} <span>credits</span></p>
            <p className="st-muted st-pop-note">Credits pay for images and video. You only pay for what is made.</p>
            {low ? <p className="st-low" role="status">Your balance is low.</p> : null}
            <div className="st-request">
              <button type="button" className="cc-btn-quiet" data-testid="wallet-add-credits" onClick={() => { closeWallet(false); openTopUp(); }}>Add credits</button>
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

      {connectId ? (
        <SetupDialog title={'Connect ' + connectName} logo={logoFor(connectId)} onClose={() => { setConnectId(null); pill.current?.focus(); }}>
          <p className="cc-note">Pay for images and video with your own {connectName} credits.</p>
          <ol className="cc-steps">
            <li>{connectName} opens its own sign-in page.</li>
            <li>Approve Morpheus Wire, then you come straight back here.</li>
          </ol>
          {offline ? <p className="cc-note">{connectName} connections are paused right now. Try again soon.</p> : null}
          <button type="button" className="splash-button cc-go" disabled={busy || offline || !prov} onClick={() => signIn(connectId)} data-testid={'start-' + connectId}>
            {busy ? 'Opening ' + connectName + '…' : 'Sign in to ' + connectName}
          </button>
          {note ? <p role="alert" className="splash-error">{note}</p> : null}
        </SetupDialog>
      ) : null}

      {topUp ? (
        <SetupDialog title={topUp.step === 'pick' ? 'Add credits' : 'Payment'} logo={WALLET_LOGO} onClose={() => { setTopUp(null); pill.current?.focus(); }}
          status={<span className="cc-status">Balance {wallet ? fmt(wallet.balance) : '—'} credits</span>}>
          {topUp.step === 'pick' ? (
            <>
              <p className="cc-note">Choose how many credits to add to your Morpheus Wallet.</p>
              <div className="st-topup" role="radiogroup" aria-label="Amount">
                {TOP_UPS.map(a => (
                  <button key={a} type="button" role="radio" aria-checked={topUp.amount === a} className={'st-topup-opt' + (topUp.amount === a ? ' is-chosen' : '')}
                    data-testid={'topup-' + a} onClick={() => setTopUp({ amount: a, step: 'pick' })}>
                    <b>{a.toLocaleString()}</b><small>credits</small>
                  </button>
                ))}
              </div>
              <button type="button" className="splash-button cc-go" data-testid="topup-continue" onClick={() => setTopUp({ amount: topUp.amount, step: 'pay' })}>
                Continue to payment
              </button>
            </>
          ) : (
            <>
              <div className="st-pay-sum"><span>Adding</span><b>{topUp.amount.toLocaleString()} credits</b></div>
              <div className="st-pay-soon" data-testid="payment-placeholder">
                <b>Card payment is coming soon</b>
                <p>You have not been charged. Until then, the team can add credits for you.</p>
              </div>
              <div className="cc-actions">
                <button type="button" className="cc-btn-quiet" data-testid="topup-back" onClick={() => setTopUp({ amount: topUp.amount, step: 'pick' })}>Back</button>
                <button type="button" className="splash-button" data-testid="request-credits" disabled={requesting || !!requestedAt} onClick={requestCredits}>
                  {requesting ? 'Sending…' : requestedAt ? 'Request sent' : 'Ask the team'}
                </button>
              </div>
              {requestedAt ? <p className="cc-note" role="status">Request sent · {relTime(requestedAt, now)}. We'll add credits soon.</p> : null}
              {requestFailed ? <p role="alert" className="splash-error">That didn't go through. Try again.</p> : null}
            </>
          )}
        </SetupDialog>
      ) : null}
    </div>
  );
}
