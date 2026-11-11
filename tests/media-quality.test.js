// Media quality guards (production spec 20261109): the clip prompt budget, the configurable clip resolution, search opt-in for
// Nano Banana, the vision verdict hook, and the cast-state and frame-regenerate templates. Every check runs the real functions with
// fake stores and fake providers: no provider, no spend, no network.
import test from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { budgetClipPrompt, videoClipPrompt } from '../src/core/prompts/presets.js';
import { missingPresetFields, presetPrompt } from '../src/core/prompts/route-prompts.js';
import { applyVideoDefaults, collectProviderJob, prepareProviderJob } from '../src/core/execution/jobs.js';
import { NATIVE_VIDEO_TOOLS, SEEDANCE_PROMPT_MAX } from '../src/core/execution/native-higgsfield.js';
import { nanoBananaInput } from '../src/core/execution/replicate-images.js';
import { NANO, PRICE_TABLE, SEEDANCE, clipResolutionOf, setClipResolution, tablePrice } from '../src/core/execution/routes.js';
import { toolContractHash } from '../src/core/execution/provider-session.js';
import { loadConfig } from '../src/core/config.js';

const OWNER = 'user_quality_writer';
const PROJECT = 'project_quality';
const T0 = Date.parse('2026-11-09T12:00:00Z');
const STYLE = 'Graphic noir, 35mm grain.';
const GEN = { name: 'generate_image', description: '', inputSchema: { type: 'object' } };
const WAIT = { name: 'jobs_wait', description: '', inputSchema: { type: 'object' } };
const done = { status: 'completed', result_url: 'https://cdn.higgsfield.ai/out.png' };

// 1. The clip prompt budget: the style line stays first, the fixed header is cut before the beats, and every cut is reported.
test('budgetClipPrompt: nothing is cut under the limit; over it the header is cut first, then the beats, and the style line stays first', () => {
  const short = budgetClipPrompt({ style_line: STYLE, header: '[Image1] is the Director Board.', body: '0-8s: Mara runs.', max: SEEDANCE_PROMPT_MAX });
  assert.deepEqual(short, { text: `${STYLE} [Image1] is the Director Board. 0-8s: Mara runs.`, cut: [] });
  const header = 'Header words. '.repeat(10);
  const body = Array.from({ length: 40 }, (_, i) => `${i * 8}-${i * 8 + 8}s: Mara climbs the stairs and looks back at the door.`).join(' ');
  assert.ok(body.length > SEEDANCE_PROMPT_MAX, 'the fixture is over the limit');
  const long = budgetClipPrompt({ style_line: STYLE, header, body, max: SEEDANCE_PROMPT_MAX });
  assert.ok(long.text.length <= SEEDANCE_PROMPT_MAX, `text is ${long.text.length} chars`);
  assert.ok(long.text.startsWith(STYLE), 'the style line is first');
  assert.deepEqual(long.cut.map(c => c.part), ['header', 'body']);
  assert.equal(long.cut[0].from, header.trim().length);
  assert.equal(long.cut[0].to, 0, 'the header is cut away before any beat');
});

test('videoClipPrompt: the style line is the first words of the prompt, the beats follow it', () => {
  const p = videoClipPrompt({ action: '0-8s: Mara runs.', style_line: STYLE, lipsync: 'voiceover' });
  assert.ok(p.startsWith(STYLE), p);
  assert.ok(p.endsWith('0-8s: Mara runs.'), p);
});

