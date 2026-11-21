import test from 'node:test';
import assert from 'node:assert/strict';
import { insideView, runWorldLoop } from '../src/core/execution/spatial-world.js';
import { beginWavePreparation } from '../src/core/execution/wave-preparation-status.js';

const scope = '/world/place_a';
const png = Buffer.from('PNG');
const clean = '• Lint Status: 0 Errors, 1 Warnings | Can Close: YES';

function fakeClient({ lint = () => clean } = {}) {
  const calls = [];
  return {
    calls,
    create: async () => 'job_1',
    bundle: async () => ({ version: 1, scopes: { [scope]: { w: 10, d: 8 } } }),
    files: async (_j, prefix) => [{ path: `${prefix}shot.png` }, { path: `${prefix}shot_clean.png` }, { path: `${prefix}legend.txt` }],
    file: async (_j, rel) => ({ bytes: rel.endsWith('.txt') ? Buffer.from('A001 = Table') : png, mimeType: 'image/png' }),
    remove: async () => {},
    tool: async (_j, name, args) => {
      calls.push({ name, args });
      if (name === 'spatial_guide') return { text: `guide ${args.topic}` };
      if (name === 'spatial_apply') { const result = lint(args.jsx); return result && typeof result === 'object' ? result : { text: result, images: [] }; }
      return { text: 'ok', images: [] };
    },
  };
}

function fakeLuna(replies) {
  const seen = [];
  return {
    seen,
    write: async ({ content }) => {
      seen.push(content);
      const text = replies.shift();
      if (text === undefined) throw new Error('luna asked too many times');
      return { text, id: `r${seen.length}` };
    },
  };
}

const place = { name: 'A room', contents: ['a table'] };
const jsx = '```jsx\n<Scope id="/world/place_a" w={10} d={8} />\n```';

test('the camera stands inside the room and looks at its middle', () => {
  const view = insideView({ w: 10, d: 8 });
  assert.ok(view.x > 0 && view.x < 10 && view.y > 0 && view.y < 8);
  assert.equal(view.z, 1.6);
  // Yaw 0 looks north, positive turns left: from the north-west corner the room's middle is south-east.
  assert.ok(view.yaw < -90 && view.yaw > -180);
  assert.ok(view.pitch < 0);
});

test('a place the writer names keeps the camera there', () => {
  const view = insideView({ w: 10, d: 8 }, { x: 9, y: 7 });
  assert.equal(view.x, 9);
  assert.equal(view.y, 7);
  assert.ok(view.yaw > 0);
});

test('lint errors go back to the writer, and it sees pictures once clean, then finishes', async () => {
  const client = fakeClient({ lint: (j) => (j.includes('fixed') ? clean : '• Lint Status: 2 Errors\n  [ERROR:PHYSICAL_OVERLAP] a <-> b') });
  const luna = fakeLuna(['```jsx\n<Scope bad />\n```', '```jsx\n<Scope fixed />\n```', 'DONE']);
  const out = await runWorldLoop({ client, luna, location: place, scope });
  assert.equal(out.finished, true);
  assert.ok(JSON.stringify(luna.seen[1]).includes('PHYSICAL_OVERLAP'));
  const look = luna.seen[2];
  assert.equal(look.filter((c) => c.type === 'input_image').length, 2);
  assert.ok(JSON.stringify(look).includes('A001 = Table'));
  assert.equal(out.top.toString(), 'PNG');
  assert.equal(out.view.toString(), 'PNG');
  assert.equal(out.bundle.version, 1);
  assert.equal(out.lookRounds, 1);
});

test('DONE before any picture is not taken as finished', async () => {
  const client = fakeClient();
  const luna = fakeLuna(['DONE', jsx, 'DONE']);
  const out = await runWorldLoop({ client, luna, location: place, scope });
  assert.equal(out.finished, true);
  assert.equal(luna.seen.length, 3);
});

test('the writer can move the inside camera', async () => {
  const client = fakeClient();
  const luna = fakeLuna([jsx, 'CAMERA 9 7', 'DONE']);
  await runWorldLoop({ client, luna, location: place, scope });
  const keys = client.calls.filter((c) => c.name === 'spatial_camera_rig').map((c) => c.args.key);
  assert.equal(keys.at(-1).x, 9);
  assert.equal(keys.at(-1).y, 7);
});

