// N49: a deferral ("your call", "suggest one") to a yes/no proposal question is a yes to that proposal, so its next question moves on.
// The repeat guard compares the reply's last question with the previous reply's; a question that sits on a bullet line or after bold marks
// is compared with its list in front, so a repeat with a changed list was missed (the nd-20 turns 12-13 replay). Sentences about our own
// writes or processing are dropped at the store-time guard (N49, #5).
import test from 'node:test';
import assert from 'node:assert/strict';
import { runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n49_defer';
const U = 'u49';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Pier House' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const at = () => new Date().toISOString();
const DEFER = "Your call - suggest one and I'll confirm.";
const CHOICE_ASK = 'Which one should we do?';
// The nd-20 turn 11 and 12 texts (** bold marks and bullet lines kept), then turn 13, which repeats turn 12's question.
const T11 = `The Last Light is the pier house. I'll save that, then check what the cover still needs.\n\nIt is not saved yet.\n\n- Save The Last Light as the pier house now\n- Leave it and pick the cover style first\n\n${CHOICE_ASK}`;
const T12 = `I'd save **The Last Light** as the pier house now, so the dusk bar is in the story before we touch the cover.\n\n- Yes, save it now\n- No, leave it and pick the cover style first\n\nSave **The Last Light** now?`;
const T13 = `I'd save it now, so **The Last Light** is in the story before we pick the cover style.\n\n- Yes, save The Last Light now\n- No, leave it and pick the cover style first\n\nSave **The Last Light** now?`;
// The nd-20 turn 5 text: a sentence about a write that stopped, and a question about how Evan looks.
const T5 = `**Evan** at 38 is what you confirmed, but it is not saved yet. Two people share that name, and I could not pin which one before the write stopped. The grainy 90s film look, cold blue, quiet mystery with dread underneath, is still not saved either.\n\nNext is how **Evan** looks, not his age.\n\n- lean, dark hair, tired eyes\n- broader, sandy hair, clean-shaven\n- something else you picture\n\nWhich of those is closer to him?`;

// The chat as the store holds it before the deferral turn: the question (T11), the deferral, the reply that asks T12's confirm.
const seed = async (store, pairs) => {
  await store.setProject(U, P, { making: 'storyboard' });
  await store.writeHeld(U, P, []);
  await store.appendChat(U, P, pairs.map(([role, content]) => ({ role, content, at: at() })));
};
const runWith = (store, callModel, text, log = () => undefined) => {
  let skew = 0;
  return runChatTurn({
    person, project: P, text, notice: null, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0],
    toolWaitMs: 200, clock: () => Date.now() + skew, log: event => { if (event.event === 'tool_call' || event.event === 'model_call') return; log(event); },
    record: async () => undefined, callModel: opts => callModel({ ...opts, moveClock: ms => { skew += ms; } }),
  });
};
const assistantOf = async store => (await store.readChat(U, P)).filter(e => e.role === 'assistant');
const lastAssistant = async store => (await assistantOf(store)).at(-1).content;
// The last question of a reply, compared as the guard compares it: case, bold marks and punctuation aside.
const askKey = text => String(text).toLowerCase().replace(/\*+/g, '').replace(/[^\p{L}\p{N}' ]+/gu, ' ').replace(/\s+/g, ' ').trim();
const lastQ = text => String(text).split(/\n+/).flatMap(l => l.trim().split(/(?<=[.!?])\s+/)).filter(s => s.endsWith('?')).pop() ?? '';

// The deferral turn that follows the reply asking "Save **The Last Light** now?" (nd-20 turn 13). The reply repeats that question: it must
// not be stored as asked again, and the question that is stored moves on.
test('N49 nd-20 turns 12-13: a repeat of "Save The Last Light now?" after a deferral is replaced, not stored again', async () => {
  const store = createMemoryStore();
  await seed(store, [['user', 'The pier house, the bar at dusk.'], ['assistant', T11], ['user', DEFER], ['assistant', T12]]);
  const events = [];
  await runWith(store, async () => ({ text: T13, calls: [], usage: {} }), DEFER, e => events.push(e));
  const stored = await lastAssistant(store);
  assert.notEqual(askKey(lastQ(stored)), askKey(lastQ(T12)), stored);
  assert.ok(!/save the last light now/i.test(lastQ(stored)), stored);
});

// A deferral to a yes/no proposal is a yes: when the model re-words the same confirm, the next question moves on (not the same confirm).
test('N49 deferral to "Save ... now?" counts as yes: a re-worded confirm is not the next question', async () => {
  const store = createMemoryStore();
  await seed(store, [['user', 'The pier house, the bar at dusk.'], ['assistant', T11], ['user', DEFER], ['assistant', T12]]);
  const reworded = `I'd put it in the story now, so the dusk bar is there before the cover.\n\nShould I save **The Last Light** now?`;
  await runWith(store, async () => ({ text: reworded, calls: [], usage: {} }), DEFER);
  const stored = await lastAssistant(store);
  assert.ok(!/save\s+\*{0,2}the last light\*{0,2}\s+now/i.test(lastQ(stored)), stored);
  assert.ok(lastQ(stored).endsWith('?'), stored);
});

// Item 1 on its own: a plain yes (not a deferral) to T12, and T13 repeats its question with a changed bullet list: the repeat guard catches it.
test('N49 a repeat whose bullet list changed is still the repeat guard\'s case', async () => {
  const store = createMemoryStore();
  await seed(store, [['user', 'The pier house, the bar at dusk.'], ['assistant', T12], ['user', 'Yes, go ahead.']]);
  const events = [];
  await runWith(store, async () => ({ text: T13, calls: [], usage: {} }), 'Yes, go ahead.', e => events.push(e));
  const stored = await lastAssistant(store);
  assert.ok(events.some(e => e.event === 'reply_guard' && e.fixes.includes('repeat_guard')), JSON.stringify(events.filter(e => e.event === 'reply_guard')));
  assert.notEqual(askKey(lastQ(stored)), askKey('Save The Last Light now?'), stored);
});

// #5: a sentence about our write or processing is dropped; the question stays.
test('N49 #5: "before the write stopped" and "I could not pin" are dropped, the question stays', async () => {
  const store = createMemoryStore();
  await seed(store, [['user', 'Yes, go ahead.'], ['assistant', 'Which one is Evan?']]);
  await runWith(store, async () => ({ text: T5, calls: [], usage: {} }), 'Yes, go ahead.');
  const stored = await lastAssistant(store);
  assert.ok(!/before the write stopped|could not pin|write stopped/i.test(stored), stored);
  assert.ok(/not saved yet/.test(stored), stored);
  assert.ok(stored.endsWith('Which of those is closer to him?'), stored);
});
