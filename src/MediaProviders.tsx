import { useCallback, useEffect, useState } from 'react';
import { SetupDialog, Tile } from './ConnectorGrid';
import { logoFor } from './hosts';

type Provider = { id: string; name: string; about: string; mcpUrl: string; connection: { scope: string | null; created_at: string; updated_at: string; refreshable: boolean } | null };
type Check = { tools?: string[]; server?: string | null; error?: string };
// Always on the page; the service's list adds connection state (and any provider it adds later).
const KNOWN: Provider[] = [
  { id: 'higgsfield', name: 'Higgsfield', about: 'Image and video generation', mcpUrl: '', connection: null },
  { id: 'runway', name: 'Runway', about: 'Video generation and editing', mcpUrl: '', connection: null },
];
export const REASONS: Record<string, string> = {
  invalid_state: 'That sign-in link expired or was already used. Start again.',
  provider_token_failed: 'The provider did not issue a token. Try again.',
  provider_grant_invalid: 'The provider rejected the sign-in. Try again.',
  providers_not_configured: 'Provider connections are not switched on yet.',
};

/**
 * Media providers Morpheus Wire signs in to for you (Higgsfield, Runway). Connect opens the provider's steps; its button
 * opens the provider's own sign-in page, which returns here with ?tab=media&provider=…&status=…. Tokens stay sealed on
 * the Morpheus Wire service.
 */
export function MediaProviders({ origin, token, notice }: { origin: string; token: string; notice: { provider: string | null; status: string | null; reason: string | null } }) {
  const [providers, setProviders] = useState<Provider[] | null>(null);
  const [configured, setConfigured] = useState(true);
  const [checks, setChecks] = useState<Record<string, Check>>({});
  const [open, setOpen] = useState<string | null>(null);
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
    void call('/providers/' + id + '/disconnect', 'POST').then(() => { setChecks(c => ({ ...c, [id]: {} })); setOpen(null); return load(); })
      .catch(e => setError(e.message)).finally(() => setBusy(''));
  };

  const returned = providers?.find(p => p.id === notice.provider);
  const named = returned?.name ?? notice.provider;
  const shown = [...KNOWN.map(k => providers?.find(p => p.id === k.id) ?? k), ...(providers ?? []).filter(p => !KNOWN.some(k => k.id === p.id))];
  const chosen = shown.find(p => p.id === open) ?? null;
  const c = chosen ? checks[chosen.id] : undefined;
  return (
    <section className="cc-media" id="cc-media" aria-labelledby="cc-providers">
      {/* "Connected" only once this account's list confirms it; the sign-in may belong to another account. */}
      {notice.status === 'connected' ? (!providers ? null : returned?.connection ? <p role="status" className="cc-notice is-on"><i aria-hidden="true" />{named} is connected.</p>
        : <p role="alert" className="cc-notice is-wait"><i aria-hidden="true" />{named} was connected to a different Morpheus Wire account than the one signed in here. Connect again to link it to this account.</p>)
        : notice.status === 'denied' ? <p role="status" className="cc-notice is-wait"><i aria-hidden="true" />{named} sign-in was cancelled. Nothing was connected.</p>
        : notice.status === 'error' ? <p role="alert" className="cc-notice is-bad"><i aria-hidden="true" />{named} did not connect. {REASONS[notice.reason || ''] || notice.reason || ''}</p> : null}
      <h3 id="cc-providers" className="cc-group">Media</h3>
      {!configured && <p className="cc-note">Provider connections are not switched on for this service yet.</p>}
      <div className="cc-grid">
        {shown.map(p => (
          <Tile key={p.id} name={p.name} logo={logoFor(p.id)} on={Boolean(p.connection)}  onOpen={() => { setError(''); setOpen(p.id); }} testId={'provider-' + p.id} />
        ))}
      </div>
      {error && !chosen && <p role="alert" className="splash-error">{error}</p>}

      {chosen ? (
        <SetupDialog title={chosen.connection ? chosen.name : 'Connect ' + chosen.name} logo={logoFor(chosen.id)} onClose={() => setOpen(null)}
          status={chosen.connection ? <span className="cc-status is-on"><i aria-hidden="true" />Connected</span> : null}>
          {chosen.connection ? (
            <>
              <p className="cc-note">{chosen.about}</p>
              {c?.tools ? <p className="cc-note">Signed in{c.server ? ' to ' + c.server : ''} · {c.tools.length} tool{c.tools.length === 1 ? '' : 's'}{c.tools.length ? ': ' + c.tools.slice(0, 4).join(', ') + (c.tools.length > 4 ? '…' : '') : ''}</p>
                : c?.error ? <p className="cc-note cc-bad">{c.error}</p> : c ? <p role="status" className="cc-note">Checking…</p> : null}
              <div className="cc-actions">
                <button type="button" className="cc-btn-quiet" disabled={Boolean(busy)} onClick={() => void check(chosen.id)}>Check connection</button>
                <button type="button" className="cc-btn-quiet is-bad" disabled={Boolean(busy)} onClick={() => disconnect(chosen.id)} data-testid={'disconnect-' + chosen.id}>Disconnect</button>
              </div>
            </>
          ) : (
            <>
              <p className="cc-note">{chosen.about}</p>
              <ol className="cc-steps">
                <li>{chosen.name} opens its own sign-in page.</li>
                <li>Approve Morpheus Wire, then you come straight back here.</li>
              </ol>
              <button type="button" className="splash-button cc-go" disabled={!configured || Boolean(busy)} onClick={() => connect(chosen.id)} data-testid={'start-' + chosen.id}>
                {busy === chosen.id ? 'Opening ' + chosen.name + '…' : 'Sign in to ' + chosen.name}
              </button>
            </>
          )}
          {error ? <p role="alert" className="splash-error">{error}</p> : null}
        </SetupDialog>
      ) : null}
    </section>
  );
}
