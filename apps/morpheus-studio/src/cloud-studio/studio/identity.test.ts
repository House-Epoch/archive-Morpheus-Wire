import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { shapeIdentities, NAMES_PROP } from './identity.ts';

type G = Parameters<typeof shapeIdentities>[0];

const tp = (n: number) => ({ id: 'tp' + n, index: n, label: 'tp' + n });
const node = (id: string, type: string, label: string, props: Record<string, unknown> = {}) => ({ id, type, label, props });
const tpe = (source: string, n: number) => ({ source, target: 'tp' + n, kind: 'time_point' });

function fixture(): G {
  return {
    timepoints: [tp(1), tp(2), tp(3), tp(4)],
    nodes: [
      node('c_evan', 'L4.CAST', 'EVAN', { version: 2, stale: false, _semantic_relations: [], mood: 'calm', empty: '' }),
      node('c_evan_vo', 'L4.CAST', 'EVAN (V.O.)'),
      node('c_mercer', 'L4.CAST', 'EVAN MERCER', { description: 'lead', note: null }),
      node('d1', 'L6.DIALOGUE', 'Hello', { _semantic_relations: [{ relation: 'spoken_by', target: 'c_evan', time_points: ['tp1'] }] }),
    ],
    edges: [
      { source: 'c_evan', target: 'c_mercer', kind: 'born_from' },
      { source: 'c_evan_vo', target: 'c_mercer', kind: 'born_from' },
      { source: 'c_evan_vo', target: 'c_evan', kind: 'ignored_cross' },
      tpe('c_evan_vo', 1), tpe('c_evan', 3), tpe('c_mercer', 4), tpe('c_mercer', 3), tpe('d1', 1),
    ],
  };
}

test('name variants collapse onto the canonical parent', () => {
  const s = shapeIdentities(fixture());
  assert.deepEqual(s.graph.nodes.map((n) => n.id).sort(), ['c_mercer', 'd1']);
  const m = s.graph.nodes.find((n) => n.id === 'c_mercer')!;
  assert.deepEqual(m.props![NAMES_PROP], ['EVAN (V.O.)', 'EVAN']); // story order: V.O. at tp1, EVAN at tp3
  assert.equal(m.props!.description, 'lead');
  const tps = s.graph.edges.filter((e) => e.kind === 'time_point' && e.source === 'c_mercer').map((e) => e.target).sort();
  assert.deepEqual(tps, ['tp1', 'tp3', 'tp4']);
  assert.ok(!s.graph.edges.some((e) => e.source === e.target));
  assert.ok(!s.graph.edges.some((e) => e.kind === 'born_from'));
  const sp = s.graph.edges.find((e) => e.kind === 'spoken_by')!;
  assert.deepEqual([sp.source, sp.target], ['d1', 'c_mercer']);
  assert.equal(s.canonicalOf.get('c_evan'), 'c_mercer');
  const grp = s.groups.get('c_mercer')!;
  assert.deepEqual(grp.members.map((x) => x.id), ['c_evan_vo', 'c_evan']);
  assert.deepEqual(grp.timepoints, ['tp3', 'tp4']);
  assert.deepEqual(s.stats, { before: 4, after: 2, collapsed: { 'L4.CAST': 2 }, nested: {} });
});

test('client-safe props on every node', () => {
  const s = shapeIdentities(fixture());
  for (const n of s.graph.nodes) for (const k of Object.keys(n.props ?? {})) {
    assert.ok(!k.startsWith('_') && k !== 'version' && k !== 'stale', k);
  }
  const d1 = s.graph.nodes.find((n) => n.id === 'd1')!;
  assert.deepEqual(d1.props, {});
});

test('chain A->B->C has canonical C', () => {
  const g: G = {
    timepoints: [tp(1)],
    nodes: [node('a', 'L4.CAST', 'A'), node('b', 'L4.CAST', 'B'), node('c', 'L4.CAST', 'C')],
    edges: [{ source: 'a', target: 'b', kind: 'born_from' }, { source: 'b', target: 'c', kind: 'born_from' }],
  };
  const s = shapeIdentities(g);
  assert.deepEqual(s.graph.nodes.map((n) => n.id), ['c']);
  assert.deepEqual(s.graph.nodes[0].props![NAMES_PROP], ['A', 'B']);
});

test('same_as merges same-type nodes only', () => {
  const g: G = {
    timepoints: [tp(1)],
    nodes: [
      node('l1', 'L4.LOCATION', 'DINER', { _semantic_relations: [{ relation: 'same_as', target: 'l2', time_points: [] }] }),
      node('l2', 'L4.LOCATION', 'THE DINER'),
      node('p1', 'L4.PROP', 'KEY', { _semantic_relations: [{ relation: 'same_as', target: 'l2', time_points: [] }] }),
    ],
    edges: [],
  };
  const s = shapeIdentities(g);
  assert.deepEqual(s.graph.nodes.map((n) => n.id).sort(), ['l2', 'p1']);
  assert.equal(s.canonicalOf.get('l1'), 'l2');
  assert.equal(s.canonicalOf.get('p1'), 'p1');
  assert.ok(!s.graph.edges.some((e) => e.kind === 'same_as'));
});

