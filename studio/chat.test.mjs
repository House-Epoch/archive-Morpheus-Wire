import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { SYSTEM, buildModelHistory, loadSkillNotes, runChatTurn, transcript } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name, args) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie Opening' }] }) : ok({})),
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const toolCall = (id, name, args) => ({ id, name, args: JSON.stringify(args) });

test('runChatTurn: tool call then text, persisted and kept across turns', async () => {
  const store = createMemoryStore();
  const seen = [], sent = [], recorded = [];
  const script = [
    { text: 'Let me look.', calls: [toolCall('c1', 'projects', { action: 'list' })], usage: { prompt_tokens: 100, completion_tokens: 5 } },
    { text: 'You have Julie Opening.', calls: [], usage: { prompt_tokens: 150, completion_tokens: 8 } },
    { text: 'Second answer.', calls: [], usage: { prompt_tokens: 200, completion_tokens: 3 } },
  ];
  const callModel = async ({ messages, tools, onText }) => { seen.push(messages); onText('x'); assert.ok(tools.length > 5); return script.shift(); };
  const base = { person, project: P, store, ctx: mkCtx(store), callModel, send: (e, d) => sent.push([e, d]), record: async r => recorded.push(r), model: 'grok-test' };
  await runChatTurn({ ...base, text: 'Which projects?' });
  const entries = await store.readChat('u1', P);
  assert.deepEqual(entries.map(e => e.role), ['user', 'assistant', 'tool', 'assistant']);
  assert.equal(entries[1].tool_calls[0].function.name, 'projects');
  assert.equal(entries[2].tool_call_id, 'c1');
  assert.equal(entries[2].ok, true);
  assert.match(entries[2].content, /^<tool_output>\n/);
  assert.equal(entries[2].structured.projects[0].project_id, P);
  assert.deepEqual(sent.map(s => s[0]).filter(e => e !== 'text'), ['tool', 'tool_result']);
  const modelRec = recorded.filter(r => r.kind === 'model');
  assert.equal(modelRec.length, 2);
  assert.equal(modelRec[0].prompt_tokens, 100);
  assert.equal(modelRec[0].chat, true);
  assert.equal(recorded.find(r => r.kind === 'tool').tool, 'projects');
  assert.equal(seen[0][0].role, 'system');
  await runChatTurn({ ...base, text: 'And then?' });
  const roles = seen[2].map(m => m.role);
  assert.deepEqual(roles, ['system', 'user', 'assistant', 'tool', 'assistant', 'user']);
  assert.equal(seen[2][2].tool_calls[0].id, 'c1');
  assert.equal(seen[2][3].tool_call_id, 'c1');
});

test('runChatTurn: abort stops the loop without error and keeps entries', async () => {
  const store = createMemoryStore();
  const ac = new AbortController();
  let modelCalls = 0;
  const callModel = async () => { modelCalls++; return { text: '', calls: [toolCall('c1', 'projects', { action: 'list' }), toolCall('c2', 'projects', { action: 'list' })], usage: {} }; };
  const send = (e) => { if (e === 'tool_result') ac.abort(); };
  const r = await runChatTurn({ person, project: P, text: 'go', store, ctx: mkCtx(store), callModel, send, signal: ac.signal, model: 'm' });
  assert.equal(r.aborted, true);
  assert.equal(modelCalls, 1);
  const entries = await store.readChat('u1', P);
  assert.deepEqual(entries.map(e => e.role), ['user', 'assistant', 'tool']);
  // the dangling second call is repaired for the next model call
  const hist = buildModelHistory(entries);
  assert.equal(hist.filter(m => m.role === 'tool').length, 2);
  assert.match(hist.at(-1).content, /interrupted/);
});

test('runChatTurn: maxTurns bounds the loop', async () => {
  const store = createMemoryStore();
  let n = 0;
  const callModel = async () => { n++; return { text: '', calls: [toolCall('c' + n, 'projects', { action: 'list' })] }; };
  await runChatTurn({ person, project: P, text: 'go', store, ctx: mkCtx(store), callModel, model: 'm', maxTurns: 3 });
  assert.equal(n, 3);
});

