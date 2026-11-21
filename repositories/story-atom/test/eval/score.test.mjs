// Golden-set graph eval (eval/): the scorer on hand-built snapshots, the two snapshot adapters, and the CLI's refusals.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { score, WEIGHTS } from '../../eval/lib/score.mjs';
import { fromGraphDump, fromStore } from '../../eval/lib/snapshot.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const tp = n => `tp${n}`;
const node = (id, kind, name, more = {}) => ({ id, kind, name, aka: [], fields: {}, time_points: [], retired: false, relations: [], ...more });
const rel = (relation, target, time_points = [], attrs = {}) => ({ relation, target, time_points, attrs });
const moment = (n, text, more = {}) => ({ id: tp(n), order: n, text, location: null, cast: [], props: [], dialogue: [], frame_manifest: null, ...more });

/** A small correct graph: a courier (Mara), her masked alter ego (the Lamplighter, same body), a colleague, three places, three props. */
function perfectSnapshot() {
  return {
    project_id: 'project_test',
    nodes: [
      node('c_mara', 'characters', 'Mara Quill', { aka: ['Mara'], fields: { hair: 'short dark hair', marks: ['scar on left brow'] }, time_points: [tp(1), tp(2), tp(3), tp(4)] }),
      node('c_lamp', 'characters', 'The Lamplighter', { time_points: [tp(5), tp(6)], relations: [rel('persona_of', 'c_mara', [tp(5)], { physical: 'same_body', revealed_at: tp(3) })] }),
      node('c_oren', 'characters', 'Oren Vale', { aka: ['Oren'], time_points: [tp(2)] }),
      node('l_depot', 'locations', 'Tram Depot', { time_points: [tp(3), tp(4)] }),
      node('l_workshop', 'locations', 'Tram Depot – Workshop', { fields: { parent: 'l_depot' }, time_points: [tp(0), tp(1), tp(2)] }),
      node('l_bridge', 'locations', 'Footbridge', { time_points: [tp(5), tp(6)] }),
      node('p_key', 'props', 'brass switch key', { aka: ['switch key'], time_points: [tp(2), tp(5)], relations: [rel('held_by', 'c_mara', [tp(2)]), rel('held_by', 'c_lamp', [tp(5)])] }),
      node('p_wrench', 'props', 'wrench', { time_points: [tp(1)], relations: [rel('held_by', 'c_mara', [tp(1)])] }),
      node('p_mug', 'props', 'tin mug', { time_points: [tp(0)] }),
      node('w_coverall', 'wardrobe', 'Mara Quill: Work', { fields: { worn_by: ['c_mara'], pieces: { top: { v: 'Grey coverall', basis: 'evidence' } } }, time_points: [tp(1), tp(2)] }),
      node('w_oilskin', 'wardrobe', 'The Lamplighter: Night rounds', { fields: { worn_by: ['c_lamp'], pieces: { top: { v: 'black oilskin coat' }, headwear: { v: 'silver half mask' } } }, time_points: [tp(5), tp(6)] }),
      node('s_soaked', 'state', 'The Lamplighter: rain-soaked', { fields: { of_node: 'c_lamp', differences: 'Soaked through by the rain' }, time_points: [tp(5)] }),
      node('s_mug', 'state', 'tin mug: steaming', { fields: { of_node: 'p_mug', differences: 'Steaming, full of tea' }, time_points: [tp(0)] }),
    ],
    time_points: [
      moment(0, 'INT. TRAM DEPOT WORKSHOP - NIGHT\nA tin mug steams on the bench. Nobody is here.', { location: 'l_workshop', props: ['p_mug'] }),
      moment(1, 'Mara lies under tram No. 9\nwith a wrench.', { location: 'l_workshop', cast: ['c_mara'], props: ['p_wrench'] }),
      moment(2, 'OREN\nThey say the Lamplighter was on the\nCanal Line again.\nShe pockets a BRASS SWITCH KEY.', { location: 'l_workshop', cast: ['c_mara', 'c_oren'], props: ['p_key'],
        dialogue: [{ speaker: 'c_oren', speaker_name: null, line: 'They say the Lamplighter was on the Canal Line again.' }] }),
      moment(3, 'INT. TRAM DEPOT - LATER\nMara opens her locker and fits the mask over the', { location: 'l_depot', cast: ['c_mara'] }),
      moment(4, 'upper half of her face. Greta Garbo would have approved.', { location: 'l_depot', cast: ['c_mara'] }),
      moment(5, 'EXT. FOOTBRIDGE - NIGHT\nTHE LAMPLIGHTER strides onto the footbridge.', { location: 'l_bridge', cast: ['c_lamp'], props: ['p_key'],
        frame_manifest: { source: 'agent', visible: ['c_lamp'], present_not_visible: [], wardrobe: {}, states: {}, place: null } }),
      moment(6, 'LAMPLIGHTER\nSomebody who used to work in Lisbon.', { location: 'l_bridge', cast: ['c_lamp'],
        dialogue: [{ speaker: null, speaker_name: 'LAMPLIGHTER (O.S.)', line: 'Somebody who used to work in Lisbon.' }] }),
    ],
  };
}

