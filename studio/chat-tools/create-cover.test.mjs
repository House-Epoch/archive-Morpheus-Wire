import test from 'node:test';
import assert from 'node:assert/strict';
import { TOOLS, candidatesFor } from './create-cover.mjs';
import { createMemoryStore } from '../store.mjs';
import { COVER_NEEDS } from '../skills/create-cover/index.mjs';

const P = 'project_julie_opening';
const tool = TOOLS.find(t => t.name === 'cover');
const LEAD = 'Correction from the person, this replaces what the story says: ';

// A graph node as the graph reads return it.
const N = (node, kind, name, fields = {}, extra = {}) => ({ node, kind, name, fields, description: '', ...extra });

// Fake ctx with the real memory store. The graph is a list of nodes; sa() answers the three reads the tool uses.
// Graph notes are recorded (one per fill_fields write). morpheus() records link calls.
function fakeCtx({ graph = [], overview = {}, build = null, builds = [] } = {}) {
  const calls = [];
  const notes = [];
  const links = [];
  const state = { build };
  const store = createMemoryStore();
  return {
    calls, notes, links, state, store, graph, project: P, person: { id: 'u1', email: 'x@example.invalid' },
    activeBuild: () => state.build,
    builds: () => builds,
    async sa(name, args) {
      calls.push(['sa', name, args]);
      if (name === 'story_atom_projects') return { structuredContent: overview };
      if (name === 'story_atom_find') return { structuredContent: { nodes: graph.filter(n => !args.kind || n.kind === args.kind) } };
      if (name === 'story_atom_node') {
        const n = graph.find(x => x.node === args.node);
        if (!n) throw new Error('node_not_found');
        return { structuredContent: { node: n } };
      }
      throw new Error('unexpected ' + name);
    },
    async morpheus(native, args) { links.push([native, args]); return { structuredContent: { ok: true } }; },
    graphNote: {
      status: async () => ({ running: true }),
      start: async () => ({ running: true }),
      note: async (project, { text, kind }) => { notes.push({ text, kind }); return { id: 'inbox_' + notes.length }; },
    },
  };
}

const run = (ctx, a) => tool.handler(ctx, { project_id: P, ...a });
const julie = N('character_julie', 'characters', 'Julie', { appearance: 'a woman with dark hair' }, { time_points: 4 });
const rosa = N('character_rosa', 'characters', 'Rosa', { appearance: 'a tall woman' }, { time_points: 2 });
const mary = N('character_mary', 'characters', 'Mary', {}, { time_points: 1 });
const auntMary = N('character_aunt_mary', 'characters', 'Aunt Mary', {}, { time_points: 3 });
const style = N('media_style_look', 'media_style', 'Look', {});

test('the cover tool is one closed schema with the six actions and a short description', () => {
  assert.equal(tool.params.type, 'object');
  assert.equal(tool.params.additionalProperties, false);
  assert.deepEqual(tool.params.properties.action.enum, ['plan', 'hold', 'held', 'progress', 'match', 'set']);
  assert.ok(tool.description.length < 260, String(tool.description.length));
  const json = JSON.stringify({ type: 'function', function: { name: tool.name, description: tool.description, parameters: tool.params } });
  assert.ok(json.length <= 750, 'cover tool JSON is ' + json.length);
});

test('plan while a build runs: the needs list only, no graph reads', async () => {
  const ctx = fakeCtx({ build: { run_id: 'pg_1', project: P, status: 'running', source_hash: 'h' }, graph: [julie] });
  const r = await run(ctx, { action: 'plan' });
  assert.equal(r.building, true);
  assert.deepEqual(r.needs, COVER_NEEDS);
  assert.equal(r.tell, null);
  assert.equal(ctx.calls.filter(c => c[1] === 'story_atom_find' || c[1] === 'story_atom_node').length, 0);
});

test('plan after the build: needs and the main cast come from the graph and the fill_fields checks', async () => {
  const ctx = fakeCtx({ graph: [julie, rosa, mary, auntMary], overview: { time_points: 10 } });
  const r = await run(ctx, { action: 'plan' });
  assert.equal(r.building, false);
  // Top three by time points: Julie (4), Aunt Mary (3), Rosa (2). Mary (1) is left out.
  assert.deepEqual(r.main_cast.map(c => c.name), ['Julie', 'Aunt Mary', 'Rosa']);
  assert.deepEqual(r.main_cast[0].missing, ['age', 'outfit', 'any marks']);
  assert.ok(r.needs.includes('style (look, palette, rendering)'));
  assert.ok(r.needs.includes('genre and tone'));
  assert.ok(r.needs.includes("Julie's age, outfit and any marks"));
  assert.ok(r.needs.includes('notable props and places'));
  assert.match(r.tell, /^The cover still needs: /);
  assert.equal(JSON.stringify(r).includes('character_julie'), false, 'no ids in the result text');
});

