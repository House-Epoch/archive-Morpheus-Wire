// MEDIA PROVIDERS (Higgsfield): the person's own account, connected once per machine.
// Morpheus Wire's OAuth client (discovery, dynamic registration, PKCE, sealed tokens) does the work inside a project's
// runtime. The resulting connection row (tokens still sealed with the machine key) is kept in MORPHEUS_HOME so every
// project gets it on open. Nothing here spends credits: paid jobs stay behind Morpheus Wire's approval flow.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { LOCAL_USER } from './runtime.mjs';

const home = () => process.env.MORPHEUS_HOME || path.join(os.homedir(), '.morpheus-wire');
const file = () => path.join(home(), 'media-connections.json');
const readAll = () => { try { return JSON.parse(fs.readFileSync(file(), 'utf8')); } catch { return {}; } };
const writeAll = all => {
  fs.mkdirSync(home(), { recursive: true });
  const tmp = file() + '.' + process.pid + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify(all, null, 2), { mode: 0o600 });
  fs.renameSync(tmp, file());
};

// Runway is not offered in the local app.
const HIDDEN = new Set(['runway']);
const visible = p => !HIDDEN.has(String(p?.id ?? p));

// ONE SOURCE OF TRUTH: MORPHEUS_HOME/media-connections.json. Every project runtime keeps a working copy of the row in its own
// database (the Morpheus Wire client reads/rotates it there); the copy is synced FROM the store before any media call and written
// BACK to the store after any exchange or refresh. All of it runs one at a time, because a refresh token is single use.
let chain = Promise.resolve();
const exclusive = fn => { const r = chain.then(fn, fn); chain = r.catch(() => {}); return r; };
const stamp = r => (r?.expires_at ? new Date(r.expires_at).getTime() : 0) || 0;
const same = (a, b) => !!a && !!b && a.access_enc === b.access_enc && a.refresh_enc === b.refresh_enc && stamp(a) === stamp(b);
const slim = (provider, row) => ({ provider, authorization_server: row.authorization_server, client_id: row.client_id, access_enc: row.access_enc, refresh_enc: row.refresh_enc, expires_at: row.expires_at, scope: row.scope });

/** Write this runtime's row for a provider to the store when it is newer or different. Returns true when the store changed. */
async function exportConnection(rt, provider) {
  if (!visible(provider)) return false;
  const row = await rt.local.repo.provider('conn_get', { owner: LOCAL_USER, provider });
  if (!row) return false;
  const all = readAll();
  if (same(all[provider], row)) return false;
  all[provider] = slim(provider, row);
  writeAll(all);
  return true;
}

/** Bring this runtime's rows in line with the store (the store always wins; refreshes are exported right after they happen, inside the same lock). */
async function syncFromStore(rt) {
  const all = readAll();
  const known = new Set(Object.keys(all).filter(visible));
  for (const provider of known) {
    const row = all[provider];
    const mine = await rt.local.repo.provider('conn_get', { owner: LOCAL_USER, provider }).catch(() => null);
    if (!same(mine, row)) await rt.local.repo.provider('conn_put', { ...row, owner: LOCAL_USER });
  }
  // a provider removed from the store (disconnect) must not linger in this runtime
  const { connections = [] } = await rt.mwLocal.providers.list(LOCAL_USER).catch(() => ({ connections: [] }));
  for (const c of connections) if (!known.has(c.provider)) await rt.local.repo.provider('conn_delete', { owner: LOCAL_USER, provider: c.provider }).catch(() => {});
  return [...known];
}
const syncSafe = rt => exclusive(() => syncFromStore(rt)).catch(() => []);

const hooked = new WeakSet();
/** Wrap this runtime's provider client so every token use (check, job sessions) syncs in first and exports any refresh/exchange after. */
function hookProviders(rt) {
  const providers = rt.mwLocal?.providers;
  if (!providers || hooked.has(providers)) return;
  hooked.add(providers);
  const { token, exchange, list } = providers;
  providers.token = (provider, owner) => exclusive(async () => {
    await syncFromStore(rt).catch(() => {});
    try { return await token.call(providers, provider, owner); }
    finally { await exportConnection(rt, provider.id).catch(() => {}); }
  });
  providers.exchange = (provider, auth, code) => exclusive(async () => {
    const r = await exchange.call(providers, provider, auth, code);
    await exportConnection(rt, provider.id).catch(() => {});
    return r;
  });
  providers.list = owner => list.call(providers, owner).then(r => ({ ...r, connections: (r.connections || []).filter(c => visible(c.provider)) }));
}

/** On open: hook the runtime and put every saved connection into it. Later media calls sync again (see hookProviders). */
export async function importConnections(rt) {
  hookProviders(rt);
  return syncSafe(rt);
}

/** Status reflects the store: connected = a row is saved and it can still be used (valid access token, or a refresh token to renew it). */
export async function mediaStatus(rt) {
  hookProviders(rt);
  await syncSafe(rt);
  const { PROVIDERS, sealedReady } = rt.mwLocal;
  const all = readAll();
  const usable = r => !!r && !!r.access_enc && (!!r.refresh_enc || !r.expires_at || stamp(r) > Date.now());
  return { ready: sealedReady, providers: PROVIDERS.filter(visible).map(p => ({ id: p.id, name: p.name, about: p.about, connected: usable(all[p.id]) })) };
}

/** Step 1: the sign-in address on the provider's own site, for the person to open. */
// Where to send the browser after sign-in. The cloud tables only accept https return addresses, so the local app keeps its
// own loopback address here instead of in the database.
const pendingBack = new Map();
const isLoopback = o => /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(String(o || ''));