function expectedFile() {
  return {
    case: 'masked-courier-mini', partial: false, source: null,
    cast: [
      { key: 'mara', name: 'Mara Quill', accept: ['Mara'], base_not: ['mask', 'silver', 'soaked'] },
      { key: 'oren', name: 'Oren Vale', accept: ['Oren'] },
    ],
    personas: [{ key: 'lamplighter', name: 'The Lamplighter', accept: ['Lamplighter'], performer: 'mara', physical: 'same_body', revealed_quote: 'fits the mask over the upper half of her face' }],
    not_cast: ['Greta Garbo'],
    places: [
      { key: 'depot', name: 'Tram Depot', accept: ['Depot'], parent: null },
      { key: 'workshop', name: 'Workshop', accept: ['Tram Depot Workshop'], parent: 'depot' },
      { key: 'footbridge', name: 'Footbridge', accept: ['Canal Footbridge'] },
    ],
    not_places: ['Lisbon'],
    props: [
      { key: 'switch_key', name: 'brass switch key', accept: ['switch key', 'brass key'] },
      { key: 'wrench', name: 'wrench', accept: [] },
      { key: 'tin_mug', name: 'tin mug', accept: ['mug'] },
    ],
    checkpoints: [
      { id: 'c0', quote: 'A tin mug steams on the bench', visible: [], not_visible: ['mara', 'oren'], place: 'workshop', state: { tin_mug: ['steam'] } },
      { id: 'c1', quote: 'lies under tram No. 9 with a wrench', visible: ['mara'], not_visible: ['lamplighter'], place: 'workshop',
        wardrobe: { mara: ['grey coverall'] }, wardrobe_not: { mara: ['oilskin', 'mask'] }, holding: { mara: ['wrench'] } },
      { id: 'c2', quote: 'They say the Lamplighter was on the Canal Line again', visible: ['oren', 'mara'], not_visible: ['lamplighter'],
        holding: { mara: ['switch_key'] }, speaker: { line: 'They say the Lamplighter was on the Canal Line again', who: 'oren' } },
      { id: 'c3', quote: 'fits the mask over the upper half of her face', visible: ['mara'], place: 'depot', wardrobe: { mara: ['grey coverall'] } },
      { id: 'c4', quote: 'THE LAMPLIGHTER strides onto the footbridge', visible: ['lamplighter'], not_visible: ['mara', 'oren'], place: 'footbridge',
        wardrobe: { lamplighter: ['oilskin', 'mask'] }, state: { lamplighter: ['soaked'] }, holding: { lamplighter: ['switch_key'] } },
      { id: 'c5', quote: 'Somebody who used to work in Lisbon', speaker: { line: 'Somebody who used to work in Lisbon', who: 'lamplighter' } },
    ],
  };
}

const run = (change = () => {}, changeExpected = () => {}) => {
  const snapshot = perfectSnapshot(), expected = expectedFile();
  change(snapshot); changeExpected(expected);
  return score(snapshot, expected);
};
const find = (snapshot, id) => snapshot.nodes.find(n => n.id === id);
const whats = dim => dim.failures.map(f => f.what);
const SCORED = Object.keys(WEIGHTS);
/** every weighted dimension except the named ones is still perfect */
const onlyFails = (report, ...names) => {
  for (const k of SCORED) {
    if (names.includes(k)) assert.ok(report.dimensions[k].score < 1, `${k} should fail`);
    else assert.equal(report.dimensions[k].score, 1, `${k} should still be perfect: ${JSON.stringify(report.dimensions[k].failures)}`);
  }
};

test('a perfect graph scores 1.0 in every dimension', () => {
  const r = run();
  for (const [k, d] of Object.entries(r.dimensions)) {
    assert.deepEqual(d.failures, [], `${k} has failures`);
    assert.equal(d.score, 1, k);
    assert.ok(d.total > 0, `${k} asserted nothing`);
    assert.equal(d.passed, d.total, k);
  }
  assert.equal(r.overall, 1);
  assert.deepEqual([r.dimensions.cast.missing, r.dimensions.cast.split, r.dimensions.cast.over_merged], [[], [], []]);
  // matched by name, never by id
  assert.deepEqual(r.resolved.find(e => e.key === 'workshop'), { key: 'workshop', type: 'place', via: 'name', nodes: ['l_workshop'], own: ['l_workshop'] });
});

test('a quote that spans two adjacent time points is found, and the reveal is read at them', () => {
  const r = run();
  const c3 = r.dimensions.checkpoints.details.find(d => d.id === 'c3');
  assert.deepEqual(c3.time_points, [tp(3), tp(4)]);
  assert.match(c3.match, /across 2 time points/);
  assert.equal(c3.passed, c3.total);
  // line breaks inside one time point do not hide a quote either
  assert.deepEqual(r.dimensions.checkpoints.details.find(d => d.id === 'c1').time_points, [tp(1)]);
});

