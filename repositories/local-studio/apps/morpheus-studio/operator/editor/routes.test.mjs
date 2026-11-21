import test from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { registerEditor } from './routes.mjs';
import { createLinks } from './links.mjs';

const PROJECT = 'project_demo';
const fail = (status, message) => Object.assign(new Error(message), { status });
const route = handler => async (req, res) => {
  try { await handler(req, res); } catch (error) { if (!res.headersSent) res.status(error.status || 500).json({ error: error.message }); else res.end(); }
};
const personFor = async req => {
  const m = /^Bearer (\w+)$/.exec(req.get('authorization') || '');
  if (!m) throw fail(401, 'unauthorized');
  return { id: m[1], email: m[1] + '@example.com' };
};
const A = { Authorization: 'Bearer alice' };
const B = { Authorization: 'Bearer bob' };

// Fake engine: a timeline is valid when it has a tracks array and every clip's media_id is in the library.
const starter = () => ({ version: 1, width: 1280, height: 720, fps: 30, tracks: [{ id: 'v1', kind: 'video', clips: [] }, { id: 'd1', kind: 'dialogue', clips: [] }], overlays: [], captions: false });
const validateTimeline = (t, { media }) => {
  const errors = [];
  if (!Array.isArray(t?.tracks)) errors.push('tracks must be an array');
  for (const tr of Array.isArray(t?.tracks) ? t.tracks : []) for (const c of tr.clips || []) if (tr.kind !== 'dialogue' && !media.has(c.media_id)) errors.push('unknown media ' + c.media_id);
  return errors.length ? { ok: false, errors } : { ok: true, errors: [], timeline: t };
};
const probe = async file => {
  const head = (await readFile(file)).subarray(0, 5).toString();
  if (head !== 'MEDIA') throw new Error('not media');
  return { duration: 8, width: 640, height: 360, has_video: true, has_audio: true, kind: 'video' };
};
function fakeQueue() {
  const jobs = new Map();
  let n = 0;
  return {
    enqueue(owner, task) {
      const job = { id: 'job' + (++n), owner, status: 'queued', progress: 0 };
      jobs.set(job.id, job);
      job.done = (async () => {
        job.status = 'running';
        try { await task(p => { job.progress = p; }); job.status = 'done'; job.progress = 1; } catch { job.status = 'failed'; job.error = 'render_failed'; }
      })();
      return job;
    },
    get: (id, owner) => { const j = jobs.get(id); return j && j.owner === owner ? j : null; },
    list: owner => [...jobs.values()].filter(j => j.owner === owner),
    jobs,
  };
}

async function harness({ env = {}, deps = {}, links } = {}) {
  const dir = await mkdtemp(path.join(tmpdir(), 'ed-routes-'));
  const costs = [];
  const queue = fakeQueue();
  const gate = { block: null };
  const app = express();
  app.use(express.json({ limit: '2mb' }));
  registerEditor(app, {
    personFor, mcp: async () => ({ tools: [], call: async () => ({}) }), recordCost: async e => { costs.push(e); }, route, fail, env, dataDir: dir,
    deps: {
      validateTimeline, starterTimeline: starter, probe, queue, defaultFontFile: async () => '/font.ttf',
      dialogueFromTranscript: (tr, clip) => tr.segments.map((s, i) => ({ id: 'c_d' + i, start: s.start, end: s.end, text: s.text, source_clip: clip.id, words: [] })),
      renderTimeline: async ({ out, onProgress }) => { await gate.block; onProgress(0.5); await writeFile(out, 'RENDERED-MP4-BYTES'); return { duration: 3 }; },
      transcribeFile: async () => ({ text: 'hi', words: [{ text: 'hi', start: 0, end: 1 }], segments: [{ start: 0, end: 1, text: 'hi' }], duration: 60, model: 'whisper-1', cost_usd: 0.006 }),
      links,
      ...deps,
    },
  });
  const server = await new Promise(resolve => { const s = app.listen(0, '127.0.0.1', () => resolve(s)); });
  const base = 'http://127.0.0.1:' + server.address().port + '/studio-api/editor';
  const call = (p, init = {}) => fetch(base + p, { ...init, headers: { ...(init.body && typeof init.body === 'string' ? { 'Content-Type': 'application/json' } : {}), ...init.headers } });
  const json = async r => ({ status: r.status, body: await r.json() });
  return { base, call, json, costs, queue, gate, dir, close: async () => { server.closeAllConnections?.(); await new Promise(r => server.close(r)); await rm(dir, { recursive: true, force: true }); } };
}
const upload = (h, headers = A, body = 'MEDIA-bytes', type = 'video/mp4', name = 'clip one.mp4') =>
  h.call(`/${PROJECT}/media/upload`, { method: 'POST', headers: { ...headers, 'Content-Type': type, 'X-File-Name': name }, body });