test('a reference picture goes to the writer with the location', async () => {
  const client = fakeClient();
  const luna = fakeLuna([jsx, 'DONE']);
  await runWorldLoop({ client, luna, location: place, scope, reference: { bytes: png, mimeType: 'image/png' } });
  assert.equal(luna.seen[0].filter((c) => c.type === 'input_image').length, 1);
});

test('out of rounds with a clean world: it is kept and reported as not finished', async () => {
  const client = fakeClient();
  const luna = fakeLuna(Array(6).fill(jsx));
  const out = await runWorldLoop({ client, luna, location: place, scope, stopAfterRounds: 6 });
  assert.equal(out.finished, false);
  assert.equal(out.top.toString(), 'PNG');
});

test('out of rounds with no clean world: it fails plainly', async () => {
  const client = fakeClient({ lint: () => '• Lint Status: 1 Errors\n  [ERROR:X] x' });
  const luna = fakeLuna(Array(3).fill(jsx));
  await assert.rejects(runWorldLoop({ client, luna, location: place, scope, stopAfterRounds: 3 }), (e) => e.code === 'world_not_made');
});

test('14 lint failures retain bounded round diagnostics before Spatial cleanup, without retaining candidate JSX', async () => {
  const client = fakeClient({ lint: () => '• Lint Status: 1 Errors\n  [ERROR:PHYSICAL_OVERLAP] table <-> chair TOKEN=secret Bearer abc123 <Scope label="PRIVATE_SCENE_BLOB" />' });
  let removed = false;
  const remove = client.remove;
  client.remove = async job => { removed = true; return remove(job); };
  const candidate = '```jsx\n<Scope id="/world/place_a" w={10} d={8} label="PRIVATE_SCENE_BLOB" />\n```';
  const logs = [];
  const luna = fakeLuna(Array(14).fill(candidate));
  await assert.rejects(runWorldLoop({ client, luna, location: place, scope, log: e => logs.push(e) }), error => {
    assert.equal(error.code, 'world_not_made');
    assert.deepEqual([error.details.phase, error.details.terminal_reason, error.details.rounds, error.details.lint_rounds], ['world_apply', 'lint_exhausted', 14, 14]);
    assert.equal(error.details.last_lint.round, 14);
    assert.match(error.details.last_lint.candidate_sha256, /^[a-f0-9]{64}$/);
    assert.equal(error.details.last_lint.diagnostic, 'Lint Status: 1 Errors; codes: PHYSICAL_OVERLAP');
    assert.doesNotMatch(JSON.stringify(error.details), /PRIVATE_SCENE_BLOB|TOKEN=secret|Bearer abc123|table <-> chair/);
    return true;
  });
  assert.equal(removed, true, 'diagnostics are attached before runWorldLoop removes the ephemeral Spatial job');
  const rejected = logs.filter(e => e.event === 'spatial_world_lint_rejected');
  assert.equal(rejected.length, 14);
  assert.deepEqual([rejected[0].phase, rejected[0].round, rejected.at(-1).round], ['world_apply', 1, 14]);
  assert.doesNotMatch(JSON.stringify(rejected), /PRIVATE_SCENE_BLOB/);
});

function worldFailureContext({ waveId = 'wave_diagnostics_a', onWrite = async () => {} } = {}) {
  const calls = [];
  const spatial = fakeClient({ lint: () => '• Lint Status: 1 Errors\n  [ERROR:OVERLAP] object_a <-> object_b' });
  const flags = [];
  const ctx = {
    owner: 'user_roxy_test',
    spatial,
    worldWriter: { write: async () => { calls.push('write'); await onWrite(calls.length); return { text: jsx, id: 'response_' + calls.length }; } },
    repo: { media: async () => ({ links: [] }) },
    storyAtom: {
      graphFields: async (_owner, { node }) => ({ location: { node, name: 'Bar', contents: ['tables and chairs'] } }),
      raiseFlag: async (_owner, flag) => flags.push(flag),
    },
    log: () => {},
  };
  ctx.wavePreparation = beginWavePreparation({ owner: ctx.owner, project_id: 'project_diag', workspace_id: 'workspace_diag', wave_id: waveId }, 3);
  return { ctx, calls, flags };
}

