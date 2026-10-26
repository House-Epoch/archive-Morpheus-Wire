// N82 (loop 41, nc-41 B8 and the lead ruling): a deferral option is the right TYPE for its question. A colour, clothing, hair or age question
// takes its option from its own type only (the script's value, the palette the chat gave, a plain default); a place, a person name or a scene
// is never an option for those, and a colour, clothing or hair word is never an option for a place or a person.
import test from 'node:test';
import assert from 'node:assert/strict';
import { brokenInvariant, deferralOption, optionRepair, questionType } from './chat.mjs';

const at = () => new Date().toISOString();
const A = content => ({ role: 'assistant', content, at: at() });
const Uq = content => ({ role: 'user', content, at: at() });

const PALETTE = 'Grainy 90s film, cold blue, a quiet mystery with dread underneath.';
const DEFER = 'Your call - suggest one and I\'ll confirm.';
const JULIE_HELD = [{ name: 'Julie', fields: {} }];

test('B8: "I\'d go with Lighthouse" for "What color is Julie\'s coat?" is rewritten to the colour option (nd-41 turn B8)', () => {
  const question = "What color is Julie's coat?";
  const reply = "I'd go with Lighthouse.\n\nShall we go with Lighthouse?";
  const said = [PALETTE, DEFER];
  const fixed = optionRepair(reply, question, { held: JULIE_HELD, reply, script: '', said, answered: null, accepted: [] });
  assert.ok(!/lighthouse/i.test(fixed), `still names the lighthouse: ${JSON.stringify(fixed)}`);
  assert.equal(fixed, "I'd go with faded navy.\n\nShall we go with faded navy?");
});

test('B8: the colour option from the chat palette is "faded navy" (nd-41 turn B8)', () => {
  const option = deferralOption("What color is Julie's coat?", { held: JULIE_HELD, reply: "I'd go with Lighthouse.", script: '', said: [PALETTE, DEFER] });
  assert.equal(option, 'faded navy');
});

test('colour: the script\'s stated coat colour is the option when the script gives one', () => {
  const script = 'JULIE (17) pulls a red coat over her shoulders at the rail.';
  const option = deferralOption("What color is Julie's coat?", { held: JULIE_HELD, reply: "I'd go with Lighthouse.", script, said: [PALETTE] });
  assert.equal(option, 'red');
});

test('colour: with no palette given, the plain colour default is "faded navy"', () => {
  const option = deferralOption("What color is Julie's coat?", { held: JULIE_HELD, reply: "I'd go with Lighthouse.", script: '', said: [DEFER] });
  assert.equal(option, 'faded navy');
});

test('clothing: "What does Julie wear?" never takes a place; the default is "a worn wool coat"', () => {
  const option = deferralOption('What does Julie wear?', { held: JULIE_HELD, reply: "I'd go with the lighthouse.", script: '', said: [DEFER] });
  assert.equal(option, 'a worn wool coat');
});

test('clothing: a palette in the chat gives the clothing option its shade', () => {
  const option = deferralOption('What does Julie wear?', { held: JULIE_HELD, reply: "I'd go with the lighthouse.", script: '', said: [PALETTE, DEFER] });
  assert.equal(option, 'a faded navy wool coat');
});

test('hair: the option names hair, never a place; the default is "dark, wind-tangled"', () => {
  const option = deferralOption("What is Julie's hair like?", { held: JULIE_HELD, reply: "I'd go with the lighthouse.", script: '', said: [DEFER] });
  assert.equal(option, 'dark, wind-tangled');
});

test('hair: the script\'s hair value is the option when the script gives one', () => {
  const option = deferralOption("What is Julie's hair like?", { held: JULIE_HELD, reply: '', script: 'JULIE has pale hair, cut short.', said: [DEFER] });
  assert.equal(option, 'pale hair');
});

test('age: "How old is Julie?" takes the script age, never a place', () => {
  const option = deferralOption('How old is Julie?', { held: JULIE_HELD, reply: "I'd go with the lighthouse.", script: 'Julie, seventeen, cycles up the cliff road.', said: [DEFER] });
  assert.equal(option, 'seventeen');
});

test('place: "Which place should we picture first?" takes the held place, never a colour or clothing word', () => {
  const held = [{ name: 'Lighthouse', fields: { interior_exterior: 'EXT' } }];
  const option = deferralOption('Which place should we picture first?', { held, reply: 'I would go with the grey coat.', script: '', said: [PALETTE, DEFER] });
  assert.equal(option, 'Lighthouse');
});

test('place: a colour reply is never the place option (the coat sentence is not a place)', () => {
  const option = deferralOption('Where should we set the first frame?', { held: [], reply: "I'd go with faded navy.", script: '', said: [DEFER] });
  assert.ok(option == null || !/navy/i.test(option), `option was ${JSON.stringify(option)}`);
});

test('person: "Who should we picture first?" never takes a place name', () => {
  const held = [{ name: 'Julie', fields: { hair: 'dark, wind-tangled' } }];
  const option = deferralOption('Who should we picture first?', { held, reply: "I'd go with the lighthouse.", script: '', said: [DEFER] });
  assert.equal(option, 'Julie');
});

test('person: a place name from the reply is refused when no person is held', () => {
  const option = deferralOption('Who should we picture first?', { held: [], reply: "I'd go with the lighthouse.", script: '', said: [DEFER] });
  assert.ok(option == null || !/lighthouse/i.test(option), `option was ${JSON.stringify(option)}`);
});

test('moment: "Which moment should we picture first?" takes the opening scene', () => {
  const option = deferralOption('Which moment should we picture first?', { held: [], reply: '', script: '', said: [DEFER] });
  assert.equal(option, 'the opening scene');
});

test('form: "What are we making: a comic, a storyboard or a video?" takes a form, not a colour', () => {
  const question = 'What are we making: a comic, a storyboard or a video?';
  assert.equal(questionType(question), 'form');
  assert.equal(deferralOption(question, { held: [], reply: "I'd go with faded navy.", script: '', said: [PALETTE, DEFER] }), 'a comic');
});

test('tone: "Which look and feel should we use?" keeps the reply\'s bold look option', () => {
  const question = 'Which look and feel should we use?';
  assert.equal(questionType(question), 'tone');
  assert.equal(deferralOption(question, { held: [], reply: '**Grainy film** is the look I would take.', script: '', said: [DEFER] }), 'Grainy film');
});

test('yes/no: "Shall we picture Julie first?" keeps the reply\'s named option', () => {
  const question = 'Shall we picture Julie first?';
  assert.equal(questionType(question), 'yesno');
  assert.equal(deferralOption(question, { held: [], reply: "I'd go with Julie.", script: '', said: [DEFER] }), 'Julie');
});

test('I4: an accepted "faded navy" is not proposed again as "navy" (the typed colour option is normalised)', () => {
  const history = [
    A('I\'d go with faded navy.\n\nShall we go with faded navy?'),
    Uq('Yes, go ahead.'),
  ];
  const text = 'I\'d go with navy.\n\nShall we go with navy?';
  assert.equal(brokenInvariant(text, { history, held: JULIE_HELD, script: '' }), 4);
});
