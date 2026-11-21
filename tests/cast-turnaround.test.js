import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { guideBytes } from '../src/core/compose/guides.js';
import { CAST_TEMPLATE, castTemplateBytes, castTemplateMediaId } from '../src/core/compose/cast-template.js';
import { expectedRatio, prepareProviderJob } from '../src/core/execution/jobs.js';
import { ROUTES } from '../src/core/execution/routes.js';
import { castTurnaroundPrompt } from '../src/core/prompts/presets.js';
import { orderPresetInputs } from '../src/core/prompts/route-prompts.js';

// Cast base turnaround (CAST STEP 1, round 2): the template is a shipped asset, image 1 of every cast generation; the route is
// a Seedream 5 Flash edit; image 2 is the STYLE REFERENCE and image 3 the optional photo. Nothing here calls a provider.

const OWNER = users[0];
const TEMPLATE = 'media_' + 't'.repeat(32);
const STYLE = 'media_' + 's'.repeat(32), PHOTO = 'media_' + 'p'.repeat(32);
const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };
const castFields = { name: 'EVAN MERCER', appearance: 'mid-40s, short dark hair', age: '45', wardrobe: 'grey suit', style_line: 'Graphic noir, muted teal.' };
const sha = b => createHash('sha256').update(b).digest('hex');

test('the template is the shared 2048×1152 cast mannequin template, pinned by size and sha256 and never redrawn', async () => {
  const bytes = await readFile(new URL('../' + CAST_TEMPLATE.path, import.meta.url));
  assert.equal(bytes.length, CAST_TEMPLATE.bytes);
  assert.equal(sha(bytes), CAST_TEMPLATE.sha256);
  const meta = await sharp(bytes).metadata();
  assert.deepEqual([meta.format, meta.width, meta.height], ['png', 2048, 1152]);
  assert.ok((await castTemplateBytes()).equals(bytes), 'the loader returns the same bytes');
});

test('the cast route is a Nano Banana 2.1 edit (high thinking) at 16:9 on the template size; identity variants and states stay Nano Banana edits', () => {
  const c = ROUTES.cast_turnaround;
  assert.deepEqual([c.tool, c.model, c.args.aspect_ratio, c.size, c.fallback, c.media_role], ['generate_image', 'nano_banana_2_1', '16:9', '2048x1152', null, 'image_references']);
  assert.equal(c.args.thinking_level, 'high');
  for (const r of ['identity_variant', 'cast_state', 'person_age', 'wardrobe', 'condition']) assert.equal(ROUTES[r].model, 'nano_banana_2_1', r);
  assert.equal(expectedRatio({ spec: { arguments: { params: c.args } } }), 16 / 9, 'the output check expects 16:9');
});

test('cast inputs: the supplied portrait comes first (optional), then the style reference (required), in the order the prompt names them', () => {
  const style = { role: 'image_references', media_id: STYLE, step: 'style' }, photo = { role: 'image_references', media_id: PHOTO, step: 'photo' };
  assert.deepEqual(orderPresetInputs('cast_turnaround', [style, photo]), [photo, style], 'the prompt order, not the caller order');
  assert.deepEqual(orderPresetInputs('cast_turnaround', [style]), [style]);
  // Owner ruling 2026-11-11: no style reference yet never blocks the sheet; it is made without one and warned.
  assert.deepEqual(orderPresetInputs('cast_turnaround', []), []);
  assert.deepEqual(orderPresetInputs('cast_turnaround', [photo]), [photo]);
  for (const bad of [[style, { ...style, media_id: 'media_' + 'x'.repeat(32) }], [style, photo, photo], [{ role: 'image_references', media_id: STYLE }]]) {
    assert.throws(() => orderPresetInputs('cast_turnaround', bad), err => err.message === 'cast_turnaround_inputs', JSON.stringify(bad.map(i => i.step)));
  }
});

