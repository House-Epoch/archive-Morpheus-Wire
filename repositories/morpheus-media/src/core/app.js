import { logLine } from './log.js';
import { executionApprovalRoutes } from './execution/approval.js';
import express from 'express';
import { createHash, randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, GetPromptRequestSchema, ListPromptsRequestSchema, ListResourcesRequestSchema, ListToolsRequestSchema, ReadResourceRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import { SCOPES, loadConfig } from './config.js';
import { setClipResolution } from './execution/routes.js';
import { DOMAIN_CODES, database, hash, repository } from './db.js';
import { listedHosts } from './hosts.js';
import { oauthRoutes } from './oauth.js';
import { PROVIDERS, providerById, providerClient, sealer } from './providers.js';
import { fetchProviderOutput } from './execution/provider-output.js';
import { clientMemory, negotiate } from './router.js';
import { detailsOf, plainOf, render, renderError } from './surfaces.js';
import { TOOLS, UI_URI, appOnlyAllowed, descriptor, toolByName, toolsFor } from './tools/index.js';
import { ORCHESTRATION_PROMPTS } from './orchestration-skills.js';
import { OPERATOR_FLOW } from './operator-flow.js';
import { storyAtom as storyAtomLink } from './story-atom.js';
import { internalRoutes } from './internal.js';
import { queueRunner } from './queue.js';
import { ffmpegTail, whisperTranscriber } from './execution/dialogue.js';
import { openaiImages } from './execution/openai-images.js';
import { replicateImages } from './execution/replicate-images.js';
import { spatialClient } from './execution/spatial-client.js';
import { lunaWriter, spatialProjects, spatialRounds } from './execution/spatial-world.js';
import { openaiVideoPrompter } from './execution/video-prompt.js';
import { openaiTrailerPlanner } from './execution/trailer.js';
import { nativeHiggsfield } from './execution/native-higgsfield.js';
import { ffmpegRunner } from './compose/assembly.js';
import { STORY_ID } from './ids.js';
import { withWorkspace } from './intake.js';
import { inlineMedia } from './inline-media.js';

const PUBLIC_ERRORS = new Set(['approval_presentation_stale','approval_context_mismatch','approval_confirmation_required','style_file_origin_not_allowed', 'style_file_download_failed', 'invalid_style_image', 'style_file_type_mismatch', 'style_import_not_ready', 'unauthorized', 'invalid_request', 'invalid_scope', 'invalid_target', 'invalid_offset', 'invalid_idempotency_key',
  'invalid_filename', 'not_found', 'idempotency_conflict', 'selection_revision_conflict', 'storage_object_mismatch', 'media_not_ready', 'unknown_action', 'invalid_state',
  // Round 2 review and storyboard refusals (review.js, waves.js): the person is told the reason, not a retry.
  'storyboard_not_approved', 'storyboard_not_found', 'style_not_confirmed', 'story_not_confirmed', 'preset_field_missing', 'wave_not_approved', 'wave_not_finished', 'review_incomplete', 'unknown_item', 'duplicate_item', 'not_keepable', 'frames_not_approved', 'no_route', 'previous_frame_not_kept',
  'providers_not_configured', 'native_provider_auth_failed', 'provider_not_supported', 'provider_not_connected', 'provider_reconnect_required', 'provider_unauthorized', 'provider_unavailable', 'provider_discovery_failed',
  'provider_registration_failed', 'provider_token_failed', 'provider_grant_invalid', 'provider_rpc_error', 'unknown_tool', 'provider_dispatch_disabled',
  'provider_contract_changed', 'provider_arguments_invalid', 'provider_tool_not_found', 'provider_prompt_field_invalid', 'video_resolution_above_default',
  'provider_schema_invalid', 'provider_catalog_too_large', 'provider_catalog_invalid', 'provider_io_unsupported', 'provider_import_failed', 'provider_inputs_unbound',
  'provider_medias_conflict', 'provider_medias_field_invalid', 'provider_receipt_unrecognized', 'provider_poll_failed', 'output_origin_not_allowed',
  'output_address_unsafe', 'output_download_failed', 'output_too_large', 'output_type_unrecognized', 'output_mime_mismatch',
  'story_atom_unavailable', 'story_atom_not_configured', 'story_atom_rejected', 'transcription_unavailable', 'trim_unavailable', 'media_not_tagged',
  'input_node_required', 'input_node_not_linked', 'same_workspace_import_invalid', 'trailer_time_points_required', 'trailer_planner_failed', 'trailer_run_not_found',
  'upload_check_failed', 'route_mismatch', 'auto_check_failed', 'needs_check', 'workspace_required', 'route_not_ready', 'route_not_card_job', 'replicate_not_configured', 'higgsfield_key_not_configured', 'native_route_unavailable', 'style_generation_failed', 'exploration_failed', 'higgsfield_generation_refused', 'higgsfield_generation_failed', 'higgsfield_generation_timeout', 'provider_output_missing', 'graph_notes_not_available', 'safety_studio_only']);

export function safeError(error) {
  if (error?.name === 'ZodError') return 'invalid_request: ' + error.issues.slice(0, 3).map(i => (i.path.join('.') || 'input') + ' ' + i.message).join('; ');
  const m = String(error?.message || '');
  return PUBLIC_ERRORS.has(m) || DOMAIN_CODES[m] || error?.public ? m : 'Operation failed; retry or reconnect.';
}

// The structured detail an internal caller (the Story Atom bridge) and the agent behind it can act on: the code, a plain message,
// the first field at fault and any problems Story Atom named. Same disclosure rule as safeError: nothing beyond what it already shows.
export function errorDetail(error) {
  const shown = safeError(error), code = shown.split(':')[0];
  const field = error?.name === 'ZodError' ? (error.issues?.[0]?.path?.join('.') || null) : (typeof error?.field === 'string' ? error.field : null);
  const problems = Array.isArray(error?.problems) ? error.problems.filter(x => typeof x === 'string').slice(0, 5) : [];
  const details = detailsOf(error);
  return { error: shown, code, message: problems.length ? shown + ': ' + problems.join('; ') : (plainOf(code, details) ?? shown), ...(field ? { field } : {}), ...(problems.length ? { problems } : {}), ...(details ? { details } : {}) };
}

// The bare workspace address and every content-hashed build address.
const WORKSPACE_URI = /^ui:\/\/morpheus-wire\/workspace(-[0-9a-f]{12})?\.html$/;

const MARK = readFileSync(new URL('../brand/morpheus-mark.svg', import.meta.url), 'utf8');

function instructions(profile) {
  const base = 'Morpheus Wire is the media layer of Story House: it makes, stores and links the media of a Story Atom project. Story Atom owns the story graph, ' +
    'projects, workspaces and the flag bucket; use its tools for those. Here, one workspace at a time: request_wave_approval counts what the workspace still needs (required_media) ' +
    'or what went stale and freezes it; show the person the items (a known cost is information only: nothing waits on a price). ' +
    'Start it with Story Atom story_atom_approval approve (delegated_in_chat optional): your own call, or the person\'s yes in words, is enough; present then confirm is optional. Every start returns the items and any known cost. ' +
    'Each job reports the provider\'s own amount (provider_reported_amount). ' +
    'The jobs of a started wave run in the queue; results are linked to their nodes and time points and handed to Story Atom. A newer request for the same output wins; earlier results stay in version history. ' +
    'Every failure raises a flag in the Story Atom flag bucket. Storyboard frames are made one at a time (a board holds 1 to 6), each carrying the kept frame before it. Frame decisions: review_results, submit_review (keep or redo each frame), then approve_storyboard. Video renders at 720p by default. ' +
    'Show each item\'s final prompt (read_wave item.final_prompt; a clip item.video_prompt) before it runs. Secrets and keys stay private. Never claim a result, a state or a cost that a tool did not return.';
  // The Studio runs its own prompt, and one-call-per-turn hosts use the run_* macros. Every other host gets the operator flow first, then the outside-host flow (the full text: skill morpheus_workflow_orchestrator; outside hosts also read Story Atom's get_workflow_contract).
  const outside = profile.host === 'studio' || profile.orchestrate === 'server_batched' ? '' : '\n\nOutside hosts: connect with Story Atom open_workspace or story_atom_projects. Story first: interview the person (goal, audience, place, what changes; one question per reply), write the treatment ' +
    '(Title, the story beat by beat in 25-word time points, Cast, Places, Look and style, Key moments), build only on clear approval. Ingest with story_atom_start, graph with ONE call, story_atom_pregraph_start, then poll story_atom_run; ' +
    'never window the script or call next/submit. Corrections and details once built are Graph Notes (story_atom_graph_note_write or _inbox). New scenes: story_atom_addsource_build. ' +
    'Show, do not tell. Exploration only: you may sketch with your own image generation or with explore_image (no upload; its media id goes to import_exploration_image). References, storyboards and video are always made by Morpheus Wire routes (on the provider selected in the person\'s account, else the Morpheus Wallet). Pictures reach nodes with import_exploration_image (a file) or reserve_media_upload (PUT the bytes to data.upload), finalize_media_upload, link_node_media. ' +
    'Follow the RECOMMENDED FLOW above; its order is a default. Every wave: request_wave_approval freezes it, then story_atom_approval approve starts it, on your own call or the person\'s yes in words. ' +
    'Show every result inline as it is made, with its link (valid 7 days); all media, director boards included, is visible to the person. There are no cards or widgets: everything is a plain tool. Plain words to the person: no ids or tool names.';
  const withOutside = base + outside;
  if (profile.orchestrate === 'server_batched') return base + '\n\nPrefer the run_* tools: each runs a whole multi-step job on the server in one call and returns a receipt.';
  // The operator flow comes first for every host that gets the outside-host flow.
  const text = outside ? OPERATOR_FLOW + '\n\n' + withOutside : withOutside;
  return text + (profile.surface === 'chat_exposed' ? ' When a result starts with <mcp_display_directive>, show its tables and links to the person as written.' : '');
}

// service: { role, name, version, defaultOrigin, ui: html string or null, redirectPolicy }
// discover: optional provider discovery override (tests point it at a local fake provider).
// fetchOutput: optional provider-output fetcher override (tests serve fixture bytes; production uses the vetted HTTPS fetcher).
// storyAtom, transcribe, trimTail, runFfmpeg: optional overrides of the Story Atom link, Whisper and FFmpeg (tests use fakes).
export function createApp({ env = process.env, service, repo, discover, fetchOutput, storyAtom, transcribe, trimTail, runFfmpeg, images, replicate, videoPrompter, trailerPlanner, higgsfield } = {}) {
  const config = loadConfig(env, service);
  setClipResolution(config.clipResolution);
  repo ??= repository(database(env));
  const log = entry => { if (!config.test) logLine(entry); };
  storyAtom ??= storyAtomLink({ url: config.storyAtomUrl, serviceToken: config.serviceToken, repo, log });
  transcribe ??= whisperTranscriber(env);
  // OpenAI Images for the cast sheet cells (execution/openai-images.js); null when OPENAI_API_KEY is not set.
  images ??= openaiImages(env);
  // The Morpheus Wallet's picture engine: Nano Banana 2.1 and Z-Image on Replicate (execution/replicate-images.js); null when REPLICATE_API_TOKEN is not set.
  replicate ??= replicateImages(env, globalThis.fetch, log);
  // SpatialLang and the Luna writer for location worlds (execution/spatial-world.js); null until SPATIAL_URL is set.
  const spatial = spatialClient(env, globalThis.fetch, log);
  const worldWriter = spatial ? lunaWriter(env, globalThis.fetch, log) : null;
  const worldProjects = spatialProjects(env);
  // The staging loops' round caps (Phase 6): workflow parameters from the deployment, small defaults.
  const { world: worldRounds, scene: sceneRounds } = spatialRounds(env);
  // The clip's video prompt, one OpenAI vision call per director board (execution/video-prompt.js, Nik 2026-10-31); null when OPENAI_API_KEY is not set.
  videoPrompter ??= openaiVideoPrompter(env);
  trailerPlanner ??= openaiTrailerPlanner(env);
  // Morpheus Wire's own Higgsfield account for native video (execution/native-higgsfield.js); null when HIGGSFIELD_API_KEY is not set.
  higgsfield ??= nativeHiggsfield(env, globalThis.fetch, log);
  trimTail ??= ffmpegTail(env);
  runFfmpeg ??= ffmpegRunner(env);
  // The one shared token: issued by Story Atom and verified there when it is configured (12 DEPLOYMENT v0.2, HOST CONTRACT
  // v0.2 §2); otherwise the local OAuth tokens of this service (development and tests). Story Atom owns users, so a homepage
  // session is the same token and resolves to the same user_<name> id.
  const sharedToken = Boolean(config.storyAtomUrl && config.serviceToken);
  config.sharedToken = sharedToken;
  if (sharedToken) repo = { ...repo, identity: async token => (await storyAtom.verifyToken(token)).owner };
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
      logLine({ event: 'request', id, method: req.method, route: req.route?.path || 'unmatched', status: res.statusCode, ms: Date.now() - start, ...rpc });
    });
    // No proxy-header trust: the ingress must keep req.ip meaningful.
    const oauth = req.path.startsWith('/oauth') || ['/authorize', '/token', '/register', '/revoke'].includes(req.path);
    if ((oauth || req.path === '/mcp' || req.path.startsWith('/operations')) && limited(req.ip + ':' + (oauth ? 'oauth' : 'tools'), oauth ? 40 : 120)) return res.status(429).set('Retry-After', '60').json({ error: 'rate_limited' });
    next();
  });
  app.use(express.json({ limit: '64mb' }));
  app.use(express.urlencoded({ extended: false, limit: '16kb' }));

  oauthRoutes(app, repo, config);
  executionApprovalRoutes(app, repo, config);
  const outputs = fetchOutput || ((provider, url, o) => fetchProviderOutput(url, { ...o, hosts: config.outputHosts[provider] || [] }));
  const deps = { env, spatial, worldWriter, worldProjects, worldRounds, sceneRounds, repo, config, providers, outputs, storyAtom, transcribe, trimTail, runFfmpeg, images, replicate, videoPrompter, trailerPlanner, higgsfield, log };
  internalRoutes(app, deps);
  app.locals.queue = queueRunner(deps);
  app.locals.storyAtom = storyAtom;
  app.locals.queueRunner = config.queueRunner;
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
    if (!STORY_ID.test(req.params.project) || req.params.project.length > 160) return res.status(400).json({ error: 'invalid_request' });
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
    const failed = error => { if (!config.test) logLine({ event: 'provider_callback_failed', provider: p.id, code: error.message, detail: error.detail, error }); back('error', safeError(error)); };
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
    const ctx = { ...deps, owner: identity.owner, token, profile, identity };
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
      if (!tool || !appOnlyAllowed(tool.name, profile)) return renderError({ message: 'unknown_tool', profile });
      const missing = tool.scopes.filter(s => !identity.scopes.includes(s));
      if (missing.length) return renderError({ tool, profile, message: 'This connection lacks ' + missing.join(', ') + '. Reconnect to grant it.', challenge: challengeHeader('insufficient_scope') });
      try {
        // A call without its workspace takes the project's only workspace (intake.js); with several, it is refused plainly.
        const { args, resolved } = await withWorkspace(ctx, tool, request.params.arguments || {});
        const input = tool.input.parse(args);
        const ran = await tool.run(ctx, input);
        const result = resolved ? { ...ran, summary: 'Workspace ' + resolved + ' (the project\'s only workspace). ' + (ran.summary ?? '') } : ran;
        if (!config.test) logLine({ event: 'tool', request_id: requestId, tool: tool.name, host: profile.host, surface: profile.surface, outcome: 'ok' });
        const out = render({ tool, result, profile, config });
        out.content.push(...await inlineMedia(ctx, tool, input, result));
        return out;
      } catch (error) {
        if (!config.test) logLine({ event: 'tool_failed', request_id: requestId, tool: tool.name, host: profile.host, category: error.category || 'internal', code: error.code, error });
        if (error.status === 401 || error.code === '28000') return renderError({ tool, profile, message: 'Authorization expired or was revoked.', challenge: challengeHeader('invalid_token') });
        return renderError({ tool, profile, message: safeError(error), error });
      }
    });
    if (config.ui) {
      const csp = [config.issuer, ...(config.supabaseOrigin ? [config.supabaseOrigin] : [])];
      const resourceMeta = {
        ui: { csp: { connectDomains: csp, resourceDomains: csp }, prefersBorder: true },
        'openai/widgetDescription': 'The Morpheus Wire media view: media, links and jobs of a Story Atom project.',
        'openai/widgetPrefersBorder': true,
        'openai/widgetCSP': { connect_domains: csp, resource_domains: csp },
        // Inline in the chat by default; the side tab and sidebar entrypoints open it as the full inspector.
        'openai/ui': { availableDisplayModes: ['inline', 'fullscreen'], preferredDisplayMode: 'inline' },
      };
      const listed = () => (profile.surface === 'inline_app' ? [{ uri: uiUri, name: 'Morpheus Wire media', mimeType: profile.ui_mime, _meta: resourceMeta }] : []);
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
    const token = (sharedToken ? /^Bearer ([A-Za-z0-9._~+/-]{20,4096}=*)$/ : /^Bearer ([A-Za-z0-9_-]{43})$/).exec(header || '')?.[1];
    if (!token) return res.status(401).set('WWW-Authenticate', challengeHeader(header ? 'invalid_token' : 'invalid_request')).json({ error: 'authorization_required' });
    let identity;
    try { identity = sharedToken ? await storyAtom.verifyToken(token) : await repo.context(token, config.resource); }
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
    if (!res.headersSent) res.status(status).json(status === 500 ? { error: 'server_error' } : errorDetail(error));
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
      reasoning: TOOLS.filter(t => ['reasoning', 'system'].includes(t.bucket) && !t.macro).map(t => t.name),
      media_drive: TOOLS.filter(t => t.bucket === 'media_drive' && !t.macro).map(t => t.name),
      macros: TOOLS.filter(t => t.macro).map(t => t.name),
    },
    providers: PROVIDERS.map(p => ({ id: p.id, name: p.name, about: p.about, category: 'media_drive', configured: Boolean(config.providersReady) })),
  };
}
