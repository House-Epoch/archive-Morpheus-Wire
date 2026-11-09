// STORY ATOM SERVICE - one HTTP handler over one store:
//   POST /mcp                                      MCP (streamable HTTP, JSON responses); tools/call needs the shared token
//   GET  /.well-known/oauth-protected-resource     points the connector at web-home, the OAuth surface (DEPLOYMENT v0.2)
//   *    /internal/*                               private handoffs (SERVICE_TOKEN + X-User-Id), see sa/internal.mjs;
//                                                  in a local dev-mode run the dev internal token instead (sa/dev-link.mjs)
//   GET  /health
// State lives only in the store (Supabase sa_* in production). The old filesystem run store is not on this path.
import { createSdkBridge } from './sdk/bridge.mjs';
import { navigatorModule, NAVIGATOR_PATH } from './sdk/navigator-module.mjs';
import { randomUUID } from 'node:crypto';
import { TOOLS, callTool, SKILL, REINFORCEMENT, hostTools, hostRefuses } from './sa/tools.mjs';
import { handleInternal } from './sa/internal.mjs';
import { verifyToken, bearerOf, SCOPES } from './sa/auth.mjs';
import { morpheusClient } from './sa/morpheus.mjs';
import { ticketSecret } from './sa/presses.mjs';
import { readableUploadError } from './upload.mjs';
import { putReservedSource, getReservedSource } from './sa/sources.mjs';
import { linkToken } from './sa/dev-link.mjs';
import { devOpen, devRequestAllowed } from './sa/dev-local.mjs';

const MAX_BODY = 1024 * 1024;
const ERROR_STAGES = [
  [/^(CHOOSE_ONE_SOURCE|MISSING_SOURCE|NO_SUCH_SOURCE|SOURCE_PATH_DISABLED)$/, 'source-selection'],
  [/^(INVALID_FILE_URL|FILE_URL_NOT_ALLOWED|FILE_HOST_UNAVAILABLE|FILE_DOWNLOAD_TIMEOUT|FILE_DOWNLOAD_FAILED|FILE_TOO_LARGE)$/, 'download'],
  [/^(INVALID_FILE|EMPTY_FILE|UNSUPPORTED_FILE_TYPE|FILE_TYPE_MISMATCH|UNSUPPORTED_FILE_ENCODING|PDF_TOO_MANY_PAGES|DOCUMENT_TEXT_TOO_LARGE|PDF_NO_EXTRACTABLE_TEXT|PDF_PARSE_FAILED|DOCX_PARSE_FAILED|EMPTY_SOURCE)$/, 'extract'],
  [/^NO_SUCH_/, 'lookup'],
  [/^(UNAUTHORIZED|FORBIDDEN_SCOPE)$/, 'auth'],
  [/^(UNKNOWN_TOOL|UNKNOWN_ACTION|WINDOW_FLOW_RETIRED)$/, 'dispatch'],
  [/^MORPHEUS_/, 'handoff'],
  [/^PRESS_/, 'press'],
];
const MESSAGES = {
  NO_SUCH_PROJECT: 'That project was not found among your projects. List them with story_atom_projects.',
  NO_SUCH_WORKSPACE: 'That workspace was not found in this project.', NO_SUCH_NODE: 'That node was not found; search with story_atom_find.',
  NO_SUCH_TIME_POINT: 'That time point does not exist in this project.', NO_SUCH_RUN: 'That run was not found among your runs.',
  WINDOW_FLOW_RETIRED: 'The window loop (story_atom_next / story_atom_submit) is not available to this host. Build the graph with story_atom_pregraph_start {project_id}, then poll story_atom_run {run}.',
  UNAUTHORIZED: 'Sign in to Story Atom first.', FORBIDDEN_SCOPE: 'This connection is not allowed to change projects.',
  MORPHEUS_UNAVAILABLE: 'Morpheus Wire could not be reached. Read the saved outcome before retrying any approval or provider operation.',
  MORPHEUS_TIMEOUT: 'Morpheus Wire did not answer in time and may still be working. Read the saved outcome (the wave, job or approval) before retrying; a retry can plan the same work twice.',
  MORPHEUS_NOT_CONFIGURED: 'Morpheus Wire is not connected to this Story Atom service.',
  MORPHEUS_REJECTED: 'Morpheus Wire refused this handoff. Read saved approval/job state before deciding whether another action is safe.',
  PRESS_NOT_FROM_WIDGET: 'Only the person can press this, in the widget. Show the widget instead.',
  PRESS_REQUIRED: 'This widget action needs a real person press. A saved wave also supports the separate story_atom_approval contextual chat/voice confirmation flow.',
};
const code = e => (typeof e?.message === 'string' && /^[A-Z][A-Z0-9_]*$/.test(e.message) ? e.message : 'INTERNAL_ERROR');
const stage = c => (ERROR_STAGES.find(([re]) => re.test(c)) || [null, 'internal'])[1];
const human = (c, e) => MESSAGES[c] || (stage(c) === 'internal' && c !== 'INTERNAL_ERROR' ? c.toLowerCase().replace(/_/g, ' ') + (e?.problems ? ': ' + e.problems.join('; ') : '') : readableUploadError(e));
const WRITE_TOOLS = new Set(TOOLS.filter(t => !t.annotations.readOnlyHint).map(t => t.name));

