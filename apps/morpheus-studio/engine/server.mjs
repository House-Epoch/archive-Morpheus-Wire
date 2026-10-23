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
import { runStage1, runStage2, lightestFor } from './pregraph.mjs';
const { models: modelsFor } = await cr('models.js');
import { openChat } from './chat.mjs';
import { listApprovals, previewApproval, forwardSdkTool, closeSession, serveWidget } from './approval.mjs';
import { importConnections, mediaStatus, startConnect, finishConnect, checkConnection, listModels, readAccount, disconnect } from './media.mjs';
import { renderTimeline } from './render.mjs';
import { resolveRenderPlan, storyOrder } from './render-plan.mjs';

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
const open = new Map();   // id -> { rt, chat, closeWhenIdle }
// Engine-wide job registry: projectId -> kind -> { kind, started_at, controller, promise }. It lives outside the open entries, so a
// running job survives closing and reopening its project (closing a busy project keeps its runtime until the jobs settle).
const registry = new Map();
const runningKinds = id => [...(registry.get(id)?.keys() ?? [])];
const runningInfo = id => [...(registry.get(id)?.values() ?? [])].map(j => ({ kind: j.kind, started_at: j.started_at }));
const opening = new Map();   // id -> promise: concurrent first requests share one runtime (one writer per project folder)
async function ensureOpen(id) {
  if (open.has(id)) return open.get(id);
  if (opening.has(id)) return opening.get(id);
  const p = openEntry(id).finally(() => opening.delete(id));
  opening.set(id, p);
  return p;
}
async function openEntry(id) {
  const rt = await openRuntime(projectDir(id), { log, enginePort: PORT });
  await importConnections(rt).catch(e => log('media', { event: 'import_failed', error: e.message }));
  const entry = { rt, chat: null, closeWhenIdle: false };
  open.set(id, entry);
  emit(id, { type: 'project_opened', storyatom: rt.saUrl, morpheus: rt.mwUrl });
  return entry;
}
/** Connected CLIs that can drive the project's tools (chat, Stage 2): signed in AND able to load the local MCP per call. */
// the chat and Stage 2 need a connected CLI that can load the project's tools (MCP_CAPABLE, below)
async function connected() { const s = await router.statusAll(); return Object.values(s).filter(p => p.state === 'connected' && MCP_CAPABLE.has(p.provider)).map(p => p.provider); }
async function chatOf(id) {
  const e = await ensureOpen(id);
  // one chat per project even when several requests arrive while it opens (two instances lost the person's selection)
  e.chatOpening ??= (async () => openChat(e.rt, { connectedProviders: await connected(), router, enginePort: PORT }))()
    .then(c => (e.chat = c), err => { e.chatOpening = null; throw err; });
  return e.chat ?? await e.chatOpening;
}
/** Run a long job in the background, one per kind per project; progress and the end go out as events. */
function background(id, kind, fn) {
  let jobs = registry.get(id);
  if (jobs?.has(kind)) throw Object.assign(new Error('ALREADY_RUNNING'), { status: 409 });
  if (!jobs) registry.set(id, jobs = new Map());
  const controller = new AbortController();
  const job = { kind, started_at: new Date().toISOString(), controller, promise: null };
  job.promise = Promise.resolve().then(() => fn(controller.signal)).catch(err => { emit(id, { type: kind + '_error', error: String(err?.message || err) }); }).finally(() => {
    const m = registry.get(id);
    if (m?.get(kind) === job) m.delete(kind);
    if (m && !m.size) registry.delete(id);
    const e = open.get(id);
    if (e?.closeWhenIdle && !registry.has(id)) { open.delete(id); e.rt.close().catch(() => {}); }   // a close requested while busy completes now
  });
  jobs.set(kind, job);
  return { started: kind };
}
/** Abort one running job of a project (its signal reaches the CLI calls, which kill their child processes). */
function cancelJob(id, kind) {
  const job = registry.get(id)?.get(kind);
  if (!job) throw Object.assign(new Error('NOT_RUNNING'), { status: 409 });
  job.controller.abort();
  emit(id, { type: kind + '_cancelling' });
  return { cancelling: kind };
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
// grok and antigravity (agy) are not offered by the app
const HIDDEN_PROVIDERS = new Set(['grok', 'agy', 'antigravity']);
route('GET', '/api/providers', async () => ({ providers: Object.values(await router.statusAll()).filter(p => !HIDDEN_PROVIDERS.has(p.provider)).map(p => ({ ...p, mcp: MCP_CAPABLE.has(p.provider), models: modelsFor(p.provider), defaultModel: null })) }));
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
route('GET', '/api/media/:provider/models', async ({ provider }, _b, _req, url) => listModels(await anyRuntime(url.searchParams.get('project')), provider, Object.fromEntries(url.searchParams)));
route('GET', '/api/media/:provider/account', async ({ provider }, _b, _req, url) => { const q = Object.fromEntries(url.searchParams); return readAccount(await anyRuntime(q.project), provider, q.tool, q); });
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
  e.closeWhenIdle = false;
  // opening a project resumes its one conversation and works through any queued task without being asked
  const queued = pendingTasks(e.rt.dir);
  if (queued && !registry.get(id)?.has('chat')) background(id, 'chat', async () => {
    const c = await chatOf(id);
    emit(id, { type: 'chat_resume', queued });
    const r = await c.open();
    for (const t of r.tasksRun) emit(id, { type: 'chat_reply', status: t.status, text: t.text, error: t.error, task: true, graph_changed: true });
    emit(id, { type: 'chat_resumed', session: r.sessionId, resumed: r.resumed, tasks_run: r.tasksRun.length });
  });
  return { ...e.rt.meta(), id, storyatom: e.rt.saUrl, morpheus: e.rt.mwUrl, running: runningKinds(id), queued_tasks: queued };
});
const pendingTasks = dir => { try { return fs.readFileSync(path.join(dir, '.morpheus', 'tasks', 'queue.jsonl'), 'utf8').split(/\r?\n/).filter(Boolean).map(l => JSON.parse(l)).filter(t => !t.status || t.status === 'queued').length; } catch { return 0; } };
route('POST', '/api/projects/:id/close', async ({ id }) => {
  const e = open.get(id);
  if (e && registry.has(id)) { e.closeWhenIdle = true; return { closed: id, running: runningKinds(id), deferred: true }; }   // jobs keep their runtime; they are not killed
  if (e) { await e.rt.close(); open.delete(id); }
  return { closed: id };
});
route('GET', '/api/projects/:id/jobs', async ({ id }) => ({ running: runningInfo(id) }));
route('POST', '/api/projects/:id/stage1/cancel', async ({ id }) => cancelJob(id, 'stage1'));
route('POST', '/api/projects/:id/stage2/cancel', async ({ id }) => cancelJob(id, 'stage2'));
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
// Stage 1 (time points) runs on the project chat's current provider at that provider's lightest model and lowest effort;
// everything after time points keeps the person's regular selection. providers/model/effort in the body are an explicit override.
async function stage1Plan(id) {
  const chat = await chatOf(id), conn = await connected();
  const sel = chat.state?.selection;   // the stored choice only: reading it must not pick (and save) a random provider
  const provider = sel && conn.includes(sel.provider) ? sel.provider : conn[0];
  if (!provider) throw Object.assign(new Error('NO_CONNECTED_PROVIDER'), { status: 409 });
  // client directive 00:14: the conversation's selection (provider, model, effort) runs ALL graph work, time points included.
  // Only with nothing selected does the floor apply: the first connected provider at its lowest-effort default.
  if (provider === sel?.provider) return { provider, model: sel.model ?? null, effort: sel.reasoningEffort ?? null, source: 'chat_selection' };
  return { provider, ...lightestFor(provider), source: 'default_floor' };
}
route('GET', '/api/projects/:id/stage1/plan', async ({ id }) => stage1Plan(id));
route('POST', '/api/projects/:id/stage1', async ({ id }, body) => {
  const e = await ensureOpen(id);
  const plan = body.providers?.length ? null : await stage1Plan(id);
  const providers = plan ? [plan.provider] : body.providers;
  const model = body.model ?? plan?.model ?? undefined, effort = body.effort ?? plan?.effort ?? undefined;
  return background(id, 'stage1', signal => runStage1(e.rt, { ...body, providers, model, effort, source: plan?.source ?? 'explicit', router, emit: ev => emit(id, ev), signal }));
});
route('POST', '/api/projects/:id/stage2', async ({ id }, body) => {
  const e = await ensureOpen(id);
  // Stage 2 keeps the person's regular chat selection; the body is only an explicit override.
  const sel = (await chatOf(id)).currentSelection?.() ?? null;
  const provider = body.provider || sel?.provider || (await connected())[0];
  const fromSel = !body.provider && sel?.provider === provider;
  const source = body.provider ? 'explicit' : fromSel ? 'chat_selection' : 'first_connected';
  const model = body.model || (fromSel ? sel?.model : undefined);
  const effort = body.effort || (fromSel ? sel?.reasoningEffort : undefined);
  return background(id, 'stage2', signal => runStage2(e.rt, { provider, model, effort, source, router, emit: ev => emit(id, ev), signal }));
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
        media_id: m.media_id, mime_type: m.mime_type, filename: m.filename ?? String(m.object_path).split("/").pop(), role: m.role ?? null, time_point: m.time_point ?? null,
        url: `/api/projects/${id}/media/${String(m.object_path).split('/').map(encodeURIComponent).join('/')}`, duration_ms: m.duration_ms ?? null, time_point_ids: [] }));
    } catch (err) { log('timeline', { error: err.message }); }
  }
  // time points (ordered) from Story Atom's navigator graph; 1 time point = 5 s of calculated time
  let time_points = [];
  try { time_points = ((await e.rt.graph()).graph.timepoints || []).map(t => ({ id: t.id, index: t.index })).sort((a, b) => a.index - b.index); }
  catch (err) { log('timeline', { error: 'graph: ' + err.message }); }
  // which time points each media item is linked to: current clean links, by link node or link time_point (read-only query on the local Morpheus Wire db)
  if (pid && media.length && time_points.length) {
    try {
      const known = new Set(time_points.map(t => t.id)), byMedia = new Map(media.map(m => [m.media_id, m]));
      const q = await e.rt.local.db.query("select media_id, node, time_point from public.mwcp_node_media where project_id=$1 and is_current and variant='clean'", [pid]);
      for (const r of q.rows) {
        const m = byMedia.get(r.media_id); if (!m) continue;
        for (const t of [r.node, r.time_point]) if (t && known.has(t) && !m.time_point_ids.includes(t)) m.time_point_ids.push(t);
      }
    } catch (err) { log('timeline', { error: 'links: ' + err.message }); }
  }
  const srcDir = path.join(e.rt.dir, 'source');
  const sources = fs.existsSync(srcDir) ? fs.readdirSync(srcDir).filter(f => /\.(mp3|wav|m4a|aac|ogg|flac|mp4|mov|webm)$/i.test(f))
    .map(f => ({ filename: f, mime_type: /\.(mp4|mov|webm)$/i.test(f) ? 'video/' + f.split('.').pop().toLowerCase() : 'audio/' + f.split('.').pop().toLowerCase(), url: `/api/projects/${id}/file/source/${encodeURIComponent(f)}` })) : [];
  // same picture set and story placement as the engine render: no code-made crops; story_time_point = own link, else the linked node's first time point
  let shown = media;
  if (pid && media.length) {
    const story = await storyOrder(e.rt, pid, time_points);
    shown = media.filter(m => !story.derived.has(m.media_id)).map(m => ({ ...m, story_time_point: story.at.get(m.media_id) ?? null }));
  }
  // the plan the render will use, for the lanes (same function as POST /render)
  let plan = null, plan_reason = null;
  try {
    const rp = await resolveRenderPlan(e.rt, pid);
    const urlOf = f => {
      if (!f) return null;
      const rel = path.relative(e.rt.local.mediaDir, f);
      if (!rel.startsWith('..') && !path.isAbsolute(rel)) return `/api/projects/${id}/media/${rel.split(path.sep).map(encodeURIComponent).join('/')}`;
      return `/api/projects/${id}/file/source/${encodeURIComponent(path.basename(f))}`;
    };
    let t = 0;
    const clips = rp.clips.map(c => { const o = { media_id: c.media_id ?? null, url: urlOf(c.file), kind: c.kind, time_point: c.time_point ?? null, role: c.role ?? null, start_s: Number(t.toFixed(3)), dur_s: Number(Number(c.dur_s).toFixed(3)) }; t += c.dur_s; return o; });
    plan = { mode: rp.mode, clips,
      a1: rp.a1 ? { ...(rp.a1.media_id ? { media_id: rp.a1.media_id } : { file: path.basename(rp.a1.file) }), url: urlOf(rp.a1.file) } : null,
      voiceovers: rp.voiceovers.map(v => ({ media_id: v.media_id ?? null, url: urlOf(v.file), at_seconds: v.at_seconds || 0 })),
      warning: rp.warning ?? null };
  } catch (err) { plan_reason = err.message; if (!err.status) log('timeline', { error: 'plan: ' + err.message }); }
  return { media: shown, sources, time_points, plan, plan_reason };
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
  // source of truth: the latest ready Morpheus Wire assembly receipt; none -> time-point order with one audio track
  const plan = await resolveRenderPlan(e.rt, e.rt.saProjectId());
  if (!plan.clips.length) throw Object.assign(new Error('No picture clips on the timeline yet'), { status: 409 });
  return background(id, 'render', async () => {
    emit(id, { type: 'render_start', mode: plan.mode, clips: plan.clips.length, audio: (plan.a1 ? 1 : 0) + plan.voiceovers.length });
    const r = await renderTimeline(e.rt.dir, plan, s => emit(id, { type: 'render_progress', seconds: s }));
    emit(id, { type: 'render_done', mode: plan.mode, file: path.relative(e.rt.dir, r.file), receipt: path.relative(e.rt.dir, r.receiptFile), seconds: r.seconds, url: `/api/projects/${id}/file/renders/${encodeURIComponent(path.basename(r.file))}` });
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

// approval host (engine/approval.mjs): Story Atom's own SDK approval widget is embedded as-is; only its Approve press approves a wave
route('GET', '/api/sdk/graph-widget.html', async (_p, _b, _req, _url, res) => serveWidget(res));
route('GET', '/api/projects/:id/approvals', async ({ id }) => listApprovals((await ensureOpen(id)).rt));
// The three mutating approval routes answer only the UI's own origin (explicit allowlist computed at startup: the dev UI, this engine
// serving the built UI, Electron), never a missing or 'null' Origin. /sdk-tool also needs the per-modal secret (X-Widget-Session).
const STUDIO_PORT = Number(process.env.STUDIO_PORT || 5173);
const UI_ORIGINS = new Set([...new Set([STUDIO_PORT, PORT])].flatMap(p => [`http://127.0.0.1:${p}`, `http://localhost:${p}`]).concat('app://morpheus'));
const uiOnly = req => { if (!UI_ORIGINS.has(req.headers.origin || '')) throw Object.assign(new Error('UI_ORIGIN_REQUIRED'), { status: 403 }); };
route('POST', '/api/projects/:id/approvals/preview', async ({ id }, body, req) => { uiOnly(req); return previewApproval((await ensureOpen(id)).rt, body, log); });
route('POST', '/api/projects/:id/approvals/close', async ({ id }, body, req) => { uiOnly(req); return closeSession((await ensureOpen(id)).rt, body.session); });
route('POST', '/api/projects/:id/sdk-tool', async ({ id }, body, req) => { uiOnly(req); return forwardSdkTool((await ensureOpen(id)).rt, body, req.headers['x-widget-session'], log); });

const server = createServer(async (req, res) => {
  const url = new URL(req.url, 'http://x'), origin = req.headers.origin;
  if (!/^(127\.0\.0\.1|::1|::ffff:127\.0\.0\.1)$/.test(req.socket.remoteAddress)) return send(res, 403, { error: 'loopback only' });
  if (origin && !ALLOWED_ORIGINS.has(origin)) return send(res, 403, { error: 'origin not allowed' });
  if (req.method === 'OPTIONS') { res.writeHead(204, { 'access-control-allow-origin': origin, 'access-control-allow-methods': 'GET,POST', 'access-control-allow-headers': 'content-type, x-widget-session' }); return res.end(); }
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
const shutdown = async () => { for (const [, jobs] of registry) for (const [, j] of jobs) j.controller.abort(); for (const [, e] of open) await e.rt.close().catch(() => {}); process.exit(0); };
process.on('SIGINT', shutdown); process.on('SIGTERM', shutdown);
