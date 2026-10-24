// Studio operator: the web Studio's chat and project calls, run as the signed-in person against the live cloud services.
//   node --env-file=.env studio/server.mjs   (port STUDIO_PORT, default 3100; Vite proxies /studio-api here)
// The person's homepage session is verified with Supabase, exchanged at the homepage's /oauth/session for a Story Atom
// token, and used on both cloud MCPs (Story Atom and Morpheus Wire). Grok (xAI) is the chat operator; it uses the Studio's
// own tool registry (studio/tools.mjs) and a compact prompt, and loads the services' skills on demand (read_skill).
// Every model call and tool call is appended to the job cost log (FILE_DIR/studio-costs.jsonl).
//
// Session renewal (long pregraph runs outlive the ~1 h Supabase JWT and the 900 s Story Atom token):
//  - personFor() keeps the freshest JWT per person (latest exp); every page request (chat, /stream, calls) refreshes it,
//    and a run reads it through a live handle, so it always uses the newest one.
//  - cloudToken() re-exchanges that JWT at HOMEPAGE/oauth/session (same terms gate as the homepage) when under 120 s
//    remain on the Story Atom token. Tokens are never minted server-side, so a sign-out or ban stops renewal. A 401
//    from a service drops that person's cached token and MCP session and retries the call once.
//  - With no valid token a run does not die: its client emits {type:'waiting_for_session'} once and retries every 15 s
//    until a fresher JWT arrives or STUDIO_SESSION_WAIT_MS (default 6 h) passes, then throws 'session_expired'.
import express from 'express';
import { appendFile, mkdir, readFile, readdir } from 'node:fs/promises';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { createClient } from '@supabase/supabase-js';
import { CONFIG, callModel, providerReady, stage1Windows } from './pregraph.mjs';
import { preGraph } from './skills/pre-graph/index.mjs';
import { createSkillOps, projectParam, skillToolCtx } from './skill-ops.mjs';
import { STAGE2_MODES } from './stage2-modes.mjs';
import { createFileStore } from './store.mjs';
import { TOOLS, listMerged, readSkillFile, unwrap } from './tools.mjs';
import { runChatTurn, transcript, xaiCaller } from './chat.mjs';
import { ATTACHMENT_ID, storeAttachmentMedia } from './attachments.mjs';
import { mediaTools, uploadMedia } from './media.mjs';
import { registerComic } from './comic.mjs';
import { registerEditor } from './editor/routes.mjs';
import { createFileWallet } from './wallet.mjs';
import { createPrefs, higgsfieldClient } from './higgsfield.mjs';
import { createImages, sendImageFile } from './images.mjs';
import { createWaveApprovals } from './waves.mjs';
import { callAllowed } from './allow.mjs';
import { obs, readRecent } from './log.mjs';
import { newRef, setContext, traceHeaders, validTrace, withContext } from './obs.mjs';
import { errorBody, logLine, safeText } from './toollog.mjs';

const env = process.env;
const PORT = Number(env.STUDIO_PORT) || 3100;
const HOMEPAGE = (env.STUDIO_HOMEPAGE_ORIGIN || 'https://morpheuswire.io').replace(/\/+$/, '');
const XAI_URL = (env.XAI_BASE_URL || 'https://api.x.ai/v1').replace(/\/+$/, '');
const XAI_MODEL = env.XAI_MODEL || 'grok-4.7';
// Relative FILE_DIR is the homepage repo's, wherever the operator is started from.
const COSTS = path.resolve(fileURLToPath(new URL('..', import.meta.url)), env.FILE_DIR || '.data', 'studio-costs.jsonl');
// sa: Story Atom (story, graph, projects); mw: Morpheus Wire (media, jobs, assembly); sdk: the inline workspace service
// whose open_workspace carries the Graph Navigator's data. The chat uses sa and mw; the views read sdk too.
const SERVICES = { sa: env.STORY_ATOM_ORIGIN, mw: env.MORPHEUS_CLOUD_ORIGIN, sdk: env.MORPHEUS_SDK_ORIGIN };
for (const [key, name] of Object.entries({ sa: 'STORY_ATOM_ORIGIN', mw: 'MORPHEUS_CLOUD_ORIGIN', sdk: 'MORPHEUS_SDK_ORIGIN' })) if (!SERVICES[key]) throw new Error('Set ' + name + '.');
// Dev only: a local Story Atom (its SA_DEV_USER mode) takes token-less calls, so the cloud token exchange is skipped for 'sa'.
const SA_TOKENLESS = env.STUDIO_SA_DEV_TOKENLESS === '1';
if (SA_TOKENLESS) {
  let host = '';
  try { host = new URL(SERVICES.sa).hostname; } catch { /* not a URL: refused below */ }
  if (!['localhost', '127.0.0.1', '[::1]', '::1'].includes(host)) throw new Error('STUDIO_SA_DEV_TOKENLESS needs a local STORY_ATOM_ORIGIN');
  console.log(JSON.stringify({ studio_sa: 'dev-tokenless' }));
}
// sdk follows the same dev path only when its origin is local too; the local Story Atom serves its MCP at /internal/sdk/mcp.
const LOCAL_HOSTS = ['localhost', '127.0.0.1', '[::1]', '::1'];
const isLocalOrigin = origin => { try { return LOCAL_HOSTS.includes(new URL(origin).hostname); } catch { return false; } };
const SDK_TOKENLESS = SA_TOKENLESS && isLocalOrigin(SERVICES.sdk);
if (SDK_TOKENLESS) console.log(JSON.stringify({ studio_sdk: 'dev-tokenless' }));
const tokenless = service => SA_TOKENLESS && (service === 'sa' || (service === 'sdk' && SDK_TOKENLESS));
if (!env.SUPABASE_URL || !env.SUPABASE_PUBLISHABLE_KEY) throw new Error('Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY.');

const supabase = createClient(env.SUPABASE_URL, env.SUPABASE_PUBLISHABLE_KEY, { auth: { persistSession: false, autoRefreshToken: false } });
const fail = (status, message) => Object.assign(new Error(message), { status });

/** Appends one job or transaction to the cost log: what ran, for whom, and its reported usage. */
async function recordCost(entry) {
  await mkdir(path.dirname(COSTS), { recursive: true });
  await appendFile(COSTS, JSON.stringify({ at: new Date().toISOString(), ...entry }) + '\n');
}

// Directive 72b (correction.wadd.5): every model answer, raw and whole, beside the cost log. Logging only; no call changes.
const ANSWERS = path.join(path.dirname(COSTS), 'answers.jsonl');
CONFIG.onAnswer = entry => {
  mkdir(path.dirname(ANSWERS), { recursive: true })
    .then(() => appendFile(ANSWERS, JSON.stringify(entry) + '\n'))
    .catch(error => obs.warn('answers.write_failed', { error: error.message }));
};

// Freshest Supabase JWT per person (latest exp wins); the exp is read from the payload, the signature was already
// verified by supabase.auth.getUser.
const jwtExp = jwt => { try { return Number(JSON.parse(Buffer.from(String(jwt).split('.')[1], 'base64url').toString('utf8')).exp) * 1000 || 0; } catch { return 0; } };
const latestJwt = new Map();
function noteJwt(id, jwt) {
  const exp = jwtExp(jwt), held = latestJwt.get(id);
  if (!held || exp > held.exp) latestJwt.set(id, { jwt, exp });
}
const freshJwt = (id, fallback) => latestJwt.get(id)?.jwt || fallback;

