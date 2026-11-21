import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { users, PROJECT } from './helpers.js';
import { dispatchedOn, executeProviderJob, imageDispatch, jobView } from '../src/core/execution/jobs.js';
import { NATIVE_IMAGE_TOOL } from '../src/core/execution/native.js';
import { toolContractHash } from '../src/core/execution/provider-session.js';
import { REPLICATE_NANO_MODEL, REPLICATE_ZIMAGE_MODEL } from '../src/core/execution/replicate-images.js';
import { HIGGSFIELD_IMAGE, NANO, ZIMAGE, higgsfieldGap, providerModelId } from '../src/core/execution/routes.js';
import { exploreImage } from '../src/core/compose/explore-generate.js';
import { pictureRoute } from '../src/core/compose/higgsfield-picture.js';
import { errorDetail } from '../src/core/app.js';

// Owner ruling 2026-11-11: with Higgsfield as the provider, Nano Banana and Z-Image pictures run on the person's Higgsfield, not on
// Replicate; the Morpheus Wallet keeps Replicate; a shape Higgsfield lacks stays hosted with a warning. All mocked: nothing is spent.
const PNG = await sharp({ create: { width: 64, height: 64, channels: 3, background: '#456' } }).png().toBuffer();
const HF_JOB = '11111111-2222-4333-8444-555555555555';
const OUT = 'https://cdn.higgsfield.ai/out.png';
const open = { type: 'object', additionalProperties: true };

function fakeHiggsfield({ failWith = null } = {}) {
  const calls = [];
  const tools = ['generate_image', 'media_import_url', 'jobs_wait'].map(name => ({ name, description: '', inputSchema: open }));
  const session = { tools: async () => tools, call: async (name, args) => {
    calls.push({ name, args });
    if (name === 'media_import_url') return { structuredContent: { media_id: 'hfmedia' + calls.length } };
    if (name === 'generate_image') return { structuredContent: { job_id: HF_JOB } };
    if (name === 'jobs_wait') return { structuredContent: { jobs: [failWith ? { job_id: HF_JOB, status: 'failed', error: failWith } : { job_id: HF_JOB, status: 'completed', results: [{ url: OUT }] }] } };
    throw Error('unexpected ' + name);
  } };
  return { calls, tools, session, providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (_p, _o, op) => op(session) } };
}
function fakeReplicate() {
  const calls = [];
  return { calls,
    generate: async (model, input) => { calls.push({ op: 'generate', model, input }); return { url: 'https://replicate.delivery/x/out.png', prediction_id: 'pred0abc123xyz', model }; },
    upload: async url => { calls.push({ op: 'upload', url }); return 'ZmlsZQ1.png'; },
    submit: async params => { calls.push({ op: 'submit', params }); return { structuredContent: { job_id: 'pred0abc123xyz', provider: 'replicate', status: 'starting' } }; } };
}
const MEDIA = 'media_' + 'e'.repeat(32), REF = 'media_' + 'f'.repeat(32);
function exploreCtx({ hf, replicate, account = null }) {
  return { owner: users[0], replicate, providers: hf?.providers ?? { list: async () => ({ connections: [] }) },
    repo: { accountProvider: async () => account, store: async () => {}, download: async () => PNG,
      preview: async (path, ttl) => 'https://storage.test/' + path + (ttl ? '?ttl=' + ttl : ''),
      media: async (_o, action, p) => {
        if (action === 'reserve_media_upload') return { media_id: MEDIA };
        if (action === 'media_capability') return { media_id: p.media_id, status: 'ready', variant: 'clean', mime_type: 'image/png', object_path: PROJECT + '/' + p.media_id + '/x.png' };
        throw Error('unexpected media ' + action);
      } },
    storyAtom: { graphFields: async () => ({}), requiredMedia: async () => [] },
    outputs: async () => ({ bytes: PNG, mime: 'image/png', problems: [] }) };
}
let n = 0;
const key = () => 'hf-dispatch-' + (++n) + '-' + Date.now();