test('only a same-run lint-exhausted failure for the same parent and deterministic basis suppresses retries', async () => {
  const { ctx, calls } = worldFailureContext();
  const fail = () => assert.rejects(ensureLocationWorld(ctx, { project_id: 'project_diag', workspace_id: 'workspace_diag', node: 'location_bar' }),
    error => error.code === 'world_not_made' && error.details?.terminal_reason === 'lint_exhausted');
  await fail();
  assert.equal(calls.length, 14);
  await fail();
  assert.equal(calls.length, 14, 'same parent, phase and basis reuses the definitive failure within this approval run');

  ctx.storyAtom.graphFields = async (_owner, { node }) => ({ location: { node, name: 'Bar', contents: ['tables, chairs, and a new stage'] } });
  await fail();
  assert.equal(calls.length, 28, 'changed deterministic graph input retries');

  ctx.storyAtom.graphFields = async (_owner, { node }) => ({ location: { node, name: 'Bar', contents: ['tables and chairs'] } });
  ctx.wavePreparation = beginWavePreparation({ owner: ctx.owner, project_id: 'project_diag', workspace_id: 'workspace_diag', wave_id: 'wave_diagnostics_b' }, 3);
  await fail();
  assert.equal(calls.length, 42, 'a later approval run retries the same basis');

  await assert.rejects(ensureLocationWorld(ctx, { project_id: 'project_diag', workspace_id: 'workspace_diag', node: 'location_lounge' }),
    error => error.code === 'world_not_made' && error.details?.terminal_reason === 'lint_exhausted');
  assert.equal(calls.length, 56, 'an independent parent is attempted');
});

test('transient writer failures are never cached as a terminal same-parent failure', async () => {
  let first = true;
  const { ctx, calls } = worldFailureContext({ waveId: 'wave_diagnostics_transient', onWrite: async () => {
    if (first) { first = false; throw Object.assign(new Error('writer timeout'), { code: 'world_writer_unavailable' }); }
  } });
  await assert.rejects(ensureLocationWorld(ctx, { project_id: 'project_diag', workspace_id: 'workspace_diag', node: 'location_bar' }), e => e.code === 'world_writer_unavailable');
  assert.equal(ctx.wavePreparation.worldFailures.size, 0);
  await assert.rejects(ensureLocationWorld(ctx, { project_id: 'project_diag', workspace_id: 'workspace_diag', node: 'location_bar' }), e => e.code === 'world_not_made');
  assert.equal(calls.length, 15, 'the second attempt actually reaches the writer');
});

import { ensureLocationWorld, spatialProjects, WORLD_PROCESS, WORLD_SLOTS } from '../src/core/execution/spatial-world.js';
import { locationPerspectivePrompt } from '../src/core/prompts/presets.js';
import { orderPresetInputs } from '../src/core/prompts/route-prompts.js';

test('non-lint apply refusals with secret or JSX echoes stay uncached and out of terminal diagnostics', async () => {
  const { ctx } = worldFailureContext({ waveId: 'wave_diagnostics_apply_error' });
  ctx.spatial = fakeClient({ lint: () => ({ error: 'Bearer hidden API_KEY=secret?token=private JSX PRIVATE_SCENE_BLOB', text: 'apply unavailable' }) });
  const applyCount = () => ctx.spatial.calls.filter(call => call.name === 'spatial_apply').length;
  const fail = () => assert.rejects(ensureLocationWorld(ctx, { project_id: 'project_diag', workspace_id: 'workspace_diag', node: 'location_bar' }), error => {
    assert.equal(error.code, 'world_not_made');
    assert.equal(error.details.terminal_reason, 'no_clean_world');
    assert.equal(error.details.last_lint, undefined);
    assert.doesNotMatch(JSON.stringify(error.details), /Bearer|API_KEY|token=|PRIVATE_SCENE_BLOB|Scope/);
    return true;
  });
  await fail();
  assert.equal(applyCount(), 14);
  assert.equal(ctx.wavePreparation.worldFailures.size, 0);
  await fail();
  assert.equal(applyCount(), 28, 'an unclassified apply refusal is never reused as a definitive lint failure');
});