test('a quote that is nowhere in the graph fails once and loses its assertions', () => {
  const r = run(() => {}, e => { e.checkpoints[1].quote = 'Mara repairs the tram with a hammer'; });
  const f = r.dimensions.checkpoints.failures;
  assert.deepEqual(whats(r.dimensions.checkpoints), ['quote_not_found']);
  assert.equal(f[0].lost_assertions, 7);
  assert.equal(r.dimensions.checkpoints.total - r.dimensions.checkpoints.passed, 8);
  onlyFails(r, 'checkpoints');
});

test('who is visible is read from the frame manifest when one is stored, else from the cast list, and the source is recorded', () => {
  const r = run();
  assert.equal(r.dimensions.checkpoints.details.find(d => d.id === 'c4').visible_source, 'agent');
  assert.equal(r.dimensions.checkpoints.details.find(d => d.id === 'c1').visible_source, 'time_point');
  assert.deepEqual(r.dimensions.checkpoints.visible_sources, { time_point: 4, agent: 1 });
  // the cast list still names the performer, but the stored manifest says only the persona is in the picture
  const staged = run(s => { s.time_points[5].cast = ['c_lamp', 'c_mara']; });
  assert.equal(staged.dimensions.checkpoints.score, 1);
  const unstaged = run(s => { s.time_points[5].cast = ['c_lamp', 'c_mara']; s.time_points[5].frame_manifest = null; });
  assert.deepEqual(unstaged.dimensions.checkpoints.failures.map(f => [f.what, f.key]), [['not_visible', 'mara']]);
});

test('a persona folded into its performer (kept only as an aka) fails cast.over_merged and personas', () => {
  const r = run(s => {
    s.nodes = s.nodes.filter(n => n.id !== 'c_lamp');
    find(s, 'c_mara').aka.push('The Lamplighter');
    const swap = v => JSON.parse(JSON.stringify(v).replaceAll('c_lamp', 'c_mara'));
    s.nodes = swap(s.nodes); s.time_points = swap(s.time_points);
  });
  assert.deepEqual(r.dimensions.cast.over_merged, [{ key: 'lamplighter', with: ['mara'], node: 'c_mara' }]);
  assert.deepEqual(whats(r.dimensions.cast), ['over_merged']);
  assert.equal(r.dimensions.cast.passed, 2);   // Mara and Oren are still themselves
  assert.equal(r.dimensions.personas.score, 0);
  assert.deepEqual(whats(r.dimensions.personas), ['persona_not_distinct', 'persona_unlinked', 'persona_physical', 'persona_revealed_at']);
  // on screen the persona must be its own node: the performer's node does not count, and "Mara not visible" cannot hold
  const cp = r.dimensions.checkpoints.failures.filter(f => f.checkpoint === 'c4').map(f => [f.what, f.key]);
  assert.ok(cp.some(([w, k]) => w === 'visible' && k === 'lamplighter'));
  assert.ok(cp.some(([w, k]) => w === 'not_visible' && k === 'mara'));
  assert.ok(r.overall < 0.8);
});

test('a persona folded into its performer by a stored same_as is over-merged too', () => {
  const r = run(s => { find(s, 'c_lamp').relations = [rel('same_as', 'c_mara', [tp(5)], { basis: 'agent' })]; });
  assert.deepEqual(r.dimensions.cast.over_merged, [{ key: 'lamplighter', with: ['mara'], node: 'c_mara' }]);
  assert.match(r.dimensions.cast.failures[0].got, /folded by same_as into "Mara Quill"/);
  assert.equal(r.dimensions.personas.score, 0);
});

test('an unlinked persona fails personas only', () => {
  const r = run(s => { find(s, 'c_lamp').relations = []; });
  onlyFails(r, 'personas');
  assert.deepEqual(whats(r.dimensions.personas), ['persona_unlinked', 'persona_physical', 'persona_revealed_at']);
  assert.equal(r.dimensions.personas.passed, 1);   // it is still a node of its own
  assert.equal(r.dimensions.cast.score, 1);
});

test('persona_of stored the wrong way round, with the wrong physical, or revealed at the wrong moment is reported', () => {
  const reversed = run(s => { find(s, 'c_mara').relations = find(s, 'c_lamp').relations.map(r => ({ ...r, target: 'c_lamp' })); find(s, 'c_lamp').relations = []; });
  assert.match(reversed.dimensions.personas.failures.find(f => f.what === 'persona_unlinked').got, /wrong way round/);
  const physical = run(s => { find(s, 'c_lamp').relations[0].attrs.physical = 'transformed'; });
  assert.deepEqual(physical.dimensions.personas.failures.map(f => [f.what, f.expected, f.got]), [['persona_physical', 'same_body', 'transformed']]);
  const late = run(s => { find(s, 'c_lamp').relations[0].attrs.revealed_at = tp(6); });
  assert.deepEqual(whats(late.dimensions.personas), ['persona_revealed_at']);
  // revealed_quote null or absent asserts nothing about the reveal
  const unasserted = run(s => { find(s, 'c_lamp').relations[0].attrs.revealed_at = tp(6); }, e => { e.personas[0].revealed_quote = null; });
  assert.equal(unasserted.dimensions.personas.score, 1);
});

