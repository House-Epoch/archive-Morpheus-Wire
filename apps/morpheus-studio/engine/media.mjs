// MEDIA PROVIDERS (Higgsfield, Runway): the person's own account, connected once per machine.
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
const writeAll = all => { fs.mkdirSync(home(), { recursive: true }); fs.writeFileSync(file(), JSON.stringify(all, null, 2), { mode: 0o600 }); };

/** Put every saved connection into this project's database (on open). */
export async function importConnections(rt) {
  const all = readAll();
  for (const row of Object.values(all)) {
    try { await rt.local.repo.provider('conn_put', { ...row, owner: LOCAL_USER }); } catch { /* a stale row is replaced on the next sign-in */ }
  }
  return Object.keys(all);
}

/** Save this project's connection for a provider so other projects get it too. */
async function exportConnection(rt, provider) {
  const row = await rt.local.repo.provider('conn_get', { owner: LOCAL_USER, provider });
  if (!row) return false;
  const all = readAll();
  all[provider] = { provider, authorization_server: row.authorization_server, client_id: row.client_id, access_enc: row.access_enc, refresh_enc: row.refresh_enc, expires_at: row.expires_at, scope: row.scope };
  writeAll(all);
  return true;
}

export async function mediaStatus(rt) {
  const { PROVIDERS, providers, sealedReady } = rt.mwLocal;
  const { connections = [] } = await providers.list(LOCAL_USER).catch(() => ({ connections: [] }));
  return { ready: sealedReady, providers: PROVIDERS.map(p => ({ id: p.id, name: p.name, about: p.about, connected: connections.some(c => c.provider === p.id) })) };
}

/** Step 1: the sign-in address on the provider's own site, for the person to open. */
// Where to send the browser after sign-in. The cloud tables only accept https return addresses, so the local app keeps its
// own loopback address here instead of in the database.
const pendingBack = new Map();
const isLoopback = o => /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/.test(String(o || ''));

export async function startConnect(rt, providerId, returnOrigin) {
  const { providers, providerById } = rt.mwLocal;
  const p = providerById(providerId);
  if (!p) throw Object.assign(new Error('NO_SUCH_PROVIDER'), { status: 404 });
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
  await providers.exchange(p, auth, String(code));
  await exportConnection(rt, providerId);
  return { ok: true, back };
}

/** Live check: sign in to the provider's MCP server with the stored token and list its tools. */
export async function checkConnection(rt, providerId) {
  const { providers, providerById } = rt.mwLocal;
  return providers.check(providerById(providerId), LOCAL_USER);
}

export async function disconnect(rt, providerId) {
  const { providers, providerById } = rt.mwLocal;
  const r = await providers.disconnect(providerById(providerId), LOCAL_USER);
  const all = readAll(); delete all[providerId]; writeAll(all);
  return r;
}
