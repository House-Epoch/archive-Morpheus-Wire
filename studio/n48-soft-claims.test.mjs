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

// #3: a cover hold that failed, so "X is noted while the story is still being built" is a false save. The not-saved line stays.
test('N48 #3: "noted while the story is still being built" is dropped when the cover hold failed; the not-saved line about the same look stays', async () => {
  const store = createMemoryStore();
  await seed(store);
  const reply = "Julie's look is noted while the story is still being built. Julie's look is not saved yet. Shall I sketch the main place of the story first?";
  await runWith(store, withCalls(COVER_FAIL, reply));
  const stored = await lastAssistant(store);
  assert.ok(!/noted while the story/i.test(stored), stored);
  assert.ok(/Julie's look is not saved yet\./.test(stored), stored);
});

// #5: "going in with" with no successful write in the turn (the cover skipped) is dropped, and the guard logs it. With a successful cover hold,
// the same sentence is kept.
test('N48 #5: "going in with" is dropped when no write succeeded in the turn', async () => {
  const store = createMemoryStore();
  await seed(store);
  const events = [];
  await runWith(store, withCalls(COVER_FAIL, "That lighthouse look is going in with Julie's. Shall I sketch the main place of the story first?"), { log: guardLog(events) });
  const stored = await lastAssistant(store);
  assert.ok(!/going in with/i.test(stored), stored);
  assert.ok(guardFixes(events).includes('soft_save'), JSON.stringify(events));
});

test('N48 #5: "going in with" is kept when a successful cover hold is in the turn', async () => {
  const store = createMemoryStore();
  await seed(store);
  await runWith(store, withCalls(COVER_OK, "That lighthouse look is going in with Julie's. Shall I sketch the main place of the story first?"));
  const stored = await lastAssistant(store);
  assert.ok(/going in with/.test(stored), stored);
});

// #17: a final question about our own check is replaced by the next gap question, and the failed-check sentence is dropped.
test('N48 #17: "Do you want me to try that check again?" is replaced by a gap question; a failed-check sentence is dropped', async () => {
  const store = createMemoryStore();
  await seed(store);
  const events = [];
  await runWith(store, withCalls([], "That check didn't work. Do you want me to try that check again?"), { log: guardLog(events) });
  const stored = await lastAssistant(store);
  assert.ok(!/try that check again/i.test(stored), stored);
  assert.ok(!/didn['’]t work/i.test(stored), stored);
  assert.ok(oneQuestion(stored), stored);
  assert.ok(guardFixes(events).includes('internal_question'), JSON.stringify(events));
});

// #14: "A storyboard first." with a successful making write: the reply opens with "A storyboard it is." and does not end on a name pick.
test('N48 #14: a stated form is acknowledged and a name pick at the end is replaced by the making-phase forward question', async () => {
  const store = createMemoryStore();
  await seed(store);
  const events = [];
  const reply = 'Lighthouse is ready to picture next. Which one is Lighthouse: Lighthouse Gallery, Lighthouse Kitchen, or someone else?';
  await runWith(store, withCalls(MAKE, reply), { text: 'A storyboard first.', log: guardLog(events) });
  const stored = await lastAssistant(store);
  assert.ok(stored.startsWith('A storyboard it is.'), stored);
  assert.ok(!/someone else/.test(stored), stored);
  assert.ok(oneQuestion(stored), stored);
  assert.ok(guardFixes(events).includes('form_pick'), JSON.stringify(events));
});

test('N48 #14: a question between held names is not a name pick, so it is not replaced', async () => {
  const store = createMemoryStore();
  await seed(store);
  const events = [];
  await runWith(store, withCalls(MAKE, 'Julie is seventeen. Which should we picture first, Julie or Aunt Mary?'), { text: 'A storyboard first.', log: guardLog(events) });
  const stored = await lastAssistant(store);
  assert.ok(stored.startsWith('A storyboard it is.'), stored);
  assert.ok(!guardFixes(events).includes('form_pick'), JSON.stringify(events));
});

// Repeated bullets: the same list the previous reply showed is dropped from the new reply.
test('N48 repeated bullets: a bullet list identical to one in the previous reply is dropped', async () => {
  const store = createMemoryStore();
  const prior = { role: 'assistant', content: 'Here is what I have:\n- Julie: seventeen\n- Aunt Mary: sixties\n- Cliff road: dawn\n\nShall I sketch the opening moment next?', at: at() };
  await seed(store, [prior]);
  const events = [];
  const reply = 'Here is what I have:\n- Julie: seventeen\n- Aunt Mary: sixties\n- Cliff road: dawn\n\nShall I sketch the main place of the story first?';
  await runWith(store, withCalls([], reply), { log: guardLog(events) });
  const stored = await lastAssistant(store);
  assert.ok(!/- Julie: seventeen/.test(stored), stored);
  assert.ok(oneQuestion(stored), stored);
  assert.ok(guardFixes(events).includes('repeat_bullets'), JSON.stringify(events));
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
