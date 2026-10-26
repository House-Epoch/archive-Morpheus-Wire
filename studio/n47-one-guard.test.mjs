// N47: one store-time guard for every assistant reply. The accepted-step rule, the repeat rule, the "Starting X" claim and the forward
// order run in one place (guardReply), on every path that stores a reply: the loop, the final call, the deadline and stand-in replies,
// the slow line, a notice, and an interrupted reply. Each path logs a reply_guard event, so a test can see the guard ran.
import test from 'node:test';
import assert from 'node:assert/strict';
import { CAST_FORWARD, FORWARD_QUESTION, PLACE_QUESTION, TIMEOUT_LEAD, noticeOf, oneQuestion, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n47_guard';
const U = 'u47';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
// A finished project with its making stored (the forward mode), and the sa stub the projects read needs.
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
// Cast notes with no look yet (the cast looks are open). Places: the lighting note settles them.
const HELD = [
  { id: 'held_1', name: 'Julie', fields: { role: 'lead', age: '17' } },
  { id: 'held_2', name: 'Aunt Mary', fields: { role: 'aunt' } },
  { id: 'held_3', name: 'Cliff road', fields: { lighting: 'dawn' } },
];
// No place notes: the places are still open (A12).
const HELD_NO_PLACES = HELD.slice(0, 2);
const CAST_INNER = 'Who should we picture first, Julie or Aunt Mary?';
const at = () => new Date().toISOString();
const lastQ = text => String(text).split(/(?<=[.!?])\s+/).filter(s => s.endsWith('?')).pop() ?? '';
const assistantOf = async store => (await store.readChat(U, P)).filter(e => e.role === 'assistant');
const lastAssistant = async store => (await assistantOf(store)).at(-1).content;
// The chat as the store holds it after the forward question (its stored step); held notes as given.
const seed = async (store, held = HELD) => {
  await store.setProject(U, P, { making: 'storyboard' });
  await store.writeHeld(U, P, held.map(n => ({ ...n })));
  await store.appendChat(U, P, [
    { role: 'user', content: 'Here is the story.', at: at() },
    { role: 'assistant', content: 'Julie climbs the cliff road at dawn. ' + CAST_FORWARD, forward: 'cast_looks', at: at() },
  ]);
};
// A call that never answers until its signal ends (a model call past its deadline).
const hang = signal => new Promise((_, reject) => signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' }))));
// A turn with a clock the test can move: the final call's deadline (DEADLINE_MS, from the message) passes when the test moves the clock on.
const runWith = (store, callModel, { text = 'Yes, go ahead.', notice = null, log = () => undefined, ...rest } = {}) => {
  let skew = 0;
  return runChatTurn({
    person, project: P, text, notice, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0],
    toolWaitMs: 200, clock: () => Date.now() + skew, log: event => { if (event.event === 'tool_call' || event.event === 'model_call') return; log(event); },
    record: async () => undefined, callModel: opts => callModel({ ...opts, moveClock: ms => { skew += ms; } }), ...rest,
  });
};
const guardEvents = events => events.filter(e => e.event === 'reply_guard');
// The tool call that succeeds in the turn (a read-only projects list): a turn that calls a tool, then its reply.
const CALL = [{ id: 'c1', name: 'projects', args: '{"action":"list"}' }];

// B12 replay: the previous reply's forward question (cast looks), "Yes, go ahead.", call 2 and the final call both time out. The stand-in
// reply stores the cast inner question, not the forward question it accepted, and the guard logs the decision.
test('N47 B12 replay: a yes to the cast forward question, with call 2 and the final call timed out, stores the cast inner question', async () => {
  const store = createMemoryStore();
  await seed(store);
  const events = [];
  let n = 0;
  // Call 2 streams its reply's first words, then stalls past the tool wait (the streamed text is kept, marked interrupted); the final call stalls.
  const callModel = async ({ signal, moveClock, onText }) => {
    n++;
    if (n === 1) return { text: '', calls: CALL, usage: {} };
    if (n === 2) { onText('Got it.\n\n' + CAST_FORWARD); moveClock(60000); return hang(signal); }
    moveClock(60000);
    return hang(signal);
  };
  await runWith(store, callModel, { log: e => events.push(e) });
  // The replies of the turn with text (the tool-call entry before them has none).
  const turnReplies = (await assistantOf(store)).slice(1).filter(r => r.content.trim());
  const stored = turnReplies.at(-1).content;
  assert.ok(stored.startsWith(TIMEOUT_LEAD), stored);
  assert.equal(lastQ(stored), CAST_INNER, stored);
  assert.ok(oneQuestion(stored), stored);
  // The timed-out call's streamed text is superseded by the stand-in: one reply is stored for the turn, and it avoids the accepted question.
  assert.equal(turnReplies.length, 1, JSON.stringify(turnReplies));
  assert.notEqual(lastQ(stored), CAST_FORWARD, stored);
  assert.ok(guardEvents(events).some(e => e.path === 'final-deadline'), JSON.stringify(events.map(e => e.event)));
});

// A12 replay: the storyboard forward question while the places are still open (the same reply says so) ends with the places question.
test('N47 A12 replay: "No places are on file to picture yet. Shall we start the storyboard with the opening scene?" ends with the places question', async () => {
  const store = createMemoryStore();
  await seed(store, HELD_NO_PLACES);
  const reply = 'No places are on file to picture yet. ' + FORWARD_QUESTION.storyboard;
  const events = [];
  await runWith(store, async () => ({ text: reply, calls: [], usage: {} }), { log: e => events.push(e) });
  const stored = await lastAssistant(store);
  assert.equal(lastQ(stored), PLACE_QUESTION, stored);
  assert.ok(!stored.includes(FORWARD_QUESTION.storyboard), stored);
  // The places gap is the one asked: by the storyboard gap step (N56), which runs before the forward order.
  assert.ok(guardEvents(events).some(e => e.fixes.includes('forward_order') || e.fixes.includes('storyboard_gap')), JSON.stringify(guardEvents(events)));
});

// A13 replay: "Starting the storyboard." with the skill and graph calls skipped is a false claim, so the sentence is dropped. The sentence that
// says it is not started yet is kept, since the start sentence was dropped.
test('N47 A13 replay: "Starting the storyboard." is dropped when no tool did the work; "not started yet" is kept then', async () => {
  const store = createMemoryStore();
  await seed(store, HELD_NO_PLACES);
  const reply = 'Starting the storyboard. The storyboard is not started yet. Which moment should we picture first?';
  const events = [];
  await runWith(store, async () => ({ text: reply, calls: [], usage: {} }), { log: e => events.push(e) });
  const stored = await lastAssistant(store);
  assert.ok(guardEvents(events).some(e => e.fixes.includes('start_claim')), JSON.stringify(guardEvents(events)));
  assert.ok(!/starting the storyboard/i.test(stored), stored);
  assert.ok(/not started yet/.test(stored), stored);
});

test('N47 A13 replay: "Starting the storyboard." is kept when a tool that does the work succeeded in the turn, and the "not started" line is dropped', async () => {
  const store = createMemoryStore();
  await seed(store, HELD_NO_PLACES);
  const reply = 'Starting the storyboard. The storyboard is not started yet. Which moment should we picture first?';
  let n = 0;
  // A successful skill load is the work of the step (the storyboard's skill): its claim stands, and so does the sentence that follows it.
  const LOAD = [{ id: 'c2', name: 'skill', args: '{"action":"load","name":"build-storyboard"}' }];
  await runWith(store, async () => {
    n++;
    if (n === 1) return { text: '', calls: LOAD, usage: {} };
    return { text: reply, calls: [], usage: {} };
  });
  const stored = await lastAssistant(store);
  assert.ok(stored.includes('Starting the storyboard.'), stored);
  assert.ok(!/not started yet/.test(stored), stored);
});

// The one choke point: every path that stores an assistant reply runs the guard, and each logs its reply_guard event. The paths: the loop's
// final reply, the final call's reply, the final-call deadline, the loop's failed call (slow line), the final call's failed call, an interrupted
// reply with text, and a notice. Each stores a reply with one question, and never the accepted cast question as its last question.
const REPLY = 'Julie is tall. ' + CAST_FORWARD;
// Each path: the model's calls by turn (n), with the clock moved past the deadline where the path needs it.
const PATHS = {
  // The loop's model reply, no tool call: the normal final reply.
  loop: async () => ({ text: REPLY, calls: [], usage: {} }),
  // Call 2 runs past the tool wait; the final call (the deadline's write) answers.
  final: async ({ signal, moveClock }, n) => {
    if (n === 1) return { text: '', calls: CALL, usage: {} };
    if (n === 2) { moveClock(1000); return hang(signal); }
    return { text: REPLY, calls: [], usage: {} };
  },
  // Call 2 and the final call both run past their deadlines: the timeout reply (TIMEOUT_LEAD) is stored.
  'final-deadline': async ({ signal, moveClock }, n) => {
    if (n === 1) return { text: '', calls: CALL, usage: {} };
    moveClock(60000);
    return hang(signal);
  },
  // A provider error after its retries with nothing streamed: the stand-in reply (SLOW_LEAD) is stored.
  'stand-in': async () => { throw Object.assign(new Error('provider down'), { status: 500 }); },
};
for (const path of Object.keys(PATHS)) {
  test(`N47 choke point: the "${path}" path runs the guard and never stores the accepted cast question`, async () => {
    const store = createMemoryStore();
    await seed(store);
    const events = [];
    let n = 0;
    await runWith(store, opts => PATHS[path](opts, ++n), { log: e => events.push(e) });
    const last = await lastAssistant(store);
    assert.ok(guardEvents(events).some(e => e.path === path), `${path}: ${JSON.stringify(events.map(e => e.event))}`);
    assert.notEqual(lastQ(last), CAST_FORWARD, last);
  });
}

// An interrupted reply: the text streamed so far is kept (marked interrupted), and the guard runs on it too.
test('N47 choke point: the "interrupted" path runs the guard on the streamed text', async () => {
  const store = createMemoryStore();
  await seed(store);
  const events = [];
  const ctl = new AbortController();
  await runWith(store, async ({ onText }) => {
    onText(REPLY);
    ctl.abort();
    throw Object.assign(new Error('aborted'), { name: 'AbortError' });
  }, { signal: ctl.signal, log: e => events.push(e) });
  const kept = (await assistantOf(store)).at(-1);
  assert.equal(kept.interrupted, true, JSON.stringify(kept));
  assert.ok(guardEvents(events).some(e => e.path === 'interrupted'), JSON.stringify(events.map(e => e.event)));
  assert.notEqual(lastQ(kept.content), CAST_FORWARD, kept.content);
});

// N83 (ruling 1): the notice keeps the pending question (the cast question nobody has answered), verbatim.
test('N47 choke point: a notice reply runs the guard, and keeps the pending question (N83 ruling 1)', async () => {
  const store = createMemoryStore();
  await seed(store);
  const events = [];
  const notice = noticeOf({ run: 'run47', step: 'learning' });
  await runWith(store, async () => ({ text: CAST_FORWARD, calls: [], usage: {} }), { notice, log: e => events.push(e) });
  assert.ok(guardEvents(events).some(e => e.path === 'notice'), JSON.stringify(events.map(e => e.event)));
  const last = await lastAssistant(store);
  assert.equal(lastQ(last), CAST_FORWARD, last);
  assert.ok(oneQuestion(last), last);
});