test('a mentioned-only person with presence fails not_cast; without presence it does not', () => {
  const r = run(s => { s.nodes.push(node('c_greta', 'characters', 'Greta Garbo', { time_points: [tp(4)] })); });
  onlyFails(r, 'not_cast');
  const f = r.dimensions.not_cast.failures[0];
  assert.deepEqual([f.what, f.nodes, f.time_points], ['not_cast', ['c_greta'], [tp(4)]]);
  assert.match(f.quote, /Greta Garbo would have approved/);
  assert.deepEqual(r.dimensions.extras.failures, [], 'a not_cast hit is not counted again as an extra');
  assert.equal(run(s => { s.nodes.push(node('c_greta', 'characters', 'Greta Garbo')); }).dimensions.not_cast.score, 1);
  // a mentioned-only place that became a location, matched through an aka
  const place = run(s => { s.nodes.push(node('l_lisbon', 'locations', 'Old port', { aka: ['Lisbon'], time_points: [tp(6)] })); });
  assert.deepEqual(place.dimensions.not_places.failures[0].nodes, ['l_lisbon']);
});

test('a character id in a time point\'s props fails kind_hygiene', () => {
  const r = run(s => { s.time_points[1].props.push('c_mara'); s.time_points[2].props.push('c_mara'); });
  onlyFails(r, 'kind_hygiene');
  assert.deepEqual(r.dimensions.kind_hygiene.failures.map(f => [f.what, f.expected, f.got, f.nodes, f.count, f.time_points]),
    [['props_holds_non_prop', 'props', 'characters', ['c_mara'], 2, [tp(1), tp(2)]]]);
});

test('kind_hygiene also catches a non-character in cast, a non-location as location, and ids of no node', () => {
  const r = run(s => { s.time_points[1].cast.push('p_wrench'); s.time_points[3].location = 'c_mara'; s.time_points[4].props.push('p_gone'); });
  assert.deepEqual(r.dimensions.kind_hygiene.failures.map(f => [f.what, f.got]).sort(),
    [['cast_holds_non_character', 'props'], ['location_not_a_location', 'characters'], ['props_holds_non_prop', 'unknown node']]);
});

test('"none visible" stored as a value fails value_hygiene', () => {
  const r = run(s => { find(s, 'c_oren').fields.marks = 'None visible'; find(s, 'w_oilskin').fields.pieces.footwear = { v: 'not described', basis: 'inferred' }; });
  onlyFails(r, 'value_hygiene');
  assert.deepEqual(r.dimensions.value_hygiene.failures.map(f => [f.what, f.nodes, f.got]),
    [['non_value', ['c_oren'], 'marks: None visible'], ['non_value', ['w_oilskin'], 'footwear: not described']]);
  // provenance words are bookkeeping, not values
  assert.equal(run(s => { find(s, 'c_oren').fields.provenance = 'inferred'; find(s, 'c_oren').fields.identity = { hair: { v: 'grey', basis: 'inferred', quote: '' } }; }).dimensions.value_hygiene.score, 1);
});

test('a base_not term in the base identity fails value_hygiene', () => {
  const r = run(s => { find(s, 'c_mara').fields.face = 'Upper half hidden by a silver half-mask'; });
  onlyFails(r, 'value_hygiene');
  assert.deepEqual(r.dimensions.value_hygiene.failures.map(f => [f.what, f.key, f.expected]),
    [['base_not', 'mara', 'no "mask" in the base identity of "Mara Quill"'], ['base_not', 'mara', 'no "silver" in the base identity of "Mara Quill"']]);
});

test('wrong speaker fails', () => {
  const r = run(s => { s.time_points[2].dialogue[0].speaker = 'c_mara'; });
  onlyFails(r, 'checkpoints');
  const f = r.dimensions.checkpoints.failures;
  assert.deepEqual(f.map(x => [x.what, x.checkpoint, x.key, x.got, x.nodes]), [['speaker', 'c2', 'oren', 'Mara Quill', ['c_mara']]]);
  assert.equal(f[0].quote, 'They say the Lamplighter was on the Canal Line again');
  // a line stored with a speaker name only is attributed by that name; a line that is not stored is its own failure
  assert.deepEqual(whats(run(s => { s.time_points[6].dialogue[0].speaker_name = 'DACE'; }).dimensions.checkpoints), ['speaker']);
  assert.deepEqual(whats(run(s => { s.time_points[6].dialogue = []; }).dimensions.checkpoints), ['speaker_line_not_found']);
});

