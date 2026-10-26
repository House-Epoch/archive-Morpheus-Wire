import test from 'node:test';
import assert from 'node:assert/strict';
import { provenPairs, gateMerges, gateMode, aliasIn, namingIn, appositionIn, headingIn } from './evidence-gate.mjs';

const story = texts => { const m = new Map(texts.map((t, i) => [`tp${i + 1}`, t])); return { textOf: id => m.get(id) ?? '', nextTp: id => (m.has(`tp${Number(id.slice(2)) + 1}`) ? `tp${Number(id.slice(2)) + 1}` : null) }; };
const node = (id, name, tps = ['tp1']) => ({ id, name, time_points: tps });
const pairsOf = ps => ps.map(p => `${[p.a, p.b].sort().join('+')} ${p.rule}`).sort();

test('gateMode: off unless 014 or wide', () => {
  assert.equal(gateMode(''), null);
  assert.equal(gateMode('1'), '014');
  assert.equal(gateMode('014'), '014');
  assert.equal(gateMode('wide'), 'wide');
  assert.equal(gateMode('yes'), null);
});

test('E1: an explicit parenthetical alias proves the pair; the same names apart do not (EXP-014 counterfactuals)', () => {
  assert.equal(aliasIn('peter parker (spidey) swings past.', 'peter parker', 'spidey'), true);
  assert.equal(aliasIn('peter parker watched spidey swing past.', 'peter parker', 'spidey'), false);
  const { textOf } = story(['Peter Parker (Spidey) swings past the bridge.']);
  assert.deepEqual(pairsOf(provenPairs([node('a', 'Peter Parker'), node('b', 'Spidey')], textOf)), ['a+b E1 alias']);
});

test('E1: a name shared by two nodes never pairs (two claimants -> the agents)', () => {
  const { textOf } = story(['Peter Parker (Spidey) swings past. Spidey waves.']);
  assert.deepEqual(provenPairs([node('a', 'Peter Parker'), node('b', 'Spidey'), node('c', 'SPIDEY')], textOf), []);
});

test('E1: only time points where both nodes appear are read', () => {
  const { textOf } = story(['Peter Parker (Spidey) swings past.', 'Spidey lands.']);
  assert.deepEqual(provenPairs([node('a', 'Peter Parker', ['tp1']), node('b', 'Spidey', ['tp2'])], textOf), []);
});

test('mode 014 ignores the wide rules', () => {
  const { textOf } = story(['Bruce Wayne, known as Batman, stands on the roof.']);
  assert.deepEqual(provenPairs([node('a', 'Bruce Wayne'), node('b', 'Batman')], textOf, { mode: '014' }), []);
  assert.deepEqual(pairsOf(provenPairs([node('a', 'Bruce Wayne'), node('b', 'Batman')], textOf, { mode: 'wide' })), ['a+b E2 naming']);
});

test('E2: naming phrases in either order', () => {
  assert.equal(namingIn('the stranger, called the man with no name, rides in.', 'the stranger', 'the man with no name'), true);
  assert.equal(namingIn('selina kyle, a.k.a. catwoman, smiles.', 'selina kyle', 'catwoman'), true);
  assert.equal(namingIn('selina kyle meets catwoman.', 'selina kyle', 'catwoman'), false);
});

test('E3: apposition with an article or possessive role, never a list', () => {
  assert.equal(appositionIn('alfred, the butler, opens the door.', 'alfred', 'the butler'), true);
  assert.equal(appositionIn('alfred, his butler.', 'alfred', 'his butler'), true);
  assert.equal(appositionIn('alfred, the butler, and robin wait.', 'alfred', 'the butler'), false);
  assert.equal(appositionIn('alfred, robin, wait.', 'alfred', 'robin'), false);   // no article: a list of names
});

test('E4: a scene heading and "the <head word>" in that or the next time point, when one place has that word', () => {
  assert.equal(headingIn('ext. wayne manor - night. rain.', 'wayne manor', 'the manor'), true);
  assert.equal(headingIn('they talk about wayne manor.', 'wayne manor', 'the manor'), false);
  const { textOf, nextTp } = story(['EXT. WAYNE MANOR - NIGHT. Rain falls.', 'Bruce walks up to the manor.']);
  const places = [node('a', 'WAYNE MANOR', ['tp1']), node('b', 'the manor', ['tp2'])];
  assert.deepEqual(pairsOf(provenPairs(places, textOf, { mode: 'wide', kind: 'locations', nextTp })), ['a+b E4 heading']);
  // a second place with the same head word: the agents decide
  const two = [...places, node('c', 'Stark Manor', ['tp2'])];
  assert.deepEqual(provenPairs(two, textOf, { mode: 'wide', kind: 'locations', nextTp }), []);
  // characters never use E4
  assert.deepEqual(provenPairs(places, textOf, { mode: 'wide', kind: 'characters', nextTp }), []);
});

test('gateMerges: a merge proven end to end skips the check; one link by name only keeps it for the check', () => {
  const pairs = [{ a: 'a', b: 'b', rule: 'E1 alias', time_point: 'tp1', quote: 'q' }];
  const { auto, check } = gateMerges([{ members: ['a', 'b'], rules: ['x'], why: [] }, { members: ['a', 'b', 'c'], rules: ['x'], why: [] }, { members: ['d', 'e'], rules: ['C2 surname'], why: [] }], pairs);
  assert.deepEqual(auto.map(m => m.members), [['a', 'b']]);
  assert.equal(auto[0].proof.length, 1);
  assert.deepEqual(check.map(m => m.members), [['a', 'b', 'c'], ['d', 'e']]);
});
