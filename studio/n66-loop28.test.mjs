// N66 (loop 28 Part B): a bullet list belongs to its question (B1); a character question's options are characters, never places (B14); pinning and
// matching talk is dropped, and "which one is it" is replaced by the next gap question (B16). Each exact reply runs through runChatTurn, so the
// one store-time guard (guardReply) fixes it as it does live.
import test from 'node:test';
import assert from 'node:assert/strict';
import { answeredTopics, castCues, dropOffTopicLists, DISAMBIG_Q_RE, forwardState, isPlaceName, oneQuestion, ownOptionsKept, PIN_TALK_RE, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

const P = 'project_n66_loop28';
const U = 'u66';
const person = { id: U, email: 'x@example.invalid' };
const ok = data => ({ structuredContent: data, content: [] });
const at = () => new Date().toISOString();
const mkCtx = store => ({
  person, project: P, store,
  sa: async () => ok({ projects: [{ project_id: P, name: 'Julie Opening' }], time_points: 4, living_stage_complete: true }),
  activeBuild: async () => null,
  morpheus: async () => ok({}), startPregraph: async () => ({ run_id: 'pg_1', project_id: P, status: 'awaiting_approval' }),
  pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
});
const lastAssistant = async store => (await store.readChat(U, P)).filter(e => e.role === 'assistant').at(-1).content;
const lastLine = text => String(text).trim().split('\n').at(-1);
const MOOD_LIST = '- Cold and quiet\n- Tense mystery\n- Ghostly and sad';
const SCRIPT = [
  "Here's my script, build it: The Lighthouse Keeper's Niece.",
  'EXT. CLIFF ROAD - DAWN', '', 'Julie, seventeen, cycles up the cliff road with a bag of bread for her Aunt Mary.', '',
  'INT. LIGHTHOUSE - NIGHT', '', 'The lamp burns. Aunt Mary waits at the door.',
].join('\n');

// One reply from the model, as the only model call of the turn.
const replyOnce = reply => async () => ({ text: reply, calls: [], usage: {} });
async function turn(store, text, reply) {
  await runChatTurn({
    person, project: P, text, notice: null, store, ctx: mkCtx(store), model: 'm', questionGuard: true, retryWaits: [0, 0],
    toolWaitMs: 200, clock: () => Date.now(), log: () => undefined, record: async () => undefined,
    callModel: opts => replyOnce(reply)(opts),
  });
  return lastAssistant(store);
}

// --- B1: the list belongs to its question ---

test('N66 B1: mood bullets under "Shall I sketch the main place of the story first?" are dropped; the question is last', () => {
  const b1 = "I'll build this script as it stands. \n\nShall I sketch the main place of the story first?\n\nYour story is being built now. Nothing is saved until you do.\n\n" + MOOD_LIST;
  const out = dropOffTopicLists(b1, []);
  assert.ok(!/- Cold and quiet/.test(out), out);
  assert.ok(!/- Ghostly/.test(out), out);
  assert.ok(out.includes('Shall I sketch the main place of the story first?'), out);
});

test('N66 B1: a list of options under its own question stays (a look question with mood options, a place question with place options)', () => {
  const look = 'Shall I sketch a few looks from the world of the story, so you can pick one?\n\n' + MOOD_LIST;
  assert.equal(dropOffTopicLists(look, []), look);
  assert.equal(ownOptionsKept(look, []), true, 'the options stay under the question: the question is not moved last');
  const place = 'Shall I sketch the main place of the story first?\n\n- The lighthouse\n- The kitchen';
  assert.equal(dropOffTopicLists(place, []), place);
});

test("N66 B1: the person's options under a question with no topic stay (Julie's looks)", () => {
  const julie = 'Which of these is Julie?\n\n- Dark hair, old coat, bag of bread\n- Windblown brown hair, yellow raincoat, muddy boots';
  assert.equal(dropOffTopicLists(julie, []), julie);
});

test('N66 B1: a place list after a place question is kept; a mood list after the same question is not', () => {
  assert.equal(dropOffTopicLists('Shall I sketch the place the story keeps returning to?\n\n- Cliff Road\n- Harbour', []).includes('- Harbour'), true);
  assert.equal(dropOffTopicLists('Shall I sketch the place the story keeps returning to?\n\n' + MOOD_LIST, []).includes('- Tense'), false);
});

// --- B14: a character question's options are characters ---

test('N66 B14: a held place held with a look is not a cast note, so it is never a character option', () => {
  const held = [
    { id: 'h1', name: 'Julie', fields: { role: 'lead', age: '17' } },
    { id: 'h2', name: 'Lighthouse', fields: { appearance: 'peeling white paint, one warm lamp' } },
  ];
  const { lookless } = answeredTopics([], held);
  assert.deepEqual(lookless.map(n => n.name), ['Julie'], 'Lighthouse is a place, not a character without a look');
  assert.deepEqual(forwardState({ held, entries: [] }).lookless.map(n => n.name), ['Julie']);
});

test('N66 B14: place words are never characters; person names are', () => {
  for (const place of ['Lighthouse', 'Cliff Road', 'Kitchen', 'The Gallery', 'Harbour Stairs', 'Village Room', 'Beach House']) assert.equal(isPlaceName(place), true, place);
  for (const person of ['Julie', 'Aunt Mary', 'Evan']) assert.equal(isPlaceName(person), false, person);
});

test('N66 B14: castCues read the character cues of a script (uppercase name before dialogue), not its scene headings or places', () => {
  const script = ['EXT. CLIFF ROAD - DAWN', '', 'JULIE', "I'm late.", '', 'INT. LIGHTHOUSE - NIGHT', '', 'AUNT MARY', 'Come in, love.', '', 'LIGHTHOUSE', 'The lamp is out.'].join('\n');
  assert.deepEqual(castCues(script), ['Julie', 'Aunt Mary']);
});

// --- B16: pinning talk is dropped; a disambiguation question is replaced ---

test('N66 B16: pin and match sentences are dropped, and "Which lighthouse is it?" is never asked', () => {
  assert.equal(PIN_TALK_RE.test('I still need to pin it to the right place before frames can start.'), true);
  assert.equal(PIN_TALK_RE.test('I will match it to the place.'), true);
  assert.equal(PIN_TALK_RE.test('Before anything else moves, we need the look.'), true);
  assert.equal(PIN_TALK_RE.test('That description is the lighthouse itself.'), false);
  assert.equal(PIN_TALK_RE.test('The look now matches your picture, warm and sunlit.'), false, 'a look that matches a picture is not filing talk');
  assert.equal(DISAMBIG_Q_RE.test('Which lighthouse is it?'), true);
  assert.equal(DISAMBIG_Q_RE.test('Which of these is Julie?'), false);
});

test('loop 8: "pin down" and a hairpin are not filing talk; a look question naming someone is that person\'s look', async () => {
  const { questionTopics } = await import('./chat.mjs');
  assert.equal(PIN_TALK_RE.test("Let's pin down how Ada looks first: a slight sixteen-year-old in a grey wool coat."), false);
  assert.equal(PIN_TALK_RE.test('A strand of hair has escaped its pin.'), false);
  assert.equal(PIN_TALK_RE.test('Her silver hair is pinned back.'), false);
  assert.equal(PIN_TALK_RE.test('I pinned it to the wrong place.'), true);
  assert.deepEqual(questionTopics('Shall I sketch how Ada looks?'), ['look:Ada']);
  assert.deepEqual(questionTopics('Does the warm film look fit the story?'), ['look']);
});

test('loop 8: "couldn\'t verify" and "hasn\'t been verified as saved" are status talk the person did not ask for', async () => {
  const { dropVerifyTalk } = await import('./chat.mjs');
  const reply = 'The portrait is now on Ada. I couldn\'t verify that the old picture was removed. The workspace also hasn\'t been verified as saved yet.\n\nShall we sketch Tom next?';
  assert.equal(dropVerifyTalk(reply, 'Use the portrait as her picture.'), 'The portrait is now on Ada.\n\nShall we sketch Tom next?');
  assert.equal(dropVerifyTalk(reply, 'Is it saved?'), reply, 'kept when the person asked');
});
