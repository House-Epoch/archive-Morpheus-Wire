import test from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import sharp from 'sharp';
import { safeError } from '../src/core/app.js';
import { NEEDS_CHECK_MS, WORKSPACE_RATIOS, collectProviderJob, executeProviderJob, expectedRatio, manualRetryImageJob, prepareProviderJob, routeArguments } from '../src/core/execution/jobs.js';
import { fetchProviderOutput } from '../src/core/execution/provider-output.js';
import { ROUTES, NANO, GPT, providerArguments } from '../src/core/execution/routes.js';
import { toolContractHash } from '../src/core/execution/provider-session.js';

// Provider job guards (gaps 1, 3, 14): a fake provider session and a fake execution store, so the code paths run without
// a database, a provider or a spend. The store stands in for the mwcp_execution actions; prepare_retry is not in the SQL
// yet (see the report), so its refusal is exercised as an unknown action.

const OWNER = 'user_julie_writer';
const PROJECT = 'project_julie';
const T0 = Date.parse('2026-10-23T12:00:00Z');
const MIN = 60 * 1000;

const GEN = { name: 'generate_image', description: '', inputSchema: { type: 'object' } };
const WAIT = { name: 'jobs_wait', description: '', inputSchema: { type: 'object' } };
const HASH = toolContractHash(GEN);
const PROMPT = 'Ren at the gate';

// A job that has been submitted and has a receipt (response_received), as collect sees it.
const jobFor = (route, { state = 'response_received', retry_of = null, at = T0, response, providerId = randomUUID(), arguments: args, job_id } = {}) => {
  const r = ROUTES[route];
  return {
    job_id: job_id ?? 'job_' + randomUUID().replaceAll('-', ''), project_id: PROJECT, state, version: 2, retry_of, lease_id: null, error_code: null,
    updated_at: new Date(at).toISOString(), outputs: [], inputs_bound: [],
    response: response ?? { structuredContent: { job_id: providerId } },
    spec: { kind: 'morpheus.provider_request/v2', provider: 'higgsfield', route, tool: 'generate_image', tool_description: '', schema_hash: HASH,
      arguments: args ?? { params: { model: r.model, aspect_ratio: r.args.aspect_ratio, prompt: PROMPT } } },
  };
};

// One harness: a store of jobs, a provider session whose poll answers statusOf(providerJobId), and a flag recorder.
// ignoreCovered simulates a store that approves an uncovered fallback; the job code must still refuse to submit it.
function harness({ jobs = [], statusOf = () => ({ status: 'running' }), outputs, retryState = 'approved', ignoreCovered = false, now = T0 } = {}) {
  const store = new Map(jobs.map(j => [j.job_id, j]));
  const h = { store, calls: [], flags: [], submitted: [], now };
  const view = j => ({ ...j, outputs: [], inputs_bound: [] });
  const need = id => { const j = store.get(id); if (!j) throw Object.assign(new Error('not_found'), { status: 404 }); return j; };
  h.execution = async (owner, action, p) => {
    h.calls.push({ action, p });
    if (action === 'read') return view(need(p.job_id));
    if (action === 'claim') { const j = { ...need(p.job_id), state: 'dispatching', lease_id: randomUUID(), version: 3 }; store.set(j.job_id, j); return view(j); }
    if (action === 'response') {
      const j = { ...need(p.job_id), state: 'response_received', response: p.response, updated_at: new Date(h.now).toISOString(), version: 4 };
      store.set(j.job_id, j); return view(j);
    }
    if (action === 'ingest_fail') {
      const j = need(p.job_id);
      if (j.state === 'provider_failed') return view(j);
      if (j.state !== 'response_received') throw Object.assign(new Error('invalid_state'), { status: 409 });
      const next = { ...j, state: 'provider_failed', error_code: p.error_code, version: j.version + 1 }; store.set(j.job_id, next); return view(next);
    }
    if (action === 'prepare_retry') {
      // As the store does: an uncovered retry (the fallback costs more) waits prepared for a fresh APPROVE.
      const state = p.covered === false && !ignoreCovered ? 'prepared' : retryState;
      const retry = { ...jobFor(p.spec.route, { at: h.now, arguments: p.spec.arguments }), job_id: 'job_' + randomUUID().replaceAll('-', ''),
        state, retry_of: p.retry_of, spec: p.spec, version: 1, response: null };
      store.set(retry.job_id, retry); return view(retry);
    }
    if (action === 'cancel') { const j = need(p.job_id); if (!['prepared', 'approved'].includes(j.state)) throw Object.assign(new Error('invalid_state'), { status: 409 }); const next = { ...j, state: 'cancelled' }; store.set(j.job_id, next); return view(next); }
    throw Object.assign(new Error('unknown_action'), { status: 400 });
  };
  const session = {
    tools: async () => [GEN, WAIT],
    call: async (name, args) => {
      if (name === 'jobs_wait') return { structuredContent: { jobs: args.jobs.map(({ index, job_id }) => ({ index, job_id, ...statusOf(job_id) })) } };
      if (name === 'generate_image') { h.submitted.push(args); return { structuredContent: { job_id: randomUUID() } }; }
      throw new Error('unexpected tool ' + name);
    },
  };
  h.ctx = {
    owner: OWNER, config: { executionEnabled: true }, clock: () => h.now,
    repo: { execution: h.execution, executionManualRetry: async (owner, p) => {
      h.calls.push({ action: 'manual_retry', p });
      const original = store.get(p.job_id);
      if (!original || original.state !== 'provider_failed' || original.spec.manual_retry_of) throw Object.assign(new Error('manual_retry_unavailable'), { status: 409 });
      const retry = { ...jobFor(original.spec.route, { state: 'prepared', arguments: original.spec.arguments }),
        retry_of: original.job_id, spec: { ...original.spec, manual_retry_of: original.job_id } };
      store.set(retry.job_id, retry); return view(retry);
    } },
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn(session) },
    storyAtom: { isDown: () => false, raiseFlag: async (owner, payload) => { h.flags.push(payload); return { ok: true }; } },
    outputs: outputs ?? (async () => ({ bytes: Buffer.alloc(8), mime: 'image/png', size: 8, sha256: 'a'.repeat(64), source_host: 'cdn.higgsfield.ai' })),
  };
  return h;
}
const done = { status: 'completed', result_url: 'https://cdn.higgsfield.ai/out.png' };
const failedAtProvider = { status: 'failed' };
const called = (h, action) => h.calls.filter(c => c.action === action);
const collect = (h, job, extra = {}) => collectProviderJob(h.ctx, { project_id: PROJECT, job_id: job.job_id, ...extra });
const checked = { problems: ['aspect_ratio_mismatch'], mime: 'image/png', size: 8, sha256: 'a'.repeat(64), bytes: Buffer.alloc(8), source_host: 'cdn.higgsfield.ai' };