// A clip prompt over the Seedance limit, prepared through prepareProviderJob: the job carries prompt_truncated, and the final prompt is
// the one frozen on the job (the dispatch cut is reported, never silent).
function prepareHarness() {
  const prepared = [];
  const session = {
    tools: async () => NATIVE_VIDEO_TOOLS,
    call: async () => { throw new Error('no provider call expected at prepare'); },
  };
  const ctx = {
    owner: OWNER, config: { executionEnabled: true }, clock: () => T0,
    repo: {
      wave: async () => ({ approved: false }),
      execution: async (owner, action, p) => {
        if (action !== 'prepare') throw Object.assign(new Error('unknown_action'), { status: 400 });
        prepared.push(p);
        return { job_id: 'job_' + randomUUID().replaceAll('-', ''), project_id: PROJECT, state: 'prepared', version: 1, outputs: [], inputs_bound: [], response: null, spec: p.spec, updated_at: new Date(T0).toISOString() };
      },
    },
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn(session) },
    storyAtom: { isDown: () => false, raiseFlag: async () => ({ ok: true }) },
  };
  return { ctx, prepared };
}
test('prepareProviderJob: a Seedance prompt over the limit is reported as prompt_truncated and the job is not approved', async () => {
  const h = prepareHarness();
  const prompt = STYLE + ' ' + 'Mara runs up the stairs. '.repeat(90);
  assert.ok(prompt.length > SEEDANCE_PROMPT_MAX, `fixture ${prompt.length} chars`);
  const result = await prepareProviderJob(h.ctx, { route: 'clip_extend', project_id: PROJECT, workspace_id: 'ws_q', node: 'board_q', prompt, prompt_field: 'params.prompt', provider: 'higgsfield', idempotency_key: 'idem_q' });
  const w = result.data.warnings.find(x => x.code === 'prompt_truncated');
  assert.deepEqual(w, { code: 'prompt_truncated', from: prompt.trim().length, to: SEEDANCE_PROMPT_MAX });
  assert.equal(result.data.readiness.ready, false);
  assert.ok(result.data.readiness.codes.includes('prompt_truncated'));
  assert.ok(result.data.final_prompt.startsWith(STYLE), 'the final prompt keeps the style line first');
});

// 2. The clip resolution is configuration (CLIP_RESOLUTION), default 480p, and the price table decides what can be priced.
test('clip resolution: unset is 720p; the configured value reaches applyVideoDefaults; an unpriced resolution is used, never refused', () => {
  const svc = { role: 'mcp', name: 'morpheus', version: '1', defaultOrigin: 'https://morpheus.example', ui: null, redirectPolicy: 'open' };
  assert.equal(loadConfig({}, svc).clipResolution, '720p');
  assert.equal(loadConfig({ CLIP_RESOLUTION: '720p' }, svc).clipResolution, '720p');
  assert.throws(() => loadConfig({ CLIP_RESOLUTION: '4k' }, svc), /Invalid CLIP_RESOLUTION/);
  assert.deepEqual([...new Set(PRICE_TABLE.entries.filter(e => e.model === SEEDANCE).map(e => e.match.resolution))], ['480p'], 'only 480p has a price');
  const video = { name: 'generate_video', inputSchema: NATIVE_VIDEO_TOOLS[0].inputSchema };
  const before = clipResolutionOf();
  try {
    assert.equal(clipResolutionOf(), '720p');
    setClipResolution('1080p');
    assert.equal(applyVideoDefaults(video, { params: { model: 'seedance_2_5' } }, 'params.prompt').params.resolution, '1080p');
    assert.equal(applyVideoDefaults(video, { params: { model: 'seedance_2_5', resolution: '480p' } }, 'params.prompt').params.resolution, '480p', 'a caller resolution is used as given');
    assert.equal(tablePrice({ model: SEEDANCE, mode: 'omni_reference', resolution: clipResolutionOf() }, 10), null, 'an unpriced resolution has no table price; the wave reports its cost as not known');
  } finally {
    setClipResolution(before);
  }
  assert.equal(applyVideoDefaults(video, { params: { model: 'seedance_2_5' } }, 'params.prompt').params.resolution, '720p');
});

// 3. Search is on for every call (Nik 2026-10-31); live run 2026-11-11: ungrounded predictions all failed at Replicate.
test('nanoBananaInput: search is on by default and off only when params.search is false', () => {
  const plain = nanoBananaInput({ prompt: 'Edit image 1. Change only the state.', aspect_ratio: '16:9', resolution: '2k' });
  assert.deepEqual([plain.google_search, plain.image_search], [true, true]);
  const off = nanoBananaInput({ prompt: 'A lighthouse on a map.', aspect_ratio: '1:1', resolution: '1k', search: false });
  assert.deepEqual([off.google_search, off.image_search], [false, false]);
  assert.equal(nanoBananaInput({ prompt: 'x', search: 'no' }).google_search, true, 'only the boolean false turns search off');
});

