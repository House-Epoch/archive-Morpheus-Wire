import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { CAST_TEMPLATE } from '../src/core/compose/cast-template.js';
import { errorDetail } from '../src/core/app.js';
import { composeBoardSheets } from '../src/core/compose/service.js';
import { generationInput, tagLinkFor, currentSlots } from '../src/core/execution/links.js';
import { approveStoryboard } from '../src/core/execution/review.js';
import { prepareProviderJob } from '../src/core/execution/jobs.js';

// Links re-homed by Story Atom, and inputs named under another node than the one the link was written under (W11, W14).
// A style reference linked at the workspace lives on the workspace's media_style node in Story Atom, and cast / storyboard
// inputs name that node. The real database and the real link doors run here; Story Atom is the fake and only its answer varies.

const WS = 'workspace_trailer';
const STYLE_NODE = 'media_style_the_story_look';
const TEMPLATE = 'media_' + 't'.repeat(32);
const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };
const castFields = { name: 'EVAN MERCER', appearance: 'mid-40s, short dark hair', age: '45', wardrobe: 'grey suit', style_line: 'Graphic noir, muted teal.' };
const solid = (width, height, color) => sharp({ create: { width, height, channels: 3, background: color } }).png().toBuffer();
const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta['mw/payload']; };

async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  let n = 0;
  const put = async (bytes, mime_type = 'image/png') => {
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename: 'image.png', mime_type, size: bytes.length, idempotency_key: 'put-' + (++n) + '-' + Date.now() });
    await s.repo.store(m.object_path, bytes, mime_type);
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'fin-' + n + '-' + Date.now() });
    return m.media_id;
  };
  const logs = [];
  const link = (media_id, node, role, extra = {}) => media(s.db, 'node_link', { project_id: PROJECT, node, media_id, role, idempotency_key: 'link-' + node + '-' + media_id + '-' + role, ...extra });
  // The context a prepare runs in: the real media store, with only the execution store, the provider and the template faked.
  const prepared = [];
  const ctx = { owner: users[0], config: {}, log: e => logs.push(e),
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) },
    repo: { ...s.repo,
      execution: async (owner, action, p) => { assert.equal(action, 'prepare'); prepared.push(p); return { job_id: 'job_cast', project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] }; },
      media: async (owner, action, p) => {
        if (action === 'reserve_media_upload' && p.filename?.includes('template')) return { media_id: TEMPLATE, status: 'ready', object_path: 'service/' + TEMPLATE };
        if (action === 'media_capability' && p.media_id === TEMPLATE) return { status: 'ready', media_id: TEMPLATE, sha256: CAST_TEMPLATE.sha256 };
        return s.repo.media(owner, action, p);
      } },
    storyAtom: { graphFields: async () => ({}) } };
  const prep = (extra = {}) => ({ project_id: PROJECT, workspace_id: WS, idempotency_key: 'cast-prepare-' + prepared.length + '-0001', provider: 'higgsfield', tool: 'generate_image',
    route: 'cast_turnaround', prompt_field: 'params.prompt', arguments: { params: {} }, graph: castFields, ...extra });
  return { sa, s, put, link, ctx, logs, prepared, prep, call: (name, args) => s.call(name, args, { client: 'chatgpt' }) };
}
const styleInput = (media_id, node = STYLE_NODE) => ({ role: 'image_references', media_id, step: 'style', node });