test('confirmed image provider failure does not auto-fallback or resubmit', async () => {
  const job = jobFor('identity_variant', { providerId: 'a0000000-0000-4000-8000-000000000099' });
  const h = harness({ jobs: [job], statusOf: () => failedAtProvider });
  const out = await collect(h, job);
  assert.equal(out.data.state, 'provider_failed');
  assert.equal(called(h, 'prepare_retry').length, 0);
  assert.equal(called(h, 'manual_retry').length, 0);
  assert.equal(h.submitted.length, 0);
});

test('manual image retry prepares the exact frozen request and still waits for approval', async () => {
  const job = jobFor('identity_variant', { state: 'provider_failed' });
  const h = harness({ jobs: [job] });
  const out = await manualRetryImageJob(h.ctx, { project_id: PROJECT, job_id: job.job_id });
  assert.equal(out.data.state, 'prepared');
  assert.equal(out.data.manual_retry_of, job.job_id);
  assert.equal(called(h, 'manual_retry').length, 1);
  assert.equal(called(h, 'claim').length, 0);
  assert.equal(h.submitted.length, 0);
});

test('ambiguous image job cannot be manually resubmitted', async () => {
  const job = jobFor('identity_variant', { state: 'needs_reconciliation' });
  const h = harness({ jobs: [job] });
  await assert.rejects(manualRetryImageJob(h.ctx, { project_id: PROJECT, job_id: job.job_id }), { message: 'manual_retry_unavailable' });
  assert.equal(called(h, 'manual_retry').length, 0);
  assert.equal(h.submitted.length, 0);
});

