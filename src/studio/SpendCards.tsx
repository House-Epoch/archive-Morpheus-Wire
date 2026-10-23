import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { studio } from './api';
import { refreshWallet } from './Balances';
import { StateBadge } from './ChatMessage';
import { imageFailReason } from './chat-text';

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
type Badge = { tone: 'amber' | 'cyan' | 'mint' | 'red' | 'muted'; label: string };
const waveBadge = (view: WaveView | null, failed: boolean, declined: boolean): Badge | null => {
  if (declined) return { tone: 'muted', label: 'Not approved' };
  if (!view) return failed ? { tone: 'muted', label: 'Checking' } : null;
  if (view.state === 'approved' || view.state === 'done' || view.outcome === 'approved') return { tone: 'mint', label: 'Approved' };
  if (view.outcome === 'unconfirmed') return { tone: 'muted', label: 'Checking' };
  if (view.state === 'pending') return { tone: 'amber', label: 'Needs your approval' };
  if (view.state === 'running') return { tone: 'cyan', label: 'Running' };
  if (view.state === 'failed') return { tone: 'red', label: "Didn't finish" };
  return { tone: 'muted', label: 'Not approved' };
};
const imageBadge = (status: string | undefined): Badge | null => {
  if (status === 'awaiting_approval') return { tone: 'amber', label: 'Needs your approval' };
  if (status === 'running') return { tone: 'cyan', label: 'Making…' };
  if (status === 'declined') return { tone: 'muted', label: 'Not made' };
  if (status === 'unconfirmed') return { tone: 'muted', label: 'Checking' };
  return null;
};
/** One short, plain line describing an image: no tool prefix, no ids, trimmed with an ellipsis. */
const caption = (prompt: string | undefined, max = 90) => {
  const t = (prompt ?? '').replace(/^\s*generate_image\s*:\s*/i, '').replace(/\b(?:img|image|proj|project|wave|ws)[_-][A-Za-z0-9_-]{6,}\b/gi, '').replace(/\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{12,}\b/gi, '').replace(/\s+/g, ' ').trim();
  return t.length > max ? t.slice(0, max - 1).trimEnd() + '…' : t;
};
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
      <div className="st-card-head"><strong>{view?.title || 'Approve spending'}</strong>{(b => b ? <StateBadge tone={b.tone} label={b.label} /> : null)(waveBadge(view, failed, !!local))}</div>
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
export function ImageCard({ token, imageId, onRetry, onEdit, onStatus }: { token: string; imageId: string; onRetry?: () => void; onEdit?: (prompt: string) => void; onStatus?: (id: string, status: string) => void }) {
  const [view, setView] = useState<ImageView | null>(null);
  const [stopped, setStopped] = useState(false);
  const [more, setMore] = useState(false);
  const [clipped, setClipped] = useState(false);
  const capRef = useRef<HTMLParagraphElement>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [src, setSrc] = useState('');
  const sent = useRef(false);
  const was = useRef('');
  const path = '/images/' + encodeURIComponent(imageId);

  const load = useCallback(() => studio<ImageView>(token, path).then(setView), [token, path]);
  useEffect(() => { load().catch(() => setMessage('We could not load this image.')); }, [load]);

  const status = view?.status;
  // Cancel only stops waiting here: the Studio has no route to stop a picture already being made.
  const shown = status === 'running' && stopped ? 'stopped' : status;
  useEffect(() => { if (shown) onStatus?.(imageId, shown); }, [shown, imageId, onStatus]);
  useEffect(() => {
    if (status !== 'running' || stopped) return;
    const t = setInterval(() => { load().catch(() => undefined); }, 3000);
    return () => clearInterval(t);
  }, [status, stopped, load]);
  useEffect(() => {
    // A finished or failed picture settles its credits: refresh the wallet so the header balance matches this card.
    if (status && status !== 'running' && status !== was.current && (was.current === 'running' || status === 'done')) refreshWallet();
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

  // "More" only when the two-line caption actually hides words.
  useLayoutEffect(() => {
    const el = capRef.current;
    if (!el || more) return;
    const check = () => setClipped(el.scrollHeight > el.clientHeight + 1);
    check();
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(check) : null;
    ro?.observe(el);
    return () => ro?.disconnect();
  }, [src, more, view?.prompt]);

  const openFull = () => { if (src) window.open(src, '_blank', 'noopener'); };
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
      {status !== 'failed' ? (
        <div className="st-card-head"><strong>Your picture</strong>
          {shown === 'stopped' ? <StateBadge tone="muted" label="Stopped waiting" />
            : shown === 'running' ? null
            : (b => b ? <span className="st-card-badges"><StateBadge tone={b.tone} label={b.label} /></span> : null)(imageBadge(status))}</div>
      ) : null}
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
      {shown === 'running' ? (
        <>
          <p role="status" className="st-wait"><span className="st-spin" aria-hidden="true" />Usually under a minute.</p>
          <div className="st-image-actions"><button type="button" className="cc-btn-quiet" onClick={() => setStopped(true)} title="Stop waiting for this picture">Cancel</button></div>
        </>
      ) : null}
      {shown === 'stopped' ? (
        <>
          <p role="status">Stopped waiting. If the picture still finishes, it will show here next time you open this chat.</p>
          <div className="st-image-actions"><button type="button" className="cc-btn-quiet" onClick={() => { setStopped(false); load().catch(() => undefined); }}>Keep waiting</button></div>
        </>
      ) : null}
      {status === 'done' ? (
        <>
          {src ? <img src={src} alt={view?.prompt} data-testid="chat-image" style={{ maxWidth: '100%' }} onClick={openFull} /> : null}
          {src && caption(view?.prompt) ? (
            <div className={'st-image-caption' + (more ? ' is-open' : '')}>
              <p ref={capRef}>{caption(view?.prompt, 400)}</p>
              {clipped || more ? <button type="button" className="st-link" aria-expanded={more} onClick={() => setMore(!more)}>{more ? 'Less' : 'More'}</button> : null}
            </div>
          ) : null}
          {src ? (
            <div className="st-image-actions">
              <button type="button" className="cc-btn-quiet" onClick={openFull}>Open full size</button>
              <a className="cc-btn-quiet" href={src} download="morpheus-image.png">Download</a>
            </div>
          ) : null}
          {!view?.has_file && view?.error ? <p role="status">{view.error}</p> : null}
          {typeof view?.credits_spent === 'number' ? <p className="st-image-used">Used {credits(view.credits_spent)}</p> : null}
        </>
      ) : null}
      {status === 'failed' ? (
        <>
          {/* The chat line above already says it was not made: the card gives the reason and the next steps. */}
          <p role="status" className="st-image-reason">{imageFailReason(view?.error)}</p>
          {onRetry || onEdit ? (
            <div className="st-image-actions">
              {onRetry ? <button type="button" className="cc-btn-quiet" onClick={onRetry}>Try again</button> : null}
              {onEdit && view?.prompt ? <button type="button" className="cc-btn-quiet" onClick={() => onEdit(caption(view.prompt, 400))}>Change the description</button> : null}
            </div>
          ) : <p>Ask Morpheus to try again.</p>}
        </>
      ) : null}
      {status === 'unconfirmed' ? <p role="status">We could not confirm it yet.</p> : null}
      {status === 'declined' ? <p role="status">Not made.</p> : null}
      {message ? <p role="alert" className="splash-error">{message}</p> : null}
    </div>
  );
}
