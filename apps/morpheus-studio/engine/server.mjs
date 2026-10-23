#!/usr/bin/env node
// MORPHEUS WIRE ENGINE: the app's local backend. Loopback only. The UI (Vite dev server or Electron) talks to it over
// /api (JSON) and /api/events (server-sent events). It owns every open project (one writer per project folder).
//   node engine/server.mjs [--port 7700]       MORPHEUS_PROJECTS_DIR overrides where projects live
import fs from 'node:fs';
import path from 'node:path';
import { createServer } from 'node:http';
import { cr, mw, ROOTS, STUDIO } from './deps.mjs';
import { PROJECTS_ROOT, listProjects, createProject, projectDir, addSourceFile, readMeta } from './projects.mjs';
import { openRuntime } from './runtime.mjs';
import { runStage1, runStage2, STAGE1_DEFAULTS } from './pregraph.mjs';
import { openChat } from './chat.mjs';
import { importConnections, mediaStatus, startConnect, finishConnect, checkConnection, disconnect } from './media.mjs';
import { renderTimeline } from './render.mjs';

const PORT = Number(process.argv.includes('--port') ? process.argv[process.argv.indexOf('--port') + 1] : process.env.MORPHEUS_ENGINE_PORT || 7700);
const { CliRouter } = await cr('router.js');
const router = new CliRouter();

// ---------- events (SSE) ----------
const clients = new Set();
let seq = 0;
const log = (src, rec) => console.log(JSON.stringify({ src, ...rec }));
const QUIET = new Set(['stage1_progress', 'stage1_pool', 'stage2_progress', 'provider_progress', 'render_progress']);   // frequent; UI only
const emit = (project, ev) => {
  const msg = `id: ${++seq}\ndata: ${JSON.stringify({ project, at: Date.now(), ...ev })}\n\n`;
  for (const c of clients) c.write(msg);
  if (!QUIET.has(ev.type)) log('event', { project, ...ev, text: ev.text ? String(ev.text).slice(0, 600) : undefined });
};

// ---------- open projects ----------
const open = new Map();   // id -> { rt, chat, jobs: {stage1?, stage2?, chat?} }
async function ensureOpen(id) {
  if (open.has(id)) return open.get(id);
  const rt = await openRuntime(projectDir(id), { log, enginePort: PORT });
  await importConnections(rt).catch(e => log('media', { event: 'import_failed', error: e.message }));
  const entry = { rt, chat: null, jobs: {} };
  open.set(id, entry);
  emit(id, { type: 'project_opened', storyatom: rt.saUrl, morpheus: rt.mwUrl });
  return entry;
}
/** Connected CLIs that can drive the project's tools (chat, Stage 2): signed in AND able to load the local MCP per call. */
// the chat and Stage 2 need a connected CLI that can load the project's tools (MCP_CAPABLE, below)
async function connected() { const s = await router.statusAll(); return Object.values(s).filter(p => p.state === 'connected' && MCP_CAPABLE.has(p.provider)).map(p => p.provider); }
async function chatOf(id) {
  const e = await ensureOpen(id);
  if (!e.chat) e.chat = await openChat(e.rt, { connectedProviders: await connected(), router });
  return e.chat;
}
/** Run a long job in the background, one per kind per project; progress and the end go out as events. */
function background(id, kind, fn) {
  const e = open.get(id);
  if (e.jobs[kind]) throw Object.assign(new Error('ALREADY_RUNNING'), { status: 409 });
  e.jobs[kind] = fn().catch(err => { emit(id, { type: kind + '_error', error: String(err?.message || err) }); }).finally(() => { delete e.jobs[kind]; });
  return { started: kind };
}

// ---------- http ----------
// Pages this engine answers: its own (served from loopback on any port: Vite dev server, the engine itself) and Electron's.
const ALLOWED_ORIGINS = { has: o => /^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(o) || o === 'app://morpheus' || o === 'null' };
const send = (res, status, body, origin) => {
  res.writeHead(status, { 'content-type': 'application/json', ...(origin && ALLOWED_ORIGINS.has(origin) ? { 'access-control-allow-origin': origin, vary: 'origin' } : {}) });
  res.end(JSON.stringify(body));
};
const readJson = req => new Promise((resolve, reject) => { let s = ''; req.on('data', d => { s += d; if (s.length > 2e6) reject(new Error('TOO_LARGE')); }); req.on('end', () => { try { resolve(s ? JSON.parse(s) : {}); } catch { reject(Object.assign(new Error('BAD_JSON'), { status: 400 })); } }); });
const readBytes = (req, max = 200e6) => new Promise((resolve, reject) => { const parts = []; let n = 0; req.on('data', d => { n += d.length; if (n > max) reject(new Error('TOO_LARGE')); else parts.push(d); }); req.on('end', () => resolve(Buffer.concat(parts))); });