// The person: a confirmed homepage session.
async function personFor(req) {
  const jwt = (req.get('authorization') || '').replace(/^Bearer\s+/i, '');
  // Each refusal says why (no token, oversized, Supabase's answer, unconfirmed email); the token itself is never logged.
  const refuse = why => { obs.warn('auth.refused', { why, path: req.path }); return fail(401, 'unauthorized'); };
  if (!jwt) throw refuse('no_token');
  if (jwt.length > 4096) throw refuse('token_too_long');
  const { data, error } = await supabase.auth.getUser(jwt);
  if (error) throw refuse('supabase: ' + (error.message || error.status || 'error'));
  if (!data?.user?.email_confirmed_at) throw refuse('email_unconfirmed');
  setContext({ user: data.user.id });
  noteJwt(data.user.id, jwt);
  return { id: data.user.id, email: data.user.email, name: data.user.user_metadata?.name, jwt: freshJwt(data.user.id, jwt) };
}
// A run's person: same identity, but jwt always reads the freshest one seen since the run began.
const livePerson = person => ({ id: person.id, email: person.email, name: person.name, get jwt() { return freshJwt(person.id, person.jwt); } });

// The person's cloud token, reused until 120 s before it lapses.
const cloudTokens = new Map();
async function cloudToken(person) {
  const held = cloudTokens.get(person.id);
  if (held && held.until > Date.now()) return held.token;
  const jwt = person.jwt, exp = jwtExp(jwt);
  // A lapsed sign-in is never renewed server-side: the run waits for the person's next verified JWT (see header).
  if (exp && exp - Date.now() < 30000) { obs.warn('auth.exchange', { ok: false, why: 'session_expired' }); throw fail(401, 'session_expired'); }
  const started = Date.now();
  let r;
  try { r = await fetch(HOMEPAGE + '/oauth/session', { method: 'POST', headers: { Authorization: 'Bearer ' + jwt, ...traceHeaders() }, signal: AbortSignal.timeout(15000) }); }
  catch (error) { obs.warn('auth.exchange', { ok: false, why: 'network: ' + error.message, ms: Date.now() - started }); throw fail(502, 'cloud_session_unavailable'); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    obs.warn('auth.exchange', { ok: false, status: r.status, why: data.error || 'no_error_body', ms: Date.now() - started });
    throw fail([401, 403].includes(r.status) ? r.status : 502, data.error || 'cloud_session_unavailable');
  }
  const token = data.access_token, ttl = Number(data.expires_in) || 900;
  obs.info('auth.exchange', { ok: true, ttl, ms: Date.now() - started });
  cloudTokens.set(person.id, { token, until: Date.now() + (ttl - 120) * 1000 });
  return token;
}

