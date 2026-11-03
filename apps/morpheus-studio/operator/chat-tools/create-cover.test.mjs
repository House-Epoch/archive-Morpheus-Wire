import '../test-fast-image-gate.mjs';   // first: no real 10 s image spacing in tests
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { TOOLS, candidatesFor } from './create-cover.mjs';
import { createFileStore, createMemoryStore } from '../store.mjs';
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
      if (name === 'story_atom_workspace') return { structuredContent: { id: args.workspace_id } };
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

test('the cover tool is one closed schema with its seven actions and a short description', () => {
  assert.equal(tool.params.type, 'object');
  assert.equal(tool.params.additionalProperties, false);
  // EJ checkpoint 1: style_ref sets the picked sketch as the story's style reference.
  assert.deepEqual(tool.params.properties.action.enum, ['plan', 'hold', 'held', 'progress', 'match', 'sketch', 'set', 'style_ref']);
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
  // EJ: the cover waits for the cast's looks and a main place; with no place in the graph, "a main place" is a need.
  assert.ok(r.needs.includes('a main place'));
  assert.equal(r.ready, false);
  assert.match(r.tell, /^Before the cover: /);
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
  assert.deepEqual(r, { held: true, id: 'held_1', count: 1, tell: 'Noted for when your story is ready.' });
  const [note] = await ctx.store.readHeld('u1', P);
  assert.equal(note.id, 'held_1');
  assert.equal(note.name, 'Julie');
  assert.deepEqual(note.fields, { age: 'early 30s' });
  assert.equal(note.text, 'She is in her early thirties.');
  assert.ok(!Number.isNaN(Date.parse(note.at)));
  assert.equal(ctx.notes.length, 0, 'nothing is written mid-build');
});

test('hold after the graph exists and no build runs: written now on the node of that name, nothing held', async () => {
  const ctx = fakeCtx({ graph: [julie], overview: { time_points: 5 } });
  const r = await run(ctx, { action: 'hold', name: 'Julie', fields: { age: 'mid 30s' } });
  assert.equal(r.written, true);
  assert.equal(r.node_name, 'Julie');
  assert.deepEqual(await ctx.store.readHeld('u1', P), []);
  // No node of that name: the chat is told to write it itself.
  const none = await run(ctx, { action: 'hold', name: 'Nobody Here', fields: { age: '40' } });
  assert.deepEqual(none, { held: false, write_now: true, tell: null });
});

test('hold before any graph exists is allowed without a build', async () => {
  const ctx = fakeCtx({ overview: { time_points: 0 } });
  const r = await run(ctx, { action: 'hold', name: 'Julie', fields: { wardrobe: 'a green coat' } });
  assert.equal(r.held, true);
});

test('hold keeps a word with no field as note text (never refused), and refuses empty holds', async () => {
  const ctx = fakeCtx({ build: { project: P, status: 'running' } });
  // "hair" is an everyday name for appearance now (EJ loop); a word with no field is kept as note text (EJ loop 7).
  const kept = await run(ctx, { action: 'hold', name: 'Julie', fields: { favourite_song: 'red' } });
  assert.equal(kept.held, true);
  assert.equal((await ctx.store.readHeld('u1', P)).at(-1).text, 'favourite song: red');
  await assert.doesNotReject(run(ctx, { action: 'hold', name: 'Julie', fields: { hair: 'red' } }));
  await assert.doesNotReject(run(ctx, { action: 'hold', fields: { visual_style: 'grainy live action', mood: 'tense' } }));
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

// A message the person sends in this project's chat, stored as runChatTurn stores it (one new turn).
const say = (ctx, content = 'ok') => ctx.store.appendChat('u1', P, [{ role: 'user', content, at: new Date().toISOString() }]);
const MARY_HELD = [{ id: 'held_1', name: 'Mary', fields: { age: '60' }, text: 't', at: '2026-10-24T10:00:00.000Z' }];

test('a choice in the same turn as the ask is refused: nothing written, the error says ask first', async () => {
  const ctx = fakeCtx({ graph: [mary, auntMary] });
  await say(ctx, 'Mary is sixty.');
  await ctx.store.writeHeld('u1', P, MARY_HELD);
  const asked = await run(ctx, { action: 'match' });
  assert.deepEqual(asked.ask, [{ id: 'held_1', name: 'Mary', candidates: ['Mary', 'Aunt Mary'] }]);
  const r = await run(ctx, { action: 'match', choices: { held_1: 'Aunt Mary' } });
  assert.equal(ctx.notes.length, 0, 'no write on a same-turn choice');
  assert.deepEqual(r.written, []);
  assert.deepEqual(r.refused, [{ id: 'held_1', name: 'Mary', error: 'ask_first: ask the person which one they mean, then match again with their answer.' }]);
  assert.deepEqual(r.ask.map(a => a.name), ['Mary'], 'the question is still open');
  assert.equal((await ctx.store.readHeld('u1', P))[0].id, 'held_1', 'the note stays held');
});

test('a choice with no ask on record is refused the same way', async () => {
  const ctx = fakeCtx({ graph: [mary, auntMary] });
  await say(ctx);
  await ctx.store.writeHeld('u1', P, MARY_HELD);
  const r = await run(ctx, { action: 'match', choices: { held_1: 'Aunt Mary' } });
  assert.equal(ctx.notes.length, 0);
  assert.match(r.refused[0].error, /^ask_first: /);
});

test('a choice after a new person message is written to the chosen node', async () => {
  const ctx = fakeCtx({ graph: [mary, auntMary] });
  await say(ctx, 'Mary is sixty.');
  await ctx.store.writeHeld('u1', P, MARY_HELD);
  await run(ctx, { action: 'match' });
  await say(ctx, 'Aunt Mary.');
  const r = await run(ctx, { action: 'match', choices: { held_1: 'Aunt Mary' } });
  assert.equal(ctx.notes.length, 1);
  assert.ok(ctx.notes[0].text.includes('Aunt Mary'), ctx.notes[0].text);
  assert.deepEqual(r.written.map(w => w.node_name), ['Aunt Mary']);
  assert.deepEqual(r.refused, []);
  assert.deepEqual(await ctx.store.readHeld('u1', P), []);
});

test('a repeated match in the same turn keeps the ask at its first turn, so the next message still answers it', async () => {
  const ctx = fakeCtx({ graph: [mary, auntMary] });
  await say(ctx);
  await ctx.store.writeHeld('u1', P, MARY_HELD);
  await run(ctx, { action: 'match' });
  await run(ctx, { action: 'match' });
  await say(ctx, 'Aunt Mary.');
  const r = await run(ctx, { action: 'match', choices: { held_1: 'Aunt Mary' } });
  assert.deepEqual(r.written.map(w => w.node_name), ['Aunt Mary']);
});

test('a choice naming no candidate is not written and asks again', async () => {
  const ctx = fakeCtx({ graph: [mary, auntMary] });
  await say(ctx);
  await ctx.store.writeHeld('u1', P, MARY_HELD);
  await run(ctx, { action: 'match' });
  await say(ctx, 'Her?');
  const r = await run(ctx, { action: 'match', choices: { held_1: 'Julie' } });
  assert.equal(ctx.notes.length, 0);
  assert.deepEqual(r.ask.map(a => a.name), ['Mary']);
});

test('held notes and pending asks survive a store reload', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'cover-held-'));
  try {
    const first = fakeCtx({ graph: [mary, auntMary] });
    first.store = createFileStore(dir);
    await first.store.appendChat('u1', P, [{ role: 'user', content: 'Mary is sixty.', at: '2026-10-24T10:00:00.000Z' }]);
    await first.store.writeHeld('u1', P, MARY_HELD);
    await run(first, { action: 'match' });
    // A fresh store on the same folder: the restart.
    const second = fakeCtx({ graph: [mary, auntMary] });
    second.store = createFileStore(dir);
    const held = await second.store.readHeld('u1', P);
    assert.equal(held.length, 1);
    assert.deepEqual(held[0].ask, { turns: 1, candidates: ['Mary', 'Aunt Mary'] });
    const same = await run(second, { action: 'match', choices: { held_1: 'Aunt Mary' } });
    assert.deepEqual(same.refused.map(r => r.id), ['held_1'], 'still the same turn after the restart');
    await second.store.appendChat('u1', P, [{ role: 'user', content: 'Aunt Mary.', at: '2026-10-24T10:01:00.000Z' }]);
    const next = await run(second, { action: 'match', choices: { held_1: 'Aunt Mary' } });
    assert.deepEqual(next.written.map(w => w.node_name), ['Aunt Mary']);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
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
  // EJ: opened through Morpheus Wire for this project (ownership), linked there (cover, and the look), then written into Story Atom.
  assert.deepEqual(ctx.calls.find(([, name, args]) => name === 'story_atom_projects' && args.action === 'cover')[2], { action: 'cover', project_id: P, cover: { media_id } });
  assert.deepEqual(ctx.links[0], ['get_media_delivery', { project_id: P, media_id }]);
  ctx.links.shift();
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
});