const routes = [];
const route = (method, pattern, fn) => routes.push({ method, re: new RegExp('^' + pattern.replace(/:(\w+)/g, '(?<$1>[^/]+)') + '$'), fn });

route('GET', '/api/health', async () => ({ ok: true, engine: 'morpheus-wire-local', projects_root: PROJECTS_ROOT, deps: ROOTS, open: [...open.keys()] }));

// providers: the INSTALL -> AUTHORIZE -> CONNECTED button
// mcp: this CLI can load the project's local Story Atom + Morpheus Wire tools through cli-route (process/isolation.ts mcpArgs)
const MCP_CAPABLE = new Set(['claude', 'codex']);
route('GET', '/api/providers', async () => ({ providers: Object.values(await router.statusAll()).map(p => ({ ...p, mcp: MCP_CAPABLE.has(p.provider) })), stage1_defaults: STAGE1_DEFAULTS }));
route('POST', '/api/providers/:id/install', async ({ id }) => router.install(id, { onProgress: m => emit(null, { type: 'provider_progress', provider: id, message: m }) }));
route('POST', '/api/providers/:id/authorize', async ({ id }) => router.authorize(id, { onProgress: m => emit(null, { type: 'provider_progress', provider: id, message: m }) }));

// media providers (the person's own Higgsfield / Runway account). The provider client runs inside a project's runtime.
const anyRuntime = async projectId => {
  if (projectId) return (await ensureOpen(projectId)).rt;
  const first = open.values().next().value;
  if (first) return first.rt;
  const p = listProjects()[0];
  if (!p) throw Object.assign(new Error('Create a project first'), { status: 409 });
  return (await ensureOpen(p.id)).rt;
};
route('GET', '/api/media', async (_p, _b, _req, url) => mediaStatus(await anyRuntime(url.searchParams.get('project'))));
route('POST', '/api/media/:provider/connect', async ({ provider }, body, req) => startConnect(await anyRuntime(body.project), provider, req.headers.origin || body.return_origin));
route('POST', '/api/media/:provider/check', async ({ provider }, body) => checkConnection(await anyRuntime(body.project), provider));
route('POST', '/api/media/:provider/disconnect', async ({ provider }, body) => disconnect(await anyRuntime(body.project), provider));
// the provider sends the browser back here (loopback redirect); the sign-in was started in one of the open projects
route('GET', '/api/media/:provider/callback', async ({ provider }, _b, _req, url, res) => {
  const q = Object.fromEntries(url.searchParams);
  let result = { ok: false, reason: 'not_started_here', back: null };
  for (const [, e] of open) {
    try { result = await finishConnect(e.rt, provider, q); if (result.ok || result.back) break; } catch (err) { result = { ok: false, reason: err.message, back: null }; }
  }
  emit(null, { type: 'media_connection', provider, ok: result.ok, reason: result.reason });
  const back = (result.back || `http://127.0.0.1:${PORT}`) + `/?media=${provider}&status=${result.ok ? 'connected' : 'error'}${result.reason ? '&reason=' + encodeURIComponent(result.reason) : ''}`;
  res.writeHead(302, { location: back }); res.end();
  return undefined;
});

// projects
route('GET', '/api/projects', async () => ({ root: PROJECTS_ROOT, projects: listProjects().map(p => ({ ...p, open: open.has(p.id) })) }));
route('POST', '/api/projects', async (_, body) => createProject({ name: body.name, kind: body.kind }));
route('POST', '/api/projects/:id/open', async ({ id }) => {
  const e = await ensureOpen(id);
  // opening a project resumes its one conversation and works through any queued task without being asked
  const queued = pendingTasks(e.rt.dir);
  if (queued && !e.jobs.chat) background(id, 'chat', async () => {
    const c = await chatOf(id);
    emit(id, { type: 'chat_resume', queued });
    const r = await c.open();
    for (const t of r.tasksRun) emit(id, { type: 'chat_reply', status: t.status, text: t.text, error: t.error, task: true, graph_changed: true });
    emit(id, { type: 'chat_resumed', session: r.sessionId, resumed: r.resumed, tasks_run: r.tasksRun.length });
  });
  return { ...e.rt.meta(), id, storyatom: e.rt.saUrl, morpheus: e.rt.mwUrl, running: Object.keys(e.jobs), queued_tasks: queued };
});
const pendingTasks = dir => { try { return fs.readFileSync(path.join(dir, '.morpheus', 'tasks', 'queue.jsonl'), 'utf8').split(/\r?\n/).filter(Boolean).map(l => JSON.parse(l)).filter(t => !t.status || t.status === 'queued').length; } catch { return 0; } };
route('POST', '/api/projects/:id/close', async ({ id }) => { const e = open.get(id); if (e) { await e.rt.close(); open.delete(id); } return { closed: id }; });
route('GET', '/api/projects/:id/graph', async ({ id }) => (await ensureOpen(id)).rt.graph());