test('requires auth; GET returns the starter timeline, empty library, local_media flag', async () => {
  const h = await harness();
  assert.equal((await h.call('/' + PROJECT)).status, 401);
  const { status, body } = await h.json(await h.call('/' + PROJECT, { headers: A }));
  assert.equal(status, 200);
  assert.equal(body.timeline.version, 1);
  assert.deepEqual(body.media, []);
  assert.equal(body.local_media, true);
  assert.deepEqual(body.features, { plan: false, transcribe: false });
  assert.equal((await h.call('/not_a_project', { headers: A })).status, 400);
  await h.close();
});

test('PUT invalid timeline -> 422 with errors; valid timeline is saved and returned by GET', async () => {
  const h = await harness();
  const bad = await h.json(await h.call(`/${PROJECT}/timeline`, { method: 'PUT', headers: A, body: JSON.stringify({ timeline: { tracks: 5 } }) }));
  assert.equal(bad.status, 422);
  assert.equal(bad.body.error, 'invalid_timeline');
  assert.deepEqual(bad.body.errors, ['tracks must be an array']);
  const t = { ...starter(), width: 1920 };
  const ok = await h.json(await h.call(`/${PROJECT}/timeline`, { method: 'PUT', headers: A, body: JSON.stringify({ timeline: t }) }));
  assert.equal(ok.status, 200);
  assert.equal((await h.json(await h.call('/' + PROJECT, { headers: A }))).body.timeline.width, 1920);
  assert.equal((await h.json(await h.call('/' + PROJECT, { headers: B }))).body.timeline.width, 1280); // another person: starter
  await h.close();
});

test('upload is forbidden in production and when STUDIO_EDITOR_LOCAL_MEDIA=0', async () => {
  for (const env of [{ NODE_ENV: 'production' }, { STUDIO_EDITOR_LOCAL_MEDIA: '0' }]) {
    const h = await harness({ env });
    const r = await h.json(await upload(h));
    assert.equal(r.status, 403);
    assert.equal(r.body.error, 'local_media_off');
    assert.equal((await h.json(await h.call('/' + PROJECT, { headers: A }))).body.local_media, false);
    await h.close();
  }
  const h = await harness({ env: { NODE_ENV: 'production' } });
  assert.equal((await upload(h, {})).status, 401);
  await h.close();
});

