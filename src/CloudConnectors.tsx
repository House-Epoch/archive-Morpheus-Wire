import './cloud-connectors.css';
import { useCallback, useEffect, useMemo, useState } from 'react';
import type { CloudService } from './config';
import { MONOGRAM, SURFACE, hostOf, setupFor, trustedSetup } from './hosts';
import { MediaProviders } from './MediaProviders';
import { StatusLight } from './StatusLight';

type Host = { id: string; name: string; tier: number; surface: string; orchestrate: string; service: 'sdk' | 'mcp'; mcpUrl: string; setupUrl: string | null; instructions: string[] };
type Catalog = { mcpUrl: string; instruction: string; hosts: Host[]; tools: { reasoning: string[]; media_drive: string[]; macros: string[] }; providers: { id: string; name: string; configured: boolean }[] };
type Connection = { id: string; client_name: string; scopes: string[]; created_at: string; revoked_at: string | null; service: 'sdk' | 'mcp' };
export type Services = { mcp: CloudService; sdk: CloudService | null; storyAtom: CloudService | null };

const ORDER = ['chatgpt', 'claude', 'gemini', 'grok', 'kimi', 'grokbot'];
const Dot = ({ color }: { color: string }) => <span className="cc-dot" style={{ background: color }} aria-hidden="true" />;