// source: raw bytes (any file), saved into <project>/source, then ingested by Story Atom (docx/pdf/fdx/txt -> text -> time points)
route('POST', '/api/projects/:id/source', async ({ id }, _b, req, url) => {
  const e = await ensureOpen(id);
  const bytes = await readBytes(req);
  if (!bytes.length) throw Object.assign(new Error('EMPTY_FILE'), { status: 400 });
  const file = addSourceFile(e.rt.dir, url.searchParams.get('name') || 'source.txt', bytes);
  if (/\.(mp3|wav|m4a|aac|ogg|flac|mp4|mov|webm)$/i.test(file)) {   // a song or clip is media for the timeline, not text for the graph
    const meta = e.rt.meta();
    e.rt.setMeta({ sources: [...(meta.sources || []), { file: path.relative(e.rt.dir, file), added_at: new Date().toISOString(), media: true }] });
    emit(id, { type: 'source_added', file: path.basename(file), media: true });
    return { file: path.basename(file), media: true, project_id: meta.sa_project_id };
  }
  const pid = e.rt.saProjectId();
  const r = pid ? await e.rt.saCall('story_atom_add_source', { project_id: pid, source_path: file })
    : await e.rt.saCall('story_atom_start', { source_path: file, name: e.rt.meta().name });
  const meta = e.rt.meta();
  e.rt.setMeta({ sa_project_id: meta.sa_project_id || r.project_id, sources: [...(meta.sources || []), { file: path.relative(e.rt.dir, file), added_at: new Date().toISOString() }] });
  emit(id, { type: 'source_added', file: path.basename(file), project_id: r.project_id, graph_changed: true });
  return { project_id: r.project_id, run: r.run, file: path.basename(file) };
});

// pregraph
route('POST', '/api/projects/:id/stage1', async ({ id }, body) => { const e = await ensureOpen(id); return background(id, 'stage1', () => runStage1(e.rt, { ...body, router, emit: ev => emit(id, ev) })); });
route('POST', '/api/projects/:id/stage2', async ({ id }, body) => {
  const e = await ensureOpen(id);
  const sel = (await chatOf(id)).currentSelection?.() ?? null;
  const provider = body.provider || sel?.provider || (await connected())[0];
  return background(id, 'stage2', () => runStage2(e.rt, { provider, model: body.model || sel?.model, effort: body.effort, router, emit: ev => emit(id, ev) }));
});

// chat
route('GET', '/api/projects/:id/chat', async ({ id }) => { const c = await chatOf(id); return { selection: c.currentSelection?.() ?? null, history: c.history() }; });
route('POST', '/api/projects/:id/chat/select', async ({ id }, body) => { const c = await chatOf(id); c.select({ provider: body.provider, model: body.model, reasoningEffort: body.effort }); return { selection: body }; });
route('POST', '/api/projects/:id/chat', async ({ id }, body) => {
  const c = await chatOf(id);
  emit(id, { type: 'chat_user', text: body.text });
  return background(id, 'chat', async () => {
    const r = await c.send(String(body.text || ''));
    emit(id, { type: 'chat_reply', status: r.status, text: r.text, error: r.error, graph_changed: true });
  });
});
route('POST', '/api/projects/:id/tasks', async ({ id }, body) => ({ task: (await chatOf(id)).enqueue(String(body.prompt || '')) }));
// access point A: the MCP config another AI app pastes to use this project's local Story Atom + Morpheus Wire (stdio; while
// the app has the project open, those processes forward to it, so there is still one writer)
route('GET', '/api/projects/:id/mcp-config', async ({ id }) => {
  const { localMcpServers } = await cr('project/local-mcp.js');
  return { mcpServers: localMcpServers({ projectDir: projectDir(id), storyAtomRoot: ROOTS.storyAtom, morpheusRoot: ROOTS.morpheus }) };
});

