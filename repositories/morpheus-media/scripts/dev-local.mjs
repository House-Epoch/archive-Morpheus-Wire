// Local, no-auth development server for Morpheus Wire (LOCAL DEVELOPMENT ONLY; never deploy this).
//
//   node --env-file=<path to .env with OPENAI_API_KEY / HIGGSFIELD_API_KEY> scripts/dev-local.mjs
//   npm run dev:local                      (same, keys from the shell environment)
//
// What it does:
//   - PGlite database persisted in .dev-local/pg, the real SQL migrations applied in the test order (tests/helpers.js);
//     new migrations are applied on the next start and recorded in dev_local.migrations.
//   - The repository adapter of the tests (tests/stack.js makeRepo) with REAL storage: bytes under .dev-local/storage,
//     signed URLs http://localhost:<PORT>/dev-storage/<object path>, served by this process. PUT/POST to the signed
//     upload URL (reserve_media_upload's _meta.upload.signedUrl) stores the bytes and the storage.objects row that
//     finalize_media_upload checks.
//   - No sign-in: every /mcp request, with no bearer token or any bearer token, acts as the one dev owner (DEV_USER,
//     default user_ejdev). The override lives only here (repo.context / repo.identity / auth.getUser); src is unchanged.
//   - Refuses to start unless bound to a loopback host (127.0.0.1, localhost, ::1) and refuses non-loopback peers.
//   - Queue runner on (PROVIDER_DISPATCH_ENABLED, QUEUE_RUNNER_ENABLED): approved jobs go to the real provider.
//   - Higgsfield: production Morpheus speaks to Higgsfield only over its MCP server (mcp.higgsfield.ai), which requires
//     an OAuth grant. At start, a stored grant for the dev owner is checked (initialize + tools/list, free). Without one,
//     the script tries HIGGSFIELD_MCP_ACCESS_TOKEN, then HIGGSFIELD_API_KEY as a bearer (Higgsfield's MCP answers 401 to
//     the platform API key today), then, with HIGGSFIELD_API_KEY set (and DEV_HIGGSFIELD_PLATFORM not 0), the DEV-ONLY
//     PLATFORM PATH: scripts/dev-higgsfield-platform.mjs serves Higgsfield's tools (media_import_url, generate_image, generate_video,
//     jobs_wait) at http://127.0.0.1:<PORT>/dev/higgsfield-platform/mcp on top of the platform REST API the Studio uses
//     (POST marketing-studio/image/flare, GET requests/{id}/status, POST files/generate-upload-url), and Higgsfield
//     discovery points there. With REPLICATE_API_TOKEN set, every Nano Banana 2.1 image route is made on Replicate
//     google/nano-banana-2.1 by the app itself (src/core/execution/replicate-images.js, both search groundings on), as in production;
//     the other image routes, and nano routes without that token, run as GPT Image 2.5 Flare on that path (DEV_HF_FLARE_QUALITY,
//     default high). Video routes (Seedance 2.5, 480p) go to POST bytedance/seedance-2.5/reference-to-video on the same platform API;
//     Replicate is used only with DEV_VIDEO_PROVIDER=replicate (needs REPLICATE_API_TOKEN). Audio routes are refused at prepare
//     unless OPENAI_API_KEY enables the dev voiceover. The rest of the pipeline is the real one: route table,
//     waves, APPROVE, queue, input bridge, output vetting, dissecting and linking. A real sign-in replaces it: open
//     http://127.0.0.1:<PORT>/dev/providers/higgsfield/connect once. Grants are sealed with a dev PROVIDER_TOKEN_KEY kept
//     in .dev-local/provider-token.key.
//   - Whisper dialogue checks use OPENAI_API_KEY (api.openai.com transcriptions) when it is set.
//   - Story Atom: offline unless a shared dev link token is given. Offline, link_media / raise_flag / frame_flag are held
//     in the local outbox (never dropped); required_media, stale_set, graph_fields and press checks answer
//     story_atom_not_configured, so waves cannot be estimated. To link the local Story Atom (dev mode, SA_DEV_USER) start
//     this with DEV_SERVICE_TOKEN_FILE=.dev-local/story-atom-link.token (created with a random token if missing; or
//     DEV_SERVICE_TOKEN=<value>), and Story Atom with SA_DEV_INTERNAL_TOKEN_FILE=<the same file> and
//     MW_INTERNAL_URL=http://127.0.0.1:<PORT>. MW_DEV_SA_URL (default http://localhost:3216) must be a loopback origin.
//
// Never prints, logs or stores key values in plain text.
import express from 'express';
import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';
import { existsSync } from 'node:fs';
import { mkdir, readFile, readdir, rm, stat, writeFile } from 'node:fs/promises';
import { dirname, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { PGlite } from '@electric-sql/pglite';
import { createApp } from '../src/core/app.js';
import { SCOPES } from '../src/core/config.js';
import { isUserId } from '../src/core/ids.js';
import { discovery, providerById, providerClient, sealer } from '../src/core/providers.js';
import { OUTPUT_HOSTS, hostAllowed } from '../src/core/execution/provider-output.js';
import { PLATFORM_AS, PLATFORM_PATH, fileMediaStore, higgsfieldPlatform, platformMcpHandler } from './dev-higgsfield-platform.mjs';
import { storyAtom as storyAtomLink } from '../src/core/story-atom.js';
import { service } from '../src/service.js';
import { BOOTSTRAP_SQL, MIGRATIONS } from '../tests/helpers.js';
import { makeRepo } from '../tests/stack.js';

const env = process.env;
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const DIR = resolve(env.DEV_LOCAL_DIR || join(ROOT, '.dev-local'));
const PORT = Number(env.PORT || 3217);
const HOST = env.DEV_HOST || '127.0.0.1';
const DEV_USER = env.DEV_USER || 'user_ejdev';
const BUCKET = 'mwcp-media';
const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1']);
const LOOPBACK_PEERS = /^(127\.\d+\.\d+\.\d+|::1|::ffff:127\.\d+\.\d+\.\d+)$/;
const log = entry => console.log(JSON.stringify({ at: new Date().toISOString(), ...entry }));
const die = message => { console.error('dev-local: ' + message); process.exit(1); };

if (!LOOPBACK_HOSTS.has(HOST)) die('refusing to start: DEV_HOST must be 127.0.0.1, localhost or ::1 (got ' + HOST + '). This server has no sign-in.');
if (!Number.isInteger(PORT) || PORT < 1 || PORT > 65535) die('invalid PORT');
if (!isUserId(DEV_USER)) die('DEV_USER must look like user_<name> (Story Atom user id)');

// Keys are read once into this process and removed from the environment, so child processes (ffmpeg) never inherit
// them and nothing here can reach a cloud database: the Supabase variables of a shared .env are dropped unused.
const keys = { openai: env.OPENAI_API_KEY || '', higgsfield: env.HIGGSFIELD_API_KEY || '', higgsfieldMcp: env.HIGGSFIELD_MCP_ACCESS_TOKEN || '', replicate: env.REPLICATE_API_TOKEN || '', service: env.DEV_SERVICE_TOKEN || '' };
const PLATFORM = Boolean(keys.higgsfield) && env.DEV_HIGGSFIELD_PLATFORM !== '0';
for (const k of Object.keys(env)) if (/^SUPABASE_/.test(k) || /(KEY|TOKEN|SECRET|PASSWORD)$/.test(k)) delete env[k];

const BASE = 'http://' + (HOST === '::1' ? '[::1]' : HOST) + ':' + PORT; // signed storage URLs on exact bound host
const LOCAL = 'http://127.0.0.1:' + PORT; // provider OAuth callback (RFC 8252 loopback literal)

await mkdir(join(DIR, 'storage'), { recursive: true });

// ---- Story Atom link token: DEV_SERVICE_TOKEN, or a file both local services read (created once, random, never printed). ----
if (!keys.service && env.DEV_SERVICE_TOKEN_FILE) {
  const file = resolve(env.DEV_SERVICE_TOKEN_FILE);
  if (!existsSync(file)) { await mkdir(dirname(file), { recursive: true }); await writeFile(file, randomBytes(32).toString('base64url'), { mode: 0o600 }); log({ event: 'dev_link_token_created', file }); }
  keys.service = (await readFile(file, 'utf8')).trim();
}

// ---- Dev secret: seals provider grants and signs upload URLs. Generated once, kept locally, never printed. ----
const keyFile = join(DIR, 'provider-token.key');
if (!existsSync(keyFile)) await writeFile(keyFile, randomBytes(32).toString('base64'), { mode: 0o600 });
const providerTokenKey = (await readFile(keyFile, 'utf8')).trim();
const uploadKey = createHmac('sha256', Buffer.from(providerTokenKey, 'base64')).update('dev-storage-upload').digest();

// ---- Database: PGlite on disk, migrations applied like tests/helpers.js fixture() (without its test seed). ----
const db = new PGlite(join(DIR, 'pg'));
await db.waitReady;
if (!(await db.query("select 1 from pg_namespace where nspname='dev_local'")).rows.length) {
  await db.exec(BOOTSTRAP_SQL + 'create schema dev_local;create table dev_local.migrations(name text primary key,applied_at timestamptz not null default now());');
  log({ event: 'dev_db_created', dir: join(DIR, 'pg') });
}
// The media deletion guard migration attaches Story Atom's sa_project_write_guard(), which production shares from Story Atom's
// migrations. This database has no Story Atom tables, so it is stubbed here; the local Story Atom keeps its own deletion lock.
await db.exec('create or replace function public.sa_project_write_guard() returns trigger language plpgsql as $$ begin return new; end $$;');
const files = (await readdir(join(ROOT, 'migrations'))).filter(f => f.endsWith('.sql')).map(f => f.slice(0, -4)).sort();
const order = [...MIGRATIONS, ...files.filter(f => !MIGRATIONS.includes(f))];
const applied = new Set((await db.query('select name from dev_local.migrations')).rows.map(r => r.name));
for (const name of order) {
  if (applied.has(name)) continue;
  await db.exec(await readFile(join(ROOT, 'migrations', name + '.sql'), 'utf8'));
  await db.query('insert into dev_local.migrations(name) values($1)', [name]);
  log({ event: 'dev_migration_applied', name });
}

// ---- Storage: real bytes on disk, storage.objects rows for the finalize check, local signed URLs. ----
const STORAGE = join(DIR, 'storage');
function objectFile(path) {
  const parts = String(path).split('/');
  if (!parts.length || parts.some(p => !p || p === '.' || p === '..' || /[\\:*?"<>|\0]/.test(p))) throw Object.assign(Error('invalid object path'), { status: 400 });
  const file = resolve(STORAGE, ...parts);
  if (!file.startsWith(STORAGE + sep)) throw Object.assign(Error('invalid object path'), { status: 400 });
  return file;
}
const encodePath = path => String(path).split('/').map(encodeURIComponent).join('/');
const signUpload = (path, exp) => createHmac('sha256', uploadKey).update(path + '\n' + exp).digest('base64url');
const uploadValid = (path, exp, token) => {
  if (!/^\d{1,13}$/.test(String(exp || '')) || Number(exp) < Date.now() || typeof token !== 'string') return false;
  const a = Buffer.from(signUpload(path, exp)), b = Buffer.from(token);
  return a.length === b.length && timingSafeEqual(a, b);
};
const exists = async file => Boolean(await stat(file).catch(() => null));
async function putObject(path, bytes, contentType) {
  const file = objectFile(path);
  await mkdir(dirname(file), { recursive: true });
  await writeFile(file, bytes);
  await db.query("delete from storage.objects where bucket_id=$1 and name=$2", [BUCKET, path]);
  await db.query("insert into storage.objects(bucket_id,name,metadata) values($1,$2,$3::jsonb)", [BUCKET, path, JSON.stringify({ size: bytes.length, mimetype: contentType })]);
}
const toBuffer = async body => Buffer.isBuffer(body) ? body : body instanceof Blob ? Buffer.from(await body.arrayBuffer()) : Buffer.from(body);
const bucketApi = {
  createSignedUploadUrl: async path => {
    const exp = Date.now() + 2 * 3600_000, token = signUpload(path, exp);
    return { data: { path, token, signedUrl: BASE + '/dev-storage/' + encodePath(path) + '?exp=' + exp + '&token=' + token }, error: null };
  },
  createSignedUrl: async path => ({ data: { signedUrl: BASE + '/dev-storage/' + encodePath(path) }, error: null }),
  // Like Supabase: a path with no stored object answers with a per-row error and no URL.
  createSignedUrls: async paths => ({ data: await Promise.all(paths.map(async path => await exists(objectFile(path))
    ? { path, signedUrl: BASE + '/dev-storage/' + encodePath(path), error: null } : { path, signedUrl: null, error: 'Object not found' })), error: null }),
  upload: async (path, body, { contentType, upsert } = {}) => {
    try {
      if (!upsert && await exists(objectFile(path))) return { data: null, error: Object.assign(Error('The resource already exists'), { statusCode: '409' }) };
      await putObject(path, await toBuffer(body), contentType || 'application/octet-stream');
      return { data: { path }, error: null };
    } catch (error) { return { data: null, error }; }
  },
  remove: async paths => {
    try {
      for (const path of paths) { await rm(objectFile(path), { force: true }); await db.query("delete from storage.objects where bucket_id=$1 and name=$2", [BUCKET, path]); }
      return { data: paths, error: null };
    } catch (error) { return { data: null, error }; }
  },
  download: async path => {
    try { return { data: new Blob([await readFile(objectFile(path))]), error: null }; }
    catch (error) { return { data: null, error }; }
  },
};
const storage = { from: bucket => { if (bucket !== BUCKET) throw Error('Unexpected bucket ' + bucket); return bucketApi; } };

// ---- Identity: one dev owner, whatever token is presented (dev script only). ----
const devAuth = { getUser: async () => ({ data: { user: { id: '00000000-0000-4000-8000-00000000de00', email_confirmed_at: '2026-01-01T00:00:00Z', app_metadata: { user_id: DEV_USER } } }, error: null }) };
const base = makeRepo(db, { auth: devAuth, storage });
const repo = {
  ...base,
  identity: async () => DEV_USER,
  // client_id per presented token, so two local clients keep their own negotiated profile; the owner is always DEV_USER.
  context: async token => ({ owner: DEV_USER, client_id: 'dev_' + createHash('sha256').update(token).digest('hex').slice(0, 16), client_name: null, scopes: [...SCOPES] }),
};

// ---- Story Atom link: offline (handoffs held) unless a shared dev service token is given. ----
const SA_URL = (env.MW_DEV_SA_URL || 'http://localhost:3216').replace(/\/$/, '');
if (keys.service && !/^\S{32,4096}$/.test(keys.service)) die('DEV_SERVICE_TOKEN must be at least 32 characters without spaces');
// The link token is sent only to a Story Atom on this machine.
if (keys.service && !/^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d{1,5})?$/.test(SA_URL)) die('MW_DEV_SA_URL must be a loopback origin (http://localhost:<port>) when the Story Atom link is on');
const storyAtom = keys.service ? storyAtomLink({ url: SA_URL, serviceToken: keys.service, repo, log }) : undefined;

// ---- The real app, configured for this machine only. ----
const appEnv = {
  NODE_ENV: 'development',
  PUBLIC_ORIGIN: 'https://localhost', // loadConfig accepts only https origins; nothing listens there.
  PROVIDER_TOKEN_KEY: providerTokenKey,
  // MW_DEV_NO_DISPATCH=1 turns the queue runner and provider dispatch off (proof runs that must never submit paid work).
  PROVIDER_DISPATCH_ENABLED: env.MW_DEV_NO_DISPATCH === '1' ? 'false' : 'true',
  QUEUE_RUNNER_ENABLED: env.MW_DEV_NO_DISPATCH === '1' ? 'false' : 'true', ROUTES_NOT_READY: env.ROUTES_NOT_READY ?? '',
  ...(keys.service ? { SERVICE_TOKEN: keys.service } : {}),
  ...(keys.openai ? { OPENAI_API_KEY: keys.openai, ...(env.OPENAI_IMAGE_MODEL ? { OPENAI_IMAGE_MODEL: env.OPENAI_IMAGE_MODEL } : {}) } : {}),
  // Nano Banana 2.1 image routes on Replicate (the app's own path, the same as production).
  ...(keys.replicate ? { REPLICATE_API_TOKEN: keys.replicate } : {}),
  ...(keys.openai ? { WHISPER_URL: 'https://api.openai.com/v1/audio/transcriptions', WHISPER_API_KEY: keys.openai, WHISPER_MODEL: env.WHISPER_MODEL || 'whisper-1' } : {}),
  ...(env.FFMPEG_PATH ? { FFMPEG_PATH: env.FFMPEG_PATH } : {}),
  ...(env.FFPROBE_PATH ? { FFPROBE_PATH: env.FFPROBE_PATH } : {}),
  ...(env.PROVIDER_OUTPUT_HOSTS_JSON ? { PROVIDER_OUTPUT_HOSTS_JSON: env.PROVIDER_OUTPUT_HOSTS_JSON } : {}),
};
// ---- Higgsfield platform path (dev only): the platform API behind Higgsfield's MCP tool contract, served on this port. ----
const extraHosts = (() => { try { const x = JSON.parse(env.PROVIDER_OUTPUT_HOSTS_JSON || '{}'); return Array.isArray(x?.higgsfield) ? x.higgsfield : []; } catch { return []; } })();
const platformToken = createHmac('sha256', Buffer.from(providerTokenKey, 'base64')).update('dev-higgsfield-platform').digest('base64url');
// An input reaches the adapter as a five-minute signed URL of this server's own storage; it is read from disk here.
async function readInput(url) {
  const u = new URL(url);
  if (![BASE, LOCAL].includes(u.origin) || !u.pathname.startsWith('/dev-storage/')) throw Error('not_dev_storage');
  const path = u.pathname.slice('/dev-storage/'.length).split('/').map(decodeURIComponent).join('/');
  const file = objectFile(path);
  if (!await exists(file)) throw Error('not_found');
  const row = (await db.query("select metadata->>'mimetype' type from storage.objects where bucket_id=$1 and name=$2", [BUCKET, path])).rows[0];
  return { bytes: await readFile(file), mime: row?.type || 'application/octet-stream' };
}
const platform = PLATFORM ? higgsfieldPlatform({ key: keys.higgsfield, videoProvider: env.DEV_VIDEO_PROVIDER === 'replicate' ? 'replicate' : 'higgsfield', replicateKey: keys.replicate, openaiKey: keys.openai, readInput, media: fileMediaStore(join(DIR, 'higgsfield-platform-media.json')), log,
  quality: env.DEV_HF_FLARE_QUALITY || 'high', outputHostAllowed: host => hostAllowed(host, [...OUTPUT_HOSTS.higgsfield, ...extraHosts]) }) : null;
const platformGrant = async () => PLATFORM && (await repo.provider('conn_get', { owner: DEV_USER, provider: 'higgsfield' }))?.authorization_server === PLATFORM_AS;
// Discovery: Higgsfield resolves to the local platform adapter only while the dev owner's grant is the platform one.
const realDiscover = discovery();
const discover = async p => (p.id === 'higgsfield' && await platformGrant() ? { resource: LOCAL + PLATFORM_PATH, issuer: PLATFORM_AS, as: {} } : realDiscover(p));
const app = createApp({ env: appEnv, service: { ...service, ui: service.ui || '<!doctype html><title>Morpheus Wire</title>' }, repo, discover, storyAtom });

// The provider OAuth client for the dev connect flow: same store and sealing, callback on this loopback server. The sign-in
// always uses the provider's real discovery; checks use the app's (which may be the platform adapter).
const sealed = sealer(providerTokenKey);
const devConfig = { issuer: LOCAL, homepage: null, version: service.version };
const devProviders = providerClient({ config: devConfig, store: repo.provider, sealed, discover: realDiscover });
const checkProviders = providerClient({ config: devConfig, store: repo.provider, sealed, discover });
const appRedirect = p => 'https://localhost/providers/' + p.id + '/callback';
const higgsfield = providerById('higgsfield');
const providerState = { higgsfield: { state: 'unknown' } };

async function checkProvider(p) {
  try {
    const out = await checkProviders.check(p, DEV_USER);
    const mode = p.id === 'higgsfield' && await platformGrant() ? 'platform_api' : 'mcp';
    providerState[p.id] = { state: 'ready', mode, tools: out.tools.length, server: out.server };
  } catch (error) {
    providerState[p.id] = { state: error.message === 'provider_not_connected' ? 'not_connected' : 'error', code: error.message,
      connect: LOCAL + '/dev/providers/' + p.id + '/connect' };
  }
  return providerState[p.id];
}
// A bearer Higgsfield's MCP server accepts (free initialize). Used to try the platform API key without an OAuth step.
async function acceptedBearer(token) {
  try {
    const r = await fetch(higgsfield.mcpUrl, { method: 'POST', signal: AbortSignal.timeout(10000), redirect: 'error',
      headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream', authorization: 'Bearer ' + token, 'mcp-protocol-version': '2025-06-18' },
      body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'morpheus-wire-dev', version: service.version } } }) });
    await r.body?.cancel();
    return r.ok;
  } catch { return false; }
}
const seedGrant = (p, token, source) => repo.provider('conn_put', { owner: DEV_USER, provider: p.id, authorization_server: 'dev-local:' + source, client_id: 'dev-local',
  access_enc: sealed.seal(token), refresh_enc: null, expires_at: null, scope: p.scopes.join(' ') });

