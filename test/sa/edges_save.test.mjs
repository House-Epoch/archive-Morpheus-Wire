// Base-vs-head equality for a save that writes parent links: the saved nodes, edges (resolved and pending) and flags of
// edges_save_scenario.mjs are compared with edges_save.golden.json, which was captured from the base tree (d604034, before
// the w5b speed work) with the same scenario. Both stores must match it.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { edgesScenario, EDGE_SCENARIO_ROWS } from './edges_save_scenario.mjs';

const golden = JSON.parse(readFileSync(new URL('./edges_save.golden.json', import.meta.url), 'utf8'));

test('the golden has the parent links the scenario is meant to save (resolved and pending edges)', () => {
  const edges = golden.memory.sa_edges;
  assert.equal(edges.length, EDGE_SCENARIO_ROWS - 1);
  assert.equal(edges.filter(e => e.status === 'pending').length, 1);
  assert.equal(edges.filter(e => e.status === 'resolved').length, EDGE_SCENARIO_ROWS - 2);
});

for (const commit of [false, true]) {
  test(`a save with parent links writes the same nodes, edges and flags as the base (${commit ? 'commit store' : 'memory store'})`, async () => {
    const got = await edgesScenario({ commit });
    assert.deepEqual(got.sa_edges, golden[commit ? 'commit' : 'memory'].sa_edges, 'edges');
    assert.deepEqual(got.sa_nodes, golden[commit ? 'commit' : 'memory'].sa_nodes, 'nodes');
    assert.deepEqual(got.sa_flags, golden[commit ? 'commit' : 'memory'].sa_flags, 'flags');
  });
}