test('with worlds off, or another project, nothing happens', async () => {
  assert.equal(await ensureLocationWorld({}, { project_id: 'p', node: 'n' }), null);
  const ctx = { spatial: {}, worldWriter: {}, worldProjects: spatialProjects({ SPATIAL_PROJECTS: 'other, more' }) };
  assert.equal(await ensureLocationWorld(ctx, { project_id: 'p', node: 'n' }), null);
  assert.equal(spatialProjects({}), null);
});

test('a place that already has a world is not built again', async () => {
  // The ensure reads the place's graph slice first since Phase 6 (the stored world is checked against it), so the ctx
  // carries Story Atom; a world stored before graph fingerprints counts as matching its slice.
  const ctx = { spatial: {}, worldWriter: {}, worldProjects: null, owner: 'o', repo: { media: async () => ({ links: [{ slot: WORLD_SLOTS.top, is_stale: false, association_meta: { made_with: WORLD_PROCESS } }] }) },
    storyAtom: { graphFields: async () => ({ location: place }), raiseFlag: async () => {} } };
  assert.equal(await ensureLocationWorld(ctx, { project_id: 'p', node: 'n' }), null);
});

test('a failed world raises a visible flag and stops the item', async () => {
  const flags = [];
  const ctx = { spatial: fakeClient({ lint: () => '• Lint Status: 1 Errors' }), worldWriter: { write: async () => { throw Object.assign(new Error('x'), { code: 'world_writer_unavailable' }); } }, worldProjects: null, owner: 'o',
    repo: { media: async () => ({ links: [] }) }, storyAtom: { graphFields: async () => ({ location: place }), raiseFlag: async (_o, f) => flags.push(f) } };
  await assert.rejects(ensureLocationWorld(ctx, { project_id: 'p', node: 'n' }), (e) => e.code === 'world_writer_unavailable');
  assert.equal(flags.length, 1);
  assert.match(flags[0].message, /world_writer_unavailable/);
});

test('step 2 takes its inside picture as image 3 and says so; with none it is unchanged', () => {
  const draft = { step: 'draft' }, style = { step: 'style' }, inside = { step: 'grounding' };
  assert.deepEqual(orderPresetInputs('location_icon', [inside, style, draft]), [draft, style, inside]);
  assert.deepEqual(orderPresetInputs('location_icon', [style, draft]), [draft, style]);
  assert.match(locationPerspectivePrompt({ name: 'R', lighting: 'L', grounded: true }), /Image 3 is a plain grounding render/);
  assert.doesNotMatch(locationPerspectivePrompt({ name: 'R', lighting: 'L' }), /grounding render/);
});

import { legendLines } from '../src/core/execution/spatial-world.js';
import { presetPrompt } from '../src/core/prompts/route-prompts.js';

test('the legend reaches the location prompts as words, and only when there is one', () => {
  assert.equal(legendLines('Camera-aware surface callout legend: x\nEach code pill...\nA001 = Table\nA002–A003 = Bed — low bed\n'), 'A001 = Table\nA002–A003 = Bed — low bed');
  const told = presetPrompt('location_icon', { name: 'R', lighting: 'L', grounding: 1, groundingLegend: 'A001 = Table' });
  assert.match(told, /The things in it: Table/);
  assert.doesNotMatch(told, /A001/);
  assert.doesNotMatch(presetPrompt('location_icon', { name: 'R', lighting: 'L' }), /number label/);
});

import { packJson, unpackJson } from '../src/core/execution/spatial-world.js';

test('a world survives being stored as a PNG, byte for byte, at any size', async () => {
  const small = { a: 1 };
  assert.deepEqual(await unpackJson(await packJson(small)), small);
  const big = { scopes: Array.from({ length: 5000 }, (_, i) => ({ id: 'scope_' + i, note: 'é ✓ ' + Math.random() })) };
  assert.deepEqual(await unpackJson(await packJson(big)), big);
});

