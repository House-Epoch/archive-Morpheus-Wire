import { executionApprovalRoutes } from './execution/approval.js';
import express from 'express';
import { createHash, randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, GetPromptRequestSchema, ListPromptsRequestSchema, ListResourcesRequestSchema, ListToolsRequestSchema, ReadResourceRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import { SCOPES, loadConfig } from './config.js';
import { DOMAIN_CODES, database, hash, repository } from './db.js';
import { listedHosts } from './hosts.js';
import { oauthRoutes } from './oauth.js';
import { PROVIDERS, providerById, providerClient, sealer } from './providers.js';
import { fetchProviderOutput } from './execution/provider-output.js';
import { clientMemory, negotiate } from './router.js';
import { render, renderError } from './surfaces.js';
import { APP_ONLY, TOOLS, UI_URI, descriptor, toolByName, toolsFor } from './tools/index.js';
import { workspace } from './workspace.js';
import { ORCHESTRATION_PROMPTS } from './orchestration-skills.js';

const PUBLIC_ERRORS = new Set(['agent_runner_unavailable', 'unauthorized', 'invalid_request', 'invalid_scope', 'invalid_target', 'invalid_offset', 'invalid_idempotency_key', 'invalid_onboarding',
  'invalid_path', 'invalid_graph', 'invalid_cid', 'invalid_filename', 'not_found', 'idempotency_conflict', 'project_revision_conflict', 'document_revision_conflict',
  'selection_revision_conflict', 'dangling_edge', 'duplicate_cid', 'node_type_required', 'storage_object_mismatch', 'media_not_ready', 'onboarding_immutable_v02',
  'cid_key_mismatch', 'graph_too_large', 'unknown_action', 'invalid_state', 'providers_not_configured', 'provider_not_connected', 'provider_reconnect_required',
  'provider_unauthorized', 'provider_unavailable', 'provider_discovery_failed', 'provider_registration_failed', 'provider_token_failed', 'provider_grant_invalid', 'provider_rpc_error',
  'invalid_scope', 'unknown_tool', 'provider_dispatch_disabled', 'provider_contract_changed', 'provider_arguments_invalid', 'provider_tool_not_found',
  'provider_prompt_field_invalid', 'video_resolution_above_default', 'provider_schema_invalid', 'provider_catalog_too_large', 'provider_catalog_invalid',
  'provider_io_unsupported', 'provider_import_failed', 'provider_inputs_unbound', 'provider_medias_conflict', 'provider_medias_field_invalid',
  'provider_receipt_unrecognized', 'provider_poll_failed', 'output_origin_not_allowed', 'output_address_unsafe', 'output_download_failed', 'output_too_large',
  'output_type_unrecognized', 'output_mime_mismatch']);

export function safeError(error) {
  if (error?.name === 'ZodError') return 'invalid_request: ' + error.issues.slice(0, 3).map(i => (i.path.join('.') || 'input') + ' ' + i.message).join('; ');
  const m = String(error?.message || '');
  return PUBLIC_ERRORS.has(m) || DOMAIN_CODES[m] ? m : 'Operation failed; retry or reconnect.';
}

// The bare workspace address and every content-hashed build address.
const WORKSPACE_URI = /^ui:\/\/morpheus-wire\/workspace(-[0-9a-f]{12})?\.html$/;

const MARK = readFileSync(new URL('../brand/morpheus-mark.svg', import.meta.url), 'utf8');

function instructions(profile) {
  const base = 'Morpheus Wire keeps story projects, the Story Atom vault, media and documents. You are the co-director; the service stores, checks and delivers context. ' +
    'AGENTS.md owns orchestration policy; read it through get_agent_policy before delegated work. Each SKILL.md owns its own execution contract. Each stage has a skill with its exact procedure, tool calls, models and sizes; load it with get_skill (name) before acting in that stage, and read every page. ' +
    'morpheus_story_atom graphs a new project or new story information as the six-level vault; keep the graph visible as the working surface and get one approval on the complete story before media generation. ' +
    'Then morpheus_moodboard, morpheus_reference_plates, morpheus_director_boards, morpheus_video and morpheus_audio_and_assembly, in that order; every paid step follows morpheus_provider_execution. ' +
    'morpheus_workflow_orchestrator covers starting, resuming and cross-stage recovery. Video renders at 480p unless the person asks for more. The skills own the operation instructions; this message only routes the conversation. ' +
    'Follow the MCP tool contracts and current server state. Media plans are not generated assets, and provider connection does not authorize spending. To pick a project back up, call get_project_state first: it says which production stage ' +
    'may run next and what is missing. Nodes are identified by cid and scope (null for shared nodes such as characters, places and points). Pass the version you last read ' +
    'as expected_version; on REVISION_CONFLICT re-read and confirm with the person before retrying. When the inspector sends a selection (morpheus.selection/v1), ' +
    'treat it as the target of "this" or "here" and pass its cid, scope and version straight to the node tools. ' +
    'A conversation works on one project: once a project is opened or picked, keep using its project_id for the rest of the conversation and ' +
    'open the library again only when the person asks to switch. When someone brings a new idea, ask whether to start a new project for it or ' +
    'continue an existing one before saving anything. An older project stays on the v1.5 graph: it still needs a synopsis, a cast note and a chr event.';
  const entry = '\n\nAt the start of a new Morpheus project conversation, open the real project selector using open_workspace without project_id; let the creator choose existing/new, then open its native Graph workspace. Begin with morpheus_workflow_orchestrator and morpheus_output_routing. Respect the requested medium/aspect; a comic is a page workflow, not video. During graphing activate morpheus_story_atom and show the native graph. Before references activate morpheus_moodboard where needed, then morpheus_reference_plates with morpheus_base_reference_plates or morpheus_state_reference_plates; approved references require morpheus_reference_identity_tagging and verification before board/video inputs. After each image run morpheus_visual_review_and_refinement. Boards use morpheus_director_boards; video uses morpheus_video with board-aligned timecoded on-screen dialogue generated natively; separate narration/music use morpheus_audio_and_assembly. Every paid request uses morpheus_provider_execution. Missing capabilities must be reported, never simulated.';
  const guided = base + entry;
  if (profile.orchestrate === 'server_batched') return guided + '\n\nPrefer the run_* tools: each runs a whole multi-step job on the server in one call and returns a receipt.';
  return guided + '\n\nAfter any change, call verify_workspace and fix what it reports before saying the work is done.' +
    (profile.surface === 'chat_exposed' ? ' When a result starts with <mcp_display_directive>, show its tables, diagram and links to the person as written.' : '');
}

// service: { role, name, version, defaultOrigin, ui: html string or null, redirectPolicy }
// discover: optional provider discovery override (tests point it at a local fake provider).
// fetchOutput: optional provider-output fetcher override (tests serve fixture bytes; production uses the vetted HTTPS fetcher).
export function createApp({ env = process.env, service, repo, discover, fetchOutput } = {}) {
  const config = loadConfig(env, service);
  repo ??= repository(database(env));
  const sealed = sealer(env.PROVIDER_TOKEN_KEY);
  config.providersReady = sealed.ready;
  const providers = providerClient({ config, store: repo.provider, sealed, ...(discover ? { discover } : {}) });
  const memory = clientMemory();
  const icon = config.role === 'sdk'
    ? { src: config.issuer + '/brand/morpheus-mark.svg', mimeType: 'image/svg+xml', sizes: ['any'] }
    : { src: config.issuer + '/brand/morpheus-app-128.png', mimeType: 'image/png', sizes: ['128x128'] };
  // Hosts cache the UI by its address (ChatGPT treats it as a cache key), so each build gets its own; the bare address still reads.
  const uiUri = config.ui ? UI_URI.replace(/\.html$/, '-' + createHash('sha256').update(config.ui).digest('hex').slice(0, 12) + '.html') : UI_URI;
  const app = express();
  app.disable('x-powered-by');

  const counters = new Map();
  const limited = (key, max) => {
    const now = Date.now();
    for (const [k, v] of counters) if (v.until < now) counters.delete(k);
    if (counters.size >= 10000 && !counters.has(key)) return true;
    const c = counters.get(key) || { n: 0, until: now + 60000 };
    c.n++;
    counters.set(key, c);
    return c.n > max;
  };
  app.use((req, res, next) => {
    const id = randomUUID();
    res.locals.id = id;
    res.set({ 'X-Request-Id': id, 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff' });
    const start = Date.now();
    res.on('finish', () => {
      if (config.test) return;
      // For /mcp: the JSON-RPC methods and the client's protocol version, so a host's rejected call is identifiable.
      const rpc = req.path === '/mcp' ? { rpc: [req.body].flat().map(m => m?.method || (m?.result ? 'response' : '?')).join(',').slice(0, 120), pv: (req.get('mcp-protocol-version') || '').slice(0, 20) } : {};
      console.log(JSON.stringify({ event: 'request', id, method: req.method, route: req.route?.path || 'unmatched', status: res.statusCode, ms: Date.now() - start, ...rpc }));
    });
    // No proxy-header trust: the ingress must keep req.ip meaningful.
    const oauth = req.path.startsWith('/oauth') || ['/authorize', '/token', '/register', '/revoke'].includes(req.path);
    if ((oauth || req.path === '/mcp' || req.path.startsWith('/operations')) && limited(req.ip + ':' + (oauth ? 'oauth' : 'tools'), oauth ? 40 : 120)) return res.status(429).set('Retry-After', '60').json({ error: 'rate_limited' });
    next();
  });
  app.use(express.json({ limit: '2mb' }));
  app.use(express.urlencoded({ extended: false, limit: '16kb' }));

  oauthRoutes(app, repo, config);
  executionApprovalRoutes(app, repo, config);
  const challengeHeader = error => `Bearer resource_metadata="${config.issuer}/.well-known/oauth-protected-resource", scope="${SCOPES.join(' ')}", error="${error}", error_description="Connect or reconnect Morpheus Wire."`;

  app.get(['/health', '/healthz'], (_q, s) => s.json({ status: 'ok', service: config.name, role: config.role, version: config.version }));
  app.get('/readyz', async (_q, s) => { const ready = await repo.ready().catch(() => false); s.status(ready ? 200 : 503).json({ status: ready ? 'ready' : 'unavailable' }); });
  app.get('/', (_q, s) => s.type('text').send(config.name + ': Morpheus Wire MCP endpoint at ' + config.resource));
  // The Morpheus mark: server and entrypoint icon in host navigation.
  app.get('/brand/morpheus-mark.svg', (_q, s) => s.set('Cache-Control', 'public, max-age=86400').type('image/svg+xml').send(MARK));
  for (const size of [64,128,256]) app.get('/brand/morpheus-app-' + size + '.png', (_q, res) => res.set('Cache-Control','public, max-age=86400').type('image/png').send(readFileSync(new URL('../brand/morpheus-app-' + size + '.png', import.meta.url))));
  app.get('/connection-catalog', (_q, s) => s.set('Access-Control-Allow-Origin', '*').json(catalog(config)));
  app.get('/.well-known/openai-apps-challenge', (_q, s) => config.openaiChallenge ? s.type('text/plain').send(config.openaiChallenge) : s.status(404).type('text').send('Not found'));

  // Read-only project view for the homepage's deep links, authorized by the person's own homepage session.
  app.use('/portal', (req, res, next) => {
    if (!config.browserOrigins.has(req.get('origin'))) return res.status(403).json({ error: 'invalid_origin' });
    res.set({ 'Access-Control-Allow-Origin': req.get('origin'), Vary: 'Origin', 'Access-Control-Allow-Headers': 'Authorization', 'Access-Control-Allow-Methods': 'GET, OPTIONS' });
    if (req.method === 'OPTIONS') return res.sendStatus(204);
    next();
  });
  app.get('/portal/workspace/:project', async (req, res) => {
    const m = /^Bearer ([A-Za-z0-9._~-]{1,8192})$/.exec(req.get('authorization') || '');
    if (!m) return res.status(401).json({ error: 'unauthorized' });
    if (!/^[0-9a-f-]{36}$/i.test(req.params.project)) return res.status(400).json({ error: 'invalid_request' });
    const owner = await repo.identity(m[1]);
    res.json(await repo.portal(owner, req.params.project));
  });

  // Media provider connections (Higgsfield, Runway): Morpheus Wire is the OAuth client and keeps tokens sealed.
  // The homepage starts, checks and removes connections with the person's session; the provider redirects to /callback.
  app.use('/providers', (req, res, next) => {
    if (/^\/[a-z]+\/callback$/.test(req.path)) return next();
    if (!config.browserOrigins.has(req.get('origin'))) return res.status(403).json({ error: 'invalid_origin' });
    res.set({ 'Access-Control-Allow-Origin': req.get('origin'), Vary: 'Origin', 'Access-Control-Allow-Headers': 'Authorization, Content-Type', 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS' });
    if (req.method === 'OPTIONS') return res.sendStatus(204);
    next();
  });
  const person = req => {
    const m = /^Bearer ([A-Za-z0-9._~-]{1,8192})$/.exec(req.get('authorization') || '');
    if (!m) throw Object.assign(Error('unauthorized'), { status: 401 });
    return repo.identity(m[1]);
  };
  const provider = req => providerById(req.params.provider) || (() => { throw Object.assign(Error('not_found'), { status: 404 }); })();
  app.get('/providers/connections', async (req, res) => {
    const { connections } = await providers.list(await person(req));
    res.json({ configured: sealed.ready, providers: PROVIDERS.map(p => ({ id: p.id, name: p.name, about: p.about, mcpUrl: p.mcpUrl, connection: connections.find(c => c.provider === p.id) || null })) });
  });
  // The Origin header was checked against browserOrigins above.
  app.post('/providers/:provider/start', async (req, res) => res.json(await providers.start(provider(req), await person(req), req.get('origin'))));
  app.get('/providers/:provider/check', async (req, res) => res.json(await providers.check(provider(req), await person(req))));
  app.post('/providers/:provider/disconnect', async (req, res) => res.json(await providers.disconnect(provider(req), await person(req))));
  app.get('/providers/:provider/callback', async (req, res) => {
    const p = provider(req);
    // Back to the homepage address the sign-in started on: each address keeps its own sign-in.
    let home = config.homepage || config.issuer;
    const back = (status, reason) => res.redirect(302, home + '/#/connectors?tab=media&provider=' + p.id + '&status=' + status + (reason ? '&reason=' + encodeURIComponent(reason) : ''));
    const failed = error => { if (!config.test) console.log(JSON.stringify({ event: 'provider_callback_failed', provider: p.id, code: error.message, detail: error.detail })); back('error', safeError(error)); };
    const denied = req.query.error ? (req.query.error === 'access_denied' ? 'denied' : 'error') : null;
    const code = String(req.query.code || ''), state = String(req.query.state || '');
    let auth = null;
    if (/^[A-Za-z0-9_-]{43}$/.test(state)) {
      try { auth = await providers.take(p, state); } catch (error) { if (!denied) return failed(error); }
      if (auth && config.browserOrigins.has(auth.return_origin)) home = auth.return_origin;
    }
    if (denied) return back(denied, String(req.query.error).slice(0, 60));
    if (!auth || !code) return back('error', 'invalid_request');
    try { await providers.exchange(p, auth, code); back('connected'); } catch (error) { failed(error); }
  });

  function mcpServer({ profile, identity, token, requestId }) {
    const server = new Server({ name: config.name, version: config.version, title: 'Morpheus Wire', icons: [icon] },
      { capabilities: { tools: {}, prompts: {}, ...(config.ui ? { resources: {} } : {}) }, instructions: instructions(profile) });
    const outputs = fetchOutput || ((provider, url, o) => fetchProviderOutput(url, { ...o, hosts: config.outputHosts[provider] || [] }));
    const ctx = { repo, token, resource: config.resource, ws: workspace(repo, token, config.resource), config, profile, identity, providers, outputs };
    server.setRequestHandler(ListPromptsRequestSchema, async () => ({ prompts: ORCHESTRATION_PROMPTS.map(prompt => ({ name: prompt.name, description: prompt.description, arguments: [] })) }));
    server.setRequestHandler(GetPromptRequestSchema, async request => {
      const prompt = ORCHESTRATION_PROMPTS.find(item => item.name === request.params.name);
      if (!prompt) throw Object.assign(Error('Unknown prompt'), { code: -32002 });
      return { description: prompt.description, messages: [{ role: 'user', content: { type: 'text', text: prompt.text } }] };
    });
    server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools: toolsFor(profile).map(t => descriptor(t, profile, { icon, uiUri })) }));
    server.setRequestHandler(CallToolRequestSchema, async request => {
      const tool = toolByName(request.params.name);
      // App-only tools (uploads, selections, previews) are refused, not only hidden, outside the inline workspace.
      if (!tool || (APP_ONLY.has(tool.name) && profile.surface !== 'inline_app')) return renderError({ message: 'unknown_tool', profile });
      const missing = tool.scopes.filter(s => !identity.scopes.includes(s));
      if (missing.length) return renderError({ tool, profile, message: 'This connection lacks ' + missing.join(', ') + '. Reconnect to grant it.', challenge: challengeHeader('insufficient_scope') });
      try {
        const input = tool.input.parse(request.params.arguments || {});
        const result = await tool.run(ctx, input);
        if (!config.test) console.log(JSON.stringify({ event: 'tool', request_id: requestId, tool: tool.name, host: profile.host, surface: profile.surface, outcome: 'ok' }));
        return render({ tool, result, profile, config });
      } catch (error) {
        if (!config.test) console.log(JSON.stringify({ event: 'tool_failed', request_id: requestId, tool: tool.name, host: profile.host, category: error.category || 'internal', code: error.code }));
        if (error.status === 401 || error.code === '28000') return renderError({ tool, profile, message: 'Authorization expired or was revoked.', challenge: challengeHeader('invalid_token') });
        return renderError({ tool, profile, message: safeError(error), error });
      }
    });
    if (config.ui) {
      const csp = [config.issuer, ...(config.supabaseOrigin ? [config.supabaseOrigin] : [])];
      const resourceMeta = {
        ui: { csp: { connectDomains: csp, resourceDomains: csp }, prefersBorder: true },
        'openai/widgetDescription': 'The Morpheus Wire workspace: story graph with node images, world, media and documents.',
        'openai/widgetPrefersBorder': true,
        'openai/widgetCSP': { connect_domains: csp, resource_domains: csp },
        // Inline in the chat by default; the side tab and sidebar entrypoints open it as the full inspector.
        'openai/ui': { availableDisplayModes: ['inline', 'fullscreen'], preferredDisplayMode: 'inline' },
      };
      const listed = () => (profile.surface === 'inline_app' ? [{ uri: uiUri, name: 'Morpheus Wire workspace', mimeType: profile.ui_mime, _meta: resourceMeta }] : []);
      server.setRequestHandler(ListResourcesRequestSchema, async () => ({ resources: listed() }));
      server.setRequestHandler(ReadResourceRequestSchema, async request => {
        // Any earlier build's address still opens: hosts that dropped their cache get the current build instead of not-found.
        if (request.params.uri !== uiUri && !WORKSPACE_URI.test(request.params.uri)) throw Object.assign(Error('Resource not found'), { code: -32002 });
        return { contents: [{ uri: request.params.uri, mimeType: profile.ui_mime || 'text/html;profile=mcp-app', text: config.ui, _meta: resourceMeta }] };
      });
    }
    return server;
  }

  app.all('/mcp', async (req, res) => {
    const header = req.get('authorization');
    const token = /^Bearer ([A-Za-z0-9_-]{43})$/.exec(header || '')?.[1];
    if (!token) return res.status(401).set('WWW-Authenticate', challengeHeader(header ? 'invalid_token' : 'invalid_request')).json({ error: 'authorization_required' });
    let identity;
    try { identity = await repo.context(token, config.resource); }
    catch (error) {
      if (error.status === 401) return res.status(401).set('WWW-Authenticate', challengeHeader('invalid_token')).json({ error: 'invalid_token' });
      return res.status(503).json({ error: 'unavailable' });
    }
    if (limited('user:' + hash(token), 90)) return res.status(429).set('Retry-After', '60').json({ error: 'rate_limited' });

    // The v1 transport only speaks legacy MCP. A modern client probes server/discover first;
    // explicitly offer a tested legacy revision so it can negotiate fallback without
    // mistaking a generic 400 for a broken connection. Never claim 2026-era support.
    if (req.body?.method === 'server/discover') {
      const requested = req.get('mcp-protocol-version') || req.body?.params?._meta?.['io.modelcontextprotocol/protocolVersion'] || '2026-07-28';
      return res.status(400).json({ jsonrpc: '2.0', id: req.body.id ?? null,
        error: { code: -32022, message: 'Unsupported protocol version', data: { requested, supported: ['2025-06-18'] } } });
    }

    const messages = [req.body].flat();
    const init = messages.find(m => m?.method === 'initialize')?.params;
    const key = identity.owner + ':' + identity.client_id;
    if (init) memory.remember(key, { clientInfo: init.clientInfo, capabilities: init.capabilities });
    const known = init || memory.recall(key) || {};
    const profile = negotiate({
      hint: req.query.client, clientInfo: known.clientInfo, capabilities: known.capabilities, oauthClientName: identity.client_name,
      userAgent: req.get('user-agent'), scopes: identity.scopes, service: config,
    });
    res.set('X-Morpheus-Surface', profile.surface);

    const server = mcpServer({ profile, identity, token, requestId: res.locals.id });
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
    let closed = false;
    const close = () => { if (closed) return; closed = true; void transport.close().catch(() => {}); void server.close().catch(() => {}); };
    res.on('close', close);
    try {
      await server.connect(transport);
      await transport.handleRequest(req, res, req.body);
    } catch {
      if (!res.headersSent) res.status(500).json({ jsonrpc: '2.0', error: { code: -32603, message: 'Internal server error' }, id: req.body?.id ?? null });
      close();
    }
  });

  app.use((error, _q, res, _next) => {
    const status = error.name === 'ZodError' ? 400 : error.status || 500;
    if (!res.headersSent) res.status(status).json({ error: status === 500 ? 'server_error' : safeError(error) });
  });
  return app;
}

const SETUP = {
  chatgpt: ['Open Plugins in ChatGPT, select +, then Add custom MCP server.', 'Paste the link, choose OAuth and create the plugin.', 'Sign in to Morpheus Wire once and approve.'],
  claude: ['Open the custom connector form in Claude.', 'Name it Morpheus Wire and paste the link.', 'Choose OAuth with automatic client registration, then sign in once and approve.'],
  gemini: ['Add the link as a remote HTTP MCP server (httpUrl) in Gemini CLI settings.', 'Run /mcp auth morpheus in Gemini CLI.', 'Sign in to Morpheus Wire once and approve.'],
};
const GENERIC_SETUP = ['Paste the link into your agent\'s custom MCP or connector option.', 'Choose OAuth if asked.', 'Sign in to Morpheus Wire once and approve.'];

export function catalog(config) {
  const base = service => (config.peers[service] || config.issuer) + '/mcp';
  return {
    mcpUrl: base('mcp'),
    instruction: 'Copy this link and add it to your agent\'s Custom MCP option.',
    services: Object.fromEntries(Object.entries(config.peers).filter(([, o]) => o).map(([role, o]) => [role, { origin: o, mcpUrl: o + '/mcp', name: 'morpheus-cloud-' + role }])),
    hosts: listedHosts().map(h => ({
      id: h.id, name: h.name, tier: h.tier, surface: h.tier === 1 ? 'inline_app' : h.tier === 3 ? 'compact_receipt' : 'chat_exposed', orchestrate: h.orchestrate,
      service: h.service, mcpUrl: base(h.service) + '?client=' + h.id, setupUrl: h.setupUrl, instructions: SETUP[h.id] || GENERIC_SETUP,
    })),
    buckets: {
      surface: ['inline_app', 'chat_exposed', 'compact_receipt'], orchestrate: ['autonomous_loop', 'server_batched'],
      media_drive: ['stream_and_sync', 'reference_only'], reasoning: ['read_write', 'read_only'],
    },
    tools: {
      reasoning: TOOLS.filter(t => t.bucket === 'reasoning' && !t.macro).map(t => t.name),
      media_drive: TOOLS.filter(t => t.bucket === 'media_drive' && !t.macro).map(t => t.name),
      macros: TOOLS.filter(t => t.macro).map(t => t.name),
    },
    providers: PROVIDERS.map(p => ({ id: p.id, name: p.name, about: p.about, category: 'media_drive', configured: Boolean(config.providersReady) })),
  };
}
