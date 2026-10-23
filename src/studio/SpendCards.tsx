import { useCallback, useEffect, useRef, useState } from 'react';
import { studio } from './api';
import { refreshWallet } from './Balances';

type Binding = { project_id: string; workspace_id: string; wave_id: string };
type WaveView = {
  state: string; title?: string; project_name?: string; workspace_name?: string; estimate_credits: number | null;
  items: { label: string; credits: number }[]; can_approve: boolean; expires_at: number | null;
  outcome?: 'approved' | 'unconfirmed' | 'stale' | 'not_pending';
};

const STATE_WORDS: Record<string, string> = {
  pending: 'This is waiting for your approval.', approved: 'Approved.', declined: 'Not approved.', cancelled: 'This was cancelled.',
  expired: 'This approval timed out. Review it again.', running: 'This is already running.', done: 'This is already finished.', failed: 'This did not finish.',
};
const stateWords = (s: string) => STATE_WORDS[s] ?? 'This is no longer waiting for approval.';
const credits = (n: number) => String(Number(n.toFixed(2))) + (n === 1 ? ' credit' : ' credits');

/** A spend the agent asked for: nothing is spent until the person approves, and a second click can never go through. */
export function WaveCard({ token, binding }: { token: string; binding: Binding }) {
  const [view, setView] = useState<WaveView | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [local, setLocal] = useState<'' | 'declined'>('');
  const [failed, setFailed] = useState(false);
  const sent = useRef(false);
  const body = JSON.stringify(binding);

  const preview = useCallback((keep?: string) => {
    setBusy(true); setFailed(false);
    studio<WaveView>(token, '/waves/preview', { method: 'POST', body })
      .then(v => { setView(v); sent.current = false; setMessage(keep ?? ''); })
      .catch(() => { setFailed(true); setMessage('We could not load this estimate.'); })
      .finally(() => setBusy(false));
  }, [token, body]);
  useEffect(() => { preview(); }, [preview]);

  const approve = () => {
    if (sent.current) return;
    sent.current = true; setBusy(true); setMessage('');
    studio<WaveView>(token, '/waves/approve', { method: 'POST', body })
      .then(v => {
        setView(v); refreshWallet();
        if (v.outcome === 'approved') setMessage('Approved. Nothing else is spent without you.');
        else if (v.outcome === 'unconfirmed') setMessage('We could not confirm it yet. Check again before trying anything else.');
        else if (v.outcome === 'stale') { setMessage('This estimate changed. Review the new one.'); sent.current = false; preview('This estimate changed. Review the new one.'); }
        else setMessage(stateWords(v.state));
      })
      .catch(e => {
        if (e instanceof Error && e.message === 'preview_expired') { sent.current = false; preview('This approval timed out. Review it again.'); }
        else { setMessage('That did not go through. Check again before trying anything else.'); setView(v => v ? { ...v, outcome: 'unconfirmed' } : v); }
      })
      .finally(() => setBusy(false));
  };

  const done = view?.state === 'approved' || view?.outcome === 'approved';
  const unconfirmed = view?.outcome === 'unconfirmed';
  const showButtons = view && !done && !unconfirmed && !local && view.outcome !== 'not_pending' && !failed;
  return (
    <div className="st-approve" role="group" aria-label="Approve spending" data-testid="wave-card">
      <strong>{view?.title || 'Approve spending'}</strong>
      {!view && !failed ? <p role="status">Loading the estimate…</p> : null}
      {view && view.items.length ? <ul className="st-items">{view.items.map((it, i) => <li key={i}>{it.label} · {credits(it.credits)}</li>)}</ul> : null}
      {view && typeof view.estimate_credits === 'number' ? <p>Estimate: {credits(view.estimate_credits)}</p> : null}
      {showButtons ? (
        <div className="cc-actions">
          <button type="button" className="cc-btn-quiet" disabled={busy} onClick={() => setLocal('declined')}>Not yet</button>
          <button type="button" className="splash-button" disabled={busy || !view.can_approve} onClick={approve} data-testid="approve-wave">Approve</button>
        </div>
      ) : null}
      {local ? <p role="status">Nothing was approved.</p> : null}
      {done && !message ? <p role="status" className="st-approve-done">Approved.</p> : null}
      {message && !local ? <p role="status" className={done ? 'st-approve-done' : undefined}>{message}</p> : null}
      {view?.outcome === 'not_pending' && !message ? <p role="status">{stateWords(view.state)}</p> : null}
      {(unconfirmed || failed) && !local ? <div className="cc-actions"><button type="button" className="cc-btn-quiet" disabled={busy} onClick={() => preview()}>Check again</button></div> : null}
      {showButtons ? <small>Nothing is spent until you approve.</small> : null}
    </div>
  );
}