async function prepareHiggsfield() {
  let known = await repo.provider('conn_get', { owner: DEV_USER, provider: higgsfield.id });
  // The platform grant is decided again at every start: a real grant or MCP token found since then wins over it.
  if (known?.authorization_server === PLATFORM_AS) known = null;
  if (!known && keys.higgsfieldMcp) { await seedGrant(higgsfield, keys.higgsfieldMcp, 'mcp_token'); log({ event: 'dev_provider_seeded', provider: 'higgsfield', source: 'HIGGSFIELD_MCP_ACCESS_TOKEN' }); }
  else if (!known && keys.higgsfield) {
    const ok = await acceptedBearer(keys.higgsfield);
    log({ event: 'dev_provider_api_key', provider: 'higgsfield', present: true, accepted_by_mcp: ok });
    if (ok) await seedGrant(higgsfield, keys.higgsfield, 'api_key');
    else if (PLATFORM) { await seedGrant(higgsfield, platformToken, 'higgsfield_platform'); log({ event: 'dev_provider_seeded', provider: 'higgsfield', source: 'platform_api', endpoint: LOCAL + PLATFORM_PATH }); }
  }
  // A platform grant left from an earlier start with the platform path now off: removed, so nothing points at it.
  if (!PLATFORM && !known && (await repo.provider('conn_get', { owner: DEV_USER, provider: higgsfield.id }))?.authorization_server === PLATFORM_AS)
    await repo.provider('conn_delete', { owner: DEV_USER, provider: higgsfield.id });
  const state = await checkProvider(higgsfield);
  log({ event: 'dev_provider', provider: 'higgsfield', ...state, api_key_present: Boolean(keys.higgsfield) });
}