test('place: the exact node passes, its parent or a room inside it counts half, anything else fails', () => {
  const parent = run(s => { s.time_points[1].location = 'l_depot'; });
  assert.deepEqual(parent.dimensions.checkpoints.failures.map(f => [f.what, f.checkpoint]), [['place_partial', 'c1']]);
  assert.equal(parent.dimensions.checkpoints.total - parent.dimensions.checkpoints.passed, 0.5);
  const other = run(s => { s.time_points[1].location = 'l_bridge'; });
  assert.deepEqual(other.dimensions.checkpoints.failures.map(f => [f.what, f.checkpoint]), [['place', 'c1']]);
  assert.equal(other.dimensions.checkpoints.total - other.dimensions.checkpoints.passed, 1);
});

test('places: parent is asserted when given (a key, or null for top-level) and left alone when absent', () => {
  const r = run(s => { find(s, 'l_workshop').fields.parent = undefined; find(s, 'l_depot').fields.parent = 'l_bridge'; find(s, 'l_bridge').fields.parent = 'l_workshop'; });
  assert.deepEqual(r.dimensions.places.failures.map(f => [f.what, f.key, f.expected, f.got]),
    [['parent', 'depot', 'no parent (top-level place)', 'Footbridge'], ['parent', 'workshop', 'inside "Tram Depot"', 'no parent']]);
});

test('split and over_merged apply to places and props as they do to cast', () => {
  // two prop keys, one node: the wrench exists only as another name of the key
  const merged = run(s => { s.nodes = s.nodes.filter(n => n.id !== 'p_wrench'); find(s, 'p_key').aka.push('wrench'); s.time_points[1].props = ['p_key']; });
  assert.deepEqual(merged.dimensions.props.over_merged, [{ key: 'wrench', with: ['switch_key'], node: 'p_key' }]);
  assert.equal(merged.dimensions.props.passed, 2);
  assert.ok(merged.dimensions.checkpoints.failures.some(f => f.what === 'holding' && f.checkpoint === 'c1'));
  // one place key, two location nodes
  const split = run(s => { s.nodes.push(node('l_bridge2', 'locations', 'Canal Footbridge', { time_points: [tp(6)] })); s.time_points[6].location = 'l_bridge2'; });
  assert.deepEqual(split.dimensions.places.split, [{ key: 'footbridge', nodes: ['l_bridge', 'l_bridge2'] }]);
  assert.deepEqual(whats(split.dimensions.places), ['split']);
  assert.equal(split.dimensions.cast.score, 1);
  // one cast key, two character nodes; a stored same_as between them makes them one again
  const twoMaras = s => { s.nodes.push(node('c_mara2', 'characters', 'Mara', { time_points: [tp(3)] })); };
  assert.deepEqual(run(twoMaras).dimensions.cast.split, [{ key: 'mara', nodes: ['c_mara', 'c_mara2'] }]);
  assert.equal(run(s => { twoMaras(s); find(s, 'c_mara2').relations = [rel('same_as', 'c_mara')]; }).dimensions.cast.score, 1);
  // a room inside the expected place that also answers to its name is nesting, not a split
  const nested = run(s => { s.nodes.push(node('l_depot_hall', 'locations', 'Tram Depot – Depot', { fields: { parent: 'l_depot' }, time_points: [tp(3)] })); },
    e => { e.partial = true; });
  assert.equal(nested.dimensions.places.score, 1);
});

test('a missing node is reported per group, and extras lists present nodes nobody expected', () => {
  const r = run(s => { s.nodes = s.nodes.filter(n => n.id !== 'p_mug' && n.id !== 's_mug'); s.time_points[0].props = []; s.nodes.push(node('c_dace', 'characters', 'Inspector Dace', { time_points: [tp(6)] })); });
  assert.deepEqual(r.dimensions.props.missing, ['tin_mug']);
  assert.deepEqual(r.dimensions.extras.failures.map(f => [f.what, f.nodes]), [['extra_cast', ['c_dace']]]);
  const partial = run(s => { s.nodes.push(node('c_dace', 'characters', 'Inspector Dace', { time_points: [tp(6)] })); }, e => { e.partial = true; });
  assert.deepEqual([partial.dimensions.extras.total, partial.dimensions.extras.skipped], [0, 'partial']);
  assert.equal(partial.overall, 1);
});

test('wardrobe_not: a term that must not be in the look at that moment', () => {
  const r = run(s => { find(s, 'w_coverall').fields.pieces.headwear = { v: 'Silver half-mask pushed up' }; });
  onlyFails(r, 'checkpoints');
  assert.deepEqual(r.dimensions.checkpoints.failures.map(f => [f.what, f.checkpoint, f.key, f.expected, f.nodes]),
    [['wardrobe_not', 'c1', 'mara', 'no "mask" on "Mara Quill"', ['w_coverall']]]);
  // a label is not a garment: an outfit named "Apron off" does not put an apron on anyone
  const label = run(s => { find(s, 'w_coverall').name = 'Mara Quill: Mask off'; find(s, 'w_coverall').fields.state = 'Mask off'; });
  assert.equal(label.dimensions.checkpoints.score, 1);
});

