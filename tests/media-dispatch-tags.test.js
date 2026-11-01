import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { generationCopy, generationInput, tagLinkFor, tagLinkOf } from '../src/core/execution/links.js';
import { nameOf } from '../src/core/ids.js';
import { bridgeInputs } from '../src/core/execution/provider-io.js';

// Name-tagged copies are stamped at dispatch from the clean original, under the node the input names; nothing is stored as
// a media row. These tests use a fake owner context: the media capability and node link reads, the original's bytes, and
// a record of every storage and flag call.

const PROJECT = 'proj_1', OWNER = 'user_nik', JOB = 'job_' + 'a'.repeat(32), UUID = '0f5a6c1e-1234-4abc-8def-0123456789ab';
const tool = { name: 'media_import_url', inputSchema: { type: 'object', required: ['url'], properties: { url: { type: 'string' }, type: { type: 'string' } } } };
const asset = (over = {}) => ({ media_id: 'media_ref', project_id: PROJECT, object_path: PROJECT + '/media_ref/clean.png', mime_type: 'image/png',
  status: 'ready', variant: 'clean', sha256: 'abc123', needs_tag: true, tagged: null, provider: null, provider_job_id: null, ...over });
const source = () => sharp({ create: { width: 320, height: 240, channels: 3, background: '#b2c3d4' } }).png().toBuffer();

async function harness({ media, links = [], failRemove = false, sessionFails = false } = {}) {
  const original = await source();
  const stored = [], removed = [], flags = [], calls = [], bindings = [];
  const repo = {
    media: async (owner, kind, p) => {
      if (owner !== OWNER) throw Error('wrong owner');
      if (kind === 'media_capability') return media;
      if (kind === 'node_links') return { links: links.filter(l => l.node === p.node) };
      throw Error('unexpected ' + kind);
    },
    download: async () => original,
    store: async (path, bytes, type) => { stored.push([path, type]); },
    preview: async path => 'https://storage.test/' + path,
    remove: async path => { if (failRemove) throw Error('storage unavailable'); removed.push(path); },
  };
  const ctx = { owner: OWNER, repo, storyAtom: { raiseFlag: async (owner, flag) => { flags.push(flag); } } };
  const session = { call: async (name, args) => { calls.push([name, args]); if (sessionFails) throw Error('provider down'); return { structuredContent: { media_id: 'hf-media-' + calls.length } }; } };
  const execute = async (_ctx, action, p) => { assert.equal(action, 'bind_inputs'); bindings.push(...p.bindings); return { inputs_bound: p.bindings.map((b, ordinal) => ({ ordinal, ...b })) }; };
  return { ctx, session, execute, stored, removed, flags, calls, bindings, repo };
}
const job = (inputs, provider = 'higgsfield') => ({ job_id: JOB, project_id: PROJECT, spec: { provider, inputs } });

test('generationInput: a tag-role original needs the node it is named under, linked there under a tag role', async () => {
  const media = asset();
  const h = await harness({ media, links: [{ node: 'character_julie', media_id: 'media_ref', role: 'reference' }] });
  await assert.rejects(generationInput(h.ctx, PROJECT, 'media_ref'), err => err.message === 'input_node_required' && err.status === 400);
  await assert.rejects(generationInput(h.ctx, PROJECT, 'media_ref', { node: 'character_other' }), err => err.message === 'input_node_not_linked');
  assert.equal(await generationInput(h.ctx, PROJECT, 'media_ref', { node: 'character_julie' }), 'media_ref', 'the clean id is frozen; no tagged row is looked for');
  const plain = await harness({ media: asset({ needs_tag: false }) });
  assert.equal(await generationInput(plain.ctx, PROJECT, 'media_ref'), 'media_ref', 'a plain clean item needs no node');
  const pending = await harness({ media: asset({ status: 'pending' }) });
  await assert.rejects(generationInput(pending.ctx, PROJECT, 'media_ref'), err => err.message === 'media_not_ready');
});

test('tagLinkOf: the tag role of a media item under one node; a non-tag role or another node is not a tag', async () => {
  const h = await harness({ media: asset(), links: [{ node: 'workspace_film', media_id: 'media_ref', role: 'style_ref' }, { node: 'workspace_film', media_id: 'media_frame', role: 'frame' }] });
  assert.equal(await tagLinkOf(h.ctx, PROJECT, 'workspace_film', 'media_ref'), 'style_ref');
  assert.equal(await tagLinkOf(h.ctx, PROJECT, 'workspace_film', 'media_frame'), null);
  assert.equal(await tagLinkOf(h.ctx, PROJECT, null, 'media_ref'), null);
});