test('the prompt is the verbatim CAST STEP 1 text built from the fields; the photo line and mark sentence are conditional', () => {
  const plain = castTurnaroundPrompt(castFields);
  assert.ok(plain.startsWith('Image 1 is the template: follow its lines and panel borders exactly;'));
  assert.ok(plain.endsWith('Match the art style, palette and rendering of image 2 exactly, never a face, body or person from it. Graphic noir, muted teal.'));
  assert.ok(!plain.includes('image 3'));
  assert.ok(!plain.includes('Replace the bottom-right strip'));
});

// A fake provider session, repository and Story Atom: media ids are fixed, the template reservation comes back ready.
function fakeCtx() {
  const h = { prepared: [] };
  h.spec = () => h.prepared.at(-1).spec;
  h.ctx = {
    owner: OWNER, config: {},
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) },
    repo: {
      execution: async (owner, action, p) => {
        if (action !== 'prepare') throw new Error('unexpected ' + action);
        h.prepared.push(p);
        return { job_id: 'job_cast', project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
      },
      media: async (owner, action, p) => {
        if (action === 'reserve_media_upload') return { media_id: TEMPLATE, status: 'ready', object_path: 'service/' + TEMPLATE };
        if (action === 'media_capability') return p.media_id === TEMPLATE ? { status: 'ready', media_id: TEMPLATE, sha256: CAST_TEMPLATE.sha256 } : { status: 'ready', media_id: p.media_id };
        throw new Error('unexpected ' + action);
      },
    },
    storyAtom: { graphFields: async () => ({}) },
  };
  return h;
}
const prep = (extra = {}) => ({ project_id: PROJECT, idempotency_key: 'cast-prepare-0001', provider: 'higgsfield', tool: 'generate_image', route: 'cast_turnaround',
  prompt_field: 'params.prompt', arguments: { params: {} }, graph: castFields, ...extra });

test('prepare: a supplied portrait is image 1, then the service template, then the style reference', async () => {
  const h = fakeCtx();
  await prepareProviderJob(h.ctx, prep({ inputs: [{ role: 'image_references', media_id: PHOTO, step: 'photo' }, { role: 'image_references', media_id: STYLE, step: 'style' }] }));
  const spec = h.spec();
  assert.deepEqual(spec.inputs.map(i => i.media_id), [PHOTO, TEMPLATE, STYLE]);
  assert.equal(spec.medias_field, 'params.medias');
  assert.deepEqual(spec.arguments.params.medias, [{ role: 'image_references', value: PHOTO }, { role: 'image_references', value: TEMPLATE }, { role: 'image_references', value: STYLE }]);
  assert.equal(spec.arguments.params.prompt, castTurnaroundPrompt({ ...castFields, photo: true }).trim());
  assert.deepEqual([spec.arguments.params.model, spec.arguments.params.aspect_ratio], ['nano_banana_2_1', '16:9']);
});

test('prepare without a photo: two inputs (template, style) and no photo line', async () => {
  const h = fakeCtx();
  await prepareProviderJob(h.ctx, prep({ inputs: [{ role: 'image_references', media_id: STYLE, step: 'style' }] }));
  assert.deepEqual(h.spec().inputs.map(i => i.media_id), [TEMPLATE, STYLE]);
  assert.ok(!h.spec().arguments.params.prompt.includes('image 3'));
});

test('owner ruling 2026-11-11: a cast with no style reference and no style line is still prepared, with a warning naming the next step', async () => {
  const h = fakeCtx();
  const out = await prepareProviderJob(h.ctx, prep({ inputs: [], graph: { ...castFields, style_line: undefined } }));
  assert.deepEqual(h.spec().inputs.map(i => i.media_id), [TEMPLATE], 'the template alone');
  assert.ok(!/image 2/.test(h.spec().arguments.params.prompt), 'no image that is not sent is named');
  const w = out.data.warnings.find(x => x.code === 'style_unanchored');
  assert.ok(w && /make or link the style reference/.test(w.message));
  assert.equal(out.data.readiness.ready, false);
});