export async function startConnect(rt, providerId, returnOrigin) {
  const { providers, providerById } = rt.mwLocal;
  const p = providerById(providerId);
  if (!p || !visible(p)) throw Object.assign(new Error('NO_SUCH_PROVIDER'), { status: 404 });
  hookProviders(rt);
  if (isLoopback(returnOrigin)) pendingBack.set(providerId, returnOrigin);
  return providers.start(p, LOCAL_USER, null);
}

/** Step 2: the provider sends the person back here with a code; trade it for tokens (sealed), keep the connection. */
export async function finishConnect(rt, providerId, { code, state, error }) {
  const { providers, providerById } = rt.mwLocal;
  const p = providerById(providerId);
  if (!p) throw Object.assign(new Error('NO_SUCH_PROVIDER'), { status: 404 });
  const auth = /^[A-Za-z0-9_-]{43}$/.test(String(state || '')) ? await providers.take(p, state) : null;
  const back = auth ? pendingBack.get(providerId) || null : null;
  if (error) return { ok: false, reason: String(error).slice(0, 60), back };
  if (!auth || !code) return { ok: false, reason: 'invalid_request', back };
  hookProviders(rt);
  await providers.exchange(p, auth, String(code));   // hooked: exported to the store inside
  await exclusive(() => exportConnection(rt, providerId));
  return { ok: true, back };
}

/** Live check: sign in to the provider's MCP server with the stored token and list its tools. */
export async function checkConnection(rt, providerId) {
  const { providers, providerById } = rt.mwLocal;
  const p = providerById(providerId);
  if (!p || !visible(p)) throw Object.assign(new Error('NO_SUCH_PROVIDER'), { status: 404 });
  hookProviders(rt);
  await syncSafe(rt);
  return providers.check(p, LOCAL_USER);   // token() is hooked: syncs in first, exports a refresh after
}

/** The provider's own model catalog (Higgsfield models_explore {action:'list'}): free and read-only, same connection path as checkConnection. */
const CATALOG_TOOL = { higgsfield: 'models_explore' };
export async function listModels(rt, providerId, filter = {}) {
  const { providers, providerById } = rt.mwLocal;
  const p = providerById(providerId);
  if (!p || !visible(p)) throw Object.assign(new Error('NO_SUCH_PROVIDER'), { status: 404 });
  const name = CATALOG_TOOL[p.id];
  if (!name) throw Object.assign(new Error('NO_MODEL_CATALOG'), { status: 404 });
  hookProviders(rt);
  await syncSafe(rt);
  return providers.session(p, LOCAL_USER, async session => {   // token() is hooked: syncs in first, exports a refresh after
    const tool = (await session.tools()).find(t => t.name === name);
    if (!tool) throw Object.assign(new Error('provider_tool_not_found'), { status: 404 });
    // read-only catalog reads only (list / search / get); never a generate_* tool
    const action = ['list', 'search', 'get'].includes(filter.action) ? filter.action : 'list';
    const args = { action, ...Object.fromEntries(['query', 'type', 'input', 'model_id', 'after'].filter(k => typeof filter[k] === 'string' && filter[k]).map(k => [k, filter[k].slice(0, 200)])),
      ...(Number(filter.limit) > 0 ? { limit: Math.min(100, Number(filter.limit)) } : {}) };
    const res = await session.call(name, args);
    const text = (res.content || []).map(c => c.text || '').join('\n');
    let parsed = res.structuredContent ?? null;
    if (!parsed) { try { parsed = JSON.parse(text); } catch { /* keep text */ } }
    return { provider: p.id, tool: name, isError: !!res.isError, models: parsed, text: parsed ? undefined : text.slice(0, 20000), input_schema: tool.inputSchema };
  });
}

export async function disconnect(rt, providerId) {
  const { providers, providerById } = rt.mwLocal;
  const r = await providers.disconnect(providerById(providerId), LOCAL_USER);
  await exclusive(async () => { const all = readAll(); delete all[providerId]; writeAll(all); });
  return r;
}

/** Read-only account reads from the provider (credit balance / transaction history), for spend evidence. Allow-listed tools only;
 *  nothing here can generate or spend. Same connection path as checkConnection / listModels. */
const ACCOUNT_TOOLS = { higgsfield: new Set(['balance', 'transactions', 'get_account_overview']) };
export async function readAccount(rt, providerId, toolName, args = {}) {
  const { providers, providerById } = rt.mwLocal;
  const p = providerById(providerId);
  if (!p || !visible(p)) throw Object.assign(new Error('NO_SUCH_PROVIDER'), { status: 404 });
  if (!ACCOUNT_TOOLS[p.id]?.has(toolName)) throw Object.assign(new Error('TOOL_NOT_ALLOWED'), { status: 403 });
  hookProviders(rt);
  await syncSafe(rt);
  return providers.session(p, LOCAL_USER, async session => {
    const tool = (await session.tools()).find(t => t.name === toolName);
    if (!tool) throw Object.assign(new Error('provider_tool_not_found'), { status: 404 });
    const clean = Object.fromEntries(Object.entries(args).filter(([k, v]) => ['limit', 'cursor', 'after'].includes(k) && typeof v === 'string').map(([k, v]) => [k, k === 'limit' ? Math.min(100, Number(v) || 20) : v.slice(0, 200)]));
    const res = await session.call(toolName, clean);
    return { provider: p.id, tool: toolName, isError: !!res.isError, structured: res.structuredContent ?? null, text: (res.content || []).map(c => c.text || '').join('\n').slice(0, 20000), input_schema: tool.inputSchema };
  });
}
