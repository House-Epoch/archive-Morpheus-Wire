// N61: every person turn and every notice turn ends with exactly one question (questionGuard). The visible reply is the turn's stored parts, joined
// as transcript() joins them; when that text has no question at its end, the next question is stored as its last part.
import test from 'node:test';
import assert from 'node:assert/strict';
import { oneQuestion, runChatTurn, transcript } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n61_always_question';
const U = 'u61';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
// The page's view of the stream: text deltas are appended, a replace swaps the whole suffix it names (as replaceText does).
const pageOf = events => events.reduce((content, [e, d]) => {
  if (e === 'text') return content + d.delta;
  if (e === 'replace' && d.from && content.endsWith(d.from)) return content.slice(0, content.length - d.from.length) + (d.text ?? '');
  return content;
}, '');
const visibleOf = async store => transcript(await store.readChat(U, P)).filter(m => m.role === 'assistant').map(m => m.content).join('\n\n');
const endsWithQuestion = text => /\?["'”’*_)\s]*$/.test(String(text).trim());
const questionsIn = text => (String(text).match(/\?/g) ?? []).length;

// The tool calls of each nd-24 turn, as the listed tools (projects, skill, cover, build_graph, graph_find).
const PROJECTS = [{ id: 'c1', name: 'projects', args: '{"action":"list"}' }];
const SKILL = [{ id: 'c2', name: 'skill', args: '{"action":"load","name":"cover"}' }];
const COVER = [{ id: 'c3', name: 'cover', args: '{"action":"plan"}' }];
const BUILD = [{ id: 'c4', name: 'build_graph', args: '{"name":"The Lighthouse Keeper\'s Niece","text":"EXT. CLIFF ROAD - DAWN.","from_message":true}' }];
const GRAPH = [{ id: 'c5', name: 'graph_find', args: '{"query":"Julie"}' }];

// One nd-24 turn: the tool-call message carries the nd-24 text, then the final message is empty (the case the log shows).
const turnShape = async ({ text, said, calls }) => {
  const store = createMemoryStore();
  const events = [];
  let n = 0;
  const callModel = async ({ onText }) => {
    n += 1;
    if (n === 1) { onText?.(said); return { text: said, calls, usage: {} }; }
    return { text: '', calls: [], usage: {} };
  };
  await runChatTurn({ person, project: P, text, store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true, send: (e, d) => events.push([e, d]) });
  return { store, events, visible: await visibleOf(store) };
};
// The page gets the same closing question as the store: the page appends stored parts as text, so it is checked for its ending, not its joins.
const assertOneQuestionLast = (visible, events) => {
  assert.ok(oneQuestion(visible), visible);
  assert.equal(questionsIn(visible), 1, visible);
  assert.ok(endsWithQuestion(pageOf(events)), pageOf(events));
  assert.ok(pageOf(events).includes(visible.slice(visible.lastIndexOf('\n') + 1)), pageOf(events));
};

// nd-24 Part A, turn 2: "A storyboard it is. Let's put a cover on it." with projects, skill and cover (skipped in the run).
test('N61 nd-24 A2: the storyboard reply with projects, skill and cover ends with one question', async () => {
  const { events, visible } = await turnShape({ text: 'A storyboard first.', said: 'A storyboard it is. Let\'s put a cover on it.', calls: [...PROJECTS, ...SKILL, ...COVER] });
  assert.ok(visible.startsWith('A storyboard it is. Let\'s put a cover on it.'), visible);
  assertOneQuestionLast(visible, events);
});

// nd-24 Part B, turn 1: the script build, with build_graph (ok in the run). The cost card is not an approval question.
test('N61 nd-24 B1: the build reply with build_graph ends with one question', async () => {
  const { events, visible } = await turnShape({ text: 'Here\'s my script, build it: The Lighthouse Keeper\'s Niece.', said: 'I\'ll build the story from your script now. A cost card will come up, and nothing starts until you press Approve.', calls: BUILD });
  assert.ok(visible.startsWith('I\'ll build the story from your script now.'), visible);
  assertOneQuestionLast(visible, events);
});

// nd-24 Part B, turn 5: the look kept with cover (failed in the run) and the person's deferral.
test('N61 nd-24 B5: the deferral reply with cover (failed) ends with one question', async () => {
  const { events, visible } = await turnShape({ text: 'Your call - suggest one and I\'ll confirm.', said: 'I\'ll keep the lighthouse look, then pick who we picture first.', calls: COVER });
  // N78 (ruling 2): a future-save promise with no save that landed ("I'll keep X, then ...") is a claim, so the sentence is dropped.
  assert.ok(!/I'll keep the lighthouse look/.test(visible), visible);
  assertOneQuestionLast(visible, events);
});

// nd-24 Part B, turn 13: the look noted with cover (ok, skipped, skipped) and graph_find (skipped).
test('N61 nd-24 B13: the look reply with cover (x3) and graph_find ends with one question', async () => {
  // "The look is noted." is a save claim with no save write in the turn: the soft-save and unbacked-save rules drop it (the probe); the question stays.
  const { events, visible } = await turnShape({ text: 'Grainy 90s film, cold blue, a quiet mystery with dread underneath.', said: 'The look is noted. I\'ll see who else is in the story so we can pin the next face.', calls: [...COVER, ...COVER, ...COVER, ...GRAPH] });
  assertOneQuestionLast(visible, events);
});

// nd-24 Part B, turn 15: the storyboard reply with projects and skill ("I'll lock that in").
test('N61 nd-24 B15: the storyboard reply with projects and skill ends with one question', async () => {
  const { events, visible } = await turnShape({ text: 'A storyboard first.', said: 'A storyboard it is. I’ll lock that in and pick up the look we already chose.', calls: [...PROJECTS, ...SKILL] });
  assert.ok(visible.includes('I’ll lock that in'), visible);
  assertOneQuestionLast(visible, events);
});

// The case the invariant missed (N58 checked only for visible text): a provider error mid-stream after a tool-call message stores the streamed
// statement as an interrupted part. The turn then ends with no question, and no later call adds one.
test('N61 a turn cut mid-stream after a tool-call message still ends with one question', async () => {
  const store = createMemoryStore();
  const events = [];
  let n = 0;
  const callModel = async ({ onText }) => {
    n += 1;
    if (n === 1) { onText?.('A storyboard it is. Let\'s put a cover on it.'); return { text: 'A storyboard it is. Let\'s put a cover on it.', calls: PROJECTS, usage: {} }; }
    onText?.('Noted for the story.');
    throw new Error('xAI server_error: upstream reset');
  };
  await runChatTurn({ person, project: P, text: 'A storyboard first.', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true, retryWaits: [0, 0], send: (e, d) => events.push([e, d]) });
  const visible = await visibleOf(store);
  assert.ok(visible.includes('Noted for the story.'), visible);
  assertOneQuestionLast(visible, events);
});

// A turn whose earlier part already asks keeps its one question (N55): no second "?" is added after it.
test('N61 a turn whose earlier part already asks keeps that one question (no second one)', async () => {
  const store = createMemoryStore();
  const events = [];
  let n = 0;
  const callModel = async ({ onText }) => {
    n += 1;
    if (n === 1) { onText?.('Which look should the cover have?'); throw new Error('xAI server_error: upstream reset'); }
    return { text: 'Noted for the story.', calls: [], usage: {} };
  };
  await runChatTurn({ person, project: P, text: 'A storyboard first.', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true, retryWaits: [0, 0], send: (e, d) => events.push([e, d]) });
  const visible = await visibleOf(store);
  assert.equal(questionsIn(visible), 1, visible);
  assert.ok(visible.includes('Which look should the cover have?'), visible);
});

// A notice turn (the Studio speaking) ends with one question even when the model's line has none.
test('N61 a notice turn whose model line has no question ends with one question', async () => {
  const store = createMemoryStore();
  const events = [];
  const callModel = async () => ({ text: 'Your story is complete.', calls: [], usage: {} });
  await runChatTurn({ person, project: P, text: '', notice: { key: 'run_61:complete', step: 'complete' }, store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: true, send: (e, d) => events.push([e, d]) });
  const visible = await visibleOf(store);
  assert.ok(visible.startsWith('Your story is complete.'), visible);
  assertOneQuestionLast(visible, events);
});

// The guard is the switch: with questionGuard off the end-of-turn question is not added (the existing behaviour for the checks that run without it).
test('N61 with questionGuard off the nd-24 shape stores its text as it is (no end-of-turn question)', async () => {
  const store = createMemoryStore();
  let n = 0;
  const callModel = async () => {
    n += 1;
    if (n === 1) return { text: 'A storyboard it is. Let\'s put a cover on it.', calls: PROJECTS, usage: {} };
    return { text: '', calls: [], usage: {} };
  };
  await runChatTurn({ person, project: P, text: 'A storyboard first.', store, ctx: mkCtx(store), callModel, model: 'm', questionGuard: false });
  const visible = await visibleOf(store);
  assert.equal(visible, 'A storyboard it is. Let\'s put a cover on it.');
  assert.equal(endsWithQuestion(visible), false);
});
