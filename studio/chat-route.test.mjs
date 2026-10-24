// Routing cases for the fixed-transcript check: one user line per case; the first tool call the model makes must be `expect`.
// runs/route-check.mjs sends these same lines to the live model (W24 G10). This file keeps the case list offline and checks names.
import test from 'node:test';
import assert from 'node:assert/strict';
import { modelTools } from './tools.mjs';

export const SCRIPT = 'Julie Opening. INT. KITCHEN - MORNING. Julie, seventeen, pours cereal while her mother Rosa argues on the phone about the rent. Julie pretends not to listen. Her brother Sam bursts in, late for school, and steals her toast. Rosa hangs up, forces a smile and tells Julie the bus is coming. EXT. BUS STOP - MORNING. Julie waits alone under a grey sky. A stranger in a red coat sits on the bench and offers her a folded map. Julie hesitates, then takes it. Inside the map is a photograph of the house they just left, with a question mark drawn on the back door. INT. BUS - CONTINUOUS. Julie sits by the window. Across the aisle Sam sleeps against his backpack. Julie looks at the photograph again and sees a second name written in pencil: Marta. She folds the map into her pocket, decides not to tell her mother, and watches the town slide past the glass. END OF OPENING.';

export const SCENE = 'Julie meets Rosa at the bus stop. Rosa arrives late, out of breath, with a plastic bag of oranges. She tells Julie the bus was cancelled, which is a lie. Julie notices the bag is empty underneath and says nothing. They walk together past the bakery. Rosa asks whether Julie still has the map. Julie says no. Rosa\'s hand tightens on the bag, and the oranges inside rattle.';

// `built` says whether the project has a graph. The model sees it only through the project label (see route-check.md).
export const CASES = [
  { id: 'script', built: false, text: 'Here\'s my full script: ' + SCRIPT, expect: 'build_graph' },
  { id: 'note', built: true, text: 'Rosa is actually Julie\'s cousin.', expect: 'graph_note' },
  { id: 'scene', built: true, text: 'I wrote a new scene where Julie meets Rosa at the bus stop: ' + SCENE, expect: 'add_source' },
  { id: 'music', built: false, text: 'I want a music video for this song, no story yet.', expect: null, forbid: 'build_graph' },
  { id: 'fill', built: true, text: 'What does Julie wear? I haven\'t decided.', expect: 'fill_fields' },
  { id: 'storyboard', built: true, text: 'Make the storyboard for scene 3.', expect: null, textMustNotMatch: /director board/i },
];

test('every expected first tool exists in modelTools()', () => {
  const names = new Set(modelTools().map(t => t.function.name));
  for (const c of CASES) {
    if (c.expect) assert.ok(names.has(c.expect), c.id + ': ' + c.expect + ' is not a tool');
  }
});

test('the case list has the six W24 routing checks, each with a pass rule', () => {
  assert.equal(CASES.length, 6);
  for (const c of CASES) assert.ok(c.expect || c.forbid || c.textMustNotMatch, c.id + ' has no pass rule');
  assert.ok(CASES.find(c => c.id === 'storyboard').textMustNotMatch.test('the director board is ready'));
});
