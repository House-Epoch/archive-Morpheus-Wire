// LOCAL STORY ATOM HOST - boots the vendored Story Atom engine (vendor/story-atom, unchanged) on this machine for Local Studio:
// the SQLite store (sa-sqlite-store.mjs), the dev-mode service (tokenless MCP calls as the local user, sa/dev-local.mjs), the SDK
// bridge (/internal/sdk/mcp, /sdk/graph-stream). No Supabase, no SERVICE_TOKEN and no Morpheus Wire link: the morpheus client is
// built with no URL, so every Morpheus handoff answers MORPHEUS_NOT_CONFIGURED. It listens on 127.0.0.1 only, on an ephemeral
// port, and answers only a Host of 127.0.0.1:<port> or localhost:<port> (403 otherwise).
//
// Local guard (after the Host check, before the engine sees a request): a request that carries any Origin header, or a
// Sec-Fetch-Site of cross-site or same-site, is a browser page and is refused (403 BROWSER_REQUEST_REFUSED). Every request must
// present the per-launch secret in the x-studio-local header (401 LOCAL_SECRET_REQUIRED otherwise), and a POST must declare
// application/json (415 JSON_REQUIRED otherwise). The secret is compared in constant time and is never logged.
//
// Environment: the vendored core.mjs reads SA_DATA_DIR and SA_RUNS_DIR once, at its import, and lenses.mjs / pregraph.mjs read
// OPENAI_BASE_URL / OPENAI_API_KEY from process.env. Those four keys are set on process.env here, before the vendored modules are
// imported (they are imported inside startLocalStoryAtom, never at the top of this file). With a replicateBase, REPLICATE_API_TOKEN
// gets the placeholder 'via-proxy' when it is unset: pregraph.mjs needs a non-empty token, and the provider fetch guard
// (provider-fetch-guard.mjs) sends its Replicate calls through the loopback, which replaces the bearer.
// One host per process: core.mjs keeps the first SA_DATA_DIR, so a later start with another dataDir is refused rather than
// served from the wrong folder.
import { createServer } from 'node:http';
import { randomBytes, timingSafeEqual } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { createSqliteStore, defaultStoryAtomDbPath } from './sa-sqlite-store.mjs';

const VENDOR = new URL('../../vendor/story-atom/', import.meta.url);
const DEV_USER = 'user_local';
const LOOPBACK = new Set(['127.0.0.1', 'localhost', '[::1]']);

/** An http(s) origin on this machine, with an optional path (an OpenAI-compatible base such as http://127.0.0.1:4000/v1). */
export function loopbackHttpBase(value) {
  let u;
  try { u = new URL(String(value)); } catch { return false; }
  return (u.protocol === 'http:' || u.protocol === 'https:') && LOOPBACK.has(u.hostname) && !u.username && !u.password && !u.search && !u.hash;
}

/**
 * startLocalStoryAtom({ dbPath, openaiBase, openaiKey, dataDir, secret, log }) -> { origin, saPath, sdkPath, dbPath, store, secret, secretHeader, close() }
 *   origin        http://127.0.0.1:<ephemeral port>
 *   saPath        '/mcp'               (POST, JSON-RPC; origin + saPath)
 *   sdkPath       '/internal/sdk/mcp'  (POST, JSON-RPC; origin + sdkPath)
 *   dbPath        the SQLite file the store runs on (absolute)
 *   store         the commit store the app runs on (over the SQLite store)
 *   secret        the per-launch secret every request must present (64 hex chars by default). Never logged.
 *   secretHeader  'x-studio-local', the header that carries the secret
 *   close()       stops the listener, drains queued commits, closes the database. Safe to call twice.
 *   ensureProject({ project_id, name }) -> { adopted }
 *                 adopts a project id created elsewhere (a Studio project first made in the cloud Story Atom) into this local
 *                 store, with the row shape createProject writes (sa/projects.mjs). project_id must match
 *                 /^project_[a-f0-9]{32}$/ (else INVALID_PROJECT_ID). adopted:true when this call inserted the row; adopted:false
 *                 when the row already exists (a concurrent insert that answers CONFLICT counts as existing).
 * openaiBase must be a loopback origin (the local proxy); openaiKey defaults to the proxy's placeholder 'via-proxy'.
 * replicateBase, when given, must be a loopback origin too (else STORY_ATOM_REPLICATE_BASE_NOT_LOOPBACK); it sets
 * REPLICATE_API_TOKEN to 'via-proxy' only when that variable is unset or empty. The host itself makes no Replicate call.
 * secret, when given, must be at least 32 characters (else STORY_ATOM_SECRET_TOO_SHORT); when omitted, 32 random bytes are generated.
 * Guard: any Origin header, or Sec-Fetch-Site cross-site/same-site, is 403 BROWSER_REQUEST_REFUSED; a missing or wrong
 * x-studio-local is 401 LOCAL_SECRET_REQUIRED; a POST whose media type is not application/json is 415 JSON_REQUIRED.
 */
