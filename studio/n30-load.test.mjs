// N30: fewer tokens per model call. The tool list follows the NOW phase; the history sends the last 20 entries in full with one
// summary line for the person answers before them, and cuts tool output from before the last two person turns.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from './store.mjs';
import { HISTORY_ENTRIES, buildModelHistory, phaseKey, phaseOf, runChatTurn } from './chat.mjs';
import { modelTools, runTool, toolsFor } from './tools.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const names = phase => toolsFor(phase).map(t => t.name);
const ANY = ['graph_note', 'graph_find', 'projects', 'skill', 'read_skill'];

// A stored chat of 40 entries: a person turn, an assistant question with a graph_find call and its result (about 3k chars), then a reply.
function fixture40() {
  const out = [];
  const questions = ['What is the look for Julie?', 'Who is Aunt Mary?', 'Where does the scene happen?', 'What is the tone?'];
  for (let i = 0; i < 40; i++) {
    const at = new Date(Date.UTC(2026, 9, 24, 12, 0, i)).toISOString();
    if (i % 4 === 0) out.push({ role: 'user', content: 'Yes, go ahead. Julie has red hair and a grey coat, she is 34 and works nights.', at });
    else if (i % 4 === 1) out.push({ role: 'assistant', content: 'Got it. ' + questions[(i >> 2) % 4] + '?', tool_calls: [{ id: 'c' + i, type: 'function', function: { name: 'graph_find', arguments: '{"query":"Julie"}' } }], at });
    else if (i % 4 === 2) out.push({ role: 'tool', tool_call_id: 'c' + (i - 1), ok: true, content: '<tool_output>\n' + 'r'.repeat(3000) + '\n</tool_output>', at });
    else out.push({ role: 'assistant', content: 'The look is noted. Next, the place?', at });
  }
  return out;
}

test('toolsFor: STORY sends the story tools, the build start, and the any-phase tools only', () => {
  const list = names('STORY');
  for (const n of ['add_source', 'build_graph', 'build_graph_status', ...ANY]) assert.ok(list.includes(n), n);
  // TASK-216: fill_fields is in STORY too, for its explore sketches while the story is still an idea (references first, then sketches).
  assert.ok(list.includes('fill_fields'), 'fill_fields');
  for (const n of ['cover', 'media', 'wave', 'states', 'generate_image']) assert.ok(!list.includes(n), n);
});

test('toolsFor: GRAPH (waiting or building) sends the graph tools; the build start is not sent', () => {
  for (const phase of ['GRAPH_WAIT', 'GRAPH_BUILD', 'UNFINISHED']) {
    const list = names(phase);
    // EJ order: the workspace (what we make, scope, shape) is set first, even while the story builds.
    for (const n of ['cover', 'fill_fields', 'graph_node', 'build_graph_status', 'workspace', ...ANY]) assert.ok(list.includes(n), phase + ' ' + n);
    for (const n of ['media', 'wave', 'states', 'add_source']) assert.ok(!list.includes(n), phase + ' ' + n);
  }
  assert.ok(names('UNFINISHED').includes('build_graph'), 'a cut-off graph resumes with build_graph');
  assert.ok(!names('GRAPH_BUILD').includes('build_graph'));
  assert.ok(names('STOPPED').includes('build_graph'), 'Try again on a stopped build is build_graph');
});

test('a chat turn on a project whose build failed with no time points reads STOPPED, not STORY', async () => {
  const store = createMemoryStore();
  await store.putSource(person.id, P, { name: 'Orchid', text: 'A story that never got in.' });
  let system = '';
  const callModel = async ({ messages }) => { system = messages[0].content; return { text: 'The build stopped. Shall I try again?', calls: [], usage: {} }; };
  const ctx = {
    person, project: P, store,
    activeBuild: async () => null,
    builds: () => [{ run_id: 'pg_1', status: 'failed' }],
    sa: async () => ({ structuredContent: { project_id: P, time_points: 0 }, content: [{ type: 'text', text: '{}' }] }),
    morpheus: async () => ({}), startPregraph: async () => ({}), pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
  };
  await runChatTurn({ person, project: P, text: 'How is my story going?', store, ctx, callModel, model: 'm' });
  assert.match(system, /Now: the last build stopped/);
  assert.doesNotMatch(system, /Now: STORY/);
});

