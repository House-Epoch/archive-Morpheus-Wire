import test from 'node:test';
import assert from 'node:assert/strict';
import { exposurePoints } from '../src/core/laya/clock.js';
import {
  dialogueSourceWindow, reconstructDialogueLines, proposeDialogueSpeakers,
} from '../src/core/laya/dialogue-review.js';

const words = Array.from({ length: 450 }, (_, i) => 'filler' + i);
words[12] = 'JULIE:';
for (let i = 14; i <= 30; i++) words[i] = 'speech' + i;
words[14] = '"Please';
words[30] = 'now!"';
words[405] = '"Please';
words[406] = 'now!"';
const source = Object.freeze({
  sourceId: 'julie-sample', revision: 'r1', text: words.join(' '),
});
const points = exposurePoints(source);
const fragment = (ordinal, start, end, extra = {}) => ({
  fragment_id: 'f_' + start, kind: 'dialogue', level: 6, label: 'speech-fragment',
  source_id: source.sourceId, source_revision: source.revision,
  point_id: points[ordinal].id, token_start: start, token_end: end,
  delivery: 'spoken', ...extra,
});
const captured = [
  fragment(0, 14, 15), fragment(1, 15, 30),
  fragment(2, 30, 31), fragment(27, 405, 407),
];

test('source review window is evidence-aligned without moving exposure points', () => {
  const w = dialogueSourceWindow(source, 14, 31, { windowTokens: 500 });
  assert.equal(w.source_id, source.sourceId);
  assert.equal(w.token_start, 0);
  assert.equal(w.token_end, 450);
  assert.equal(w.exact_evidence.token_start, 14);
  assert.equal(w.exact_evidence.token_end, 31);
  assert.equal(w.exact_evidence.text, words.slice(14, 31).join(' '));
  assert.ok(w.text.includes('JULIE:'));
  assert.throws(() => dialogueSourceWindow(source, 0, 2, { windowTokens: 0 }),
    /dialogue_window_invalid/);
  assert.throws(() => dialogueSourceWindow(source, 0, 2, { windowTokens: 1001 }),
    /dialogue_window_invalid/);
});

test('pass 1 reconstructs continuous T1-T3 exactly; T28 repetition remains separate', async () => {
  const originalObservations = structuredClone(captured);
  const seenWindows = [];
  const plan = await reconstructDialogueLines({
    source, points, observations: captured, windowTokens: 500,
    judgeContinuity: async ({ context, from, to }) => {
      seenWindows.push([context.token_start, context.token_end]);
      assert.equal(from.token_end, to.token_start);
      return { same_utterance: true, evidence: ['continuous source quotation'] };
    },
  });
  assert.equal(plan.continuity_decisions.length, 2);
  assert.deepEqual(plan.continuity_decisions.map(x => x.join_proposed), [true, true]);
  assert.equal(plan.lines.length, 2);
  assert.equal(plan.lines[0].text, words.slice(14, 31).join(' '));
  assert.deepEqual(plan.lines[0].point_ids, points.slice(0, 3).map(p => p.id));
  assert.deepEqual(plan.lines[0].original_fragment_ids, ['f_14', 'f_15', 'f_30']);
  assert.equal(plan.lines[0].char_start, source.text.indexOf(words[14]));
  assert.deepEqual([plan.lines[0].token_start, plan.lines[0].token_end], [14, 31]);
  assert.deepEqual([plan.lines[1].token_start, plan.lines[1].token_end], [405, 407]);
  assert.equal(plan.lines[1].text, '"Please now!"');
  assert.equal(plan.lines[0].speaker_id, null);
  assert.equal(plan.status, 'proposals_only');
  assert.deepEqual(captured, originalObservations);
  assert.equal(plan.original_point_ids.length, points.length);
  assert.deepEqual(seenWindows, [[0, 450], [0, 450]]);
});

