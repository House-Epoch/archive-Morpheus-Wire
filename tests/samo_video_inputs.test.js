import test from 'node:test';
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { productionTools } from '../src/core/tools/production.js';
import { executionTools } from '../src/core/tools/execution.js';
import { compileVideoPrompt, clipKey } from '../src/core/execution/plates.js';
import { prepareProviderJob } from '../src/core/execution/jobs.js';
import { waveItems } from '../src/core/execution/waves.js';

// SAMO 03 section 9 / 04 Video. Compiler tests plus explicit public bridge refusal.
// Successful bridge/repository paths below are fixtures, not deployed Story Atom or SQL integration.
const style = 'Distinct violet stipple media style.';
const node = (cid, type, fields = {}, media = [], body = '') => ({
  cid, type, title: fields.name || cid, fields, media, body, scope: null, version: 1,
});
const reference = (asset_id, plate = 'base') => ({ asset_id, role: 'reference', plate, current: true });
const publicTool = name => [...productionTools, ...executionTools].find(tool => tool.name === name);
const call = async (ctx, name, input) => {
  const tool = publicTool(name);
  assert.ok(tool, name);
  return tool.run(ctx, tool.input.parse(input));
};

function fixture({ canonical = true } = {}) {
  // UUIDs here are the existing public asset/project protocol, not new graph IDs.
  const names = ['project', 'owner', 'director_board', 'location_sheet', 'cast_sheet', 'prop_sheet',
    'character_base', 'wardrobe_base', 'wardrobe_tagged', 'prop_base', 'prop_tagged',
    'location_base', 'location_tagged', 'style_reference'];
  const ids = Object.fromEntries(names.map(name => [name, randomUUID()]));
  if (canonical) ids.project = 'project_samo_crossing';
  ids.workspace = 'workspace_film_crossing';
  const board_id = 'board_001';
  const source = ['Evan reaches the quay.', '  Source words:\nEvan says, "Hold the line!"  ', 'Rain strikes the brass lantern.',
    'He raises it above the water.', 'A boat appears beyond the harbour wall.', 'Evan lowers the lantern and waits.\n  '];
  const time_points = source.map((source_text, index) => ({ id: 'time_point_' + String(index + 1).padStart(4, '0'), source_text }));
  const block = { board_id, cids: time_points.map(point => point.id), duration_ms: 30000 };
  const mediaContext = { project_id: ids.project, workspace_id: ids.workspace, time_points,
    genre: { name: 'maritime_thriller', description: 'Revelation and dread' } };
  const vault = {
    skeleton: 'vault-v1', levels: [1, 2, 3, 4, 5, 6].map(level => ({ level, status: 'confirmed' })),
    nodes: [
      node('time_span_crossing', 'span', { name: 'Crossing', root: true },
        [{ asset_id: ids.style_reference, role: 'style_guide', current: true }]),
      ...block.cids.map((id, index) => node(id, 'point', { name: 'Unauthoritative summary', during: ['time_span_crossing'] },
        index === 0 ? [{ asset_id: ids.director_board, role: 'director_board', current: true }] : [], 'Unauthoritative narrative must never replace the source.')),
      node('character_evan_mercer', 'character', { name: 'Evan Mercer', at: block.cids }, [reference(ids.character_base)]),
      node('wardrobe_evan_mercer_oilskin', 'wardrobe', { name: 'Evan oilskin', at: block.cids,
        depends_on: ['character_evan_mercer'], wardrobe: { top: 'oilskin coat' } },
        [reference(ids.wardrobe_base), reference(ids.wardrobe_tagged, 'tagged')]),
      node('prop_brass_lantern', 'prop', { name: 'Brass lantern', at: block.cids },
        [reference(ids.prop_base), reference(ids.prop_tagged, 'tagged')]),
      node('location_harbour', 'location', { name: 'Harbour', at: block.cids },
        [reference(ids.location_base), reference(ids.location_tagged, 'tagged')]),
      node('dialogue_evan_mercer_warning', 'dialogue', { name: 'Warning', at: ['time_point_0002'], speaker: 'character_evan_mercer' },
        [], 'Hold the line!'),
    ],
  };
  const sources = {
    [ids.location_sheet]: [ids.location_tagged],
    [ids.cast_sheet]: [ids.wardrobe_tagged],
    [ids.prop_sheet]: [ids.prop_tagged],
  };
  const sheets = new Map(Object.entries(sources).map(([asset_id, source_asset_ids]) => [asset_id, {
    status: 'ready', mime_type: 'image/png', metadata: { derived_kind: 'ingredient_sheet', source_asset_ids },
  }]));
  const prepared_sheets = [
    { kind: 'props', asset_id: ids.prop_sheet },
    { kind: 'cast', asset_id: ids.cast_sheet },
    { kind: 'locations', asset_id: ids.location_sheet },
  ];
  const state = { prepared: [], generation_calls: [], capability_reads: [], context_reads: [] };
  const params = {
    type: 'object', required: ['model', 'prompt'], additionalProperties: true,
    properties: { model: { type: 'string' }, prompt: { type: 'string' },
      medias: { type: 'array', items: { type: 'object', required: ['role', 'value'],
        properties: { role: { type: 'string' }, value: { type: 'string' } }, additionalProperties: false } } },
  };
  const tools = ['generate_image', 'generate_video'].map(name => ({
    name, description: 'Fixture schema; generation is disabled',
    inputSchema: { type: 'object', required: ['params'], properties: { params }, additionalProperties: false },
  }));
  const project = { id: ids.project, revision: 1, story_revision: 1,
    manifest: { name: 'Crossing', scope: 'film', mediaStyle: 'live_clear' } };
  const ctx = {
    token: 'fixture_token', resource: 'https://fixture.invalid/mcp', identity: { owner: ids.owner },
    storyatom: { readWorkspaceMediaContext: async input => { state.context_reads.push(input); return mediaContext; } },
    ws: {
      gateway: async (action, input) => {
        assert.equal(input.project_id, ids.project);
        if (action === 'vault_read') return vault;
        if (action === 'project_state') return { stage: { stages: [{ id: 'story', status: 'completed' }] } };
        if (action === 'open_project') return project;
        if (action === 'media_capability') {
          state.capability_reads.push(input.asset_id);
          return sheets.get(input.asset_id) || { status: 'missing' };
        }
        assert.fail('Unexpected gateway action: ' + action);
      },
      readAll: async (project_id, path) => {
        assert.equal(project_id, ids.project);
        if (path === 'source_files/onboarding_config.json') return { content: JSON.stringify({ mediaStylePrefix: style }) };
        if (path === 'story/cut.json') return { content: JSON.stringify({ blocks: [block] }) };
        assert.fail('Unexpected document read: ' + path);
      },
    },
    providers: { session: async (_provider, owner, run) => {
      assert.equal(owner, ids.owner);
      return run({
        tools: async () => tools,
        call: async (...args) => { state.generation_calls.push(args); assert.fail('Paid provider call is forbidden in this test'); },
      });
    } },
    repo: { execution: async (_token, _resource, action, input) => {
      assert.equal(action, 'prepare', 'Only a frozen unapproved request may be written');
      state.prepared.push(input);
      return { id: randomUUID(), project_id: input.project_id, version: 1, state: 'prepared', spec: input.spec,
        manifest_hash: 'fixture_manifest_hash', source_current: true, outputs: [] };
    } },
  };
  const clip_input = { project_id: ids.project, workspace_id: ids.workspace, board_id, prepared_sheets };
  return { ids, ctx, state, vault, sheets, clip_input, mediaContext, block };
}