test('upload stores media, lists it with a signed url; non-media -> 415; files serve with Range and download', async () => {
  const h = await harness();
  const up = await h.json(await upload(h));
  assert.equal(up.status, 200);
  const item = up.body.item;
  assert.match(item.id, /^em_[0-9a-f]{24}$/);
  assert.equal(item.name, 'clip one.mp4');
  assert.equal(item.kind, 'video');
  assert.equal(item.source, 'local');
  assert.ok(!('path' in item));
  assert.match(item.url, /^\/studio-api\/editor\/file\/[\w-]+\.[\w-]+$/);

  const listed = (await h.json(await h.call('/' + PROJECT, { headers: A }))).body.media;
  assert.equal(listed.length, 1);
  assert.equal(listed[0].id, item.id);
  assert.deepEqual((await h.json(await h.call('/' + PROJECT, { headers: B }))).body.media, []);

  const origin = h.base.replace('/studio-api/editor', '');
  const file = await fetch(origin + item.url);
  assert.equal(file.status, 200);
  assert.equal(file.headers.get('content-type'), 'video/mp4');
  assert.match(file.headers.get('cache-control'), /private, max-age=300/);
  assert.equal(await file.text(), 'MEDIA-bytes');
  const ranged = await fetch(origin + item.url, { headers: { Range: 'bytes=0-4' } });
  assert.equal(ranged.status, 206);
  assert.equal(await ranged.text(), 'MEDIA');
  const dl = await fetch(origin + item.url + '?download=1');
  assert.match(dl.headers.get('content-disposition'), /^attachment; filename="clip one\.mp4"$/);

  const nope = await h.json(await upload(h, A, 'just text bytes', 'image/png', 'x.png'));
  assert.equal(nope.status, 415);
  assert.equal(nope.body.error, 'unsupported_media');
  assert.equal((await h.json(await h.call('/' + PROJECT, { headers: A }))).body.media.length, 1);
  await h.close();
});

test('file route: bad token, tampered token and expired token all 404', async () => {
  let t = Date.now();
  const links = createLinks({ ttlMs: 1000, now: () => t });
  const h = await harness({ links });
  const item = (await h.json(await upload(h))).body.item;
  const origin = h.base.replace('/studio-api/editor', '');
  assert.equal((await fetch(origin + item.url)).status, 200);
  assert.equal((await fetch(origin + '/studio-api/editor/file/garbage')).status, 404);
  const [body, sig] = item.url.split('/').pop().split('.');
  assert.equal((await fetch(origin + `/studio-api/editor/file/${body}.${sig.slice(0, -2)}AA`)).status, 404);
  t += 5000;
  assert.equal((await fetch(origin + item.url)).status, 404);
  await h.close();
});

test('render flow: queued job -> done with signed render urls; renders list; busy limit', async () => {
  const h = await harness();
  const item = (await h.json(await upload(h))).body.item;
  const t = starter();
  t.tracks[0].clips.push({ id: 'c_1', media_id: item.id, start: 0, in: 0, out: 3, volume: 1 });
  const post = async body => h.json(await h.call(`/${PROJECT}/render`, { method: 'POST', headers: A, body: JSON.stringify(body) }));

  assert.equal((await post({ timeline: { tracks: 1 } })).status, 422);
  assert.equal((await post({ timeline: t, quality: 'huge' })).status, 400);

  const started = await post({ timeline: t, quality: 'preview' });
  assert.equal(started.status, 200);
  const id = started.body.job.id;
  let job;
  for (let i = 0; i < 100; i++) {
    job = (await h.json(await h.call('/jobs/' + id, { headers: A }))).body.job;
    if (job.status === 'done' || job.status === 'failed') break;
    await new Promise(r => setTimeout(r, 20));
  }
  assert.equal(job.status, 'done');
  assert.equal(job.progress, 1);
  assert.match(job.render.id, /^rnd_[0-9a-f]{24}$/);
  assert.equal(job.render.project, PROJECT);
  assert.equal(job.render.duration, 3);
  assert.equal(job.render.size, 'RENDERED-MP4-BYTES'.length);
  assert.equal(job.render.download_url, job.render.url + '?download=1');
  assert.equal((await h.call('/jobs/' + id, { headers: B })).status, 404); // not Bob's job

  const origin = h.base.replace('/studio-api/editor', '');
  const dl = await fetch(origin + job.render.download_url);
  assert.equal(await dl.text(), 'RENDERED-MP4-BYTES');
  assert.match(dl.headers.get('content-disposition'), /^attachment; filename="morpheus-edit-\d{4}-\d{2}-\d{2}\.mp4"$/);
  assert.equal(dl.headers.get('content-type'), 'video/mp4');

  const renders = (await h.json(await h.call(`/${PROJECT}/renders`, { headers: A }))).body.renders;
  assert.equal(renders.length, 1);
  assert.equal(renders[0].id, job.render.id);
  assert.deepEqual((await h.json(await h.call(`/${PROJECT}/renders`, { headers: B }))).body.renders, []);
  const cost = h.costs.find(c => c.kind === 'render');
  assert.equal(cost.user, 'alice');
  assert.equal(cost.quality, 'preview');
  assert.equal(cost.render, job.render.id);

  // Two jobs may be queued or running per person; the third is refused.
  let release;
  h.gate.block = new Promise(r => { release = r; });
  assert.equal((await post({ timeline: t })).status, 200);
  assert.equal((await post({ timeline: t })).status, 200);
  const busy = await post({ timeline: t });
  assert.equal(busy.status, 429);
  assert.equal(busy.body.error, 'render_busy');
  release();
  await Promise.all([...h.queue.jobs.values()].map(j => j.done));
  await h.close();
});

