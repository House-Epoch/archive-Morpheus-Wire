import { useCallback, useEffect, useState } from 'react';
import { StatusLight } from './StatusLight';

type Provider = { id: string; name: string; about: string; mcpUrl: string; connection: { scope: string | null; created_at: string; updated_at: string; refreshable: boolean } | null };
type Check = { tools?: string[]; server?: string | null; error?: string };
const MONO: Record<string, string> = { higgsfield: 'Hf', runway: 'Rw' };
const Dot = ({ color }: { color: string }) => <span className="cc-dot" style={{ background: color }} aria-hidden="true" />;
const REASONS: Record<string, string> = {
  invalid_state: 'That sign-in link expired or was already used. Start again.',
  provider_token_failed: 'The provider did not issue a token. Try again.',
  provider_grant_invalid: 'The provider rejected the sign-in. Try again.',
  providers_not_configured: 'Provider connections are not switched on yet.',
};

/**
 * Media providers Morpheus Wire signs in to for you (Higgsfield, Runway). Connect opens the provider's own sign-in page;
 * it returns here with ?tab=media&provider=…&status=…. Tokens stay sealed on the Morpheus Wire service.
 */
export function MediaProviders({ origin, token, notice }: { origin: string; token: string; notice: { provider: string | null; status: string | null; reason: string | null } }) {
  const [providers, setProviders] = useState<Provider[] | null>(null);
  const [configured, setConfigured] = useState(true);
  const [checks, setChecks] = useState<Record<string, Check>>({});
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  const call = useCallback(async (path: string, method: 'GET' | 'POST' = 'GET') => {
    const r = await fetch(origin + path, { method, cache: 'no-store', referrerPolicy: 'no-referrer', headers: { Authorization: 'Bearer ' + token } });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(REASONS[data.error] || data.error || 'Request failed.');
    return data;
  }, [origin, token]);

  const check = useCallback(async (id: string) => {
    setChecks(c => ({ ...c, [id]: {} }));
    try { const r = await call('/providers/' + id + '/check'); setChecks(c => ({ ...c, [id]: { tools: r.tools, server: r.server } })); }
    catch (e) { setChecks(c => ({ ...c, [id]: { error: e instanceof Error ? e.message : String(e) } })); }
  }, [call]);

  const load = useCallback(async () => {
    const data = await call('/providers/connections');
    setConfigured(Boolean(data.configured));
    setProviders(data.providers);
    return data.providers as Provider[];
  }, [call]);

  useEffect(() => {
    void load().then(list => {
      // Just back from a provider: confirm the new connection works by listing its tools.
      if (notice.status === 'connected' && notice.provider && list.some(p => p.id === notice.provider && p.connection)) void check(notice.provider);
    }).catch(e => setError(e instanceof Error ? e.message : String(e)));
  }, [load, check, notice.provider, notice.status]);

  const connect = (id: string) => {
    setBusy(id); setError('');
    void call('/providers/' + id + '/start', 'POST').then(r => {
      const url = new URL(r.url);
      if (url.protocol !== 'https:') throw Error('Invalid provider sign-in address.');
      window.location.assign(url.href);
    }).catch(e => { setError(e.message); setBusy(''); });
  };
  const disconnect = (id: string) => {
    setBusy(id); setError('');
    void call('/providers/' + id + '/disconnect', 'POST').then(() => { setChecks(c => ({ ...c, [id]: {} })); return load(); })
      .catch(e => setError(e.message)).finally(() => setBusy(''));
  };

  const returned = providers?.find(p => p.id === notice.provider);
  const named = returned?.name ?? notice.provider;
  return (
    <div className="cc-media">
      {/* "Connected" only once this account's list confirms it; the sign-in may belong to another account. */}
      {notice.status === 'connected' ? (!providers ? null : returned?.connection ? <p role="status" className="cc-notice is-on"><Dot color="#66e89d" />{named} is connected.</p>
        : <p role="alert" className="cc-notice is-wait"><Dot color="#f3bf74" />{named} was connected to a different Morpheus Wire account than the one signed in here. Set up again to connect it to this account.</p>)
        : notice.status === 'denied' ? <p role="status" className="cc-notice is-wait"><Dot color="#f3bf74" />{named} sign-in was cancelled. Nothing was connected.</p>
        : notice.status === 'error' ? <p role="alert" className="cc-notice is-bad"><Dot color="#ff9f9f" />{named} did not connect. {REASONS[notice.reason || ''] || notice.reason || ''}</p> : null}
      {error && <p role="alert" className="splash-error">{error}</p>}
      <div className="cc-row">
        <h3 id="cc-providers">Media providers</h3>
        <p className="cc-note">Sign in on the provider's own page. Agents then use it from your projects.</p>
      </div>
      {!configured && <p className="cc-note">Provider connections are not switched on for this service yet.</p>}
      {!providers && !error && <p role="status" className="splash-hint">Loading providers…</p>}
      <div className="cc-providers" aria-labelledby="cc-providers">
        {providers?.map(p => {
          const c = checks[p.id];
          return (
            <div key={p.id} className={'cc-host cc-provider' + (p.connection ? ' is-on' : '')} data-testid={'provider-' + p.id}>
              <div className="cc-card-top">
                <div className="cc-host-name"><span className="cc-mono" aria-hidden="true">{MONO[p.id] ?? p.name.slice(0, 2)}</span>{p.name}</div>
                <StatusLight on={Boolean(p.connection)} name={p.name} busy={Boolean(busy)} onRevoke={() => disconnect(p.id)} />
              </div>
              <div className="cc-tier"><small>{p.about}</small><small><code>{new URL(p.mcpUrl).host}</code></small></div>
              {p.connection ? (
                <>
                  <span className="cc-btn-connected" data-testid={'connected-' + p.id}>Connected</span>
                  {c?.tools ? <p className="cc-note">Signed in{c.server ? ' to ' + c.server : ''} · {c.tools.length} tool{c.tools.length === 1 ? '' : 's'}{c.tools.length ? ': ' + c.tools.slice(0, 4).join(', ') + (c.tools.length > 4 ? '…' : '') : ''}</p>
                    : c?.error ? <p className="cc-note cc-bad">{c.error}</p> : c ? <p role="status" className="cc-note">Checking…</p> : null}
                  <div className="cc-provider-actions">
                    <button type="button" className="splash-link" disabled={Boolean(busy)} onClick={() => void check(p.id)}>Check connection</button>
                  </div>
                </>
              ) : (
                <button type="button" className="splash-button cc-connect" disabled={!configured || Boolean(busy)} onClick={() => connect(p.id)} data-testid={'connect-' + p.id}>
                  {busy === p.id ? 'Opening ' + p.name + '…' : 'Set up'}
                </button>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
