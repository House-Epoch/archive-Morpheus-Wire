// parseForms is transport only: it finds the JSON object in a reply; it never inspects or changes the content.
import test from 'node:test';
import assert from 'node:assert/strict';
import { parseForms } from '../pregraph.mjs';

test('plain {forms} reply', () => assert.deepEqual(parseForms('{"forms":{"characters":[]}}'), { characters: [] }));
test('bare kind map and code fence', () => assert.deepEqual(parseForms('```json\n{"props":[{"name":"x"}]}\n```'), { props: [{ name: 'x' }] }));
test('a stray extra closing brace after a complete reply keeps the reply', () =>
  assert.deepEqual(parseForms('{"forms":{"characters":[{"node":"character_a","born_from":["B"]}]}}}'), { characters: [{ node: 'character_a', born_from: ['B'] }] }));
test('braces inside strings do not end the object', () => assert.deepEqual(parseForms('{"forms":{"dialogue":[{"name":"say } then {"}]}} trailing'), { dialogue: [{ name: 'say } then {' }] }));
test('unreadable stays null', () => { assert.equal(parseForms('no json here'), null); assert.equal(parseForms('{"forms": [1,'), null); });