test('disguise_of is never merged and wins over born_from', () => {
  const g: G = {
    timepoints: [tp(1), tp(2)],
    nodes: [
      node('x', 'L4.CAST', 'X', { _semantic_relations: [{ relation: 'disguise_of', target: 'y', time_points: ['tp2', 'tp1'] }] }),
      node('y', 'L4.CAST', 'Y'),
    ],
    edges: [{ source: 'x', target: 'y', kind: 'born_from' }],
  };
  const s = shapeIdentities(g);
  assert.equal(s.graph.nodes.length, 2);
  assert.deepEqual(s.graph.edges, [{ source: 'x', target: 'y', kind: 'disguise_of' }]);
  assert.deepEqual(s.disguises, [{ node: 'x', of: 'y', timepoints: ['tp1', 'tp2'] }]);
  assert.deepEqual(s.stats, { before: 2, after: 2, collapsed: {}, nested: {} });
});

test('input is not mutated and shaping is deterministic', () => {
  const g = fixture();
  const before = JSON.stringify(g);
  const a = shapeIdentities(g);
  assert.equal(JSON.stringify(g), before);
  const b = shapeIdentities(g);
  assert.equal(JSON.stringify(a.graph), JSON.stringify(b.graph));
});

test('tie-break prefers most incoming links', () => {
  const g: G = {
    timepoints: [tp(1)],
    nodes: [node('a', 'L4.CAST', 'A'), node('b', 'L4.CAST', 'B'), node('r1', 'L4.CAST', 'R1'), node('r2', 'L4.CAST', 'R2')],
    edges: [
      { source: 'a', target: 'r1', kind: 'born_from' },
      { source: 'b', target: 'r1', kind: 'born_from' },
      { source: 'b', target: 'r2', kind: 'born_from' },
    ],
  };
  const s = shapeIdentities(g);
  assert.deepEqual(s.graph.nodes.map((n) => n.id), ['r1']);
});

const DATA = new URL('../../../data/julie1.page-graph.json', import.meta.url);
const STATS_OUT = new URL('../../../data/julie1.identity-stats.json', import.meta.url);

test('real data: julie1', { skip: !fs.existsSync(DATA) }, () => {
  const g = JSON.parse(fs.readFileSync(DATA, 'utf8')) as G;
  const t0 = performance.now();
  const s = shapeIdentities(g);
  const ms = performance.now() - t0;
  const sum = Object.values(s.stats.collapsed).reduce((a, b) => a + b, 0);
  const nested = Object.values(s.stats.nested).reduce((a, b) => a + b, 0);
  assert.equal(s.stats.after, s.stats.before - sum - nested);
  assert.equal(s.graph.nodes.length, s.stats.after);

  const evan = ['EVAN', 'EVAN (V.O.)', 'EVAN MERCER'].map((l) => g.nodes.find((n) => n.label === l));
  assert.ok(evan.every(Boolean), 'EVAN variants exist in data');
  const canon = new Set(evan.map((n) => s.canonicalOf.get(n!.id)));
  assert.equal(canon.size, 1, 'EVAN variants share one canonical');
  const cid = [...canon][0]!;
  assert.equal(s.graph.nodes.filter((n) => evan.some((e) => e!.id === n.id)).length, 1);
  const union = new Set<string>();
  for (const n of evan) for (const e of g.edges) if (e.kind === 'time_point' && e.source === n!.id) union.add(e.target);
  const got = new Set(s.graph.edges.filter((e) => e.kind === 'time_point' && e.source === cid).map((e) => e.target));
  assert.deepEqual([...got].sort(), [...union].sort());

  const type = new Map(s.graph.nodes.map((n) => [n.id, n.type]));
  for (const e of s.graph.edges) {
    assert.notEqual(e.source, e.target, 'no self loop');
    if (e.kind === 'born_from') assert.notEqual(type.get(e.source), type.get(e.target), 'no same-type born_from');
  }

  const groupsPerType: Record<string, number> = {};
  const characters: string[] = [];
  for (const gr of s.groups.values()) {
    if (gr.members.length === 0) continue;
    groupsPerType[gr.type] = (groupsPerType[gr.type] ?? 0) + 1;
    if (gr.type.endsWith('.CAST')) characters.push(gr.label + ' <- ' + gr.members.map((m) => m.label).join(' | '));
  }
  const areas = Object.fromEntries([...s.areas].map(([id, list]) => [s.graph.nodes.find((n) => n.id === id)!.label, list.map((a) => a.label)]));
  const out = { stats: s.stats, groupsPerType, areas, characterGroups: characters, disguises: s.disguises, edgesBefore: g.edges.length, edgesAfter: s.graph.edges.length, shapeMs: Math.round(ms * 10) / 10 };
  fs.writeFileSync(STATS_OUT, JSON.stringify(out, null, 2));
  console.log(JSON.stringify({ stats: s.stats, groupsPerType, shapeMs: out.shapeMs }));
  for (const c of characters) console.log('  ' + c);
});

