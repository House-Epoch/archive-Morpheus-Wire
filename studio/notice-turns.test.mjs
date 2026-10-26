// Build notices (N1): the card's Approve and each green ticker step reach the chat as a hidden turn, answered once per run and step.
import test from 'node:test';
import assert from 'node:assert/strict';
import { MAKING_QUESTION, NOTICE_STEPS, PLACE_QUESTION, noticeOf, oneQuestion, runChatTurn, transcript } from './chat.mjs';
import { personTurns as coverTurns } from './chat-tools/create-cover.mjs';
import { personTurns as graphEditTurns } from './skills/graph-edit/index.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 0 }) : ok({})),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});

test('noticeOf: accepts a run id and a known step, rejects anything else', () => {
  assert.deepEqual(noticeOf({ run: 'pg_abc-1', step: 'learning' }), { key: 'pg_abc-1:learning', step: 'learning' });
  assert.equal(noticeOf({ run: 'pg_abc', step: 'started' }).key, 'pg_abc:started');
  assert.equal(noticeOf({ run: 'pg abc', step: 'learning' }), null, 'a space is not a run id');
  assert.equal(noticeOf({ run: '', step: 'learning' }), null);
  assert.equal(noticeOf({ run: 'pg_1', step: 'done' }), null, 'only the card steps are notices');
  assert.equal(noticeOf({ run: 'pg_1' }), null);
  assert.equal(noticeOf('pg_1'), null);
  assert.deepEqual(NOTICE_STEPS, ['started', 'learning', 'relating', 'verifying', 'complete']);
});

test('a notice turn: the model reads the Studio line, the reply ends in one question, and no person bubble is shown', async () => {
  const store = createMemoryStore();
  const seen = [];
  const script = [{ text: 'Learning is done, your story is taking shape. What look do you want for Julie?', calls: [], usage: {} }];
  const callModel = async ({ messages }) => { seen.push(messages); return script.shift(); };
  const notice = noticeOf({ run: 'pg_1', step: 'learning' });
  await runChatTurn({ person, project: P, text: '', notice, store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true });
  const last = seen[0].at(-1);
  assert.equal(last.role, 'user');
  // EJ: the build step is never announced; the Studio line has the model choose the first gap and propose one named option for it.
  assert.match(last.content, /^\[Build notice, from the Studio, not the person\] The build moved on; the progress bar shows it, so never mention steps\./);
  assert.match(last.content, /propose one named option from the story for it, then ask only whether to go ahead or change it\./);
  assert.doesNotMatch(last.content, /The Learning step is done/);
  const entries = await store.readChat('u1', P);
  assert.equal(entries[0].role, 'user');
  assert.equal(entries[0].notice, true);
  assert.equal(entries[0].notice_key, 'pg_1:learning');
  const ui = transcript(entries);
  assert.equal(ui.filter(m => m.role === 'user').length, 0, 'the notice is not a person bubble');
  assert.equal(ui.length, 1);
  assert.match(ui[0].content, /\?$/);
});

test('the started notice proposes a look from the story, not the media type', async () => {
  const store = createMemoryStore();
  const seen = [];
  const callModel = async ({ messages }) => { seen.push(messages); return { text: 'The build has started. Shall I sketch a few looks from the world of the story, so you can pick one?', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'started' }), store, ctx: mkCtx(store), callModel, model: 'm' });
  assert.match(seen[0].at(-1).content, /propose one look from the world of the story \(or one main character's look\) and ask if it feels right\./);
  assert.doesNotMatch(seen[0].at(-1).content, /media type/);
});

test('the complete notice asks what we are making: a comic, a storyboard or a video', async () => {
  const store = createMemoryStore();
  const seen = [];
  const callModel = async ({ messages }) => { seen.push(messages); return { text: 'The build is complete. What are we making: a comic, a storyboard or a video?', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'complete' }), store, ctx: mkCtx(store), callModel, model: 'm' });
  // EJ loop (gate 1): it also names who and where the story is about and suggests the next step; the making question stays.
  // EJ: finished products only; a storyboard is a later production step, never offered first.
  assert.match(seen[0].at(-1).content, /if what we are making is not chosen, ask one question with two options listed above it: a video or a comic\./);
  assert.match(seen[0].at(-1).content, /names who and where the story is about, only from names already in this chat or its facts/);
});

// N33: a notice turn makes one model call. Its statement is left out; the reply is the step line and one question (the gap question).
// EJ: the verifying step has no line, so the reply is the gap question alone.
test('a notice reply with no question: one model call, no step line, the gap question, one question in all', async () => {
  const store = createMemoryStore();
  let calls = 0;
  const callModel = async () => { calls++; return { text: 'Verifying is done.', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'verifying' }), store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true });
  const entries = await store.readChat('u1', P);
  assert.equal(calls, 1, 'one model call, no rewrite');
  assert.equal(entries.at(-1).role, 'assistant');
  assert.equal(entries.at(-1).content, PLACE_QUESTION, entries.at(-1).content);
  assert.doesNotMatch(entries.at(-1).content, /\b(step|verifying)\b[^?]*\bdone\b/i);
  assert.equal(oneQuestion(entries.at(-1).content), true, entries.at(-1).content);
});