test('W11: a style reference linked at the workspace is recorded under the media_style node Story Atom resolved; cast_turnaround then prepares', async t => {
  const { sa, s, put, ctx, call, prepared, prep } = await wired(t);
  sa.state.linkAnswer = () => ({ node: STYLE_NODE });
  const style = await put(await solid(512, 512, '#445566'));
  ok(await call('link_node_media', { project_id: PROJECT, workspace_id: WS, node: WS, media_id: style, role: 'style_ref', slot: 'style_reference', idempotency_key: 'link-style-resolved-1' }));
  const under = async node => (await media(s.db, 'node_links', { project_id: PROJECT, node })).links.filter(l => l.media_id === style && l.role === 'style_ref');
  assert.equal((await under(WS)).length, 1, 'the person\'s own link stays on the workspace');
  assert.equal((await under(STYLE_NODE)).length, 1, 'the same link is recorded under the node Story Atom resolved');
  assert.equal((await tagLinkFor(ctx, PROJECT, STYLE_NODE, style)).role, 'style_ref');
  await prepareProviderJob(ctx, prep({ inputs: [styleInput(style)] }));
  assert.equal(prepared.at(-1).spec.inputs.length, 2);
  assert.equal(prepared.at(-1).spec.inputs[1].media_id, style);
  assert.equal(prepared.at(-1).spec.inputs[1].node, STYLE_NODE);
});

test('W11: a style reference stored only under the workspace (before the resolved node was recorded) still resolves for the media_style node', async t => {
  const { put, link, ctx, prepared, prep, logs } = await wired(t);
  const style = await put(await solid(512, 512, '#778899'));
  await link(style, WS, 'style_ref', { workspace_id: WS, slot: 'style_reference' });
  // The workspace the job runs in is the caller's own equivalent node.
  await prepareProviderJob(ctx, prep({ inputs: [styleInput(style)] }));
  assert.equal(prepared.length, 1);
  // Another workspace's style reference is never taken.
  await assert.rejects(prepareProviderJob(ctx, prep({ workspace_id: 'workspace_other', inputs: [styleInput(style)] })),
    err => err.message === 'input_node_not_linked' && err.details.node === STYLE_NODE && err.details.role === 'image_references' && err.details.input === style);
  assert.ok(logs.some(l => l.event === 'input_node_not_linked' && l.node === STYLE_NODE && l.role === 'image_references' && l.input === style), 'the refusal is logged with node, role and input');
});

test('input_node_not_linked names the node, the input role and the media in the returned error', async t => {
  const { put, ctx } = await wired(t);
  const style = await put(await solid(256, 256, '#123456'));
  // Linked somewhere, so the item needs a tag; named under a node that holds nothing.
  const { s } = { s: ctx.repo };
  await s.media(users[0], 'node_link', { project_id: PROJECT, node: 'character_julie', media_id: style, role: 'reference', idempotency_key: 'link-julie-ref-1' });
  const error = await generationInput(ctx, PROJECT, style, { node: 'character_elsewhere', role: 'image_references' }).catch(e => e);
  assert.equal(error.message, 'input_node_not_linked');
  assert.deepEqual(errorDetail(error).details, { node: 'character_elsewhere', role: 'image_references', input: style,
    fix: `link_node_media {node: "character_elsewhere", media_id: "${style}", role: "reference" (or icon/state/sheet/style_ref)}, then prepare again` });
  assert.equal(errorDetail(error).code, 'input_node_not_linked');
});

test('W14: a storyboard board resolves every input after the refs are ingested, including a place state\'s base eye-level icon', async t => {
  const { s, put, link, ctx, logs } = await wired(t);
  const crop = (w, h, c) => solid(w, h, c).then(put);
  const julie = { front: await crop(648, 1152, '#0a0'), icon: await crop(752, 752, '#0f0') };
  const baseTop = await crop(2048, 1152, '#ccc'), baseIcon = await crop(1024, 1024, '#999'), nightTop = await crop(2048, 1152, '#334');
  // The refs as ingest links them: the cast pieces under the character, the place's top-down and icon under the place, the state's own top-down under the state.
  for (const [k, id] of Object.entries(julie)) await link(id, 'character_julie', k === 'icon' ? 'icon' : 'reference', { slot: 'cast_turnaround_' + k });
  await link(baseTop, 'location_diner', 'reference', { slot: 'location_topdown' });
  await link(baseIcon, 'location_diner', 'icon', { slot: 'location_icon' });
  await link(nightTop, 'location_diner_night', 'state', { slot: 'location_state' });
  const tps = [{ time_point: 'time_point_0001', location: 'location_diner', cast: ['character_julie'], action: 'Julie waits.' }];
  const out = await composeBoardSheets({ ...ctx, repo: s.repo }, { project_id: PROJECT, workspace_id: WS, node: 'board_0001', time_points: tps,
    cast: [{ node: 'character_julie', name: 'Julie', billing: 1, images: julie }],
    // The state names the base's icon: it is linked under the place, not under the state.
    location: { node: 'location_diner', name: 'Diner', topdown: baseTop, icon: baseIcon, states: [{ node: 'location_diner_night', time_points: ['time_point_0001'], images: { topdown: nightTop, icon: baseIcon } }] },
    style_line: 'Hand-inked noir.' });
  assert.ok(out.sheets.location && out.sheets.cast && out.sheets.layout, 'all sheets stored');
  assert.ok(!logs.some(l => l.event === 'input_node_not_linked'));
});