test('fullest name is the canonical node, even when Binding pointed at a shorter name', () => {
  const g: G = {
    timepoints: [tp(1), tp(2)],
    nodes: [
      node('l_room', 'L4.LOCATION', 'the room'),
      node('l_bar', 'L4.LOCATION', 'THE LAST LIGHT BAR'),
      node('l_short', 'L4.LOCATION', 'THE LAST LIGHT', { _semantic_relations: [{ relation: 'same_as', target: 'l_room', time_points: [] }] }),
      node('c_vo', 'L4.CAST', 'EVAN (V.O.)'),
      node('c_full', 'L4.CAST', 'EVAN MERCER'),
    ],
    edges: [
      { source: 'l_bar', target: 'l_room', kind: 'born_from' },
      { source: 'c_full', target: 'c_vo', kind: 'born_from' },
      tpe('l_room', 1), tpe('l_short', 2), tpe('c_vo', 1),
    ],
  };
  const s = shapeIdentities(g);
  assert.deepEqual(s.graph.nodes.map((n) => n.label).sort(), ['EVAN MERCER', 'THE LAST LIGHT BAR']);
  const bar = s.groups.get('l_bar')!;
  assert.deepEqual(bar.members.map((m) => m.label), ['the room', 'THE LAST LIGHT']);
  assert.deepEqual(s.graph.edges.filter((e) => e.source === 'l_bar').map((e) => e.target).sort(), ['tp1', 'tp2']);
  assert.equal(s.canonicalOf.get('c_vo'), 'c_full');
});

test('PLACE / AREA nests under the place known as PLACE, keeping its own names and time points', () => {
  const g: G = {
    timepoints: [tp(1), tp(2), tp(3), tp(4), tp(5)],
    nodes: [
      node('l_bar', 'L4.LOCATION', 'THE LAST LIGHT BAR'),
      node('l_short', 'L4.LOCATION', 'THE LAST LIGHT', { _semantic_relations: [{ relation: 'same_as', target: 'l_bar', time_points: [] }] }),
      node('l_kitchen', 'L4.LOCATION', 'THE LAST LIGHT BAR / KITCHEN & BACK HALL'),
      node('l_stairs', 'L4.LOCATION', 'THE LAST LIGHT / SIDE STAIRS'),
      node('l_ext', 'L4.LOCATION', 'exterior stairs', { _semantic_relations: [{ relation: 'same_as', target: 'l_stairs', time_points: [] }] }),
      node('l_nook', 'L4.LOCATION', 'THE LAST LIGHT BAR / KITCHEN & BACK HALL / PANTRY'),
      node('l_lonely', 'L4.LOCATION', 'NOWHERE / LANDING'),
      node('p_bar', 'L5.PROP', 'THE LAST LIGHT BAR / SIGN'),
      node('c_evan', 'L4.CAST', 'EVAN MERCER', { _semantic_relations: [{ relation: 'positioned_at', target: 'l_ext', time_points: ['tp3'] }] }),
    ],
    edges: [tpe('l_bar', 1), tpe('l_short', 2), tpe('l_kitchen', 2), tpe('l_stairs', 4), tpe('l_ext', 3), tpe('l_nook', 5), tpe('c_evan', 3), tpe('l_lonely', 1), tpe('p_bar', 1),
      { source: 'l_kitchen', target: 'l_bar', kind: 'involves' }],
  };
  const s = shapeIdentities(g);
  assert.deepEqual(s.graph.nodes.map((n) => n.label).sort(), ['EVAN MERCER', 'NOWHERE / LANDING', 'THE LAST LIGHT BAR', 'THE LAST LIGHT BAR / SIGN']);
  const areas = s.areas.get('l_bar')!;
  assert.deepEqual(areas.map((a) => a.label), ['THE LAST LIGHT BAR / KITCHEN & BACK HALL', 'THE LAST LIGHT / SIDE STAIRS', 'THE LAST LIGHT BAR / KITCHEN & BACK HALL / PANTRY']);
  const stairs = areas[1]!;
  assert.deepEqual(stairs.timepoints, ['tp4']);
  assert.deepEqual(stairs.members.map((m) => m.label), ['exterior stairs']);
  assert.deepEqual(stairs.present, [{ node: 'c_evan', timepoints: ['tp3'] }]);
  assert.deepEqual(s.groups.get('l_bar')!.members.map((m) => m.label), ['THE LAST LIGHT'], 'sub-areas are not names of the bar');
  assert.deepEqual(s.graph.edges.filter((e) => e.source === 'l_bar' && e.kind === 'time_point').map((e) => e.target).sort(), ['tp1', 'tp2', 'tp3', 'tp4', 'tp5']);
  assert.ok(!s.graph.edges.some((e) => e.source === e.target), 'no self loop');
  assert.equal(s.canonicalOf.get('l_ext'), 'l_bar');
  assert.deepEqual(s.stats.nested, { 'L4.LOCATION': 3 });
});

