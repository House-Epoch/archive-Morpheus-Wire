// STORY ATOM SERVICE - one HTTP handler over one store:
//   POST /mcp                                      MCP (streamable HTTP, JSON responses); tools/call needs the shared token
//   GET  /.well-known/oauth-protected-resource     points the connector at web-home, the OAuth surface (DEPLOYMENT v0.2)
//   *    /internal/*                               private handoffs (SERVICE_TOKEN + X-User-Id), see sa/internal.mjs
//   GET  /health
// State lives only in the store (Supabase sa_* in production). The old filesystem run store is not on this path.
import { createSdkBridge } from './sdk/bridge.mjs';
import { randomUUID } from 'node:crypto';
import { TOOLS, callTool, SKILL, REINFORCEMENT } from './sa/tools.mjs';
import { handleInternal } from './sa/internal.mjs';
import { verifyToken, bearerOf, inactiveReason, SCOPES } from './sa/auth.mjs';
import { morpheusClient } from './sa/morpheus.mjs';
import { ticketSecret } from './sa/presses.mjs';
import { readableUploadError } from './upload.mjs';
import { createObs, setContext } from './obs.mjs';
import { getObs, setObs, defaultLogDir } from './obs-instance.mjs';
import { codeOf, stageOf } from './sa/errors.mjs';

const MAX_BODY = 1024 * 1024;
const MESSAGES = {
  NO_SUCH_PROJECT: 'That project was not found among your projects. List them with story_atom_projects.',
  NO_SUCH_WORKSPACE: 'That workspace was not found in this project.', NO_SUCH_NODE: 'That node was not found; search with story_atom_find.',
  NO_SUCH_TIME_POINT: 'That time point does not exist in this project.', NO_SUCH_RUN: 'That run was not found among your runs.',
  UNAUTHORIZED: 'Sign in to Story Atom first.', FORBIDDEN_SCOPE: 'This connection is not allowed to change projects.',
  MORPHEUS_UNAVAILABLE: 'Morpheus Wire could not be reached. Read the saved outcome before retrying any approval or provider operation.',
  MORPHEUS_NOT_CONFIGURED: 'Morpheus Wire is not connected to this Story Atom service.',
  MORPHEUS_REJECTED: 'Morpheus Wire refused this handoff. Read saved approval/job state before deciding whether another action is safe.',
  PRESS_NOT_FROM_WIDGET: 'Only the person can press this, in the widget. Show the widget instead.',
  PRESS_REQUIRED: 'This widget action needs a real person press. A saved wave also supports the separate story_atom_approval contextual chat/voice confirmation flow.',
};
const code = codeOf;
const stage = stageOf;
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

/**
 * createApp({store, env, morpheus, deps, log}) → (req, res) handler.
 * env: SERVICE_TOKEN, SA_PUBLIC_URL, WEB_HOME_URL (the OAuth authorization server), SA_DEV_USER (local only).
 */
