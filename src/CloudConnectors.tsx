import './cloud-connectors.css';
import { useCallback, useEffect, useMemo, useState } from 'react';
import type { CloudService } from './config';
import { SetupDialog, Tile } from './ConnectorGrid';
import { hostOf, logoFor, setupFor, trustedSetup } from './hosts';
import { MediaProviders } from './MediaProviders';

type Host = { id: string; name: string; tier: number; surface: string; orchestrate: string; service: 'sdk' | 'mcp'; mcpUrl: string; setupUrl: string | null; instructions: string[] };
type Catalog = { mcpUrl: string; instruction: string; hosts: Host[]; tools: { reasoning: string[]; media_drive: string[]; macros: string[] }; providers: { id: string; name: string; configured: boolean }[] };
type Connection = { id: string; client_name: string; scopes: string[]; created_at: string; revoked_at: string | null; service: 'sdk' | 'mcp' };
export type Services = { mcp: CloudService; sdk: CloudService | null; storyAtom: CloudService | null };

const ORDER = ['chatgpt', 'claude', 'gemini', 'grok', 'kimi', 'grokbot'];
const SETUP_NAME: Record<string, string> = { chatgpt: 'ChatGPT plugins', claude: 'Claude, form filled in', gemini: 'Gemini apps', grok: 'Grok connectors', kimi: 'Kimi plugins' };

