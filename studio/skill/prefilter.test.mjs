import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { planPools, joinGroups, partNote, headWord, defaultTokens, BLOCK_MAX } from './prefilter.mjs';
import { indexGraph, runBinding } from './binding.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}

const tp = i => `time_point_${String(i + 1).padStart(4, '0')}`;
const graphOf = (list, tps = 20) => indexGraph({
  time_points: Array.from({ length: tps }, (_, i) => ({ id: tp(i), order: i + 1, text: `moment ${i + 1}` })),
  nodes: list.map(([id, name, at, kind = 'locations']) => ({ id, kind, name, time_points: at.map(tp) })),
});

test('words and head words: possessives, plurals, stop words and parentheses', () => {
  assert.deepEqual(defaultTokens("JULIE'S HOUSE / BEDROOM"), ['julie', 'house', 'bedroom']);
  assert.deepEqual(defaultTokens('INT. THE LAST LIGHT BAR - NIGHT'), ['last', 'light', 'bar']);
  assert.equal(headWord('beer taps'), 'tap');
  assert.equal(headWord('glass'), 'glass');
  assert.equal(headWord('REAR APARTMENT (ABOVE THE BAR)'), 'apartment');
});

test('parts: every node is own in exactly one part, parts are even and in story order', () => {
  const list = Array.from({ length: 7 }, (_, i) => [`l${i}`, `place ${i}`, [i]]);
  const g = graphOf(list);
  const { parts, stats } = planPools(g, g.byKind('locations'), { max: 3 });
  assert.equal(stats.own_sizes.length, 3);          // 7 at max 3: three even parts (2-3 each), never 3+3+1
  assert.ok(Math.max(...stats.own_sizes) - Math.min(...stats.own_sizes) <= 1 && Math.max(...stats.own_sizes) <= 3);
  const owns = parts.flatMap(p => p.own.map(n => n.id));
  assert.deepEqual(owns, ['l0', 'l1', 'l2', 'l3', 'l4', 'l5', 'l6']);   // each exactly once, in story order
  assert.equal(BLOCK_MAX, 30);
});

test('parts: own nodes keep the call order (smallest first) inside a part', () => {
  const g = graphOf([['big', 'THE LAST LIGHT BAR', [0]], ['small', 'booth', [1]]]);
  const { parts } = planPools(g, [g.nodes.get('small'), g.nodes.get('big')], { max: 5 });
  assert.deepEqual(parts[0].own.map(n => n.id), ['small', 'big']);
});

test('references: named places in every part; head-word and rare-word partners; nearby places', () => {
  const g = graphOf([
    ['bar', 'The Last Light Bar', [0, 1]], ['shop', 'Second Chance Records', [2, 3]],
    ['vague', 'the bar', [10]], ['store', 'record store', [11]], ['sink', 'sink', [12]], ['kitchen', 'kitchen', [12, 13]],
    ['pic', 'picture', [14]], ['portrait', 'old picture', [2]],
  ]);
  const anchor = n => /^[A-Z]/.test(n.name);
  const plan = planPools(g, g.byKind('locations'), { max: 4, isAnchor: anchor, nearCap: 5, near: 1 });
  const partOf = id => plan.parts.find(p => p.own.some(n => n.id === id));
  const refsOf = id => partOf(id).refs.map(n => n.id);
  // the named places sit in every part that does not own them
  for (const p of plan.parts) for (const a of ['bar', 'shop']) assert.ok(p.own.some(n => n.id === a) || p.refs.some(n => n.id === a));
  assert.ok(refsOf('pic').includes('portrait'));       // same head word: picture
  assert.ok(refsOf('store').includes('shop') || partOf('store') === partOf('shop'));   // 'record' is a rare word (records -> record? no: word match is exact)
  assert.equal(plan.stats.anchors, 2);
  // a part never lists its own node as a reference
  for (const p of plan.parts) for (const r of p.refs) assert.ok(!p.own.some(n => n.id === r.id));
});