// --------------------------------------------------------------- gap 1: the route decides model and aspect ratio
test('route arguments: omitted values take the route table, a different model or ratio is refused as route_mismatch', () => {
  const cast = ROUTES.cast_turnaround;
  const applied = routeArguments('cast_turnaround', cast, { params: { prompt: PROMPT } }, 'params.prompt');
  assert.deepEqual(applied.params, { prompt: PROMPT, model: NANO, aspect_ratio: '16:9', thinking_level: 'high', resolution: '2k' });

  assert.throws(() => routeArguments('cast_turnaround', cast, { params: { model: GPT } }, 'params.prompt'), err => {
    assert.equal(err.message, 'route_mismatch'); assert.equal(err.status, 400);
    assert.deepEqual(err.details, { route: 'cast_turnaround', fields: ['model'], models: [NANO] }); return true;
  });

  assert.throws(() => routeArguments('cast_turnaround', cast, { params: { model: GPT, aspect_ratio: '9:16' } }, 'params.prompt'),
    err => err.message === 'route_mismatch' && err.details.fields.join() === 'model,aspect_ratio');
  assert.throws(() => routeArguments('cast_turnaround', cast, { params: { aspect_ratio: '9:16' } }, 'params.prompt'),
    err => err.message === 'route_mismatch' && err.details.fields.join() === 'aspect_ratio');
  // The route's own values pass unchanged.
  assert.equal(routeArguments('cast_turnaround', cast, { params: { model: NANO, aspect_ratio: '16:9' } }, 'params.prompt').params.aspect_ratio, '16:9');
});

test('route arguments: a workspace route accepts the nine workspace ratios and refuses any other', () => {
  assert.deepEqual([...WORKSPACE_RATIOS], ['16:9', '9:16', '1:1', '4:5', '2:3', '3:2', '21:9', '4:3', '3:4']);
  const route = { model: NANO, args: { aspect_ratio: '16:9' }, aspect: 'workspace' };
  for (const ratio of WORKSPACE_RATIOS) assert.equal(routeArguments('ws', route, { params: { aspect_ratio: ratio } }, 'params.prompt').params.aspect_ratio, ratio);
  assert.equal(routeArguments('ws', route, { params: {} }, 'params.prompt').params.aspect_ratio, '16:9'); // omitted: the route default
  assert.throws(() => routeArguments('ws', route, { params: { aspect_ratio: '7:3' } }, 'params.prompt'), err => err.details.fields.join() === 'aspect_ratio');
  // A route without a workspace marker is a fixed ratio: 9:16 is refused for a 16:9 route.
  assert.throws(() => routeArguments('fixed', { model: NANO, args: { aspect_ratio: '16:9' } }, { params: { aspect_ratio: '9:16' } }, 'params.prompt'));
});

test('clip route accepts only native Seedance aspects and leaves markerless legacy aspect omitted', () => {
  assert.equal(ROUTES.clip.aspect, 'workspace');
  assert.deepEqual([...ROUTES.clip.workspace_aspects], ['16:9', '4:3', '1:1', '3:4', '9:16', '21:9']);
  for (const ratio of ROUTES.clip.workspace_aspects) {
    assert.equal(routeArguments('clip', ROUTES.clip, { params: { aspect_ratio: ratio } }, 'params.prompt').params.aspect_ratio, ratio);
  }
  for (const ratio of ['4:5', '2:3', '3:2']) {
    assert.throws(() => routeArguments('clip', ROUTES.clip, { params: { aspect_ratio: ratio } }, 'params.prompt'),
      err => err.message === 'route_mismatch' && err.details.fields.join() === 'aspect_ratio');
  }
  assert.equal(routeArguments('clip', ROUTES.clip, { params: {} }, 'params.prompt').params.aspect_ratio, undefined);
});

test('route arguments: only params-based prompts are checked; other shapes pass through', () => {
  const args = { prompt: 'x', model: 'anything' };
  assert.equal(routeArguments('cast_turnaround', ROUTES.cast_turnaround, args, 'prompt'), args);
});

test('prepare: the frozen spec carries the route model and ratio, and a mismatch never reaches the store', async () => {
  const h = harness();
  const tool = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
    prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' } } } } } };
  h.ctx.providers = { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [tool] }) };
  h.ctx.repo.execution = async (owner, action, p) => {
    h.calls.push({ action, p });
    if (action !== 'prepare') throw new Error('unexpected ' + action);
    return { job_id: 'job_prepared', project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
  };
  const prep = { project_id: PROJECT, idempotency_key: 'prepare-key-0001', provider: 'higgsfield', route: 'person_age', tool: 'generate_image',
    prompt_field: 'params.prompt', prompt: PROMPT, arguments: { params: {} } };
  await prepareProviderJob(h.ctx, prep);
  const spec = called(h, 'prepare')[0].p.spec;
  assert.deepEqual(spec.arguments.params, { prompt: PROMPT, model: NANO, aspect_ratio: '16:9', thinking_level: 'high', resolution: '2k' });

  h.calls.length = 0;
  await assert.rejects(prepareProviderJob(h.ctx, { ...prep, arguments: { params: { model: 'seedream_5_flash' } } }), err => err.message === 'route_mismatch' && err.details.fields.join() === 'model');
  assert.equal(called(h, 'prepare').length, 0);
});