/** One MCP session per person and service over streamable HTTP; answers come as JSON or as an SSE stream. */
const sessions = new Map();
let rpcSeq = 0;
async function rpc(service, token, method, params, sessionId) {
  const mcpPath = service === 'sdk' && tokenless(service) ? '/internal/sdk/mcp' : '/mcp';
  const tool = method === 'tools/call' ? params?.name : undefined;
  const step = service + '.' + (tool || method);
  const started = Date.now();
  // One mcp.call line per tool call; any failure (network, HTTP, JSON-RPC, tool isError) is one mcp.error line with the
  // service's status, error code, its own ref and the first 300 characters of its answer.
  const note = (fields, lvl) => obs.event(lvl === 'info' ? 'mcp.call' : 'mcp.error', { service, method, ...(tool ? { tool } : {}), ms: Date.now() - started, ...fields }, lvl);
  const broke = (status, message) => Object.assign(fail(status, message), { step });
  let r;
  try {
    r = await fetch(SERVICES[service].replace(/\/+$/, '') + mcpPath, {
      method: 'POST', signal: AbortSignal.timeout(120000),
      headers: {
        ...(tokenless(service) ? {} : { Authorization: 'Bearer ' + token }), 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream',
        'MCP-Protocol-Version': '2025-06-18', ...(sessionId ? { 'Mcp-Session-Id': sessionId } : {}), ...traceHeaders(),
      },
      body: JSON.stringify({ jsonrpc: '2.0', id: ++rpcSeq, method, params }),
    });
  } catch (error) { note({ ok: false, why: 'network: ' + error.message }, 'warn'); throw broke(502, service + ': unreachable (' + error.message + ')'); }
  const text = await r.text();
  // The upstream answer rides on the error as a short body, so a failed chat tool's stderr line shows it (never the token).
  if (!r.ok) { note({ ok: false, status: r.status, body: text.slice(0, 300) }, 'warn'); throw Object.assign(broke(r.status === 401 ? 401 : 502, service + ': ' + (text.slice(0, 300) || r.status)), { body: text.slice(0, 300) }); }
  let json;
  try {
    json = (r.headers.get('content-type') || '').includes('text/event-stream')
      ? text.split('\n').filter(l => l.startsWith('data:')).map(l => JSON.parse(l.slice(5))).find(m => 'result' in m || 'error' in m)
      : JSON.parse(text);
  } catch { note({ ok: false, status: r.status, why: 'unparsable_answer', body: text.slice(0, 200) }, 'warn'); throw broke(502, service + ': unparsable answer'); }
  // The services answer 'method not found' to notifications/initialized (sent as a request): expected, so info, not an error.
  if (json?.error && method.startsWith('notifications/')) { note({ ok: false, status: r.status, rpc_error: json.error.message, expected: true }, 'info'); throw broke(502, service + ': ' + (json.error.message || 'tool_error')); }
  if (json?.error) { note({ ok: false, status: r.status, rpc_error: json.error.message, service_ref: json.error.data?.ref }, 'warn'); throw Object.assign(broke(502, service + ': ' + (json.error.message || 'tool_error')), { body: json.error.message }); }
  const sc = json?.result?.structuredContent;
  if (json?.result?.isError) note({ ok: false, status: r.status, code: sc?.code, service_ref: sc?.ref, detail: (json.result.content || []).map(c => c.text).filter(Boolean).join(' ').slice(0, 300) }, 'warn');
  else if (tool) note({ ok: true, status: r.status }, 'info');
  return { result: json?.result, sessionId: r.headers.get('mcp-session-id') || sessionId };
}
async function mcp(person, service, retried = false) {
  const token = tokenless(service) ? 'dev-tokenless' : await cloudToken(person);
  const key = person.id + ':' + service;
  let s = sessions.get(key);
  if (!s || s.token !== token) {
    const init = await rpc(service, token, 'initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'morpheuswire-studio', version: '0.1.0' } });
    await rpc(service, token, 'notifications/initialized', {}, init.sessionId).catch(() => undefined);
    const tools = (await rpc(service, token, 'tools/list', {}, init.sessionId)).result?.tools || [];
    s = { token, sessionId: init.sessionId, instructions: init.result?.instructions || '', tools };
    sessions.set(key, s);
  }
  // A 401 means the token is stale: drop it and the MCP session, then retry the call once on fresh ones.
  const call = async (name, args) => {
    try { return (await rpc(service, token, 'tools/call', { name, arguments: args }, s.sessionId)).result; }
    catch (error) {
      if (error.status !== 401 || retried) throw error;
      obs.warn('auth.retry', { service, tool: name, why: 'service_401' });
      cloudTokens.delete(person.id); sessions.delete(key);
      return (await mcp(person, service, true)).call(name, args);
    }
  };
  return { ...s, call };
}

const resultText = result => (result?.content || []).map(c => c.type === 'text' ? c.text : '[' + c.type + ']').join('\n')
  || JSON.stringify(result?.structuredContent ?? result ?? null);

const app = express();
// First: every request gets its trace (the page's x-morpheus-trace, or a new one) and one http line when it ends.
app.use(obs.http({ prefix: 'r', skip: req => req.path === '/studio-api/health' }));
// Room for a 600k-character attached script. Attachment uploads are raw bytes (their own route below), never JSON.
app.use(express.json({ limit: '2mb', type: req => req.path !== '/studio-api/attachments' && req.is('application/json') }));
// Every error a route answers with is logged with a ref the page shows (sign-in refusals, 404 and 409 at warn level).
function routeRef(req, error) {
  const status = error.status || 500;
  if ([401, 404, 409].includes(status)) { const ref = newRef(); obs.warn('http.refused', { ref, path: req.path, status, error: error.message }); return ref; }
  return obs.error('http.error', error, { path: req.path, status });
}
const route = handler => async (req, res) => {
  try { await handler(req, res); }
  catch (error) {
    const ref = routeRef(req, error);
    res.locals.ref = ref;
    if (!res.headersSent) res.status(error.status || 500).json({ error: error.message, ref }); else res.end();
  }
};

app.get('/studio-api/health', (_req, res) => res.json({ ok: true, homepage: HOMEPAGE, model: XAI_MODEL, xai: Boolean(env.XAI_API_KEY),
  pregraph: { provider: CONFIG.provider, stage1_model: CONFIG.stage1Model, repair_model: CONFIG.repairModel, stage1_effort: CONFIG.stage1Effort, repair_effort: CONFIG.repairEffort, ready: providerReady().ok }, chat: { tools: TOOLS.length, store: 'file' } }));

// The services' own tools, as the person sees them.
app.get('/studio-api/tools', route(async (req, res) => {
  const person = await personFor(req);
  const out = {};
  const full = req.query.full === '1';
  for (const service of Object.keys(SERVICES)) {
    out[service] = (await mcp(person, service)).tools.map(t => full ? { name: t.name, description: t.description, inputSchema: t.inputSchema, annotations: t.annotations } : t.name);
  }
  res.json(out);
}));

// One read-only tool on one service, called as the person. Only the allowlist in studio/allow.mjs passes; approvals,
// presses and anything that writes or spends answer 404 here (spend approval has its own routes below).
app.post('/studio-api/call', route(async (req, res) => {
  const person = await personFor(req);
  const { service, name, args } = req.body || {};
  if (!SERVICES[service] || typeof name !== 'string') throw fail(400, 'invalid_request');
  if (!callAllowed(service, name)) throw fail(404, 'unknown_tool');
  const client = await mcp(person, service);
  if (!client.tools.some(t => t.name === name)) throw fail(404, 'unknown_tool');
  const started = Date.now();
  const result = await client.call(name, args && typeof args === 'object' ? args : {});
  await recordCost({ kind: 'tool', user: person.id, service, tool: name, ms: Date.now() - started });
  res.json(result);
}));

// The Graph Navigator's live feed: open_workspace issues a short-lived stream ticket; its snapshot and revision-checked
// patches are relayed to the page as they come. The page reconnects (and so renews the ticket) when it ends.
// One op-log line per failed stream, so the cause shows without the browser. A token never reaches the log.
function logStreamFailed(project, step, status, detail, token) {
  const text = String(detail ?? '').split(token || '\u0000').join('[redacted]').slice(0, 200);
  console.log(JSON.stringify({ event: 'stream_failed', project, step, status: status ?? null, detail: text }));
  obs.warn('stream.failed', { project, step, status: status ?? null, detail: text });
}
app.get('/studio-api/stream', route(async (req, res) => {
  const person = await personFor(req);
  const project = String(req.query.project || '');
  if (!/^project_[a-z0-9_]{1,160}$/.test(project)) throw fail(400, 'invalid_request');
  let opened;
  try { opened = await (await mcp(person, 'sdk')).call('open_workspace', { project_id: project }); }
  catch (error) { logStreamFailed(project, 'open_workspace', error.status, error.message); throw error; }
  const spec = opened?._meta?.stream;
  if (opened?.isError || !spec?.url || !spec.token) { logStreamFailed(project, 'open_workspace', null, resultText(opened) || 'no stream ticket'); throw fail(502, 'stream_unavailable'); }
  const upstream = await fetch(spec.url, { headers: { Authorization: 'Bearer ' + spec.token }, cache: 'no-store' });
  if (!upstream.ok || !upstream.body) {
    logStreamFailed(project, 'upstream', upstream.status, (await upstream.text().catch(() => '')) || upstream.statusText, spec.token);
    throw fail(502, 'stream_failed');
  }
  res.set({ 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' });
  res.flushHeaders();
  const reader = upstream.body.getReader();
  req.on('close', () => { void reader.cancel().catch(() => undefined); });
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    res.write(Buffer.from(value));
  }
  res.end();
}));

// The verbatim source lines for some time points (the graph details panel's evidence). Read-only.
app.get('/studio-api/source', route(async (req, res) => {
  const person = await personFor(req);
  const project_id = String(req.query.project || '');
  if (!/^project_[a-z0-9_]{1,160}$/.test(project_id)) throw fail(400, 'invalid_request');
  const ids = [...new Set(String(req.query.tps || '').split(',').filter(Boolean))];
  if (!ids.length || ids.length > 120 || !ids.every(id => /^[a-z0-9_]{1,200}$/i.test(id))) throw fail(400, 'invalid_request');
  const result = await (await mcp(person, 'sa')).call('story_atom_source', { project_id, time_points: ids });
  if (result?.isError) throw fail(502, 'source_unavailable');
  let body = result?.structuredContent;
  if (!body) { try { body = JSON.parse(resultText(result)); } catch { body = null; } }
  const slices = (Array.isArray(body?.source) ? body.source : []).map(s => ({ id: String(s.time_point ?? ''), order: Number(s.order) || 0, text: String(s.text ?? '') })).filter(s => s.id);
  res.json({ slices });
}));

// The fast pregraph, in the background: a new project from text, its pregraph filled by the configured provider (studio/pregraph.mjs).
// Validation sources live in STUDIO_SAMPLES_DIR (local runs only); every run starts a fresh, separately named project.
const SAMPLES = env.STUDIO_SAMPLES_DIR ? path.resolve(env.STUDIO_SAMPLES_DIR) : null;
const pregraphs = new Map();
// Runs spend the operator's provider budget: only allowlisted people (STUDIO_PREGRAPH_USERS, emails), one active run
// each, sources up to STUDIO_PREGRAPH_MAX_WORDS; any run can be cancelled; finished runs are dropped after an hour.
const PREGRAPH_USERS = new Set(String(env.STUDIO_PREGRAPH_USERS || '').split(',').map(e => e.trim().toLowerCase()).filter(Boolean));
const PREGRAPH_MAX_WORDS = Number(env.STUDIO_PREGRAPH_MAX_WORDS) || 60000;
// Cost follows tokens, so characters are capped too (a word count alone can be dodged with few spaces).
const PREGRAPH_MAX_CHARS = Number(env.STUDIO_PREGRAPH_MAX_CHARS) || 600000;
// People with a run starting or running: reserved before any await, so two quick requests can't both start one.
const pregraphActive = new Set();
const samplesActive = new Set();
setInterval(() => {
  for (const [id, st] of pregraphs) {
    // An unapproved run lapses after 30 minutes and frees the person's slot.
    if (st.status === 'awaiting_approval' && Date.now() - Date.parse(st.requested) > 1800000) { withContext({ run: id, project: st.project, user: st.user }, () => obs.info('pregraph.expired', {})); st.status = 'expired'; st.finished = new Date().toISOString(); delete st.launch; pregraphActive.delete(st.user); }
    if (st.finished && Date.now() - Date.parse(st.finished) > 3600000) pregraphs.delete(id);
  }
  skillOps.sweep();
}, 60000).unref();
app.get('/studio-api/samples', route(async (req, res) => {
  await personFor(req);
  if (!SAMPLES) return res.json({ samples: [] });
  res.json({ samples: (await readdir(SAMPLES)).filter(f => /^[a-z0-9-]+\.txt$/.test(f)).map(f => f.slice(0, -4)) });
}));
/**
 * Starts a pregraph in the background and answers at once: a new project from a name and source text (or a local
 * sample), or an existing project by id (its pregraph continues from Story Atom's current job). Shared by the endpoint
 * and the Morpheus agent's studio_build_graph tool, with the same allowlist and limits.
 */
async function startPregraph(person, { name, text, sample, project_id, stage1_only, stage2_mode }, { approved = true } = {}) {
  // Given with project_id, text builds into that (empty) project; without it, a new project is started from name and text.
  // Checked before anything is created (a new project is started in Story Atom below).
  if (stage2_mode !== undefined && !STAGE2_MODES.includes(stage2_mode)) throw fail(400, 'unknown stage2_mode');
  const ready = providerReady();
  if (!ready.ok) throw fail(503, (ready.missing_key_name || 'provider key') + ' is not set.');
  if (!PREGRAPH_USERS.has(String(person.email || '').toLowerCase())) throw fail(403, 'pregraph_not_allowed');
  if (pregraphActive.has(person.id) || skillOps.addSourceBusy(person.id)) throw fail(409, 'pregraph_already_running');
  pregraphActive.add(person.id);
  // The step a failure is logged under (see the catch below); project is set once Story Atom has one.
  let step = 'overview', project = null;
  try {
    let words = null, source = null;
    if (project_id !== undefined) {
      if (typeof project_id !== 'string' || !/^project_[a-z0-9_]{1,160}$/.test(project_id)) throw fail(400, 'invalid_project');
      // An existing project is held to the same cap, counted from Story Atom's overview (about 25 words per time point).
      const overview = (await (await mcp(person, 'sa')).call('story_atom_projects', { action: 'open', project_id }))?.structuredContent ?? {};
      if (!overview.project_id) throw fail(404, 'not_found');
      if (text === undefined) {
        words = (Number(overview.time_points) || 0) * 25;
        if (words > PREGRAPH_MAX_WORDS) throw fail(413, 'source_too_long');
        project = project_id;
      } else {
        // A script builds into a project with no story yet; a project with time points takes new pages by add_source.
        if ((Number(overview.time_points) || 0) > 0) throw fail(409, 'project_has_story');
        if (name !== undefined && (typeof name !== 'string' || name.length > 160)) throw fail(400, 'invalid_name');
        source = typeof text === 'string' ? text : '';
        step = 'validate';
        words = checkSource(source);
        const title = (typeof name === 'string' && name.trim()) || overview.name || 'Untitled project';
        step = 'story_atom_start';
        const started = await (await mcp(person, 'sa')).call('story_atom_start', { text: source, name: title, project_id });
        project = started?.structuredContent?.project_id;
        if (project !== project_id) throw fail(502, 'story_atom_start: ' + resultText(started).slice(0, 300));
      }
    } else {
      if (typeof name !== 'string' || !name.trim() || name.length > 160) throw fail(400, 'invalid_name');
      source = typeof text === 'string' ? text : '';
      if (!source && typeof sample === 'string' && SAMPLES && /^[a-z0-9-]+$/.test(sample)) source = await readFile(path.join(SAMPLES, sample + '.txt'), 'utf8');
      step = 'validate';
      words = checkSource(source);
      step = 'story_atom_start';
      const started = await (await mcp(person, 'sa')).call('story_atom_start', { text: source, name: name.trim() });
      project = started?.structuredContent?.project_id;
      if (!project) throw fail(502, 'story_atom_start: ' + resultText(started).slice(0, 300));
    }
    const id = 'pg_' + randomUUID();
    // source: the original text for a new project (held for the run, never shown), null for an existing one.
    const state = { id, user: person.id, project, source, stage1_only: Boolean(stage1_only), stage2_mode: stage2_mode ?? CONFIG.stage2Mode, name: name?.trim() ?? null, sample: sample ?? null, words, status: approved ? 'running' : 'awaiting_approval', requested: new Date().toISOString(), started: null, events: [], result: null, stage1: null };
    pregraphs.set(id, state);
    obs.info('pregraph.requested', { run: id, project, words, approved, existing: project_id !== undefined, stage2_mode: state.stage2_mode });
    // Spending waits for the person: a run the Morpheus agent asks for starts only from their Approve press.
    state.launch = () => launchPregraph(person, state);
    if (approved) state.launch();
    return { id, project, status: state.status };
  } catch (error) {
    pregraphActive.delete(person.id);
    logLine({ kind: 'pregraph_start_failed', step, status: error.status, error: safeText(error.message), body: errorBody(error), project: project ?? project_id ?? null, user: person.id });
    throw error;
  }
}
/** The same limits for every script a run takes (new project or an empty one); returns its word count. */
function checkSource(source) {
  if (!source.trim()) throw fail(400, 'text_required');
  const words = source.split(/\s+/).filter(Boolean).length;
  if (source.length > PREGRAPH_MAX_CHARS || words > PREGRAPH_MAX_WORDS) throw fail(413, 'source_too_long');
  return words;
}
const SESSION_WAIT_MS = Number(env.STUDIO_SESSION_WAIT_MS) || 21600000;
const isAuthError = e => e?.status === 401 || e?.message === 'session_expired';
const abortableSleep = (ms, signal) => new Promise(resolve => { const t = setTimeout(resolve, ms); signal?.addEventListener('abort', () => { clearTimeout(t); resolve(); }, { once: true }); });
/**
 * Runs one call; on an auth failure waits (one report event, retry every retryMs) for a fresher session instead of failing,
 * until waitMs passes, then throws 'session_expired'. Keeps pregraph.mjs free of auth knowledge.
 */
async function callWithSession(fn, { report, signal, waitMs = SESSION_WAIT_MS, retryMs = 15000, sleep = abortableSleep, now = Date.now }) {
  let since = null;
  for (;;) {
    try { return await fn(); }
    catch (error) {
      if (!isAuthError(error) || signal?.aborted) throw error;
      if (since === null) { since = now(); report({ type: 'waiting_for_session' }); }
      if (now() - since >= waitMs) throw new Error('session_expired');
      await sleep(retryMs, signal);
      if (signal?.aborted) throw error;
    }
  }
}
/** Starts an approved run: the pregraph in the background, its progress and outcome kept on its state. */
function launchPregraph(person, state) {
  // The run keeps the trace of the request that launched it (Approve press or direct start) and carries its run id.
  return withContext({ run: state.id, project: state.project, user: person.id }, () => runPregraph(person, state));
}
// Run events worth a log line (progress ticks are not): blocks, failures, session waits, the minimum viable graph.
const PREGRAPH_LOGGED = /blocked|failed|error|waiting|mvg|repair|expired/;
function runPregraph(person, state) {
  state.status = 'running'; state.started = new Date().toISOString(); delete state.launch;
  obs.info('pregraph.started', { words: state.words, stage2_mode: state.stage2_mode });
  const stop = new AbortController();
  state.stop = stop;
  const live = livePerson(person);
  const record = entry => recordCost({ user: person.id, ...entry });
  const report = e => {
    if (e?.type === 'mvg') state.mvg = true;
    state.events.push({ at: new Date().toISOString(), ...e }); if (state.events.length > 60) state.events.shift();
    if (PREGRAPH_LOGGED.test(String(e?.type))) obs.event('pregraph.event', { type: e.type, job: e.job, reason: e.reason ?? e.error }, /blocked|failed|error/.test(e.type) ? 'warn' : 'info');
  };
  const client = { call: (n, a) => callWithSession(() => mcp(live, 'sa').then(c => c.call(n, a)), { report, signal: stop.signal }) };
  preGraph({ client, project: state.project, source: state.source, stage1Only: state.stage1_only, stage2Mode: state.stage2_mode, signal: stop.signal, report, record })
    .then(({ result: r }) => {
      state.result = r; state.stage1 = r.stage1 ?? null; state.status = r.done ? 'done' : r.needs_repair ? 'needs_repair' : r.stage1_done ? 'stage1_done' : r.blocked ? 'blocked' : 'stopped'; state.finished = new Date().toISOString();
      if (state.status === 'blocked' || state.status === 'needs_repair') state.result = { ...r, ref: obs.error('pregraph.' + state.status, new Error(String(r.reason || state.status)), { job: r.job }) };
      else obs.info('pregraph.finished', { status: state.status, mvg: Boolean(state.mvg) });
      // The minimum viable graph is built (binding mode reported 'mvg'): the Graph Note loop grows the rest, level by level.
      if (state.stage2_mode === 'binding' && state.mvg && env.GRAPH_NOTE_AUTOSTART !== '0') {
        skillOps.graphNoteLoop(person, state.project).then(l => l.start()).catch(e => { obs.error('graph_note.autostart_failed', e); report({ type: 'graph_note_autostart_failed', error: String(e?.message ?? e).slice(0, 300) }); });
      }
    })
    .catch(e => { state.status = 'failed'; state.result = { error: e.message, ref: obs.error('pregraph.failed', e) }; state.finished = new Date().toISOString(); })
    .finally(() => { delete state.source; pregraphActive.delete(person.id); });
}
/** A run as its owner sees it: status, counts and the latest events. */
function pregraphView(person, id) {
  const state = pregraphs.get(id);
  if (!state || state.user !== person.id) throw fail(404, 'not_found');
  const { stop: _stop, launch: _launch, source: _source, ...shown } = state;
  return { ...shown, events: state.events.slice(-8) };
}
app.post('/studio-api/pregraph', route(async (req, res) => {
  const person = await personFor(req);
  res.json(await startPregraph(person, req.body || {}));
}));
// Stage 1 measurement, written nowhere: 25-token windows extracted in parallel on text alone (a source or a STUDIO_SAMPLES_DIR name, 2,000 words at most).
app.post('/studio-api/pregraph/sample', route(async (req, res) => {
  const person = await personFor(req);
  // Measurements spend provider budget too: the same allowlist as runs, one at a time per person.
  const ready = providerReady();
  if (!ready.ok) throw fail(503, (ready.missing_key_name || 'provider key') + ' is not set.');
  if (!PREGRAPH_USERS.has(String(person.email || '').toLowerCase())) throw fail(403, 'pregraph_not_allowed');
  if (samplesActive.has(person.id)) throw fail(409, 'sample_already_running');
  const { text, sample } = req.body || {};
  samplesActive.add(person.id);
  try {
    let source = typeof text === 'string' ? text : '';
    if (!source && typeof sample === 'string' && SAMPLES && /^[a-z0-9-]+$/.test(sample)) source = await readFile(path.join(SAMPLES, sample + '.txt'), 'utf8');
    if (!source.trim()) throw fail(400, 'text_required');
    if (source.length > 20000 || source.split(/\s+/).filter(Boolean).length > 2000) throw fail(413, 'source_too_long');
    const stop = new AbortController();
    res.on('close', () => { if (!res.writableEnded) stop.abort(); });
    res.json(await stage1Windows({ text: source, report: () => undefined, record: entry => recordCost({ user: person.id, ...entry }), signal: stop.signal }));
  } finally { samplesActive.delete(person.id); }
}));
app.get('/studio-api/pregraph/:id', route(async (req, res) => {
  res.json(pregraphView(await personFor(req), req.params.id));
}));
app.post('/studio-api/pregraph/:id/approve', route(async (req, res) => {
  const person = await personFor(req);
  const state = pregraphs.get(req.params.id);
  if (!state || state.user !== person.id) throw fail(404, 'not_found');
  if (state.status !== 'awaiting_approval' || !state.launch) throw fail(409, 'not_awaiting_approval');
  withContext({ run: state.id, project: state.project }, () => obs.info('pregraph.approved', {}));
  state.launch();
  res.json({ id: state.id, project: state.project, status: state.status });
}));
app.delete('/studio-api/pregraph/:id', route(async (req, res) => {
  const person = await personFor(req);
  const state = pregraphs.get(req.params.id);
  if (!state || state.user !== person.id) throw fail(404, 'not_found');
  if (state.status === 'awaiting_approval') { state.status = 'declined'; state.finished = new Date().toISOString(); delete state.launch; pregraphActive.delete(person.id); }
  state.stop?.abort();
  res.json({ id: state.id, cancelling: state.status === 'running' });
}));

// Graph Note (directive 55) and Add Source (directive 62): the operations are in studio/skill-ops.mjs, shared with the chat's
// tools (chatCtx); these routes only read the person and the request and call them. Gates, caps and ownership live there.
const skillOps = createSkillOps({ env, dataDir: path.dirname(COSTS), users: PREGRAPH_USERS, maxWords: PREGRAPH_MAX_WORDS, maxChars: PREGRAPH_MAX_CHARS,
  pregraphActive, mcp, livePerson, callWithSession, recordCost, providerReady, callModel, config: CONFIG });
app.post('/studio-api/graph-note/:project/start', route(async (req, res) => {
  res.json(await skillOps.graphNoteStart(await personFor(req), req.params.project));
}));
// Proof only (directive 61, no UI): the Investigator's flags in and out, its queue and its timeline. Read only.
app.get('/studio-api/investigator/:project', route(async (req, res) => {
  res.json(skillOps.investigatorStatus(await personFor(req), req.params.project));
}));
app.get('/studio-api/graph-note/:project', route(async (req, res) => {
  res.json(await skillOps.graphNoteStatus(await personFor(req), req.params.project));
}));
app.post('/studio-api/graph-note/:project/inbox', route(async (req, res) => {
  res.json(await skillOps.graphNoteInbox(await personFor(req), req.params.project, req.body));
}));
app.get('/studio-api/graph-note/:project/receipt/:id', route(async (req, res) => {
  res.json(await skillOps.graphNoteReceipt(await personFor(req), req.params.project, req.params.id));
}));

// Add Source (directive 62): new source on an existing project. The pre-graph runs on the new time points only, then the result
// goes to the project's Graph Note inbox as a source. One run per person (shared with the pregraph); answers at once and runs in
// the background, GET shows its state.
app.post('/studio-api/add-source/:project', route(async (req, res) => {
  res.json(await skillOps.addSourceSuggest(await personFor(req), req.params.project, req.body));
}));
// Step 2 (directive 70b): the person confirms the placement; see skill-ops.mjs.
app.post('/studio-api/add-source/:project/submit', route(async (req, res) => {
  res.json(await skillOps.addSourceSubmit(await personFor(req), req.params.project, req.body));
}));
app.get('/studio-api/add-source/:project', route(async (req, res) => {
  res.json(skillOps.addSourceView(await personFor(req), req.params.project));
}));
app.delete('/studio-api/add-source/:project', route(async (req, res) => {
  res.json(skillOps.addSourceCancel(await personFor(req), req.params.project));
}));

// The chat: Grok with the Studio's own tool registry (studio/tools.mjs). The conversation is kept per person and project
// (studio/store.mjs), so every turn continues the stored one; the page streams it as server-sent events.
const store = createFileStore(path.dirname(COSTS));
const chatBusy = new Map();
/** What the chat's tools run against: this person's services only; startPregraph always waits for their Approve press. */
function chatCtx(person, project) {
  const media = mediaTools(person, mcp);
  return {
    person, project, store,
    ...skillToolCtx(skillOps, person),
    sa: (name, args) => mcp(person, 'sa').then(c => c.call(name, args)),
    morpheus: (native, args) => media.call(native, args),
    startPregraph: async args => {
      const input = args.project_id === undefined ? { name: args.name, text: args.text }
        : args.text === undefined ? { project_id: args.project_id } : { project_id: args.project_id, name: args.name, text: args.text };
      const r = await startPregraph(person, input, { approved: false });
      return { run_id: r.id, project_id: r.project, status: r.status };
    },
    pregraphView: id => pregraphView(person, id),
    readSkill: async (name, offset, length) => {
      try { return readSkillFile(name, offset, length); }
      catch (error) {
        if (error.message !== 'skill_unavailable') throw error;
        return unwrap(await (await mcp(person, 'sdk')).call('get_skill', { name, offset, length }));
      }
    },
    idempotencyKey: () => 'studio_' + randomUUID(),
    requestImage: args => images.request(person.id, args),
    imageStatus: id => images.get(person.id, id),
  };
}

// Chat attachments (studio/attachments.mjs): one raw file per request. Auth runs before any body byte is read.
const attachmentBody = express.raw({ type: () => true, limit: '25mb' });
app.post('/studio-api/attachments',
  async (req, res, next) => { try { req.person = await personFor(req); next(); } catch (error) { res.status(error.status || 500).json({ error: error.message }); } },
  (req, res, next) => attachmentBody(req, res, error => {
    if (!error) return next();
    if (error.type === 'entity.too.large') return res.status(413).json({ error: 'attachment_too_large' });
    res.status(400).json({ error: 'invalid_attachment' });
  }),
  route(async (req, res) => {
    const project = projectParam(String(req.query.project || ''));
    const type = String(req.get('content-type') || '').split(';')[0].trim().toLowerCase();
    const bytes = Buffer.isBuffer(req.body) ? req.body : Buffer.alloc(0);
    setContext({ project });
    const saved = await store.putAttachment(req.person.id, project, { name: req.query.name, type, bytes });
    obs.event('upload.saved', { id: saved.id, kind: saved.kind, type, size: bytes.length, words: saved.words, text_chars: saved.text_chars, convert_error: saved.convert_error }, saved.convert_error ? 'warn' : 'info');
    // An image also goes into Morpheus Wire for linking; a refusal is recorded on the attachment, which stays usable.
    if (saved.kind !== 'image') return res.json(saved);
    const withMedia = await storeAttachmentMedia({ store, user: req.person.id, project, attachment: saved, bytes, type,
      upload: file => uploadMedia(mediaTools(req.person, mcp), project, file) });
    if (withMedia?.media_error) obs.warn('upload.media_failed', { id: saved.id, error: withMedia.media_error });
    res.json(withMedia);
  }));
app.get('/studio-api/attachments/:id', route(async (req, res) => {
  const person = await personFor(req);
  const project = projectParam(String(req.query.project || ''));
  const file = ATTACHMENT_ID.test(req.params.id) ? await store.getAttachment(person.id, project, req.params.id) : null;
  if (!file) throw fail(404, 'attachment_not_found');
  res.set({ 'Content-Type': file.type, 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' });
  res.send(file.bytes);
}));

/** callModel with one model.call line per call (latency, tokens, tool calls asked for); a failure gets a ref the chat shows. */
function loggedModel(call, model) {
  return async args => {
    const started = Date.now();
    try {
      const r = await call(args);
      obs.info('model.call', { provider: 'xai', model, ms: Date.now() - started, prompt_tokens: r.usage?.prompt_tokens, completion_tokens: r.usage?.completion_tokens,
        tools_called: (r.calls || []).filter(Boolean).map(c => c.name) });
      return r;
    } catch (error) {
      if (args.signal?.aborted) { obs.info('model.call', { provider: 'xai', model, ms: Date.now() - started, aborted: true }); throw error; }
      error.ref = obs.error('model.error', error, { provider: 'xai', model, ms: Date.now() - started });
      throw error;
    }
  };
}
app.post('/studio-api/chat', route(async (req, res) => {
  const person = await personFor(req);
  if (!env.XAI_API_KEY) throw fail(503, 'XAI_API_KEY is not set.');
  const body = req.body || {};
  // The legacy {messages} shape is accepted: the stored conversation is the history, so only the last user message counts.
  let text = body.text;
  if (typeof text !== 'string' && Array.isArray(body.messages)) text = [...body.messages].reverse().find(m => m?.role === 'user')?.content;
  if (body.source !== undefined && typeof text !== 'string') text = '';
  // Optional files: ids from POST /studio-api/attachments, each checked for this person and project below.
  const fileIds = body.files ?? [];
  if (!Array.isArray(fileIds) || fileIds.length > 8 || fileIds.some(id => typeof id !== 'string')) throw fail(400, 'invalid_request');
  if (typeof text !== 'string' || (!text.trim() && body.source === undefined && !fileIds.length)) throw fail(400, 'invalid_request');
  if (text.length > 200000) throw fail(413, 'message_too_long');
  const project = projectParam(body.project);
  setContext({ project });
  const files = [];
  for (const id of new Set(fileIds)) {
    const file = ATTACHMENT_ID.test(id) ? await store.getAttachment(person.id, project, id) : null;
    if (!file) throw fail(400, 'attachment_missing');
    files.push({ id, ...file });
  }
  // An attached script (a file or a long paste) is stored exactly as sent; the chat gets a note, the tools get the text.
  const attachment = body.source !== undefined ? await store.putSource(person.id, project, body.source) : null;
  text = text.trim() || (attachment ? 'Here is my script.' : files.length ? 'Here are my files.' : text);
  const key = person.id + ':' + project;
  if (chatBusy.has(key)) throw fail(409, 'chat_busy');
  const stop = new AbortController();
  chatBusy.set(key, stop);
  try {
    res.set({ 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' });
    res.flushHeaders();
    // The page leaving ends the turn: no more model or tool calls for a reply nobody will read.
    res.on('close', () => { if (!res.writableEnded) stop.abort(); });
    const send = (event, data) => { if (!stop.signal.aborted) res.write('event: ' + event + '\ndata: ' + JSON.stringify(data) + '\n\n'); };
    const turnStarted = Date.now();
    obs.info('chat.turn', { phase: 'start', chars: text.length, files: files.map(f => ({ kind: f.kind, type: f.type, size: f.size ?? f.bytes?.length })), attachment: attachment ? { words: attachment.words } : null, model: XAI_MODEL });
    const out = await runChatTurn({
      person, project, text, attachment, files, store, ctx: chatCtx(person, project), send, signal: stop.signal, model: XAI_MODEL,
      callModel: loggedModel(xaiCaller({ url: XAI_URL, key: env.XAI_API_KEY, model: XAI_MODEL }), XAI_MODEL),
      record: entry => recordCost({ user: person.id, ...entry }),
    });
    obs.info('chat.turn', { phase: 'end', turns: out.turns, aborted: out.aborted, ms: Date.now() - turnStarted });
    send('done', {});
    if (!stop.signal.aborted) res.end();
  } finally { chatBusy.delete(key); }
}));
app.get('/studio-api/chat', route(async (req, res) => {
  const person = await personFor(req);
  const project = projectParam(String(req.query.project || ''));
  const entries = await store.readChat(person.id, project);
  res.json({ messages: transcript(entries, { runStatus: id => pregraphs.get(id)?.user === person.id ? pregraphs.get(id).status : null }) });
}));
app.delete('/studio-api/chat', route(async (req, res) => {
  const person = await personFor(req);
  await store.clearChat(person.id, projectParam(String(req.query.project || '')));
  res.json({ ok: true });
}));

// Projects: Story Atom's list merged with the Studio's display names and archive flags.
const listProjects = person => listMerged(chatCtx(person, null));
const findProject = async (person, id) => {
  const found = (await listProjects(person)).find(p => p.project_id === projectParam(id));
  if (!found) throw fail(404, 'not_found');
  return found;
};
app.get('/studio-api/projects', route(async (req, res) => {
  res.json({ projects: await listProjects(await personFor(req)) });
}));
app.post('/studio-api/projects', route(async (req, res) => {
  const person = await personFor(req);
  const name = typeof req.body?.name === 'string' ? req.body.name.trim() : '';
  if (!name || name.length > 120) throw fail(400, 'invalid_name');
  const made = unwrap(await chatCtx(person, null).sa('story_atom_projects', { action: 'create', name }));
  if (!made?.project_id) throw fail(502, 'create_failed');
  await store.setProject(person.id, made.project_id, { created_at: new Date().toISOString() }).catch(error => obs.warn('store.write_failed', { project: made.project_id, error: error.message }));
  res.json({ project_id: made.project_id, name: made.name ?? name });
}));
app.get('/studio-api/projects/:id', route(async (req, res) => {
  res.json(await findProject(await personFor(req), req.params.id));
}));
app.patch('/studio-api/projects/:id', route(async (req, res) => {
  const person = await personFor(req);
  await findProject(person, req.params.id);
  const patch = {};
  if (req.body && 'name' in req.body) patch.name = req.body.name;
  if (req.body && 'archived' in req.body) patch.archived = req.body.archived;
  await store.setProject(person.id, req.params.id, patch);
  res.json(await findProject(person, req.params.id));
}));
app.post('/studio-api/projects/:id/opened', route(async (req, res) => {
  const person = await personFor(req);
  await findProject(person, req.params.id);
  const opened_at = new Date().toISOString();
  await store.setProject(person.id, req.params.id, { opened_at });
  res.json({ opened_at });
}));
// A project's cover as a short-lived link: the first https url in the media delivery answer, kept 240 s per person and media.
const coverCache = new Map();
const firstHttps = value => {
  if (typeof value === 'string') return /^https:\/\//.test(value) ? value : null;
  if (value && typeof value === 'object') for (const v of Object.values(value)) { const hit = firstHttps(v); if (hit) return hit; }
  return null;
};
app.get('/studio-api/projects/:id/cover', route(async (req, res) => {
  const person = await personFor(req);
  try {
    const project = await findProject(person, req.params.id);
    if (!project.cover_media_id) return res.json({ url: null });
    const key = person.id + ':' + project.cover_media_id;
    const held = coverCache.get(key);
    if (held && held.until > Date.now()) return res.json({ url: held.url });
    const result = await mediaTools(person, mcp).call('get_media_delivery', { project_id: project.project_id, media_id: project.cover_media_id });
    const url = firstHttps(result?.structuredContent) || firstHttps(result?._meta);
    if (url) coverCache.set(key, { url, until: Date.now() + 240000 });
    res.json({ url: url || null });
  } catch (error) { obs.warn('cover.failed', { error: error.message, status: error.status }); if (!res.headersSent) res.json({ url: null }); }
}));

registerComic(app, { personFor, mcp, recordCost, route, fail, env, store });
// Phase 6 video editor: /studio-api/editor/* (studio/editor/routes.mjs; contract logs/p6-editor-contract.md). Data under .data/editor.
registerEditor(app, { personFor, mcp, recordCost, route, fail, env, dataDir: path.dirname(COSTS) });

// ---------------------------------------------------------------- Phase 5: wallet, Higgsfield, spend approval, images
// Dev wallet: an append-only ledger per person (studio/wallet.mjs, .data/wallet). Test credits only; no payment provider.
const DATA = path.dirname(COSTS);
const wallet = createFileWallet(DATA);
const prefs = createPrefs(DATA);
app.get('/studio-api/wallet', route(async (req, res) => {
  const person = await personFor(req);
  const s = await wallet.summary(person.id);
  res.json({ balance: s.balance, available: s.available, held: s.held, entries: s.entries.map(({ seq, at, type, label, amount, hold_id }) => ({ seq, at, type, label, amount, ...(hold_id ? { hold_id } : {}) })), requested_at: await wallet.lastRequest(person.id) });
}));
app.post('/studio-api/wallet/request', route(async (req, res) => {
  const person = await personFor(req);
  res.json(await wallet.requestCredits(person.id));
}));

// Higgsfield connection: Morpheus Wire owns the person's OAuth connection (/providers/*); the Studio only reads its
// status and starts its sign-in, as the person (their cloud token), from the homepage origin Morpheus allows.
async function providersCall(person, method, pathname) {
  const r = await fetch(SERVICES.mw.replace(/\/+$/, '') + '/providers' + pathname, {
    method, signal: AbortSignal.timeout(20000),
    headers: { Authorization: 'Bearer ' + await cloudToken(person), Origin: HOMEPAGE, ...traceHeaders(), ...(method === 'POST' ? { 'Content-Type': 'application/json' } : {}) },
    ...(method === 'POST' ? { body: '{}' } : {}),
  });
  const data = await r.json().catch(() => ({}));
  // Morpheus's own failure is reported as unavailable (502), never as the person's session ending (401).
  if (!r.ok) { obs.warn('provider.status', { service: 'mw', method, path: '/providers' + pathname, status: r.status, why: data.error, service_ref: data.ref }); throw fail(502, 'providers_unavailable'); }
  return data;
}
const higgsfieldStatus = async person => {
  const [list, pref] = await Promise.all([providersCall(person, 'GET', '/connections'), prefs.get(person.id)]);
  const hf = (list.providers || []).find(p => p.id === 'higgsfield');
  return { configured: Boolean(list.configured && hf), connected: Boolean(hf?.connection), available: true, use_subscription: pref.use_subscription };
};
// Status reads degrade to "unavailable" (200) when Morpheus /providers is down, so the page load logs no 502.
const higgsfieldStatusSafe = async person => {
  try { return await higgsfieldStatus(person); } catch (e) {
    if (e?.status !== 502 || e?.message !== 'providers_unavailable') throw e;
    const pref = await prefs.get(person.id);
    return { configured: false, connected: false, available: false, use_subscription: pref.use_subscription };
  }
};
app.get('/studio-api/higgsfield', route(async (req, res) => { res.json(await higgsfieldStatusSafe(await personFor(req))); }));
app.post('/studio-api/higgsfield/connect', route(async (req, res) => {
  const person = await personFor(req);
  const { url } = await providersCall(person, 'POST', '/higgsfield/start');
  if (typeof url !== 'string' || !/^https:\/\//.test(url)) throw fail(502, 'connect_unavailable');
  res.json({ url });
}));
app.post('/studio-api/higgsfield/preference', route(async (req, res) => {
  const person = await personFor(req);
  await prefs.set(person.id, { use_subscription: req.body?.use_subscription });
  res.json(await higgsfieldStatusSafe(person));
}));

// Wave spend approval (studio/waves.mjs): the press ticket is minted and kept here, keyed by person + wave, and pressed
// only from the person's own click on the chat card. The chat model has no path to these routes.
const waves = createWaveApprovals({ call: (person, name, args) => mcp(person, 'sdk').then(c => c.call(name, args)) });
app.post('/studio-api/waves/preview', route(async (req, res) => {
  res.json(await waves.preview(await personFor(req), req.body || {}));
}));
app.post('/studio-api/waves/approve', route(async (req, res) => {
  const person = await personFor(req);
  const started = Date.now();
  const out = await waves.approve(person, req.body || {});
  await recordCost({ kind: 'approval', user: person.id, wave_id: out.wave_id, outcome: out.outcome, estimate_credits: out.estimate_credits, ms: Date.now() - started });
  res.json(out);
}));

// Chat images (studio/images.mjs): GPT Image 2.5 Flare on the Studio's Higgsfield key, held and settled in the wallet.
// The chat only creates a pending request; hold and submit happen on the person's Approve press.
const resolveRefs = async (person, project, ids) => Promise.all(ids.map(async media_id => {
  const result = await mediaTools(person, mcp).call('get_media_delivery', { project_id: project, media_id });
  const url = result?._meta?.delivery_url || firstHttps(result?.structuredContent) || firstHttps(result?._meta);
  if (!url) throw fail(502, 'reference_unavailable');
  return url;
}));
const images = createImages({
  dir: DATA, wallet, resolveRefs, record: entry => recordCost(entry),
  upload: (person, project, file) => uploadMedia(mediaTools(person, mcp), project, file),
  higgsfield: higgsfieldClient({ key: env.HIGGSFIELD_API_KEY }), reserve: Number(env.STUDIO_IMAGE_RESERVE) || 5,
});
app.get('/studio-api/images/:id', route(async (req, res) => {
  res.json(await images.get((await personFor(req)).id, req.params.id));
}));
app.post('/studio-api/images/:id/approve', route(async (req, res) => {
  const person = await personFor(req);
  if (!env.HIGGSFIELD_API_KEY) throw fail(503, 'images_unavailable');
  res.json(await images.approve(person.id, req.params.id, { person: livePerson(person) }));
}));
app.post('/studio-api/images/:id/decline', route(async (req, res) => {
  res.json(await images.decline((await personFor(req)).id, req.params.id));
}));
app.get('/studio-api/images/:id/file', route(async (req, res) => {
  const file = await images.filePath((await personFor(req)).id, req.params.id);
  await sendImageFile(res, file);
}));

// ---------------------------------------------------------------- Observability: browser reports, owner debug view
// The page posts its own failures (page errors, unhandled rejections, failed calls) here; they are logged as svc 'web' in
// the failing call's trace. Signed-in is optional (an error can happen before sign-in); bounded by size and per-address rate.
const CLIENT_KINDS = new Set(['page_error', 'unhandled_rejection', 'fetch_failed', 'render_error']);
// Per address 60 a minute (checked first, so refused reports never use the shared budget), and 600 a minute in all.
const clientRate = new Map(), clientAll = { n: 0, until: 0 };
app.post('/studio-api/client-log', async (req, res) => {
  const key = req.ip || 'ip', now = Date.now();
  if (clientRate.size > 5000) { for (const [k, v] of clientRate) if (now > v.until) clientRate.delete(k); }
  if (clientRate.size > 5000) clientRate.delete(clientRate.keys().next().value); // oldest address first
  const c = clientRate.get(key) || { n: 0, until: now + 60000 };
  if (now > c.until) { c.n = 0; c.until = now + 60000; }
  c.n++; clientRate.set(key, c);
  if (c.n > 60) return res.status(429).json({ error: 'rate_limited' });
  if (now > clientAll.until) { clientAll.n = 0; clientAll.until = now + 60000; }
  if (++clientAll.n > 600) return res.status(429).json({ error: 'rate_limited' });
  const b = req.body && typeof req.body === 'object' ? req.body : {};
  if (!CLIENT_KINDS.has(b.kind)) return res.status(400).json({ error: 'invalid_request' });
  let user = null;
  if (req.get('authorization')) { try { user = (await personFor(req)).id; } catch { /* reported anyway, without a person */ } }
  const str = (v, n) => typeof v === 'string' ? v.slice(0, n) : undefined;
  const project = typeof b.project === 'string' && /^project_[a-z0-9_]{1,160}$/.test(b.project) ? b.project : undefined;
  const fields = { svc: 'web', kind: b.kind, error: str(b.message, 500), where: str(b.where, 200), path: str(b.path, 200), status: Number.isInteger(b.status) ? b.status : undefined,
    service_ref: typeof b.ref === 'string' && /^E-[0-9A-Z]{6}$/.test(b.ref) ? b.ref : undefined, reporter_trace: validTrace(req.get('x-morpheus-trace')) || undefined };
  const ref = withContext({ trace: validTrace(b.trace) || undefined, ...(user ? { user } : {}), ...(project ? { project } : {}) }, () => obs.error('client.' + b.kind, null, fields));
  res.json({ ok: true, ref });
});

// Owner-only (STUDIO_DEBUG_USERS emails, default the pregraph allowlist): the last 50 errors for one project, newest first.
// Anyone else gets 404, the same answer as a route that does not exist.
const DEBUG_USERS = new Set(String(env.STUDIO_DEBUG_USERS || env.STUDIO_PREGRAPH_USERS || '').split(',').map(e => e.trim().toLowerCase()).filter(Boolean));
app.get('/studio-api/debug/errors', route(async (req, res) => {
  const person = await personFor(req);
  if (!DEBUG_USERS.has(String(person.email || '').toLowerCase())) throw fail(404, 'not_found');
  const project = projectParam(String(req.query.project || ''));
  const errors = readRecent(r => (r.lvl === 'error' || (r.ref && r.lvl === 'warn')) && r.project === project && r.user === person.id, { max: 50 })
    .map(r => ({ ts: r.ts, ref: r.ref ?? null, svc: r.svc, ev: r.ev, lvl: r.lvl, error: r.error ?? r.detail ?? null, code: r.code ?? null, status: r.status ?? null,
      tool: r.tool ?? null, path: r.path ?? null, trace: r.trace ?? null, step: r.step ?? null, run: r.run ?? null }));
  res.json({ errors });
}));

app.listen(PORT, () => {
  console.log(JSON.stringify({ studio: 'listening', port: PORT, homepage: HOMEPAGE, model: XAI_MODEL }));
  obs.info('service.start', { port: PORT, model: XAI_MODEL, log: obs.file });
});