test('abstentions and explicit breaks preserve fragments instead of joining', async () => {
  const plan = await reconstructDialogueLines({
    source, points, observations: captured,
    judgeContinuity: async () => ({ same_utterance: null }),
  });
  assert.equal(plan.lines.length, 4);
  assert.equal(plan.continuity_decisions.length, 2);
  assert.ok(plan.continuity_decisions.every(d => !d.join_proposed));
  const pair = [fragment(1, 15, 16, { cue_id: 'one' }),
    fragment(1, 16, 17, { cue_id: 'two' })];
  const samePoint = await reconstructDialogueLines({
    source, points, observations: pair,
    judgeContinuity: async () => { throw Error('must not consider an impossible join'); },
  });
  assert.equal(samePoint.lines.length, 2);
  assert.equal(samePoint.continuity_decisions.length, 0);
});

test('unsubstantiated join decisions fail rather than silently assembling speech', async () => {
  await assert.rejects(reconstructDialogueLines({
    source, points, observations: captured.slice(0, 2),
    judgeContinuity: async () => ({ same_utterance: true }),
  }), /dialogue_join_decision_invalid/);
  await assert.rejects(reconstructDialogueLines({
    source, points, observations: [{ ...captured[0], source_revision: 'wrong' }],
    judgeContinuity: async () => null,
  }), /dialogue_evidence_invalid/);
});

test('pass 2 proposes only speakers already in the standing graph, never a write', async () => {
  const { lines } = await reconstructDialogueLines({
    source, points, observations: captured,
    judgeContinuity: async () =>
      ({ same_utterance: true, evidence: ['same quoted source line'] }),
  });
  const standingGraph = Object.freeze({
    characters: Object.freeze([
      Object.freeze({ cid: 'character_julie', label: 'Julie' }),
      Object.freeze({ cid: 'character_ben', label: 'Ben' }),
    ]),
  });
  const result = await proposeDialogueSpeakers({
    source, lines, standingGraph,
    chooseSpeaker: async ({ line, context, characters }) => {
      assert.deepEqual(characters.map(c => c.id), ['character_julie', 'character_ben']);
      assert.ok(context.text.includes(line.text),
        'the local review window must contain this line, not a distant cue');
      if (line.token_start < 40) assert.ok(context.text.includes('JULIE:'));
      return line.token_start < 40
        ? { speaker_id: 'character_julie', confidence: 0.83 }
        : { speaker_id: 'invented_character', confidence: 0.99 };
    },
  });
  assert.equal(result.length, 2);
  assert.equal(result[0].speaker_candidate_id, 'character_julie');
  assert.equal(result[0].status, 'speaker_proposed');
  assert.equal(result[1].speaker_candidate_id, null);
  assert.equal(result[1].status, 'speaker_unresolved');
  assert.ok(result.every(r => !r.canonical_write_eligible &&
    r.canonical_time_point_id === null));
  assert.deepEqual(standingGraph.characters.map(c => c.cid),
    ['character_julie', 'character_ben']);
});

test('speaker attribution leaves unknowns unresolved and rejects invalid confidences', async () => {
  const plan = await reconstructDialogueLines({
    source, points, observations: captured.slice(0, 1),
    judgeContinuity: async () => null,
  });
  const args = { source, lines: plan.lines,
    standingGraph: { characters: [] } };
  const pending = await proposeDialogueSpeakers({
    ...args, chooseSpeaker: async () => null,
  });
  assert.equal(pending[0].status, 'speaker_unresolved');
  await assert.rejects(proposeDialogueSpeakers({
    ...args, chooseSpeaker: async () => ({ confidence: 12 }),
  }), /dialogue_speaker_decision_invalid/);
});

test('default 250-token context stays within the source envelope without moving evidence', () => {
  const context = dialogueSourceWindow(source, 14, 31);
  assert.equal(context.token_end - context.token_start, 250);
  assert.deepEqual([context.exact_evidence.token_start, context.exact_evidence.token_end], [14, 31]);
  assert.equal(context.exact_evidence.text, words.slice(14, 31).join(' '));
  assert.equal(points[0].token_end, 15);
});
