// WP4 (spec 2026-11-09): reads sized for an LLM, notices as counts, a slicer that cuts on boundaries, no leaks into stored values.
// The live hybrid Julie build is not available here: budgets are proven on a synthetic graph of the same scale built over the real
// Julie fixture text (1,000+ time points, per-time-point rows, a large cast), through the real read functions.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { addSource } from '../../service/sa/sources.mjs';
import { splitSourceInto25TokenSlices, segmentSourceIntoTokenSlices } from '../../service/sa/token-slicer.mjs';
import { readGraph, readNode } from '../../service/sa/reads.mjs';
import { tokensOf, READ_BUDGETS, tpRanges } from '../../service/sa/budget.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { changeGraph } from '../../service/sa/pass.mjs';
import { validateProject } from '../../service/sa/validator.mjs';
import { openFlags, noticeCounts } from '../../service/sa/flags.mjs';
import { writeHybridGraph, expandTimePoints } from '../../service/sa/hybrid/writer.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const JULIE = fs.readFileSync(new URL('../fixtures/theres_something_about_julie.txt', import.meta.url), 'utf8');
const wordChar = c => /[\p{L}\p{N}_'’]/u.test(c ?? '');
const insideWordCuts = r => r.slices.filter(s => s.span_start > 0 && wordChar(r.normalized_source[s.span_start - 1]) && wordChar(r.normalized_source[s.span_start])).length;

test('WP4 slicer: no time point of a new build starts or ends inside a word (the legacy cut does); speaker cues stay with their line', () => {
  const legacy = splitSourceInto25TokenSlices(JULIE, { slicer: 'legacy' });
  const fresh = splitSourceInto25TokenSlices(JULIE);
  assert.equal(fresh.slicer, 'boundary', 'boundary is the default for new builds');
  assert.ok(insideWordCuts(legacy) > 0, 'the legacy cut does split words (the test can see the bug)');
  assert.equal(insideWordCuts(fresh), 0, 'no boundary slice starts inside a word');
  // the text is covered exactly once, in order
  assert.equal(fresh.slices.map(s => fresh.normalized_source.slice(s.span_start, s.span_end)).join(''), fresh.slices.map(s => s.text).join(''));
  for (let i = 1; i < fresh.slices.length; i++) assert.ok(fresh.slices[i].span_start >= fresh.slices[i - 1].span_end);
  const avg = fresh.slices.reduce((a, s) => a + s.token_count, 0) / fresh.slices.length;
  assert.ok(avg > 18 && avg < 32, `25 tokens stays the soft target (avg ${avg})`);
  // a screenplay speaker cue (a line of capitals) never ends a slice: its line is in the same slice
  const cueOnlyEnd = fresh.slices.filter(s => /\n[A-Z][A-Z .'()-]{1,30}$/.test(s.text) && !/[.!?]$/.test(s.text.trim()));
  assert.deepEqual(cueOnlyEnd.map(s => s.text.slice(-40)), []);
  const evan = fresh.slices.find(s => /EVAN\nMilo\. The tap\./.test(s.text));
  assert.ok(evan, 'EVAN and his line are one slice');
});

test('WP4 slicer: existing time point ids never change; SA_SLICER=legacy switches back for a new source', async () => {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'Nik' });
  const project = await createProject(store, { owner_id: user.id, name: 'ids' });
  const src = await store.insert('sa_sources', { project_id: project.id, id: 'source_0001', text: JULIE.slice(0, 4000), file_name: 'a.txt' });
  const first = await segmentSourceIntoTokenSlices(store, project.id, src.id, { slicer: 'legacy' });
  const before = await store.list('sa_time_points', { project_id: project.id }, { order: 'order.asc' });
  const again = await segmentSourceIntoTokenSlices(store, project.id, src.id);   // default boundary: the source already has its points
  assert.deepEqual(again, first);
  assert.deepEqual((await store.list('sa_time_points', { project_id: project.id }, { order: 'order.asc' })).map(t => [t.id, t.text]), before.map(t => [t.id, t.text]));
  process.env.SA_SLICER = 'legacy';
  try { assert.equal(splitSourceInto25TokenSlices(JULIE).slicer, undefined, 'legacy returns the old shape'); }
  finally { delete process.env.SA_SLICER; }
});

// ---------------------------------------------------------------- a Julie-scale graph for the read budgets
async function bigGraph() {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'Nik' });
  const project = await createProject(store, { owner_id: user.id, name: 'Julie scale' });
  const P = project.id;
  const { slices } = splitSourceInto25TokenSlices(JULIE);
  for (const s of slices) await store.insert('sa_time_points', { project_id: P, id: s.id, order: s.order, text: s.text, source_span: s.source_span, cast: [], props: [], dialogue: [], media: [] });
  const tps = slices.map(s => s.id);
  const node = (id, kind, name, time_points, fields = {}, description = null) => store.insert('sa_nodes', { project_id: P, id, kind, level: 4, version: 1, name, description, media: [], fields, time_points });
  const locs = [];
  for (let l = 0; l < 30; l++) { const id = `location_place_${l}`; locs.push(id); await node(id, 'locations', `Place ${l}`, tps.slice(l * 35, l * 35 + 35), { appearance: 'brick walls, neon sign, wet street outside the window', ...(l % 3 ? { parent: `location_place_${l - (l % 3)}` } : {}) }); }
  for (let c = 0; c < 60; c++) {
    const span = c < 5 ? tps.filter((_, i) => i % (c + 2) === 0) : tps.slice(c * 15, c * 15 + 20);
    await node(`character_person_${c}`, 'characters', `Person ${c}`, span, { appearance: 'tall, dark hair, a long grey coat and worn boots', age: '30s', hair_color: 'dark', eyes: 'brown', interior: [{ backstory: 'x'.repeat(400) }] }, 'A regular at the bar who watches everything and says little.');
  }
  for (let k = 0; k < 200; k++) await node(`prop_thing_${k}`, 'props', `Thing ${k}`, [tps[k * 5]], { appearance: 'small, scratched, brass' });
  for (let k = 0; k < 120; k++) await node(`events_beat_${k}`, 'events', `Beat ${k}`, tps.slice(k * 9, k * 9 + 9), { summary: 'Something happens at the bar that moves the story forward.' }, 'Something happens at the bar that moves the story forward.');
  for (const t of tps) {
    await node(`action_${t}`, 'action', `action at ${t}`, [t], { text: 'someone does something' });
    await node(`camera_${t}`, 'camera', `camera ${t}`, [t], { shot: 'medium' });
    await node(`dialogue_${t}_1`, 'dialogue', `a line at ${t}`, [t], { line: 'a line' });
  }
  for (let i = 0; i < tps.length; i++) await store.update('sa_time_points', { project_id: P, id: tps[i] }, { location: locs[Math.floor(i / 35)] ?? locs[0], cast: [`character_person_${i % 60}`, 'character_person_0'] });
  return { store, user, P, tps };
}