test('buildModelHistory: starts at user, truncates old tool output, repairs dangling calls', () => {
  const call = id => ({ id, type: 'function', function: { name: 'projects', arguments: '{}' } });
  const big = '<tool_output>\n' + 'z'.repeat(5000) + '\n</tool_output>';
  const entries = [
    { role: 'tool', tool_call_id: 'orphan', content: 'x' },
    { role: 'user', content: 'one' },
    { role: 'assistant', content: '', tool_calls: [call('a')] },
    { role: 'tool', tool_call_id: 'a', content: big },
    { role: 'assistant', content: 'done' },
    { role: 'user', content: 'two' },
    { role: 'assistant', content: '', tool_calls: [call('b')] },
    { role: 'tool', tool_call_id: 'b', content: big },
    { role: 'assistant', content: '', tool_calls: [call('c')] },
  ];
  const h = buildModelHistory(entries);
  assert.equal(h[0].role, 'user');
  assert.ok(h.find(m => m.tool_call_id === 'a').content.length < 1700);
  assert.equal(h.find(m => m.tool_call_id === 'b').content.length, big.length);
  assert.match(h.find(m => m.tool_call_id === 'c').content, /Error: interrupted/);
  assert.ok(!h.some(m => m.tool_call_id === 'orphan'));
  const cut = buildModelHistory(entries, { maxEntries: 4 });
  assert.equal(cut[0].role, 'user');
});

test('transcript: merges one reply and runStatus overrides build_graph status', () => {
  const call = (id, name) => ({ id, type: 'function', function: { name, arguments: '{}' } });
  const entries = [
    { role: 'user', content: 'build it' },
    { role: 'assistant', content: 'Asking.', tool_calls: [call('g1', 'build_graph'), call('p1', 'projects')] },
    { role: 'tool', tool_call_id: 'g1', name: 'build_graph', ok: true, content: '<tool_output>\n{}\n</tool_output>', structured: { run_id: 'pg_1', status: 'awaiting_approval' } },
    { role: 'tool', tool_call_id: 'p1', name: 'projects', ok: false, content: '<tool_output>\n{"error":"x"}\n</tool_output>', structured: null },
    { role: 'assistant', content: 'Waiting for you.' },
  ];
  const t = transcript(entries, { runStatus: id => (id === 'pg_1' ? 'running' : null) });
  assert.equal(t.length, 2);
  assert.equal(t[1].content, 'Asking.\n\nWaiting for you.');
  assert.equal(t[1].tools[0].structured.status, 'running');
  assert.equal(t[1].tools[1].state, 'failed');
  assert.equal(t[1].tools[1].text, '{"error":"x"}');
  assert.equal(transcript(entries, { runStatus: () => null })[1].tools[0].structured.status, 'expired');
});

test('transcript: ordered segments keep the lead-in, the tools and the answer apart', () => {
  const call = (id, name) => ({ id, type: 'function', function: { name, arguments: '{}' } });
  const entries = [
    { role: 'user', content: 'go' },
    { role: 'assistant', content: 'Checking.', tool_calls: [call('a', 'projects')] },
    { role: 'tool', tool_call_id: 'a', name: 'projects', ok: true, content: '<tool_output>\n{}\n</tool_output>', structured: null },
    { role: 'assistant', content: '', tool_calls: [call('b', 'media')] },
    { role: 'tool', tool_call_id: 'b', name: 'media', ok: true, content: '<tool_output>\n{}\n</tool_output>', structured: null },
    { role: 'assistant', content: 'All done.' },
  ];
  const m = transcript(entries)[1];
  assert.deepEqual(m.segments, [{ text: 'Checking.' }, { tools: ['a', 'b'] }, { text: 'All done.' }]);
  assert.equal(m.content, 'Checking.\n\nAll done.');
  assert.deepEqual(m.tools.map(t => t.id), ['a', 'b']);
});

test('SYSTEM is compact and carries the rules', () => {
  const s = SYSTEM(P, ['story-atom', 'morpheus-agents']);
  // Budget raised from 4500 to 6000 for the story-first note (W17), then to 6500 when merged with the media rules (looks, shape, image_status).
  // W24b measured 6440 with this P and both skill names (the notes count too: the phase list is part of SYSTEM), 60 under the cap.
  assert.ok(s.length < 6500, 'length ' + s.length);
  assert.match(s, new RegExp(P));
  assert.match(s, /story-atom, morpheus-agents/);
  assert.match(s, /verbatim/);
  assert.match(s, /Approve button on the card/);
  assert.match(s, /generate_image/);
  assert.match(SYSTEM(null, []), /No project is open/);
});