test('owner ruling 2026-11-11: a style reference and no style line prepares the sheet with the style picture carrying the look, no refusal', async () => {
  const h = fakeCtx();
  const out = await prepareProviderJob(h.ctx, prep({ inputs: [{ role: 'image_references', media_id: STYLE, step: 'style' }], graph: { ...castFields, style_line: undefined } }));
  assert.deepEqual(h.spec().inputs.map(i => i.media_id), [TEMPLATE, STYLE]);
  assert.ok(h.spec().arguments.params.prompt.endsWith('Match the art style, palette and rendering of image 2 exactly, never a face, body or person from it.'));
  assert.ok(!out.data.warnings.some(x => ['style_unanchored', 'style_reference_missing', 'graph_field_missing'].includes(x.code)), JSON.stringify(out.data.warnings));
});

test('live run item 5: a partial graph argument adds to the graph read; a missing descriptive field warns with node and field', async () => {
  const h = fakeCtx();
  const media = h.ctx.repo.media;
  h.ctx.repo.media = async (owner, action, p) => (action === 'node_links' ? { links: [] } : media(owner, action, p));
  h.ctx.storyAtom = { graphFields: async () => ({ style_ref: STYLE, identity: { character_name: 'Mara', appearance: 'tall, grey coat', age: 52 } }) };
  const out = await prepareProviderJob(h.ctx, prep({ node: 'character_mara', graph: { style_line: 'Wet harbour noir.' } }));
  const prompt = h.spec().arguments.params.prompt;
  assert.match(prompt, /ONE character, Mara,/);
  assert.match(prompt, /Character: tall, grey coat\. Age 52\./);
  assert.match(prompt, /Wet harbour noir\./);
  const w = out.data.warnings.find(x => x.code === 'graph_field_missing');
  assert.deepEqual([w.node, w.fields], ['character_mara', ['wardrobe']]);
  // A missing subject still refuses, and says which node and field to fill.
  h.ctx.storyAtom = { graphFields: async () => ({ style_ref: STYLE }) };
  await assert.rejects(prepareProviderJob(h.ctx, prep({ node: 'character_mara', graph: {} })),
    err => err.message === 'preset_field_missing' && err.details.node === 'character_mara' && /story_atom_change/.test(err.details.fix));
});

// The template as a real Morpheus media item of a real project (the same database as the rest of the suite).
test('castTemplateMediaId imports the template once per project: hidden from the media list, bytes identical, same id on the next call', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: OWNER });
  const ctx = { repo: s.repo, owner: OWNER };
  const first = await castTemplateMediaId(ctx, PROJECT);
  const second = await castTemplateMediaId(ctx, PROJECT);
  assert.equal(second, first, 'the reservation is idempotent');
  const row = await s.repo.media(OWNER, 'media_capability', { project_id: PROJECT, media_id: first });
  assert.equal(row.status, 'ready');
  assert.equal(row.sha256, CAST_TEMPLATE.sha256);
  assert.equal(row.metadata.internal, true);
  assert.ok((await s.repo.download(row.object_path)).equals(await castTemplateBytes()), 'stored bytes are the shipped file');
  const listed = await s.repo.media(OWNER, 'list_media', { project_id: PROJECT });
  assert.ok(!listed.media.some(m => m.media_id === first), 'the template is not in the person\'s media list');
  const count = await s.db.query("select count(*)::int n from public.mwcp_media where project_id=$1 and metadata->>'asset'='cast_mannequin'", [PROJECT]);
  assert.equal(count.rows[0].n, 1, 'one template per project');
});