test('a notice is answered once per run and step: a repeat is dropped before any model call', async () => {
  const store = createMemoryStore();
  let calls = 0;
  const callModel = async () => { calls++; return { text: 'Done. What next?', calls: [], usage: {} }; };
  const notice = noticeOf({ run: 'pg_1', step: 'complete' });
  const base = { person, project: P, store, ctx: mkCtx(store), callModel, model: 'm' };
  const first = await runChatTurn({ ...base, text: '', notice });
  assert.equal(first.skipped, undefined);
  const before = (await store.readChat('u1', P)).length;
  const again = await runChatTurn({ ...base, text: '', notice });
  assert.equal(again.skipped, true);
  assert.equal(calls, 1, 'the model was called once');
  assert.equal((await store.readChat('u1', P)).length, before, 'nothing was appended');
  // Another step of the same run is a new answer, and another run is too.
  await runChatTurn({ ...base, text: '', notice: noticeOf({ run: 'pg_1', step: 'learning' }) });
  await runChatTurn({ ...base, text: '', notice: noticeOf({ run: 'pg_2', step: 'complete' }) });
  assert.equal(calls, 3);
});

test('notices are not person turns: the cover and graph-edit counts skip them', async () => {
  const store = createMemoryStore();
  const callModel = async () => ({ text: 'Done. What next?', calls: [], usage: {} });
  await runChatTurn({ person, project: P, text: 'Julie is the lead.', store, ctx: mkCtx(store), callModel, model: 'm' });
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'learning' }), store, ctx: mkCtx(store), callModel, model: 'm' });
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'relating' }), store, ctx: mkCtx(store), callModel, model: 'm' });
  const ctx = { person, store };
  assert.equal(await coverTurns(ctx, P), 1);
  assert.equal(await graphEditTurns(ctx, P), 1);
});

// The Complete reply in the scorer's run had no "?": the one-question guard must cover notice turns like person turns.
test('a notice reply with no question and a rewrite with none either: the turn ends in exactly one question', async () => {
  const store = createMemoryStore();
  const reply = 'Your story is in. I will match what we already decided before we pick the form.';
  const callModel = async () => ({ text: reply, calls: [], usage: {} });
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'complete' }), store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true });
  const last = (await store.readChat('u1', P)).at(-1).content;
  assert.equal((last.match(/\?/g) || []).length, 1);
  assert.equal(oneQuestion(last), true);
  assert.equal(last, `Your story is complete. ${MAKING_QUESTION}`, last);
});

// N33: a notice turn offers no tools and makes no second call; a tool call the model returns is not run.
test('a notice turn with a tool call in its reply: no tool runs, one model call, the reply is the step line and one question', async () => {
  const store = createMemoryStore();
  let calls = 0, toolsSeen = null;
  const callModel = async ({ tools }) => { calls++; toolsSeen = tools; return { text: '', calls: [{ id: 'c1', name: 'no_such_tool', args: '{}' }], usage: {} }; };
  await runChatTurn({ person, project: P, text: '', notice: noticeOf({ run: 'pg_1', step: 'complete' }), store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true });
  const entries = await store.readChat('u1', P);
  assert.equal(calls, 1, 'one model call');
  assert.deepEqual(toolsSeen, [], 'no tools offered');
  assert.equal(entries.filter(e => e.role === 'tool' || e.tool_calls).length, 0, 'no tool entry stored');
  assert.equal(entries.at(-1).content, `Your story is complete. ${MAKING_QUESTION}`);
});

test('two identical notices 1 s apart: the second is dropped before any model call', async () => {
  const store = createMemoryStore();
  let calls = 0;
  const callModel = async () => { calls++; return { text: 'Done. What next?', calls: [], usage: {} }; };
  const base = { person, project: P, store, ctx: mkCtx(store), callModel, model: 'm' };
  const notice = noticeOf({ run: 'pg_1', step: 'learning' });
  await runChatTurn({ ...base, text: '', notice });
  const after = (await store.readChat('u1', P)).length;
  await new Promise(resolve => setTimeout(resolve, 1000));
  const again = await runChatTurn({ ...base, text: '', notice });
  assert.equal(again.skipped, true);
  assert.equal(calls, 1, 'the model was called once for the two notices');
  assert.equal((await store.readChat('u1', P)).length, after, 'the repeat appended nothing');
});

// EJ loop: the notice reply kept only the model's question, so "Does that feel close to how you imagine her?" pointed at nothing.
test('a notice reply keeps the suggestion its question leans on, without restating the build step', async () => {
  const { noticeBeat } = await import('./chat.mjs');
  assert.equal(noticeBeat('Your story is being made now. I picture her at a rain-streaked window, ink on her fingers. Does that feel close to how you imagine her?'),
    'I picture her at a rain-streaked window, ink on her fingers. Does that feel close to how you imagine her?');
  assert.equal(noticeBeat('The first step is done. Shall I sketch a few looks from the world of the story, so you can pick one?'), 'Shall I sketch a few looks from the world of the story, so you can pick one?');
  assert.equal(noticeBeat('No question here.'), '');
  const long = 'I picture ' + 'a very long description '.repeat(20) + '. Does that fit?';
  assert.equal(noticeBeat(long), 'Does that fit?');
});

test('a complete notice keeps its warm line naming who and where, and the option lines above its question', async () => {
  const { noticeBeat } = await import('./chat.mjs');
  const text = 'Your story is complete: Ada and Bo, the lighthouse and the harbour town, are all in place.\n\n- A comic\n- A storyboard\n- A video\n\nWhat are we making?';
  assert.equal(noticeBeat(text), 'Your story is complete: Ada and Bo, the lighthouse and the harbour town, are all in place.\n\n- A comic\n- A storyboard\n- A video\n\nWhat are we making?');
  assert.equal(noticeBeat('The second step is done. Shall I sketch the main place of the story first?'), 'Shall I sketch the main place of the story first?');
});