const cors = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*', 'Access-Control-Allow-Methods': 'GET,POST,DELETE,OPTIONS', 'Access-Control-Expose-Headers': 'Mcp-Session-Id, WWW-Authenticate' };
const readBody = req => new Promise(resolve => {
  let s = '', size = 0, over = false;
  req.on('data', d => { size += d.length; if (size > MAX_BODY) over = true; else s += d; });
  req.on('end', () => { if (over) return resolve({ error: 'too_large' }); try { resolve({ value: s ? JSON.parse(s) : {} }); } catch { resolve({ error: 'parse' }); } });
  req.on('error', () => resolve({ error: 'parse' }));
});
const send = (res, status, obj, h = {}) => { res.writeHead(status, { 'Content-Type': 'application/json', ...cors, ...h }); res.end(obj === undefined ? '' : JSON.stringify(obj)); };
const readRawBytes = req => new Promise(resolve => {
  const chunks = []; let size = 0, over = false;
  req.on('data', d => { size += d.length; if (size > MAX_BODY * 8) over = true; else chunks.push(Buffer.from(d)); });
  req.on('end', () => resolve(over ? { error: 'too_large' } : { bytes: Buffer.concat(chunks) }));
  req.on('error', () => resolve({ error: 'parse' }));
});

// Local development (SA_DEV_USER set, no SERVICE_TOKEN) with no SA_PUBLIC_URL: the service names itself
// http://localhost:<port>, so open_workspace issues a Graph stream on this port. Any other env is returned unchanged.
export function withDevDefaults(env, port) {
  if (!env.SA_DEV_USER || env.SERVICE_TOKEN || env.SA_PUBLIC_URL) return env;
  return { ...env, SA_PUBLIC_URL: `http://localhost:${port}` };
}

/**
 * createApp({store, env, morpheus, deps, log}) → (req, res) handler.
 * env: SERVICE_TOKEN, SA_PUBLIC_URL, WEB_HOME_URL (the OAuth authorization server), SA_DEV_USER and SA_DEV_INTERNAL_TOKEN (local only).
 * The internal link (inbound /internal/*, outbound to MW_INTERNAL_URL) uses linkToken(env): SERVICE_TOKEN, or in a local
 * dev-mode run the dev internal token (refused anywhere else, sa/dev-link.mjs).
 */
