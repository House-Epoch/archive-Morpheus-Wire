import test from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { NEEDS_CHECK_MS, WORKSPACE_RATIOS, collectProviderJob, prepareProviderJob, routeArguments } from '../src/core/execution/jobs.js';
import { ROUTES, SEEDREAM, NANO, GPT, providerArguments } from '../src/core/execution/routes.js';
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
function harness({ jobs = [], statusOf = () => ({ status: 'running' }), outputs, retryState = 'approved', now = T0 } = {}) {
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
      const retry = { ...jobFor(p.spec.route, { at: h.now, arguments: p.spec.arguments }), job_id: 'job_' + randomUUID().replaceAll('-', ''),
        state: retryState, retry_of: p.retry_of, spec: p.spec, version: 1, response: null };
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
    repo: { execution: h.execution },
    providers: { session: async (provider, owner, fn) => fn(session) },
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

// --------------------------------------------------------------- gap 1: the route decides model and aspect ratio
test('route arguments: omitted values take the route table, a different model or ratio is refused as route_mismatch', () => {
  const cast = ROUTES.cast_turnaround;
  const applied = routeArguments('cast_turnaround', cast, { params: { prompt: PROMPT } }, 'params.prompt');
  assert.deepEqual(applied.params, { prompt: PROMPT, model: SEEDREAM, aspect_ratio: '16:9' });

  assert.throws(() => routeArguments('cast_turnaround', cast, { params: { model: GPT } }, 'params.prompt'), err => {
    assert.equal(err.message, 'route_mismatch'); assert.equal(err.status, 400);
    assert.deepEqual(err.details, { route: 'cast_turnaround', fields: ['model'] }); return true;
  });

  assert.throws(() => routeArguments('cast_turnaround', cast, { params: { model: NANO, aspect_ratio: '9:16' } }, 'params.prompt'),
    err => err.message === 'route_mismatch' && err.details.fields.join() === 'model,aspect_ratio');
  assert.throws(() => routeArguments('cast_turnaround', cast, { params: { aspect_ratio: '9:16' } }, 'params.prompt'),
    err => err.message === 'route_mismatch' && err.details.fields.join() === 'aspect_ratio');
  // The route's own values pass unchanged.
  assert.equal(routeArguments('cast_turnaround', cast, { params: { model: SEEDREAM, aspect_ratio: '16:9' } }, 'params.prompt').params.aspect_ratio, '16:9');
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

test('route arguments: only params-based prompts are checked; other shapes pass through', () => {
  const args = { prompt: 'x', model: 'anything' };
  assert.equal(routeArguments('cast_turnaround', ROUTES.cast_turnaround, args, 'prompt'), args);
});

test('prepare: the frozen spec carries the route model and ratio, and a mismatch never reaches the store', async () => {
  const h = harness();
  const tool = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
    prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' } } } } } };
  h.ctx.providers = { session: async (provider, owner, fn) => fn({ tools: async () => [tool] }) };
  h.ctx.repo.execution = async (owner, action, p) => {
    h.calls.push({ action, p });
    if (action !== 'prepare') throw new Error('unexpected ' + action);
    return { job_id: 'job_prepared', project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
  };
  const prep = { project_id: PROJECT, idempotency_key: 'prepare-key-0001', provider: 'higgsfield', route: 'identity_variant', tool: 'generate_image',
    prompt_field: 'params.prompt', prompt: PROMPT, arguments: { params: {} } };
  await prepareProviderJob(h.ctx, prep);
  const spec = called(h, 'prepare')[0].p.spec;
  assert.deepEqual(spec.arguments.params, { prompt: PROMPT, model: NANO, aspect_ratio: '16:9' });

  h.calls.length = 0;
  await assert.rejects(prepareProviderJob(h.ctx, { ...prep, arguments: { params: { model: GPT } } }), err => err.message === 'route_mismatch' && err.details.fields.join() === 'model');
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
test('auto check: an output with problems is never stored and the same frozen spec is re-submitted once', async () => {
  const job = jobFor('identity_variant', { providerId: 'a0000000-0000-4000-8000-000000000002' });
  const h = harness({ jobs: [job], statusOf: () => done, outputs: async () => checked });
  const out = await collect(h, job);
  const retry = called(h, 'prepare_retry')[0].p;
  assert.equal(retry.reason, 'auto_check');
  assert.equal(retry.retry_of, job.job_id);
  assert.deepEqual(retry.spec.arguments, job.spec.arguments, 'same frozen arguments');
  assert.equal(retry.spec.schema_hash, job.spec.schema_hash);
  assert.equal(out.data.retry_of, job.job_id);
  assert.equal(called(h, 'claim').length, 1);
  assert.equal(called(h, 'claim')[0].p.job_id !== job.job_id, true, 'the submission is the retry job');
  assert.equal(h.flags.length, 0, 'no flag while the retry runs');
  assert.equal(h.store.get(job.job_id).state, 'response_received', 'the original is not failed here');
});

test('auto check: a retry whose output fails its checks too is flagged auto_check_failed and stops', async () => {
  const job = jobFor('identity_variant', { retry_of: 'job_earlier', providerId: 'a0000000-0000-4000-8000-000000000003' });
  const h = harness({ jobs: [job], statusOf: () => done, outputs: async () => checked });
  const out = await collect(h, job);
  assert.equal(called(h, 'prepare_retry').length, 0, 'a retry never retries again');
  assert.equal(called(h, 'ingest_fail')[0].p.error_code, 'auto_check_failed');
  assert.equal(out.data.state, 'provider_failed');
  assert.equal(h.flags.length, 1);
  assert.equal(h.flags[0].kind, 'auto_check_failed');
  assert.match(h.flags[0].message, /aspect_ratio_mismatch/);
});

test('auto check: when the retry cannot start the job is flagged and stops', async () => {
  const job = jobFor('identity_variant', { providerId: 'a0000000-0000-4000-8000-000000000004' });
  const h = harness({ jobs: [job], statusOf: () => done, outputs: async () => checked, retryState: 'prepared' });
  const out = await collect(h, job);
  assert.equal(called(h, 'claim').length, 0, 'nothing is submitted without approval');
  assert.equal(out.data.state, 'provider_failed');
  assert.equal(h.flags[0].kind, 'auto_check_failed');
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

// --------------------------------------------------------------- gap 3: a definite provider failure uses the fallback once
test('fallback: a definite provider failure re-submits once on the route fallback, with the same inputs', async () => {
  const job = jobFor('identity_variant', { providerId: 'a0000000-0000-4000-8000-000000000006' });
  const h = harness({ jobs: [job], statusOf: () => failedAtProvider });
  const out = await collect(h, job);
  const retry = called(h, 'prepare_retry')[0].p;
  assert.equal(retry.reason, 'fallback');
  const expected = providerArguments('identity_variant', {}, { fallback: true }).arguments.params;
  assert.equal(retry.spec.arguments.params.model, GPT);
  assert.equal(retry.spec.arguments.params.model, expected.model);
  assert.equal(retry.spec.arguments.params.variant, 'flare');
  assert.equal(retry.spec.arguments.params.prompt, PROMPT, 'same prompt');
  assert.equal(out.data.retry_of, job.job_id);
  assert.equal(h.flags.length, 0);
});

test('fallback: the fallback job that fails too is flagged provider_failure and not re-submitted again', async () => {
  const first = jobFor('identity_variant', { providerId: 'a0000000-0000-4000-8000-000000000007' });
  const h = harness({ jobs: [first], statusOf: () => failedAtProvider });
  await collect(h, first);
  const fallback = [...h.store.values()].find(j => j.retry_of === first.job_id);
  assert.ok(fallback, 'the fallback job exists');
  h.calls.length = 0;
  const out = await collect(h, fallback);
  assert.equal(called(h, 'prepare_retry').length, 0, 'no second fallback');
  assert.equal(out.data.state, 'provider_failed');
  assert.equal(called(h, 'ingest_fail')[0].p.error_code, 'provider_job_failed');
  assert.equal(h.flags.length, 1);
  assert.equal(h.flags[0].kind, 'provider_failure');
});

test('fallback: a provider-reported error with no receipt id takes the same fallback path', async () => {
  const job = jobFor('identity_variant', { response: { isError: true, content: [{ type: 'text', text: 'quota exceeded' }] } });
  const h = harness({ jobs: [job], statusOf: () => done });
  await collect(h, job);
  assert.equal(called(h, 'prepare_retry')[0].p.reason, 'fallback');
  assert.equal(called(h, 'prepare_retry')[0].p.spec.arguments.params.model, GPT);
});

test('fallback: a route without a fallback fails and is flagged at once', async () => {
  const job = jobFor('cast_turnaround', { providerId: 'a0000000-0000-4000-8000-000000000009' });
  const h = harness({ jobs: [job], statusOf: () => failedAtProvider });
  const out = await collect(h, job);
  assert.equal(called(h, 'prepare_retry').length, 0);
  assert.equal(out.data.state, 'provider_failed');
  assert.equal(called(h, 'ingest_fail')[0].p.error_code, 'provider_job_failed');
  assert.equal(h.flags[0].kind, 'provider_failure');
});

test('fallback: when the fallback cannot start, the original fails and is flagged', async () => {
  const job = jobFor('identity_variant', { providerId: 'a0000000-0000-4000-8000-00000000000a' });
  const h = harness({ jobs: [job], statusOf: () => failedAtProvider, retryState: 'prepared' });
  const out = await collect(h, job);
  assert.equal(called(h, 'claim').length, 0, 'nothing submitted without approval');
  assert.equal(out.data.state, 'provider_failed');
  assert.equal(h.flags[0].kind, 'provider_failure');
});
