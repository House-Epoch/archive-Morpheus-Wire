// LOCAL STORY ATOM HOST - boots the vendored Story Atom engine (vendor/story-atom, unchanged) on this machine for Local Studio:
// the SQLite store (sa-sqlite-store.mjs), the dev-mode service (tokenless MCP calls as the local user, sa/dev-local.mjs), the SDK
// bridge (/internal/sdk/mcp, /sdk/graph-stream). No Supabase, no SERVICE_TOKEN and no Morpheus Wire link: the morpheus client is
// built with no URL, so every Morpheus handoff answers MORPHEUS_NOT_CONFIGURED. It listens on 127.0.0.1 only, on an ephemeral
// port, and answers only a Host of 127.0.0.1:<port> or localhost:<port> (403 otherwise).
//
// Environment: the vendored core.mjs reads SA_DATA_DIR and SA_RUNS_DIR once, at its import, and lenses.mjs / pregraph.mjs read
// OPENAI_BASE_URL / OPENAI_API_KEY from process.env. Those four keys are set on process.env here, before the vendored modules are
// imported (they are imported inside startLocalStoryAtom, never at the top of this file). One host per process: core.mjs keeps the
// first SA_DATA_DIR, so a later start with another dataDir is refused rather than served from the wrong folder.
import { createServer } from 'node:http';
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
 * startLocalStoryAtom({ dbPath, openaiBase, openaiKey, dataDir, log }) -> { origin, saPath, sdkPath, dbPath, store, close() }
 *   origin     http://127.0.0.1:<ephemeral port>
 *   saPath     '/mcp'               (POST, JSON-RPC; origin + saPath)
 *   sdkPath    '/internal/sdk/mcp'  (POST, JSON-RPC; origin + sdkPath)
 *   dbPath     the SQLite file the store runs on (absolute)
 *   store      the commit store the app runs on (over the SQLite store)
 *   close()    stops the listener, drains queued commits, closes the database. Safe to call twice.
 * openaiBase must be a loopback origin (the local proxy); openaiKey defaults to the proxy's placeholder 'via-proxy'.
 */
export async function startLocalStoryAtom({ dbPath = defaultStoryAtomDbPath(), openaiBase, openaiKey = 'via-proxy', dataDir, log = rec => console.error(JSON.stringify(rec)) } = {}) {
  if (!loopbackHttpBase(openaiBase)) throw new Error('STORY_ATOM_OPENAI_BASE_NOT_LOOPBACK: openaiBase must be the local OpenAI-compatible proxy (http://127.0.0.1:<port>/v1)');
  if (typeof openaiKey !== 'string' || !openaiKey) throw new Error('STORY_ATOM_OPENAI_KEY_MISSING');
  const file = path.resolve(dbPath);
  const dataRoot = path.resolve(dataDir ?? path.join(path.dirname(file), 'story-atom-data'));
  fs.mkdirSync(dataRoot, { recursive: true });

  // Read at the vendored modules' import (core.mjs) or per call (lenses.mjs, pregraph.mjs). Set before the imports below.
  // A refused second start restores the values it found, so process.env keeps describing the engine that is loaded.
  const ENV_KEYS = ['SA_DATA_DIR', 'SA_RUNS_DIR', 'OPENAI_BASE_URL', 'OPENAI_API_KEY'];
  const previous = Object.fromEntries(ENV_KEYS.map(k => [k, process.env[k]]));
  const restoreEnv = () => { for (const k of ENV_KEYS) { if (previous[k] === undefined) delete process.env[k]; else process.env[k] = previous[k]; } };
  process.env.SA_DATA_DIR = dataRoot;
  process.env.SA_RUNS_DIR = dataRoot;
  process.env.OPENAI_BASE_URL = openaiBase;
  process.env.OPENAI_API_KEY = openaiKey;

  const core = await import(new URL('service/core.mjs', VENDOR).href);
  if (core.DATA !== dataRoot) {
    restoreEnv();
    throw new Error(`STORY_ATOM_DATA_DIR_MISMATCH: this process already loaded Story Atom with ${core.DATA}`);
  }
  const [{ createApp }, { createCommitStore }, { sweepInterruptedRuns }, { morpheusClient }] = await Promise.all([
    import(new URL('service/app.mjs', VENDOR).href),
    import(new URL('service/sa/store/commit.mjs', VENDOR).href),
    import(new URL('service/sa/runs.mjs', VENDOR).href),
    import(new URL('service/sa/morpheus.mjs', VENDOR).href),
  ]);

  const base = createSqliteStore({ file });
  const store = createCommitStore({ base, enabled: () => true, log });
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
  const server = createServer((req, res) => {
    if (!hostAllowed(req.headers.host)) {
      res.writeHead(403, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: 'HOST_NOT_ALLOWED' }));
      return;
    }
    if (!app) { res.writeHead(503, { 'Content-Type': 'application/json' }); res.end(JSON.stringify({ error: 'starting' })); return; }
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
  const env = { SA_DEV_USER: DEV_USER, SA_PUBLIC_URL: origin };
  app = createApp({ store, env, morpheus: morpheusClient({ url: null, serviceToken: null }), log });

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
  return { origin, saPath: '/mcp', sdkPath: '/internal/sdk/mcp', dbPath: base.file, store, close };
}
