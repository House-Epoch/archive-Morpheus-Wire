import test from 'node:test';
import assert from 'node:assert/strict';
import { SLOW_LEAD, TIMEOUT_LEAD, buildModelHistory, runChatTurn, transcript } from './chat.mjs';
import { createMemoryStore } from './store.mjs';
import { turnLog } from './turn-log.mjs';
import { createDrain } from './shutdown.mjs';

const P = 'project_turn_persist';
const person = { id: 'u-turn', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Turn Persist' }] }),
  morpheus: async () => ok({}), startPregraph: async () => ({}), pregraphView: async () => ({}),
  readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const MSG = 'PRIVATE-MESSAGE-TEXT-4417';
const ARG = 'PRIVATE-ARG-TOKEN-9913';
const base = store => ({ person, project: P, store, ctx: mkCtx(store), model: 'luna-test', record: async () => undefined });

test('the person message is stored before the first model call, even when the model throws', async () => {
  const store = createMemoryStore();
  let storedAtCall = null;
  const callModel = async () => {
    storedAtCall = (await store.readChat('u-turn', P)).map(e => e.role);
    throw new Error('upstream down');
  };
  const sent = [];
  await runChatTurn({ ...base(store), text: MSG, callModel, send: (e, d) => sent.push([e, d]) });
  assert.deepEqual(storedAtCall, ['user']);
  const entries = await store.readChat('u-turn', P);
  assert.equal(entries[0].role, 'user');
  assert.equal(entries[0].content, MSG);
  // N43: the failed call is never silent: the page gets a stored reply (the slow line and a question), not an error event.
  assert.equal(sent.some(([e]) => e === 'error'), false);
  assert.ok(entries.at(-1).content.startsWith(SLOW_LEAD), entries.at(-1).content);
});

test('a reply cut mid-stream keeps the partial text, marked interrupted, and the transcript shows it', async () => {
  const store = createMemoryStore();
  const callModel = async ({ onText }) => { onText('Your story '); onText('has three acts'); throw new Error('stream reset'); };
  await runChatTurn({ ...base(store), text: 'Where are we?', callModel });
  const entries = await store.readChat('u-turn', P);
  assert.deepEqual(entries.map(e => e.role), ['user', 'assistant']);
  assert.equal(entries[1].interrupted, true);
  assert.equal(entries[1].content, 'Your story has three acts');
  const shown = transcript(entries);
  assert.equal(shown.at(-1).role, 'assistant');
  assert.equal(shown.at(-1).interrupted, true);
  assert.equal(shown.at(-1).content, 'Your story has three acts');
  // The next turn's history carries the partial reply; an empty interrupted marker is not sent back to the model.
  assert.equal(buildModelHistory(entries).at(-1).content, 'Your story has three acts');
});

test('an aborted turn (page left or drain) keeps the streamed text marked interrupted and reports interrupted', async () => {
  const store = createMemoryStore();
  const ac = new AbortController();
  const callModel = ({ onText, signal }) => new Promise((_, reject) => {
    onText('Half an ans');
    signal.addEventListener('abort', () => reject(Object.assign(new Error('aborted'), { name: 'AbortError' })));
    setTimeout(() => ac.abort(), 5);
  });
  const sent = [];
  const r = await runChatTurn({ ...base(store), text: 'Tell me', callModel, signal: ac.signal, send: (e, d) => sent.push([e, d]) });
  assert.equal(r.status, 'interrupted');
  assert.equal(r.aborted, true);
  assert.equal(sent.some(([e]) => e === 'error'), false);
  const entries = await store.readChat('u-turn', P);
  assert.equal(entries.at(-1).interrupted, true);
  assert.equal(entries.at(-1).content, 'Half an ans');
});

test('a turn aborted before its first model call makes no model call and keeps the message', async () => {
  const store = createMemoryStore();
  const ac = new AbortController();
  ac.abort();
  let calls = 0;
  const r = await runChatTurn({ ...base(store), text: 'Hello', callModel: async () => { calls++; throw new Error('never'); }, signal: ac.signal });
  assert.equal(r.status, 'interrupted');
  assert.equal(calls, 0);
  const entries = await store.readChat('u-turn', P);
  // N44: an aborted turn with no text stores the stand-in reply (the lead and a question), never an empty message.
  assert.deepEqual(entries.map(e => e.role), ['user', 'assistant']);
  assert.ok(entries[1].content.startsWith(TIMEOUT_LEAD), entries[1].content);
  assert.equal(buildModelHistory(entries).length, 2);
});

test('an empty interrupted marker is left out of the model history', () => {
  const entries = [
    { role: 'user', content: 'Q' },
    { role: 'assistant', content: '', interrupted: true },
    { role: 'user', content: 'Q2' },
  ];
  assert.deepEqual(buildModelHistory(entries).map(m => m.role), ['user', 'user']);
});

test('a completed turn reports completed and stores the answer', async () => {
  const store = createMemoryStore();
  const r = await runChatTurn({ ...base(store), text: 'Hi', callModel: async () => ({ text: 'Hello there.', calls: [], usage: {} }) });
  assert.equal(r.status, 'completed');
  const entries = await store.readChat('u-turn', P);
  assert.equal(entries.at(-1).content, 'Hello there.');
  assert.equal(entries.at(-1).interrupted, undefined);
});

test('turn logs are structured lines with ids, status and timing, and never carry message text, arguments or keys', async () => {
  const store = createMemoryStore();
  const raw = [];
  const log = event => turnLog(event, line => raw.push(line));
  const script = [
    { text: '', calls: [{ id: 'c1', name: 'projects', args: JSON.stringify({ action: 'list' }) }], usage: {} },
    { text: 'Done. ' + ARG, calls: [], usage: {} },
  ];
  await runChatTurn({ ...base(store), text: MSG, callModel: async () => script.shift(), log });
  const lines = raw.map(l => JSON.parse(l));
  // The store-time guard logs its decision for the reply (N47): the path and the fixes, never the text.
  assert.deepEqual(lines.map(l => l.event), ['turn_start', 'history_window', 'model_call', 'tool_call', 'model_call', 'reply_guard', 'turn_end']);
  const turnStart = lines[0];
  assert.equal(turnStart.person, 'u-turn');
  assert.equal(turnStart.project, P);
  assert.match(turnStart.turn_id, /^[0-9a-f-]{36}$/);
  // The history_window line counts what of the stored chat this call can see; no answer text, counts only.
  assert.equal(lines[1].shown_answers + lines[1].dropped_answers, lines[1].settled_answers);
  assert.equal(lines[2].model, 'luna-test');
  assert.equal(lines[3].tool, 'projects');
  assert.equal(lines[3].status, 'ok');
  assert.equal(lines.at(-1).status, 'completed');
  // Every line carries the same turn id.
  assert.deepEqual([...new Set(lines.map(l => l.turn_id))], [turnStart.turn_id]);
  const everything = raw.join('');
  assert.equal(everything.includes(MSG), false);
  assert.equal(everything.includes(ARG), false);
});

test('the stderr line is one JSON object per call with no extra fields', () => {
  const out = [];
  turnLog({ event: 'turn_start', turn_id: 't1', person: 'p', project: 'j' }, s => out.push(s));
  assert.equal(out.length, 1);
  assert.equal(out[0].endsWith('\n'), true);
  const parsed = JSON.parse(out[0]);
  assert.deepEqual(Object.keys(parsed).sort(), ['event', 'person', 'project', 'ts', 'turn_id']);
});

test('a failed turn logs turn_end failed without the error text', async () => {
  const store = createMemoryStore();
  const lines = [];
  await runChatTurn({ ...base(store), text: MSG, callModel: async () => { throw new Error('secret upstream detail ' + ARG); }, log: e => lines.push(e) });
  const end = lines.find(e => e.event === 'turn_end');
  assert.equal(end.status, 'failed');
  assert.equal(JSON.stringify(lines).includes(ARG), false);
});

test('drain: running turns get the window to finish; a turn still running after it is cut', async () => {
  const turns = new Map();
  let t = 0;
  const logs = [];
  const drain = createDrain({ turns, drainMs: 30, pollMs: 2, log: e => logs.push(e), now: () => t += 1 });
  // A turn that finishes on its own within the window.
  const quick = new AbortController();
  turns.set('a:p', quick);
  setTimeout(() => turns.delete('a:p'), 6);
  // A turn that never finishes: abort reaches it and it persists its partial answer, then leaves.
  const stuck = new AbortController();
  turns.set('b:p', stuck);
  stuck.signal.addEventListener('abort', () => setTimeout(() => turns.delete('b:p'), 3));
  assert.equal(drain.draining, false);
  const r = await drain.drain();
  assert.equal(drain.draining, true);
  assert.equal(r.cut, 1);
  assert.equal(r.remaining, 0);
  assert.equal(stuck.signal.aborted, true);
  assert.equal(quick.signal.aborted, false);
  assert.deepEqual(logs.map(l => l.event), ['drain_start', 'drain_end']);
  assert.equal(logs[0].in_flight, 2);
  assert.equal(logs[1].cut, 1);
});

test('drain with no turns in flight returns at once and cuts nothing', async () => {
  const drain = createDrain({ turns: new Map(), pollMs: 1 });
  assert.deepEqual(await drain.drain(), { cut: 0, remaining: 0 });
});