async function prepare(ctx, project_id, plan) {
  const { medias, item_key: _item_key, fallback_arguments: _fallback, ...request } = plan.prepare;
  return call(ctx, 'prepare_provider_job', {
    project_id, ...request, inputs: medias, association: plan.association,
    idempotency_key: 'prepare_samo_media_contract',
  });
}


test('SAMO 04 compiler fills the frozen six-slot template with exact authoritative source', () => {
  const { mediaContext, block } = fixture();
  const text = mediaContext.time_points.map(point => point.source_text);
  const prompt = compileVideoPrompt(mediaContext, block.cids);
  assert.equal(prompt, 'GENRE: maritime_thriller — Revelation and dread. One continuous shot sequence following the director board, frames 1→6. ' +
    '0–5 s: ' + text[0] + ' 5–10 s: ' + text[1] + ' 10–15 s: ' + text[2] + ' 15–20 s: ' + text[3] + ' 20–25 s: ' + text[4] + ' 25–30 s: ' + text[5]);
  assert.ok(prompt.includes('  Source words:\nEvan says, "Hold the line!"  '), 'Source whitespace, quote and source wording are unchanged');
  assert.doesNotMatch(prompt, /top.down|S01|anchoring|CAMERA:|START:|END:|PERFORMANCE:|violet stipple|Unauthoritative/);
});