// the timeline's material: Morpheus Wire media (ready items, with their node links) + audio/video the person added as source
route('GET', '/api/projects/:id/timeline', async ({ id }) => {
  const e = await ensureOpen(id);
  const pid = e.rt.saProjectId();
  let media = [];
  if (pid) {
    try {
      const r = await e.rt.local.repo.media('user_local', 'list_media', { project_id: pid });
      media = (r.media || r.items || (Array.isArray(r) ? r : [])).filter(m => m.status === 'ready').map(m => ({
        media_id: m.media_id, mime_type: m.mime_type, filename: m.filename, role: m.role ?? null, time_point: m.time_point ?? null,
        url: `/api/projects/${id}/media/${String(m.object_path).split('/').map(encodeURIComponent).join('/')}`, duration_ms: m.duration_ms ?? null }));
    } catch (err) { log('timeline', { error: err.message }); }
  }
  const srcDir = path.join(e.rt.dir, 'source');
  const sources = fs.existsSync(srcDir) ? fs.readdirSync(srcDir).filter(f => /\.(mp3|wav|m4a|aac|ogg|flac|mp4|mov|webm)$/i.test(f))
    .map(f => ({ filename: f, mime_type: /\.(mp4|mov|webm)$/i.test(f) ? 'video/' + f.split('.').pop().toLowerCase() : 'audio/' + f.split('.').pop().toLowerCase(), url: `/api/projects/${id}/file/source/${encodeURIComponent(f)}` })) : [];
  return { media, sources };
});
route('GET', '/api/projects/:id/file/source/:name', async ({ id, name }, _b, req, _url, res) => {
  const dir = path.join(projectDir(id), 'source'), f = path.join(dir, decodeURIComponent(name));
  if (path.dirname(f) !== dir || !fs.existsSync(f)) throw Object.assign(new Error('not_found'), { status: 404 });
  const size = fs.statSync(f).size, range = /bytes=(\d*)-(\d*)/.exec(req.headers.range || '');
  const type = mime(f);
  if (range) {   // seeking in audio/video needs byte ranges
    const start = range[1] ? Number(range[1]) : 0, end = range[2] ? Number(range[2]) : size - 1;
    res.writeHead(206, { 'content-type': type, 'content-range': `bytes ${start}-${end}/${size}`, 'accept-ranges': 'bytes', 'content-length': end - start + 1 });
    fs.createReadStream(f, { start, end }).pipe(res);
  } else { res.writeHead(200, { 'content-type': type, 'accept-ranges': 'bytes', 'content-length': size }); fs.createReadStream(f).pipe(res); }
  return undefined;
});

