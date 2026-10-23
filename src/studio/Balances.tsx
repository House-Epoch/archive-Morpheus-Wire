import { useCallback, useEffect, useRef, useState } from 'react';
import { studio } from './api';

type Entry = { seq: number; at: number | string; type: 'seed' | 'hold' | 'debit' | 'release'; label: string; amount: number };
type Wallet = { balance: number; available: number; held: number; entries: Entry[] };
type Higgs = { configured: boolean; connected: boolean; use_subscription: boolean };

export const refreshWallet = () => window.dispatchEvent(new Event('studio:wallet'));

const num = (n: number) => String(Number(n.toFixed(2)));
const when = (at: number | string) => {
  const d = new Date(typeof at === 'number' && at < 1e12 ? at * 1000 : at);
  return isNaN(d.getTime()) ? '' : d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
};
const signed = (e: Entry) => {
  const a = num(Math.abs(e.amount));
  return e.type === 'seed' || e.type === 'release' ? '+' + a : e.type === 'debit' ? '−' + a : 'Held ' + a;
};

/** Closes a popover on Escape or a click outside its wrapper. */
function useDismiss(open: boolean, close: () => void) {
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') close(); };
    const down = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) close(); };
    document.addEventListener('keydown', key);
    document.addEventListener('mousedown', down);
    return () => { document.removeEventListener('keydown', key); document.removeEventListener('mousedown', down); };
  }, [open, close]);
  return ref;
}

/** The two balances in the top bar: the credit wallet and the Higgsfield connection. */
export function Balances({ token }: { token: string }) {
  const [wallet, setWallet] = useState<Wallet | null>(null);
  const [walletOpen, setWalletOpen] = useState(false);
  const [higgs, setHiggs] = useState<Higgs | null>(null);
  const [higgsOpen, setHiggsOpen] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);

  const loadWallet = useCallback(() => {
    studio<Wallet>(token, '/wallet').then(setWallet).catch(() => setWallet(null));
  }, [token]);
  const loadHiggs = useCallback(() => {
    // A failed status read means connections are unavailable right now, not that the person is disconnected.
    studio<Higgs>(token, '/higgsfield').then(setHiggs).catch(() => setHiggs({ configured: false, connected: false, use_subscription: false }));
  }, [token]);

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

  const closeWallet = useCallback(() => setWalletOpen(false), []);
  const closeHiggs = useCallback(() => setHiggsOpen(false), []);
  const walletRef = useDismiss(walletOpen, closeWallet);
  const higgsRef = useDismiss(higgsOpen, closeHiggs);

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

  return (
    <div className="st-balances">
      <span className="st-pop" ref={walletRef}>
        <button type="button" className="st-pill" data-testid="wallet-pill" aria-expanded={walletOpen}
          onClick={() => { const next = !walletOpen; setWalletOpen(next); if (next) loadWallet(); }}>
          Wallet <b>{wallet ? num(wallet.balance) + ' credits' : '—'}</b>
        </button>
        {walletOpen ? (
          <div className="st-popover" role="dialog" aria-label="Wallet activity" data-testid="wallet-panel">
            {wallet && wallet.held > 0 ? <small>Available {num(wallet.available)} · Held {num(wallet.held)}</small> : null}
            {wallet && wallet.entries.length ? (
              <ul className="st-ledger">
                {wallet.entries.map(e => (
                  <li key={e.seq}><span>{e.label}<small>{when(e.at)}</small></span><b>{signed(e)}</b></li>
                ))}
              </ul>
            ) : <p>No activity yet.</p>}
          </div>
        ) : null}
      </span>
      <span className="st-pop" ref={higgsRef}>
        <button type="button" className="st-pill" data-testid="higgsfield-pill" aria-expanded={higgsOpen}
          onClick={() => { const next = !higgsOpen; setHiggsOpen(next); if (next) loadHiggs(); }}>
          Higgsfield <b>{higgs ? (!higgs.configured ? 'Unavailable' : higgs.connected ? 'Connected' : 'Not connected') : '—'}</b>
        </button>
        {higgsOpen ? (
          <div className="st-popover" role="dialog" aria-label="Higgsfield" data-testid="higgsfield-panel">
            {higgs && !higgs.configured ? <p>Connections are not available right now.</p> : null}
            {higgs && higgs.configured && !higgs.connected ? (
              <>
                <div className="cc-actions">
                  <button type="button" className="splash-button" disabled={busy} onClick={connect}>Connect</button>
                  {waiting ? <button type="button" className="cc-btn-quiet" onClick={loadHiggs}>Check again</button> : null}
                </div>
                {waiting ? <p>Finish signing in on the new tab, then come back.</p> : null}
              </>
            ) : null}
            {higgs && higgs.configured ? (
              <label className="st-check">
                <input type="checkbox" checked={higgs.use_subscription} disabled={!higgs.connected || busy} onChange={e => prefer(e.target.checked)} />
                Use my Higgsfield subscription
              </label>
            ) : null}
            {higgs && higgs.configured ? <small>Generations through the story pipeline use your own Higgsfield plan.</small> : null}
            {note ? <p role="alert" className="splash-error">{note}</p> : null}
          </div>
        ) : null}
      </span>
    </div>
  );
}
