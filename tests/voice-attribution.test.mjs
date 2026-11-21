import test from 'node:test';
import assert from 'node:assert/strict';
import { runAdvisoryChecks, TWO_STEP_SYSTEM_PROMPT } from '../src/v2-comprehension/index.mjs';

const person = 'ent_01J00000000000000000000001';
const place = 'ent_01J00000000000000000000002';
const frozenBundle = { lexicon: { entities: [
  { entityId: person, canonicalName: 'lyra', entityClass: 'character' },
  { entityId: place, canonicalName: 'lucid_house', entityClass: 'location' },
] } };
const point = (tp_id, dialogue) => ({ tp_id, duration_seconds: 2, timeAnchorMode: 'opus_context', sequence_ref: 'tp_0001/1', dialogue });
const line = (speaker, utterance_ref, speaker_turn_ref, text) => ({ speaker_entity_id: speaker, utterance_ref, speaker_turn_ref,
  delivery_mode: 'physically_spoken', utterance_boundary: 'complete', speaker_turn_boundary: 'complete', text });

test('prompt distinguishes unvoiced source prose, utterances and conversational turns', () => {
  assert.ok(TWO_STEP_SYSTEM_PROMPT.includes('Ordinary descriptive prose is unvoiced'));
  assert.ok(TWO_STEP_SYSTEM_PROMPT.includes('A quote boundary, sentence boundary, silent action or TP/pool boundary alone does not create a new speaker turn'));
});

test('non-character speaker requires review while supported personification remains a retained nonblocking draft', () => {
  const points = [point('tp_0001', [line(place, 'tp_0001/1', 'tp_0001/1', 'The Lucid House was quiet.')])];
  const before = structuredClone(points);
  const report = runAdvisoryChecks({ projectId: 'p', frozenBundle, timePoints: points });
  assert.ok(report.notices.some(row => row.code === 'non_character_speaker_review'));
  assert.equal(report.blocking, false); assert.equal(report.autoRetryTriggered, false);
  assert.ok(report.notices.every(row => row.blocking === false && row.origin === 'checker'));
  assert.deepEqual(points, before);
});

test('consecutive utterances with split turn handles are advisory; one shared turn handle and separate utterances pass', () => {
  const points = [point('tp_0001', [line(person, 'tp_0001/1', 'tp_0001/1', 'Wait.')]),
    point('tp_0002', [line(person, 'tp_0002/1', 'tp_0002/1', 'Listen to me.')])];
  const report = runAdvisoryChecks({ projectId: 'p', frozenBundle, timePoints: points });
  const notice = report.notices.find(row => row.code === 'possible_fragmented_speaker_turn');
  assert.deepEqual(notice.tpIds, ['tp_0001','tp_0002']); assert.equal(notice.blocking, false);
  points[1].dialogue[0].speaker_turn_ref = 'tp_0001/1';
  assert.ok(!runAdvisoryChecks({ projectId: 'p', frozenBundle, timePoints: points }).notices.some(row => row.code === 'possible_fragmented_speaker_turn'));
});
