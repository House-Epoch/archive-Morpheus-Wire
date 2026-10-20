import test from 'node:test';
import assert from 'node:assert/strict';
import { submitForm } from '../../service/sa/forms.mjs';
import { dependentsOf, propagateStale, clearStale, staleSet } from '../../service/sa/stale.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

// character_evan <- goal_escape <- (nothing)
// character_evan <- arc_evan_turns (also <- narrative_heist) <- progression_step_one
// character_julie is unrelated; location_bar is a sibling parent of action_evan_pours
async function storyGraph() {
  const ctx = await projectWithTimePoints(4);
  const { store, project_id } = ctx;
  const put = (kind, entries) => submitForm(store, { project_id, kind, entries });
  await put('characters', [{ name: 'Evan', time_points: ['time_point_0001'] }, { name: 'Julie', time_points: ['time_point_0004'] }]);
  await put('locations', [{ name: 'Bar', time_points: ['time_point_0001'] }]);
  await put('narratives', [{ name: 'Heist', time_points: ['time_point_0002'] }]);
  await put('goals', [{ name: 'Escape', born_from: ['character_evan'], time_points: ['time_point_0002'] }]);
  await put('arcs', [{ name: 'Evan turns', born_from: ['character_evan', 'narrative_heist'], time_points: ['time_point_0003'] }]);
  await put('progression', [{ name: 'Step one', born_from: ['arc_evan_turns'], time_points: ['time_point_0003'] }]);
  await put('action', [{ name: 'Evan pours', born_from: ['character_evan', 'location_bar'], time_points: ['time_point_0001'] }]);
  await put('relationships', [{ name: 'Julie and Evan', from: 'character_julie', to: 'character_evan', time_points: ['time_point_0004'] }]);
  return ctx;
}

test('stale follows born_from only, upward (to dependents), transitively', async () => {
  const { store, project_id } = await storyGraph();
  assert.deepEqual(await dependentsOf(store, project_id, 'character_evan'), ['goal_escape', 'arc_evan_turns', 'action_evan_pours', 'progression_step_one']);
  assert.deepEqual(await dependentsOf(store, project_id, 'narrative_heist'), ['arc_evan_turns', 'progression_step_one']);
  // the relationship references Evan in a field, not via born_from: it is not stale
  assert.ok(!(await dependentsOf(store, project_id, 'character_evan')).includes('relationship_julie_and_evan'));
  // parents and siblings never go stale
  assert.deepEqual(await dependentsOf(store, project_id, 'progression_step_one'), []);
});

test('propagateStale marks dependents with the reason and source; clearStale clears', async () => {
  const { store, project_id } = await storyGraph();
  const ids = await propagateStale(store, project_id, 'narrative_heist', 'thread rewritten');
  assert.deepEqual(ids, ['arc_evan_turns', 'progression_step_one']);
  const arc = await store.get('sa_nodes', { project_id, id: 'arc_evan_turns' });
  assert.equal(arc.stale, true); assert.equal(arc.stale_from, 'narrative_heist'); assert.match(arc.stale_reason, /thread rewritten/);
  assert.equal((await store.get('sa_nodes', { project_id, id: 'character_evan' })).stale, false);
  assert.equal((await store.get('sa_nodes', { project_id, id: 'narrative_heist' })).stale, false);
  await clearStale(store, project_id, 'arc_evan_turns');
  assert.equal((await store.get('sa_nodes', { project_id, id: 'arc_evan_turns' })).stale, false);
});

test('a successful node update (editor hair change) makes its dependents stale; versions untouched on them', async () => {
  const { store, project_id } = await storyGraph();
  const r = await submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan', expected_version: 1, appearance: 'red hair' }] });
  assert.deepEqual(r.written[0].stale, ['goal_escape', 'arc_evan_turns', 'action_evan_pours', 'progression_step_one']);
  const goal = await store.get('sa_nodes', { project_id, id: 'goal_escape' });
  assert.equal(goal.stale, true); assert.equal(goal.version, 1);
});

test('stale_set is scoped to the workspace time points', async () => {
  const { store, project_id } = await storyGraph();
  await store.insert('sa_workspaces', { project_id, id: 'workspace_trailer', name: 'Trailer', output: 'trailer', time_points: ['time_point_0003', 'time_point_0001'], media: {} });
  await propagateStale(store, project_id, 'character_evan');
  assert.deepEqual((await staleSet(store, project_id, 'workspace_trailer')).map(s => s.node), ['action_evan_pours', 'arc_evan_turns', 'progression_step_one']);
  assert.deepEqual(Object.keys((await staleSet(store, project_id, 'workspace_trailer'))[0]), ['node', 'media_id', 'reason']);
  await assert.rejects(staleSet(store, project_id, 'workspace_missing'), /NO_SUCH_WORKSPACE/);
});