test('WP4 budgets on a Julie-scale graph: brief <= 2K tokens, cards <= 8K, one cast node <= 3K; pages reach every item', async () => {
  const { store, user, P, tps } = await bigGraph();
  const full = await readGraph(store, P);
  assert.ok(tokensOf(full) > 100000 && tps.length > 1000, `the unbudgeted read is large (${tokensOf(full)} tokens over ${tps.length} time points)`);

  const brief = await readGraph(store, P, { mode: 'brief' });
  assert.ok(tokensOf(brief) <= READ_BUDGETS.brief, `brief ${tokensOf(brief)} tokens`);
  assert.ok(brief.cast.length > 0 && brief.places.length + brief.scenes.length >= 0);

  const cards = await callTool({ store }, user.id, 'story_atom_graph', { project_id: P, mode: 'cards' });
  assert.ok(tokensOf(cards) <= READ_BUDGETS.cards, `cards ${tokensOf(cards)} tokens`);
  assert.equal(cards.parents, undefined, 'no parents map in cards');
  assert.ok(cards.node_cards.every(n => !['action', 'dialogue', 'camera', 'narrative_voice', 'time_of_day', 'information'].includes(n.kind)), 'no per-time-point rows');
  // paging: every node card is reachable through next_cursor, none twice
  const seen = [];
  let cursor = {}, pages = 0;
  for (;;) {
    const page = await readGraph(store, P, { mode: 'cards', cursor });
    assert.ok(tokensOf(page) <= READ_BUDGETS.cards);
    seen.push(...page.node_cards.map(n => n.node));
    pages++;
    if (page.page.node_cards.next_cursor === undefined) break;
    cursor = { node_cards: page.page.node_cards.next_cursor };
  }
  assert.ok(pages > 1, 'the cards are paged');
  assert.equal(new Set(seen).size, seen.length);
  assert.equal(seen.length, cards.page.node_cards.total);

  const lead = await callTool({ store }, user.id, 'story_atom_node', { project_id: P, node: 'character_person_0' });
  assert.ok(tokensOf(lead) <= READ_BUDGETS.node, `cast node ${tokensOf(lead)} tokens`);
  assert.equal(lead.node.time_point_ids, undefined);
  assert.equal(lead.children, undefined, 'children are counts, not a list');
  assert.equal(typeof lead.children_count, 'number');
  assert.equal(Object.values(lead.children_by_kind).reduce((a, b) => a + b, 0), lead.children_count);
  assert.ok(lead.node.time_point_count > 500 && lead.time_point_ranges.length > 0 && lead.page.time_point_ranges.total >= lead.time_point_ranges.length);
  const fullNode = await callTool({ store }, user.id, 'story_atom_node', { project_id: P, node: 'character_person_0', full: true });
  assert.equal(fullNode.node.time_point_ids.length, lead.node.time_point_count, 'full: true gives every time point id');
  assert.ok(tokensOf(fullNode) > READ_BUDGETS.node, 'the full read is the unbudgeted one');
});