// ---- The outer server: loopback guard, dev storage, dev provider connect, no-auth /mcp, then the real app. ----
const outer = express();
outer.disable('x-powered-by');
outer.use((req, res, next) => LOOPBACK_PEERS.test(req.socket.remoteAddress || '') ? next() : res.status(403).json({ error: 'loopback_only' }));
// DNS rebinding and cross-site calls: a page on another site can reach a loopback port from the person's browser. Only a
// loopback Host (this port) is served, and a browser Origin, when sent, must be a loopback page (the local Studio).
const LOOPBACK_HOST_RE = new RegExp('^(localhost|127\\.0\\.0\\.1|\\[::1\\]):' + PORT + '$');
const LOOPBACK_ORIGIN_RE = /^http:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d{1,5})?$/;
outer.use((req, res, next) => {
  if (!LOOPBACK_HOST_RE.test(req.get('host') || '')) return res.status(403).json({ error: 'loopback_host_only' });
  const origin = req.get('origin');
  if (origin && !LOOPBACK_ORIGIN_RE.test(origin)) return res.status(403).json({ error: 'cross_site_origin' });
  next();
});

outer.use('/dev-storage', express.raw({ type: () => true, limit: '200mb' }), async (req, res) => {
  const origin = req.get('origin');
  res.set({ ...(origin ? { 'Access-Control-Allow-Origin': origin, Vary: 'Origin' } : {}), 'Access-Control-Allow-Methods': 'GET, HEAD, PUT, POST, OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type, x-upsert, Authorization', 'Cache-Control': 'no-store' });
  if (req.method === 'OPTIONS') return res.sendStatus(204);
  let path, file;
  try { path = req.path.slice(1).split('/').map(decodeURIComponent).join('/'); file = objectFile(path); }
  catch { return res.status(400).json({ error: 'invalid_path' }); }
  try {
    if (req.method === 'GET' || req.method === 'HEAD') {
      if (!await exists(file)) return res.status(404).json({ error: 'not_found' });
      const row = (await db.query("select metadata->>'mimetype' type from storage.objects where bucket_id=$1 and name=$2", [BUCKET, path])).rows[0];
      return res.type(row?.type || 'application/octet-stream').send(await readFile(file));
    }
    if (req.method !== 'PUT' && req.method !== 'POST') return res.status(405).json({ error: 'method_not_allowed' });
    if (!uploadValid(path, req.query.exp, req.query.token)) return res.status(403).json({ error: 'invalid_upload_signature' });
    let bytes = Buffer.isBuffer(req.body) ? req.body : Buffer.alloc(0);
    let type = String(req.get('content-type') || 'application/octet-stream').split(';')[0].trim();
    if (/^multipart\/form-data/i.test(req.get('content-type') || '')) {
      const form = await new Response(bytes, { headers: { 'content-type': req.get('content-type') } }).formData();
      const part = [...form.values()].find(v => v instanceof Blob);
      if (!part) return res.status(400).json({ error: 'no_file' });
      bytes = Buffer.from(await part.arrayBuffer());
      type = part.type || 'application/octet-stream';
    }
    if (!bytes.length) return res.status(400).json({ error: 'empty_body' });
    if (await exists(file) && req.get('x-upsert') !== 'true') return res.status(409).json({ error: 'Duplicate', message: 'The resource already exists' });
    await putObject(path, bytes, type);
    log({ event: 'dev_storage_upload', path, size: bytes.length, type });
    return res.json({ Key: BUCKET + '/' + path, path });
  } catch (error) { log({ event: 'dev_storage_failed', code: error.message }); return res.status(500).json({ error: 'storage_failed' }); }
});

