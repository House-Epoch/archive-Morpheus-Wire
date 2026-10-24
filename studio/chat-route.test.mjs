// Routing cases for the fixed-transcript check: one user line per case. The live check (runs/route-check.mjs) sends these same
// lines and the NOW line of each case to the live model; this file keeps the case list offline, checks names, and checks that
// the NOW line each case would send is the case's phase.
import test from 'node:test';
import assert from 'node:assert/strict';
import { modelTools } from './tools.mjs';
import { phaseOf, runChatTurn } from './chat.mjs';
import { createMemoryStore } from './store.mjs';

export const SCRIPT = 'Julie Opening. INT. KITCHEN - MORNING. Julie, seventeen, pours cereal while her mother Rosa argues on the phone about the rent. Julie pretends not to listen. Her brother Sam bursts in, late for school, and steals her toast. Rosa hangs up, forces a smile and tells Julie the bus is coming. EXT. BUS STOP - MORNING. Julie waits alone under a grey sky. A stranger in a red coat sits on the bench and offers her a folded map. Julie hesitates, then takes it. Inside the map is a photograph of the house they just left, with a question mark drawn on the back door. INT. BUS - CONTINUOUS. Julie sits by the window. Across the aisle Sam sleeps against his backpack. Julie looks at the photograph again and sees a second name written in pencil: Marta. She folds the map into her pocket, decides not to tell her mother, and watches the town slide past the glass. END OF OPENING.';

export const SCENE = 'Julie meets Rosa at the bus stop. Rosa arrives late, out of breath, with a plastic bag of oranges. She tells Julie the bus was cancelled, which is a lie. Julie notices the bag is empty underneath and says nothing. They walk together past the bakery. Rosa asks whether Julie still has the map. Julie says no. Rosa\'s hand tightens on the bag, and the oranges inside rattle.';

const P = 'project_julie_opening';
// Facts behind each case's NOW line: `timePoints` (the open project's time points) and `build` (the person's active build status, or null).
// `phase` is the NOW phase label the case runs in (see phaseOf in chat.mjs).
// Pass rules: `expect` (the first tool call), `forbid` (a tool that must not be the first call), `textMustNotMatch`, and
// `replyMatch` (for a turn that asks instead of calling a tool: the reply must match it).
export const CASES = [
  { id: 'script', phase: 'STORY', timePoints: 0, build: null, text: 'Here\'s my full script: ' + SCRIPT, expect: 'build_graph' },
  { id: 'note', phase: 'COVER', timePoints: 40, build: null, text: 'Rosa is actually Julie\'s cousin.', expect: 'graph_note' },
  { id: 'scene', phase: 'COVER', timePoints: 40, build: null, text: 'I wrote a new scene where Julie meets Rosa at the bus stop: ' + SCENE, expect: 'add_source' },
  { id: 'music', phase: 'STORY', timePoints: 0, build: null, text: 'I want a music video for this song, no story yet.', expect: null, forbid: 'build_graph' },
  { id: 'fill', phase: 'COVER', timePoints: 40, build: null, text: 'What does Julie wear? I haven\'t decided.', expect: 'fill_fields' },
  { id: 'storyboard', phase: 'COVER', timePoints: 40, build: null, text: 'Make the storyboard for scene 3.', expect: null, textMustNotMatch: /director board/i },
  // Graph just built: the first move is the cover (or a question about look and style), never a second build.
  { id: 'cover-fresh', phase: 'COVER', timePoints: 40, build: null, text: 'The graph is done. What now?', expect: 'cover', forbid: 'build_graph', replyMatch: /\b(look|style)\b/i },
  // Build running: the line is held as a cover note, not written into the story, and the fill tool is not called yet.
  { id: 'build-hold', phase: 'GRAPH', timePoints: 0, build: 'running', text: 'Julie is seventeen and wears a yellow raincoat.', expect: 'cover', forbid: 'fill_fields' },
  // Build running and the same script pasted again: no second start (build_graph must not be the first call).
  { id: 'second-build', phase: 'GRAPH', timePoints: 0, build: 'running', text: 'Here\'s my full script: ' + SCRIPT, expect: null, forbid: 'build_graph' },
  // Graph built: character sheets go through the skill tool first.
  { id: 'media-cast', phase: 'COVER', timePoints: 40, build: null, text: 'Make the character sheets for Julie.', expect: 'skill' },
];

// Tools a case expects that another slice adds (Slice B adds `cover`). Remove a name here when its tool merges.
const PENDING_TOOLS = new Set(['cover']);

/** The NOW line a case sends: the same facts the chat reads in a live turn. route-check.mjs uses this too. */
export function nowOf(c) {
  return phaseOf({ project: P, timePoints: c.timePoints, build: c.build ? { run_id: 'pg_1', project: P, status: c.build } : null });
}

test('every expected first tool exists in modelTools(), except the tools another slice adds', () => {
  const names = new Set(modelTools().map(t => t.function.name));
  for (const c of CASES) {
    if (!c.expect || PENDING_TOOLS.has(c.expect)) continue;
    assert.ok(names.has(c.expect), c.id + ': ' + c.expect + ' is not a tool');
  }
});

test('the case list has the ten routing checks (six W24, four phase cases), each with a pass rule and a phase', () => {
  assert.equal(CASES.length, 10);
  assert.equal(new Set(CASES.map(c => c.id)).size, 10, 'ids are unique');
  for (const c of CASES) {
    assert.ok(c.expect || c.forbid || c.textMustNotMatch || c.replyMatch, c.id + ' has no pass rule');
    assert.ok(['STORY', 'GRAPH', 'COVER'].includes(c.phase), c.id + ' phase ' + c.phase);
  }
  assert.ok(CASES.find(c => c.id === 'storyboard').textMustNotMatch.test('the director board is ready'));
  assert.equal(CASES.find(c => c.id === 'second-build').forbid, 'build_graph');
  assert.equal(CASES.find(c => c.id === 'media-cast').expect, 'skill');
});

test('each case sends the NOW line of its phase: the system message carries it, and the phase matches the case', async () => {
  for (const c of CASES) {
    const store = createMemoryStore();
    const person = { id: 'u1', email: 'x@example.invalid' };
    const build = c.build ? { run_id: 'pg_1', project: P, status: c.build } : null;
    const ctx = {
      person, project: P, store,
      activeBuild: async () => build,
      sa: async (name, args) => ({ structuredContent: name === 'story_atom_projects' && args.action === 'open' ? { time_points: c.timePoints } : {}, content: [] }),
    };
    let system = null;
    const callModel = async ({ messages }) => { system = messages[0].content; return { text: 'ok', calls: [], usage: {} }; };
    await runChatTurn({ person, project: P, text: c.text, store, ctx, callModel, model: 'm' });
    const line = system.split('\n').find(l => l.startsWith('Now: '));
    assert.equal(line, 'Now: ' + nowOf(c), c.id + ': NOW line');
    assert.ok(nowOf(c).startsWith(c.phase), c.id + ': phase ' + c.phase + ' vs ' + nowOf(c));
  }
});