import { boardEditPrompt, locationDraftPrompt, worldPerspectivePrompt, worldTopDownPrompt } from '../src/core/prompts/presets.js';

test('every grounded prompt tells the painter to hold to the geometry; ungrounded ones do not', () => {
  const hold = /exact geometry, not inspiration/;
  assert.match(locationPerspectivePrompt({ name: 'R', lighting: 'L', grounded: true }), hold);
  assert.doesNotMatch(locationPerspectivePrompt({ name: 'R', lighting: 'L' }), hold);
  assert.match(boardEditPrompt({ frames: [{ action: 'Sits' }], grounded: true }), hold);
  assert.doesNotMatch(boardEditPrompt({ frames: [{ action: 'Sits' }] }), hold);
  assert.match(locationDraftPrompt({ style_line: 'S', name: 'R', contents: [], grounding: 1 }), hold);
  assert.doesNotMatch(locationDraftPrompt({ style_line: 'S', name: 'R', contents: [] }), hold);
});

import { straightDownView } from '../src/core/execution/spatial-world.js';

test('a location with a world gets the edit prompt, holding geometry, naming what is there, with no loose contents', () => {
  const legend = 'A001 = Glass doors — Tall doors\nA002–A003 = Oak table — A long table';
  const top = presetPrompt('location_draft', { name: 'Hall', style_line: 'Soft film look', contents: ['interior', 'A long stone hall with high windows and a low timber roof.', 'walking stick'], grounding: 1, groundingLegend: legend });
  assert.match(top, /^Edit image 1/);
  assert.match(top, /Soft film look/);
  assert.match(top, /Edit image 1/);
  assert.match(top, /straight down from above/);
  assert.match(top, /A long stone hall/);
  // Each thing keeps its descriptor (live run 2026-11-11: cutting it lost the white of the ferry).
  assert.match(top, /The things in it: Glass doors \(Tall doors\), Oak table \(A long table\)/);
  assert.doesNotMatch(top, /walking stick/);
  assert.doesNotMatch(top, /A001/);
  const inside = presetPrompt('location_icon', { name: 'Hall', lighting: 'warm lamps', contents: [], grounding: 1, groundingLegend: legend });
  assert.match(inside, /Edit image 1/);
  assert.match(inside, /camera position, lens and perspective/);
  assert.match(inside, /warm lamps/);
});

test('with no world, the old prompts stand', () => {
  const plain = presetPrompt('location_icon', { name: 'Hall', lighting: 'warm lamps', contents: [] });
  assert.doesNotMatch(plain, /Edit image 1/);
});

test('the top camera looks straight down and fits the whole room', () => {
  const view = straightDownView({ w: 30, d: 24 });
  assert.equal(view.pitch, -89);
  assert.equal(view.x, 15);
  assert.equal(view.y, 12);
  const half = Math.tan((view.fov / 2) * Math.PI / 180) * view.z;
  assert.ok(half * 2 >= 24);
  assert.ok(half * 2 * (1024 / 576) >= 30);
});

test('moving the camera replaces the rig, so the new view is really rendered', async () => {
  const client = fakeClient();
  const luna = fakeLuna([jsx, 'CAMERA 9 7', 'DONE']);
  await runWorldLoop({ client, luna, location: place, scope });
  const rig = client.calls.filter((c) => c.name === 'spatial_camera_rig' && c.args.id === 'room_view').map((c) => c.args.action);
  assert.deepEqual(rig, ['rm', 'add', 'rm', 'add']);
});

test('a place described in full sentences reads cleanly inside the world prompts', () => {
  const fields = { name: 'The Hall', description: 'A wide stone hall.', lighting: 'Lamps on the walls.', items: 'Table', style_line: 'Style.' };
  const inside = worldPerspectivePrompt(fields), above = worldTopDownPrompt(fields);
  assert.match(inside, /The Hall: A wide stone hall, Lamps on the walls\. Repaint/);
  assert.match(above, /A wide stone hall\. Repaint/);
  for (const text of [inside, above]) assert.doesNotMatch(text, /\.\.|\.,/);
});
