// N48: soft save claims, internal questions, the stated form and repeated bullets are fixed in the one store-time guard (guardReply).
// A soft save ("X is noted", "going in with") stays only when a write succeeded in the turn; an internal question about our own check is
// replaced by the next gap question; a stated form is acknowledged; a bullet list the previous two replies showed is dropped.
import test from 'node:test';
import assert from 'node:assert/strict';
import { CAST_FORWARD, dropFailedChecks, dropRepeatedBullets, dropSoftSaves, isNamePick, localSaves, oneQuestion, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n48_soft';
const U = 'u48';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const HELD = [
  { id: 'held_1', name: 'Julie', fields: { role: 'lead', age: '17' } },
  { id: 'held_2', name: 'Aunt Mary', fields: { role: 'aunt' } },
  { id: 'held_3', name: 'Cliff road', fields: { lighting: 'dawn' } },
];
const at = () => new Date().toISOString();
const assistantOf = async store => (await store.readChat(U, P)).filter(e => e.role === 'assistant');
const lastAssistant = async store => (await assistantOf(store)).at(-1).content;
const seed = async (store, extra = []) => {
  await store.setProject(U, P, { making: 'storyboard' });
  await store.writeHeld(U, P, HELD.map(n => ({ ...n })));
  await store.appendChat(U, P, [
    { role: 'user', content: 'Here is the story.', at: at() },
    { role: 'assistant', content: 'Julie climbs the cliff road at dawn. ' + CAST_FORWARD, forward: 'cast_looks', at: at() },
    ...extra,
  ]);
};
const runWith = (store, callModel, { text = 'Julie is seventeen.', log = () => undefined } = {}) => {
  let skew = 0;
  return runChatTurn({
    person, project: P, text, notice: null, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0],
    toolWaitMs: 200, clock: () => Date.now() + skew, log,
    record: async () => undefined, callModel: opts => callModel({ ...opts, moveClock: ms => { skew += ms; } }),
  });
};
const guardFixes = events => events.filter(e => e.event === 'reply_guard').flatMap(e => e.fixes);
const guardLog = events => e => { if (e.event === 'reply_guard') events.push(e); };
// A cover hold that fails: no name and nothing to hold, so the tool throws and the row is not ok.
const COVER_FAIL = [{ id: 'c1', name: 'cover', args: '{"action":"hold","text":""}' }];
// A cover hold that succeeds: a named character with a look.
const COVER_OK = [{ id: 'c3', name: 'cover', args: '{"action":"hold","name":"Julie","fields":{"look":"seventeen, thin"}}' }];
// A making write (projects action making) for the storyboard.
const MAKE = [{ id: 'm1', name: 'projects', args: '{"action":"making","making":"storyboard"}' }];
// Calls on the first model call, then the reply on every later one (the guard's rewrite calls get the same reply).
const withCalls = (calls, reply) => { let n = 0; return async () => (++n === 1 ? { text: '', calls, usage: {} } : { text: reply, calls: [], usage: {} }); };

test('N48 #5: "going in with" is kept when a successful cover hold is in the turn', async () => {
  const store = createMemoryStore();
  await seed(store);
  await runWith(store, withCalls(COVER_OK, "That lighthouse look is going in with Julie's. Shall I sketch the main place of the story first?"));
  const stored = await lastAssistant(store);
  assert.ok(/going in with/.test(stored), stored);
});

// Pure helpers.
test('N48 dropSoftSaves: a save sentence is dropped without a write; a negated sentence is kept; the cover-hold line needs a hold', () => {
  assert.equal(dropSoftSaves("Julie's look is noted. Julie's look is not saved yet.", {}), "Julie's look is not saved yet.");
  assert.equal(dropSoftSaves('That look is noted for when the story is ready.', { wrote: true }), '');
  assert.equal(dropSoftSaves('That look is noted for when the story is ready.', { wrote: true, coverHeld: true }), 'That look is noted for when the story is ready.');
  assert.equal(dropSoftSaves("That look is going in with Julie's.", { wrote: true }), "That look is going in with Julie's.");
});
test('N48 dropFailedChecks and isNamePick', () => {
  assert.equal(dropFailedChecks("That check didn't work. Shall I sketch the opening moment next?"), 'Shall I sketch the opening moment next?');
  assert.equal(isNamePick('Which one is Lighthouse: Lighthouse Gallery, or someone else?', new Set(['julie'])), true);
  assert.equal(isNamePick('Who should we picture first, Julie or Aunt Mary?', new Set(['julie', 'aunt', 'mary'])), false);
  assert.equal(isNamePick('Which look, bold or pale?', new Set()), false);
});
test('N48 localSaves: the soft save phrases are positive saves, so a not-saved line about the same subject wins', () => {
  const out = localSaves("Julie's look is noted, not saved yet. Julie's look is not saved yet.", { savedEver: false });
  assert.ok(!/is noted/.test(out), out);
  assert.ok(/not saved yet/.test(out), out);
});
test('N48 dropRepeatedBullets: a list not in the previous replies is kept', () => {
  assert.equal(dropRepeatedBullets('- Julie: seventeen\n- Mary: sixties', ['- Someone else\n- Other']), '- Julie: seventeen\n- Mary: sixties');
});