test('SYSTEM carries the media rules: storyboard review in the Studio, references gate, fill_fields trigger, looks line kept', () => {
  const s = SYSTEM(P, ['story-atom']);
  assert.match(s, /Storyboard: the person sees frames as a "storyboard"; review is in the Studio, never in chat\. Never show, name or describe any director board\./);
  assert.match(s, /References \(character, place, prop pictures\) start only after the graph is built and look and style are confirmed\./);
  assert.match(s, /Fill-in, direct call: a question on how a character, place or prop looks or what they wear, an undecided look \("I haven't decided", "make her older"\), or details pictures need: fill_fields first at once; no graph_find\./);
  assert.match(s, /Ask, offer options, write back only their pick\./);
  assert.match(s, /Looks: for outfits, looks or injuries, or before character pictures, use states;/);
});

test('the notes list the phases in order, one exit each', () => {
  const notes = loadSkillNotes(fileURLToPath(new URL('./chat-skills/', import.meta.url)));
  assert.match(notes, /^Phases: idea > treatment > approved > graph > looks > references > storyboard\.$/m);
  const phases = ['- idea, treatment:', '- approved: build_graph.', '- graph: graph_note, add_source, graph reads.', '- looks: states, fill_fields.', '- references: wave (references).', '- storyboard: wave (storyboards).'];
  const at = phases.map(p => notes.indexOf(p));
  assert.ok(at.every(i => i >= 0), 'every phase present: ' + at);
  assert.deepEqual([...at].sort((a, b) => a - b), at);
  assert.equal(notes.match(/Exit: /g).length, 6, 'one exit per phase');
});

test('chat-skills notes carry version: 2 in frontmatter; loadSkillNotes strips it', () => {
  const dir = fileURLToPath(new URL('./chat-skills/', import.meta.url));
  for (const name of ['story-first.md', 'pre-graph.md', 'graph-note.md', 'add-source.md']) {
    const raw = readFileSync(path.join(dir, name), 'utf8').replace(/\r\n/g, '\n');
    assert.match(raw, /^---\n[\s\S]*?\nversion: 2\n[\s\S]*?---\n/, name + ' frontmatter version');
  }
  assert.doesNotMatch(loadSkillNotes(dir), /version: 2/);
});