test('PLAN-010 D: the parent Story Atom wrote (props.parent, an id or a name) nests a sub-location first; the slash name is the fallback', () => {
  const g: G = {
    timepoints: [tp(1), tp(2), tp(3)],
    nodes: [
      node('l_station', 'L4.LOCATION', 'ORBITAL STATION'),
      node('l_lab', 'L4.LOCATION', 'TECH LAB', { parent: 'l_station' }),
      node('l_hall', 'L4.LOCATION', 'HALLWAY', { parent: 'l_station' }),
      node('l_door', 'L4.LOCATION', 'DOOR', { parent: 'l_lab' }),
      node('l_corr', 'L4.LOCATION', 'CORRIDOR', { parent: 'Orbital Station' }),
      // The parent Story Atom wrote wins over a slash name that points elsewhere.
      node('l_dock', 'L4.LOCATION', 'HANGAR / DOCK', { parent: 'l_station' }),
      node('l_hangar', 'L4.LOCATION', 'HANGAR'),
      // A parent that is not a place (or unknown) is not a parent: the slash name still nests it.
      node('c_ana', 'L4.CAST', 'ANA'),
      node('l_bay', 'L4.LOCATION', 'HANGAR / BAY', { parent: 'c_ana' }),
    ],
    edges: [tpe('l_station', 1), tpe('l_lab', 2), tpe('l_hall', 2), tpe('l_door', 3), tpe('l_corr', 3), tpe('l_dock', 1), tpe('l_hangar', 1), tpe('c_ana', 1), tpe('l_bay', 2)],
  };
  const s = shapeIdentities(g);
  assert.deepEqual(s.areas.get('l_station')!.map((a) => a.label).sort(), ['CORRIDOR', 'DOOR', 'HALLWAY', 'HANGAR / DOCK', 'TECH LAB']);
  assert.deepEqual(s.areas.get('l_hangar')!.map((a) => a.label), ['HANGAR / BAY']);
  assert.deepEqual(s.graph.nodes.filter((n) => n.type === 'L4.LOCATION').map((n) => n.label).sort(), ['HANGAR', 'ORBITAL STATION']);
});

test('a sub-area never nests under an ambiguous place name', () => {
  const g: G = {
    timepoints: [tp(1)],
    nodes: [node('a', 'L4.LOCATION', 'HOUSE'), node('b', 'L4.LOCATION', 'house'), node('c', 'L4.LOCATION', 'HOUSE / ATTIC')],
    edges: [tpe('a', 1), tpe('b', 1), tpe('c', 1)],
  };
  const s = shapeIdentities(g);
  assert.equal(s.graph.nodes.length, 3);
  assert.equal(s.areas.size, 0);
});

test('time points are numbered by position for the navigator, input untouched', () => {
  const g: G = { timepoints: [tp(3), tp(1), tp(2)], nodes: [node('a', 'L4.PROP', 'cup')], edges: [tpe('a', 1)] };
  const s = shapeIdentities(g);
  assert.deepEqual(s.graph.timepoints.map((t) => [t.id, t.index]), [['tp1', 0], ['tp2', 1], ['tp3', 2]]);
  assert.deepEqual(g.timepoints.map((t) => t.index), [3, 1, 2]);
});

test('internal time_point notes scratchpad nodes are filtered from the visual graph', () => {
  const g: G = {
    timepoints: [tp(1)],
    nodes: [
      node('character_lin', 'L4.CAST', 'Lin'),
      node('information_time_point_0001_notes', 'L7.INFORMATION', 'time_point_0001 notes'),
      node('information_validator', 'L7.INFORMATION', 'validator'),
    ],
    edges: [tpe('character_lin', 1), tpe('information_time_point_0001_notes', 1)],
  };
  const s = shapeIdentities(g);
  assert.deepEqual(s.graph.nodes.map((n) => n.id), ['character_lin']);
});