test('Higgsfield offers both models: the registry names its ids and the shapes it takes', () => {
  assert.equal(providerModelId(NANO, 'higgsfield'), 'nano_banana_2_1');
  assert.equal(providerModelId(ZIMAGE, 'higgsfield'), HIGGSFIELD_IMAGE[ZIMAGE].id);
  assert.equal(higgsfieldGap(NANO, { aspect_ratio: '21:9', inputs: 6 }), null);
  assert.equal(higgsfieldGap(ZIMAGE, { aspect_ratio: '16:9' }), null);
  assert.match(higgsfieldGap(ZIMAGE, { aspect_ratio: '2:3' }), /no 2:3 shape/);
  assert.match(higgsfieldGap(ZIMAGE, { inputs: 1 }), /takes no input pictures/);
});

test('explore_image, provider higgsfield: Z-Image runs on the person\'s Higgsfield with its own model id; nothing reaches Replicate', async () => {
  const hf = fakeHiggsfield(), replicate = fakeReplicate();
  const out = await exploreImage(exploreCtx({ hf, replicate }), { project_id: PROJECT, prompt: 'A harbour at dusk.', size: '16:9', reference_media_ids: [], provider: 'higgsfield', idempotency_key: key() });
  const gen = hf.calls.find(c => c.name === 'generate_image');
  assert.equal(gen.args.params.model, HIGGSFIELD_IMAGE[ZIMAGE].id);
  assert.equal(gen.args.params.aspect_ratio, '16:9');
  assert.match(gen.args.params.prompt, /harbour at dusk/);
  assert.equal(gen.args.params.medias, undefined);
  assert.deepEqual(hf.calls.map(c => c.name), ['generate_image', 'jobs_wait']);
  assert.deepEqual(replicate.calls, [], 'nothing to Replicate');
  const d = out.data;
  assert.deepEqual(d.dispatched_on, { engine: 'higgsfield', model: HIGGSFIELD_IMAGE[ZIMAGE].id, account: 'person' });
  assert.deepEqual([d.price.charged_to_person, d.paid, d.usage.native, d.usage.higgsfield_job_id, d.warnings], [true, true, false, HF_JOB, []]);
});

test('explore_image, Higgsfield selected in the account: Nano Banana with a reference runs there, the reference imported by a short signed URL', async () => {
  const hf = fakeHiggsfield(), replicate = fakeReplicate();
  const out = await exploreImage(exploreCtx({ hf, replicate, account: 'higgsfield' }), { project_id: PROJECT, prompt: 'The same harbour at dawn.', size: '3:2', reference_media_ids: [REF], idempotency_key: key() });
  assert.deepEqual(hf.calls.map(c => c.name), ['media_import_url', 'generate_image', 'jobs_wait']);
  assert.match(hf.calls[0].args.url, new RegExp(REF + '/x\\.png\\?ttl=300$'));
  const params = hf.calls[1].args.params;
  assert.deepEqual([params.model, params.aspect_ratio, params.medias], ['nano_banana_2_1', '3:2', [{ role: 'image_references', value: 'hfmedia1' }]]);
  assert.deepEqual(replicate.calls, []);
  assert.deepEqual(out.data.dispatched_on, { engine: 'higgsfield', model: 'nano_banana_2_1', account: 'person' });
});

test('explore_image, morpheus_wallet: Z-Image and Nano Banana go to Replicate, never to Higgsfield, even with Higgsfield selected in the account', async () => {
  const hf = fakeHiggsfield(), replicate = fakeReplicate();
  const ctx = exploreCtx({ hf, replicate, account: 'higgsfield' });
  const z = await exploreImage(ctx, { project_id: PROJECT, prompt: 'A quiet kitchen.', size: '1:1', reference_media_ids: [], provider: 'morpheus_wallet', idempotency_key: key() });
  const nb = await exploreImage(ctx, { project_id: PROJECT, prompt: 'The kitchen at night.', size: '1:1', reference_media_ids: [REF], provider: 'morpheus_wallet', idempotency_key: key() });
  assert.deepEqual(replicate.calls.map(c => c.model), [REPLICATE_ZIMAGE_MODEL, REPLICATE_NANO_MODEL]);
  assert.deepEqual(hf.calls, [], 'nothing to Higgsfield');
  assert.deepEqual([z.data.dispatched_on.engine, z.data.dispatched_on.account, z.data.price.credits, nb.data.dispatched_on.engine], ['replicate', 'morpheus_wallet', 0, 'replicate']);
});