test('SAMO compiler refuses partial boards, missing source/genre, duplicates and nonconsecutive order', () => {
  for (const failure of ['partial', 'source', 'genre', 'description', 'duplicate_board', 'duplicate_workspace', 'order']) {
    const { mediaContext, block } = fixture();
    if (failure === 'partial') block.cids.pop();
    if (failure === 'source') delete mediaContext.time_points[2].source_text;
    if (failure === 'genre') delete mediaContext.genre;
    if (failure === 'description') mediaContext.genre.description = '';
    if (failure === 'duplicate_board') block.cids[2] = block.cids[1];
    if (failure === 'duplicate_workspace') mediaContext.time_points.push(mediaContext.time_points[0]);
    if (failure === 'order') [block.cids[1], block.cids[2]] = [block.cids[2], block.cids[1]];
    assert.throws(() => compileVideoPrompt(mediaContext, block.cids), error => error.message === 'PLAN_REFUSED', failure);
  }
});

test('current public plan_clip refuses without the real Story Atom bridge and cannot accept model-authored source', async () => {
  const { ctx, state, clip_input } = fixture();
  delete ctx.storyatom;
  ctx.ws.gateway = async () => assert.fail('Missing bridge must refuse before reading legacy narrative');
  await assert.rejects(call(ctx, 'plan_clip', clip_input), error => error.message === 'PLAN_REFUSED'
    && error.details.missing.includes('readWorkspaceMediaContext'));
  assert.equal(publicTool('plan_clip').input.safeParse({ ...clip_input, mediaContext: {
    genre: { name: 'invented', description: 'invented' }, time_points: [],
  } }).success, false);
  assert.equal(publicTool('plan_clip').input.safeParse({ ...clip_input, direction: { camera_motion: 'invented' } }).success, false);
  assert.equal(publicTool('plan_clip').input.safeParse({ ...clip_input, shots: [] }).success, false);
  assert.deepEqual(state.prepared, []);
  assert.deepEqual(state.generation_calls, []);
});

test('trusted bridge fixture produces the frozen plan and exact four input order without paid calls', async () => {
  const { ids, ctx, state, clip_input, mediaContext, block } = fixture();
  const { data: planned } = await call(ctx, 'plan_clip', clip_input);
  const expected = [ids.director_board, ids.location_sheet, ids.cast_sheet, ids.prop_sheet];
  assert.deepEqual(state.context_reads, [{ project_id: ids.project, workspace_id: ids.workspace }]);
  assert.deepEqual(state.capability_reads, expected.slice(1));
  assert.deepEqual(planned.inputs.map(input => input.asset_id), expected);
  assert.deepEqual(planned.prepare.medias.map(input => input.asset_id), expected);
  assert.deepEqual(planned.sheets.map(sheet => sheet.kind), ['locations', 'cast', 'props']);
  assert.equal(planned.prompt, compileVideoPrompt(mediaContext, block.cids));
  assert.equal(planned.prepare.details, planned.prompt);
  assert.equal(planned.prepare.item_key, 'clip_board_001');
  assert.equal(planned.prepare.arguments.params.duration, 30);
  assert.equal(planned.prepare.arguments.params.generate_audio, true);
  assert.deepEqual(state.prepared, []);
  assert.deepEqual(state.generation_calls, []);
  // This is a future-bridge fixture, not a claim that legacy job storage accepts canonical Story Atom IDs.
  const { medias, item_key, ...request } = planned.prepare;
  assert.equal(publicTool('prepare_provider_job').input.safeParse({
    project_id: ids.project, ...request, inputs: medias, idempotency_key: 'samo_video_request',
  }).success, false, 'Legacy UUID project contract remains blocked pending the breaking storage migration');
});

