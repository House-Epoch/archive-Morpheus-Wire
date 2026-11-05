import test from 'node:test';
import assert from 'node:assert/strict';
import { frameCast, prepareWaveItem } from '../src/core/tools/execution.js';
import { waveItems } from '../src/core/execution/waves.js';
import { PROCESS_VERSIONS } from '../src/core/execution/process-versions.js';
import { boardFramePrompt } from '../src/core/prompts/presets.js';

const PEOPLE = [{ node: 'character_ada', name: 'Ada Lovelace' }, { node: 'character_bo', name: 'BO' }, { node: 'character_cy', name: 'Cy' }];

test('a frame paints the people staged in its snapshot, whoever its time point names', () => {
  const legend = 'A001 = Table\nA002 = Ada Lovelace (person) — Blue coat.\nA003 = BO (person)';
  assert.deepEqual(frameCast(legend, PEOPLE, ['character_cy']), ['character_ada', 'character_bo']);
});

test('a frame whose legend names nobody it knows keeps its time point cast', () => {
  assert.deepEqual(frameCast('A001 = Table', PEOPLE, ['character_cy']), ['character_cy']);
  assert.deepEqual(frameCast('A001 = Stranger (person)', PEOPLE, ['character_cy']), ['character_cy']);
});

const current = PROCESS_VERSIONS.board_frame;
const older = links => ({
  owner: 'u', config: {},
  repo: { media: async (owner, action, p) => {
    if (action === 'node_links') return { links: links.filter(l => l.node === p.node) };
    if (action === 'link_of') return links.find(l => l.node === p.node && l.media_id === p.media_id) ?? null;
    return {};
  } },
  storyAtom: {
    staleSet: async () => [],
    workspaceNodes: async () => ({ nodes: [], time_points: [...new Set(links.filter(l => l.slot === 'storyboard_frame').map(l => l.node))] }),
    boardInputs: async () => ({ node: 'time_point_0001', time_points: [{ time_point: 'time_point_0001' }] }),
  },
});
const frame = (media_id, meta) => ({ node: 'time_point_0001', media_id, role: 'frame', slot: 'storyboard_frame', time_point: 'time_point_0001', is_stale: false, association_meta: { board_node: 'time_point_0001', ...meta } });

test('a frame whose picture was made on the current process is not offered as older', async () => {
  const links = [frame('media_frame', { grid_media_id: 'media_file' }), { node: 'time_point_0001', media_id: 'media_file', role: 'board', is_stale: false, association_meta: { made_with: current } }];
  assert.deepEqual((await waveItems(older(links), 'p', 'workspace_a', 'rebuild')).items, []);
});

test('a frame that carries the stamp itself is not offered as older', async () => {
  assert.deepEqual((await waveItems(older([frame('media_frame', { made_with: current })]), 'p', 'workspace_a', 'rebuild')).items, []);
});

test('a frame made before the stamps is still offered', async () => {
  const links = [frame('media_frame', { grid_media_id: 'media_file' }), { node: 'time_point_0001', media_id: 'media_file', role: 'board', is_stale: false, association_meta: {} }];
  assert.equal((await waveItems(older(links), 'p', 'workspace_a', 'rebuild')).items.length, 1);
});

test('a prop grid item of an approved wave cuts into the prop and each confirmed state, in order', async () => {
  const prepared = [];
  const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: { prompt: { type: 'string' }, model: { type: 'string' }, resolution: { type: 'string' }, thinking_level: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };
  const item = { key: 'prop_pole:prop_grid', kind: 'reference', node: 'prop_pole', slot: 'prop_grid', tool: 'generate_image', route: 'prop_grid', stage: 1, params: { model: 'nano_banana_2_1', resolution: '1k', thinking_level: 'high' }, credits: 1.5, output_key: 'workspace_a:prop_pole_prop_grid' };
  const ctx = {
    owner: 'u', config: { executionEnabled: true },
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) },
    repo: {
      wave: async () => ({ wave_id: 'wave_' + '1'.repeat(32), workspace_id: 'workspace_a', project_id: 'project_p', wave: 'references', state: 'approved', version: 1, items: [item], jobs: [] }),
      execution: async (owner, action, p) => { prepared.push(p); return { job_id: 'job_1', project_id: 'project_p', state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] }; },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: [{ node: 'prop_pole', media_id: 'media_' + 'b'.repeat(32), role: 'icon', slot: 'prop_base', is_stale: false }] };
        if (action === 'media_capability') return { status: 'ready', media_id: p.media_id };
        return {};
      },
    },
    storyAtom: { isDown: () => false, graphFields: async () => ({ prop_slice: { name: 'Pole' }, states: ['leaning', 'flyered'], state_nodes: ['state_pole_leaning', 'state_pole_flyered'] }) },
  };
  await prepareWaveItem(ctx, { project_id: 'project_p', wave_id: 'wave_' + '1'.repeat(32), item: 'prop_pole:prop_grid', idempotency_key: 'prepare-0001', provider: 'higgsfield' });
  assert.deepEqual(prepared[0].spec.dissect.cells.map(c => c.node), ['prop_pole', 'state_pole_leaning', 'state_pole_flyered']);
  assert.match(prepared[0].spec.arguments.params.prompt, /leaning/);
});

test('the frame prompt forbids readable lettering on signs and printed things', () => {
  const p = boardFramePrompt({ where: 'Room', legend: 'A001 = Neon sign', cast: false });
  assert.match(p, /No readable words or letters anywhere/);
  assert.match(p, /signs/);
});