test('plan takes the first three characters when the search has no count', async () => {
  const plain = [N('c1', 'characters', 'Ann'), N('c2', 'characters', 'Ben'), N('c3', 'characters', 'Cy'), N('c4', 'characters', 'Di')];
  const r = await run(fakeCtx({ graph: plain, overview: { style: 'x', genre: 'y', tone: 'z', time_points: 1 } }), { action: 'plan' });
  assert.deepEqual(r.main_cast.map(c => c.name), ['Ann', 'Ben', 'Cy']);
});

test('hold while a build runs: appended as a held note with the contract shape', async () => {
  const ctx = fakeCtx({ build: { run_id: 'pg_1', project: P, status: 'running' } });
  const r = await run(ctx, { action: 'hold', name: 'Julie', fields: { age: 'early 30s' }, text: 'She is in her early thirties.' });
  assert.deepEqual(r, { held: true, id: 'held_1', count: 1, tell: null });
  const [note] = await ctx.store.readHeld('u1', P);
  assert.equal(note.id, 'held_1');
  assert.equal(note.name, 'Julie');
  assert.deepEqual(note.fields, { age: 'early 30s' });
  assert.equal(note.text, 'She is in her early thirties.');
  assert.ok(!Number.isNaN(Date.parse(note.at)));
  assert.equal(ctx.notes.length, 0, 'nothing is written mid-build');
});

test('hold after the graph exists and no build runs: refused with write_now, nothing held', async () => {
  const ctx = fakeCtx({ graph: [julie], overview: { time_points: 5 } });
  const r = await run(ctx, { action: 'hold', name: 'Julie', fields: { age: 'mid 30s' } });
  assert.deepEqual(r, { held: false, write_now: true, tell: null });
  assert.deepEqual(await ctx.store.readHeld('u1', P), []);
});

test('hold before any graph exists is allowed without a build', async () => {
  const ctx = fakeCtx({ overview: { time_points: 0 } });
  const r = await run(ctx, { action: 'hold', name: 'Julie', fields: { wardrobe: 'a green coat' } });
  assert.equal(r.held, true);
});

test('hold refuses fields that fill_fields does not know, and empty holds', async () => {
  const ctx = fakeCtx({ build: { project: P, status: 'running' } });
  await assert.rejects(run(ctx, { action: 'hold', name: 'Julie', fields: { hair: 'red' } }), /invalid_field/);
  await assert.rejects(run(ctx, { action: 'hold', name: 'Julie' }), /nothing_to_hold/);
  await assert.rejects(run(ctx, { action: 'hold', fields: { age: 'x' } }), /name_required/);
});

test('held lists the held notes: id, name and fields', async () => {
  const ctx = fakeCtx({ build: { project: P, status: 'running' } });
  await run(ctx, { action: 'hold', name: 'Julie', fields: { age: 'early 30s' } });
  await run(ctx, { action: 'hold', name: 'Rosa', fields: { wardrobe: 'a grey coat' } });
  const r = await run(ctx, { action: 'held' });
  assert.deepEqual(r.notes.map(n => [n.id, n.name]), [['held_1', 'Julie'], ['held_2', 'Rosa']]);
  assert.deepEqual(r.notes[1].fields, { wardrobe: 'a grey coat' });
  assert.equal(r.tell, null);
});

test('max held notes: 100 per project, the 101st is refused', async () => {
  const ctx = fakeCtx({ build: { project: P, status: 'running' } });
  for (let i = 0; i < 100; i++) await run(ctx, { action: 'hold', name: 'Person ' + i, fields: { age: '30' } });
  assert.equal((await ctx.store.readHeld('u1', P)).length, 100);
  await assert.rejects(run(ctx, { action: 'hold', name: 'One more', fields: { age: '30' } }), /held_limit/);
});

