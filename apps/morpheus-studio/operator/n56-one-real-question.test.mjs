// N56: one real question, at the end. A masked question (a "?" swapped for ".") is dropped, not kept as a statement; the last question is
// asked last; no made-up "just as you said"; no unbacked detail save from a stray earlier word; a storyboard question waits for the open gaps.
// Texts are the exact replies of the nd-22 run (runs/nd-22.md).
import test from 'node:test';
import assert from 'node:assert/strict';
import { MAKING_QUESTION, dropMadeUpAttribution, runChatTurn, unbackedSave } from './chat.mjs';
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
  return all.slice(at + 1).filter(e => e.role === 'assistant' && e.content?.trim()).map(e => e.content).join('\n');
};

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