test('the blank guide lines are 3 px, centered in the gaps the dissect boxes leave: x 647, 1295, 1548, 1799 and y 199, 951', async () => {
  // Probe of the shipped guide (EJ 2026-10-26: 3 px lines): a grid line is a run of dark pixels across the band it divides.
  const { data, info } = await sharp(await guideBytes('cast_turnaround')).ensureAlpha().raw().toBuffer({ resolveWithObject: true });
  const dark = (x, y) => { const i = (y * info.width + x) * info.channels; return data[i] < 80 && data[i + 1] < 80 && data[i + 2] < 80; };
  const runs = a => a.reduce((acc, v) => { const l = acc[acc.length - 1]; if (l && v === l[1] + 1) l[1] = v; else acc.push([v, v]); return acc; }, []);
  const vertical = [];
  for (let x = 6; x < info.width - 6; x++) { let c = 0; for (let y = 0; y < 190; y += 2) if (dark(x, y)) c++; if (c > 40) vertical.push(x); }
  const strip = [];
  for (let x = 1290; x < info.width; x++) { let c = 0; for (let y = 960; y < 1146; y += 2) if (dark(x, y)) c++; if (c > 60) strip.push(x); }
  const horizontal = [];
  for (let y = 6; y < info.height - 6; y++) { let c = 0; for (let x = 1300; x < 2040; x += 3) if (dark(x, y)) c++; if (c > 120) horizontal.push(y); }
  assert.deepEqual(runs(vertical).filter(([a]) => a < 1290), [[647, 649]]);
  assert.deepEqual(runs(vertical).filter(([a]) => a >= 1290 && a < 1300), [[1295, 1297]]);
  assert.deepEqual(runs(strip).filter(([a]) => a < 1800 && a > 1290), [[1295, 1297], [1548, 1550], [1799, 1801]]);
  assert.deepEqual(runs(horizontal).filter(([a]) => a > 150 && a < 1000), [[199, 201], [951, 953]]);
  // every cut box keeps clear of every line
  const { TURNAROUND, HEAD_BOXES } = await import('../src/core/compose/dissect.js');
  for (const r of [...Object.values(TURNAROUND.crops), ...Object.values(HEAD_BOXES)]) for (const x of [647, 1295]) assert.ok(x + 2 < r.x || x >= r.x + r.w, JSON.stringify(r) + ' x ' + x);
  for (const r of Object.values(HEAD_BOXES)) for (const x of [1548, 1799]) assert.ok(x + 2 < r.x || x >= r.x + r.w, JSON.stringify(r) + ' x ' + x);
  for (const r of Object.values(TURNAROUND.crops)) for (const y of [199, 951]) if (r.x >= 1295) assert.ok(y + 2 < r.y || y >= r.y + r.h, JSON.stringify(r) + ' y ' + y);
});

test('a cast sheet left to the graph takes the style reference and the approved portrait as image 3, never an old sheet crop', async () => {
  const h = fakeCtx();
  const media = h.ctx.repo.media;
  h.ctx.repo.media = async (owner, action, p) => action === 'node_links'
    ? { links: [{ media_id: 'media_' + 'c'.repeat(32), role: 'reference', slot: 'cast_turnaround_front', is_stale: false },
      { media_id: PHOTO, role: 'reference', slot: null, rebase: true, is_stale: false },
      { media_id: 'media_' + 'd'.repeat(32), role: 'reference', slot: null, is_stale: true }] }
    : media(owner, action, p);
  h.ctx.storyAtom = { graphFields: async () => ({ style_ref: STYLE, identity: { node: 'character_ada', age: 34 } }) };
  await prepareProviderJob(h.ctx, prep({ node: 'character_ada' }));
  assert.deepEqual(h.spec().inputs.map(i => i.media_id), [PHOTO, TEMPLATE, STYLE]);
  assert.match(h.spec().arguments.params.prompt, /Replace the grey mannequin in every panel with the person from image 1/);
});