test('failed render reports a short code, never a path', async () => {
  const h = await harness({ deps: { renderTimeline: async () => { throw new Error('ffmpeg exploded at C:\\secret\\path'); } } });
  const item = (await h.json(await upload(h))).body.item;
  const t = starter();
  t.tracks[0].clips.push({ id: 'c_1', media_id: item.id, start: 0, in: 0, out: 3, volume: 1 });
  const { body } = await h.json(await h.call(`/${PROJECT}/render`, { method: 'POST', headers: A, body: JSON.stringify({ timeline: t }) }));
  await Promise.all([...h.queue.jobs.values()].map(j => j.done));
  const job = (await h.json(await h.call('/jobs/' + body.job.id, { headers: A }))).body.job;
  assert.equal(job.status, 'failed');
  assert.equal(job.error, 'render_failed');
  assert.ok(!JSON.stringify(job).includes('secret'));
  await h.close();
});

test('transcribe: first call transcribes and costs, second is cached', async () => {
  let calls = 0;
  const h = await harness({ deps: { transcribeFile: async () => { calls++; return { text: 'hi', words: [{ text: 'hi', start: 0, end: 1 }], segments: [{ start: 0, end: 1, text: 'hi' }], duration: 60, model: 'whisper-1', cost_usd: 0.006 }; } } });
  const item = (await h.json(await upload(h))).body.item;
  const t = starter();
  t.tracks[0].clips.push({ id: 'c_1', media_id: item.id, start: 0, in: 0, out: 3, volume: 1 });
  const post = async body => h.json(await h.call(`/${PROJECT}/transcribe`, { method: 'POST', headers: A, body: JSON.stringify(body) }));
  const first = await post({ clip_id: 'c_1', timeline: t });
  assert.equal(first.status, 200);
  assert.equal(first.body.cached, false);
  assert.equal(first.body.words, 1);
  assert.equal(first.body.model, 'whisper-1');
  assert.equal(first.body.dialogue[0].source_clip, 'c_1');
  const second = await post({ clip_id: 'c_1', timeline: t });
  assert.equal(second.body.cached, true);
  assert.equal(calls, 1);
  const cost = h.costs.filter(c => c.purpose === 'editor_transcribe');
  assert.equal(cost.length, 1);
  assert.equal(cost[0].provider, 'openai');
  assert.equal(cost[0].media, item.id);
  assert.equal(cost[0].cost_usd, 0.006);
  assert.equal((await post({ clip_id: 'c_missing', timeline: t })).status, 404);
  await h.close();
});

