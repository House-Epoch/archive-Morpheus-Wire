// Nik (2026-10-24, pronouns vs names): a pronoun or vague mention is never a cast node; it is a mention on its time point.
import test from 'node:test';
import assert from 'node:assert/strict';
import { castMention } from './schema.mjs';
import { tpMentions, resolvedLine } from './mentions.mjs';
import { stage1Forms } from '../pregraph.mjs';

test('castMention: pronouns and vague person mentions are mentions; names and short roles are cast', () => {
  for (const m of ['he', 'She', 'they', 'him', 'her', 'his', 'the man', 'The Woman', 'a man', 'someone', 'an older woman', 'the young man', 'THE MAN', 'people'])
    assert.equal(castMention(m), true, m);
  for (const n of ['Mr. Grant', 'Julie', 'his girlfriend', 'the bartender', 'Commander Zhao', 'JULIE', 'an adult business owner', 'Officer Diaz'])
    assert.equal(castMention(n), false, n);
});

test('stage1Forms: a pronoun character is not cast, it is a mention on the time point; the named character stays', () => {
  const tp = 'time_point_0633';
  const f = stage1Forms({ characters: [{ name: 'He' }, { name: 'Mr. Grant' }, { name: 'his girlfriend' }], mentions: ['the man'], action: 'He texts' }, tp);
  assert.deepEqual(f.characters.map(c => c.name), ['Mr. Grant', 'his girlfriend']);
  const entry = f.time_point.find(e => e.cast);
  assert.deepEqual(entry.cast, ['Mr. Grant', 'his girlfriend']);
  assert.deepEqual(entry.mentions, ['the man', 'He']);
});

test('tpMentions: reads the mentions line of a time point notes node and its resolutions', () => {
  const tp = 'time_point_0633', note = { id: 'information_tp_notes', kind: 'information', name: `${tp} notes`,
    fields: { notes: ['mentions: ["he","the man"]', resolvedLine('he', 'Mr. Grant', 'character_mr_grant', 'Mr. Grant said he would')].join('\n') } };
  const g = { tpIdx: new Map([[tp, 0]]), byKind: k => (k === 'information' ? [note] : []) };
  const list = tpMentions(g);
  assert.deepEqual(list.map(m => [m.text, m.resolved]), [['he', true], ['the man', false]]);
  assert.equal(list[1].notes_node, 'information_tp_notes');
  assert.match(list[1].node, /^mention:time_point_0633:the man$/);
});