// Live run 2026-11-11 item 2: the fallback the wave lists for an item (gpt_image_2_5) was refused as route_mismatch.
test('the route fallback model is accepted by name with its own args; on the Wallet it is refused before anything is stored', async () => {
  const frame = ROUTES.board_frame;
  const fb = routeArguments('board_frame', frame, { params: { model: GPT, thinking_level: 'high', resolution: '1k' } }, 'params.prompt').params;
  assert.deepEqual(fb, { model: GPT, variant: 'flare', quality: 'high', aspect_ratio: '16:9' });
  const h = harness();
  const tool = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
    prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, variant: { type: 'string' }, quality: { type: 'string' } } } } } };
  h.ctx.providers = { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [tool] }) };
  h.ctx.repo.execution = async (owner, action, p) => {
    h.calls.push({ action, p });
    return { job_id: 'job_prepared', project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
  };
  const prep = { project_id: PROJECT, idempotency_key: 'prepare-key-0002', provider: 'higgsfield', route: 'person_age', tool: 'generate_image',
    prompt_field: 'params.prompt', prompt: PROMPT, arguments: { params: { model: GPT } } };
  await prepareProviderJob(h.ctx, prep);
  assert.equal(called(h, 'prepare')[0].p.spec.arguments.params.model, GPT);
  assert.equal(called(h, 'prepare')[0].p.spec.dispatch, undefined, 'the fallback goes to the connected provider, not Replicate');
  h.calls.length = 0;
  h.ctx.replicate = { upload: async () => 'f' };
  await assert.rejects(prepareProviderJob(h.ctx, { ...prep, provider: 'morpheus_wallet' }), err => err.message === 'native_route_unavailable' && /connected Higgsfield/.test(err.details.reason));
  assert.equal(called(h, 'prepare').length, 0);
});

// --------------------------------------------------------------- gap 4: needs_check after 15 minutes, never resubmitted
test('needs_check: a job still running at 14 minutes keeps polling; at 15 minutes it is flagged once and never resubmitted', async () => {
  const job = jobFor('cast_turnaround', { providerId: 'a0000000-0000-4000-8000-000000000001' });
  const h = harness({ jobs: [job], statusOf: () => ({ status: 'queued' }) });
  assert.equal(NEEDS_CHECK_MS, 15 * MIN);

  h.now = T0 + 14 * MIN;
  const early = await collect(h, job);
  assert.equal(early.data.state, 'response_received');
  assert.equal(early.data.poll_after_seconds, 10);
  assert.equal(h.flags.length, 0);

  h.now = T0 + 15 * MIN;
  const late = await collect(h, job);
  assert.equal(late.data.state, 'needs_check');
  assert.equal(h.flags.length, 1);
  assert.equal(h.flags[0].kind, 'needs_check');
  assert.match(h.flags[0].message, /not resubmitted/);

  h.now = T0 + 40 * MIN;
  assert.equal((await collect(h, job)).data.state, 'needs_check');
  assert.equal(h.flags.length, 1, 'one flag per job');

  assert.equal(called(h, 'claim').length, 0);
  assert.equal(called(h, 'prepare_retry').length, 0);
  assert.equal(h.submitted.length, 0, 'no provider submission');
});

// --------------------------------------------------------------- gap 14 / spec: an output that fails its checks
test('image output check failure is flagged and never auto-resubmitted', async () => {
  const job = jobFor('identity_variant', { providerId: 'a0000000-0000-4000-8000-000000000002' });
  const h = harness({ jobs: [job], statusOf: () => done, outputs: async () => checked });
  const out = await collect(h, job);
  assert.equal(called(h, 'prepare_retry').length, 0);
  assert.equal(called(h, 'ingest_fail')[0].p.error_code, 'auto_check_failed');
  assert.equal(out.data.state, 'provider_failed');
  assert.equal(h.flags.length, 1);
  assert.equal(h.flags[0].kind, 'auto_check_failed');
  assert.match(h.flags[0].message, /aspect_ratio_mismatch/);
});

test('auto check: an uncertain submit is never retried (the job is not a receipt)', async () => {
  const job = jobFor('identity_variant', { state: 'needs_reconciliation' });
  const h = harness({ jobs: [job], statusOf: () => done, outputs: async () => checked });
  await assert.rejects(collect(h, job), err => err.message === 'invalid_state' && err.status === 409);
  assert.equal(called(h, 'prepare_retry').length, 0);
  assert.equal(h.submitted.length, 0);
});