test('video preparation unit preserves the frozen prompt without style; repository remains a fixture', async () => {
  const { ids, ctx, state, clip_input, vault } = fixture();
  vault.nodes[0].media = [];
  const { data: planned } = await call(ctx, 'plan_clip', clip_input);
  ctx.ws.readAll = async () => assert.fail('Video preparation must not load an image style document');
  const { medias, item_key: _itemKey, ...request } = planned.prepare;
  await prepareProviderJob(ctx, { project_id: ids.project, ...request, inputs: medias, idempotency_key: 'samo_video_unit_request' });
  const spec = state.prepared[0].spec;
  assert.equal(spec.style_prefix, '');
  assert.equal(spec.arguments.params.prompt, planned.prompt);
  assert.deepEqual(spec.arguments.params.medias.map(input => input.value), planned.inputs.map(input => input.asset_id));
  assert.equal(spec.cost.automatic_approval, false);
  assert.deepEqual(state.generation_calls, []);
});

test('trusted bridge fixture refuses scope mismatch, missing/duplicate/stale sheets and empty categories', async () => {
  for (const failure of ['scope', 'missing', 'duplicate', 'stale', 'empty_category', 'duration']) {
    const { ids, ctx, state, vault, sheets, clip_input, mediaContext, block } = fixture();
    if (failure === 'scope') mediaContext.workspace_id = 'workspace_different';
    if (failure === 'missing') clip_input.prepared_sheets = clip_input.prepared_sheets.slice(1);
    if (failure === 'duplicate') clip_input.prepared_sheets[0].asset_id = ids.cast_sheet;
    if (failure === 'stale') sheets.get(ids.prop_sheet).metadata.source_asset_ids = [ids.prop_base];
    if (failure === 'empty_category') vault.nodes = vault.nodes.filter(node => node.cid !== 'prop_brass_lantern');
    if (failure === 'duration') block.duration_ms = 10000;
    await assert.rejects(call(ctx, 'plan_clip', clip_input), error => error.message === 'PLAN_REFUSED', failure);
    assert.deepEqual(state.prepared, []);
    assert.deepEqual(state.generation_calls, []);
  }
});

test('clip plan and output wave share a code-owned canonical snake_case key', async () => {
  const { ids, ctx, clip_input } = fixture();
  const { data: planned } = await call(ctx, 'plan_clip', clip_input);
  const wave = await waveItems(ctx, ids.project, 'output');
  assert.equal(wave.items[0].key, planned.prepare.item_key);
  assert.match(wave.items[0].key, /^[a-z]+(?:_[a-z0-9]+)*$/);
  assert.equal(clipKey('board_0001'), 'clip_board_0001');
  assert.throws(() => clipKey('board:0001'), /PLAN_REFUSED/);
  assert.throws(() => clipKey('b_0001'), /PLAN_REFUSED/);
});

test('video exclusion preserves public image edit style and references on the legacy image path', async () => {
  const { ids, ctx, state } = fixture({ canonical: false });
  const { data: planned } = await call(ctx, 'plan_plate', {
    project_id: ids.project, target: 'wardrobe_evan_mercer_oilskin',
  });
  assert.deepEqual(planned.inputs.map(input => input.asset_id), [ids.character_base, ids.style_reference]);
  assert.ok(planned.prompt.startsWith(style));
  assert.match(planned.prompt, /STYLE REFERENCE/);
  await prepare(ctx, ids.project, planned);
  const spec = state.prepared[0].spec;
  assert.equal(spec.style_prefix, style);
  assert.equal(spec.arguments.params.prompt, planned.prompt);
  assert.deepEqual(spec.arguments.params.medias.map(input => input.value), [ids.character_base, ids.style_reference]);
  assert.deepEqual(state.generation_calls, []);
});