test('loadSkillNotes strips CRLF and trailing spaces, so SYSTEM carries no \\r', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'notes-crlf-'));
  try {
    await writeFile(path.join(dir, 'a.md'), '---\r\ntitle: x\r\n---\r\nLine one   \r\nLine two\r\n', 'utf8');
    await writeFile(path.join(dir, 'b.md'), 'Old mac\rline\r', 'utf8');
    const notes = loadSkillNotes(dir);
    assert.ok(!notes.includes('\r'), 'notes must not contain \\r');
    assert.equal(notes, 'Line one\nLine two\n\nOld mac\nline');
    const s = SYSTEM(P, ['story-atom'], notes);
    assert.ok(!s.includes('\r'), 'SYSTEM must not contain \\r');
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('SYSTEM states the direct-call rule: the skill tool comes first, no read_skill or graph reads before it', () => {
  const s = SYSTEM(P, ['story-atom']);
  assert.match(s, /Direct-call rule: a message matching a story skill gets that skill tool first, at once; no read_skill or graph reads before it\./);
  assert.match(s, /Story detail or correction \(graph built\): graph_note\./);
  assert.match(s, /New scene or pages: add_source suggest\./);
  assert.match(s, /New full script or an approved treatment: build_graph\./);
  assert.match(s, /read_skill only explains how things work\./);
  assert.match(s, /Fill-in, direct call:/);
});

test('SYSTEM and the notes state the status rule: say the tell line once, end the turn, no repeat status calls', () => {
  const s = SYSTEM(P, ['story-atom']);
  assert.match(s, /Status rule: after confirm, say the build_graph or graph_note "tell" ONCE and END THE TURN; status or receipt at most once per turn, when asked\./);
  assert.match(s, /status or receipt at most once per turn, when asked\./);
  const notes = loadSkillNotes(fileURLToPath(new URL('./chat-skills/', import.meta.url)));
  assert.match(notes, /After confirm, say its "tell" line ONCE and end the turn\./);
  assert.match(notes, /build_graph_status: at most once per turn, only when the person asks/);
  assert.match(notes, /receipt and status: at most once per turn, only when the person asks/);
  assert.doesNotMatch(notes, /status until it reports done/);
});

test('story skill notes: read in name order from the folder; a missing folder adds nothing; SYSTEM appends them', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'chat-skills-'));
  try {
    await writeFile(path.join(dir, 'b-graph-note.md'), '# Graph note\n');
    await writeFile(path.join(dir, 'a-pre-graph.md'), '# Pre-graph\n');
    await writeFile(path.join(dir, 'skip.txt'), 'not a note');
    assert.equal(loadSkillNotes(dir), '# Pre-graph\n\n# Graph note');
    assert.equal(loadSkillNotes(path.join(dir, 'missing')), '');
    assert.match(SYSTEM(P, [], '# Pre-graph'), /\n\nHow to run the story skills\n# Pre-graph$/);
    assert.doesNotMatch(SYSTEM(P, [], ''), /How to run the story skills/);
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('attached script: a long one is referenced only; the model never sees its text; the transcript shows the message and a chip', async () => {
  const store = createMemoryStore();
  const secret = 'JULIE: a line only the attachment holds. ' + 'filler '.repeat(4000);
  assert.ok(secret.length > 20000);
  await store.putSource('u1', P, { name: 'julie.txt', text: secret });
  let seen;
  const callModel = async ({ messages }) => { seen = messages; return { text: 'Got it.', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, store, ctx: mkCtx(store), callModel, model: 'm', text: 'Graph this.', attachment: { name: 'julie.txt', words: 4008 } });
  const user = seen.find(m => m.role === 'user').content;
  assert.match(user, /Attached file "julie.txt" \(4008 words\)\. The Studio holds the exact text/);
  assert.match(user, /only when the person asks to add it to the story or build the graph/);
  assert.ok(!JSON.stringify(seen).includes('only the attachment holds'));
  const entries = await store.readChat('u1', P);
  assert.ok(!JSON.stringify(entries).includes('only the attachment holds'));
  const t = transcript(entries);
  assert.equal(t[0].content, 'Graph this.');
  assert.deepEqual(t[0].attachment, { name: 'julie.txt', words: 4008 });
});

test('attached script: a short one is read in this turn, and the transcript still shows only what the person typed', async () => {
  const store = createMemoryStore();
  const notes = 'Our town is Brindle Hollow.\nThe bell rings at dusk.';
  await store.putSource('u1', P, { name: 'notes.md', text: notes });
  let seen;
  const callModel = async ({ messages }) => { seen = messages; return { text: 'Brindle Hollow.', calls: [], usage: {} }; };
  await runChatTurn({ person, project: P, store, ctx: mkCtx(store), callModel, model: 'm', text: 'What town is in my notes?', attachment: { name: 'notes.md', words: 9 } });
  const user = seen.find(m => m.role === 'user').content;
  assert.match(user, /^What town is in my notes\?\n\n\[Attached file "notes.md" \(9 words\):\nOur town is Brindle Hollow\./);
  assert.match(user, /Answer from this text\. Pass attached: true to add_source or build_graph for the pasted script, or attachment_id .* only when the person asks/);
  assert.ok(!/Attached script/.test(user));
  const t = transcript(await store.readChat('u1', P));
  assert.equal(t[0].content, 'What town is in my notes?');
});

test('attached script: a short one is answered from the text on the next turn too', async () => {
  const store = createMemoryStore();
  await store.putSource('u1', P, { name: 'notes.md', text: 'Our town is Brindle Hollow.' });
  const seen = [];
  const callModel = async ({ messages }) => { seen.push(messages); return { text: 'ok', calls: [], usage: {} }; };
  const base = { person, project: P, store, ctx: mkCtx(store), callModel, model: 'm' };
  await runChatTurn({ ...base, text: 'Read this.', attachment: { name: 'notes.md', words: 4 } });
  await runChatTurn({ ...base, text: 'And now?' });
  const earlier = seen[1].find(m => m.role === 'user' && /Attached file/.test(m.content));
  assert.match(earlier.content, /Our town is Brindle Hollow\./);
});
