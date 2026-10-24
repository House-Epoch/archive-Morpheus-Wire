// A real Story Atom HTTP server (the served app) on a free port, over an in-memory store, plus small clients for the
// MCP surface and the internal handoff API. Used by the contract and served-tool tests.
import { createServer } from 'node:http';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createApp } from '../../service/app.mjs';
import { morpheusClient } from '../../service/sa/morpheus.mjs';
import { findOrCreateUser } from '../../service/sa/projects.mjs';
import { issueToken } from '../../service/sa/auth.mjs';

export const SERVICE_TOKEN = 'test-service-token-0123456789abcdef0123456789';

export async function listen(handler) {
  const server = createServer(handler);
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  return { url: 'http://127.0.0.1:' + server.address().port, close: () => new Promise(r => { server.closeAllConnections?.(); server.close(r); }) };
}

// mwUrl: Morpheus' private API; a function is read on every call (a Morpheus started after Story Atom, on its own port)
export async function startStoryAtom({ store = createMemoryStore(), env = {}, mwUrl = null, deps = {}, obs = undefined } = {}) {
  const fullEnv = { SERVICE_TOKEN, SA_PUBLIC_URL: 'https://storyatom.example', WEB_HOME_URL: 'https://home.example', ...env };
  const late = typeof mwUrl === 'function';
  const morpheus = morpheusClient({ url: late ? 'http://morpheus.late' : mwUrl, serviceToken: fullEnv.SERVICE_TOKEN,
    ...(late ? { fetchImpl: (url, init) => fetch(String(url).replace('http://morpheus.late', mwUrl()), init) } : {}) });
  const logs = [];
  const srv = await listen(createApp({ store, env: fullEnv, morpheus, deps, log: r => logs.push(r), ...(obs ? { obs } : {}) }));
  let id = 0;
  const mcp = async (token, method, params, { raw = false } = {}) => {
    const r = await fetch(srv.url + '/mcp', { method: 'POST', headers: { 'content-type': 'application/json', ...(token ? { authorization: 'Bearer ' + token } : {}) },
      body: JSON.stringify({ jsonrpc: '2.0', id: ++id, method, params }) });
    if (raw) return r;
    const b = await r.json();
    if (b.error) throw Object.assign(new Error(b.error.message), { rpc: b.error, status: r.status });
    return b.result;
  };
  const call = async (token, name, args = {}) => {
    const r = await mcp(token, 'tools/call', { name, arguments: args });
    return r.isError ? { error: r.structuredContent, text: r.content[0].text } : JSON.parse(r.content[0].text);
  };
  // the whole tools/call result: content (what the model reads), structuredContent and _meta (widget only)
  const tool = (token, name, args = {}) => mcp(token, 'tools/call', { name, arguments: args });
  const internal = async (path, body, { user = null, token = SERVICE_TOKEN, method = 'POST' } = {}) => {
    const r = await fetch(srv.url + path, { method, headers: { 'content-type': 'application/json', ...(token ? { authorization: 'Bearer ' + token } : {}), ...(user ? { 'x-user-id': user } : {}) },
      ...(method === 'POST' ? { body: JSON.stringify(body ?? {}) } : {}) });
    return { status: r.status, body: await r.json().catch(() => null) };
  };
  // a signed-in person: user_<name> + a shared token issued the way web-home asks for it
  const signIn = async name => {
    const u = await findOrCreateUser(store, { name, auth_subject: 'web_home:' + name });
    return { user: u.id, token: (await issueToken(store, { user_id: u.id })).access_token };
  };
  return { ...srv, store, logs, mcp, call, tool, internal, signIn };
}

// a stand-in for Morpheus Wire's private API (src/core/internal.js): records what Story Atom hands over
export async function fakeMorpheus({ token = SERVICE_TOKEN, failWith = null } = {}) {
  const calls = [];
  const srv = await listen(async (req, res) => {
    let body = ''; for await (const c of req) body += c;
    if (req.headers.authorization !== 'Bearer ' + token) { res.writeHead(401); return res.end('{"error":"unauthorized"}'); }
    calls.push({ path: req.url, user: req.headers['x-user-id'] || null, body: JSON.parse(body || '{}') });
    if (failWith) { res.writeHead(failWith); return res.end('{"error":"unavailable"}'); }
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify({ ok: true, recorded: calls.length }));
  });
  return { ...srv, calls };
}
