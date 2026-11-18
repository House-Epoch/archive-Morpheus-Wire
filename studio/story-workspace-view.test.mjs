import test from 'node:test';
import assert from 'node:assert/strict';
import { buildStoryGraph } from './story-workspace-view.mjs';

const project = () => ({
  project_id: 'project_t',
  name: 'T',
  story: {
    characters: [{ entityId: 'ent_mara', name: 'Mara' }, { entityId: 'ent_eli', name: 'Eli' }],
    locations: [{ entityId: 'ent_pier', name: 'North Pier' }],
    props: [],
    timePoints: [
      {
        tp_id: 'tp_1', label: 'Pier', duration_seconds: 5, duration_source: 'user_edit', timeAnchorMode: 'opus_context',
        action_summary: 'Mara walks.', location_entity_id: 'ent_pier',
        dialogue: [{ speaker: 'Mara', text: 'The boat is late.' }],
        relationships: [{ subject_entity_id: 'ent_mara', predicate: 'sister_of', object_entity_id: 'ent_eli' }],
      },
      { tp_id: 'tp_2', label: 'Door', duration_seconds: 4, dialogue: [{ speaker_entity_id: 'ent_eli', speaker: 'Eli', text: 'Late again.' }] },
    ],
  },
});

const has = (g, source, kind, target) => g.edges.some(e => e.source === source && e.kind === kind && e.target === target);

test('a line is linked to its speaker, by id or by the character’s exact name', () => {
  const g = buildStoryGraph(project());
  assert.ok(has(g, 'tp_1/dialogue/1', 'speaker', 'ent_mara'));
  assert.ok(has(g, 'tp_2/dialogue/1', 'speaker', 'ent_eli'));
  assert.ok(has(g, 'ent_mara', 'time_point', 'tp_1'));
  assert.equal(g.nodes.find(n => n.id === 'tp_1/dialogue/1').props.speaker_entity_id, 'ent_mara');
});

test('relationships the story states are drawn between the two entities', () => {
  const g = buildStoryGraph(project());
  assert.ok(has(g, 'ent_mara', 'sister_of', 'ent_eli'));
});

test('time points carry their time anchor: start, end, duration and its source', () => {
  const g = buildStoryGraph(project());
  assert.deepEqual(g.timepoints[0].props, { start: 0, end: 5, duration_seconds: 5, duration_source: 'user_edit', timeAnchorMode: 'opus_context' });
  assert.equal(g.timepoints[1].props.start, 5);
  assert.equal(g.timepoints[1].props.end, 9);
});

test('no duplicate edges', () => {
  const g = buildStoryGraph(project());
  const keys = g.edges.map(e => [e.source, e.target, e.kind].join('|'));
  assert.equal(new Set(keys).size, keys.length);
});
