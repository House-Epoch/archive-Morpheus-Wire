import { test } from 'node:test';
import assert from 'node:assert/strict';
import { index, atTime } from '../src/core/vault/query.js';

test('time spine deterministically resolves cast, exact dialogue and actor movement', () => {
  const vault = { nodes: [
    { cid: 'span_main', type: 'span', fields: { root: true } },
    { cid: 'point_0001', type: 'point', fields: { during: ['span_main'] } },
    { cid: 'character_julie', type: 'character', fields: { at: ['point_0001'] } },
    { cid: 'dialogue_julie_0001', type: 'dialogue', body: "Don't open that door",
      fields: { at: ['point_0001'], depends_on: ['character_julie'], speaker: 'character_julie', sequence: 1 } },
    { cid: 'movement_julie_0001', type: 'movement', body: "Reaches for his hand",
      fields: { at: ['point_0001'], depends_on: ['character_julie'], actor: 'character_julie', sequence: 2 } },
  ], edges: [] };
  const result = atTime(index(vault), 'point_0001', { entity: 'character_julie', budget: 10000 });
  assert.deepEqual(result.spine.cast, ['character_julie']);
  assert.deepEqual(result.spine.dialogue.map(x => x.id), ['dialogue_julie_0001']);
  assert.deepEqual(result.spine.movement.map(x => x.id), ['movement_julie_0001']);
  assert.equal(result.spine.dialogue[0].text, "Don't open that door");
  assert.equal(result.spine.complete, true);
  assert.ok(result.notes.some(n => n.id === 'movement_julie_0001'));
});
