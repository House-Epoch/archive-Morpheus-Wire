import test from 'node:test';
import assert from 'node:assert/strict';
import { waveJobKey } from '../src/core/execution/jobs.js';

// One wave item, one frozen spec, one key - whoever prepares it (approval, Studio, an agent by hand, the queue).
// The SQL prepare then returns the existing job instead of admitting a duplicate for the same output.
const WAVE = 'wave_' + 'a'.repeat(32);
const spec = { route: 'cast_turnaround', arguments: { params: { prompt: 'Julie' } }, inputs: [{ role: 'image_references', media_id: 'media_' + 'b'.repeat(32) }] };

test('waveJobKey: deterministic per wave, item and frozen spec; a changed spec gets a new key', () => {
  const a = waveJobKey(WAVE, 'character_julie:cast_turnaround', spec);
  const b = waveJobKey(WAVE, 'character_julie:cast_turnaround', structuredClone(spec));
  assert.equal(a, b, 'same request, same key, whoever calls');
  assert.ok(a.startsWith('prep_'), a);
  assert.ok(a.length <= 100, a);
  const changed = waveJobKey(WAVE, 'character_julie:cast_turnaround', { ...spec, arguments: { params: { prompt: 'Julie, older' } } });
  assert.notEqual(changed, a, 'a different frozen spec is a new request, never a same-key conflict');
  const otherItem = waveJobKey(WAVE, 'character_evan:cast_turnaround', spec);
  assert.notEqual(otherItem, a, 'items never share a key');
});

test('waveJobKey: object key order in the spec does not change the key', () => {
  const reordered = { inputs: spec.inputs, arguments: spec.arguments, route: spec.route };
  assert.equal(waveJobKey(WAVE, 'character_julie:cast_turnaround', reordered), waveJobKey(WAVE, 'character_julie:cast_turnaround', spec));
});