test('WP4 tpRanges: time points as ranges', () => {
  assert.deepEqual(tpRanges(['time_point_0001', 'time_point_0002', 'time_point_0003', 'time_point_0007', 'time_point_0009', 'time_point_0010']),
    ['time_point_0001..time_point_0003', 'time_point_0007', 'time_point_0009..time_point_0010']);
});

test('WP4 flags: a clean build has under 100 open flags; empty optional fields and pending born_from are readiness counts; the read is grouped and paged', async () => {
  const x = await projectWithTimePoints(40);
  const tp = n => `time_point_${String(n).padStart(4, '0')}`;
  const forms = {
    characters: Array.from({ length: 60 }, (_, i) => ({ name: `Person ${i}`, time_points: [tp((i % 40) + 1)] })),
    locations: Array.from({ length: 40 }, (_, i) => ({ name: `Place ${i}`, time_points: [tp(i + 1)] })),
    props: Array.from({ length: 80 }, (_, i) => ({ name: `Thing ${i}`, time_points: [tp((i % 40) + 1)] })),
    events: Array.from({ length: 40 }, (_, i) => ({ name: `Beat ${i}`, time_points: [tp(i + 1)] })),
  };
  const r = await changeGraph(x.store, { project_id: x.project_id, forms });
  assert.deepEqual(r.rejected, []);
  await validateProject(x.store, x.project_id);
  const open = await openFlags(x.store, x.project_id);
  assert.ok(open.length < 100, `${open.length} open flags`);
  assert.equal(open.filter(f => f.kind === 'empty_optional_field').length, 0);
  assert.equal(open.filter(f => f.kind === 'missing_born_from' && /born_from is empty/.test(f.message)).length, 0);
  const counts = await noticeCounts(x.store, x.project_id);
  assert.ok(counts.empty_optional_field.nodes >= 200, JSON.stringify(counts));
  assert.ok(counts.pending_born_from.nodes >= 40, JSON.stringify(counts));
  const read = await callTool({ store: x.store }, x.user.id, 'story_atom_flags', { project_id: x.project_id, page_size: 5 });
  assert.equal(read.open, undefined);
  assert.equal(read.total_open, open.length);
  assert.deepEqual(read.readiness, counts);
  for (const g of read.groups) assert.ok(g.items.length <= 5 && g.count >= g.items.length);
  assert.equal(new Set(read.groups.map(g => g.kind)).size, read.groups.length, 'one group per kind');
  for (const g of read.groups) assert.ok(open.filter(f => f.kind === g.kind).length === g.count);
  // paging one kind with its cursor reaches every flag of that kind once
  const big = read.groups.find(g => g.next_cursor !== undefined);
  if (big) {
    const seen = [...big.items.map(i => i.flag)];
    let cursor = big.next_cursor;
    while (cursor !== undefined) {
      const pg = await callTool({ store: x.store }, x.user.id, 'story_atom_flags', { project_id: x.project_id, kind: big.kind, cursor, page_size: 5 });
      seen.push(...pg.groups[0].items.map(i => i.flag)); cursor = pg.groups[0].next_cursor;
    }
    assert.equal(new Set(seen).size, big.count);
  }
  const readiness = await callTool({ store: x.store }, x.user.id, 'story_atom_projects', { action: 'readiness', project_id: x.project_id });
  assert.deepEqual(readiness.notices, counts);
});