type ImageView = {
  image_id: string; status: 'awaiting_approval' | 'running' | 'done' | 'failed' | 'unconfirmed' | 'declined';
  prompt: string; aspect_ratio?: string; resolution?: string; quality?: string; estimate_credits?: number | null;
  credits_spent: number | null; error: string | null; has_file: boolean;
};

/** One image the agent proposed: approve it, wait while it is made, then see it. */
export function ImageCard({ token, imageId }: { token: string; imageId: string }) {
  const [view, setView] = useState<ImageView | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [src, setSrc] = useState('');
  const sent = useRef(false);
  const was = useRef('');
  const path = '/images/' + encodeURIComponent(imageId);

  const load = useCallback(() => studio<ImageView>(token, path).then(setView), [token, path]);
  useEffect(() => { load().catch(() => setMessage('We could not load this image.')); }, [load]);

  const status = view?.status;
  useEffect(() => {
    if (status !== 'running') return;
    const t = setInterval(() => { load().catch(() => undefined); }, 3000);
    return () => clearInterval(t);
  }, [status, load]);
  useEffect(() => {
    if (was.current === 'running' && status && status !== 'running') refreshWallet();
    was.current = status ?? '';
  }, [status]);

  const hasFile = status === 'done' && view?.has_file;
  useEffect(() => {
    if (!hasFile) return;
    let url = '', live = true;
    fetch('/studio-api' + path + '/file', { headers: { Authorization: 'Bearer ' + token }, cache: 'no-store' })
      .then(r => { if (!r.ok) throw Error('file'); return r.blob(); })
      .then(b => { if (live) { url = URL.createObjectURL(b); setSrc(url); } })
      .catch(() => { if (live) setMessage('We could not show the image.'); });
    return () => { live = false; if (url) URL.revokeObjectURL(url); setSrc(''); };
  }, [hasFile, token, path]);

  const approve = () => {
    if (sent.current) return;
    sent.current = true; setBusy(true); setMessage('');
    studio<ImageView>(token, path + '/approve', { method: 'POST' })
      .then(v => { setView(v); refreshWallet(); })
      .catch(e => {
        setMessage(e instanceof Error && e.message === 'insufficient_credits' ? 'Not enough credits.' : 'That did not go through. Check again before trying anything else.');
        if (!(e instanceof Error && e.message === 'insufficient_credits')) load().catch(() => undefined);
        else sent.current = false;
      })
      .finally(() => setBusy(false));
  };
  const decline = () => {
    setBusy(true); setMessage('');
    studio<ImageView>(token, path + '/decline', { method: 'POST' })
      .then(setView).catch(() => setMessage('That did not go through. Try again.'))
      .finally(() => setBusy(false));
  };

  return (
    <div className="st-approve st-image-card" data-testid="image-card">
      <strong>Image</strong>
      {!view && !message ? <p role="status">Loading…</p> : null}
      {view && status === 'awaiting_approval' ? (
        <>
          <p className="st-clamp">{view.prompt}</p>
          {view.resolution || view.quality ? <p>Size: {[view.resolution, view.quality].filter(Boolean).join(' · ')}</p> : null}
          {typeof view.estimate_credits === 'number' ? <p>Cost: about {credits(view.estimate_credits)}</p> : null}
          <small>Nothing is spent until you approve.</small>
          <div className="cc-actions">
            <button type="button" className="cc-btn-quiet" disabled={busy} onClick={decline}>Not yet</button>
            <button type="button" className="splash-button" disabled={busy} onClick={approve} data-testid="approve-image">Approve</button>
          </div>
        </>
      ) : null}
      {status === 'running' ? <p role="status">Making your image…</p> : null}
      {status === 'done' ? (
        <>
          {src ? <img src={src} alt={view?.prompt} data-testid="chat-image" style={{ maxWidth: '100%' }} /> : null}
          {!view?.has_file && view?.error ? <p role="status">{view.error}</p> : null}
          {typeof view?.credits_spent === 'number' ? <p className="st-approve-done">Used {credits(view.credits_spent)}.</p> : null}
        </>
      ) : null}
      {status === 'failed' || status === 'unconfirmed' ? <p role="status">{view?.error || (status === 'failed' ? 'The image could not be made.' : 'We could not confirm it yet.')}</p> : null}
      {status === 'declined' ? <p role="status">Not made.</p> : null}
      {message ? <p role="alert" className="splash-error">{message}</p> : null}
    </div>
  );
}