let loadedDataRoot = null;
export async function startLocalStoryAtom({ dbPath = defaultStoryAtomDbPath(), openaiBase, openaiKey = 'via-proxy', replicateBase, dataDir, secret: providedSecret, projectMedia, log = rec => console.error(JSON.stringify(rec)) } = {}) {
  if (!loopbackHttpBase(openaiBase)) throw new Error('STORY_ATOM_OPENAI_BASE_NOT_LOOPBACK: openaiBase must be the local OpenAI-compatible proxy (http://127.0.0.1:<port>/v1)');
  if (replicateBase !== undefined && !loopbackHttpBase(replicateBase)) throw new Error('STORY_ATOM_REPLICATE_BASE_NOT_LOOPBACK: replicateBase must be the local Replicate proxy (http://127.0.0.1:<port>/replicate)');
  if (typeof openaiKey !== 'string' || !openaiKey) throw new Error('STORY_ATOM_OPENAI_KEY_MISSING');
  if (providedSecret !== undefined && (typeof providedSecret !== 'string' || providedSecret.length < 32)) throw new Error('STORY_ATOM_SECRET_TOO_SHORT: a provided secret must be a string of at least 32 characters');
  const secret = providedSecret ?? randomBytes(32).toString('hex');
  const file = path.resolve(dbPath);
  const dataRoot = path.resolve(dataDir ?? path.join(path.dirname(file), 'story-atom-data'));
  fs.mkdirSync(dataRoot, { recursive: true });

  // Read at the vendored modules' import (core.mjs) or per call (lenses.mjs, pregraph.mjs). Set before the imports below.
  // A refused second start restores the values it found, so process.env keeps describing the engine that is loaded.
  const ENV_KEYS = ['SA_DATA_DIR', 'SA_RUNS_DIR', 'OPENAI_BASE_URL', 'OPENAI_API_KEY', 'REPLICATE_API_TOKEN'];
  const previous = Object.fromEntries(ENV_KEYS.map(k => [k, process.env[k]]));
  const restoreEnv = () => { for (const k of ENV_KEYS) { if (previous[k] === undefined) delete process.env[k]; else process.env[k] = previous[k]; } };
  process.env.SA_DATA_DIR = dataRoot;
  process.env.SA_RUNS_DIR = dataRoot;
  process.env.OPENAI_BASE_URL = openaiBase;
  process.env.OPENAI_API_KEY = openaiKey;
  if (replicateBase !== undefined && !process.env.REPLICATE_API_TOKEN) process.env.REPLICATE_API_TOKEN = 'via-proxy';

  if (loadedDataRoot === null) loadedDataRoot = dataRoot;
  if (loadedDataRoot !== dataRoot) {
    restoreEnv();
    throw new Error(`STORY_ATOM_DATA_DIR_MISMATCH: this process already loaded Story Atom with ${loadedDataRoot}`);
  }
  const [{ createApp }, { createCommitStore }, { sweepInterruptedRuns }, { morpheusClient }, { linkMedia }, { callModel }] = await Promise.all([
    import(new URL('service/app.mjs', VENDOR).href),
    import(new URL('service/sa/store/commit.mjs', VENDOR).href),
    import(new URL('service/sa/runs.mjs', VENDOR).href),
    import(new URL('service/sa/morpheus.mjs', VENDOR).href),
    import(new URL('service/sa/media.mjs', VENDOR).href),
    import(new URL('pregraph/pregraph.mjs', VENDOR).href),
  ]);

  const base = createSqliteStore({ file });
  // Commit saving off (the vendored SA_COMMIT_SAVE=0 setting): every write goes straight to the SQLite base in its own
  // transaction. With it on, background runs (runs.mjs setImmediate) keep the starting tool call's AsyncLocalStorage
  // transaction after it ended, and commit.mjs applies their writes to the memory copy only: the graph never reached SQLite.
  const store = createCommitStore({ base, enabled: () => false, log });
  try {
    // start-up, as service/server.mjs: apply stored commit records, make sure the local user exists, sweep interrupted runs
    await store.recover();
    if (!(await store.get('sa_users', { id: DEV_USER }))) await store.insert('sa_users', { id: DEV_USER, email: null, display_name: 'local', auth_subject: null });
    try {
      const swept = await sweepInterruptedRuns(store);
      if (swept.length) log({ event: 'runs_interrupted', count: swept.length });
    } catch { log({ event: 'run_sweep_failed' }); }   // the next start sweeps again
  } catch (error) {
    base.close();
    throw error;
  }

  let app = null, port = 0;
  const hostAllowed = host => { const h = String(host ?? ''); return h === `127.0.0.1:${port}` || h === `localhost:${port}`; };
  const refuse = (res, status, error) => { res.writeHead(status, { 'Content-Type': 'application/json' }); res.end(JSON.stringify({ error })); };
  // Constant-time compare. Unequal lengths are a mismatch before timingSafeEqual runs (it throws on unequal lengths).
  const secretMatches = presented => {
    if (typeof presented !== 'string') return false;
    const a = Buffer.from(presented, 'utf8');
    const b = Buffer.from(secret, 'utf8');
    return a.length === b.length && timingSafeEqual(a, b);
  };
  const server = createServer((req, res) => {
    if (!hostAllowed(req.headers.host)) return refuse(res, 403, 'HOST_NOT_ALLOWED');
    if (req.headers.origin !== undefined) return refuse(res, 403, 'BROWSER_REQUEST_REFUSED');
    const fetchSite = String(req.headers['sec-fetch-site'] ?? '').trim().toLowerCase();
    if (fetchSite === 'cross-site' || fetchSite === 'same-site') return refuse(res, 403, 'BROWSER_REQUEST_REFUSED');
    if (!secretMatches(req.headers['x-studio-local'])) return refuse(res, 401, 'LOCAL_SECRET_REQUIRED');
    if (req.method === 'POST') {
      const mediaType = String(req.headers['content-type'] ?? '').split(';')[0].trim().toLowerCase();
      if (mediaType !== 'application/json') return refuse(res, 415, 'JSON_REQUIRED');
    }
    if (!app) return refuse(res, 503, 'starting');
    app(req, res);
  });
  try {
    await new Promise((resolve, reject) => {
      server.once('error', reject);
      server.listen(0, '127.0.0.1', () => { server.off('error', reject); resolve(); });
    });
  } catch (error) {
    await store.flush();
    base.close();
    throw error;
  }
  port = server.address().port;
  const origin = `http://127.0.0.1:${port}`;

  // Dev mode: SA_DEV_USER with no SERVICE_TOKEN (tokenless calls act as DEV_USER). SA_PUBLIC_URL is this host, so open_workspace
  // issues a Graph stream on this loopback origin (sa/dev-local.mjs, sdk/bridge.mjs streamUrl).
  const env = { SA_DEV_USER: DEV_USER, SA_PUBLIC_URL: origin, ...(typeof projectMedia === 'function' ? { MW_INTERNAL_URL: origin, SA_DEV_INTERNAL_TOKEN: secret } : {}) };
  const fetchImpl = typeof projectMedia === 'function' ? async (url, init) => { if (String(url ?? '').endsWith('/internal/project_media')) { const body = init?.body ? JSON.parse(String(init.body)) : {}; return new Response(JSON.stringify(await projectMedia(body.project_id)), { status: 200, headers: { 'content-type': 'application/json' } }); } return fetch(url, init); } : undefined;
  const linkNodeMediaInSa = async args => { const r = await linkMedia(store, args); store.onCommit?.(); setTimeout(() => store.onCommit?.(), 1050).unref(); return r; };
  app = createApp({ store, env, morpheus: morpheusClient({ url: null, serviceToken: null }), deps: { callModel, ...(fetchImpl ? { fetchImpl } : {}) }, log });

  // The project row the vendored createProject writes (sa/projects.mjs), keyed by a project id minted elsewhere.
  const ensureProject = async ({ project_id, name } = {}) => {
    if (typeof project_id !== 'string' || !/^project_[a-f0-9]{32}$/.test(project_id)) throw new Error('INVALID_PROJECT_ID');
    if (await store.get('sa_projects', { id: project_id })) return { adopted: false };
    const cleanName = ((typeof name === 'string' ? name.trim() : '').slice(0, 160)) || 'Untitled';
    try {
      await store.insert('sa_projects', { id: project_id, identity_id: project_id, legacy_id: project_id, owner_id: DEV_USER, name: cleanName,
        living_stage_completed_at: null, default_media_style: null, cover_media_id: null, current_workspace_id: null });
    } catch (error) {
      if (error.message === 'CONFLICT') return { adopted: false };   // a concurrent ensure claimed the row first
      throw error;
    }
    return { adopted: true };
  };

  let closing = null;
  const close = () => {
    closing ??= (async () => {
      const stopped = new Promise(resolve => server.close(() => resolve()));
      server.closeAllConnections();
      await stopped;
      try { await store.flush(); } finally { base.close(); }
    })();
    return closing;
  };
  return { origin, saPath: '/mcp', sdkPath: '/internal/sdk/mcp', dbPath: base.file, store, secret, secretHeader: 'x-studio-local', ensureProject, linkMedia: linkNodeMediaInSa, close };
}
