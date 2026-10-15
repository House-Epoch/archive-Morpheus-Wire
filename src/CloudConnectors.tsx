import './cloud-connectors.css';
import { useCallback, useEffect, useMemo, useState } from 'react';
import type { CloudService } from './config';
import { MONOGRAM, SURFACE, hostOf, trustedSetup } from './hosts';
import { MediaProviders } from './MediaProviders';

type Host = { id: string; name: string; tier: number; surface: string; orchestrate: string; service: 'sdk' | 'mcp'; mcpUrl: string; setupUrl: string | null; instructions: string[] };
type Catalog = { mcpUrl: string; instruction: string; hosts: Host[]; tools: { reasoning: string[]; media_drive: string[]; macros: string[] }; providers: { id: string; name: string; configured: boolean }[] };
type Connection = { id: string; client_name: string; scopes: string[]; created_at: string; revoked_at: string | null; service: 'sdk' | 'mcp' };
export type Services = { mcp: CloudService; sdk: CloudService | null };

const ORDER = ['chatgpt', 'claude', 'gemini', 'grok', 'kimi', 'grokbot'];
const Dot = ({ color }: { color: string }) => <span className="cc-dot" style={{ background: color }} aria-hidden="true" />;

/** Two tabs: Reasoning (one-click install per agent, the universal link, live status) and Media (provider sign-in). */
export function CloudConnectors({ services, token, initialTab, notice }: {
  services: Services; token: string; initialTab?: string | null; notice: { provider: string | null; status: string | null; reason: string | null };
}) {
  const [tab, setTab] = useState<'reasoning' | 'media'>(initialTab === 'media' ? 'media' : 'reasoning');
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [sdkReady, setSdkReady] = useState<boolean | null>(null);
  const [connections, setConnections] = useState<Connection[] | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [copied, setCopied] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const origins = useMemo(() => ({ mcp: services.mcp.pluginOrigin, sdk: services.sdk?.pluginOrigin ?? null }), [services]);

  useEffect(() => {
    const controller = new AbortController();
    const get = (origin: string) => fetch(origin + '/connection-catalog', { cache: 'no-store', credentials: 'omit', signal: controller.signal })
      .then(r => { if (!r.ok) throw Error('The connector catalog is unavailable.'); return r.json() as Promise<Catalog>; });
    get(origins.mcp).then(data => {
      if (!Array.isArray(data.hosts) || typeof data.mcpUrl !== 'string') throw Error('Invalid connector catalog.');
      const rank = (id: string) => { const i = ORDER.indexOf(id); return i < 0 ? ORDER.length : i; };
      setCatalog({ ...data, hosts: [...data.hosts].sort((a, b) => rank(a.id) - rank(b.id)) });
    }).catch(e => { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Unable to read the connector catalog.'); });
    if (origins.sdk) get(origins.sdk).then(() => setSdkReady(true), () => { if (!controller.signal.aborted) setSdkReady(false); });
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
  const connect = (host: Host) => {
    void copy(host.mcpUrl, host.id);
    setPending(host.id);
    const setup = trustedSetup(host.setupUrl);
    if (setup) window.open(setup, '_blank', 'noopener,noreferrer');
  };
  const revoke = (c: Connection) => {
    const origin = origins[c.service];
    if (!origin || busy) return;
    setBusy(true); setError('');
    void call(origin, '/oauth/connections/revoke', { id: c.id }).then(refresh).catch(e => setError(e.message)).finally(() => setBusy(false));
  };

  const chosen = catalog?.hosts.find(h => h.id === pending);
  const status = (host: Host) => connected(host.id) ? { text: 'Connected', cls: 'is-on' }
    : pending === host.id ? { text: 'Waiting for sign-in', cls: 'is-wait' } : { text: 'Not connected', cls: '' };

  const media = catalog?.tools.media_drive ?? [];
  const pick = (next: 'reasoning' | 'media') => { setTab(next); document.getElementById('cc-tab-' + next)?.focus(); };
  return (
    <div className="cloud-connectors" data-testid="cloud-connectors">
      <p className="splash-hint cc-intro">Bring your reasoning host and your media providers. Keep your projects, graph and media in Morpheus Wire.</p>
      <div className="cc-tabs" role="tablist" aria-label="Connector type"
        onKeyDown={e => { if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { e.preventDefault(); pick(tab === 'reasoning' ? 'media' : 'reasoning'); } }}>
        {(['reasoning', 'media'] as const).map(id => (
          <button key={id} type="button" role="tab" id={'cc-tab-' + id} aria-controls={'cc-panel-' + id} aria-selected={tab === id} tabIndex={tab === id ? 0 : -1}
            onClick={() => setTab(id)} data-testid={'tab-' + id}>
            {id === 'reasoning' ? 'Reasoning' : 'Media'}<small>{id === 'reasoning' ? 'ChatGPT, Claude, Gemini, Grok, Kimi, Grokbot' : 'Higgsfield, Runway'}</small>
          </button>
        ))}
      </div>
      {error && <p role="alert" className="splash-error">{error}</p>}

      <div role="tabpanel" id="cc-panel-reasoning" aria-labelledby="cc-tab-reasoning" hidden={tab !== 'reasoning'} className="cc-tabpanel">
      <section aria-labelledby="cc-install">
        <div className="cc-row">
          <h3 id="cc-install">One-click install</h3>
          <p className="cc-note">Copies your agent's link and opens its connector settings. You only sign in once.</p>
        </div>
        {!catalog && !error && <p role="status" className="splash-hint">Loading connector options…</p>}
        <div className="cc-hosts">
          {catalog?.hosts.map(host => {
            const s = SURFACE[host.surface] ?? SURFACE.chat_exposed;
            const isOn = connected(host.id), isPending = !isOn && pending === host.id;
            return (
              <div key={host.id} className={'cc-host' + (isOn ? ' is-on' : isPending ? ' is-wait' : '')} data-testid={'host-' + host.id}>
                <div className="cc-host-name"><span className="cc-mono" aria-hidden="true">{MONOGRAM[host.id] ?? host.name.slice(0, 2)}</span>{host.name}</div>
                <div className="cc-tier">
                  <span style={{ color: s.color }}><Dot color={s.color} />{s.label}</span>
                  <small>{s.note}</small>
                </div>
                {isOn ? <p className="cc-state is-on"><Dot color="#66e89d" />Connected</p>
                  : isPending ? <p role="status" className="cc-state is-wait"><Dot color="#f3bf74" />{copied === host.id ? 'Link copied · ' : ''}Finish in {host.name}</p>
                  : <button type="button" className="splash-button cc-connect" onClick={() => connect(host)} data-testid={'connect-' + host.id}>Connect</button>}
              </div>
            );
          })}
        </div>
        {chosen && !connected(chosen.id) && (
          <ol className="cc-steps" aria-label={'Steps for ' + chosen.name}>
            {chosen.instructions.map((step, i) => <li key={i}>{step}</li>)}
            <li className="cc-steps-link">Link: <code>{chosen.mcpUrl}</code> <button type="button" className="splash-link" onClick={() => void copy(chosen.mcpUrl, chosen.id)}>{copied === chosen.id ? 'Copied' : 'Copy again'}</button></li>
          </ol>
        )}
      </section>

      <section className="cc-panel" aria-labelledby="cc-any">
        <h3 id="cc-any">Any other agent</h3>
        <label className="cc-label" htmlFor="cc-url">One link for every agent</label>
        <div className="cc-copy">
          <input id="cc-url" value={catalog?.mcpUrl ?? services.mcp.mcpUrl} readOnly onFocus={e => e.currentTarget.select()} spellCheck={false} />
          <button type="button" className="splash-button" onClick={() => void copy(catalog?.mcpUrl ?? services.mcp.mcpUrl, 'universal')} data-testid="cloud-copy-url">{copied === 'universal' ? 'Copied' : 'Copy link'}</button>
        </div>
        <p className="cc-note">{catalog?.instruction ?? "Copy this link and add it to your agent's Custom MCP option."}</p>
      </section>

      <section aria-labelledby="cc-status">
        <div className="cc-row">
          <h3 id="cc-status">Connection status</h3>
          <p className="cc-note">Live from your account. <button type="button" className="splash-link" disabled={busy} onClick={() => void refresh().catch(e => setError(e.message))}>Refresh</button></p>
        </div>
        <ul className="cc-agents" aria-label="Agents and their permission buckets">
          {catalog?.hosts.map(host => {
            const st = status(host);
            const scopes = active.filter(c => hostOf(c.client_name) === host.id).flatMap(c => c.scopes);
            const write = scopes.length ? scopes.includes('projects:write') : true;
            const buckets: [string, string][] = [['surface', host.surface], ['orchestrate', host.orchestrate],
              ['media_drive', host.surface === 'inline_app' ? 'stream_and_sync' : 'reference_only'], ['reasoning', write ? 'read_write' : 'read_only']];
            return (
              <li key={host.id} className="cc-agent">
                <span className="cc-agent-name"><span className="cc-mono" aria-hidden="true">{MONOGRAM[host.id] ?? host.name.slice(0, 2)}</span>
                  <span><b>{host.name}</b><small className={host.service === 'sdk' ? 'cc-sdk' : ''}>morpheus-cloud-{host.service}</small></span></span>
                <span className="cc-buckets">{buckets.map(([k, v]) => <code key={k} title={k}>{v}</code>)}</span>
                <span className={'cc-status ' + st.cls}><Dot color={st.cls === 'is-on' ? '#66e89d' : st.cls === 'is-wait' ? '#f3bf74' : '#4b5577'} />{st.text}</span>
              </li>
            );
          })}
        </ul>
        <div className="cc-services">
          <div className="cc-service">
            <h4><code className="is-reasoning">reasoning</code> graph state, extraction, logic</h4>
            {(catalog?.tools.reasoning ?? []).filter(t => ['open_workspace', 'graph_node', 'get_project_context', 'verify_workspace', 'generate_story_bible'].includes(t)).map(t => (
              <p key={t} className="cc-tool"><code>{t}</code><span className="cc-status is-on"><Dot color="#66e89d" />Ready</span></p>
            ))}
          </div>
        </div>
      </section>

      {active.length ? (
        <section className="cc-panel" aria-labelledby="cc-grants">
          <h3 id="cc-grants">Your authorized agents</h3>
          {active.map(c => (
            <div key={c.service + c.id} className="cc-grant">
              <span>{c.client_name} <small>· morpheus-cloud-{c.service} · {new Date(c.created_at).toLocaleDateString()}</small></span>
              <button type="button" className="splash-link" disabled={busy} onClick={() => revoke(c)}>Revoke</button>
            </div>
          ))}
        </section>
      ) : null}
      </div>

      <div role="tabpanel" id="cc-panel-media" aria-labelledby="cc-tab-media" hidden={tab !== 'media'} className="cc-tabpanel">
        <MediaProviders origin={origins.mcp} token={token} notice={notice} />
        <div className="cc-services">
          <div className="cc-service">
            <h4><code className="is-media">media_drive</code> assets, uploads, rendering</h4>
            <p className="cc-tool"><code>{media.filter(t => ['list_media', 'link_node_media', 'list_media_providers'].includes(t)).join(' · ') || 'list_media · link_node_media'}</code><span className="cc-status is-on"><Dot color="#66e89d" />Ready</span></p>
            <p className="cc-tool"><code>inline uploads (morpheus-cloud-sdk)</code>{sdkReady === false ? <span className="cc-status is-wait"><Dot color="#f3bf74" />Unreachable</span> : <span className="cc-status is-on"><Dot color="#66e89d" />{sdkReady ? 'Ready' : 'Checking'}</span>}</p>
          </div>
        </div>
      </div>
    </div>
  );
}