export function createApp({ store, env = process.env, morpheus = morpheusClient({ url: env.MW_INTERNAL_URL, serviceToken: linkToken(env) }), deps = {}, log = rec => console.error(JSON.stringify(rec)) }) {
  const internalToken = linkToken(env);
  const hostOf = new Map();
  const pressSecret = ticketSecret(env);
  const sdkBridge = createSdkBridge({store,env,morpheus,deps,pressSecret,log});
  const navigator = navigatorModule({ dir: deps.navigatorDir, headers: cors });
  if (store.commit) store.onCommit = () => sdkBridge.stream.notify();
  const publicUrl = (env.SA_PUBLIC_URL || '').replace(/\/+$/, '');
  const metadataUrl = (publicUrl || '') + '/.well-known/oauth-protected-resource';
  const challenge = { 'WWW-Authenticate': `Bearer resource_metadata="${metadataUrl}"` };

  async function identify(req) {
    const token = bearerOf(req.headers.authorization);
    if (!token) return env.SA_DEV_USER && !env.SERVICE_TOKEN ? { user_id: env.SA_DEV_USER, scopes: [...SCOPES], dev: true } : null;
    const v = await verifyToken(store, token);
    return v.active ? v : null;
  }

  async function observe(rec) {
    try { await store.insert('sh_observations', { service: 'story_atom', ok: rec.ok, tool: rec.tool, user_id: rec.user_id ?? null, project_id: rec.project_id ?? null,
      args_size: rec.args_size, latency_ms: rec.latency_ms, error_code: rec.error_code ?? null, host: rec.host ?? null, oauth_step: rec.oauth_step ?? null, canary: false }); }
    catch { /* observing must never break a call */ }
  }

  async function rpc(m, sid, cid, who) {
    if (m.method === 'initialize') {
      const c = m.params?.clientInfo;
      if (c?.name) hostOf.set(sid, String(c.name).toLowerCase().slice(0, 40));
      return { protocolVersion: m.params?.protocolVersion || '2025-06-18', capabilities: { tools: {} }, serverInfo: { name: 'story-atom', version: '0.3.0' },
        instructions: 'You are connected to Story Atom. Follow the OPERATOR FLOW below exactly: style reference first, then cover, cast images, storyboards, director board, clips, assembly. Ingest with story_atom_start, begin with story_atom_projects, graph with story_atom_pregraph_start.\n\n' + SKILL() + '\n\n' + REINFORCEMENT };
    }
    if (m.method === 'tools/list') return { tools: hostTools(hostOf.get(sid)) };
    if (m.method === 'ping') return {};
    if (m.method === 'tools/call') {
      const name = m.params?.name, args = m.params?.arguments || {}, t0 = Date.now();
      const base = { tool: name, user_id: who?.user_id, project_id: typeof args.project_id === 'string' ? args.project_id : null, host: hostOf.get(sid) ?? null,
        args_size: Buffer.byteLength(JSON.stringify(args)) };
      try {
        // The window loop is retired for outside hosts (a known, non-Studio host); an unknown host passes so a lost session never locks the Studio out.
        if (hostRefuses(hostOf.get(sid), name)) throw new Error('WINDOW_FLOW_RETIRED');
        if (WRITE_TOOLS.has(name) && !who.scopes.includes('projects:write')) throw new Error('FORBIDDEN_SCOPE');
        const run = () => callTool({ store, morpheus, deps, pressSecret,scopes:who.scopes }, who.user_id, name, args);
        // Only an owner's write runs as a transaction (loading the project's copy); anyone else goes straight to run(), which rejects them as before.
        const lifecycle = name === 'story_atom_projects' && ['delete','delete_preview','delete_begin','delete_commit','delete_abort'].includes(args.action);
        const txable = !lifecycle && !!store.transaction && WRITE_TOOLS.has(name) && typeof args.project_id === 'string';
        const owner = txable && !!store.ownerOf && (await store.ownerOf(args.project_id)) === who.user_id;
        const out = owner ? await store.transaction(args.project_id, run) : await run();
        if(WRITE_TOOLS.has(name))sdkBridge.stream.notify();
        await observe({ ...base, ok: true, latency_ms: Date.now() - t0 });
        // _meta is widget-only (HOST CONTRACT §5): the widget ticket rides there, never in the model's text or structuredContent
        const { _meta, ...r } = typeof out === 'object' && out ? out : { text: out };
        const text = typeof out === 'string' ? out : out?.content_text || JSON.stringify(r);
        return { content: [{ type: 'text', text }, { type: 'text', text: REINFORCEMENT }], ...(typeof out === 'object' && out ? { structuredContent: r } : {}), ...(_meta ? { _meta } : {}) };
      } catch (e) {
        const c = code(e);
        await observe({ ...base, ok: false, latency_ms: Date.now() - t0, error_code: c });
        log({ at: new Date().toISOString(), cid, tool: name, stage: stage(c), code: c, ...(c === 'INTERNAL_ERROR' && env.SA_LOG_STACKS ? { stack: String(e?.stack||e).split('\n').slice(0,12).join(' | ') } : {}) });   // never the arguments
        return { isError: true, content: [{ type: 'text', text: human(c, e) }], structuredContent: { code: c, stage: stage(c), cid, ...(e.problems ? { problems: e.problems } : {}) } };
      }
    }
    throw Object.assign(new Error('method not found'), { code: -32601 });
  }

  return async function handler(req, res) {
    const path = new URL(req.url, 'http://x').pathname;
    // Tokenless local dev answers this machine only (sa/dev-local.mjs); a hosted service never takes this path.
    if (devOpen(env) && !devRequestAllowed(req)) return send(res, 403, { error: 'DEV_LOCAL_ONLY' });
    if (req.method === 'OPTIONS') return send(res, 204);
    try {
      if(path === '/sdk/graph-stream' && req.method === 'GET')return await sdkBridge.stream.handle(req,res);
      // The Graph Navigator module and stylesheet a host page imports (service/sdk/navigator-module.mjs).
      if (path.startsWith(NAVIGATOR_PATH) && (req.method === 'GET' || req.method === 'HEAD')) return await navigator(req, res, path);
      if (path.startsWith('/upload/')) {
        const token = path.slice('/upload/'.length);
        if (req.method === 'PUT' || req.method === 'POST') {
          const raw = await readRawBytes(req);
          if (raw.error) return send(res, 400, { error: raw.error });
          const ct = String(req.headers['content-type'] || '').toLowerCase();
          let payload = { bytes: raw.bytes, mime_type: ct || null };
          if (ct.includes('application/json')) {
            try {
              const parsed = JSON.parse(raw.bytes.toString('utf8'));
              if (parsed && typeof parsed === 'object' && typeof parsed.text === 'string') {
                payload = { text: parsed.text, file_name: parsed.file_name || null, mime_type: 'text/plain' };
              }
            } catch { /* treat as raw bytes */ }
          }
          try { return send(res, 200, await putReservedSource(token, payload)); }
          catch (e) { return send(res, 404, { error: e.message || 'UPLOAD_FAILED' }); }
        }
        if (req.method === 'GET') {
          const rec = await getReservedSource(token);
          if (!rec) return send(res, 404, { error: 'NO_SUCH_UPLOAD_RESERVATION' });
          const bodyBuf = rec.bytes ?? Buffer.from(rec.text || '', 'utf8');
          res.writeHead(200, { 'Content-Type': rec.mime_type || 'text/plain; charset=utf-8', ...cors });
          res.end(bodyBuf);
          return;
        }
      }
      if (path === '/internal/sdk/mcp' && req.method === 'POST') {
        const b = await readBody(req);
        if (b.error) return send(res, 400, {error:'invalid_request'});
        const out = await sdkBridge(req.headers,b.value);
        return send(res,out.status,out.body);
      }
      if (path.startsWith('/internal/')) {
        const b = req.method === 'POST' ? await readBody(req) : { value: null };
        if (b.error) return send(res, 400, { error: 'invalid_request' });
        const headers = { authorization: req.headers.authorization, 'x-user-id': req.headers['x-user-id'] };
        const out = await handleInternal({ store, serviceToken: internalToken, deps }, { method: req.method, path, headers, body: b.value });
        return send(res, out.status, out.body);
      }
      if (path === '/.well-known/oauth-protected-resource' || path === '/.well-known/oauth-protected-resource/mcp')
        return send(res, 200, { resource: (publicUrl || '') + '/mcp', authorization_servers: env.WEB_HOME_URL ? [env.WEB_HOME_URL.replace(/\/+$/, '')] : [],
          scopes_supported: [...SCOPES], bearer_methods_supported: ['header'], resource_name: 'Story Atom' });
      if (path === '/mcp' && req.method === 'POST') {
        const b = await readBody(req);
        if (b.error) return send(res, 400, { jsonrpc: '2.0', error: { code: -32700, message: 'parse error' }, id: null });
        const msg = b.value, list = Array.isArray(msg) ? msg : [msg];
        const who = await identify(req);
        // OAuth: an unauthenticated tool call answers 401 + WWW-Authenticate so the host starts sign-in at web-home
        if (!who && list.some(m => m?.method === 'tools/call')) return send(res, 401, { jsonrpc: '2.0', error: { code: -32001, message: 'Sign in to Story Atom.' }, id: list[0]?.id ?? null }, challenge);
        let sid = req.headers['mcp-session-id'];
        if (list.some(m => m?.method === 'initialize')) sid = 'session_' + randomUUID().replace(/-/g, '');
        const cid = req.headers['x-request-id'] || randomUUID();
        const out = [];
        for (const m of list.filter(m => m && m.id !== undefined)) {
          try { out.push({ jsonrpc: '2.0', id: m.id, result: await rpc(m, sid, cid, who) }); }
          catch (e) { out.push({ jsonrpc: '2.0', id: m.id, error: { code: e.code || -32603, message: e.code ? e.message : 'internal error', data: { cid } } }); }
        }
        const h = sid ? { 'Mcp-Session-Id': sid } : {};
        if (!out.length) return send(res, 202, undefined, h);
        return send(res, 200, Array.isArray(msg) ? out : out[0], h);
      }
      if (path === '/mcp' && req.method === 'GET') return send(res, 405, { error: 'POST only' });
      if (path === '/mcp' && req.method === 'DELETE') return send(res, 200, {});
      if (path === '/' || path === '/health') return send(res, 200, { service: 'story-atom', mcp: '/mcp', store: store.kind });
      send(res, 404, { error: 'not_found' });
    } catch {
      send(res, 500, { error: 'unavailable' });
    }
  };
}