test('explore_image, provider higgsfield, a shape its Z-Image lacks (2:3): kept hosted on Replicate, with a plain warning', async () => {
  const hf = fakeHiggsfield(), replicate = fakeReplicate();
  const out = await exploreImage(exploreCtx({ hf, replicate }), { project_id: PROJECT, prompt: 'A tall lighthouse.', size: '2:3', reference_media_ids: [], provider: 'higgsfield', idempotency_key: key() });
  assert.deepEqual(hf.calls, []);
  assert.deepEqual(replicate.calls.map(c => c.model), [REPLICATE_ZIMAGE_MODEL]);
  assert.equal(out.data.dispatched_on.engine, 'replicate');
  assert.equal(out.data.warnings[0].code, 'higgsfield_unsupported_kept_hosted');
  assert.match(out.data.warnings[0].message, /no 2:3 shape.*hosted route/);
});

test('explore_image on Higgsfield: Higgsfield\'s own reason for a failed picture reaches the error the caller is shown; a missing connection is refused, never swapped', async () => {
  const hf = fakeHiggsfield({ failWith: 'nsfw: the prompt was flagged' }), replicate = fakeReplicate();
  const error = await exploreImage(exploreCtx({ hf, replicate }), { project_id: PROJECT, prompt: 'A storm.', size: '1:1', reference_media_ids: [], provider: 'higgsfield', idempotency_key: key() }).catch(e => e);
  assert.equal(error.message, 'higgsfield_generation_failed');
  const shown = errorDetail(error);
  assert.match(shown.message, /nsfw: the prompt was flagged/);
  assert.equal(shown.details.job_id, HF_JOB);
  assert.deepEqual(replicate.calls, [], 'a failure is not retried on Replicate');
  const ctx = exploreCtx({ replicate });
  await assert.rejects(pictureRoute(ctx, { provider: 'higgsfield', model: ZIMAGE, aspect_ratio: '1:1' }), /provider_not_connected/);
  assert.deepEqual(await pictureRoute(ctx, { model: ZIMAGE, aspect_ratio: '1:1' }), { engine: 'replicate', warnings: [] });
});

// ------------------------------------------------------------------ provider jobs (every Nano Banana route: sheets, frames, edits)
test('imageDispatch: Replicate only for the Wallet or a shape Higgsfield lacks; a connected Higgsfield job keeps its own dispatch', () => {
  const ctx = { replicate: {} };
  const nano = { model: NANO, aspect_ratio: '16:9', medias: [{ role: 'image_references', value: 'm' }] };
  assert.deepEqual(imageDispatch(ctx, { source: 'native', provider: 'higgsfield' }, 'generate_image', nano), { dispatch: 'replicate', warning: null });
  assert.deepEqual(imageDispatch(ctx, { source: 'connected', provider: 'higgsfield' }, 'generate_image', nano), { dispatch: null, warning: null });
  assert.deepEqual(imageDispatch(ctx, { source: 'connected', provider: 'higgsfield' }, 'generate_image', { ...nano, model: 'gpt_image_2_5' }), { dispatch: null, warning: null }, 'the fallback model stays on Higgsfield');
  const odd = imageDispatch(ctx, { source: 'connected', provider: 'higgsfield' }, 'generate_image', { ...nano, aspect_ratio: '7:3' });
  assert.equal(odd.dispatch, 'replicate');
  assert.equal(odd.warning.code, 'higgsfield_unsupported_kept_hosted');
  assert.deepEqual(imageDispatch({ replicate: null }, { source: 'connected', provider: 'higgsfield' }, 'generate_image', { ...nano, aspect_ratio: '7:3' }).dispatch, null, 'no hosted key: Higgsfield answers for itself');
  assert.deepEqual(dispatchedOn({ provider: 'higgsfield', dispatch: 'replicate', arguments: { params: { model: NANO } } }), { engine: 'replicate', model: REPLICATE_NANO_MODEL, account: 'morpheus_wallet' });
  assert.deepEqual(dispatchedOn({ provider: 'higgsfield', arguments: { params: { model: NANO } } }), { engine: 'higgsfield', model: NANO, account: 'person' });
});

