// N39: a yes to a proposal settles its topic (the fallback, the answered note and the repeat check all read it); "noted" is a claim only
// when a note, hold or fill call failed in the turn and none worked.
import test from 'node:test';
import assert from 'node:assert/strict';
import { LOOK_QUESTION, answeredNote, answeredTopic, fallbackQuestion, isNoteCall, localNotes, oneQuestion, proposalOf, runChatTurn, unbackedNote } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const toolCall = (id, name, args) => ({ id, name, args: JSON.stringify(args) });
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Julie Opening' }] }) : ok({})),
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
  activeBuild: async () => null,
});
// A graph_note context whose note call fails (the note did not land).
const failingNoteCtx = store => ({
  ...mkCtx(store),
  graphNote: { status: async () => ({ running: true }), start: async () => ({ running: true }), note: async () => { throw new Error('note_down'); }, receipt: async () => null },
});
const lastAssistant = async store => (await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content;

const PROPOSAL = 'I\'d suggest a grey fog look for the sea. Shall I sketch the main place of the story first?';
const proposalHistory = [
  { role: 'assistant', content: PROPOSAL, at: new Date().toISOString() },
  { role: 'user', content: 'Yes, go ahead.', at: new Date().toISOString() },
];

test('N39 proposal: "I\'d suggest ..." is the proposal sentence; a list alone is not a proposal', () => {
  assert.equal(proposalOf(PROPOSAL), 'I\'d suggest a grey fog look for the sea.');
  assert.equal(proposalOf('Shall we go with the coastal look?'), 'Shall we go with the coastal look?');
  assert.equal(proposalOf('Which one fits?\n- a grey fog\n- a white bank'), null);
});

test('N39 proposal + yes: the topic is answered with the proposal, in the answered note the model reads', () => {
  const note = answeredNote([], proposalHistory);
  assert.match(note, /Asked: "I'd suggest a grey fog look for the sea\."/);
  assert.match(note, /Answered: "Yes, go ahead\."/);
  assert.equal(answeredTopic('Shall I sketch a few looks from the world of the story, so you can pick one?', [{ topic: 'I\'d suggest a grey fog look for the sea.' }]), true);
});

test('N39 proposal + yes: the fallback does not ask the look again; the next gap (a place) is asked', () => {
  const asked = fallbackQuestion({ building: true, cover: true, entries: proposalHistory });
  assert.notEqual(asked, LOOK_QUESTION);
  assert.match(asked, /place/i);
});

test('N39 proposal + yes: the opening is not offered again once the opening was answered', () => {
  // Cast looks and places were accepted, so the comic's storyboard question is the next phase; it starts on the opening, already answered.
  const at = new Date().toISOString();
  const entries = [
    { role: 'assistant', content: 'Shall we pin down how each main character looks next?', at },
    { role: 'user', content: 'Yes, go ahead.', accepted: 'cast_looks', at },
    { role: 'assistant', content: 'Shall we picture the main places next?', at },
    { role: 'user', content: 'Yes, go ahead.', accepted: 'world', at },
    { role: 'assistant', content: 'I\'d suggest the storm opening for the first page.', at },
    { role: 'user', content: 'Yes, go ahead.', at },
  ];
  const asked = fallbackQuestion({ finished: true, making: 'comic', entries });
  assert.equal(asked.includes('opening'), false, asked);
  assert.ok(oneQuestion(asked), asked);
});

test('N39 proposal + yes, turn: the model\'s own look question is replaced by the next gap question, one question, no extra call', async () => {
  const store = createMemoryStore();
  await store.appendChat('u1', P, proposalHistory.map(e => ({ ...e })));
  const seen = [];
  const script = [{ text: 'Shall I sketch a few looks from the world of the story, so you can pick one?', calls: [], usage: {} }];
  await runChatTurn({ person, project: P, text: 'Sure, the other look.', store, ctx: mkCtx(store), callModel: async ({ messages }) => { seen.push(messages); return script.shift(); }, model: 'm', questionGuard: true });
  const reply = await lastAssistant(store);
  assert.equal(seen.length, 1, 'no extra model call');
  assert.ok(oneQuestion(reply), reply);
  assert.doesNotMatch(reply, /look/i, reply);
  assert.ok(seen[0].some(m => String(m.content).includes('Answered: "Yes, go ahead."')), 'the answered note is in the model call');
});

test('N39 claim: a "noted" sentence is removed when graph_note failed and none succeeded', async () => {
  const store = createMemoryStore();
  const script = [
    { text: '', calls: [toolCall('g1', 'graph_note', { action: 'note', text: 'That place is peeling white paint.' })], usage: {} },
    { text: 'That place look is noted. Shall I sketch the main place of the story first?', calls: [], usage: {} },
  ];
  await runChatTurn({ person, project: P, text: 'Peeling white paint, salt-stained windows.', store, ctx: failingNoteCtx(store), callModel: async () => script.shift(), model: 'm', questionGuard: true });
  const rows = (await store.readChat('u1', P)).filter(e => e.role === 'tool');
  assert.equal(rows.at(-1).ok, false, 'the note call failed');
  assert.equal(await lastAssistant(store), 'Shall I sketch the main place of the story first?');
});

test('N39 claim: "noted for when the story is ready" is kept when a cover hold succeeded', async () => {
  const store = createMemoryStore();
  const reply = 'Julie is noted for when the story is ready. Which look fits her?';
  const script = [
    { text: '', calls: [toolCall('c1', 'cover', { action: 'hold', name: 'Julie', fields: { appearance: 'tall, grey coat' } })], usage: {} },
    { text: reply, calls: [], usage: {} },
  ];
  await runChatTurn({ person, project: P, text: 'Julie is the lead, she runs the bakery.', store, ctx: mkCtx(store), callModel: async () => script.shift(), model: 'm', questionGuard: true });
  const rows = (await store.readChat('u1', P)).filter(e => e.role === 'tool');
  assert.equal(rows.at(-1).ok, true, 'the hold succeeded');
  // N58 (B11 rule): the look was just held, so "Which look fits her?" is a repeat of an answered topic; the statement stays and the next gap follows.
  assert.equal(await lastAssistant(store), 'Julie is noted for when the story is ready.\n\nShall I sketch the main place of the story first?');
});

test('N39 claim helpers: a failed note claims; a success, a negation or no failure does not', () => {
  assert.equal(unbackedNote('That look is noted.', { noteFailed: true }), true);
  assert.equal(unbackedNote('I\'ll note it.', { noteFailed: true, noteOk: true }), false);
  assert.equal(unbackedNote('That look isn\'t noted yet.', { noteFailed: true }), false);
  assert.equal(unbackedNote('That look is noted.', {}), false);
  assert.equal(localNotes('That place look is noted. Which place?', { noteFailed: true }), 'Which place?');
  assert.equal(localNotes('Done. Which place?', { noteFailed: true }), 'Done. Which place?');
});

test('N39 claim helpers: graph_note, fill_fields and a cover hold keep a detail; other tools do not', () => {
  assert.equal(isNoteCall('graph_note', '{}'), true);
  assert.equal(isNoteCall('fill_fields', '{}'), true);
  assert.equal(isNoteCall('cover', '{"action":"hold"}'), true);
  assert.equal(isNoteCall('cover', '{"action":"plan"}'), false);
  assert.equal(isNoteCall('projects', '{"action":"making"}'), false);
});