// 4. The vision verdict hook: not_run without a hook, the named mismatches with one, an error verdict when the hook throws, and a redo
// suggestion (never a spend) only for a mismatch on a job with a positive retry budget.
function collectHarness({ hook, retry_budget } = {}) {
  const store = new Map();
  const spec = { kind: 'morpheus.provider_request/v2', provider: 'higgsfield', route: 'location_draft', tool: 'generate_image', tool_description: '',
    schema_hash: toolContractHash(GEN), arguments: { params: { model: NANO, aspect_ratio: '16:9', prompt: 'A lamp on a desk.' } }, ...(retry_budget !== undefined ? { retry_budget } : {}) };
  const job = { job_id: 'job_' + randomUUID().replaceAll('-', ''), project_id: PROJECT, state: 'response_received', version: 2, retry_of: null, lease_id: null, error_code: null,
    updated_at: new Date(T0).toISOString(), outputs: [], inputs_bound: [], response: { structuredContent: { job_id: randomUUID() } }, spec };
  store.set(job.job_id, job);
  const view = j => ({ ...j, outputs: [], inputs_bound: [] });
  const calls = [];
  const execution = async (owner, action, p) => {
    calls.push(action);
    if (action === 'read') return view(store.get(p.job_id));
    if (action === 'ingest_reserve') return { media_id: 'media_' + randomUUID().replaceAll('-', ''), status: 'ready' };
    if (action === 'ingest_finalize') return { association: null };
    if (action === 'ingest_complete') { const j = { ...store.get(p.job_id), state: 'ingested' }; store.set(j.job_id, j); return view(j); }
    throw Object.assign(new Error('unknown_action'), { status: 400 });
  };
  const session = { tools: async () => [GEN, WAIT], call: async (name, args) => {
    if (name !== 'jobs_wait') throw new Error('unexpected tool ' + name);
    return { structuredContent: { jobs: args.jobs.map(({ index, job_id }) => ({ index, job_id, ...done })) } };
  } };
  const ctx = {
    owner: OWNER, config: { executionEnabled: true }, clock: () => T0,
    repo: { execution },
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn(session) },
    storyAtom: { isDown: () => false, raiseFlag: async () => ({ ok: true }) },
    outputs: async () => ({ bytes: Buffer.alloc(8), mime: 'image/png', size: 8, sha256: 'a'.repeat(64), source_host: 'cdn.higgsfield.ai' }),
    ...(hook ? { visionVerdict: hook } : {}),
  };
  return { ctx, job, calls, collect: () => collectProviderJob(ctx, { project_id: PROJECT, job_id: job.job_id }) };
}

test('collectProviderJob: with no vision hook the stored result carries verdict not_run (no_vision_hook) and no redo', async () => {
  const h = collectHarness();
  const r = await h.collect();
  assert.deepEqual(r.data.verdict, { status: 'not_run', reason: 'no_vision_hook', mismatches: [] });
  assert.equal(r.data.redo_suggested, undefined);
  assert.equal(r.data.state, 'ingested');
});

test('collectProviderJob: a hook that returns mismatches gives the named mismatches; a redo is suggested only with a positive retry budget', async () => {
  const mismatch = { status: 'mismatch', mismatches: [{ what: 'wardrobe', expected: 'red wool coat', found: 'blue denim jacket' }] };
  const seen = [];
  const hook = async args => { seen.push(args); return mismatch; };
  const noBudget = await collectHarness({ hook }).collect();
  assert.deepEqual(noBudget.data.verdict, mismatch);
  assert.equal(noBudget.data.redo_suggested, undefined, 'no budget, no suggestion');
  assert.equal(seen[0].files.length, 1);
  assert.deepEqual(seen[0].references, [], 'the job inputs are the references');

  const withBudget = collectHarness({ hook, retry_budget: 1 });
  const r = await withBudget.collect();
  assert.equal(r.data.verdict.status, 'mismatch');
  assert.equal(r.data.redo_suggested, true, 'a suggestion only: the redo is not spent here');
  assert.ok(!withBudget.calls.includes('prepare'), 'nothing is prepared or submitted by the collect');
});