// image 1 is only the person's own base picture, from any workspace of the project, and a minor's only once the safety look passed it
async function photoFor(links, identity, workspace_id) {
  const h = fakeCtx();
  const media = h.ctx.repo.media;
  h.ctx.repo.media = async (owner, action, p) => (action === 'node_links' ? { links } : media(owner, action, p));
  h.ctx.storyAtom = { graphFields: async () => ({ style_ref: STYLE, identity }) };
  await prepareProviderJob(h.ctx, prep({ node: 'character_ada', ...(workspace_id ? { workspace_id } : {}) }));
  return h.spec().inputs.map(i => i.media_id).includes(PHOTO);
}
test('the portrait: a base picture only, from any workspace of the project, and for a minor only when it passed the safety look', async () => {
  const adult = { age: 40 }, minor = { age: 16 };
  const base = { media_id: PHOTO, role: 'reference', slot: null, rebase: true, is_stale: false };
  assert.equal(await photoFor([{ ...base, rebase: false }], adult), false, 'a picture that is not the base');
  assert.equal(await photoFor([{ ...base, workspace_id: 'workspace_other' }], adult, 'workspace_main'), true, 'a portrait supplied on another workspace');
  assert.equal(await photoFor([{ ...base, workspace_id: 'workspace_other' }], minor, 'workspace_main'), false, 'the safety look holds across workspaces');
  assert.equal(await photoFor([{ ...base, workspace_id: 'workspace_main' }], adult, 'workspace_main'), true);
  assert.equal(await photoFor([base], minor), false, 'a minor with no safety mark');
  assert.equal(await photoFor([base], { appearance: 'a teenage apprentice' }), false);
  assert.equal(await photoFor([base], null), false, 'no readable identity fails closed');
  assert.equal(await photoFor([{ ...base, association_meta: { safety: 'clean' } }], minor), true);
});

test('a cast sheet with no approved portrait is made from the words and the style alone', async () => {
  const h = fakeCtx();
  const media = h.ctx.repo.media;
  h.ctx.repo.media = async (owner, action, p) => (action === 'node_links' ? { links: [] } : media(owner, action, p));
  h.ctx.storyAtom = { graphFields: async () => ({ style_ref: STYLE }) };
  await prepareProviderJob(h.ctx, prep({ node: 'character_ada' }));
  assert.deepEqual(h.spec().inputs.map(i => i.media_id), [TEMPLATE, STYLE]);
});

test('a cast sheet with no association named is linked to its person as the whole sheet, so it is cut and its crops linked', async () => {
  const { presetAssociation } = await import('../src/core/execution/preset-links.js');
  assert.deepEqual(presetAssociation('cast_turnaround', { node: 'character_ada' }), { node: 'character_ada', role: 'sheet', slot: 'cast_turnaround' });
  assert.deepEqual(presetAssociation('identity_variant', { node: 'character_ada_old' }), { node: 'character_ada_old', role: 'sheet', slot: 'cast_turnaround' });
  assert.deepEqual(presetAssociation('cast_state', { node: 'state_ada_wet' }), { node: 'state_ada_wet', role: 'state', slot: 'cast_state' });
  const h = fakeCtx();
  const media = h.ctx.repo.media;
  h.ctx.repo.media = async (owner, action, p) => (action === 'node_links' ? { links: [] } : media(owner, action, p));
  h.ctx.storyAtom = { graphFields: async () => ({ style_ref: STYLE }) };
  await prepareProviderJob(h.ctx, prep({ node: 'character_ada' }));
  assert.deepEqual(h.spec().association, { node: 'character_ada', role: 'sheet', slot: 'cast_turnaround', association_meta: { made_with: 2 } });
});

test('a portrait supplied on this workspace wins over one supplied on another', async () => {
  const OTHER = 'media_' + 'e'.repeat(32);
  const h = fakeCtx();
  const media = h.ctx.repo.media;
  const base = { role: 'reference', slot: null, rebase: true, is_stale: false };
  h.ctx.repo.media = async (owner, action, p) => (action === 'node_links' ? { links: [{ ...base, media_id: OTHER, workspace_id: 'workspace_other' }, { ...base, media_id: PHOTO, workspace_id: 'workspace_main' }] } : media(owner, action, p));
  h.ctx.storyAtom = { graphFields: async () => ({ style_ref: STYLE, identity: { age: 40 } }) };
  await prepareProviderJob(h.ctx, prep({ node: 'character_ada', workspace_id: 'workspace_main' }));
  assert.equal(h.spec().inputs[0].media_id, PHOTO);
});
