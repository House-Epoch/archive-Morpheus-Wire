// One open project = its Story Atom and Morpheus Wire, in local mode, in this process, on loopback ports.
// Nothing here is a cloud service: both stores live in the project folder; the only network listeners bind 127.0.0.1.
import fs from 'node:fs';
import os from 'node:os';
import net from 'node:net';
import path from 'node:path';
import { createServer } from 'node:http';
import { randomBytes } from 'node:crypto';
import { sa, mw } from './deps.mjs';
import { readMeta, writeMeta } from './projects.mjs';

export const LOCAL_USER = 'user_local';

const freePort = () => new Promise((resolve, reject) => {
  const s = net.createServer(); s.unref(); s.on('error', reject);
  s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); });
});

/** Per-machine secrets that must survive restarts (sealed media-provider tokens). Never leaves this machine. */
function machineKeys() {
  const dir = process.env.MORPHEUS_HOME || path.join(os.homedir(), '.morpheus-wire');   // MORPHEUS_HOME keeps a sandboxed run self-contained
  const file = path.join(dir, 'local-keys.json');
  try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch {}
  fs.mkdirSync(dir, { recursive: true });
  const keys = { provider_token_key: randomBytes(32).toString('base64') };
  fs.writeFileSync(file, JSON.stringify(keys), { mode: 0o600 });
  return keys;
}

export async function openRuntime(dir, { log = () => {}, enginePort = 7700 } = {}) {
  const [{ createLocalStore }, { createApp: createSaApp }, { morpheusClient }, { sweepInterruptedRuns }, { callTool }, { navigatorGraph }, pass] = await Promise.all([
    sa('service/sa/store/local.mjs'), sa('service/app.mjs'), sa('service/sa/morpheus.mjs'), sa('service/sa/runs.mjs'), sa('service/sa/tools.mjs'),
    sa('service/sdk/navigator-graph.mjs'), sa('service/sa/pass.mjs')]);
  const [{ openLocal }, { createApp: createMwApp }, { service: mwService }] = await Promise.all([mw('src/core/local.js'), mw('src/core/app.js'), mw('src/service.js')]);

  const saDir = path.join(dir, '.morpheus', 'storyatom'), mwDir = path.join(dir, '.morpheus', 'morpheus');
  const [saPort, mwPort] = [await freePort(), await freePort()];
  const saUrl = `http://127.0.0.1:${saPort}`, mwUrl = `http://127.0.0.1:${mwPort}`;
  const serviceToken = randomBytes(36).toString('base64url');   // per launch; only these two local services hold it

  // Story Atom (local store, one writer: this process)
  const store = await createLocalStore({ dir: saDir });
  if (!(await store.get('sa_users', { id: LOCAL_USER }))) await store.insert('sa_users', { id: LOCAL_USER, email: null, display_name: 'local', auth_subject: null });
  try { await sweepInterruptedRuns(store); } catch {}
  const saEnv = { ...process.env, SA_LOCAL_USER: LOCAL_USER, SERVICE_TOKEN: serviceToken, MW_INTERNAL_URL: mwUrl, SUPABASE_URL: '', SUPABASE_SECRET_KEY: '' };
  const morpheus = morpheusClient({ url: mwUrl, serviceToken });
  const saServer = createServer(createSaApp({ store, env: saEnv, morpheus, log: r => log('storyatom', r) }));

  // Morpheus Wire (embedded Postgres + media files in the project folder)
  const keys = machineKeys();
  const mwEnv = { ...process.env, PUBLIC_ORIGIN: 'https://localhost', SA_INTERNAL_URL: saUrl, SERVICE_TOKEN: serviceToken, QUEUE_RUNNER_ENABLED: 'true',
    PROVIDER_TOKEN_KEY: keys.provider_token_key, SUPABASE_URL: '', SUPABASE_SECRET_KEY: '', NODE_ENV: 'production' };
  const local = await openLocal(mwDir, () => mwUrl);
  // media-provider sign-in returns to the engine's fixed loopback address (the per-project ports change every launch)
  const mwApp = createMwApp({ env: mwEnv, service: { ...mwService, ui: null }, repo: local.repo,
    local: { user: LOCAL_USER, mediaDir: local.mediaDir, providerRedirectBase: `http://127.0.0.1:${enginePort}/api/media` } });

  await new Promise(r => saServer.listen(saPort, '127.0.0.1', r));
  const mwServer = await new Promise(r => { const s = mwApp.listen(mwPort, '127.0.0.1', () => r(s)); });
  mwApp.locals.queue.start(5000);
  fs.writeFileSync(path.join(saDir, 'endpoint.json'), JSON.stringify({ url: saUrl, mcp: saUrl + '/mcp', pid: process.pid }));
  fs.writeFileSync(path.join(mwDir, 'endpoint.json'), JSON.stringify({ url: mwUrl, mcp: mwUrl + '/mcp', pid: process.pid }));

  const meta = readMeta(dir);
  writeMeta(dir, { ...meta, opened_at: new Date().toISOString() });
  log('runtime', { event: 'opened', dir, storyatom: saUrl, morpheus: mwUrl, migrations: local.applied.length });

  const saCall = (name, args = {}) => callTool({ store, morpheus, deps: {} }, LOCAL_USER, name, args);
  let mwRpcId = 0;
  const mwCall = async (name, args = {}) => {
    const r = await fetch(mwUrl + '/mcp', { method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream' },
      body: JSON.stringify({ jsonrpc: '2.0', id: ++mwRpcId, method: 'tools/call', params: { name, arguments: args } }) });
    return (await r.json()).result;
  };

  return {
    dir, store, saUrl, mwUrl, morpheus, local, mwLocal: mwApp.locals.local,
    meta: () => readMeta(dir),
    setMeta: patch => writeMeta(dir, { ...readMeta(dir), ...patch }),
    saCall, mwCall, pass,
    /** The Story Atom project this folder holds (one per folder), or null before the first source. */
    saProjectId: () => readMeta(dir)?.sa_project_id || null,
    async graph() {
      const pid = readMeta(dir)?.sa_project_id;
      if (!pid) return { graph: { project: { id: null, name: readMeta(dir)?.name }, timepoints: [], nodes: [], edges: [] }, job: null };
      const { graph } = await navigatorGraph(store, pid);
      return { graph, job: await pass.currentJob(store, pid) };
    },
    async close() {
      mwApp.locals.queue.stop();
      await new Promise(r => saServer.close(r)); await new Promise(r => mwServer.close(r));
      await store.close(); await local.close();
      for (const f of [path.join(saDir, 'endpoint.json'), path.join(mwDir, 'endpoint.json')]) try { fs.unlinkSync(f); } catch {}
      log('runtime', { event: 'closed', dir });
    },
  };
}