test('link_node_media reports synced for a link Story Atom accepted, and not for one held while it is down', async t => {
  const { sa, put, call } = await wired(t);
  const first = await put(await solid(512, 512, '#223344'));
  const sent = ok(await call('link_node_media', { project_id: PROJECT, workspace_id: WS, node: 'character_evan', media_id: first, role: 'reference', idempotency_key: 'link-synced-0001' }));
  assert.equal(sent.held, false);
  assert.deepEqual(sent.links.filter(l => l.variant === 'clean').map(l => l.synced), [true], 'the link Story Atom applied is reported synced');
  sa.down();
  const second = await put(await solid(512, 512, '#334455'));
  const held = ok(await call('link_node_media', { project_id: PROJECT, workspace_id: WS, node: 'character_mara', media_id: second, role: 'reference', idempotency_key: 'link-synced-0002' }));
  assert.equal(held.held, true);
  assert.deepEqual(held.links.filter(l => l.variant === 'clean').map(l => l.synced), [false], 'a held link is not reported synced');
});


test('Shared Media Pool: currentSlots reuses references and frames across workspaces while keeping style_ref/voiceover isolated, and approveStoryboard approves clean shared-pool frames', async t => {
  const { s, put, link, ctx } = await wired(t);
  const realCtx = { ...ctx, repo: s.repo };
  const frontCrop = await put(await solid(648, 1152, '#0a0'));
  const voAudio = await put(await solid(64, 64, '#111'));
  await link(frontCrop, 'character_julie_miller', 'reference', { workspace_id: 'workspace_trailer', slot: 'cast_turnaround_front' });
  await link(voAudio, 'workspace_trailer', 'voiceover', { workspace_id: 'workspace_trailer', slot: 'voiceover_1' });

  // Film workspace sees Julie's turnaround crop from the shared pool, but never sees Trailer's voiceover overlay
  const filmCharSlots = await currentSlots(realCtx, PROJECT, 'character_julie_miller', 'workspace_film');
  assert.equal(filmCharSlots.slot('cast_turnaround_front'), frontCrop);
  const filmVoSlots = await currentSlots(realCtx, PROJECT, 'workspace_trailer', 'workspace_film');
  assert.equal(filmVoSlots.slot('voiceover_1'), undefined);

  // Trailer links 4 clean storyboard frames on their respective time points
  for (const tp of ['time_point_0001', 'time_point_0002', 'time_point_0003', 'time_point_0004']) {
    const fId = await put(await solid(512, 288, '#234'));
    await link(fId, tp, 'frame', { workspace_id: 'workspace_trailer', time_point: tp, slot: 'storyboard_frame', association_meta: { board_node: 'time_point_0001', problems: [] } });
  }
  const poolCtx = {
    ...realCtx,
    storyAtom: {
      boardInputs: async () => ({
        time_points: [
          { time_point: 'time_point_0001' },
          { time_point: 'time_point_0002' },
          { time_point: 'time_point_0003' },
          { time_point: 'time_point_0004' },
        ],
      }),
    },
  };
  const approved = await approveStoryboard(poolCtx, { project_id: PROJECT, workspace_id: 'workspace_film', board: 'time_point_0001' });
  assert.equal(approved.approved, true);
  assert.equal(approved.shared_pool, true);
  assert.equal(approved.frames, 4);
});
