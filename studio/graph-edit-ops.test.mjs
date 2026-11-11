import test from 'node:test';
import assert from 'node:assert/strict';
import { OPS, graphEdit } from './graph-edit-mcp.mjs';

// Copy-test parity (audit #6): Story Atom's GRAPH_OPS (service/sa/graph-ops.mjs) is the source list. The two
// repos never import each other, so this literal is the tripwire: adding an op in Story Atom without adding it
// here (and to the graph-edit skill steps) fails this test until both sides agree again.
const STORY_ATOM_GRAPH_OPS = ['rename', 'fold', 'nest', 'link', 'unlink', 'retire', 'move', 'place', 'alias', 'unalias', 'persona', 'unpersona'];

test('graph-edit OPS match Story Atom GRAPH_OPS exactly', () => {
  assert.deepEqual([...OPS], STORY_ATOM_GRAPH_OPS);
});

function fakeCtx() {
  const calls = [];
  return {
    calls,
    ctx: {
      project: 'project_persona',
      person: { id: 'u1' },
      activeBuild: async () => null,
      sa: async (name, args) => { calls.push([name, args]); return { structuredContent: { done: ['ok'], not_done: [] } }; },
    },
  };
}

test('persona op reaches story_atom_change with its physical, revealed_at and time_points intact', async () => {
  const { ctx, calls } = fakeCtx();
  const out = await graphEdit({ ctx, op: 'persona', node: 'character_lamplighter', target: 'character_mara', physical: 'same_body', revealed_at: 'time_point_0009', time_points: ['time_point_0003'] });
  assert.deepEqual(out.done, ['ok']);
  assert.deepEqual(calls, [['story_atom_change', {
    project_id: 'project_persona', op: 'persona', node: 'character_lamplighter', target: 'character_mara',
    physical: 'same_body', revealed_at: 'time_point_0009', time_points: ['time_point_0003'], confirm: undefined,
  }]]);
});

test('unpersona op reaches story_atom_change with its node', async () => {
  const { ctx, calls } = fakeCtx();
  await graphEdit({ ctx, op: 'unpersona', node: 'character_lamplighter' });
  assert.deepEqual(calls, [['story_atom_change', { project_id: 'project_persona', op: 'unpersona', node: 'character_lamplighter', confirm: undefined }]]);
});
