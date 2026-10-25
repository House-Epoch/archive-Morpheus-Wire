// Editor service routes (Phase 6), all under /studio-api/editor. See logs/p6-editor-contract.md.
// Engine modules (model.mjs, render.mjs) are loaded lazily and only when a dependency is not injected, so this file's
// own tests run against fakes.
import express from 'express';
import { mkdir, mkdtemp, rm, stat, writeFile } from 'node:fs/promises';
import { randomBytes } from 'node:crypto';
import path from 'node:path';
import { cachedFile, listWorkspaces, mediaTools, workspaceMedia } from '../media.mjs';
import { createEditorStore, PROJECT } from './store.mjs';
import { createLinks, FILE_PREFIX } from './links.mjs';
import { transcribeFile } from './transcribe.mjs';
import { planEdit } from './plan.mjs';

const WORKSPACE = /^workspace_[a-z0-9_]{1,160}$/;
const MIME_EXT = { 'video/mp4': 'mp4', 'video/webm': 'webm', 'video/quicktime': 'mov', 'video/x-matroska': 'mkv', 'audio/mpeg': 'mp3', 'audio/mp3': 'mp3', 'audio/wav': 'wav', 'audio/x-wav': 'wav', 'audio/ogg': 'ogg', 'audio/mp4': 'm4a', 'audio/aac': 'aac', 'audio/flac': 'flac', 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp', 'image/gif': 'gif' };
const EXT_MIME = { mp4: 'video/mp4', webm: 'video/webm', mov: 'video/quicktime', mkv: 'video/x-matroska', mp3: 'audio/mpeg', wav: 'audio/wav', ogg: 'audio/ogg', m4a: 'audio/mp4', aac: 'audio/aac', flac: 'audio/flac', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp', gif: 'image/gif' };
const MAX_IMPORT = 60, MAX_JOBS_PER_PERSON = 2;

/** A display name safe for headers and the library: no path, no control characters, at most 120 characters. */
export function cleanName(raw) {
  let s = String(raw ?? '');
  try { s = decodeURIComponent(s); } catch { /* keep as sent */ }
  s = s.split(/[\\/]/).pop().replace(/[\u0000-\u001f\u007f"<>:|?*]/g, '').trim();
  return s.slice(0, 120) || 'upload';
}

export function registerEditor(app, { personFor, mcp, recordCost, route, fail, env = process.env, dataDir, deps = {} }) {
  const store = deps.store ?? createEditorStore(dataDir, { env });
  const links = deps.links ?? createLinks({});
  const localOn = () => env.STUDIO_EDITOR_LOCAL_MEDIA !== '0' && env.NODE_ENV !== 'production';
  const note = entry => Promise.resolve().then(() => recordCost(entry)).catch(() => undefined); // telemetry never breaks a result
  // One JSON line per editor event on the operator log (ids and codes only; never paths, text or tokens).
  const log = deps.log ?? (event => console.log(JSON.stringify({ editor: event.event, at: new Date().toISOString(), ...event, event: undefined })));

  // Engine pieces: injected, else the real ones (imported on first use).
  let engineLoad;
  const engine = () => engineLoad ||= Promise.all([import('./model.mjs'), import('./render.mjs')]).then(([model, render]) => ({ ...model, ...render }));
  const dep = async name => deps[name] ?? (await engine())[name];
  let queue = deps.queue;
  const getQueue = async () => queue ||= (await engine()).createQueue({ concurrency: Number(env.STUDIO_EDITOR_RENDER_CONCURRENCY) || 1 });
  const tools = deps.mediaTools ?? mediaTools, wsList = deps.listWorkspaces ?? listWorkspaces, wsMedia = deps.workspaceMedia ?? workspaceMedia, fetchCached = deps.cachedFile ?? cachedFile;
  const doTranscribe = deps.transcribeFile ?? transcribeFile, doPlan = deps.planEdit ?? planEdit;

  const projectOf = req => { if (!PROJECT.test(req.params.project)) throw fail(400, 'invalid_project'); return req.params.project; };
  const mediaMap = items => new Map(items.map(i => [i.id, { kind: i.kind, duration: i.duration, has_audio: i.has_audio, has_video: i.has_video }]));
  const itemView = (user, i) => ({
    id: i.id, name: i.name, kind: i.kind, source: i.source, ...(i.media_id ? { media_id: i.media_id } : {}),
    duration: i.duration, width: i.width, height: i.height, has_audio: i.has_audio, has_video: i.has_video, size: i.size,
    url: FILE_PREFIX + links.sign({ user, kind: 'media', id: i.id }),
  });
  const renderView = (user, r) => {
    const url = FILE_PREFIX + links.sign({ user, kind: 'render', id: r.id });
    return { id: r.id, project: r.project, created_at: r.created_at, duration: r.duration, size: r.size, url, download_url: url + '?download=1' };
  };
  /** Validates against the person's library. Returns { ok, errors, timeline, library }. */
  async function check(user, timeline) {
    if (!timeline || typeof timeline !== 'object') return { ok: false, errors: ['timeline is required'], library: [] };
    const library = await store.mediaList(user);
    const v = (await dep('validateTimeline'))(timeline, { media: mediaMap(library) });
    return { ...v, library };
  }
  const invalid = (res, v) => res.status(422).json({ error: 'invalid_timeline', errors: v.errors });
  const clipsOf = (timeline, kinds) => (timeline.tracks || []).filter(t => kinds.includes(t.kind)).flatMap(t => t.clips || []);

  // ---- file bytes (signed link, no Authorization header) -----------------------------------------------------------
  app.get('/studio-api/editor/file/:token', route(async (req, res) => {
    const claim = links.verify(req.params.token);
    if (!claim) throw fail(404, 'not_found');
    let file, type, name;
    if (claim.kind === 'media') {
      const item = await store.mediaGet(claim.user, claim.id);
      if (!item) throw fail(404, 'not_found');
      file = item.path; type = EXT_MIME[item.ext] || 'application/octet-stream'; name = cleanName(item.name);
    } else {
      if (!(await store.renderGet(claim.user, claim.id))) throw fail(404, 'not_found');
      file = store.renderPath(claim.user, claim.id); type = 'video/mp4';
      name = 'morpheus-edit-' + new Date().toISOString().slice(0, 10) + '.mp4';
    }
    res.set({ 'Content-Type': type, 'Cache-Control': 'private, max-age=300', 'X-Content-Type-Options': 'nosniff' });
    if (req.query.download === '1') res.set('Content-Disposition', 'attachment; filename="' + name.replace(/[^\x20-\x7e]/g, '_') + '"');
    await new Promise((resolve, reject) => {
      res.sendFile(file, { dotfiles: 'allow' }, err => {
        if (!err || res.headersSent) return resolve();
        reject(fail(404, 'not_found'));
      });
    });
  }));

  // ---- render jobs ------------------------------------------------------------------------------------------------
  const outcomes = new Map(); // job id -> { render } filled by the task
  const jobView = (user, job) => {
    const out = outcomes.get(job.id)?.render ?? job.result?.render ?? job.render;
    const err = job.status === 'failed' ? (/^[a-z_]{3,40}$/.test(String(job.error)) ? job.error : 'render_failed') : undefined;
    return {
      id: job.id, status: job.status, progress: Number(job.progress) || 0,
      ...(job.position !== undefined ? { position: job.position } : {}), ...(err ? { error: err } : {}),
      ...(out ? { render: renderView(user, out) } : {}),
    };
  };
  app.get('/studio-api/editor/jobs/:id', route(async (req, res) => {
    const person = await personFor(req);
    const job = (await getQueue()).get(req.params.id, person.id);
    if (!job) throw fail(404, 'not_found');
    res.json({ job: jobView(person.id, job) });
  }));

  // ---- project / timeline ------------------------------------------------------------------------------------------
  app.get('/studio-api/editor/:project', route(async (req, res) => {
    const person = await personFor(req);
    const project = projectOf(req);
    const timeline = (await store.loadTimeline(person.id, project)) ?? (await dep('starterTimeline'))();
    const library = await store.mediaList(person.id);
    // features: which paid helpers are configured, so the page can disable them with a reason (render is local FFmpeg, always on).
    res.json({ timeline, media: library.map(i => itemView(person.id, i)), local_media: localOn(), features: { plan: Boolean(env.REPLICATE_API_TOKEN), transcribe: Boolean(env.OPENAI_API_KEY) } });
  }));

  app.put('/studio-api/editor/:project/timeline', route(async (req, res) => {
    const person = await personFor(req);
    const project = projectOf(req);
    const v = await check(person.id, req.body?.timeline);
    if (!v.ok) return invalid(res, v);
    await store.saveTimeline(person.id, project, v.timeline);
    res.json({ timeline: v.timeline });
  }));

  // ---- media -------------------------------------------------------------------------------------------------------
  const rawBody = express.raw({ type: ['video/*', 'audio/*', 'image/*'], limit: '300mb' });
  app.post('/studio-api/editor/:project/media/upload',
    async (req, res, next) => { // auth and the dev-only switch run before a single body byte is read
      try { projectOf(req); req.person = await personFor(req); if (!localOn()) throw fail(403, 'local_media_off'); next(); }
      catch (e) { res.status(e.status || 500).json({ error: e.message }); }
    },
    (req, res, next) => rawBody(req, res, err => err ? res.status(err.status === 413 ? 413 : 400).json({ error: err.status === 413 ? 'file_too_large' : 'invalid_upload' }) : next()),
    route(async (req, res) => {
      const person = req.person, project = req.params.project;
      if (!Buffer.isBuffer(req.body) || !req.body.length) throw fail(415, 'unsupported_media');
      const name = cleanName(req.get('x-file-name'));
      const mime = String(req.get('content-type') || '').split(';')[0].trim().toLowerCase();
      const nameExt = path.extname(name).slice(1).toLowerCase();
      const ext = /^[a-z0-9]{1,5}$/.test(nameExt) && EXT_MIME[nameExt] ? nameExt : (MIME_EXT[mime] || 'bin');
      const work = store.workDir(person.id);
      await mkdir(work, { recursive: true });
      const tmp = path.join(work, 'upload-' + randomBytes(8).toString('hex') + '.' + ext);
      await writeFile(tmp, req.body);
      let info;
      try { info = await (await dep('probe'))(tmp); } catch { info = null; }
      if (!info || !['video', 'audio', 'image'].includes(info.kind)) { await rm(tmp, { force: true }); throw fail(415, 'unsupported_media'); }
      const item = await store.addMedia(person.id, {
        name, ext, kind: info.kind, duration: info.duration, width: info.width, height: info.height,
        has_audio: info.has_audio, has_video: info.has_video, size: req.body.length, source: 'local', project,
      }, tmp);
      res.json({ item: itemView(person.id, item) });
    }));

  app.get('/studio-api/editor/:project/workspaces', route(async (req, res) => {
    const person = await personFor(req);
    const project = projectOf(req);
    const list = await wsList(tools(person, mcp), project);
    res.json({ workspaces: list.map(({ id, name, output }) => ({ id, name, output })) });
  }));

  const importing = new Set();
  app.post('/studio-api/editor/:project/media/workspace', route(async (req, res) => {
    const person = await personFor(req);
    const project = projectOf(req);
    const workspaceId = req.body?.workspace_id;
    if (typeof workspaceId !== 'string' || !WORKSPACE.test(workspaceId)) throw fail(400, 'invalid_workspace');
    if (importing.has(person.id)) throw fail(409, 'import_running');
    importing.add(person.id);
    try {
      const t = tools(person, mcp);
      const found = await wsMedia(t, project, workspaceId);
      const wanted = [...found.clips.map(m => ({ ...m, kind: 'video' })), ...found.audio.map(m => ({ ...m, kind: 'audio' }))].slice(0, MAX_IMPORT);
      const probe = await dep('probe');
      const cache = path.join(store.workDir(person.id), 'cache', project);
      const items = [];
      let failed = 0;
      for (const m of wanted) {
        const held = await store.mediaByMorpheusId(person.id, m.media_id);
        if (held) { items.push(held); continue; }
        let file;
        try {
          file = await fetchCached(t, project, m.media_id, cache, m.mime_type);
          const info = await probe(file);
          if (!info || !['video', 'audio', 'image'].includes(info.kind)) throw new Error('unsupported');
          const ext = path.extname(file).slice(1).toLowerCase();
          items.push(await store.addMedia(person.id, {
            name: (m.role || m.kind) + ' ' + m.media_id.slice(-8), ext: /^[a-z0-9]{1,5}$/.test(ext) ? ext : (info.kind === 'audio' ? 'mp3' : 'mp4'),
            kind: info.kind, duration: info.duration ?? m.duration_s ?? null, width: info.width ?? m.width ?? null, height: info.height ?? m.height ?? null,
            has_audio: info.has_audio, has_video: info.has_video, source: 'workspace', media_id: m.media_id, project,
          }, file));
        } catch { failed++; if (file) await rm(file, { force: true }).catch(() => undefined); }
      }
      if (wanted.length && !items.length && failed) throw fail(502, 'import_failed');
      res.json({ items: items.map(i => itemView(person.id, i)) });
    } finally { importing.delete(person.id); }
  }));

  // ---- transcribe --------------------------------------------------------------------------------------------------
  const transcribing = new Map(); // user:media -> promise, so a double press transcribes once
  app.post('/studio-api/editor/:project/transcribe', route(async (req, res) => {
    const person = await personFor(req);
    const project = projectOf(req);
    const { clip_id, timeline } = req.body || {};
    if (typeof clip_id !== 'string') throw fail(400, 'invalid_request');
    const v = await check(person.id, timeline);
    if (!v.ok) return invalid(res, v);
    const clip = clipsOf(v.timeline ?? timeline, ['video', 'audio']).find(c => c.id === clip_id);
    if (!clip) throw fail(404, 'clip_not_found');
    const media = await store.mediaGet(person.id, clip.media_id);
    if (!media) throw fail(404, 'media_not_found');
    if (media.kind === 'image' || media.has_audio === false) throw fail(422, 'no_audio');
    let transcript = await store.getTranscript(person.id, media.id), cached = Boolean(transcript);
    if (!transcript) {
      const key = person.id + ':' + media.id;
      let run = transcribing.get(key);
      if (!run) {
        const started = Date.now();
        run = (async () => {
          const out = await doTranscribe(media.path, {});
          await store.saveTranscript(person.id, media.id, out);
          await note({ kind: 'model', user: person.id, provider: 'openai', model: out.model, purpose: 'editor_transcribe', project, media: media.id, seconds: out.duration, cost_usd: out.cost_usd, ms: Date.now() - started });
          log({ event: 'transcribed', user: person.id, project, media: media.id, words: out.words.length, seconds: out.duration, model: out.model });
          return out;
        })().finally(() => transcribing.delete(key));
        transcribing.set(key, run);
      }
      transcript = await run;
      cached = false;
    }
    const dialogue = (await dep('dialogueFromTranscript'))(transcript, clip);
    res.json({ dialogue, words: transcript.words.length, model: transcript.model, cached });
  }));

  // ---- Edit with AI ------------------------------------------------------------------------------------------------
  const planning = new Set();
  app.post('/studio-api/editor/:project/plan', route(async (req, res) => {
    const person = await personFor(req);
    const project = projectOf(req);
    const { prompt, timeline } = req.body || {};
    if (typeof prompt !== 'string' || !prompt.trim() || prompt.length > 2000) throw fail(400, 'invalid_request');
    const v = await check(person.id, timeline);
    if (!v.ok) return invalid(res, v);
    if (planning.has(person.id)) throw fail(409, 'plan_running');
    planning.add(person.id);
    const started = Date.now();
    const cost = (e) => note({ kind: 'model', user: person.id, provider: 'replicate', model: 'anthropic/claude-opus-5.5', purpose: 'video_edit_plan', project, usage: e.usage, cost_usd: e.cost_usd, prediction_id: e.prediction_id, ms: Date.now() - started });
    try {
      const current = v.timeline ?? timeline;
      const map = mediaMap(v.library);
      const validateFn = await dep('validateTimeline');
      const out = await doPlan({
        prompt: prompt.trim(), timeline: current,
        media: v.library.map(i => ({ id: i.id, name: i.name, kind: i.kind, duration: i.duration, has_audio: i.has_audio })),
        dialogue: clipsOf(current, ['dialogue']).map(d => ({ start: d.start, end: d.end, text: d.text })),
        validate: t => validateFn(t, { media: map }),
        ...(deps.planOptions || {}),
      });
      await cost(out);
      log({ event: 'plan', user: person.id, project, prediction: out.prediction_id, ok: true, cost_usd: out.cost_usd });
      res.json({ summary: out.summary, timeline: out.timeline, usage: out.usage, cost_usd: out.cost_usd });
    } catch (e) {
      if (e.cost_usd !== undefined || e.usage) await cost(e); // the call was paid for even when its plan is unusable
      log({ event: 'plan', user: person.id, project, prediction: e.prediction_id, ok: false, error: String(e.message).slice(0, 40) });
      if (e.status === 422 && e.errors) return res.status(422).json({ error: 'invalid_plan', errors: e.errors });
      throw e;
    } finally { planning.delete(person.id); }
  }));

  // ---- render ------------------------------------------------------------------------------------------------------
  app.post('/studio-api/editor/:project/render', route(async (req, res) => {
    const person = await personFor(req);
    const project = projectOf(req);
    const quality = req.body?.quality === undefined ? 'final' : req.body.quality;
    if (quality !== 'preview' && quality !== 'final') throw fail(400, 'invalid_quality');
    const v = await check(person.id, req.body?.timeline);
    if (!v.ok) return invalid(res, v);
    const timeline = v.timeline ?? req.body.timeline;
    const q = await getQueue();
    if (q.list(person.id).filter(j => j.status === 'queued' || j.status === 'running').length >= MAX_JOBS_PER_PERSON) throw fail(429, 'render_busy');
    const byId = new Map(v.library.map(i => [i.id, i]));
    const used = [...new Set(clipsOf(timeline, ['video', 'audio']).map(c => c.media_id))];
    const files = new Map();
    for (const id of used) {
      const i = byId.get(id);
      if (!i) throw fail(422, 'media_missing');
      files.set(id, { path: i.path, kind: i.kind, has_audio: i.has_audio, has_video: i.has_video });
    }
    const outcome = {}, ref = {};
    const job = await q.enqueue(person.id, async progress => {
      const started = Date.now();
      const id = store.newRenderId();
      const out = store.renderPath(person.id, id);
      await mkdir(path.dirname(out), { recursive: true });
      await mkdir(store.workDir(person.id), { recursive: true });
      const workDir = await mkdtemp(path.join(store.workDir(person.id), 'render-'));
      try {
        const result = await (await dep('renderTimeline'))({
          timeline, files, quality, fontFile: await (await dep('defaultFontFile'))(), out, workDir, onProgress: progress,
        });
        const size = (await stat(out)).size;
        const render = { id, project, created_at: new Date().toISOString(), duration: result?.duration ?? null, size, quality };
        await store.addRender(person.id, render);
        outcome.render = render;
        await note({ kind: 'render', user: person.id, project, render: id, quality, duration: render.duration, ms: Date.now() - started });
        log({ event: 'render_done', user: person.id, project, job: ref.id, render: id, quality, duration: render.duration, size, ms: Date.now() - started });
        return { render };
      } catch (e) {
        log({ event: 'render_failed', user: person.id, project, job: ref.id, quality, error: /^[a-z_]{3,40}$/.test(String(e?.message)) ? e.message : 'render_failed' });
        await rm(out, { force: true }).catch(() => undefined); throw e;
      }
      finally { await rm(workDir, { recursive: true, force: true }).catch(() => undefined); }
    });
    ref.id = job.id;
    outcomes.set(job.id, outcome);
    log({ event: 'render_queued', user: person.id, project, job: job.id, quality });
    res.json({ job: jobView(person.id, job) });
  }));

  app.get('/studio-api/editor/:project/renders', route(async (req, res) => {
    const person = await personFor(req);
    const project = projectOf(req);
    res.json({ renders: (await store.listRenders(person.id, project)).map(r => renderView(person.id, r)) });
  }));
}
