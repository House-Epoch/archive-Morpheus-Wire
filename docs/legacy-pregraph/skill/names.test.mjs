import { test } from 'node:test';
import assert from 'node:assert/strict';
import { nameTier, bestName, bestMember, shortFormGroups } from './names.mjs';

test('nameTier 1: full proper names, with titles and suffixes', () => {
  for (const n of [
    'Tony Stark', 'Captain Jack Sparrow', 'King Richard Adams the Fourth', 'Richard Adams IV',
    'Commander Lyron Alsire', 'Martin Luther King Jr.', 'Officer Jane Reed', 'TONY STARK',
    'Aragorn son of Arathorn',
  ]) {
    assert.equal(nameTier(n), 1, n);
  }
});

test('nameTier 1: screenplay cue with a stage direction is the same as the name', () => {
  assert.equal(nameTier('TONY STARK (V.O.)'), 1);
});

test('nameTier 2: title plus one name word', () => {
  for (const n of ['Mr. Stark', 'Captain Sparrow', 'King Richard', 'Dr. Strange', 'Officer Reed']) {
    assert.equal(nameTier(n), 2, n);
  }
});

test('nameTier 3: one name word alone', () => {
  for (const n of ['Tony', 'Stark', 'Richard', 'Alsire', 'Lyron', 'TONY']) {
    assert.equal(nameTier(n), 3, n);
  }
});

test('nameTier 4: a title or short role alone', () => {
  for (const n of ['the King', 'the Commander', 'the bartender', 'a vendor', 'NEIGHBOR', 'A VENDOR', 'Mr.']) {
    assert.equal(nameTier(n), 4, n);
  }
});

test('nameTier 5: pronouns and bare generic person words', () => {
  for (const n of ['he', 'him', 'his', 'she', 'her', 'they', 'them', 'someone', 'somebody', 'the man', 'the woman']) {
    assert.equal(nameTier(n), 5, n);
  }
});

test('nameTier 6: descriptions and clauses', () => {
  for (const n of [
    'an adult business owner', 'girl who just raided a dorm laundry room', 'Evan, soaked through',
    'a man who runs the shop on the corner', 'Tony Stark, soaked through', 'the old bartender',
  ]) {
    assert.equal(nameTier(n), 6, n);
  }
});

test('nameTier: blank text is the weakest tier', () => {
  assert.equal(nameTier(''), 6);
  assert.equal(nameTier('   '), 6);
});

test("bestName: Nik's case, the regnal full name beats title, role and pronoun", () => {
  assert.equal(
    bestName(['Richard', 'the King', 'King Richard', 'he', 'King Richard Adams the Fourth']),
    'King Richard Adams the Fourth',
  );
});

test("bestName: Nik's case, the full name with a title beats the bare name and the pronoun", () => {
  assert.equal(
    bestName(['Alsire', 'the Commander', 'Lyron', 'him', 'Commander Lyron Alsire']),
    'Commander Lyron Alsire',
  );
});

test("bestName: Nik's case, a title plus surname beats a description and a pronoun", () => {
  assert.equal(bestName(['Mr. Stark', 'an adult business owner', 'he']), 'Mr. Stark');
});

test("bestName: Nik's case, the full name beats the first name and the name with a description", () => {
  assert.equal(bestName(['Tony', 'Tony Stark', 'Tony Stark, soaked through']), 'Tony Stark');
});

test("bestName: Nik's case, a role beats a description", () => {
  assert.equal(bestName(['a man who runs the shop on the corner', 'the bartender']), 'the bartender');
});

test("bestName: Nik's case, equal tier goes to the higher count", () => {
  assert.equal(bestName(['A VENDOR', 'the vendor'], { 'the vendor': 3, 'A VENDOR': 1 }), 'the vendor');
  assert.equal(bestName(['A VENDOR', 'the vendor'], new Map([['A VENDOR', 4], ['the vendor', 1]])), 'A VENDOR');
});

test("bestName: Nik's case, the full title name beats the bare name", () => {
  assert.equal(
    bestName(['Captain Sparrow', 'Jack Sparrow', 'Captain Jack Sparrow']),
    'Captain Jack Sparrow',
  );
});

test('bestName: a still-tied pair goes to the earliest in the list', () => {
  assert.equal(bestName(['Tony', 'Stark']), 'Tony');
  assert.equal(bestName(['Stark', 'Tony']), 'Stark');
});

test('bestName: blank entries are ignored; empty input gives an empty string', () => {
  assert.equal(bestName(['', '   ', 'Tony']), 'Tony');
  assert.equal(bestName([]), '');
  assert.equal(bestName(['', null, undefined]), '');
});

test('bestName: the winner is a lower tier even when it is used less often', () => {
  assert.equal(bestName(['Tony Stark', 'Tony'], { 'Tony': 50 }), 'Tony Stark');
});