test('progress: new names since the last call, and unheard held names', async () => {
  const ctx = fakeCtx({ build: { project: P, status: 'running' }, graph: [julie] });
  await run(ctx, { action: 'hold', name: 'Rosa', fields: { age: 'early 30s' } });
  const first = await run(ctx, { action: 'progress' });
  assert.equal(first.building, true);
  assert.deepEqual(first.new, ['Julie']);
  assert.deepEqual(first.unheard, ['Rosa']);
  assert.equal(first.seen_count, 1);
  assert.equal(first.tell, null);
  ctx.calls.length = 0;
  ctx.graph.push(rosa);
  const second = await run(ctx, { action: 'progress' });
  assert.deepEqual(second.new, ['Rosa']);
  assert.deepEqual(second.unheard, []);
  assert.equal(second.seen_count, 2);
  const third = await run(ctx, { action: 'progress' });
  assert.deepEqual(third.new, []);
});

test('match single candidate: one fill_fields write to the canonical node id, the note is dropped', async () => {
  const ctx = fakeCtx({ graph: [julie, rosa] });
  await ctx.store.writeHeld('u1', P, [{ id: 'held_1', name: 'Julie', fields: { age: 'early 30s' }, text: 't', at: '2026-10-24T10:00:00.000Z' }]);
  const r = await run(ctx, { action: 'match' });
  assert.equal(ctx.notes.length, 1, 'one graph note for one write');
  assert.ok(ctx.notes[0].text.startsWith(LEAD));
  assert.ok(ctx.notes[0].text.includes("Julie's appearance is now"), ctx.notes[0].text);
  assert.deepEqual(r.written, [{ name: 'Julie', node_name: 'Julie', note_id: 'held_1' }]);
  assert.deepEqual(r.ask, []);
  assert.equal(r.tell, 'Saved what you told me about Julie.');
  assert.deepEqual(await ctx.store.readHeld('u1', P), []);
});

test('match "Mary" against "Mary" and "Aunt Mary": asked, never guessed', async () => {
  const ctx = fakeCtx({ graph: [mary, auntMary] });
  await ctx.store.writeHeld('u1', P, [{ id: 'held_1', name: 'Mary', fields: { age: '60' }, text: 't', at: '2026-10-24T10:00:00.000Z' }]);
  const r = await run(ctx, { action: 'match' });
  assert.equal(ctx.notes.length, 0, 'no write');
  assert.deepEqual(r.ask, [{ id: 'held_1', name: 'Mary', candidates: ['Mary', 'Aunt Mary'] }]);
  assert.equal(r.tell, 'Is Mary the same person as Aunt Mary, or someone else?');
  assert.match(r.tell, /Is Mary the same person as/);
  assert.equal((await ctx.store.readHeld('u1', P)).length, 1, 'the note stays held');
});

test('match with a choice resolves an asked note: one write to the chosen node', async () => {
  const ctx = fakeCtx({ graph: [mary, auntMary] });
  await ctx.store.writeHeld('u1', P, [{ id: 'held_1', name: 'Mary', fields: { age: '60' }, text: 't', at: '2026-10-24T10:00:00.000Z' }]);
  const r = await run(ctx, { action: 'match', choices: { held_1: 'Aunt Mary' } });
  assert.equal(ctx.notes.length, 1);
  assert.ok(ctx.notes[0].text.includes('Aunt Mary'), ctx.notes[0].text);
  assert.deepEqual(r.written.map(w => w.node_name), ['Aunt Mary']);
  assert.deepEqual(await ctx.store.readHeld('u1', P), []);
});

test('match with no node of that name asks whether it is a new character', async () => {
  const ctx = fakeCtx({ graph: [julie] });
  await ctx.store.writeHeld('u1', P, [{ id: 'held_1', name: 'Tomas', fields: { age: '20' }, text: 't', at: '2026-10-24T10:00:00.000Z' }]);
  const r = await run(ctx, { action: 'match' });
  assert.deepEqual(r.ask, [{ id: 'held_1', name: 'Tomas', candidates: [] }]);
  assert.equal(r.tell, 'Is Tomas a new character, or another name?');
  assert.equal(ctx.notes.length, 0);
});

test('match while a build runs: status building, no write', async () => {
  const ctx = fakeCtx({ graph: [julie], build: { project: P, status: 'running' } });
  await ctx.store.writeHeld('u1', P, [{ id: 'held_1', name: 'Julie', fields: { age: '30' }, text: 't', at: '2026-10-24T10:00:00.000Z' }]);
  const r = await run(ctx, { action: 'match' });
  assert.deepEqual(r, { status: 'building', tell: null });
  assert.equal(ctx.notes.length, 0);
});

test('match: a build for another project does not block this one', async () => {
  const ctx = fakeCtx({ graph: [julie], build: { project: 'project_other', status: 'running' } });
  await ctx.store.writeHeld('u1', P, [{ id: 'held_1', name: 'Julie', fields: { age: '30' }, text: 't', at: '2026-10-24T10:00:00.000Z' }]);
  const r = await run(ctx, { action: 'match' });
  assert.equal(r.written.length, 1);
});