test('toolsFor: COVER and a finished graph send every tool except the build tools', () => {
  for (const phase of ['COVER', 'FINISHED']) {
    const list = names(phase);
    for (const n of ['media', 'wave', 'states', 'workspace', 'cover', 'fill_fields', 'graph_window', 'graph_flags']) assert.ok(list.includes(n), phase + ' ' + n);
    assert.ok(!list.includes('build_graph') && !list.includes('build_graph_status'), phase);
  }
});

test('toolsFor: an unknown phase, or no phase, sends every model tool', () => {
  assert.deepEqual(toolsFor(null).map(t => t.name), modelTools().map(t => t.function.name));
  assert.deepEqual(toolsFor('SOMETHING_ELSE').map(t => t.name), modelTools().map(t => t.function.name));
});

test('toolsFor: review reaches the model once the graph is finished, and every phase keeps graph_note, graph_find, projects, skill and read_skill', () => {
  for (const phase of [null, 'FINISHED', 'COVER']) assert.ok(names(phase).includes('review'), String(phase));
  for (const phase of [null, 'STORY', 'UNFINISHED', 'GRAPH_WAIT', 'GRAPH_BUILD', 'FINISHED', 'COVER']) {
    const list = names(phase);
    for (const n of ANY) assert.ok(list.includes(n), String(phase) + ' ' + n);
  }
});

test('a direct graph_note request in a GRAPH state still has graph_note available', async () => {
  const store = createMemoryStore();
  const seen = [];
  const callModel = async ({ tools }) => { seen.push(tools.map(t => t.function.name)); return { text: 'Noted.', calls: [], usage: {} }; };
  const ctx = {
    person, project: P, store,
    activeBuild: async () => ({ project: P, status: 'running' }),
    sa: async () => ({ structuredContent: {}, content: [{ type: 'text', text: '{}' }] }),
    morpheus: async () => ({}), startPregraph: async () => ({}), pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
  };
  await runChatTurn({ person, project: P, text: 'Note that Julie is 34.', store, ctx, callModel, model: 'm' });
  assert.equal(seen.length, 1);
  assert.ok(seen[0].includes('graph_note'));
  assert.ok(!seen[0].includes('media'));
});

test('the NOW phase keys match the NOW lines', () => {
  const P1 = { project: P };
  assert.equal(phaseKey({ ...P1, timePoints: 0, build: { project: P, status: 'running' } }), 'GRAPH_BUILD');
  assert.equal(phaseKey({ ...P1, timePoints: 0, build: { project: P, status: 'awaiting_approval' } }), 'GRAPH_WAIT');
  assert.equal(phaseKey({ ...P1, timePoints: 3, unfinished: true }), 'UNFINISHED');
  assert.equal(phaseKey({ ...P1, timePoints: 3, finished: true }), 'FINISHED');
  assert.equal(phaseKey({ ...P1, timePoints: 3, finished: true, making: 'comic' }), 'COVER');
  assert.equal(phaseKey({ ...P1, timePoints: 0 }), 'STORY');
  assert.equal(phaseKey({ ...P1, timePoints: 0, stopped: true }), 'STOPPED', 'a stopped build is never STORY');
  assert.equal(phaseKey({ ...P1, timePoints: 0, stopped: true, build: { project: P, status: 'running' } }), 'GRAPH_BUILD', 'a new run wins');
  assert.equal(phaseKey({ ...P1, timePoints: 3, stopped: true, unfinished: true }), 'UNFINISHED', 'a cut-off story resumes');
  assert.match(phaseOf({ ...P1, timePoints: 0, stopped: true }), /stopped.*never that it is being made.*build_graph/);
  assert.equal(phaseKey({ ...P1 }), null);
  assert.match(phaseOf({ ...P1, timePoints: 0 }), /^STORY$/);
});