test('bestMember: same hierarchy over node ids', () => {
  const names = { n1: 'he', n2: 'the Commander', n3: 'Commander Lyron Alsire', n4: 'Lyron' };
  assert.equal(bestMember(['n1', 'n2', 'n3', 'n4'], (id) => names[id]), 'n3');
});

test('bestMember: counts break a tie in tier, then list order', () => {
  const names = { a: 'the vendor', b: 'A VENDOR' };
  const uses = { a: 1, b: 3 };
  assert.equal(bestMember(['a', 'b'], (id) => names[id], (id) => uses[id]), 'b');
  assert.equal(bestMember(['a', 'b'], (id) => names[id]), 'a');
});

test('bestMember: no usable name gives null; empty list gives null', () => {
  assert.equal(bestMember([], () => 'x'), null);
  assert.equal(bestMember(['a'], () => ''), null);
});

test('shortFormGroups: a first name alone joins the one full name with that first name; the canonical is bestName', () => {
  const nodes = [{ id: 'a', name: 'Tony' }, { id: 'b', name: 'Tony Stark' }, { id: 'c', name: 'Pepper Potts' }];
  const groups = shortFormGroups(nodes);
  assert.deepEqual(groups, [['a', 'b']]);
  assert.equal(bestName(groups[0].map(id => nodes.find(n => n.id === id).name)), 'Tony Stark');
});

test('shortFormGroups: a first name with two different full names is not grouped', () => {
  assert.deepEqual(shortFormGroups([{ id: 'a', name: 'Tony' }, { id: 'b', name: 'Tony Stark' }, { id: 'c', name: 'Tony Montana' }]), []);
});

test('shortFormGroups: a surname alone is never pre-merged, even with one full name that carries it', () => {
  assert.deepEqual(shortFormGroups([{ id: 'a', name: 'Stark' }, { id: 'b', name: 'Tony Stark' }]), []);
  assert.deepEqual(shortFormGroups([{ id: 'a', name: 'Stark' }, { id: 'b', name: 'Howard Stark' }, { id: 'c', name: 'Tony Stark' }]), []);
});

test('shortFormGroups: a title plus surname is never pre-merged (a father can share the surname)', () => {
  assert.deepEqual(shortFormGroups([{ id: 'a', name: 'Mr. Stark' }, { id: 'b', name: 'Tony Stark' }]), []);
  assert.deepEqual(shortFormGroups([{ id: 'a', name: 'Mercer' }, { id: 'b', name: 'Julie Mercer' }, { id: 'c', name: 'Evan Mercer' }]), []);
});

test('shortFormGroups: a bare title joins the one full title plus name node with that title', () => {
  const nodes = [{ id: 'a', name: 'OFFICER' }, { id: 'b', name: 'OFFICER JANE REED' }];
  const groups = shortFormGroups(nodes);
  assert.deepEqual(groups, [['a', 'b']]);
  assert.equal(bestName(groups[0].map(id => nodes.find(n => n.id === id).name)), 'OFFICER JANE REED');
});

test('shortFormGroups: a bare title with a title plus one word is NOT merged (not a full name)', () => {
  assert.deepEqual(shortFormGroups([{ id: 'a', name: 'OFFICER' }, { id: 'b', name: 'OFFICER BARBRADY' }]), []);
});

test('shortFormGroups: a bare title with two different full title plus name nodes is not grouped', () => {
  assert.deepEqual(shortFormGroups([{ id: 'a', name: 'OFFICER' }, { id: 'b', name: 'OFFICER JANE REED' }, { id: 'c', name: 'OFFICER JOHN DOE' }]), []);
});

test('shortFormGroups: the same name without its leading article is one group', () => {
  const nodes = [{ id: 'a', name: 'A VENDOR' }, { id: 'b', name: 'the vendor' }, { id: 'c', name: 'Pepper Potts' }];
  assert.deepEqual(shortFormGroups(nodes), [['a', 'b']]);
});

test('shortFormGroups: pronouns are never grouped, and a single full name alone is nothing to group', () => {
  assert.deepEqual(shortFormGroups([{ id: 'a', name: 'he' }, { id: 'b', name: 'Tony Stark' }, { id: 'c', name: 'she' }]), []);
  assert.deepEqual(shortFormGroups([{ id: 'a', name: 'he' }, { id: 'b', name: 'Tony' }]), []);
});

test('shortFormGroups: a description or a role is not a short form; the list order is kept', () => {
  assert.deepEqual(shortFormGroups([{ id: 'a', name: 'the man in the hat' }, { id: 'b', name: 'Tony Stark' }, { id: 'c', name: 'bartender' }]), []);
  assert.deepEqual(shortFormGroups([{ id: 'x', name: 'Steve Rogers' }, { id: 'y', name: 'Rogers' }, { id: 'z', name: 'Steve' }]), [['x', 'z']]);
});