test('set: one link call per role, with the media tool call name and argument shape', async () => {
  const ctx = fakeCtx({ graph: [style] });
  const media_id = 'media_0123456789abcdef0123456789abcdef';
  const r = await run(ctx, { action: 'set', media_id });
  assert.equal(r.linked, true);
  assert.equal(ctx.links.length, 2);
  for (const [native, args] of ctx.links) {
    assert.equal(native, 'link_node_media');
    assert.deepEqual(Object.keys(args).sort(), ['idempotency_key', 'media_id', 'node', 'project_id', 'role']);
    assert.equal(args.project_id, P);
    assert.equal(args.media_id, media_id);
    assert.equal(args.node, 'media_style_look');
    assert.match(args.idempotency_key, /^link_[0-9a-f]{24}$/);
  }
  assert.deepEqual(ctx.links.map(([, a]) => a.role), ['cover', 'style_ref']);
  assert.notEqual(ctx.links[0][1].idempotency_key, ctx.links[1][1].idempotency_key);
});

test('set with no style node yet: nothing linked', async () => {
  const ctx = fakeCtx({ graph: [julie] });
  const r = await run(ctx, { action: 'set', media_id: 'media_0123456789abcdef0123456789abcdef' });
  assert.deepEqual(r, { linked: false, tell: null, note: 'no style node yet' });
  assert.equal(ctx.links.length, 0);
});

test('set needs a valid media id', async () => {
  const ctx = fakeCtx({ graph: [style] });
  await assert.rejects(run(ctx, { action: 'set' }), /media_id_required/);
  await assert.rejects(run(ctx, { action: 'set', media_id: 'not-a-media' }), /media_id_required/);
});

test('candidatesFor: equal, name inside the node name, and node name inside the name', () => {
  const nodes = [mary, auntMary, julie];
  assert.deepEqual(candidatesFor(nodes, 'Mary').map(n => n.name), ['Mary', 'Aunt Mary']);
  assert.deepEqual(candidatesFor(nodes, 'Julie Smith').map(n => n.name), ['Julie']);
  assert.deepEqual(candidatesFor(nodes, 'Tomas'), []);
});

test('fixed transcript: three holds during a build, the build finishes, match writes Julie and Rosa and asks about Mary', async () => {
  const ctx = fakeCtx({ graph: [julie, rosa, mary, auntMary], build: { run_id: 'pg_7', project: P, status: 'running', source_hash: 'h7' }, overview: { time_points: 0 } });
  const h1 = await run(ctx, { action: 'hold', name: 'Julie', fields: { age: 'early 30s' }, text: 'Julie is in her early thirties.' });
  const h2 = await run(ctx, { action: 'hold', name: 'Rosa', fields: { wardrobe: 'a grey coat' }, text: 'Rosa wears a grey coat.' });
  const h3 = await run(ctx, { action: 'hold', name: 'Mary', fields: { age: '60' }, text: 'Mary is sixty.' });
  assert.deepEqual([h1.id, h2.id, h3.id], ['held_1', 'held_2', 'held_3']);
  assert.equal(ctx.notes.length, 0);
  ctx.state.build = null;
  const r = await run(ctx, { action: 'match' });
  assert.deepEqual(r.written.map(w => w.name), ['Julie', 'Rosa']);
  assert.equal(ctx.notes.length, 2);
  assert.deepEqual(r.ask.map(a => a.name), ['Mary']);
  assert.match(r.tell, /^Saved what you told me about Julie and Rosa\. Is Mary the same person as/);
  assert.deepEqual((await ctx.store.readHeld('u1', P)).map(n => n.id), ['held_3']);
});

test('progress memory is per person: another person on the same project starts from nothing seen', async () => {
  const Q = 'project_isolation_check';
  const a = fakeCtx({ build: { project: Q, status: 'running' }, graph: [julie] });
  const b = fakeCtx({ build: { project: Q, status: 'running' }, graph: [julie] });
  b.person = { id: 'u2', email: 'other@example.invalid' };
  const go = (ctx) => tool.handler(ctx, { action: 'progress', project_id: Q });
  assert.deepEqual((await go(a)).new, ['Julie']);
  assert.deepEqual((await go(a)).new, []);
  assert.deepEqual((await go(b)).new, ['Julie']);
});