test('wardrobe and state terms are substrings of the look active at the checkpoint; an outfit carries forward until the next one', () => {
  const r = run();
  // c3 sits at tp3-tp4 where no outfit is pinned: the coverall put on at tp1-tp2 is still the active look
  assert.equal(r.dimensions.checkpoints.details.find(d => d.id === 'c3').passed, 4);
  const wrong = run(s => { find(s, 'w_coverall').fields.pieces.top.v = 'Blue boiler suit'; Object.assign(find(s, 's_mug'), { name: 'tin mug: cold', fields: { of_node: 'p_mug', differences: 'Cold, a skin on the tea' } }); });
  assert.deepEqual(wrong.dimensions.checkpoints.failures.map(f => [f.what, f.checkpoint, f.key]),
    [['state', 'c0', 'tin_mug'], ['wardrobe', 'c1', 'mara'], ['wardrobe', 'c3', 'mara']]);
  // a state pinned to another moment is not the state here
  assert.deepEqual(whats(run(s => { find(s, 's_soaked').time_points = [tp(6)]; }).dimensions.checkpoints), ['state']);
});

test('visible: [] means nobody is in the picture', () => {
  const r = run(s => { s.time_points[0].cast = ['c_oren']; });
  assert.deepEqual(r.dimensions.checkpoints.failures.map(f => [f.what, f.checkpoint, f.got]),
    [['visible_should_be_empty', 'c0', 'Oren Vale'], ['not_visible', 'c0', 'Oren Vale']]);
});

test('holding is the stored held_by at that time point', () => {
  const r = run(s => { find(s, 'p_key').relations = [rel('held_by', 'c_mara', [tp(2), tp(5)])]; });
  assert.deepEqual(r.dimensions.checkpoints.failures.map(f => [f.what, f.checkpoint, f.got]), [['holding', 'c4', 'held by Mara Quill']]);
});

test('overall is the weighted mean of the dimensions that asserted something', () => {
  const r = run(s => { find(s, 'c_lamp').relations = []; }, e => { e.not_cast = []; e.not_places = []; e.props = []; e.checkpoints = []; });
  assert.deepEqual([r.dimensions.not_cast.total, r.dimensions.props.total, r.dimensions.checkpoints.total], [0, 0, 0]);
  const live = { cast: 1, personas: 0.25, places: 1, kind_hygiene: 1, value_hygiene: 1 };
  assert.deepEqual(Object.fromEntries(Object.keys(live).map(k => [k, r.dimensions[k].score])), live);
  const sum = Object.entries(live).reduce((n, [k, v]) => n + v * WEIGHTS[k], 0), weight = Object.keys(live).reduce((n, k) => n + WEIGHTS[k], 0);
  assert.equal(r.overall, Math.round((sum / weight) * 10000) / 10000);
  assert.deepEqual(WEIGHTS, { cast: 2, personas: 3, checkpoints: 3, not_cast: 1, not_places: 1, places: 1, props: 1, kind_hygiene: 1, value_hygiene: 1 });
});

test('retired nodes are never matched', () => {
  const r = run(s => { find(s, 'c_oren').retired = true; });
  assert.deepEqual(r.dimensions.cast.missing, ['oren']);
});

// ------------------------------------------------------------------------------------------------------------ adapters
const DUMP = fileURLToPath(new URL('./fixtures/mini-graph-dump.json', import.meta.url));

