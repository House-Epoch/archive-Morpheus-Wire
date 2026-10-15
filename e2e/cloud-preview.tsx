// LAYOUT FIXTURE: the Connectors, consent and workspace views with mocked cloud responses; no real account.
//   npx vite --port 5174, then open /e2e/cloud-preview.html?view=connectors|consent|workspace
import { createRoot } from 'react-dom/client';
import '../src/styles.css';
import { CloudConnectors } from '../src/CloudConnectors';
import { Consent } from '../src/Consent';
import { SiteMenu } from '../src/SiteMenu';
import { Workspace } from '../src/Workspace';

const sdk = 'https://sdk.test', mcp = 'https://mcp.test';
const host = (id: string, name: string, tier: number, surface: string, orchestrate: string, service: 'sdk' | 'mcp', setupUrl: string | null) =>
  ({ id, name, tier, surface, orchestrate, service, mcpUrl: (service === 'sdk' ? sdk : mcp) + '/mcp?client=' + id, setupUrl, instructions: ['Paste the link into the agent\'s connector settings.', 'Choose OAuth if asked.', 'Sign in to Morpheus Wire once and approve.'] });
const catalog = {
  mcpUrl: mcp + '/mcp', instruction: "Copy this link and add it to your agent's Custom MCP option.",
  hosts: [host('chatgpt', 'ChatGPT', 1, 'inline_app', 'autonomous_loop', 'sdk', 'https://chatgpt.com/'), host('claude', 'Claude', 1, 'inline_app', 'autonomous_loop', 'sdk', 'https://claude.ai/customize/connectors?modal=add-custom-connector'),
    host('gemini', 'Gemini', 2, 'chat_exposed', 'autonomous_loop', 'mcp', 'https://geminicli.com/docs/tools/mcp-server/'), host('grokbot', 'Grokbot', 3, 'compact_receipt', 'server_batched', 'mcp', null),
    host('grok', 'Grok', 2, 'chat_exposed', 'server_batched', 'mcp', null), host('kimi', 'Kimi', 2, 'chat_exposed', 'server_batched', 'mcp', null)],
  tools: { reasoning: ['open_workspace', 'graph_node', 'get_project_context', 'verify_workspace', 'generate_story_bible'], media_drive: ['list_media', 'link_node_media'], macros: [] },
  providers: [{ id: 'higgsfield', name: 'Higgsfield', configured: false }, { id: 'runway', name: 'Runway', configured: false }],
};
const img = (a: string, b: string) => 'data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="240" height="160"><defs><linearGradient id="g" x2="0" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="240" height="160" fill="url(#g)"/><circle cx="120" cy="64" r="26" fill="rgba(244,246,250,.45)"/></svg>`);
const json = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } }));
window.fetch = ((input: RequestInfo | URL) => {
  const url = String(input);
  if (url.endsWith('/connection-catalog')) return json(catalog);
  if (url.endsWith('/oauth/connections')) return json({ connections: url.startsWith(sdk) ? [{ id: 'c1', client_name: 'ChatGPT', scopes: ['projects:read', 'projects:write', 'media:read', 'media:write'], created_at: '2026-10-15T10:00:00Z', revoked_at: null }] : [] });
  if (url.endsWith('/providers/connections')) return json({ configured: true, providers: [
    { id: 'higgsfield', name: 'Higgsfield', about: 'Image and video generation', mcpUrl: 'https://mcp.higgsfield.ai/mcp', connection: null },
    { id: 'runway', name: 'Runway', about: 'Video generation and editing', mcpUrl: 'https://mcp.runwayml.com/mcp', connection: { scope: 'api:read_write', created_at: '2026-10-15T10:00:00Z', updated_at: '2026-10-15T10:00:00Z', refreshable: true } },
  ] });
  // Layout fixture only: the live site opens the provider's own sign-in page here.
  if (/\/providers\/[a-z]+\/(start|disconnect)$/.test(url)) return Promise.resolve(new Response(JSON.stringify({ error: 'Preview only: on app.morpheuswire.io this opens the provider sign-in.' }), { status: 400, headers: { 'content-type': 'application/json' } }));
  if (url.endsWith('/oauth/connections/revoke')) return json({ ok: true });
  if (url.endsWith('/providers/runway/check')) return json({ provider: 'runway', server: 'Runway', tools: ['generate_video', 'generate_image', 'upscale_video', 'list_assets', 'get_task'] });
  if (url.includes('/oauth/requests/')) return json({ client_name: 'gemini-cli', scopes: ['projects:read', 'projects:write'], redirect_host: 'localhost:7777', prior_approval: false });
  if (url.includes('/portal/workspace/')) return json({
    project: { id: '11111111-1111-4111-8111-111111111111', name: 'Night Market', revision: 9, updated_at: '2026-10-15T10:00:00Z' },
    documents: [{ path: 'graph/project_graph.json', revision: 4, mime_type: 'application/json', bytes: 2048 }, { path: 'story/bible.json', revision: 1, mime_type: 'application/json', bytes: 900 }],
    nodes: [{ cid: 'cast_ren', type: 'cast', fields: { name: 'Ren', media_id: 'm1' } }, { cid: 'cast_sable', type: 'cast', fields: { name: 'Sable' } }, { cid: 'loc_market', type: 'loc', fields: { name: 'Night market', media_id: 'm2' } }, { cid: 'scene_open', type: 'scene', fields: { title: 'Opening' } }],
    edges: [{ from_cid: 'cast_ren', to_cid: 'scene_open' }], media: [{ asset_id: 'm1', mime_type: 'image/png', status: 'ready' }, { asset_id: 'm2', mime_type: 'image/png', status: 'ready' }],
    previews: { m1: img('#4a3790', '#1a1236'), m2: img('#1d5a73', '#0b2029') },
  });
  return Promise.reject(new Error('unmocked ' + url));
}) as typeof fetch;

const services = { mcp: { pluginOrigin: mcp, mcpUrl: mcp + '/mcp', installUrl: null }, sdk: { pluginOrigin: sdk, mcpUrl: sdk + '/mcp', installUrl: null } };
const view = new URLSearchParams(window.location.search).get('view') || 'connectors';
createRoot(document.getElementById('root')!).render(<>
  <main className={'splash is-compact ' + (view === 'consent' ? '' : 'is-xwide')}>
    <h1 className="splash-name"><span>MORPHEUS</span><em>WIRE</em></h1>
    {view === 'workspace' ? <p className="splash-line">Your project</p> : null}
    <div className="splash-body">
      {view === 'consent' ? <Consent services={services} token="fixture-only" request={'r'.repeat(43)} service={mcp} canGrant />
        : view === 'workspace' ? <Workspace services={services} token="fixture-only" project="11111111-1111-4111-8111-111111111111" service={mcp} />
        : <CloudConnectors services={services} token="fixture-only" initialTab={new URLSearchParams(window.location.search).get('tab')}
          notice={{ provider: new URLSearchParams(window.location.search).get('provider'), status: new URLSearchParams(window.location.search).get('status'), reason: null }} />}
    </div>
  </main>
  <SiteMenu page={view === 'workspace' ? 'workspace' : 'connectors'} stat={128} onGo={() => undefined} onSignOut={() => undefined}
    items={[{ key: 'settings', label: 'Settings', testId: 'nav-settings' }, { key: '', label: 'Download', testId: 'nav-download' }, { key: 'connectors', label: 'Connectors', testId: 'nav-cloud-connectors' }, { key: 'branding', label: 'Brand files', testId: 'nav-branding' }]} />
</>);
