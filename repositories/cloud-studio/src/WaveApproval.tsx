import { Fragment, useEffect, useState } from 'react';
import type { Services } from './CloudConnectors';

type Item = { key: string; label: string; stage: string; model: string; fallback: string | null; credits: number; fallback_credits: number | null; seconds?: number; price_source: string; video_prompt?: { text: string } };
type Wave = {
  id: string; project_id: string; project_name: string | null; wave: 'references' | 'cover' | 'frames' | 'output'; items: Item[];
  estimate_credits: number; ceiling_credits: number; reserved_credits: number; remaining_credits: number;
  state: 'pending_approval' | 'approved' | 'expired' | 'cancelled'; price_source: string; manifest_hash: string; version: number;
  expires_at: string | null; approved_at: string | null;
};

// The frames wave reads as storyboard frames: one picture per frame, never a composed sheet.
const TITLE: Record<Wave['wave'], string> = { references: 'Reference plates', cover: 'Cover', frames: 'Storyboard frames', output: 'Output media' };
const SOURCE: Record<string, string> = { provider_quote: 'quoted by the provider', price_table: 'from the price table', mixed: 'quoted by the provider where it could, else from the price table' };
const credits = (n: number | null | undefined) => (n == null ? '—' : (Math.round(Number(n) * 100) / 100).toLocaleString(undefined, { maximumFractionDigits: 2 }));
const when = (v: string | null) => (v ? new Date(v).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '—');

/**
 * Approve one generation wave: the itemized chunk of paid media an agent counted from the story graph and priced before
 * anything renders. Only this signed-in page can approve it; the agent's own token cannot.
 */
export function WaveApproval({ services, token, wave, service, canGrant }: { services: Services; token: string; wave: string | null; service: string | null; canGrant: boolean }) {
  const origin = [services.mcp, services.sdk].find(s => s && s.pluginOrigin === service)?.pluginOrigin ?? (service ? null : services.mcp.pluginOrigin);
  const [data, setData] = useState<Wave | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const call = async (path: string, body?: unknown) => {
    if (!origin) throw Error('This link names a service Morpheus Wire does not run.');
    const r = await fetch(origin + path, {
      method: body === undefined ? 'GET' : 'POST', cache: 'no-store', referrerPolicy: 'no-referrer',
      headers: { Authorization: 'Bearer ' + token, ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(r.status === 404 || d.error === 'not_found' ? 'That approval is not in your account.' : d.error === 'REVISION_CONFLICT'
      ? 'This estimate changed or was replaced. Ask your agent for the current one.' : d.error || 'Unable to load the approval.');
    return d;
  };

  useEffect(() => {
    if (!wave || !/^[0-9a-f-]{36}$/i.test(wave)) { setError('This link does not name an approval.'); return; }
    let alive = true;
    call('/operations/waves/' + wave).then(d => { if (alive) setData(d as Wave); }, e => { if (alive) setError(e instanceof Error ? e.message : String(e)); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wave, origin, token]);

  const approve = async () => {
    if (!data || busy) return;
    setBusy(true); setError('');
    try { setData({ ...data, ...(await call('/operations/waves/' + data.id + '/approve', { manifest_hash: data.manifest_hash, expected_version: data.version, approved_by_user: true })) }); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  };

  if (!data) return error ? <p role="alert" className="splash-error" data-testid="wave-error">{error}</p> : <p role="status" className="splash-hint">Loading the estimate…</p>;
  const pending = data.state === 'pending_approval';
  return (
    <div className="cloud-connectors cc-wave" data-testid="wave-approval">
      <header className="cc-head">
        <h2 className="cc-title">{TITLE[data.wave]}{data.project_name ? <> · {data.project_name}</> : null}</h2>
        <p className="cc-lede">{data.items.length} {data.items.length === 1 ? 'item' : 'items'}, about <b>{credits(data.estimate_credits)} credits</b>. Your agent may spend up to <b>{credits(data.ceiling_credits)}</b> for a fallback, a tune or a retake.</p>
      </header>
      <div className="cc-table-wrap"><table className="cc-table" data-testid="wave-items">
        <thead><tr><th scope="col">Item</th><th scope="col">Model</th><th scope="col" className="cc-num">Credits</th></tr></thead>
        <tbody>{data.items.map(i => (
          <Fragment key={i.key}>
            <tr><th scope="row">{i.label}</th><td>{i.model}{i.fallback ? <small> · fallback {i.fallback} ({credits(i.fallback_credits)})</small> : null}</td><td className="cc-num">{credits(i.credits)}</td></tr>
            {i.video_prompt?.text ? <tr><td colSpan={3}><details className="st-video-prompt" data-testid="wave-video-prompt"><summary>Video plan</summary><p>{i.video_prompt.text.slice(0, 2400)}</p></details></td></tr> : null}
          </Fragment>
        ))}</tbody>
        <tfoot><tr><th scope="row">Estimate</th><td /><td className="cc-num"><b>{credits(data.estimate_credits)}</b></td></tr>
          <tr><th scope="row">Most it can spend</th><td /><td className="cc-num">{credits(data.ceiling_credits)}</td></tr></tfoot>
      </table></div>
      <p className="cc-note">Prices are in Higgsfield credits, {SOURCE[data.price_source] ?? data.price_source}. Video renders at 480p unless you asked for more. Nothing has been generated yet.</p>
      {pending ? (
        <div className="cc-panel">
          <p className="splash-hint">Approving lets your agent render these items for 24 hours, up to {credits(data.ceiling_credits)} credits, without asking again for each one.</p>
          {!canGrant ? <p className="splash-hint">To approve, <a href="#/settings">accept the current beta terms</a> first.</p> : null}
          <div className="splash-actions">
            <button type="button" className="splash-button" disabled={busy || !canGrant} onClick={() => void approve()} data-testid="wave-approve">
              {busy ? 'Approving…' : `Approve ${data.items.length} ${data.items.length === 1 ? 'item' : 'items'}, up to ${credits(data.ceiling_credits)} credits`}</button>
          </div>
        </div>
      ) : (
        <p className="cc-notice" role="status" data-testid="wave-state">
          {data.state === 'approved' ? <>Approved. Your agent can render until {when(data.expires_at)}: {credits(data.reserved_credits)} of {credits(data.ceiling_credits)} credits reserved so far. Return to your chat.</>
            : data.state === 'expired' ? <>This approval ended on {when(data.expires_at)}. Ask your agent for a fresh estimate.</>
            : <>A newer estimate replaced this one. Ask your agent for the current one.</>}
        </p>
      )}
      {error ? <p role="alert" className="splash-error" data-testid="wave-error">{error}</p> : null}
    </div>
  );
}
