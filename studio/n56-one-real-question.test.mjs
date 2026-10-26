// N56: one real question, at the end. A masked question (a "?" swapped for ".") is dropped, not kept as a statement; the last question is
// asked last; no made-up "just as you said"; no unbacked detail save from a stray earlier word; a storyboard question waits for the open gaps.
// Texts are the exact replies of the nd-22 run (runs/nd-22.md).
import test from 'node:test';
import assert from 'node:assert/strict';
import { MAKING_QUESTION, dropMadeUpAttribution, localQuestion, runChatTurn, unbackedSave } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n56_one_question';
const U = 'u56';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
// One model reply with no tool call, guarded by the question rules.
const replyWith = async (text, { person: said = 'Here is my script, build it.' } = {}) => {
  const store = createMemoryStore();
  let skew = 0;
  await runChatTurn({
    person, project: P, text: said, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0],
    toolWaitMs: 200, clock: () => Date.now() + skew, log: () => undefined,
    record: async () => undefined, callModel: async () => ({ text, calls: [], usage: {} }),
  });
  const all = await store.readChat(U, P);
  const at = all.findIndex(e => e.role === 'user');
  // N83: a part a canonical part supersedes is not shown (transcript() hides it), so it is left out here too.
  const superseded = new Set(all.flatMap(e => e.supersedes ?? []));
  return all.slice(at + 1).filter(e => e.role === 'assistant' && e.content?.trim() && !superseded.has(e.id)).map(e => e.content).join('\n');
};

// nd-22 turn 1 (B1): two questions, the first one masked to a statement. The model's reply had a "?" after "uncanny".
test('N56 B1: the masked first question is dropped, not kept as a statement; the last question stays last', async () => {
  const raw = 'Is this a quiet coastal mystery, or something colder and more uncanny? Which place should we picture first?';
  const out = localQuestion(raw, 'What should the opening moment feel like?');
  assert.ok(!/Is this a quiet coastal/.test(out), out);
  assert.equal(out, 'Which place should we picture first?', out);
  const stored = await replyWith(raw);
  assert.ok(!/Is this a quiet coastal/.test(stored), stored);
  assert.ok(stored.endsWith('Which place should we picture first?'), stored);
});

// nd-22 turn 3 (B3): "What is she wearing on the bike." was a question that lost its "?".
test('N56 B3: a question written as a statement after a swap is dropped; the last question is kept', async () => {
  const raw = 'That look isn\'t saved yet. Grainy 90s film, cold blue, a quiet mystery with dread underneath.\nWhat is she wearing on the bike? Which place matters most to the story?';
  const stored = await replyWith(raw);
  assert.ok(!/What is she wearing/.test(stored), stored);
  assert.ok(stored.endsWith('Which place matters most to the story?'), stored);
  assert.equal((stored.match(/\?/g) ?? []).length, 1, stored);
});

// nd-22 turn 4 (B4): the masked question is "What is she wearing while she mends the net."
test('N56 B4: the second question is dropped and the last question is asked', async () => {
  const raw = '**Aunt Mary** is grey-haired and sharp at the kitchen table. What is she wearing while she mends the net? What should the opening moment feel like?';
  const stored = await replyWith(raw);
  assert.ok(!/What is she wearing/.test(stored), stored);
  // One question, last. Which question it is follows the existing opening-question rule (a cast question may take its place).
  assert.equal((stored.match(/\?/g) ?? []).length, 1, stored);
  assert.ok(stored.endsWith('?'), stored);
});

// nd-22 turn 12 (A12): the only question sits mid-reply and is generic; it moves to the end, after the statements.
test('N56 A12: the only question moves to the end of the reply, after the statements', async () => {
  const raw = 'The look still isn’t saved. \nAnything you want to change before we go on?\nThe look and who we picture first are not saved yet. I would start with **Evan**, the tired man in the rumpled coat.';
  const stored = await replyWith(raw);
  // N83 (ruling 3): no Verifying step has run in this chat, so the change gate is not kept; the picker's question ends the reply.
  assert.ok(!stored.includes('Anything you want to change'), stored);
  assert.ok(stored.endsWith('?'), stored);
  assert.ok(stored.indexOf('I would start with **Evan**') < stored.lastIndexOf('?'), stored);
  assert.equal((stored.match(/\?/g) ?? []).length, 1, stored);
});

// nd-22 turn 11 (B11): "**Old lighthouse** is set as an outside view" with no write in the turn. The earlier save has "cold" (it contains "old").
test('N56 B11: a new detail with no landed write that carries it is not backed by a stray word of an earlier save', () => {
  const sentence = '**Old lighthouse** is set as an outside view: peeling white paint, salt-stained windows, fog pressing in, and one warm lamp inside.';
  const earlier = ['{"text":"grainy 90s film, cold blue, dread under a quiet mystery"}'];
  assert.equal(unbackedSave(sentence, { wrote: false, earlier }), true);
  // Control: a landed save that carries the detail words backs the sentence.
  const carried = ['{"text":"old lighthouse: outside view, peeling white paint, salt-stained windows, fog pressing in, one warm lamp inside"}'];
  assert.equal(unbackedSave(sentence, { wrote: false, earlier: carried }), false);
});

// nd-22 turn 16 (B16): "Save it again, just as you said" (an option) with no re-save asked for by the person.
test('N56 B16: a made-up "just as you said" is dropped; the sentence stays', () => {
  const raw = 'Julie is seventeen, thin, dark hair in a wet ponytail, yellow raincoat over a grey hoodie.\n- Save it again, just as you said\n- Change something first';
  const said = 'Julie is seventeen, thin, dark hair in a wet ponytail, and a yellow raincoat over a grey hoodie.';
  const out = dropMadeUpAttribution(raw, said);
  assert.ok(!/just as you said/.test(out), out);
  assert.ok(out.includes('- Save it again\n'), out);
  // Control: the person did ask to save it again, so the attribution is backed and kept.
  const backed = dropMadeUpAttribution(raw, 'Please save it again, the raincoat and the hoodie.');
  assert.ok(backed.includes('just as you said'), backed);
});

// nd-22 turn 6 (A6): "Shall we start the storyboard with the opening scene?" while the look and Evan are not on the page and the places are not opened.
test('N56 A6: a storyboard question is replaced by the earliest open gap while the reply shows the look not saved', async () => {
  const raw = 'Nothing was noted for your story, not saved yet this turn. The grainy 90s look and **Evan** as a tired man in his thirties in a rumpled coat are not on the page yet, and the places were not opened.\nShall we start the storyboard with the opening scene?';
  const stored = await replyWith(raw);
  assert.ok(!/Shall we start the storyboard/.test(stored), stored);
  // No making is set in a new chat, so the form is the earliest gap.
  assert.ok(stored.endsWith(MAKING_QUESTION), stored);
});

// nd-22 turn 15 (B14): the reply says the chosen form is not saved, and asks to start the storyboard.
test('N56 B14: a storyboard question is replaced while the reply says the form is not saved yet', async () => {
  const raw = 'A storyboard is what you chose, but that choice is not saved yet.\nShall we start the storyboard with the opening scene?';
  const stored = await replyWith(raw);
  assert.ok(!/Shall we start the storyboard/.test(stored), stored);
  assert.ok(stored.endsWith(MAKING_QUESTION), stored);
});