export function createApp({ store, env = process.env, morpheus = morpheusClient({ url: env.MW_INTERNAL_URL, serviceToken: env.SERVICE_TOKEN }), deps = {}, log = rec => console.error(JSON.stringify(rec)),
  obs = createObs({ service: 'sa', dir: defaultLogDir() }) }) {
  setObs(obs);   // the one logger for this app; modules reach it through getObs()
  const hostOf = new Map();
  const pressSecret = ticketSecret(env);
  const sdkBridge = createSdkBridge({store,env,morpheus,deps,pressSecret});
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
        instructions: 'You are connected to Story Atom. Follow this skill exactly. Begin with story_atom_projects or story_atom_start.\n\n' + SKILL() + '\n\n' + REINFORCEMENT };
    }
    if (m.method === 'tools/list') return { tools: TOOLS };
    if (m.method === 'ping') return {};
    if (m.method === 'tools/call') {
      const name = m.params?.name, args = m.params?.arguments || {}, t0 = Date.now();
      if (typeof args.project_id === 'string') setContext({ project: args.project_id });
      const base = { tool: name, user_id: who?.user_id, project_id: typeof args.project_id === 'string' ? args.project_id : null, host: hostOf.get(sid) ?? null,
        args_size: Buffer.byteLength(JSON.stringify(args)) };
      try {
        if (WRITE_TOOLS.has(name) && !who.scopes.includes('projects:write')) throw new Error('FORBIDDEN_SCOPE');
        const run = () => callTool({ store, morpheus, deps, pressSecret,scopes:who.scopes }, who.user_id, name, args);
        // Only an owner's write runs as a transaction (loading the project's copy); anyone else goes straight to run(), which rejects them as before.
        const txable = !!store.transaction && WRITE_TOOLS.has(name) && typeof args.project_id === 'string';
        const owner = txable && !!store.ownerOf && (await store.ownerOf(args.project_id)) === who.user_id;
        const out = owner ? await store.transaction(args.project_id, run) : await run();
        if(WRITE_TOOLS.has(name))sdkBridge.stream.notify();
        await observe({ ...base, ok: true, latency_ms: Date.now() - t0 });
        obs.info('tool.call', { tool: name, ms: Date.now() - t0, ok: true });
        // _meta is widget-only (HOST CONTRACT §5): the widget ticket rides there, never in the model's text or structuredContent
        const { _meta, ...r } = typeof out === 'object' && out ? out : { text: out };
        const text = typeof out === 'string' ? out : out?.content_text || JSON.stringify(r);
        return { content: [{ type: 'text', text }, { type: 'text', text: REINFORCEMENT }], ...(typeof out === 'object' && out ? { structuredContent: r } : {}), ...(_meta ? { _meta } : {}) };
      } catch (e) {
        const c = code(e);
        await observe({ ...base, ok: false, latency_ms: Date.now() - t0, error_code: c });
        obs.info('tool.call', { tool: name, ms: Date.now() - t0, ok: false, code: c });
        const ref = obs.error('tool.error', e, { tool: name, stage: stage(c), code: c, cid });   // the ref the person can quote; never the arguments
        log({ at: new Date().toISOString(), cid, tool: name, stage: stage(c), code: c, ref, ...(c === 'INTERNAL_ERROR' && env.SA_LOG_STACKS ? { stack: String(e?.stack||e).split('\n').slice(0,12).join(' | ') } : {}) });   // never the arguments
        return { isError: true, content: [{ type: 'text', text: human(c, e) }], structuredContent: { code: c, stage: stage(c), cid, ref, ...(e.problems ? { problems: e.problems } : {}) } };
      }
    }
    throw Object.assign(new Error('method not found'), { code: -32601 });
  }

  const handler = async function handler(req, res) {
    const path = new URL(req.url, 'http://x').pathname;
    if (req.method === 'OPTIONS') return send(res, 204);
    try {
      if(path === '/sdk/graph-stream' && req.method === 'GET')return await sdkBridge.stream.handle(req,res);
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
        const out = await handleInternal({ store, serviceToken: env.SERVICE_TOKEN }, { method: req.method, path, headers, body: b.value });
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
        if (who) setContext({ user: who.user_id });
        // OAuth: an unauthenticated tool call answers 401 + WWW-Authenticate so the host starts sign-in at web-home
        if (!who && list.some(m => m?.method === 'tools/call')) {
          const token = bearerOf(req.headers.authorization);
          obs.warn('auth.refused', token ? { why: 'inactive_token', reason: await inactiveReason(store, token).catch(() => 'unknown') } : { why: 'no_token' });
          return send(res, 401, { jsonrpc: '2.0', error: { code: -32001, message: 'Sign in to Story Atom.' }, id: list[0]?.id ?? null }, challenge);
        }
        let sid = req.headers['mcp-session-id'];
        if (list.some(m => m?.method === 'initialize')) sid = 'session_' + randomUUID().replace(/-/g, '');
        const cid = req.headers['x-request-id'] || randomUUID();
        const out = [];
        for (const m of list.filter(m => m && m.id !== undefined)) {
          try { out.push({ jsonrpc: '2.0', id: m.id, result: await rpc(m, sid, cid, who) }); }
          catch (e) {
            // an unknown method is the caller's mistake (no record); anything else is ours and gets a ref
            const ref = e?.code === -32601 ? null : obs.error('mcp.error', e, { cid, method: m.method });
            out.push({ jsonrpc: '2.0', id: m.id, error: { code: e.code || -32603, message: e.code ? e.message : 'internal error', data: { cid, ...(ref ? { ref } : {}) } } });
          }
        }
        const h = sid ? { 'Mcp-Session-Id': sid } : {};
        if (!out.length) return send(res, 202, undefined, h);
        return send(res, 200, Array.isArray(msg) ? out : out[0], h);
      }
      if (path === '/mcp' && req.method === 'GET') return send(res, 405, { error: 'POST only' });
      if (path === '/mcp' && req.method === 'DELETE') return send(res, 200, {});
      if (path === '/' || path === '/health') return send(res, 200, { service: 'story-atom', mcp: '/mcp', store: store.kind });
      send(res, 404, { error: 'not_found' });
    } catch (e) {
      const ref = obs.error('http.unhandled', e, { method: req.method, path });
      res.locals = { ...(res.locals || {}), ref };
      send(res, 500, { error: 'unavailable', ref });
    }
  };
  // every request runs inside the logger's trace context: takes or makes x-morpheus-trace, echoes it, logs one 'http' line
  const traced = obs.http({ prefix: 'r', skip: req => req.method === 'GET' && ['/', '/health'].includes(new URL(req.url, 'http://x').pathname) });
  return function observedHandler(req, res) { traced(req, res, () => { handler(req, res).catch(() => {}); }); };
}