test('references: nearby places are the possible containers of a part word', () => {
  const g = graphOf([['a', 'alpha', [0]], ['b', 'beta', [1]], ['sink', 'sink', [9]], ['kitchen', 'kitchen', [9, 10]], ['c', 'gamma', [5]]]);
  const plan = planPools(g, [g.nodes.get('sink'), g.nodes.get('a'), g.nodes.get('b'), g.nodes.get('c'), g.nodes.get('kitchen')], { max: 2, nearCap: 3, near: 1 });
  const p = plan.parts.find(x => x.own.some(n => n.id === 'sink'));
  assert.ok(p.own.some(n => n.id === 'kitchen') || p.refs.some(n => n.id === 'kitchen'));
});

test('references: too many named places = partners only (anchorCap)', () => {
  const g = graphOf(Array.from({ length: 6 }, (_, i) => [`l${i}`, `Place${i}`, [i]]));
  const plan = planPools(g, g.byKind('locations'), { max: 2, isAnchor: () => true, anchorCap: 3 });
  assert.equal(plan.stats.anchors_in_every_part, 0);
});

test('joinGroups: groups that share a member become one; the pick names the canonical', () => {
  const out = joinGroups([
    { canonical: 'the bar', members: ['vague', 'bar'], evidence: ['e1'] },
    { canonical: 'Last Light', members: ['bar', 'short'], evidence: 'e2' },
    { canonical: 'Shop', members: ['shop', 'store'] },
    { canonical: 'lonely', members: ['x'] },
  ], names => names.at(-1));
  assert.equal(out.length, 2);
  const bar = out.find(o => o.members.includes('bar'));
  assert.deepEqual(bar.members.sort(), ['bar', 'short', 'vague']);
  assert.deepEqual(bar.evidence, ['e1', 'e2']);
  assert.equal(bar.canonical, 'Last Light');
});

test('partNote: part number and the reference lines', () => {
  const note = partNote('locations', 1, 3, [{ id: 'l9', name: 'The Last Light Bar' }]);
  assert.match(note, /^PART 2 OF 3/);
  assert.match(note, /REFERENCE LOCATIONS \(1, decided in other parts\)/);
  assert.match(note, /\nl9 \| The Last Light Bar$/);
  assert.equal(partNote('props', 0, 2, []).split('\n').length, 1);
});

// ---- runBinding with the pre-filter on: parallel part calls, joined groups, parents of own nodes only
function fakeSA(tps, nodes) {
  const st = { tps: tps.map((text, i) => ({ id: tp(i), order: i + 1, text })), nodes: new Map(), parents: {}, semantic: [] };
  for (const n of nodes) st.nodes.set(n.id, { version: 1, description: '', fields: {}, ...n });
  const snapshot = () => ({ time_points: st.tps.map(t => ({ ...t })), nodes: [...st.nodes.values()].map(n => ({ ...n, fields: { ...n.fields } })), parents: structuredClone(st.parents), semantic: structuredClone(st.semantic), counts: {} });
  const client = {
    async call(name, args) {
      if (name === 'story_atom_graph') return { structuredContent: snapshot() };
      let written = 0;
      const rejected = [];
      for (const [kind, entries] of Object.entries(args.forms)) for (const e of entries) {
        if (kind === 'time_point') { written++; continue; }
        if (kind === 'semantic_relation') { st.semantic.push({ node: e.node, relation: e.relation, target: e.target, time_points: e.time_points }); st.nodes.get(e.node).version++; written++; continue; }
        if (e.node) {
          const n = st.nodes.get(e.node);
          if (!n || e.expected_version !== n.version) { rejected.push({ ...e, reason: 'version' }); continue; }
          if (e.parent !== undefined) n.fields.parent = e.parent;
          if (e.notes) n.fields.notes = [n.fields.notes, e.notes].filter(Boolean).join('\n');
          n.version++; written++; continue;
        }
        written++;
      }
      return { structuredContent: { written, rejected } };
    },
  };
  return { st, client };
}