outer.get('/dev/status', async (_q, res) => res.json({ owner: DEV_USER, mcp: LOCAL + '/mcp', storage: BASE + '/dev-storage/<object path>',
  story_atom: keys.service ? { mode: 'linked', url: SA_URL, ...app.locals.storyAtom.status() } : { mode: 'offline_held' }, providers: providerState }));
outer.get('/dev/providers/:provider/connect', async (req, res) => {
  const p = providerById(req.params.provider);
  if (!p) return res.status(404).json({ error: 'not_found' });
  try { res.redirect(302, (await devProviders.start(p, DEV_USER, null)).url); }
  catch (error) { log({ event: 'dev_provider_connect_failed', provider: p.id, code: error.message }); res.status(502).type('text').send('Could not start the ' + p.name + ' sign-in: ' + error.message); }
});
// The provider redirects here (the dev client's redirect_uri). The grant is stored for the dev owner, and the client
// registration is also recorded under the app's own redirect so the app's token refresh finds it.
outer.get('/providers/:provider/callback', async (req, res) => {
  const p = providerById(req.params.provider);
  if (!p) return res.status(404).json({ error: 'not_found' });
  const state = String(req.query.state || ''), code = String(req.query.code || '');
  try {
    if (req.query.error) throw Error('provider said ' + String(req.query.error).slice(0, 60));
    if (!/^[A-Za-z0-9_-]{43}$/.test(state) || !code) throw Error('invalid_request');
    const auth = await devProviders.take(p, state);
    if (!auth) throw Error('sign-in expired; start again');
    await devProviders.exchange(p, auth, code);
    const d = await realDiscover(p);
    const known = await repo.provider('client_get', { provider: p.id, authorization_server: d.issuer, redirect_uri: LOCAL + '/providers/' + p.id + '/callback' });
    if (known) await repo.provider('client_put', { provider: p.id, authorization_server: d.issuer, redirect_uri: appRedirect(p), client_id: known.client_id, client_secret_enc: known.client_secret_enc });
    const s = await checkProvider(p);
    log({ event: 'dev_provider_connected', provider: p.id, ...s });
    res.type('text').send(p.name + ' connected for ' + DEV_USER + ' (' + s.state + '). You can close this tab.');
  } catch (error) {
    log({ event: 'dev_provider_callback_failed', provider: p.id, code: error.message });
    res.status(400).type('text').send(p.name + ' sign-in failed: ' + error.message);
  }
});

