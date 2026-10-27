// N60: the CN59 checker's failing rows as tests (_chat2/runs/cn59.report.md: a1, b1, b1x, b2, e1, g1). A deferral always names a concrete
// option; a yes that starts cast looks or the places stores that step's inner question; "as is." is a complete sentence.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  runChatTurn, deferralOption, dropFragments, PLACE_QUESTION, WORLD_FORWARD,
} from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n60_concrete';
const U = 'u_n60';
const person = { id: U, email: 'probe@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });
const note = (id, name, fields) => ({ id, name, fields, text: '', at: at() });
const lastQ = text => [...String(text).matchAll(/[^.!?\n]*\?/g)].at(-1)?.[0].trim() ?? '';
const JULIE = () => note('held_1', 'Julie', { role: 'lead', age: '17', look: 'thin, dark hair in a wet ponytail, yellow raincoat over a grey hoodie' });
const CLIFF = () => note('held_3', 'Cliff Road', { interior_exterior: 'exterior', lighting: 'fog, cold blue' });
const LIGHT = () => note('held_4', 'the lighthouse', { interior_exterior: 'exterior', lighting: 'dusk, one warm lamp' });
const FEEL_Q = 'Your story is being made now. Which of those is closest to the feel you want?';
const FEEL_ANS = 'Grainy 90s film, cold blue, a quiet mystery with dread underneath.';
const DEFER = "Your call - suggest one and I'll confirm.";

// One person turn against seeded history and held notes (and an optional attached script). Returns the assistant text stored for this turn.
async function turn({ history = [], held = [], script = null, text = '', model = [] }) {
  const store = createMemoryStore();
  if (history.length) await store.appendChat(U, P, history);
  if (held.length) await store.writeHeld(U, P, held);
  if (script) await store.putSource(U, P, { name: 'script.txt', text: script });
  const queue = [...model];
  await runChatTurn({
    person, project: P, text, notice: null, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0], toolWaitMs: 200,
    clock: Date.now, log: () => undefined, record: async () => undefined,
    callModel: async () => {
      const r = queue.length ? queue.shift() : { text: '', calls: [] };
      return { text: r.text ?? '', calls: r.calls ?? [], usage: {} };
    },
  });
  const all = await store.readChat(U, P);
  const idx = all.map(e => e.role).lastIndexOf('user');
  return {
    stored: all.slice(idx + 1).filter(e => e.role === 'assistant' && e.content?.trim()).map(e => e.content).join('\n'),
    lastUser: all[idx],
  };
}
const PLACE_HIST = () => [A(FEEL_Q), Uq(FEEL_ANS), A('Got it.\n\nShall I sketch the main place of the story first?')];
const CLIFF_REPLY = 'The cliff path is the first place we see.\n\nShall I sketch the main place of the story first?';

test('a1: a deferral to the place question names the held place and confirms it', async () => {
  const r = await turn({ history: PLACE_HIST(), held: [JULIE(), CLIFF(), LIGHT()], text: DEFER, model: [{ text: CLIFF_REPLY }] });
  assert.ok(r.stored.includes("I'd go with Cliff Road."), r.stored);
  assert.ok(r.stored.trimEnd().endsWith('Shall we go with Cliff Road?'), r.stored);
  assert.ok(!/\bthat\?/i.test(r.stored), 'the confirm never says "that"');
});

test('b1: a deferral to the place question with no place held names the reply\'s own option', async () => {
  const r = await turn({ history: PLACE_HIST(), held: [JULIE()], text: DEFER, model: [{ text: CLIFF_REPLY }] });
  assert.ok(r.stored.includes("I'd go with the cliff path."), r.stored);
  assert.ok(r.stored.trimEnd().endsWith('Shall we go with the cliff path?'), r.stored);
  assert.ok(!/\bthat\?/i.test(r.stored), 'the confirm never says "that"');
});

test('b1x: the reply asks a different place question; the proposal still names the reply\'s option', async () => {
  const r = await turn({
    history: PLACE_HIST(), held: [JULIE()], text: DEFER,
    model: [{ text: 'The cliff path is the first place we see.\n\nWhich of the places should we start with?' }],
  });
  assert.ok(r.stored.includes("I'd go with the cliff path."), r.stored);
  assert.ok(r.stored.trimEnd().endsWith('Shall we go with the cliff path?'), r.stored);
});

test('b2: a deferral to the cast question with no cast held names the first name in the reply', async () => {
  const history = [A(FEEL_Q), Uq(FEEL_ANS), A('Got it.\n\nShall I sketch the lead character first?')];
  const r = await turn({ history, held: [], text: DEFER, model: [{ text: 'Julie is the one we follow.\n\nShall I sketch the lead character first?' }] });
  assert.ok(r.stored.includes("I'd go with Julie."), r.stored);
  assert.ok(r.stored.trimEnd().endsWith('Shall we go with Julie?'), r.stored);
});

test('e1: a yes that started the places stores the place question, whatever the model asked', async () => {
  const history = [A(FEEL_Q), Uq(FEEL_ANS), A(`Julie's look is noted.\n\n${WORLD_FORWARD}`)];
  const r = await turn({ history, held: [JULIE()], text: 'Yes, go ahead.', model: [{ text: 'Got it.\n\nShall I sketch the opening moment next?' }] });
  assert.equal(r.lastUser.accepted, 'world', 'the yes starts the places step');
  assert.equal(lastQ(r.stored), PLACE_QUESTION, r.stored);
});

test('g1: "as is." and "as it is." after 3+ words are complete; real fragments are still dropped', () => {
  assert.ok(dropFragments('Keep the lamp as is.').includes('Keep the lamp as is.'));
  assert.ok(dropFragments('Let us keep the house as it is.\n\nShall I sketch the main place of the story first?').includes('Let us keep the house as it is.'));
  assert.ok(!dropFragments('The storyboard choice is.\n\nShall I sketch the main place of the story first?').includes('The storyboard choice is.'));
  assert.ok(!dropFragments('Saved to the.\n\nShall I sketch the main place of the story first?').includes('Saved to the.'));
});

test('deferralOption: a held place wins, then the script\'s scene heading, then the reply, then the first name', () => {
  const q = PLACE_QUESTION;
  assert.equal(deferralOption(q, { held: [CLIFF()], script: 'EXT. LIGHTHOUSE - DAY', reply: 'The pier is quiet.' }), 'Cliff Road');
  assert.equal(deferralOption(q, { held: [], script: 'INT. KITCHEN - NIGHT\n\nEXT. CLIFF ROAD - DAY\nFog.', reply: 'The pier is quiet.' }), 'Kitchen');
  assert.equal(deferralOption(q, { held: [], script: '', reply: 'We start at **the harbour** tonight.\n\nWhich place?' }), 'the harbour');
  assert.equal(deferralOption(q, { held: [], script: 'Julie walks in.', reply: 'Good choice.\n\nWhich place?' }), 'Julie');
  assert.equal(deferralOption(q, { held: [], script: '', reply: 'Good choice.\n\nWhich place?', said: [] }), null);
});
