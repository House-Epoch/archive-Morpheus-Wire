import test from 'node:test';
import assert from 'node:assert/strict';
import { exposurePoints } from '../src/core/laya/clock.js';
import { proposeDialogueContinuations } from '../src/core/laya/dialogue.js';

const source = { sourceId: 'julie-script', revision: 'r1',
  text: Array.from({ length: 450 }, () => 'yay').join(' ') };
const points = exposurePoints(source);
const fragment = (ordinal, start, end, extra = {}) => ({
  kind: 'dialogue', level: 6, label: 'yay', source_id: 'julie-script',
  source_revision: 'r1', point_id: points[ordinal].id,
  token_start: start, token_end: end, ...extra,
});

test('adjacent Time points offer review proposals; distant repeated words do not', () => {
  const dialogue = [
    fragment(0, 14, 15), fragment(1, 15, 30), fragment(2, 30, 31),
    fragment(27, 405, 406),
  ];
  const original = structuredClone(dialogue);
  const proposals = proposeDialogueContinuations(dialogue, points);
  assert.equal(proposals.length, 2);
  assert.deepEqual(proposals.map(p => p.temporal_gap), [1, 1]);
  assert.deepEqual(proposals.map(p => p.evidence), [
    [points[0].id, points[1].id],
    [points[1].id, points[2].id],
  ]);
  assert.ok(proposals.every(p => p.op === 'needs_review' && p.confidence_status === 'unresolved'));
  assert.deepEqual(dialogue, original); // no source rewrite, speaker invention or silent merging
  assert.equal(points.length, 30);
});

test('distance alone is insufficient: intervening text, speaker, type and boundaries block guesses', () => {
  const pairs = [
    [fragment(0, 14, 15), fragment(1, 16, 17)], // text gap
    [fragment(0, 14, 15, { speaker: 'julie' }), fragment(1, 15, 16, { speaker: 'ben' })],
    [fragment(0, 14, 15, { delivery: 'spoken' }), fragment(1, 15, 16, { delivery: 'written' })],
    [fragment(0, 14, 15, { ends_utterance: true }), fragment(1, 15, 16)],
    [fragment(0, 14, 15, { cue_id: 'A' }), fragment(1, 15, 16, { cue_id: 'B' })],
    [fragment(0, 14, 15, { delivery: 'spoken' }), fragment(1, 15, 16, { starts_utterance: true })],
  ];
  for (const pair of pairs) assert.equal(proposeDialogueContinuations(pair, points).length, 0);
});

test('two distinct utterances inside one Time point stay distinct absent a shared cue', () => {
  const a = fragment(1, 15, 16), b = fragment(1, 16, 17);
  assert.equal(proposeDialogueContinuations([a, b], points).length, 0);
  assert.equal(proposeDialogueContinuations([
    { ...a, cue_id: 'same-speech' }, { ...b, cue_id: 'same-speech' },
  ], points).length, 1);
});

test('dialogue may be captured without speaker, but every proposal retains exact source pointers', () => {
  const a = fragment(0, 14, 15, { delivery: 'spoken' });
  const b = fragment(1, 15, 16, { delivery: 'spoken' });
  const [proposal] = proposeDialogueContinuations([a, b], points);
  assert.deepEqual(proposal.source_token_spans, [[14, 15], [15, 16]]);
  assert.equal(proposal.source_id, 'julie-script');
  assert.equal(proposal.source_revision, 'r1');
  assert.ok(!('speaker' in proposal));
  assert.throws(() => proposeDialogueContinuations([
    a, { ...b, source_revision: 'different' },
  ], points), /dialogue_fragment_invalid/);
});