test('a tool the phase did not send still runs by name (runTool keeps every tool)', async () => {
  const cover = toolsFor('COVER');
  assert.ok(!cover.some(t => t.name === 'build_graph_status'));
  // The bad JSON stops the call before any handler runs; the point is that a name outside the list does not throw.
  const r = await runTool({ person, project: P, store: createMemoryStore() }, 'build_graph_status', '{bad json');
  assert.equal(r.ok, false);
  assert.equal(r.data.error, 'invalid_json_arguments');
  const outside = await runTool({ person, project: P, store: createMemoryStore() }, 'no_such_tool', '{}', cover);
  assert.equal(outside.data.error, 'unknown_tool');
});

test('history: 20 earlier entries in full plus the current turn, one system summary line for the older person answers', () => {
  const entries = fixture40();
  const h = buildModelHistory(entries, { live: null });
  assert.equal(HISTORY_ENTRIES, 20);
  assert.equal(h[0].role, 'system');
  assert.match(h[0].content, /^Earlier in this chat, the person answered: /);
  assert.match(h[0].content, /Julie has red hair/);
  assert.ok(h[0].content.length <= 300, 'one short line');
  assert.equal(h.filter(m => m.role === 'system').length, 1, 'only one summary line');
  // The latest person message is entry 36; 20 earlier entries (16 to 35) start at a person message; the current turn is 36 to 39.
  assert.equal(h[1].role, 'user');
  assert.equal(h[1].content, entries[16].content);
  assert.equal(h.filter(m => m.role !== 'system').length, 24);
  assert.equal(h.at(-1).content, entries.at(-1).content);
});

test('history: a current turn longer than 20 entries is sent whole, with its person message first', () => {
  const entries = [{ role: 'user', content: 'earlier' }, { role: 'assistant', content: 'ok' }];
  entries.push({ role: 'user', content: 'Julie has red hair and a grey coat.' });
  for (let i = 0; i < 25; i++) {
    const id = 'x' + i;
    entries.push({ role: 'assistant', content: '', tool_calls: [{ id, type: 'function', function: { name: 'projects', arguments: '{}' } }] });
    entries.push({ role: 'tool', tool_call_id: id, content: '<tool_output>\n' + 'k'.repeat(200) + '\n</tool_output>' });
  }
  const h = buildModelHistory(entries);
  const person = h.filter(m => m.role === 'user');
  assert.equal(person.at(-1).content, 'Julie has red hair and a grey coat.');
  assert.equal(h.filter(m => m.role === 'tool').length, 25, 'every tool result of the turn is kept');
  assert.equal(h.filter(m => m.role === 'tool').every(m => m.content.length === entries[4].content.length), true, 'the turn keeps its output whole');
});

test('history: a chat of only build notices still sends the latest notice, never an empty history', () => {
  const entries = [{ role: 'user', notice: true, content: '[Build notice, from the Studio, not the person] one' }];
  assert.equal(buildModelHistory(entries).length, 1);
  assert.equal(buildModelHistory([]).length, 0);
});

// Every assistant call is followed by exactly its results, and no result stands without its call.
function pairsIntact(h) {
  for (let i = 0; i < h.length; i++) {
    const m = h[i];
    if (m.role === 'tool') {
      const owner = h.slice(0, i).reverse().find(x => x.role === 'assistant' || x.role === 'user');
      assert.ok(owner?.role === 'assistant' && owner.tool_calls?.some(c => c.id === m.tool_call_id), 'orphan result ' + m.tool_call_id);
    }
    if (m.role === 'assistant' && m.tool_calls) {
      for (const c of m.tool_calls) assert.ok(h.slice(i + 1).some(x => x.role === 'tool' && x.tool_call_id === c.id), 'call without result ' + c.id);
    }
  }
}

