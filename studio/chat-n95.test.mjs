// N95 (loop 48, lead ruling 1): a started step's inner question is not asked when the reply being written already states its answer
// ("We will start with Julie" answers "Who should we picture first?"); the reply moves on to the next gap (L32-B3).
import test from 'node:test';
import assert from 'node:assert/strict';
import { fallbackQuestion } from './chat.mjs';

const A = content => ({ role: 'assistant', content, at: '2026-10-26T18:00:00.000Z' });
const U = content => ({ role: 'user', content, at: '2026-10-26T18:00:01.000Z' });
const SCRIPT = 'INT. LIGHTHOUSE - NIGHT\n';
const lighthouse = { name: 'Lighthouse', fields: { look: 'peeling white paint, salt-stained windows', lighting: 'warm lamp' }, kind: 'place' };
const evan = { name: 'Evan', fields: { role: 'lead', look: 'tall, dark coat' }, kind: 'cast' };
const julie = { name: 'Julie', fields: { role: 'lead', age: 'seventeen', look: 'braid' }, kind: 'cast' };
const held = [lighthouse, { ...evan, fields: { role: 'lead' } }, julie];

test('N95 L32-B3: the started cast step does not ask "Who should we picture first?" when the reply already starts with a named character', () => {
  // Evan has no look yet, so the cast is open; the reply states the answer to its inner question ("We will start with Julie").
  const entries = [A('Who should we picture first, Evan or Julie?'), A('Shall we pin down how each main character looks next?'), U('Yes, go ahead.')];
  const q = fallbackQuestion({ making: 'storyboard', held, entries, script: SCRIPT, started: 'cast_looks', finished: true, complete: true, stated: 'We will start with **Julie**, seventeen, on the cliff road at dawn.' });
  assert.notEqual(q, 'Who should we picture first, Evan or Julie?');
  assert.doesNotMatch(q, /who should we picture first/i);
});

test('N95 L32-B3: without a stated answer the started step still asks its inner question', () => {
  const entries = [A('Who should we picture first, Evan or Julie?'), A('Shall we pin down how each main character looks next?'), U('Yes, go ahead.')];
  const q = fallbackQuestion({ making: 'storyboard', held, entries, script: SCRIPT, started: 'cast_looks', finished: true, complete: true, stated: 'Got it.' });
  assert.equal(q, 'Who should we picture first, Evan or Julie?');
});