test('runBinding with bindingBlocks: places run as parallel parts; a reference merge joins across parts; parents only for own nodes', async () => {
  const tps = ['INT. THE LAST LIGHT BAR - NIGHT. Evan wipes the bar.', 'He slides into the booth.', 'Rain.', 'Rain.', 'Rain.', 'Later, at the bar again.', 'SECOND CHANCE RECORDS - DAY', 'The record shop is quiet.'];
  const sa = fakeSA(tps, [
    { id: 'l_bar', kind: 'locations', name: 'The Last Light Bar', time_points: [tp(0)] },
    { id: 'l_booth', kind: 'locations', name: 'booth', time_points: [tp(1)] },
    { id: 'l_thebar', kind: 'locations', name: 'the bar', time_points: [tp(5)] },
    { id: 'l_shop', kind: 'locations', name: 'Second Chance Records', time_points: [tp(6)] },
    { id: 'l_rshop', kind: 'locations', name: 'record shop', time_points: [tp(7)] },
  ]);
  const prompts = [];
  const ask = async ({ messages, cacheKey }) => {
    const type = cacheKey.replace(/_[0-9a-f]{8}_[0-9a-f]{8}$/, '').replace(/^binding_/, '');
    const text = String(messages.at(-1).content);
    let out = {};
    if (type === 'locations') {
      prompts.push(text);
      const own = id => new RegExp(`^${id} \\|.* tp: `, 'm').test(text);
      const groups = [], parents = [];
      if (own('l_thebar')) groups.push({ canonical: 'The Last Light Bar', members: ['l_thebar', 'l_bar'], evidence: ['at the bar again'] });
      // the last part also answers a group of two reference nodes: it must be dropped
      if (own('l_rshop')) groups.push({ canonical: 'Second Chance Records', members: ['l_rshop', 'l_shop'], evidence: ['The record shop'] }, { canonical: 'x', members: ['l_bar', 'l_booth'] });
      if (own('l_booth')) parents.push({ node: 'l_booth', parent: 'l_bar', evidence: 'slides into the booth', time_point: tp(1) });
      // a part may answer a parent for a reference node: it must not count
      parents.push({ node: 'l_shop', parent: 'l_bar', evidence: 'wrong', time_point: tp(6) });
      out = { groups, parents };
    } else if (type.startsWith('mentions')) out = { mentions: [] };
    else if (type === 'time_of_day') out = { changes: [], groups: [] };
    else out = {};
    return { text: JSON.stringify(out), input: 1, output: 1, reasoning: 0, cached: 0, format: 'json_schema', cache_key: cacheKey };
  };
  const records = [];
  const ctx = { client: sa.client, project: 'p1', ask, record: async r => { records.push(r); }, report: () => {},
    config: { provider: 'test', repairModel: 'm', repairEffort: 'low', repairMaxTokens: 1000, bindingPasses: 1, bindingBlocks: true, bindingBlockMax: 2 } };
  await runBinding(ctx);
  assert.equal(prompts.length, 3);                                   // 5 places at max 2: three part calls
  assert.ok(prompts.every(p => /^PART LIST \(\d+ nodes, this part's own locations/m.test(p) && /PART \d OF 3/.test(p)));
  assert.ok(prompts.every(p => /REFERENCE LOCATIONS/.test(p) && /^l_bar \| The Last Light Bar$|^l_bar \| The Last Light Bar \|/m.test(p)));
  const same = sa.st.semantic.filter(s => s.relation === 'same_as').map(s => `${s.node}->${s.target}`).sort();
  assert.deepEqual(same, ['l_rshop->l_shop', 'l_thebar->l_bar']);   // the reference-only group (l_bar + l_shop) was dropped
  const rec = records.find(r => r.kind === 'binding_write' || r.stage === 'binding_1_locations' && r.decision);
  assert.ok(rec);
  assert.equal(sa.st.nodes.get('l_shop').fields.parent, undefined); // a reference node's parent answer never counts
});