test('dispatch: a tag-role input is bound to a fresh name-tagged copy, imported, and removed; the provider copy is never reused', async () => {
  const h = await harness({ media: asset({ provider: 'higgsfield', provider_job_id: UUID }), links: [{ node: 'character_julie', media_id: 'media_ref', role: 'reference' }] });
  const bound = await bridgeInputs(h.ctx, h.session, [tool], job([{ role: 'image_references', media_id: 'media_ref', node: 'character_julie' }]), h.execute);
  const path = PROJECT + '/media_ref/gen-' + JOB + '-0.png';
  assert.deepEqual(h.stored, [[path, 'image/png']], 'the copy is stored as a short-lived object for this job');
  assert.deepEqual(h.calls.map(([name, args]) => [name, args.url, args.type]), [['media_import_url', 'https://storage.test/' + path, 'image']]);
  assert.deepEqual(h.removed, [path], 'removed once the provider has taken it');
  assert.deepEqual(h.flags, []);
  assert.deepEqual(bound.map(b => [b.media_id, b.value, b.source]), [['media_ref', 'hf-media-1', 'imported']]);
});

test('dispatch: a failed delete of the temporary copy is flagged and never fails the job', async () => {
  const h = await harness({ media: asset(), links: [{ node: 'character_julie', media_id: 'media_ref', role: 'icon' }], failRemove: true });
  const bound = await bridgeInputs(h.ctx, h.session, [tool], job([{ role: 'image_references', media_id: 'media_ref', node: 'character_julie' }]), h.execute);
  assert.equal(bound[0].value, 'hf-media-1');
  assert.equal(h.flags.length, 1);
  assert.equal(h.flags[0].kind, 'tagging_failed');
  assert.equal(h.flags[0].node, 'character_julie');
});

test('dispatch: a failed import removes the temporary copy and fails the job before the claim', async () => {
  const h = await harness({ media: asset(), links: [{ node: 'character_julie', media_id: 'media_ref', role: 'reference' }], sessionFails: true });
  await assert.rejects(bridgeInputs(h.ctx, h.session, [tool], job([{ role: 'image_references', media_id: 'media_ref', node: 'character_julie' }]), h.execute), /provider down/);
  assert.equal(h.removed.length, 1);
  assert.equal(h.bindings.length, 0, 'nothing is bound');
});

test('dispatch: a tag-role original without its node, or not linked there, is refused before any import', async () => {
  const none = await harness({ media: asset(), links: [{ node: 'character_julie', media_id: 'media_ref', role: 'reference' }] });
  await assert.rejects(bridgeInputs(none.ctx, none.session, [tool], job([{ role: 'image_references', media_id: 'media_ref' }]), none.execute), /input_node_required/);
  const other = await harness({ media: asset(), links: [] });
  await assert.rejects(bridgeInputs(other.ctx, other.session, [tool], job([{ role: 'image_references', media_id: 'media_ref', node: 'character_julie' }]), other.execute), /input_node_not_linked/);
  assert.equal(none.calls.length + other.calls.length, 0);
});

test('dispatch: a plain input with a provider job id is still bound to that job, with no import', async () => {
  const h = await harness({ media: asset({ needs_tag: false, provider: 'higgsfield', provider_job_id: UUID }) });
  const bound = await bridgeInputs(h.ctx, h.session, [tool], job([{ role: 'image_references', media_id: 'media_ref' }]), h.execute);
  assert.deepEqual(bound.map(b => [b.value, b.source]), [[UUID, 'provider_job']]);
  assert.equal(h.calls.length, 0);
});

test('piece label: a turnaround piece link carries its NAME · piece label; the dispatch stamp uses it, a strip with none takes the node name', async () => {
  const h = await harness({ media: asset(), links: [
    { node: 'character_julie', media_id: 'media_ref', role: 'reference', association_meta: { crop: 'front', label: 'Julie · FRONT' } },
    { node: 'character_julie', media_id: 'media_strip', role: 'reference', association_meta: { crop: 'strip' } }] });
  assert.deepEqual(await tagLinkFor(h.ctx, PROJECT, 'character_julie', 'media_ref'), { role: 'reference', label: 'Julie · FRONT', node: 'character_julie' });
  assert.deepEqual(await tagLinkFor(h.ctx, PROJECT, 'character_julie', 'media_strip'), { role: 'reference', label: null, node: 'character_julie' });
  assert.equal(await tagLinkFor(h.ctx, PROJECT, 'character_julie', 'media_other'), null);
  const piece = await generationCopy(h.ctx, PROJECT, 'media_ref', { role: 'reference', node: 'character_julie', label: 'Julie · FRONT' });
  assert.equal(piece.label, 'Julie · FRONT', 'the stamp is the piece label');
  const strip = await generationCopy(h.ctx, PROJECT, 'media_ref', { role: 'reference', node: 'character_julie', label: undefined });
  assert.equal(strip.label, nameOf('character_julie'), 'no piece label: the node name');
  assert.equal(h.stored.length, 0, 'the stamp is in memory: nothing is stored');
});