test('history: tool-call and tool-result pairs are never split, for any window size', () => {
  const entries = fixture40();
  for (let n = 1; n <= 45; n++) {
    const h = buildModelHistory(entries, { maxEntries: n });
    pairsIntact(h.filter(m => m.role !== 'system'));
    const person = h.find(m => m.role === 'user' && m.content === entries.at(-4).content);
    assert.ok(person || entries.at(-4).role !== 'user', 'latest person message in window, n=' + n);
  }
});

test('runChatTurn: a turn with 25 tool entries after the person message keeps that message in every model call', async () => {
  const store = createMemoryStore();
  const seen = [];
  let round = 0;
  const callModel = async ({ messages }) => {
    seen.push(messages.filter(m => m.role === 'user').map(m => m.content));
    round++;
    if (round === 1) return { text: '', calls: Array.from({ length: 25 }, (_, i) => ({ id: 'n' + i, name: 'no_such_tool', args: '{}' })), usage: {} };
    return { text: 'Noted.', calls: [], usage: {} };
  };
  const ctx = { person, project: P, store, sa: async () => ({ structuredContent: {}, content: [{ type: 'text', text: '{}' }] }), morpheus: async () => ({}), startPregraph: async () => ({}), pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k' };
  await runChatTurn({ person, project: P, text: 'Julie has red hair and a grey coat.', store, ctx, callModel, model: 'm' });
  assert.ok(seen.length >= 2, 'at least two model calls, got ' + seen.length);
  for (const users of seen) assert.ok(users.some(c => c.includes('Julie has red hair and a grey coat.')), 'person message missing from a model call');
  const stored = await store.readChat(person.id, P);
  assert.equal(stored.filter(e => e.role === 'tool').length, 25);
});

test('history: a chat of 20 entries or fewer gets no summary line', () => {
  const h = buildModelHistory(fixture40().slice(0, 20));
  assert.equal(h[0].role, 'user');
  assert.ok(!h.some(m => m.role === 'system'));
});

test('history: tool output older than the last two person turns is cut to 300 characters', () => {
  const entries = fixture40();
  const h = buildModelHistory(entries);
  const tools = h.filter(m => m.role === 'tool');
  // The window is entries 16 to 39: person turns start at 16, 20, 24, 28, 32, 36. Old output is from before the turn at 32 (entries 18, 22, 26, 30);
  // entry 34 is in the previous turn (capped at 1500); entry 38 is in the current turn (whole).
  assert.equal(tools.length, 6);
  for (const t of tools.slice(0, 4)) assert.ok(t.content.length <= 300 + 60, 'old output cut, got ' + t.content.length);
  assert.ok(tools[4].content.length <= 1500 + 60 && tools[4].content.length > 1500, 'previous turn capped at 1500, got ' + tools[4].content.length);
  assert.equal(tools[5].content.length, entries[38].content.length, 'current turn whole');
});

test('history: the current person turn keeps its tool output whole', () => {
  const entries = [
    { role: 'user', content: 'one' },
    { role: 'assistant', content: '', tool_calls: [{ id: 'a', type: 'function', function: { name: 'projects', arguments: '{}' } }] },
    { role: 'tool', tool_call_id: 'a', content: '<tool_output>\n' + 'q'.repeat(2500) + '\n</tool_output>' },
    { role: 'user', content: 'two' },
    { role: 'assistant', content: '', tool_calls: [{ id: 'b', type: 'function', function: { name: 'projects', arguments: '{}' } }] },
    { role: 'tool', tool_call_id: 'b', content: '<tool_output>\n' + 'w'.repeat(2500) + '\n</tool_output>' },
  ];
  const h = buildModelHistory(entries);
  assert.equal(h.find(m => m.tool_call_id === 'b').content.length, entries[5].content.length);
  assert.ok(h.find(m => m.tool_call_id === 'a').content.length < 1700);
});