/** A grid of agents and media providers. Connect copies the link and opens that agent's steps in a pop-up. */
export function CloudConnectors({ services, token, initialTab, notice }: {
  services: Services; token: string; initialTab?: string | null; notice: { provider: string | null; status: string | null; reason: string | null };
}) {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [connections, setConnections] = useState<Connection[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [copied, setCopied] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const origins = useMemo(() => ({ mcp: services.mcp.pluginOrigin, sdk: services.sdk?.pluginOrigin ?? null }), [services]);
  // ChatGPT plugin directory listing, once published (CHATGPT_PLUGIN_URL on the homepage service).
  const listing = services.sdk?.installUrl ?? null;
  const chatGPTEndpoint = services.sdk?.mcpUrl ?? services.mcp.mcpUrl;
  const linkFor = (host: Host) => (host.id === 'chatgpt' ? chatGPTEndpoint : host.mcpUrl);

  useEffect(() => {
    const controller = new AbortController();
    fetch(origins.mcp + '/connection-catalog', { cache: 'no-store', credentials: 'omit', signal: controller.signal })
      .then(r => { if (!r.ok) throw Error('The connector catalog is unavailable.'); return r.json() as Promise<Catalog>; })
      .then(data => {
        if (!Array.isArray(data.hosts) || typeof data.mcpUrl !== 'string') throw Error('Invalid connector catalog.');
        const rank = (id: string) => { const i = ORDER.indexOf(id); return i < 0 ? ORDER.length : i; };
        setCatalog({ ...data, hosts: [...data.hosts].sort((a, b) => rank(a.id) - rank(b.id)) });
      }).catch(e => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Unable to read the connector catalog.'); });
    return () => controller.abort();
  }, [origins]);

  useEffect(() => { if (initialTab === 'media') document.getElementById('cc-media')?.scrollIntoView(); }, [initialTab]);

  const call = useCallback(async (origin: string, path: string, body?: unknown) => {
    const r = await fetch(origin + path, {
      method: body === undefined ? 'GET' : 'POST', cache: 'no-store', referrerPolicy: 'no-referrer',
      headers: { Authorization: 'Bearer ' + token, ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(data.error || 'Request failed.');
    return data;
  }, [token]);

  const refresh = useCallback(async () => {
    const list: Connection[] = [];
    for (const [service, origin] of Object.entries(origins) as ['sdk' | 'mcp', string | null][]) {
      if (!origin) continue;
      const data = await call(origin, '/oauth/connections');
      for (const c of data.connections as Omit<Connection, 'service'>[]) list.push({ ...c, service });
    }
    setConnections(list);
  }, [call, origins]);
  useEffect(() => { void refresh().catch(() => { setConnections([]); /* Status lookup failure must not block setup. */ }); }, [refresh]);

  const active = (connections || []).filter(c => !c.revoked_at);
  const connected = (id: string) => active.some(c => hostOf(c.client_name) === id);

  const copy = async (value: string, label: string) => {
    try { await navigator.clipboard.writeText(value); setCopied(label); }
    catch { setCopied(''); }
  };
  // Connect copies the link and opens the steps; the pop-up's button goes to the agent's own setup page.
  const start = (host: Host) => {
    setError('');
    if (!connected(host.id)) void copy(linkFor(host), host.id);
    setOpen(host.id);
  };
  // Revokes every active authorization this agent holds, on either service.
  const revokeHost = (id: string) => {
    if (busy) return;
    const targets = active.filter(c => hostOf(c.client_name) === id && origins[c.service]);
    setBusy(true); setError('');
    void Promise.all(targets.map(c => call(origins[c.service] as string, '/oauth/connections/revoke', { id: c.id })))
      .then(refresh).then(() => setOpen(null)).catch(e => setError(e.message)).finally(() => setBusy(false));
  };

  const chosen = catalog?.hosts.find(h => h.id === open) ?? null;
  const setup = chosen ? setupFor(chosen.id, linkFor(chosen), listing) : null;
  const setupUrl = setup ? trustedSetup(setup.url) : null;
  const universal = catalog?.mcpUrl ?? services.mcp.mcpUrl;

  return (
    <div className="cloud-connectors" data-testid="cloud-connectors">
      {error && <p role="alert" className="splash-error">{error}</p>}

      <section aria-labelledby="cc-agents">
        <h3 id="cc-agents" className="cc-group">Agents</h3>
        {!catalog && !error && <p role="status" className="splash-hint">Loading connector options…</p>}
        <div className="cc-grid">
          {catalog?.hosts.map(host => (
            <Tile key={host.id} name={host.name} logo={logoFor(host.id)} on={connected(host.id)} onOpen={() => start(host)} testId={'host-' + host.id} />
          ))}
          {services.storyAtom ? (
            <Tile name="Story Atom" logo={null} on={false} onOpen={() => { void copy(services.storyAtom!.mcpUrl, 'story-atom'); setOpen('story-atom'); }} testId="host-story-atom" />
          ) : null}
        </div>
      </section>

      <MediaProviders origin={origins.mcp} token={token} notice={notice} />

      <section aria-labelledby="cc-any" className="cc-any">
        <h3 id="cc-any" className="cc-group">Any other agent</h3>
        <div className="cc-copy">
          <input id="cc-url" aria-label="Morpheus Wire MCP link" value={universal} readOnly onFocus={e => e.currentTarget.select()} spellCheck={false} />
          <button type="button" className="splash-button" onClick={() => void copy(universal, 'universal')} data-testid="cloud-copy-url">{copied === 'universal' ? 'Copied' : 'Copy link'}</button>
        </div>
        <p className="cc-note">{catalog?.instruction ?? "Copy this link and add it to your agent's Custom MCP option."}</p>
      </section>

      {chosen && setup ? (
        <SetupDialog title={connected(chosen.id) ? chosen.name : 'Connect ' + chosen.name} logo={logoFor(chosen.id)} onClose={() => setOpen(null)}
          status={connected(chosen.id) ? <span className="cc-status is-on"><i aria-hidden="true" />Connected</span>
            : copied === chosen.id ? <span className="cc-status is-on"><i aria-hidden="true" />Link copied</span> : null}>
          {connected(chosen.id) ? (
            <>
              <p className="cc-note">{chosen.name} can use Morpheus Wire. Disconnect to remove its access.</p>
              <button type="button" className="cc-btn-quiet is-bad" disabled={busy} onClick={() => revokeHost(chosen.id)} data-testid={'revoke-' + chosen.id}>Disconnect</button>
            </>
          ) : (
            <>
              <ol className="cc-steps">{setup.steps.map((step, i) => <li key={i}>{step}</li>)}</ol>
              {setupUrl ? (
                <a className="splash-button cc-go" href={setupUrl} target="_blank" rel="noopener noreferrer" data-testid={'open-setup-' + chosen.id}>
                  Open {SETUP_NAME[chosen.id] ?? chosen.name}
                  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8" /></svg>
                </a>
              ) : null}
              <div className="cc-copy">
                <input aria-label={'Morpheus Wire link for ' + chosen.name} value={linkFor(chosen)} readOnly onFocus={e => e.currentTarget.select()} spellCheck={false} />
                <button type="button" className="cc-btn-quiet" onClick={() => void copy(linkFor(chosen), chosen.id)}>{copied === chosen.id ? 'Copied' : 'Copy link'}</button>
              </div>
            </>
          )}
        </SetupDialog>
      ) : null}

      {open === 'story-atom' && services.storyAtom ? (
        <SetupDialog title="Connect Story Atom" logo={null} onClose={() => setOpen(null)}
          status={copied === 'story-atom' ? <span className="cc-status is-on"><i aria-hidden="true" />Link copied</span> : null}>
          <ol className="cc-steps">
            <li>In your agent, add a custom MCP connector named Story Atom.</li>
            <li>Paste the link. It's already copied.</li>
            <li>Sign in to Morpheus Wire once and approve.</li>
          </ol>
          <div className="cc-copy">
            <input aria-label="Story Atom MCP link" value={services.storyAtom.mcpUrl} readOnly onFocus={e => e.currentTarget.select()} spellCheck={false} />
            <button type="button" className="cc-btn-quiet" onClick={() => void copy(services.storyAtom!.mcpUrl, 'story-atom')}>{copied === 'story-atom' ? 'Copied' : 'Copy link'}</button>
          </div>
        </SetupDialog>
      ) : null}
    </div>
  );
}