test("the story's look: held with no name during a build, written to the media style node after it, whatever its name", async () => {
  const ctx = fakeCtx({ build: { run_id: 'pg_1', project: P, status: 'running', source_hash: 'h' }, graph: [julie, style] });
  const h = await run(ctx, { action: 'hold', fields: { style_line: 'grainy 90s film, cold colours' }, text: 'Grainy 90s film, cold colours.' });
  assert.equal(h.held, true);
  assert.equal((await ctx.store.readHeld('u1', P))[0].name, 'the story look');
  ctx.state.build = null;
  const m = await run(ctx, { action: 'match' });
  assert.deepEqual(m.written.map(w => w.node_name), ['Look']);
  assert.equal(m.ask.length, 0);
  assert.equal(ctx.notes.length, 1);
  assert.match(ctx.notes[0].text, /grainy 90s film, cold colours/);
});

test('hold errors name the right fields, so a wrong call corrects itself', async () => {
  const ctx = fakeCtx({ build: { run_id: 'pg_1', project: P, status: 'running', source_hash: 'h' } });
  await assert.rejects(run(ctx, { action: 'hold', fields: { julie_look: 'seventeen' } }), /name_required/);
  await assert.rejects(run(ctx, { action: 'hold', name: 'Julie', fields: { julie_look: 'seventeen' } }), /invalid_field: julie_look\. Fields: cast: appearance, age/);
});

test('match "Mary" when the graph has only "Aunt Mary": asked, not written to Aunt Mary', async () => {
  const ctx = fakeCtx({ graph: [julie, auntMary] });
  await ctx.store.writeHeld('u1', P, [{ id: 'held_1', name: 'Mary', fields: { appearance: 'grey bun' }, text: '', at: 'x' }]);
  const m = await run(ctx, { action: 'match' });
  assert.equal(m.written.length, 0);
  assert.deepEqual(m.ask.map(x => x.candidates), [['Aunt Mary']]);
  assert.match(m.tell, /Is Mary the same person as Aunt Mary, or someone else\?/);
  assert.equal(ctx.notes.length, 0);
});

test('hold refuses the story look mixed with a character in one note, and says how to split it', async () => {
  const ctx = fakeCtx({ build: { run_id: 'pg_1', project: P, status: 'running', source_hash: 'h' } });
  await assert.rejects(run(ctx, { action: 'hold', name: 'style and looks', fields: { style_line: 'grainy 90s', wardrobe: 'yellow raincoat' } }), /split_hold: hold the story look alone/);
  assert.deepEqual(await ctx.store.readHeld('u1', P), []);
});

test('hold accepts the field names the model uses: outfit, mark, inside, and style for the story look', async () => {
  const ctx = fakeCtx({ build: { run_id: 'pg_1', project: P, status: 'running', source_hash: 'h' } });
  await run(ctx, { action: 'hold', name: 'Julie', fields: { outfit: 'yellow raincoat', mark: 'a scar on the chin' } });
  await run(ctx, { action: 'hold', name: 'Old Mill', fields: { inside: 'dusty, one bulb' } });
  await run(ctx, { action: 'hold', fields: { style: 'grainy 90s film' } });
  const held = await ctx.store.readHeld('u1', P);
  assert.deepEqual(held.map(n => [n.name, n.fields]), [
    ['Julie', { wardrobe: 'yellow raincoat', marks: 'a scar on the chin' }],
    ['Old Mill', { interior_exterior: 'dusty, one bulb' }],
    ['the story look', { style_line: 'grainy 90s film' }],
  ]);
});

test('hold: look is the story look only with no name; a named character\'s look is its appearance', async () => {
  const ctx = fakeCtx({ build: { run_id: 'pg_1', project: P, status: 'running', source_hash: 'h' } });
  await run(ctx, { action: 'hold', fields: { look: 'grainy, warm palette' } });
  await run(ctx, { action: 'hold', name: 'Rosa', fields: { look: 'a tall woman in grey' } });
  const held = await ctx.store.readHeld('u1', P);
  assert.deepEqual(held.map(n => [n.name, n.fields]), [
    ['the story look', { style_line: 'grainy, warm palette' }],
    ['Rosa', { appearance: 'a tall woman in grey' }],
  ]);
});

test('hold: a story-look note named "the story look" takes the look alias too', async () => {
  const ctx = fakeCtx({ build: { run_id: 'pg_1', project: P, status: 'running', source_hash: 'h' } });
  await run(ctx, { action: 'hold', name: 'the story look', fields: { look: 'grainy, warm palette' } });
  const [note] = await ctx.store.readHeld('u1', P);
  assert.deepEqual(note.fields, { style_line: 'grainy, warm palette' });
});