test('set: a Story Atom without the cover action yet keeps the Morpheus Wire link alone; its own refusals are passed on', async () => {
  const media_id = 'media_0123456789abcdef0123456789abcdef';
  const old = fakeCtx({ graph: [style] });
  const sa = old.sa.bind(old);
  old.sa = async (name, args) => (name === 'story_atom_projects' && args.action === 'cover' ? Promise.reject(new Error('invalid_arguments: action')) : sa(name, args));
  await run(old, { action: 'set', media_id });
  assert.deepEqual(old.links.filter(([native]) => native === 'link_node_media').map(([, a]) => a.role), ['cover', 'style_ref']);
  const refused = fakeCtx({ graph: [style] });
  const sa2 = refused.sa.bind(refused);
  refused.sa = async (name, args) => (name === 'story_atom_projects' && args.action === 'cover' ? Promise.reject(new Error('NO_SUCH_PROJECT')) : sa2(name, args));
  await assert.rejects(() => run(refused, { action: 'set', media_id }), /NO_SUCH_PROJECT/);
  // A picture this person cannot open in Morpheus Wire never reaches Story Atom.
  const foreign = fakeCtx({ graph: [style] });
  foreign.morpheus = async native => { if (native === 'get_media_delivery') throw new Error('media_not_found'); return { structuredContent: { ok: true } }; };
  await assert.rejects(() => run(foreign, { action: 'set', media_id }), /media_not_found/);
  assert.ok(!foreign.calls.some(([, name, args]) => name === 'story_atom_projects' && args.action === 'cover'));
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

test('the story\'s look with no media style node yet: held, not asked, not written, and not reported as saved', async () => {
  const ctx = fakeCtx({ build: { run_id: 'pg_1', project: P, status: 'running', source_hash: 'h' }, graph: [julie] });
  await run(ctx, { action: 'hold', fields: { style_line: 'grainy 90s film, cold colours' }, text: 'Grainy 90s film, cold colours.' });
  ctx.state.build = null;
  const m = await run(ctx, { action: 'match' });
  assert.deepEqual(m.waiting, [{ id: 'held_1', name: 'the story look', reason: 'no_style_node_yet' }]);
  assert.deepEqual(m.written, []);
  assert.deepEqual(m.ask, []);
  // EJ checkpoint 1: the build makes no look node, so the look is sent once as a story note (Graph Note files its node).
  assert.equal(ctx.notes.length, 1);
  assert.match(JSON.stringify(ctx.notes[0]), /The story's look, its media style: style line: grainy 90s film, cold colours\./);
  await run(ctx, { action: 'match' });
  assert.equal(ctx.notes.length, 1, 'sent once, not on every match');
  assert.equal(m.tell, 'The story\'s look is noted, not saved yet; it waits for your story to be ready.');
  assert.doesNotMatch(m.tell, /graph|held|\d/i);
  assert.doesNotMatch(m.tell, /Saved/);
  assert.equal((await ctx.store.readHeld('u1', P)).length, 1, 'the look stays held until its node exists');
  // Once the node exists, the next match writes it.
  ctx.graph.push(style);
  const later = await run(ctx, { action: 'match' });
  assert.deepEqual(later.written.map(w => w.node_name), ['Look']);
  assert.deepEqual(later.waiting, []);
});

test('hold with no name still asks for one; a name inside a key is that name; an unknown field under a name is kept as text', async () => {
  const ctx = fakeCtx({ build: { run_id: 'pg_1', project: P, status: 'running', source_hash: 'h' } });
  await assert.rejects(run(ctx, { action: 'hold', fields: { appearance: 'seventeen' } }), /name_required/);
  const r = await run(ctx, { action: 'hold', fields: { julie_look: 'seventeen' } });
  assert.equal(r.held, true);
  assert.deepEqual((await ctx.store.readHeld('u1', P)).at(-1).fields, { appearance: 'seventeen' });
  const t = await run(ctx, { action: 'hold', name: 'Julie', fields: { mood_today: 'quiet' } });
  assert.equal(t.held, true);
  assert.equal((await ctx.store.readHeld('u1', P)).at(-1).text, 'mood today: quiet');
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

test('hold splits the story look from a character in one note: the look part to the story look', async () => {
  const ctx = fakeCtx({ build: { run_id: 'pg_1', project: P, status: 'running', source_hash: 'h' } });
  const r = await run(ctx, { action: 'hold', name: 'Julie', fields: { style_line: 'grainy 90s', wardrobe: 'yellow raincoat' } });
  assert.equal(r.held, true);
  const notes = await ctx.store.readHeld('u1', P);
  assert.deepEqual(notes.map(n => [n.name, n.fields]), [['the story look', { style_line: 'grainy 90s' }], ['Julie', { wardrobe: 'yellow raincoat' }]]);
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

// EJ checkpoint 1: the picked sketch becomes the story's style reference: held while the story builds, linked by match after.
test('style_ref: held with the story look during the build, linked to the look node by match after', async () => {
  const ctx = fakeCtx({ build: { run_id: 'pg_1', project: P, status: 'running', source_hash: 'h' } });
  const uploads = [];
  ctx.exploreMedia = async id => { uploads.push(id); return { media_id: 'media_' + 'a'.repeat(32) }; };
  await assert.rejects(run(ctx, { action: 'style_ref', explore_id: 'nope' }), /picture_required/);
  const held = await run(ctx, { action: 'style_ref', explore_id: 'ex_0123456789ab' });
  assert.equal(held.held, true);
  assert.deepEqual(uploads, ['ex_0123456789ab']);
  const [note] = await ctx.store.readHeld('u1', P);
  assert.equal(note.name, 'the story look');
  assert.equal(note.style_ref, 'media_' + 'a'.repeat(32));
});

// EJ: a picture held by name while the story built (a picked sketch, no details) lands on the node of exactly that name once it is ready.
test('match: a held picture-only note is linked as the icon of the node with exactly its name, and the note is dropped', async () => {
  const ada = N('character_ada', 'characters', 'Ada', {});
  const terrace = N('location_ada_terrace', 'locations', "Ada's terrace", {});
  const ctx = fakeCtx({ graph: [ada, terrace] });
  const MEDIA = 'media_' + 'b'.repeat(32);
  await ctx.store.writeHeld('u1', P, [{ id: 'held_1', name: 'Ada', fields: {}, text: '', pictures: [{ media_id: MEDIA, role: 'icon' }], at: '2026-10-24T10:00:00.000Z' }]);
  // Both nodes are candidates for "Ada"; a picture-only note says nothing of its kind, so the exact name wins and nothing is asked.
  assert.deepEqual(candidatesFor([ada, terrace].map(n => ({ id: n.node, name: n.name, kind: n.kind })), 'Ada').map(c => c.name), ['Ada', "Ada's terrace"]);
  const r = await run(ctx, { action: 'match' });
  assert.deepEqual(r.written, [{ name: 'Ada', node_name: 'Ada', note_id: 'held_1' }]);
  assert.deepEqual(r.ask, []);
  assert.deepEqual(r.failed, []);
  assert.equal(ctx.links.length, 1, 'one link');
  const [native, args] = ctx.links[0];
  assert.equal(native, 'link_node_media');
  // The person's picture is the node's base (rebase), so a later detail edit keeps it.
  const key = 'link_' + createHash('sha256').update([P, 'character_ada', MEDIA, 'icon:base', ''].join('|')).digest('hex').slice(0, 24);
  assert.deepEqual(args, { project_id: P, media_id: MEDIA, node: 'character_ada', role: 'icon', rebase: true, idempotency_key: key });
  assert.equal(ctx.notes.length, 0, 'no details held: no graph note');
  assert.deepEqual(await ctx.store.readHeld('u1', P), []);
});

// EJ: a picture the person gives can be the look too. A built story has no look node (the build makes none), so one is filed through
// Story Atom's forms, the picture is linked to it as the style reference through Morpheus (which checks the picture is the person's),
// and the workspace is pointed at it. "the story look" by name goes the same way.
test('style_ref: a given picture on a built story with no look node files the look node and links the picture to it', async () => {
  const ctx = fakeCtx({ overview: { current_workspace_id: 'workspace_film', time_points: 10 } });
  const sa = ctx.sa.bind(ctx);
  ctx.sa = async (name, args) => {
    if (name === 'story_atom_change') { ctx.calls.push(['sa', name, args]); ctx.graph.push(N('media_style_the_story_look', 'media_style', 'The story look', {})); return { structuredContent: { written: 1 } }; }
    if (name === 'story_atom_workspace') { ctx.calls.push(['sa', name, args]); return { structuredContent: { id: args.workspace_id } }; }
    return sa(name, args);
  };
  const MEDIA = 'media_' + 'c'.repeat(32);
  // The header's Style pillar reads the project's workspace (no conversation here): the sheet set tells it to read again.
  let changed = 0;
  ctx.workspaceChanged = async () => { changed++; };
  const r = await run(ctx, { action: 'style_ref', media_id: MEDIA, fields: { style_line: 'warm sunlit film photograph, grain, deep indigo and red' } });
  assert.equal(r.linked, true);
  assert.equal(changed, 1);
  const change = ctx.calls.find(([, name]) => name === 'story_atom_change');
  assert.deepEqual(change[2].forms.media_style[0], { name: 'The story look', style_line: 'warm sunlit film photograph, grain, deep indigo and red', description: 'warm sunlit film photograph, grain, deep indigo and red' });
  // The picture goes through Morpheus's link (its ownership check), never written raw into Story Atom. (The stub's sheet has no media
  // id, so the clean picture is the style reference.)
  ctx.links.splice(0, ctx.links.length, ...ctx.links.filter(([native]) => native === 'link_node_media'));
  assert.equal(ctx.links.length, 1);
  assert.equal(ctx.links[0][0], 'link_node_media');
  assert.equal(ctx.links[0][1].node, 'media_style_the_story_look');
  assert.equal(ctx.links[0][1].role, 'style_ref');
  assert.equal(ctx.links[0][1].media_id, MEDIA);
  const ws = ctx.calls.filter(([, name]) => name === 'story_atom_workspace').map(([, , args]) => args);
  assert.deepEqual(ws, [{ project_id: P, action: 'style', workspace_id: 'workspace_film', media_style: 'media_style_the_story_look' }]);
  assert.equal(ws.some(args => 'style_ref' in args), false, 'no raw media id written to the workspace');
  // By name: "the story look" is the style reference, not a node picture (the look node now exists, so it is linked again, keyed).
  const { pictureTo } = await import('./create-cover.mjs');
  const again = await pictureTo(ctx, P, { name: 'the story look', media_id: MEDIA, role: 'icon' });
  assert.equal(again.linked, true);
  assert.equal(ctx.links.filter(([native]) => native === 'link_node_media').every(([, args]) => args.role === 'style_ref'), true);
});

// EJ loop 7: on a built story the look's tone and genre (sent in groups) were held and refused. They are written to the look node now.
test('hold on a built story: grouped look fields are flattened and written to the look node at once', async () => {
  const look = N('media_style_the_story_look', 'media_style', 'The story look', {});
  const ctx = fakeCtx({ graph: [look], overview: { time_points: 5 } });
  const writes = [];
  const fillTool = (await import('./fill-fields.mjs')).TOOLS.find(t => t.name === 'fill_fields');
  const orig = fillTool.handler;
  fillTool.handler = async (c, args) => { writes.push(args); return { accepted: true }; };
  try {
    const r = await run(ctx, { action: 'hold', name: 'the story look', fields: { style: { genre: 'seaside mystery', genre_and_tone: 'wistful, quietly tense' } } });
    assert.equal(r.written, true);
    assert.deepEqual(writes, [{ action: 'write', node: 'media_style_the_story_look', fields: { style_line: 'genre: seaside mystery; tone: wistful, quietly tense' }, project_id: P }]);
    assert.deepEqual(await ctx.store.readHeld('u1', P), [], 'nothing held');
  } finally { fillTool.handler = orig; }
});

test('plan: the look counts as set from the look node (its style reference picture or style line), genre and tone from it too', async () => {
  const look = N('media_style_the_story_look', 'media_style', 'The story look', { genre: 'seaside mystery', tone: 'wistful' });
  look.media = [{ role: 'style_ref', media_id: 'media_' + 'e'.repeat(32) }];
  const ctx = fakeCtx({ graph: [look], overview: { time_points: 5 } });
  const r = await run(ctx, { action: 'plan' });
  assert.equal(r.needs.includes('style (look, palette, rendering)'), false);
  assert.equal(r.needs.includes('genre and tone'), false);
  const bare = fakeCtx({ graph: [], overview: { time_points: 5 } });
  const r2 = await run(bare, { action: 'plan' });
  assert.equal(r2.needs.includes('style (look, palette, rendering)'), true);
});

// EJ loop 7, the live call: a built story, the look's genre and tone with a detail that fits no field. The look is written, the detail
// goes to the story's notes inbox, and nothing is refused.
test('hold on a built story: look fields written, an unknown detail noted for the story, nothing refused', async () => {
  const look = N('media_style_the_story_look', 'media_style', 'The story look', {});
  const ctx = fakeCtx({ graph: [look], overview: { time_points: 5 } });
  const fillTool = (await import('./fill-fields.mjs')).TOOLS.find(t => t.name === 'fill_fields');
  const orig = fillTool.handler;
  fillTool.handler = async () => ({ accepted: true });
  try {
    const r = await run(ctx, { action: 'hold', name: 'The Story', fields: { genre: 'seaside mystery', tone: 'quietly tense', main_place: 'the lighthouse across the bay' } });
    assert.equal(r.written, true);
    assert.equal(r.noted, true);
    assert.deepEqual(ctx.notes, [{ text: 'The Story: main place: the lighthouse across the bay', kind: 'note' }]);
  } finally { fillTool.handler = orig; }
});

test('plan: with the look set and the cast pictured, the cover is ready and the references come with it (the look first)', async () => {
  const STYLE = 'media_' + '1'.repeat(32), ADA = 'media_' + '2'.repeat(32), PLACE = 'media_' + '3'.repeat(32);
  const look = N('media_style_the_story_look', 'media_style', 'The story look', { style_line: 'warm film photograph; tone: wistful' });
  look.media = [{ role: 'style_ref', media_id: STYLE }];
  const hero = N('character_hero', 'characters', 'Hero', {}, { time_points: 9 });
  hero.media = [{ role: 'icon', media_id: ADA }];
  const place = N('location_hall', 'locations', 'Hall', {}, { time_points: 5 });
  place.media = [{ role: 'reference', media_id: PLACE }];
  const ctx = fakeCtx({ graph: [look, hero, place], overview: { time_points: 9 } });
  const r = await run(ctx, { action: 'plan' });
  assert.equal(r.ready, true);
  assert.deepEqual(r.references, [STYLE, ADA, PLACE]);
  assert.match(r.tell, /^Ready for cover options: cover sketch now/);
  assert.deepEqual(r.cover_place, { name: 'Hall', looks: '' });
});

test('cover sketch: portrait options from the locked look, cast and place; refused with what is missing until then', async () => {
  const look = N('media_style_the_story_look', 'media_style', 'The story look', { style_line: 'warm film photograph; tone: wistful' });
  look.media = [{ role: 'style_ref', media_id: 'media_' + '1'.repeat(32) }];
  const hero = N('character_hero', 'characters', 'Hero', { appearance: 'tall, grey coat' }, { time_points: 9 });
  hero.media = [{ role: 'icon', media_id: 'media_' + '2'.repeat(32) }];
  const hall = N('location_hall', 'locations', 'Hall', { description: 'a lantern-lit hall' }, { time_points: 5 });
  const sent = [];
  const ctx = fakeCtx({ graph: [look, hero, hall], overview: { time_points: 9 } });
  ctx.explore = async options => { sent.push(...options); return options.map((o, i) => ({ id: 'ex_' + String(i).padStart(12, '0'), label: o.label })); };
  const r = await run(ctx, { action: 'sketch' });
  assert.equal(r.explore.length, sent.length);
  assert.ok(sent.every(o => o.size === '1024x1536'), 'portrait');
  assert.match(sent[0].prompt, /Hero \(tall, grey coat\)/);
  assert.match(sent[0].prompt, /Hall \(a lantern-lit hall\)/);
  assert.match(sent[0].prompt, /movie cover poster in portrait format with the project title/);
  const bare = fakeCtx({ graph: [look, N('character_x', 'characters', 'X', {}, { time_points: 3 })], overview: { time_points: 3 } });
  bare.explore = async () => { throw new Error('not called'); };
  const no = await run(bare, { action: 'sketch' });
  assert.equal(no.ready, false);
  assert.match(no.tell, /^Before cover options: /);
});

test('cover sketch: not connected and unreachable give their notices, and the options are sent tagged as cover', async () => {
  const look = N('media_style_the_story_look', 'media_style', 'The story look', { style_line: 'warm film photograph; tone: wistful' });
  look.media = [{ role: 'style_ref', media_id: 'media_' + '1'.repeat(32) }];
  const hero = N('character_hero', 'characters', 'Hero', { appearance: 'tall, grey coat' }, { time_points: 9 });
  hero.media = [{ role: 'icon', media_id: 'media_' + '2'.repeat(32) }];
  const hall = N('location_hall', 'locations', 'Hall', { description: 'a lantern-lit hall' }, { time_points: 5 });
  for (const code of ['explore_not_connected', 'explore_unreachable']) {
    const ctx = fakeCtx({ graph: [look, hero, hall], overview: { time_points: 9 } });
    ctx.explore = async () => { throw Object.assign(new Error(code), { code }); };
    const r = await run(ctx, { action: 'sketch' });
    assert.equal(r.ready, false, code);
    assert.equal('explore' in r, false, code);
    assert.match(r.tell, /Here are the choices in words: The lead in front and The place\./, code);
  }
  const ctx = fakeCtx({ graph: [look, hero, hall], overview: { time_points: 9 } });
  const sent = [];
  ctx.explore = async options => { sent.push(...options); return options.map((o, i) => ({ id: 'ex_' + String(i).padStart(12, '0'), label: o.label })); };
  await run(ctx, { action: 'sketch' });
  assert.ok(sent.length && sent.every(o => o.kind === 'cover'), 'cover folder');
});

test('cover set from a picked option keeps the person\'s style picture as the look', async () => {
  const look = N('media_style_the_story_look', 'media_style', 'The story look', {});
  look.media = [{ role: 'style_ref', media_id: 'media_' + '1'.repeat(32) }];
  const ctx = fakeCtx({ graph: [look], overview: { time_points: 3 } });
  ctx.exploreMedia = async () => ({ media_id: 'media_' + '9'.repeat(32) });
  const r = await run(ctx, { action: 'set', explore_id: 'ex_0123456789ab' });
  assert.deepEqual(r.roles, ['cover']);
  // The picked sketch is stored and linked through Morpheus Wire (a project-owned media id), then Story Atom gets that id, never a URL.
  assert.deepEqual(ctx.links.map(([, a]) => a.role), ['cover']);
  const cover = ctx.calls.find(([, name, args]) => name === 'story_atom_projects' && args.action === 'cover')[2].cover;
  assert.deepEqual(cover, { media_id: 'media_' + '9'.repeat(32) });
});

test('style_ref: the one chosen picture is composed into the style reference, the clean pick stays as a reference', async () => {
  const sharp = (await import('sharp')).default;
  const png = await sharp({ create: { width: 64, height: 48, channels: 3, background: '#888' } }).png().toBuffer();
  const look = N('media_style_the_story_look', 'media_style', 'The story look', {});
  const ctx = fakeCtx({ graph: [look], overview: { time_points: 3, current_workspace_id: 'workspace_film' } });
  const CLEAN = 'media_' + 'a'.repeat(32), SHEET = 'media_' + 'b'.repeat(32);
  const uploads = [];
  ctx.exploreMedia = async () => ({ media_id: CLEAN });
  ctx.exploreBytes = async () => png;
  const link = ctx.morpheus;
  ctx.morpheus = async (native, args) => (native === 'compose_style_sheet' ? (uploads.push(args), { structuredContent: { media_id: SHEET } }) : link(native, args));
  await ctx.store.appendChat('u1', P, [{ role: 'tool', name: 'fill_fields', ok: true, structured: { type: 'style', explore: [1, 2, 3, 4, 5, 6].map(i => ({ id: 'ex_00000000000' + i, label: 'cell ' + i })) } }]);
  const r = await run(ctx, { action: 'style_ref', explore_id: 'ex_000000000001' });
  assert.equal(r.linked, true);
  // Morpheus Wire gets ONE picture: the chosen sketch, as base64 PNG, for the workspace (the trial's other cells are never sent).
  assert.equal(uploads.length, 1);
  assert.equal(uploads[0].workspace_id, 'workspace_film');
  assert.equal(uploads[0].selected_by_person, true);
  assert.equal(uploads[0].pictures.length, 1);
  assert.equal(uploads[0].pictures[0].mime_type, 'image/png');
  assert.equal(uploads[0].pictures[0].data_base64, png.toString('base64'));
  const roles = ctx.links.map(([, args]) => [args.role, args.media_id]);
  assert.deepEqual(roles, [['style_ref', SHEET], ['reference', CLEAN]]);
});

test('style_ref: several approved ids (older cards) still send ONE picture, the first, to compose_style_sheet', async () => {
  const sharp = (await import('sharp')).default;
  const png = await sharp({ create: { width: 64, height: 48, channels: 3, background: '#888' } }).png().toBuffer();
  const look = N('media_style_the_story_look', 'media_style', 'The story look', {});
  const ctx = fakeCtx({ graph: [look], overview: { time_points: 3, current_workspace_id: 'workspace_film' } });
  const SHEET = 'media_' + 'b'.repeat(32), asked = [], fetched = [];
  ctx.exploreMedia = async () => ({ media_id: 'media_' + 'a'.repeat(32) });
  ctx.exploreBytes = async id => { fetched.push(id); return png; };
  const link = ctx.morpheus;
  ctx.morpheus = async (native, args) => (native === 'compose_style_sheet' ? (asked.push(args), { structuredContent: { media_id: SHEET } }) : link(native, args));
  const ids = [1, 2, 3, 4, 5, 6].map(i => 'ex_00000000000' + i);
  await run(ctx, { action: 'style_ref', explore_id: ids[0], explore_ids: ids });
  assert.equal(asked.length, 1);
  assert.equal(asked[0].pictures.length, 1);
  assert.deepEqual([...new Set(fetched)], [ids[0]]);
});

// EJ: the look's pictures stay current when its words change after them (rebase), and a picture a newer one replaced is never the look again
// (loop 7: the line read from style.png marked the new sheet stale, and the replaced picture of Ada came back as the look).
test('style_ref: the sheet and the clean pick are linked as plain links, never a rebase (it would mark the other look pictures stale)', async () => {
  const sharp = (await import('sharp')).default;
  const png = await sharp({ create: { width: 64, height: 48, channels: 3, background: '#888' } }).png().toBuffer();
  const look = N('media_style_the_story_look', 'media_style', 'The story look', {});
  const ctx = fakeCtx({ graph: [look], overview: { time_points: 3, current_workspace_id: 'workspace_film' } });
  const CLEAN = 'media_' + 'a'.repeat(32), SHEET = 'media_' + 'b'.repeat(32);
  ctx.exploreBytes = async () => png;
  const link = ctx.morpheus;
  ctx.morpheus = async (native, args) => (native === 'compose_style_sheet' ? { structuredContent: { media_id: SHEET } } : link(native, args));
  await run(ctx, { action: 'style_ref', media_id: CLEAN });
  const links = ctx.links.map(([, a]) => a);
  assert.deepEqual(links.map(a => [a.role, a.media_id, a.rebase]), [['style_ref', SHEET, undefined], ['reference', CLEAN, undefined]]);
  const key = 'link_' + createHash('sha256').update([P, look.node, CLEAN, 'reference', ''].join('|')).digest('hex').slice(0, 24);
  assert.equal(links[1].idempotency_key, key);
});

test('the look picture is the newest link not replaced: a stale newer one beats an older current one, a replaced one never counts', async () => {
  const OLD = 'media_' + '1'.repeat(32), NEW = 'media_' + '2'.repeat(32), SHEET = 'media_' + '3'.repeat(32);
  const look = N('media_style_the_story_look', 'media_style', 'The story look', { style_line: 'Warm film photograph.' });
  look.media = [
    { role: 'style_ref', media_id: 'media_' + '4'.repeat(32), superseded: true },
    { role: 'reference', media_id: OLD },
    { role: 'style_ref', media_id: SHEET, stale: true },
    { role: 'reference', media_id: NEW, stale: true },
  ];
  const ctx = fakeCtx({ graph: [look], overview: { time_points: 3 } });
  const r = await run(ctx, { action: 'plan' });
  assert.equal(r.references[0], SHEET, 'the newest style reference, stale or not');
  // style_ref with no picture named remakes the sheet from the look's own clean picture: the newest reference, not the older one.
  // (No workspace yet: Morpheus Wire composes per workspace, so the clean picture itself is the style reference.)
  await run(ctx, { action: 'style_ref' });
  assert.equal(ctx.links.at(-1)[1].media_id, NEW);
});

// EJ: a picture on a character, place or prop is kept in words too, so the story can be redrawn from text and the chat knows the look.
test('a picture linked to a character is read into words on its record once, in the background', async () => {
  const ada = N('character_nora', 'characters', 'Nora', { appearance: 'Aged sixteen, a green wool coat.' });
  const ctx = fakeCtx({ graph: [ada], overview: { time_points: 4 } });
  const MEDIA = 'media_' + 'e'.repeat(32);
  const asked = [];
  let done;
  const landed = new Promise(r => { done = r; });
  ctx.describePicture = async (id, kind) => { if (kind === 'safety') return 'CLEAN'; asked.push([id, kind]); setTimeout(done, 0); return 'A slight young woman, brown hair in a plait. Green wool coat.'; };
  const { pictureTo } = await import('./create-cover.mjs');
  const r = await pictureTo(ctx, P, { name: 'Nora', media_id: MEDIA, role: 'icon' });
  assert.equal(r.linked, true);
  await landed;
  await new Promise(r2 => setTimeout(r2, 5));
  assert.deepEqual(asked, [[MEDIA, 'cast']]);
  assert.equal(ctx.notes.length, 1);
  assert.match(ctx.notes[0].text, /Nora's appearance is now: "Aged sixteen, a green wool coat\. From the picture: A slight young woman, brown hair in a plait, Green wool coat\."/);
  // The same picture again is not read twice; a state (another look) is never read into the base words.
  await pictureTo(ctx, P, { name: 'Nora', media_id: MEDIA, role: 'icon' });
  await pictureTo(ctx, P, { name: 'Nora', media_id: 'media_' + 'f'.repeat(32), role: 'state' });
  await new Promise(r2 => setTimeout(r2, 5));
  assert.equal(asked.length, 1);
});

test('plan reads a picture already on a place into words when its record has none', async () => {
  const mill = N('location_mill', 'locations', 'Harbour House', {}, { count: 3 });
  mill.media = [{ role: 'icon', media_id: 'media_' + '7'.repeat(32) }];
  const ctx = fakeCtx({ graph: [mill], overview: { time_points: 4 } });
  const asked = [];
  ctx.describePicture = async (id, kind) => { asked.push([id, kind]); return 'An old stone mill over a stream at dusk.'; };
  await run(ctx, { action: 'plan' });
  await new Promise(r => setTimeout(r, 5));
  assert.deepEqual(asked, [['media_' + '7'.repeat(32), 'location']]);
  assert.match(ctx.notes.at(-1).text, /Harbour House's description is now: "From the picture: An old stone mill over a stream at dusk\."/);
});

test('hold on a built story: how a place looks (appearance) is written as the place\'s description', async () => {
  const garden = N('location_garden', 'locations', 'garden', {});
  const ctx = fakeCtx({ graph: [garden], overview: { time_points: 5 } });
  const r = await run(ctx, { action: 'hold', name: 'garden', fields: { appearance: 'Tin buckets of daisies beside the shed, warm afternoon light.' } });
  assert.equal(r.written, true);
  assert.equal(r.node_name, 'garden');
  assert.match(ctx.notes.at(-1).text, /garden's description is now: "Tin buckets of daisies beside the shed, warm afternoon light\."/);
});

test('hold with names inside the keys ("garden_appearance", "Ada_visible_marks"): each saved on its own record', async () => {
  const garden = N('location_garden', 'locations', 'garden', {});
  const ada = N('character_ada', 'characters', 'Ada', { appearance: 'Aged sixteen, wearing a green wool coat.' });
  const ctx = fakeCtx({ graph: [garden, ada], overview: { time_points: 5 } });
  const r = await run(ctx, { action: 'hold', name: 'garden and Ada', fields: { garden_appearance: 'Tin buckets of daisies beside the shed.', Ada_visible_marks: 'No marks.' } });
  assert.equal(r.written, true);
  assert.deepEqual(r.parts.map(p => p.node_name), ['garden', 'Ada']);
  const texts = ctx.notes.map(n => n.text).join('\n');
  assert.match(texts, /garden's description is now: "Tin buckets of daisies beside the shed\."/);
  assert.match(texts, /Ada's appearance is now: "Aged sixteen, wearing a green wool coat, no visible marks\."/);
  assert.doesNotMatch(texts, /has a no marks/i);
});

test('a picture read onto a character keeps the person\'s stated age: the picture\'s estimate is dropped', async () => {
  const ada = N('character_nora', 'characters', 'Nora', { appearance: 'Aged sixteen, wearing a green wool coat.' });
  const ctx = fakeCtx({ graph: [ada], overview: { time_points: 4 } });
  let done;
  const landed = new Promise(r => { done = r; });
  ctx.describePicture = async (id, kind) => { if (kind === 'safety') return 'CLEAN'; setTimeout(done, 0); return 'about 22 years old, slight build, brown hair in a plait, no visible marks'; };
  const { pictureTo } = await import('./create-cover.mjs');
  await pictureTo(ctx, P, { name: 'Nora', media_id: 'media_' + 'd'.repeat(32), role: 'reference' });
  await landed;
  await new Promise(r => setTimeout(r, 5));
  assert.match(ctx.notes.at(-1).text, /"Aged sixteen, wearing a green wool coat\. From the picture: slight build, brown hair in a plait, no visible marks\."/);
});

test('references wait for the graph notes: a cast member with no look, age or outfit, or a place with no words, is a need', async () => {
  const { referencesNeeds } = await import('./create-cover.mjs');
  const tom = N('character_tom', 'characters', 'Tom', {}, { count: 9 });
  const ada = N('character_ada', 'characters', 'Ada', { appearance: 'Aged sixteen, slight, brown hair in a plait, wearing a deep-blue robe.' }, { count: 12 });
  const shop = N('location_tom_s_shop', 'locations', "Tom's shop", {}, { count: 5 });
  const ctx = fakeCtx({ graph: [tom, ada, shop], overview: { time_points: 5 } });
  const needs = await referencesNeeds(ctx, P, ['character_tom', 'character_ada', 'location_tom_s_shop']);
  assert.equal(needs[0], "Tom's look, age and outfit");
  assert.ok(!needs.some(n => n.startsWith('Ada')), 'Ada has her look, age and outfit');
  assert.equal(needs.at(-1), "how Tom's shop looks");
});

test('style_ref: several sketches of the same trial linked as the look at once make one sheet, not one each', async () => {
  const sharp = (await import('sharp')).default;
  const png = await sharp({ create: { width: 64, height: 48, channels: 3, background: '#888' } }).png().toBuffer();
  const look = N('media_style_the_story_look', 'media_style', 'The story look', {});
  const ctx = fakeCtx({ graph: [look], overview: { time_points: 3, current_workspace_id: 'workspace_film' } });
  let uploads = 0;
  ctx.exploreMedia = async id => ({ media_id: 'media_' + id.slice(-1).repeat(32) });
  ctx.exploreBytes = async () => png;
  const link = ctx.morpheus;
  ctx.morpheus = async (native, args) => (native === 'compose_style_sheet' ? (uploads++, { structuredContent: { media_id: 'media_' + 'f'.repeat(32) } }) : link(native, args));
  await ctx.store.appendChat('u1', P, [{ role: 'tool', name: 'fill_fields', ok: true, structured: { type: 'style', explore: [1, 2, 3, 4, 5, 6].map(i => ({ id: 'ex_0000000000a' + i, label: 'cell ' + i })) } }]);
  const out = await Promise.all([1, 2, 3, 4, 5, 6].map(i => run(ctx, { action: 'style_ref', explore_id: 'ex_0000000000a' + i })));
  assert.equal(uploads, 1);
  assert.ok(out.every(r => r.linked === true));
});

test('a minor character takes a picture only when the safety look finds nothing suggestive; an adult needs no look', async () => {
  const { pictureTo } = await import('./create-cover.mjs');
  const kid = N('character_nora', 'characters', 'Nora', { appearance: 'Aged fifteen, plain grey dress.' });
  const adult = N('character_ines', 'characters', 'Ines', { appearance: 'A woman in her forties.' });
  const ctx = fakeCtx({ graph: [kid, adult], overview: { time_points: 4 } });
  const seen = [];
  let verdict = 'SUGGESTIVE';
  ctx.describePicture = async (id, kind) => { seen.push([id, kind]); return kind === 'safety' ? verdict : ''; };
  const refused = await pictureTo(ctx, P, { name: 'Nora', media_id: 'media_' + '1'.repeat(32), role: 'reference' });
  assert.equal(refused.linked, false);
  assert.equal(refused.refused, 'minor_picture');
  assert.equal(ctx.links.length, 0, 'nothing linked');
  verdict = 'CLEAN';
  const ok = await pictureTo(ctx, P, { name: 'Nora', media_id: 'media_' + '2'.repeat(32), role: 'reference' });
  assert.equal(ok.linked, true);
  await pictureTo(ctx, P, { name: 'Ines', media_id: 'media_' + '3'.repeat(32), role: 'reference' });
  await new Promise(r => setTimeout(r, 5));
  assert.equal(seen.some(([id, kind]) => id === 'media_' + '3'.repeat(32) && kind === 'safety'), false, 'an adult is not checked');
  // No way to look at the picture: a minor's picture is not linked.
  delete ctx.describePicture;
  const unchecked = await pictureTo(ctx, P, { name: 'Nora', media_id: 'media_' + '4'.repeat(32), role: 'reference' });
  assert.equal(unchecked.linked, false);
});

test('identity = image: referencesNeeds is empty when a cast member or place already has a linked reference picture', async () => {
  const { referencesNeeds } = await import('./create-cover.mjs');
  const pic = [{ media_id: 'media_' + '9'.repeat(32), role: 'reference' }];
  const lin = { ...N('character_lin', 'characters', 'Lin', {}, { count: 9 }), media: pic };
  const shop = { ...N('location_orchid_shop', 'locations', 'Orchid shop', {}, { count: 5 }), media: pic };
  const ctx = fakeCtx({ graph: [lin, shop], overview: { time_points: 5 } });
  const needs = await referencesNeeds(ctx, P, ['character_lin', 'location_orchid_shop']);
  assert.deepEqual(needs, []);
});

test('cover cannot be sketched or set until every main character has a locked identity picture (even when written appearance is present)', async () => {
  const STYLE = 'media_' + '1'.repeat(32), HERO_PIC = 'media_' + '2'.repeat(32), RIVAL_PIC = 'media_' + '3'.repeat(32), COVER_PIC = 'media_' + '9'.repeat(32);
  const look = N('media_style_the_story_look', 'media_style', 'The story look', { style_line: 'warm film photograph; tone: wistful', genre: 'drama', tone: 'wistful' });
  look.media = [{ role: 'style_ref', media_id: STYLE }];
  const hero = N('character_hero', 'characters', 'Mei', { appearance: 'Aged 24, wearing an indigo silk coat, thin scar on wrist.' }, { time_points: 9 });
  hero.media = [{ role: 'icon', media_id: HERO_PIC }];
  const rival = N('character_rival', 'characters', 'Min-jun', { appearance: 'Aged 28, wearing a charcoal scholar robe, jade ring.' }, { time_points: 7 });
  // rival has full written details (appearance, age, outfit, marks) but NO identity picture yet!
  const hall = N('location_hall', 'locations', 'Grand Hall', { description: 'a lantern-lit pavilion' }, { time_points: 5 });
  const ctx = fakeCtx({ graph: [look, hero, rival, hall], overview: { time_points: 9 } });
  ctx.explore = async options => options.map((o, i) => ({ id: 'ex_' + String(i).padStart(12, '0'), label: o.label }));
  ctx.exploreMedia = async () => ({ media_id: COVER_PIC });

  const p1 = await run(ctx, { action: 'plan' });
  assert.equal(p1.ready, false, 'not ready when Min-jun lacks a locked identity picture');
  assert.ok(p1.needs.includes("Min-jun's identity picture"));
  assert.match(p1.next_step, /Step 2 \(Main Character Identity — Min-jun\)/);

  const sk1 = await run(ctx, { action: 'sketch' });
  assert.equal(sk1.ready, false, 'sketch refused while Min-jun has no identity picture');

  const set1 = await run(ctx, { action: 'set', explore_id: 'ex_0123456789ab' });
  assert.equal(set1.linked, false, 'set refused while Min-jun has no identity picture');
  assert.equal(set1.ready, false);

  // Once Min-jun's identity picture is locked, plan, sketch, and set all succeed.
  rival.media = [{ role: 'icon', media_id: RIVAL_PIC }];
  const p2 = await run(ctx, { action: 'plan' });
  assert.equal(p2.ready, true);
  assert.match(p2.next_step, /^Step 4 \(Cover\)/);

  const sk2 = await run(ctx, { action: 'sketch' });
  assert.ok(Array.isArray(sk2.explore) && sk2.explore.length > 0);

  const set2 = await run(ctx, { action: 'set', explore_id: 'ex_0123456789ab' });
  assert.equal(set2.linked, true);
});

test('movie cover includes project title written on the cover, set persists cover_media_id, and allIdentitiesNeeds requires all cast & location identities', async () => {
  const { allIdentitiesNeeds } = await import('./create-cover.mjs');
  const STYLE = 'media_' + '1'.repeat(32), HERO_PIC = 'media_' + '2'.repeat(32), GUARD_PIC = 'media_' + '4'.repeat(32), HALL_PIC = 'media_' + '5'.repeat(32), GARDEN_PIC = 'media_' + '6'.repeat(32), COVER_PIC = 'media_' + '9'.repeat(32);
  const look = N('media_style_the_story_look', 'media_style', 'The story look', { style_line: 'warm film photograph; tone: wistful' });
  look.media = [{ role: 'style_ref', media_id: STYLE }];
  const hero = N('character_hero', 'characters', 'Mei', { appearance: 'Aged 24, indigo coat.' }, { time_points: 9 });
  hero.media = [{ role: 'icon', media_id: HERO_PIC }];
  const guard = N('character_guard', 'characters', 'Guard Chen', { appearance: 'Aged 40, bronze armor.' }, { time_points: 2 });
  const hall = N('location_hall', 'locations', 'Grand Hall', { description: 'a lantern-lit pavilion' }, { time_points: 5 });
  const garden = N('location_garden', 'locations', 'Orchid Garden', { description: 'a misty courtyard' }, { time_points: 3 });

  const sent = [];
  const ctx = fakeCtx({ graph: [look, hero, guard, hall, garden], overview: { name: "The Orchid's Gambit", time_points: 9 } });
  const storedMap = {};
  ctx.store.getProjects = async () => storedMap;
  ctx.store.setProject = async (_u, projId, patch) => { storedMap[projId] = { ...(storedMap[projId] || {}), ...patch }; };
  ctx.explore = async options => { sent.push(...options); return options.map((o, i) => ({ id: 'ex_' + String(i).padStart(12, '0'), label: o.label })); };
  ctx.exploreMedia = async () => ({ media_id: COVER_PIC });

  // Guard Chen lacks an identity picture -> allIdentitiesNeeds is not ready
  const idCheck1 = await allIdentitiesNeeds(ctx, P);
  assert.equal(idCheck1.ready, false);
  assert.deepEqual(idCheck1.missing_cast, ['Guard Chen']);
  assert.deepEqual(idCheck1.missing_locations, ['Grand Hall', 'Orchid Garden']);

  // Once Guard Chen has an identity picture, cover sketch includes the project title "The Orchid's Gambit"
  guard.media = [{ role: 'icon', media_id: GUARD_PIC }];
  const sk = await run(ctx, { action: 'sketch' });
  assert.equal(sk.title, "The Orchid's Gambit");
  assert.match(sent[0].prompt, /The Orchid's Gambit/);
  assert.match(sent[0].prompt, /movie cover poster/);

  // cover set persists cover_media_id into ctx.store.setProject so the project selection page shows the movie cover
  const setRes = await run(ctx, { action: 'set', explore_id: 'ex_0123456789ab' });
  assert.equal(setRes.linked, true);
  assert.equal(storedMap[P]?.cover_media_id, COVER_PIC);

  // Still not ready for final output movement until ALL location nodes also have identity pictures
  const idCheck2 = await allIdentitiesNeeds(ctx, P);
  assert.equal(idCheck2.ready, false);
  assert.deepEqual(idCheck2.missing_locations, ['Grand Hall', 'Orchid Garden']);

  hall.media = [{ role: 'icon', media_id: HALL_PIC }];
  garden.media = [{ role: 'icon', media_id: GARDEN_PIC }];
  const idCheck3 = await allIdentitiesNeeds(ctx, P);
  assert.equal(idCheck3.ready, true);
  assert.deepEqual(idCheck3.needs, []);
});

test('style_ref: saying yes after a 6-image style trial stitches all 6 images even when explore_id is omitted or explore_ids is passed, and strips six-panel sheet prefixes from style_preset_prompt', async () => {
  const { cleanStylePresetPrompt } = await import('./create-cover.mjs');
  assert.equal(
    cleanStylePresetPrompt('A six-panel cinematic live-action style sheet closely matching the supplied photographic references: shot on classic 35mm film with warm amber light.'),
    'cinematic live-action: shot on classic 35mm film with warm amber light.'
  );
  const look = N('media_style_the_story_look', 'media_style', 'The story look', {});
  const ctx = fakeCtx({ graph: [look], overview: { time_points: 9 } });
  const trialIds = ['ex_990000000001', 'ex_990000000002', 'ex_990000000003', 'ex_990000000004', 'ex_990000000005', 'ex_990000000006'];
  ctx.store.readChat = async () => [
    {
      role: 'tool',
      name: 'fill_fields',
      structured: {
        type: 'style',
        candidate_style: 'A six-panel cinematic live-action style sheet closely matching the supplied photographic references: shot on classic 35mm film with warm amber light.',
        explore: trialIds.map((id, i) => ({ id, label: 'Scene ' + (i + 1) })),
      },
    },
  ];
  const storedProj = {};
  ctx.store.getProjects = async () => storedProj;
  ctx.store.setProject = async (_u, projId, patch) => { storedProj[projId] = { ...(storedProj[projId] || {}), ...patch }; };
  const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47, 1, 2, 3, 4]);
  ctx.exploreBytes = async id => (trialIds.includes(id) ? PNG : null);
  ctx.exploreMedia = async id => ({ media_id: 'media_' + 'a'.repeat(32) });

  const out = await run(ctx, { action: 'style_ref' });
  assert.equal(out.linked, true);
  assert.equal(out.approved, 6);
  assert.equal(storedProj[P]?.style_preset_prompt, 'cinematic live-action: shot on classic 35mm film with warm amber light.');
});