/** Two tabs: Reasoning (one-click install per agent, the universal link, live status) and Media (provider sign-in). */
export function CloudConnectors({ services, token, initialTab, notice }: {
  services: Services; token: string; initialTab?: string | null; notice: { provider: string | null; status: string | null; reason: string | null };
}) {
  const [tab, setTab] = useState<'reasoning' | 'media'>(initialTab === 'media' ? 'media' : 'reasoning');
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [connections, setConnections] = useState<Connection[] | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [copied, setCopied] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const origins = useMemo(() => ({ mcp: services.mcp.pluginOrigin, sdk: services.sdk?.pluginOrigin ?? null }), [services]);
  // ChatGPT plugin directory listing, once published (CHATGPT_PLUGIN_URL on the homepage service).
  const listing = services.sdk?.installUrl ?? null;
  const published = Boolean(listing);
  const chatGPTEndpoint = services.sdk?.mcpUrl ?? services.mcp.mcpUrl;
  const chatGPTSetup = useMemo(() => ({
    name: 'Morpheus Wire',
    description: 'Morpheus Wire cloud story graph, production and media workspace',
    url: chatGPTEndpoint,
    icon: new URL('/brand/morpheus-app-128.png', window.location.origin).href,
  }), [chatGPTEndpoint]);
  const copyChatGPTSetup = () => void copy(JSON.stringify(chatGPTSetup, null, 2), 'chatgpt-json');


  useEffect(() => {
    const controller = new AbortController();
    const get = (origin: string) => fetch(origin + '/connection-catalog', { cache: 'no-store', credentials: 'omit', signal: controller.signal })
      .then(r => { if (!r.ok) throw Error('The connector catalog is unavailable.'); return r.json() as Promise<Catalog>; });
    get(origins.mcp).then(data => {
      if (!Array.isArray(data.hosts) || typeof data.mcpUrl !== 'string') throw Error('Invalid connector catalog.');
      const rank = (id: string) => { const i = ORDER.indexOf(id); return i < 0 ? ORDER.length : i; };
      setCatalog({ ...data, hosts: [...data.hosts].sort((a, b) => rank(a.id) - rank(b.id)) });
    }).catch(e => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Unable to read the connector catalog.'); });
    return () => controller.abort();
  }, [origins]);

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
  useEffect(() => { void refresh().catch(e => setError(e instanceof Error ? e.message : String(e))); }, [refresh]);

  const active = (connections || []).filter(c => !c.revoked_at);
  const connected = (id: string) => active.some(c => hostOf(c.client_name) === id);

  const copy = async (value: string, label: string) => {
    try { await navigator.clipboard.writeText(value); setCopied(label); }
    catch { setError('Copy is unavailable here. Select the link and copy it.'); }
  };
  // Claude: its connector form opens already filled in. Others: the link is copied and their connector page opens.
  const connect = (host: Host) => {
    const setup = setupFor(host.id, host.id === 'chatgpt' ? chatGPTEndpoint : host.mcpUrl, listing);
    if (!setup.prefilled) void copy(host.id === 'chatgpt' ? chatGPTEndpoint : host.mcpUrl, host.id);
    setPending(host.id);
    const url = trustedSetup(setup.url);
    if (url && (host.id !== 'chatgpt' || published)) window.open(url, '_blank', 'noopener,noreferrer');
  };
  // Revokes every active authorization this agent holds, on either service.
  const revokeHost = (id: string) => {
    if (busy) return;
    const targets = active.filter(c => hostOf(c.client_name) === id && origins[c.service]);
    setBusy(true); setError('');
    void Promise.all(targets.map(c => call(origins[c.service] as string, '/oauth/connections/revoke', { id: c.id })))
      .then(refresh).catch(e => setError(e.message)).finally(() => setBusy(false));
  };

  const chosen = catalog?.hosts.find(h => h.id === pending);

  const pick = (next: 'reasoning' | 'media') => { setTab(next); document.getElementById('cc-tab-' + next)?.focus(); };
  return (
    <div className="cloud-connectors" data-testid="cloud-connectors">
      <div className="cc-tabs" role="tablist" aria-label="Connector type"
        onKeyDown={e => { if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); pick(tab === 'reasoning' ? 'media' : 'reasoning'); } }}>
        {(['reasoning', 'media'] as const).map(id => (
          <button key={id} type="button" role="tab" id={'cc-tab-' + id} aria-controls={'cc-panel-' + id} aria-selected={tab === id} tabIndex={tab === id ? 0 : -1}
            onClick={() => setTab(id)} data-testid={'tab-' + id}>
            {id === 'reasoning' ? 'Reasoning' : 'Media'}<small>{id === 'reasoning' ? 'ChatGPT, Claude, Gemini, Grok, Kimi, Grokbot and other agents' : 'Higgsfield, Runway'}</small>
          </button>
        ))}
      </div>
      {error && <p role="alert" className="splash-error">{error}</p>}

      <div role="tabpanel" id="cc-panel-reasoning" aria-labelledby="cc-tab-reasoning" hidden={tab !== 'reasoning'} className="cc-tabpanel">
      <section aria-labelledby="cc-install">
        <div className="cc-row">
          <h3 id="cc-install">Connect an agent</h3>
          <p className="cc-note">Choose Set up. A published ChatGPT listing opens directly when available; otherwise Morpheus shows the connection fields to copy.</p>
        </div>
        {!catalog && !error && <p role="status" className="splash-hint">Loading connector options…</p>}
        <div className="cc-hosts">
          {catalog?.hosts.map(host => {
            const s = SURFACE[host.surface] ?? SURFACE.chat_exposed;
            const isOn = connected(host.id);
            return (
              <div key={host.id} className={'cc-host' + (isOn ? ' is-on' : '')} data-testid={'host-' + host.id}>
                <div className="cc-card-top">
                  <div className="cc-host-name"><span className="cc-mono" aria-hidden="true">{MONOGRAM[host.id] ?? host.name.slice(0, 2)}</span>{host.name}</div>
                  <StatusLight on={isOn} name={host.name} busy={busy} onRevoke={() => revokeHost(host.id)} />
                </div>
                <div className="cc-tier">
                  <span style={{ color: s.color }}><Dot color={s.color} />{s.label}</span>
                  <small>{s.note}</small>
                </div>
                {isOn ? <span className="cc-btn-connected" data-testid={'connected-' + host.id}>Connected</span>
                  : <button type="button" className="splash-button cc-connect" onClick={() => connect(host)} data-testid={'connect-' + host.id}>Set up</button>}
              </div>
            );
          })}
        </div>
        {chosen && !connected(chosen.id) && (
          <ol className="cc-steps" aria-label={'Steps for ' + chosen.name}>
            {setupFor(chosen.id, chosen.id === 'chatgpt' ? chatGPTEndpoint : chosen.mcpUrl, listing).steps.map((step, i) => <li key={i}>{step}</li>)}
            <li className="cc-steps-link">Link: <code>{chosen.id === 'chatgpt' ? chatGPTEndpoint : chosen.mcpUrl}</code> <button type="button" className="splash-link" onClick={() => void copy(chosen.id === 'chatgpt' ? chatGPTEndpoint : chosen.mcpUrl, chosen.id)}>{copied === chosen.id ? 'Copied' : 'Copy link'}</button></li>
          </ol>
        )}
      </section>

      {pending === 'chatgpt' && !published && !connected('chatgpt') && (
        <section className="cc-panel" aria-label="ChatGPT custom app setup form" data-testid="chatgpt-fallback-form">
          <h3>Install Morpheus Wire in ChatGPT</h3>
          <p className="cc-note">This is your prepared setup on Morpheus Wire. ChatGPT does not provide a supported prefill link, so copy these values into its custom app form.</p>
          <div className="cc-copy"><input aria-label="ChatGPT app name" value={chatGPTSetup.name} readOnly onFocus={e => e.currentTarget.select()} />
            <button type="button" className="splash-button" onClick={() => void copy(chatGPTSetup.name,'app-name')}>{copied === 'app-name' ? 'Copied' : 'Copy name'}</button></div>
          <div className="cc-copy"><input aria-label="ChatGPT MCP URL" value={chatGPTEndpoint} readOnly onFocus={e => e.currentTarget.select()} />
            <button type="button" className="splash-button" onClick={() => void copy(chatGPTEndpoint,'app-url')}>{copied === 'app-url' ? 'Copied' : 'Copy URL'}</button></div>
          <div className="cc-row"><img src="/brand/morpheus-app-64.png" width="48" height="48" alt="Morpheus Wire app icon" />
            <a className="splash-link" href="/brand/morpheus-app-128.png" download="morpheus-wire-icon-128.png">Download icon</a></div>
          <a className="splash-button cc-connect" href="https://chatgpt.com/plugins" target="_blank" rel="noopener noreferrer">Open ChatGPT setup</a>
        </section>
      )}
      <section className="cc-panel" aria-label="Story Atom ChatGPT setup">
        <h3>Story Atom for ChatGPT</h3>
        {services.storyAtom ? (<>
          <p className="cc-note">Add Story Atom as a separate custom MCP connector. Sign-in will only work after the shared OAuth gateway is verified.</p>
          <div className="cc-copy"><input aria-label="Story Atom MCP URL" value={services.storyAtom.mcpUrl} readOnly onFocus={e => e.currentTarget.select()} />
          <button type="button" className="splash-button" onClick={() => void copy(services.storyAtom!.mcpUrl, 'story-atom')}>{copied === 'story-atom' ? 'Copied' : 'Copy URL'}</button></div>
        </>) : <p className="cc-note">Story Atom connector is not configured yet.</p>}
      </section>
      <section className="cc-panel" aria-label="ChatGPT Morpheus Wire setup" data-testid="chatgpt-setup">
        <div className="cc-row">
          <img src="/brand/morpheus-app-64.png" width="48" height="48" alt="Morpheus Wire icon" />
          <div><h3>Morpheus Wire for ChatGPT</h3><p className="cc-note">Name, connection address and official icon in one setup record.</p></div>
        </div>
        <div className="cc-copy">
          <input aria-label="Morpheus Wire app name" value={chatGPTSetup.name} readOnly />
          <button type="button" className="splash-button" onClick={copyChatGPTSetup} data-testid="copy-chatgpt-json">{copied === 'chatgpt-json' ? 'Copied JSON' : 'Copy setup JSON'}</button>
        </div>
        <p className="cc-note">The JSON is a reference for manual app setup, not an automatically importable ChatGPT form. ChatGPT controls which connected and published apps appear in the @ and + lists.</p>
        <a className="splash-link" href="/brand/morpheus-app-128.png" download="morpheus-wire-icon-128.png">Download compact ChatGPT icon (128 × 128)</a>
      </section>
      <section className="cc-panel" aria-label="Morpheus Wire MCP link">
        <div className="cc-copy">
          <input id="cc-url" aria-label="Morpheus Wire MCP link" value={catalog?.mcpUrl ?? services.mcp.mcpUrl} readOnly onFocus={e => e.currentTarget.select()} spellCheck={false} />
          <button type="button" className="splash-button" onClick={() => void copy(catalog?.mcpUrl ?? services.mcp.mcpUrl, 'universal')} data-testid="cloud-copy-url">{copied === 'universal' ? 'Copied' : 'Copy link'}</button>
        </div>
        <p className="cc-note">{catalog?.instruction ?? "Copy this link and add it to your agent's Custom MCP option."}</p>
      </section>

      </div>

      <div role="tabpanel" id="cc-panel-media" aria-labelledby="cc-tab-media" hidden={tab !== 'media'} className="cc-tabpanel">
        <MediaProviders origin={origins.mcp} token={token} notice={notice} />
      </div>
    </div>
  );
}