// The Higgsfield platform adapter's MCP endpoint (only the dev platform grant's bearer may call it).
if (platform) outer.all(PLATFORM_PATH, express.json({ limit: '1mb' }), platformMcpHandler({ token: platformToken, platform, version: service.version }));

// No sign-in: any or no bearer becomes a well-formed local token; repo.context maps every token to DEV_USER.
outer.use('/mcp', (req, _res, next) => {
  const presented = req.get('authorization') || 'anonymous';
  req.headers.authorization = 'Bearer ' + createHash('sha256').update('dev-local:' + presented).digest('base64url');
  next();
});
outer.use((req, res, next) => app(req, res, next));

const server = outer.listen(PORT, HOST, async () => {
  await prepareHiggsfield().catch(error => log({ event: 'dev_provider', provider: 'higgsfield', state: 'error', code: error.message }));
  const linked = keys.service ? await app.locals.storyAtom.probe() : false;
  if (app.locals.queueRunner) app.locals.queue.start(Number(env.QUEUE_INTERVAL_MS || 5000));
  log({ event: 'dev_local_ready', mcp: LOCAL + '/mcp', host: HOST, port: PORT, owner: DEV_USER, storage: BASE + '/dev-storage/<object path>',
    story_atom: keys.service ? 'linked ' + SA_URL + ' (' + (linked ? 'connected' : 'unreachable') + ')' : 'offline (handoffs held in outbox)', queue_runner: Boolean(app.locals.queueRunner),
    higgsfield: providerState.higgsfield.state, higgsfield_mode: providerState.higgsfield.mode ?? null, whisper: Boolean(keys.openai), data: DIR });
  console.log('Morpheus Wire dev server ready: ' + LOCAL + '/mcp (owner ' + DEV_USER + ', no auth, loopback only)');
});
server.on('error', error => die('listen failed: ' + error.message));
server.requestTimeout = 120000;
server.headersTimeout = 15000;
server.keepAliveTimeout = 5000;
const shutdown = () => {
  app.locals.queue.stop();
  server.close(async () => { await db.close().catch(() => {}); process.exit(0); });
  setTimeout(() => process.exit(1), 10000).unref();
};
process.on('SIGTERM', shutdown);
process.on('SIGINT', shutdown);