test('collectProviderJob: a hook that throws gives an error verdict with its message; the stored result stands', async () => {
  const r = await collectHarness({ hook: async () => { throw new Error('vision backend timeout'); } }).collect();
  assert.deepEqual(r.data.verdict, { status: 'error', reason: 'vision backend timeout', mismatches: [] });
  assert.equal(r.data.state, 'ingested');
});

// 5. Cast state and frame regenerate templates.
test('presetPrompt cast_state: an edit of image 1 that names the state and changes only it; the state is required', () => {
  const cs = presetPrompt('cast_state', { name: 'Julie', state: 'soaked from the rain, hair flat', style_line: 'Oil paint.' });
  assert.match(cs, /^Edit image 1, the identity sheet of Julie\./);
  assert.ok(cs.includes('soaked from the rain, hair flat'));
  assert.ok(cs.includes('Change only the state'));
  assert.ok(cs.endsWith('Oil paint.'));
  assert.deepEqual(missingPresetFields('cast_state', { name: 'Julie' }), ['state']);
});

test('presetPrompt frame_regenerate: an edit of image 1 that repaints one frame with the given action and place', () => {
  const fr = presetPrompt('frame_regenerate', { action: 'Julie opens the door', where: 'the hallway', time_of_day: 'dusk' });
  assert.match(fr, /^Edit image 1: repaint this storyboard frame/);
  assert.ok(fr.includes('Change only the action: Julie opens the door.'));
  assert.ok(fr.includes('Place: the hallway.') && fr.includes('Time of day: dusk.'));
  assert.deepEqual(missingPresetFields('frame_regenerate', {}), [], 'nothing is required by code');
});

// Live run 2026-11-11: every cast sheet and storyboard frame sent with grounding off failed at Replicate (RefreshError invalid_grant)
// while every grounded call succeeded; grounding is on for every route again (Nik 2026-10-31), never a priced argument.
test('search grounding is added only at the Replicate dispatch, on for every route', async () => {
  const { replicateParams } = await import('../src/core/execution/jobs.js');
  const { providerArguments } = await import('../src/core/execution/routes.js');
  for (const route of ['location_draft', 'location_icon', 'prop_base', 'cast_turnaround', 'identity_variant', 'wardrobe', 'cast_state', 'board_frame', 'image_edit']) {
    assert.equal('search' in providerArguments(route).arguments.params, false, route + ': search is not a priced argument');
    assert.equal(replicateParams({ route }, { prompt: 'x' }).search, true, route);
  }
});

test('the automatic clip extension is off unless the server opts in: an incomplete clip is flagged and no extension job is prepared', async () => {
  const { checkClipDialogue } = await import('../src/core/execution/jobs.js');
  const calls = [], flags = [];
  const ctx = {
    owner: 'user_julie_writer', config: {},
    repo: { execution: async (owner, action, p) => { calls.push(action); return { job_id: 'job_ext' }; }, media: async () => { throw new Error('nothing is stored'); }, wave: async () => ({ approved: true }) },
    storyAtom: { raiseFlag: async (owner, f) => { flags.push(f); } },
    transcribe: async () => 'Where were you?',
    trimTail: async () => Buffer.from('tail'),
  };
  const job = { job_id: 'job_clip', project_id: 'project_julie', workspace_id: 'workspace_0001', spec: { route: 'clip', board: 'time_block_x',
    dialogue: [{ time_point: 'time_point_0001', lines: ['Where were you?'] }, { time_point: 'time_point_0002', lines: ['I waited all night by the pier for you.'] }] } };
  const out = await checkClipDialogue(ctx, job, { media_id: 'media_clip', bytes: Buffer.from('x'), mime: 'video/mp4' });
  assert.equal(out.outcome, 'flagged');
  assert.equal(out.reason, 'auto_extension_off');
  assert.ok(!calls.includes('prepare_extension'), 'no extension job is prepared');
  assert.ok(flags.some(f => f.kind === 'dialogue_incomplete' && /AUTO_CLIP_EXTENSION/.test(f.message)));
});
