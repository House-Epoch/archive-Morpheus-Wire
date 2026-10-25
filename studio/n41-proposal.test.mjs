// N41: a deferral with a proposal ends with the confirm of that proposal (never the open question again); a call that never ran is
// "skipped" in the stored transcript and on the chip, not "failed"; a save that was never tried is not news.
import test from 'node:test';
import assert from 'node:assert/strict';
import { buildModelHistory, dropUnattemptedSaves, isDeferral, oneQuestion, proposalSubject, runChatTurn, transcript } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_chat_lead_test_5_loop_17';
const person = { id: 'u1', email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async (name) => (name === 'story_atom_projects' ? ok({ projects: [{ project_id: P, name: 'Chat Lead Test 5' }] }) : ok({})),
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
  activeBuild: async () => null,
});
const toolCall = (id, name, args) => ({ id, name, args: JSON.stringify(args) });
const lastAssistant = async store => (await store.readChat('u1', P)).filter(e => e.role === 'assistant').at(-1).content;

const OPEN_Q = 'Which scene should we show next?';
const PROPOSAL = 'I\'d show the diner next: the booth in the back, cold light through the window, before anyone speaks.';
const CONFIRM = 'Shall we go with the diner?';
// The stored chat before the person's deferral: the open question was asked, and the person said "Your call".
const deferralHistory = at => [
  { role: 'assistant', content: OPEN_Q, at },
  { role: 'user', content: 'Your call - suggest one and I\'ll confirm.', at },
];

test('N41 deferral: "your call" is a deferral; a plain answer is not', () => {
  assert.equal(isDeferral('Your call - suggest one and I\'ll confirm.'), true);
  assert.equal(isDeferral('you pick'), true);
  assert.equal(isDeferral('The diner, please.'), false);
});

test('N41 deferral: the proposal names a short option for the confirm', () => {
  assert.equal(proposalSubject(PROPOSAL), 'the diner');
  assert.equal(proposalSubject('Shall we go with the coastal look?'), 'the coastal look');
  assert.equal(proposalSubject('How about the grey fog for the sea?'), 'the grey fog for the sea');
  assert.equal(proposalSubject('The diner is nice.'), null);
});

test('N41 deferral + proposal + repeated open question: the final question is the confirm of the proposal', async () => {
  const store = createMemoryStore();
  const at = new Date().toISOString();
  await store.appendChat('u1', P, deferralHistory(at).map(e => ({ ...e })));
  const seen = [];
  const script = [{ text: `${PROPOSAL}\n\n${OPEN_Q}`, calls: [], usage: {} }];
  await runChatTurn({ person, project: P, text: 'Your call - suggest one and I\'ll confirm.', store, ctx: mkCtx(store), callModel: async ({ messages }) => { seen.push(messages); return script.shift(); }, model: 'm', questionGuard: true });
  const reply = await lastAssistant(store);
  assert.equal(seen.length, 1, 'no extra model call');
  assert.ok(reply.endsWith(CONFIRM), reply);
  assert.doesNotMatch(reply, /Which scene/, reply);
  assert.ok(oneQuestion(reply), reply);
});

test('N41 deferral + confirm + "Yes, go ahead.": the topic is answered, so the open question is not asked again', async () => {
  const store = createMemoryStore();
  const at = new Date().toISOString();
  await store.appendChat('u1', P, [...deferralHistory(at), { role: 'assistant', content: `${PROPOSAL}\n\n${CONFIRM}`, at }].map(e => ({ ...e })));
  const script = [{ text: OPEN_Q, calls: [], usage: {} }];
  await runChatTurn({ person, project: P, text: 'Yes, go ahead.', store, ctx: mkCtx(store), callModel: async () => script.shift(), model: 'm', questionGuard: true });
  const reply = await lastAssistant(store);
  assert.doesNotMatch(reply, /Which scene/, reply);
  assert.ok(oneQuestion(reply), reply);
});

test('N41 unanswered call: a tool_call with no result is "skipped" on the chip, not "failed"', () => {
  const entries = [
    { role: 'user', content: 'Show me the diner.', at: 'x' },
    { role: 'assistant', content: 'Let me check.', tool_calls: [{ id: 'c1', type: 'function', function: { name: 'graph_find', arguments: '{}' } }], at: 'x' },
  ];
  const msg = transcript(entries).at(-1);
  assert.equal(msg.tools[0].state, 'skipped');
  assert.equal(msg.tools[0].text, 'Not run');
});

test('N41 unanswered call: a failed result (ok false) is still "failed"; a skipped row is "skipped"', () => {
  const entries = [
    { role: 'assistant', content: '', tool_calls: [{ id: 'c1', type: 'function', function: { name: 'graph_find', arguments: '{}' } }, { id: 'c2', type: 'function', function: { name: 'graph_note', arguments: '{}' } }], at: 'x' },
    { role: 'tool', tool_call_id: 'c1', name: 'graph_find', ok: false, content: '<tool_output>\nnope\n</tool_output>', at: 'x' },
    { role: 'tool', tool_call_id: 'c2', name: 'graph_note', ok: false, skipped: true, content: '<tool_output>\nNot run\n</tool_output>', at: 'x' },
    // N44: the reply text is stored after the results; a message with only chips is never shown.
    { role: 'assistant', content: 'The diner is not on record yet.', at: 'x' },
  ];
  const msg = transcript(entries).at(-1);
  assert.equal(msg.tools.find(t => t.id === 'c1').state, 'failed');
  assert.equal(msg.tools.find(t => t.id === 'c2').state, 'skipped');
});

test('N41 model history: a call with no result is "not run", not an error', () => {
  const entries = [
    { role: 'user', content: 'Show me the diner.', at: 'x' },
    { role: 'assistant', content: '', tool_calls: [{ id: 'c1', type: 'function', function: { name: 'graph_find', arguments: '{}' } }], at: 'x' },
  ];
  const history = buildModelHistory(entries);
  const result = history.find(m => m.role === 'tool' && m.tool_call_id === 'c1');
  assert.ok(result, 'the call keeps its result slot');
  assert.doesNotMatch(result.content, /interrupted|Error/);
  assert.match(result.content, /Not run/);
});

test('N41 save news: "nothing from that pass was saved" is dropped when no write was attempted; the question stays', () => {
  const text = 'Nothing from that pass was saved.\n\nWhich look should it have?';
  assert.equal(dropUnattemptedSaves(text, false), 'Which look should it have?');
  assert.equal(dropUnattemptedSaves('Nothing new was made. The next scene is the diner. Is that right?', false), 'The next scene is the diner. Is that right?');
  assert.equal(dropUnattemptedSaves(text, true), text, 'a write was attempted: the sentence stays');
});

test('N41 save news, turn: with only a read tool, "nothing from that pass was saved" is dropped and the question is kept', async () => {
  const store = createMemoryStore();
  const script = [
    { text: 'Let me look.', calls: [toolCall('c1', 'projects', { action: 'list' })], usage: {} },
    { text: 'Nothing from that pass was saved.\n\nWhich look should it have?', calls: [], usage: {} },
  ];
  await runChatTurn({ person, project: P, text: 'What do we have?', store, ctx: mkCtx(store), callModel: async () => script.shift(), model: 'm', questionGuard: true });
  const reply = await lastAssistant(store);
  assert.doesNotMatch(reply, /saved/, reply);
  assert.ok(reply.endsWith('Which look should it have?'), reply);
  assert.ok(oneQuestion(reply), reply);
});