test('fromGraphDump: the full graph read becomes the normalised snapshot', () => {
  const s = fromGraphDump(readFileSync(DUMP, 'utf8'));
  assert.equal(s.project_id, 'project_mini');
  assert.deepEqual(s.time_points.map(t => t.id), ['time_point_0001', 'time_point_0002'], 'ordered by order');
  const n = id => s.nodes.find(x => x.id === id);
  const mara = n('character_mara_quill');
  assert.deepEqual([mara.kind, mara.name, mara.aka, mara.retired], ['characters', 'Mara Quill', ['Mara'], false]);
  assert.deepEqual(Object.keys(mara.fields).sort(), ['aka', 'hair_color', 'marks'], 'internal fields (_hybrid, _semantic_relations) are left out');
  assert.deepEqual(mara.relations, [{ relation: 'positioned_at', target: 'location_tram_depot_workshop', time_points: ['time_point_0001'], attrs: {} }]);
  assert.deepEqual(n('character_the_lamplighter').relations[0], { relation: 'persona_of', target: 'character_mara_quill', time_points: ['time_point_0002'], attrs: { physical: 'same_body', revealed_at: null } });
  assert.equal(n('character_old_draft').retired, true);
  assert.deepEqual(n('prop_wrench').aka, ['spanner']);
  // a fact present only in the top-level semantic list is kept; parents become born_from
  assert.deepEqual(n('prop_wrench').relations.map(r => [r.relation, r.target]), [['held_by', 'character_mara_quill']]);
  assert.deepEqual(n('dialogue_time_point_0002_1').relations.map(r => r.relation), ['spoken_by', 'born_from']);
  const [t1, t2] = s.time_points;
  assert.deepEqual(t1.frame_manifest, { source: 'staging', visible: ['character_mara_quill'], present_not_visible: [], wardrobe: { character_mara_quill: 'wardrobe_mara_quill_work' }, states: {}, place: 'location_tram_depot_workshop' });
  assert.deepEqual(t2.frame_manifest, { source: 'staging', visible: ['character_oren_vale'], present_not_visible: ['character_mara_quill', 'character_the_lamplighter'], wardrobe: {}, states: {}, place: null });
  // dialogue rows are stored as JSON text with a speaker name; the dialogue node of that time point says which node spoke
  assert.deepEqual(t2.dialogue, [{ speaker: 'character_oren_vale', speaker_name: 'Oren Vale', line: 'Number nine again?' }]);
  assert.deepEqual(t1.props, ['prop_wrench', 'location_tram_depot_workshop'], 'a wrong id is kept as stored');
  // the same payload wrapped the way an MCP client saves a tool result
  const wrapped = fromGraphDump([{ type: 'text', text: readFileSync(DUMP, 'utf8') }]);
  assert.equal(wrapped.nodes.length, s.nodes.length);
  assert.throws(() => fromGraphDump({ mode: 'cards', node_cards: [] }), /NOT_A_GRAPH_DUMP/);
});

test('a snapshot from a dump scores end to end', () => {
  const r = score(fromGraphDump(readFileSync(DUMP, 'utf8')), {
    case: 'mini', partial: true,
    cast: [{ key: 'mara', name: 'Mara Quill', accept: ['Mara'] }, { key: 'oren', name: 'Oren Vale', accept: [] }],
    personas: [{ key: 'lamplighter', name: 'The Lamplighter', accept: [], performer: 'mara', physical: 'same_body', revealed_quote: null }],
    places: [{ key: 'workshop', name: 'Workshop', accept: [], parent: 'depot' }, { key: 'depot', name: 'Tram Depot', accept: [], parent: null }],
    props: [{ key: 'wrench', name: 'spanner', accept: [] }],
    checkpoints: [
      { id: 'a', quote: 'lies under tram No. 9 with a wrench', visible: ['mara'], place: 'workshop', wardrobe: { mara: ['grey coverall'] }, holding: { mara: ['wrench'] } },
      { id: 'b', quote: 'Number nine again?', visible: ['oren'], not_visible: ['mara', 'lamplighter'], speaker: { line: 'Number nine again?', who: 'oren' } },
    ],
  });
  for (const k of ['cast', 'personas', 'places', 'props', 'checkpoints']) assert.equal(r.dimensions[k].score, 1, `${k}: ${JSON.stringify(r.dimensions[k].failures)}`);
  assert.deepEqual(r.resolved.find(e => e.key === 'workshop').via, 'tail');
  assert.deepEqual(r.dimensions.checkpoints.visible_sources, { staging: 2 });
  assert.deepEqual(r.dimensions.kind_hygiene.failures.map(f => [f.what, f.got, f.nodes]), [['props_holds_non_prop', 'locations', ['location_tram_depot_workshop']]]);
  assert.deepEqual(r.dimensions.value_hygiene.failures.map(f => [f.nodes[0], f.got]), [['character_mara_quill', 'marks: None'], ['wardrobe_mara_quill_work', 'headwear: none']]);
});

