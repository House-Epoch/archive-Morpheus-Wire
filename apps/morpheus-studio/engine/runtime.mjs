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

/** Pixel size from a WebP header (lossy VP8, lossless VP8L or extended VP8X). */
function webpSize(file) {
  const fd = fs.openSync(file, 'r'), b = Buffer.alloc(32);
  try { fs.readSync(fd, b, 0, 32, 0); } finally { fs.closeSync(fd); }
  if (b.toString('latin1', 0, 4) !== 'RIFF' || b.toString('latin1', 8, 12) !== 'WEBP') throw new Error('not webp');
  const kind = b.toString('latin1', 12, 16);
  if (kind === 'VP8 ') return { width: b.readUInt16LE(26) & 0x3fff, height: b.readUInt16LE(28) & 0x3fff };
  if (kind === 'VP8X') return { width: 1 + b.readUIntLE(24, 3), height: 1 + b.readUIntLE(27, 3) };
  if (kind === 'VP8L') { const v = b.readUInt32LE(21); return { width: (v & 0x3fff) + 1, height: ((v >> 14) & 0x3fff) + 1 }; }
  throw new Error('unknown webp');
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
    // the person's own media account: Morpheus Wire still dispatches ONLY jobs whose wave the person approved in the SDK card
    PROVIDER_DISPATCH_ENABLED: 'true',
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

  const saCall = (name, args = {}) => callTool({ store, morpheus, deps: {}, local: true }, LOCAL_USER, name, args);
  let mwRpcId = 0;
  const mwCall = async (name, args = {}) => {
    const r = await fetch(mwUrl + '/mcp', { method: 'POST', headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream' },
      body: JSON.stringify({ jsonrpc: '2.0', id: ++mwRpcId, method: 'tools/call', params: { name, arguments: args } }) });
    return (await r.json()).result;
  };

  // Story Atom's own decorator (service/sdk/graph-media.mjs) puts linked CLEAN media on the Navigator's nodes. Inputs come the way the
  // cloud bridge gets them: Morpheus Wire's project snapshot (clean media + current clean links only, so tagged copies never appear)
  // and the Story Atom store's workspace / node / time point rows. Previews are the WebP derivative MW writes next to each original,
  // served by this engine's /api/projects/:id/media/ route (same origin as the UI).
  const engineProjectId = path.basename(dir);   // projects.mjs: the engine project id is the folder name
  const decorateMedia = async (graph, pid) => {
    try {
      const { decorateGraphMedia } = await sa('service/sdk/graph-media.mjs');
      const [snap, workspaces, nodeRows, timeRows] = await Promise.all([
        local.repo.portal(LOCAL_USER, pid), store.list('sa_workspaces', { project_id: pid }),
        store.list('sa_nodes', { project_id: pid }, { order: 'id.asc' }), store.list('sa_time_points', { project_id: pid }, { order: 'order.asc' })]);
      const previews = {};
      for (const [media_id, signed] of Object.entries(snap.previews || {})) {
        const m = /\/local-media\/(.+?)(?:[?#].*)?$/.exec(String(signed)); if (!m) continue;
        const objectPath = m[1].split('/').map(decodeURIComponent).join('/');
        if (!objectPath.endsWith('.chat-preview.webp') || objectPath.includes('..')) continue;
        if (!fs.existsSync(path.join(local.mediaDir, ...objectPath.split('/')))) continue;   // only previews that exist on disk
        previews[media_id] = `/api/projects/${encodeURIComponent(engineProjectId)}/media/${m[1]}`;
      }
      // the snapshot carries no pixel size; the preview has the original's aspect ratio, which is all the Navigator uses
      const sizes = {};
      for (const media_id of Object.keys(previews)) {
        const m = /\/local-media\/(.+?)(?:[?#].*)?$/.exec(String(snap.previews[media_id]));
        try { sizes[media_id] = webpSize(path.join(local.mediaDir, ...m[1].split('/').map(decodeURIComponent))); } catch {}
      }
      const media = (snap.media || []).map(a => ({ ...a, variant: a.variant ?? 'clean',
        width: a.width ?? a.metadata?.width ?? sizes[a.media_id]?.width, height: a.height ?? a.metadata?.height ?? sizes[a.media_id]?.height }));
      decorateGraphMedia(graph, { media, links: snap.links || [], previews }, workspaces, nodeRows, timeRows);
    } catch (e) { log('runtime', { event: 'graph_media_failed', error: e.message }); }   // the graph stays usable without media
  };

  const adoptSaProject = async () => {
    const meta = readMeta(dir); if (meta?.sa_project_id) return meta.sa_project_id;
    const rows = await store.list('sa_projects', {}); if (rows.length !== 1) return null;
    writeMeta(dir, { ...readMeta(dir), sa_project_id: rows[0].id }); return rows[0].id;
  };

  return {
    dir, store, saUrl, mwUrl, morpheus, local, mwLocal: mwApp.locals.local,
    serviceToken,   // engine/approval.mjs calls Story Atom's SDK bridge with it (never logged, never sent to the UI)
    meta: () => readMeta(dir),
    setMeta: patch => writeMeta(dir, { ...readMeta(dir), ...patch }),
    saCall, mwCall, pass,
    /** The Story Atom project this folder holds (one per folder), or null before the first source. */
    // Music-only projects: the director creates the Story Atom project itself, so meta has none. If the local store holds exactly
    // one project, adopt it and persist it. saProjectId stays synchronous (its callers are), so a miss starts the adoption for the next call.
    saProjectId: () => { const id = readMeta(dir)?.sa_project_id || null; if (!id) adoptSaProject().catch(() => {}); return id; },
    async graph() {
      const pid = readMeta(dir)?.sa_project_id || await adoptSaProject();
      if (!pid) return { graph: { project: { id: null, name: readMeta(dir)?.name }, timepoints: [], nodes: [], edges: [] }, job: null };
      const { graph } = await navigatorGraph(store, pid);
      await decorateMedia(graph, pid);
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