// render the timeline (same order as the Video tab) to <project>/renders/*.mp4 with this machine's FFmpeg
route('POST', '/api/projects/:id/render', async ({ id }) => {
  const e = await ensureOpen(id);
  const pid = e.rt.saProjectId();
  const media = pid ? ((await e.rt.local.repo.media('user_local', 'list_media', { project_id: pid })).media || []).filter(m => m.status === 'ready') : [];
  const fileOf = m => path.join(e.rt.local.mediaDir, ...String(m.object_path).split('/'));
  const clips = media.filter(m => /^(image|video)\//.test(m.mime_type)).map(m => ({ kind: m.mime_type.startsWith('video') ? 'video' : 'image', file: fileOf(m) })).filter(c => fs.existsSync(c.file));
  const srcDir = path.join(e.rt.dir, 'source');
  const audio = [...media.filter(m => m.mime_type.startsWith('audio/')).map(fileOf),
    ...(fs.existsSync(srcDir) ? fs.readdirSync(srcDir).filter(f => /\.(mp3|wav|m4a|aac|ogg|flac)$/i.test(f)).map(f => path.join(srcDir, f)) : [])].filter(f => fs.existsSync(f)).map(file => ({ file }));
  return background(id, 'render', async () => {
    emit(id, { type: 'render_start', clips: clips.length, audio: audio.length });
    const r = await renderTimeline(e.rt.dir, { clips, audio }, s => emit(id, { type: 'render_progress', seconds: s }));
    emit(id, { type: 'render_done', file: path.relative(e.rt.dir, r.file), seconds: r.seconds, url: `/api/projects/${id}/file/renders/${encodeURIComponent(path.basename(r.file))}` });
  });
});
route('GET', '/api/projects/:id/file/renders/:name', async ({ id, name }, _b, req, _url, res) => {
  const dir = path.join(projectDir(id), 'renders'), f = path.join(dir, decodeURIComponent(name));
  if (path.dirname(f) !== dir || !fs.existsSync(f)) throw Object.assign(new Error('not_found'), { status: 404 });
  res.writeHead(200, { 'content-type': 'video/mp4', 'content-length': fs.statSync(f).size, 'accept-ranges': 'bytes' });
  fs.createReadStream(f).pipe(res);
  return undefined;
});

// media bytes from the project's Morpheus Wire (thumbnails / clips for the UI)
route('GET', '/api/projects/:id/media/(?<rest>.+)', async ({ id, rest }, _b, _req, _url, res) => {
  const e = await ensureOpen(id);
  const r = await fetch(e.rt.mwUrl + '/local-media/' + rest);
  res.writeHead(r.status, { 'content-type': r.headers.get('content-type') || 'application/octet-stream', 'cache-control': 'private, max-age=300' });
  res.end(Buffer.from(await r.arrayBuffer()));
  return undefined;
});

const server = createServer(async (req, res) => {
  const url = new URL(req.url, 'http://x'), origin = req.headers.origin;
  if (!/^(127\.0\.0\.1|::1|::ffff:127\.0\.0\.1)$/.test(req.socket.remoteAddress)) return send(res, 403, { error: 'loopback only' });
  if (origin && !ALLOWED_ORIGINS.has(origin)) return send(res, 403, { error: 'origin not allowed' });
  if (req.method === 'OPTIONS') { res.writeHead(204, { 'access-control-allow-origin': origin, 'access-control-allow-methods': 'GET,POST', 'access-control-allow-headers': 'content-type' }); return res.end(); }
  if (url.pathname === '/api/events') {
    res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-store', connection: 'keep-alive', ...(origin ? { 'access-control-allow-origin': origin } : {}) });
    res.write(': connected\n\n'); clients.add(res); req.on('close', () => clients.delete(res)); return;
  }
  // built UI (production / Electron); the Vite dev server serves it in development
  if (!url.pathname.startsWith('/api/')) {
    const dist = path.join(STUDIO, 'dist'), f = path.join(dist, url.pathname === '/' ? 'index.html' : decodeURIComponent(url.pathname));
    if (f.startsWith(dist) && fs.existsSync(f) && fs.statSync(f).isFile()) { res.writeHead(200, { 'content-type': mime(f) }); return fs.createReadStream(f).pipe(res); }
    return send(res, 404, { error: 'not found' });
  }
  for (const r of routes) {
    const m = r.method === req.method && r.re.exec(url.pathname);
    if (!m) continue;
    try {
      const body = req.method === 'POST' && !/\/source$/.test(url.pathname) ? await readJson(req) : {};
      const out = await r.fn(m.groups || {}, body, req, url, res);
      if (out !== undefined) send(res, 200, out, origin);
    } catch (e) { log('api', { path: url.pathname, error: e.message }); if (!res.headersSent) send(res, e.status || 500, { error: e.message }, origin); }
    return;
  }
  send(res, 404, { error: 'no such route' }, origin);
});
const mime = f => ({ '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.webp': 'image/webp', '.json': 'application/json', '.woff2': 'font/woff2',
  '.mp3': 'audio/mpeg', '.wav': 'audio/wav', '.m4a': 'audio/mp4', '.ogg': 'audio/ogg', '.flac': 'audio/flac', '.mp4': 'video/mp4', '.mov': 'video/quicktime', '.webm': 'video/webm' }[path.extname(f).toLowerCase()] || 'application/octet-stream');

server.listen(PORT, '127.0.0.1', () => {
  log('engine', { event: 'listening', url: `http://127.0.0.1:${PORT}`, projects_root: PROJECTS_ROOT });
  // build the migrated Morpheus Wire database template now, so a new project opens without waiting for migrations
  const t0 = Date.now();
  mw('src/core/local.js').then(m => m.ensureTemplate()).then(t => log('engine', { event: 'db_template_ready', template: t, ms: Date.now() - t0 }), e => log('engine', { event: 'db_template_failed', error: e.message }));
});
const shutdown = async () => { for (const [, e] of open) await e.rt.close().catch(() => {}); process.exit(0); };
process.on('SIGINT', shutdown); process.on('SIGTERM', shutdown);