test('fromStore: reads a project through the store API (in-memory store), retired nodes marked, stored frame manifest kept', async () => {
  const { store, project_id } = await projectWithTimePoints(2);
  const row = (id, kind, name, fields = {}, time_points = []) => store.insert('sa_nodes', { project_id, id, kind, level: 4, name, version: 1, description: null, fields, time_points });
  await row('character_mara_quill', 'characters', 'Mara Quill', { aka: ['Mara'] }, ['time_point_0001', 'time_point_0002']);
  await row('character_the_lamplighter', 'characters', 'The Lamplighter', { persona_of: 'character_mara_quill' }, ['time_point_0002']);
  await row('character_gone', 'characters', 'Gone', { _retired: true });
  await row('location_depot', 'locations', 'Tram Depot', {}, ['time_point_0001']);
  await row('dialogue_1', 'dialogue', 'Evening.', { line: 'Evening.', _semantic_relations: [{ relation: 'spoken_by', target: 'character_the_lamplighter', time_points: ['time_point_0002'] }] }, ['time_point_0002']);
  await store.insert('sa_edges', { project_id, child_id: 'dialogue_1', parent_id: 'character_the_lamplighter' });
  await store.update('sa_time_points', { project_id, id: 'time_point_0001' }, { location: 'location_depot', cast: ['character_mara_quill'] });
  await store.update('sa_time_points', { project_id, id: 'time_point_0002' }, { cast: ['character_mara_quill', 'character_the_lamplighter'],
    frame_manifest: { source: 'agent', place: { node: 'location_depot', room: null }, visible: [{ node: 'character_the_lamplighter', performer: 'character_mara_quill', wardrobe: null, states: [] }], present_not_visible: ['character_mara_quill'] } });

  const s = await fromStore(store, project_id);
  assert.equal(s.project_id, project_id);
  assert.deepEqual(s.nodes.map(n => [n.id, n.retired]), [['character_gone', true], ['character_mara_quill', false], ['character_the_lamplighter', false], ['dialogue_1', false], ['location_depot', false]]);
  assert.deepEqual(s.nodes.find(n => n.id === 'character_the_lamplighter').relations, [{ relation: 'persona_of', target: 'character_mara_quill', time_points: [], attrs: { stored_as: 'field' } }]);
  assert.deepEqual(s.nodes.find(n => n.id === 'dialogue_1').relations.map(r => r.relation), ['spoken_by', 'born_from']);
  assert.deepEqual(s.time_points.map(t => [t.id, t.text, t.location, t.cast]), [
    ['time_point_0001', 'words of moment 1', 'location_depot', ['character_mara_quill']],
    ['time_point_0002', 'words of moment 2', null, ['character_mara_quill', 'character_the_lamplighter']]]);
  assert.deepEqual(s.time_points[1].frame_manifest, { source: 'agent', visible: ['character_the_lamplighter'], present_not_visible: ['character_mara_quill'], wardrobe: {}, states: {}, place: 'location_depot' });
  assert.deepEqual(s.time_points[1].dialogue, [{ speaker: 'character_the_lamplighter', speaker_name: null, line: 'Evening.' }]);
  assert.equal(s.time_points[0].frame_manifest, null);

  const r = score(s, { case: 'store', partial: true, cast: [{ key: 'mara', name: 'Mara Quill', accept: [] }],
    personas: [{ key: 'lamp', name: 'Lamplighter', accept: [], performer: 'mara' }],
    checkpoints: [{ id: 'x', quote: 'words of moment 2', visible: ['lamp'], not_visible: ['mara'], place: 'nowhere', speaker: { line: 'Evening.', who: 'lamp' } }] });
  assert.equal(r.dimensions.personas.score, 1, 'persona_of stored as a field links the persona');
  assert.deepEqual(r.dimensions.checkpoints.failures.map(f => f.what), ['unknown_key'], 'a key the expected file never defines is called out');
  await assert.rejects(fromStore(null, project_id), /NO_STORE/);
  await assert.rejects(fromStore(store, ''), /NO_PROJECT_ID/);
});

// ------------------------------------------------------------------------------------------------------------------ CLI
const CLI = fileURLToPath(new URL('../../eval/run.mjs', import.meta.url));
// the child gets an explicit environment with no store settings: these tests never reach a database
const ENV = Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^(SUPABASE_|SA_|SERVICE_TOKEN$)/.test(k)));
const cli = args => spawnSync(process.execPath, [CLI, ...args], { encoding: 'utf8', env: ENV, timeout: 60000 });

test('CLI: --project refuses politely when no store is configured, and bad arguments print the usage', () => {
  const refused = cli(['--case', 'masked-courier', '--project', 'project_x']);
  assert.equal(refused.status, 2);
  assert.match(refused.stderr, /needs a configured store/);
  assert.match(refused.stderr, /Nothing was read/);
  assert.equal(refused.stdout, '');
  for (const args of [[], ['--case', 'masked-courier'], ['--case', 'masked-courier', '--file', 'a.json', '--project', 'p'], ['--nope']]) {
    const bad = cli(args);
    assert.equal(bad.status, 2, args.join(' '));
    assert.match(bad.stderr, /usage: node eval\/run\.mjs/);
  }
  assert.match(cli(['--case', 'no-such-case', '--file', DUMP]).stderr, /no such case/);
  assert.match(cli(['--case', 'masked-courier', '--file', 'no-such-dump.json']).stderr, /no such file/);
});

test('CLI: prints the table and the failures, and --min turns a low overall into exit code 1', () => {
  const ok = cli(['--case', 'masked-courier', '--file', DUMP]);
  assert.equal(ok.status, 0, ok.stderr);
  assert.match(ok.stdout, /dimension\s+passed\/total\s+score\s+weight/);
  for (const k of [...Object.keys(WEIGHTS), 'extras', 'overall']) assert.match(ok.stdout, new RegExp(`^${k}\\s`, 'm'));
  assert.match(ok.stdout, /kind_hygiene: 1 failure/);
  assert.match(ok.stdout, /nodes: location_tram_depot_workshop/);
  const low = cli(['--case', 'masked-courier', '--file', DUMP, '--min', '0.99']);
  assert.equal(low.status, 1);
  assert.match(low.stderr, /below --min 0\.99/);
  assert.equal(cli(['--case', 'masked-courier', '--file', DUMP, '--min', '0']).status, 0);
});