function jobCtx({ spec, hf, replicate, tool }) {
  const job = { job_id: 'job_' + 'a'.repeat(32), project_id: PROJECT, state: 'approved', version: 2, spec, outputs: [], inputs_bound: [] };
  const actions = [];
  return { job, actions, ctx: { owner: users[0], config: { executionEnabled: true }, replicate,
    providers: { session: async (_p, _o, op) => op({ tools: async () => [tool, ...hf.tools.filter(t => t.name !== 'generate_image')], call: hf.session.call }) },
    repo: { preview: async (path, ttl) => 'https://storage.test/' + path + '?ttl=' + ttl,
      media: async (_o, _a, p) => ({ media_id: p.media_id, status: 'ready', variant: 'clean', mime_type: 'image/png', object_path: PROJECT + '/' + p.media_id + '/x.png' }),
      execution: async (_o, action, p) => {
        actions.push(action);
        if (action === 'read') return job;
        if (action === 'bind_inputs') { job.inputs_bound = p.bindings.map((b, ordinal) => ({ ordinal, ...b })); return job; }
        if (action === 'claim') return { ...job, state: 'dispatching', lease_id: 'lease1' };
        if (action === 'response') { Object.assign(job, { state: 'response_received', response: p.response, version: 3 }); return job; }
        throw Error('unexpected ' + action);
      } } } };
}
const frameSpec = (extra = {}) => ({ kind: 'morpheus.provider_request/v2', provider: 'higgsfield', route: 'board_frame', tool: 'generate_image',
  arguments: { params: { model: NANO, prompt: 'Frame 1: the keeper climbs.', aspect_ratio: '16:9', thinking_level: 'high', resolution: '1k', medias: [{ role: 'image_references', value: REF }] } },
  prompt_field: 'params.prompt', inputs: [{ role: 'image_references', media_id: REF }], medias_field: 'params.medias', ...extra });

test('a Nano Banana job on a connected Higgsfield is sent to the Higgsfield adapter with its model and inputs, and nothing to Replicate', async () => {
  const hf = fakeHiggsfield(), replicate = fakeReplicate();
  const tool = { name: 'generate_image', description: '', inputSchema: open };
  const { ctx, job } = jobCtx({ spec: frameSpec({ schema_hash: toolContractHash(tool) }), hf, replicate, tool });
  const out = await executeProviderJob(ctx, { project_id: PROJECT, job_id: job.job_id, expected_version: 2 });
  assert.deepEqual(hf.calls.map(c => c.name), ['media_import_url', 'generate_image']);
  assert.match(hf.calls[0].args.url, new RegExp(REF + '/x\\.png\\?ttl=300$'));
  const sent = hf.calls[1].args.params;
  assert.deepEqual([sent.model, sent.aspect_ratio, sent.thinking_level, sent.resolution, sent.medias], [NANO, '16:9', 'high', '1k', [{ role: 'image_references', value: 'hfmedia1' }]]);
  assert.match(sent.prompt, /keeper climbs/);
  assert.deepEqual(replicate.calls, [], 'nothing to Replicate');
  assert.equal(out.data.state, 'response_received');
  assert.deepEqual(out.data.dispatched_on, { engine: 'higgsfield', model: NANO, account: 'person' });
  assert.deepEqual(jobView(job).dispatched_on.engine, 'higgsfield');
});

test('a Morpheus Wallet Nano Banana job is sent to Replicate (grounded), and nothing to Higgsfield', async () => {
  const hf = fakeHiggsfield(), replicate = fakeReplicate();
  const spec = frameSpec({ dispatch: 'replicate', schema_hash: toolContractHash(NATIVE_IMAGE_TOOL),
    native: { engine: 'replicate', credential: 'server', owner: users[0], route: 'board_frame', model: NANO, estimate: { credits: 1.5, unit: 'credits', source: 'route_table' } } });
  const { ctx, job } = jobCtx({ spec, hf, replicate, tool: NATIVE_IMAGE_TOOL });
  ctx.providers = { session: async () => { throw Error('no Higgsfield session expected'); } };
  const out = await executeProviderJob(ctx, { project_id: PROJECT, job_id: job.job_id, expected_version: 2 });
  assert.deepEqual(replicate.calls.map(c => c.op), ['upload', 'submit']);
  const params = replicate.calls[1].params;
  assert.deepEqual([params.model, params.search, params.medias], [NANO, true, [{ role: 'image_references', value: 'ZmlsZQ1.png' }]]);
  assert.deepEqual(hf.calls, [], 'nothing to Higgsfield');
  assert.deepEqual(out.data.dispatched_on, { engine: 'replicate', model: REPLICATE_NANO_MODEL, account: 'morpheus_wallet' });
});