test('plan: returns the plan and records cost; an invalid plan is 422 and still records cost; one at a time', async () => {
  let mode = 'ok';
  let release;
  const gate = new Promise(r => { release = r; });
  const planEdit = async ({ prompt, validate, timeline }) => {
    if (mode === 'slow') await gate;
    const meta = { usage: { input_tokens: 10, output_tokens: 5 }, cost_usd: 0.001, prediction_id: 'p1' };
    if (mode === 'bad') throw Object.assign(new Error('invalid_plan'), { status: 422, errors: ['out beyond duration'], ...meta });
    assert.equal(validate(timeline).ok, true);
    return { summary: 'did ' + prompt, timeline, ...meta };
  };
  const h = await harness({ deps: { planEdit } });
  const post = async body => h.json(await h.call(`/${PROJECT}/plan`, { method: 'POST', headers: A, body: JSON.stringify(body) }));
  const t = starter();
  const ok = await post({ prompt: 'trim it', timeline: t });
  assert.equal(ok.status, 200);
  assert.equal(ok.body.summary, 'did trim it');
  assert.equal(ok.body.cost_usd, 0.001);
  const cost = h.costs.find(c => c.purpose === 'video_edit_plan');
  assert.equal(cost.provider, 'replicate');
  assert.equal(cost.model, 'anthropic/claude-opus-5.5');
  assert.equal(cost.prediction_id, 'p1');

  mode = 'bad';
  const bad = await post({ prompt: 'x', timeline: t });
  assert.equal(bad.status, 422);
  assert.equal(bad.body.error, 'invalid_plan');
  assert.deepEqual(bad.body.errors, ['out beyond duration']);
  assert.equal(h.costs.filter(c => c.purpose === 'video_edit_plan').length, 2);

  assert.equal((await post({ prompt: '', timeline: t })).status, 400);
  assert.equal((await post({ prompt: 'x', timeline: { tracks: 1 } })).status, 422);

  mode = 'slow';
  const first = post({ prompt: 'a', timeline: t });
  await new Promise(r => setTimeout(r, 50));
  const second = await post({ prompt: 'b', timeline: t });
  assert.equal(second.status, 409);
  assert.equal(second.body.error, 'plan_running');
  release();
  assert.equal((await first).status, 200);
  await h.close();
});

test('workspace import dedupes by media_id; workspaces route lists outputs', async () => {
  const mid = 'media_' + 'a'.repeat(32);
  let fetched = 0;
  const h = await harness({ deps: {
    mediaTools: () => ({}),
    listWorkspaces: async () => [{ id: 'workspace_one', name: 'One', output: 'video', time_points: [] }],
    workspaceMedia: async () => ({ clips: [{ media_id: mid, role: 'clip', mime_type: 'video/mp4', duration_s: 8 }], audio: [], pages: [] }),
    cachedFile: async (_t, _p, id, dir) => { fetched++; const { mkdir } = await import('node:fs/promises'); await mkdir(dir, { recursive: true }); const f = path.join(dir, id + '.mp4'); await writeFile(f, 'MEDIA-from-morpheus'); return f; },
  } });
  const ws = await h.json(await h.call(`/${PROJECT}/workspaces`, { headers: A }));
  assert.deepEqual(ws.body.workspaces, [{ id: 'workspace_one', name: 'One', output: 'video' }]);
  const post = async body => h.json(await h.call(`/${PROJECT}/media/workspace`, { method: 'POST', headers: A, body: JSON.stringify(body) }));
  assert.equal((await post({ workspace_id: '../x' })).status, 400);
  const one = await post({ workspace_id: 'workspace_one' });
  assert.equal(one.status, 200);
  assert.equal(one.body.items.length, 1);
  assert.equal(one.body.items[0].source, 'workspace');
  assert.equal(one.body.items[0].media_id, mid);
  const two = await post({ workspace_id: 'workspace_one' });
  assert.equal(two.body.items[0].id, one.body.items[0].id);
  assert.equal(fetched, 1);
  await h.close();
});
