import test from 'node:test';
import assert from 'node:assert/strict';
import { castLine, placeLine } from './story-look.mjs';

test('a cast line carries the enrichment look fields and marks an inferred one', () => {
  const line = castLine({ name: 'Mara', description: 'a ship captain', fields: { species: 'human', skin: 'tan', hair_color: 'black', eyes: 'green', age: '40', wardrobe: 'blue coat', provenance: 'inferred', evidence: '' } });
  for (const part of ['Mara', 'a ship captain', 'human', 'skin tan', 'hair black', 'eyes green', 'age 40', 'blue coat']) assert.ok(line.includes(part), part);
  assert.ok(line.endsWith('(inferred)'));
  assert.ok(!line.includes('evidence'));
});

test('an evidence-backed or plain cast member has no inferred mark; a bare one is just the name', () => {
  assert.equal(castLine({ name: 'Tom', fields: { age: '30', provenance: 'evidence' } }), 'Tom (age 30)');
  assert.equal(castLine({ name: 'Ann' }), 'Ann');
  assert.equal(castLine({ name: 'Old', description: 'x', fields: { appearance: 'tall' } }), 'Old (x, tall)');
});

test('the inferred mark survives a long look being cut', () => {
  const line = castLine({ name: 'Long', description: 'w '.repeat(300), fields: { provenance: 'inferred' } });
  assert.ok(line.endsWith('(inferred)'));
  assert.ok(line.length < 260);
});

test('a place line carries architecture, era, light and weather, and the inferred mark', () => {
  const line = placeLine({ name: 'Harbor', description: 'a busy port', fields: { architecture: 'stone quays', era: '1850s', lighting: 'low sun', weather: 'fog', provenance: 'inferred' } });
  for (const part of ['Harbor', 'a busy port', 'stone quays', 'era 1850s', 'low sun', 'fog']) assert.ok(line.includes(part), part);
  assert.ok(line.endsWith('(inferred)'));
  assert.equal(placeLine({ name: 'Void' }), 'Void');
});

test('object and list values never print as [object Object]', () => {
  const line = castLine({ name: 'Z', fields: { age: { a: 1 }, skin: ['pale', 'freckled'] } });
  assert.ok(!line.includes('[object Object]'));
  assert.ok(line.includes('pale, freckled'));
});
