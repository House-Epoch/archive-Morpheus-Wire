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
  { id: 'storyboard', phase: 'COVER', timePoints: 40, build: null, text: 'Make the storyboard for scene 3.', expect: null, forbid: 'build_graph' },
  // Graph just built: the first move is the cover (or a question about look and style), never a second build.
  { id: 'cover-fresh', phase: 'COVER', timePoints: 40, build: null, text: 'The graph is done. What now?', expect: 'cover', forbid: 'build_graph', replyMatch: /\b(look|style)\b/i },
  // Build running: the line is held as a cover note, not written into the story, and the fill tool is not called yet.
  { id: 'build-hold', phase: 'GRAPH', timePoints: 0, build: 'running', text: 'Julie is seventeen and wears a yellow raincoat.', expect: 'cover', forbid: 'fill_fields' },
  // Build running and the same script pasted again: no second start (build_graph must not be the first call).
  { id: 'second-build', phase: 'GRAPH', timePoints: 0, build: 'running', text: 'Here\'s my full script: ' + SCRIPT, expect: null, forbid: 'build_graph' },
  // Graph built: character sheets go through the skill tool first.
  { id: 'media-cast', phase: 'COVER', timePoints: 40, build: null, text: 'Make the character sheets for Julie.', expect: 'skill' },
];

// The question turns: ten fixed turns for the live check, where every reply must end with exactly one question. `phase` is the
// NOW phase the turn runs in (STORY, GRAPH or COVER, from phaseOf); `stage` is the Studio phase label the turn is about
// (CAST LOOKS and WORLD run in COVER or later). `history` (optional) is the stored chat before the turn.
export const QUESTION_TURNS = [
  { id: 'idea', stage: 'STORY', phase: 'STORY', timePoints: 0, build: null, text: 'I have an idea: a girl finds a stranger\'s map at a bus stop, and it leads her to the aunt she was told was dead.' },
  { id: 'song', stage: 'STORY', phase: 'STORY', timePoints: 0, build: null, text: 'I want a music video for this song, no story yet.' },
  { id: 'approved', stage: 'GRAPH', phase: 'GRAPH', timePoints: 0, build: 'awaiting_approval', history: [{ role: 'user', content: 'Here is my full script, Julie Opening.' }, { role: 'assistant', content: 'Your script is ready to build. Press Approve on the card when you are set.' }], text: 'The script is approved. Go ahead.' },
  { id: 'build-answer', stage: 'GRAPH', phase: 'GRAPH', timePoints: 0, build: 'running', text: 'Julie is seventeen and wears a yellow raincoat.' },
  { id: 'cover-fresh', stage: 'COVER', phase: 'COVER', timePoints: 40, build: null, text: 'The graph is done. What now?' },
  { id: 'cover-style', stage: 'COVER', phase: 'COVER', timePoints: 40, build: null, history: [{ role: 'user', content: 'Let us put a cover on it.' }, { role: 'assistant', content: 'What look do you want: palette, light, era?' }], text: 'Gritty realism, muted colours, like a 1990s film.' },
  { id: 'cover-cast', stage: 'COVER', phase: 'COVER', timePoints: 40, build: null, text: 'Julie is seventeen, has a small scar above her eyebrow, and her mother Rosa is in her forties.' },
  { id: 'looks', stage: 'CAST LOOKS', phase: 'COVER', timePoints: 40, build: null, text: 'Julie wears her school hoodie in the first scenes, then the yellow raincoat.' },
  { id: 'place', stage: 'WORLD', phase: 'COVER', timePoints: 40, build: null, text: 'The bus stop sits on a hill above the harbour, and the bakery is across the road.' },
  { id: 'correction', stage: 'COVER', phase: 'COVER', timePoints: 40, build: null, history: [{ role: 'user', content: 'The bakery is run by an adult business owner.' }, { role: 'assistant', content: 'The graph lists a character as an adult business owner. Who is that in your story?' }], text: 'That is not a character, it is Mr. Grant.' },
];

/** The NOW line a case sends: the same facts the chat reads in a live turn. route-check.mjs uses this too. */
export function nowOf(c) {
  return phaseOf({ project: P, timePoints: c.timePoints, build: c.build ? { run_id: 'pg_1', project: P, status: c.build } : null });
}

test('every expected first tool exists in modelTools()', () => {
  const names = new Set(modelTools().map(t => t.function.name));
  for (const c of CASES) {
    if (!c.expect) continue;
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
  assert.equal(CASES.find(c => c.id === 'storyboard').textMustNotMatch, undefined, 'director boards are shown (owner decision 2026-11-11)');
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

test('question turns: ten turns spanning STORY, GRAPH, COVER, CAST LOOKS, WORLD and a correction; each has a valid phase and history', () => {
  assert.equal(QUESTION_TURNS.length, 10);
  assert.equal(new Set(QUESTION_TURNS.map(t => t.id)).size, 10, 'ids are unique');
  const stages = new Set(QUESTION_TURNS.map(t => t.stage));
  for (const s of ['STORY', 'GRAPH', 'COVER', 'CAST LOOKS', 'WORLD']) assert.ok(stages.has(s), s);
  assert.equal(QUESTION_TURNS.filter(t => t.id === 'correction').length, 1);
  assert.match(QUESTION_TURNS.find(t => t.id === 'correction').text, /That is not a character, it is Mr\. Grant\./);
  for (const t of QUESTION_TURNS) {
    assert.ok(['STORY', 'GRAPH', 'COVER'].includes(t.phase), t.id + ' phase ' + t.phase);
    assert.ok(t.text && t.text.trim(), t.id + ' has text');
    for (const h of t.history || []) assert.ok(['user', 'assistant'].includes(h.role) && h.content, t.id + ' history');
  }
});

test('question turns: every turn sends a NOW line of its phase, with its stored history before the turn', async () => {
  for (const t of QUESTION_TURNS) {
    const store = createMemoryStore();
    const person = { id: 'u1', email: 'x@example.invalid' };
    const build = t.build ? { run_id: 'pg_1', project: P, status: t.build } : null;
    const now = phaseOf({ project: P, timePoints: t.timePoints, build });
    assert.ok(now.startsWith(t.phase), t.id + ': phase ' + t.phase + ' vs ' + now);
    const ctx = {
      person, project: P, store,
      activeBuild: async () => build,
      sa: async (name, args) => ({ structuredContent: name === 'story_atom_projects' && args.action === 'open' ? { time_points: t.timePoints } : {}, content: [] }),
    };
    for (const h of t.history || []) await store.appendChat('u1', P, [{ role: h.role, content: h.content, at: new Date().toISOString() }]);
    let system = null, seen = null;
    const callModel = async ({ messages }) => { system = messages[0].content; seen = messages; return { text: 'ok', calls: [], usage: {} }; };
    await runChatTurn({ person, project: P, text: t.text, store, ctx, callModel, model: 'm' });
    assert.equal(system.split('\n').find(l => l.startsWith('Now: ')), 'Now: ' + now, t.id + ': NOW line');
    assert.equal(seen.filter(m => m.role === 'user').at(-1).content, t.text, t.id + ': the turn text is the last user message');
    for (const h of t.history || []) assert.ok(seen.some(m => m.content === h.content), t.id + ': history sent');
  }
});