test('WP4 writer: no unresolved roster handle in any id or name; "none", "not described", "inferred" are null with provenance', async () => {
  const V = (v, basis = 'evidence', quote = '') => ({ v, basis, quote });
  const f = await projectWithTimePoints(4);
  const input = { source_id: 'source_0001', text: 'x', marked: '', points: Array.from({ length: 4 }, (_, i) => ({ n: i + 1, id: String(i + 1).padStart(4, '0'), tp_id: `time_point_000${i + 1}`, text: `words ${i + 1}`, start: 0, end: 1 })) };
  const node = (kind, id, fields, tps) => ({ kind, id, fields, time_points: tps, tp_count: expandTimePoints(tps).length, involves: [] });
  const people = [{ id: 'P01', name: 'Julie Hart', roster: true, members: ['P01'], names: ['Julie Hart'], tps: '0001-0004', tp_count: 4, kind: 'person', aka: [], persona_of: null }];
  const graph = { time_points: 4, people, places: [], kinds: {}, wardrobe_states: [], time_of_day_by_tp: {}, metrics: {},
    tg: [1, 2, 3, 4].map(n => ({ tp: `000${n}`, answer: null })),
    nodes: [
      node('characters', 'P01', { name: 'Julie Hart', person_kind: 'person', aka: [], persona_of: null, count: 1, wardrobe: ['P01.w1'],
        identity: { hair: V('chestnut-brown waves'), marks: V('None visible', 'inferred'), skin: V('', 'evidence', 'Reed'), face: V('not described', 'inferred'), eyes: V('green (inferred)', 'inferred') } }, '0001-0004'),
      node('wardrobe', 'P01.w1', { id: 'P01.w1', who: 'P01', state: 'work', top: V('white shirt; its details are not described', 'inferred'), bottoms: V('inferred', 'inferred'), footwear: V('none') }, '0001-0004'),
      node('conflicts', 'conflicts.1', { over: 'P13 confines P01 in the van', sides: 'P13 vs P01' }, '0002-0003'),
      node('goals', 'goals.1', { who: 'P13', want: 'to keep P01 quiet' }, '0002'),
    ] };
  await writeHybridGraph(f.store, f.project_id, graph, { input, run: 'run_wp4' });
  const rows = await f.store.list('sa_nodes', { project_id: f.project_id });
  for (const n of rows) {
    assert.doesNotMatch(n.id, /(^|_)p\d\d(_|$)/, `id ${n.id}`);
    assert.doesNotMatch(String(n.name), /\bp\d\d\b/i, `name ${n.name}`);
  }
  assert.ok(rows.some(n => n.kind === 'conflicts' && n.name === 'confines Julie Hart in the van'), rows.filter(n => n.kind === 'conflicts').map(n => n.name).join());
  const julie = rows.find(n => n.kind === 'characters');
  assert.equal(julie.fields.marks, undefined, 'no "None visible" mark');
  assert.equal(julie.fields.face, undefined);
  assert.equal(julie.fields.eyes, 'green', 'commentary dropped from the value');
  assert.deepEqual(julie.fields.field_provenance.marks, { basis: 'inferred', quote: '', value: null, stated: 'None visible' });
  assert.deepEqual(julie.fields.field_provenance.face, { basis: 'inferred', quote: '', value: null, stated: 'not described' });
  assert.deepEqual(julie.fields.field_provenance.skin, { basis: 'evidence', quote: 'Reed', value: null, stated: '' }, 'an empty value is null with provenance');
  assert.equal(julie.fields.skin, undefined);
  assert.equal(julie.fields.identity.skin, undefined, 'no empty value left in the stored identity');
  const w = rows.find(n => n.kind === 'wardrobe');
  assert.equal(w.fields.appearance, 'white shirt');
  assert.equal(w.fields.field_provenance.bottoms.value, null);
  assert.equal(w.fields.field_provenance.footwear.stated, 'none');
  for (const n of rows) assert.doesNotMatch(JSON.stringify({ name: n.name, a: n.fields.appearance, m: n.fields.marks }), /not described|None visible|\(inferred\)/);
});