test('auto check: a file without a problems field goes on to storage (no retry, no flag)', async () => {
  const job = jobFor('identity_variant', { providerId: 'a0000000-0000-4000-8000-000000000005' });
  const h = harness({ jobs: [job], statusOf: () => done, outputs: async () => ({ ...checked, problems: undefined }) });
  // The fake store refuses the next action, which proves the job reached ingest_reserve and was not held back.
  await assert.rejects(collect(h, job), /unknown_action/);
  assert.equal(called(h, 'ingest_reserve').length, 1);
  assert.equal(called(h, 'prepare_retry').length, 0);
  assert.equal(h.flags.length, 0);
});

// --------------------------------------------------------------- integration: the ratio reaches the output check (provider-output)
// The real fetchProviderOutput with a fake HTTPS GET and a real PNG, wired the way app.js wires ctx.outputs.
const servedBody = bytes => (_url, _options, callback) => {
  const req = new EventEmitter();
  req.destroy = () => {};
  req.end = () => { const res = new PassThrough(); res.statusCode = 200; res.headers = { 'content-type': 'image/png' }; callback(res); res.end(bytes); };
  return req;
};
const lookup = async () => [{ address: '93.184.216.34', family: 4 }];
const providerOutputs = bytes => (provider, url, o) => fetchProviderOutput(url, { ...o, hosts: ['.higgsfield.ai'], lookup, request: servedBody(bytes) });
const noisyPng = (w, h) => sharp({ create: { width: w, height: h, channels: 3, noise: { type: 'gaussian', mean: 128, sigma: 60 } } }).png().toBuffer();

test('ratio: the job aspect (W:H) becomes W/H, and null when absent or auto', () => {
  const at = aspect => jobFor('identity_variant', { arguments: { params: { model: NANO, aspect_ratio: aspect, prompt: PROMPT } } });
  assert.equal(expectedRatio(at('16:9')), 16 / 9);
  assert.equal(expectedRatio(at('9:16')), 9 / 16);
  assert.equal(expectedRatio(at('auto')), null);
  assert.equal(expectedRatio(jobFor('identity_variant', { arguments: { params: { model: NANO, prompt: PROMPT } } })), null);
});

test('ratio: a 16:9 job whose provider image is 1:1 fails checks, is never stored, and is not auto-retried', async () => {
  const job = jobFor('identity_variant', { providerId: 'a0000000-0000-4000-8000-00000000000b' });
  const h = harness({ jobs: [job], statusOf: () => done, outputs: providerOutputs(await noisyPng(64, 64)) });
  const out = await collect(h, job);
  assert.equal(called(h, 'prepare_retry').length, 0);
  assert.equal(called(h, 'claim').length, 0, 'image failures are not automatically submitted again');
  assert.equal(out.data.state, 'provider_failed');
  assert.equal(called(h, 'ingest_reserve').length, 0, 'the 1:1 image is never stored');
});

test('ratio: a 16:9 job whose provider image is 16:9 is stored, with no retry', async () => {
  const job = jobFor('identity_variant', { providerId: 'a0000000-0000-4000-8000-00000000000c' });
  const h = harness({ jobs: [job], statusOf: () => done, outputs: providerOutputs(await noisyPng(160, 90)) });
  await assert.rejects(collect(h, job), /unknown_action/); // the fake store stops at ingest_reserve: the image got that far
  assert.equal(called(h, 'ingest_reserve').length, 1);
  assert.equal(called(h, 'prepare_retry').length, 0);
});

// --------------------------------------------------------------- coded messages reach the person (app.js PUBLIC_ERRORS)
test('safeError: the four job and upload codes reach the person as their coded message; other failures stay generic', () => {
  for (const code of ['upload_check_failed', 'route_mismatch', 'auto_check_failed', 'needs_check']) assert.equal(safeError(new Error(code)), code);
  assert.equal(safeError(new Error('some_internal_detail')), 'Operation failed; retry or reconnect.');
});

test('executeProviderJob: if the background queue runner claims the job while bridging inputs, returns the current job state instead of throwing', async () => {
  const job = jobFor('cast_turnaround', { state: 'approved' });
  const h = harness({ jobs: [job] });
  const origExec = h.ctx.repo.execution;
  h.ctx.repo.execution = async (owner, action, p) => {
    if (action === 'claim') {
      // Simulate the background queue runner having already claimed and moved the job to response_received
      h.store.set(job.job_id, { ...job, state: 'response_received', version: 4 });
      throw Object.assign(new Error('APPROVAL_REQUIRED'), { status: 403 });
    }
    return origExec(owner, action, p);
  };
  const res = await executeProviderJob(h.ctx, { project_id: PROJECT, job_id: job.job_id, expected_version: job.version });
  assert.equal(res.data.state, 'response_received');
  assert.equal(h.submitted.length, 0, 'never double-submits to the provider');
});
