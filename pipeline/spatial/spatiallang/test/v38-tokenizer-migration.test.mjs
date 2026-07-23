import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

import { parseSpatialLang, serializeSpatialLang } from '../src/mtl/parser.mjs';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';
import { listAllMnemonics } from '../src/agent/mnemonic-tokens.mjs';
import {
  LEGACY_OBJECT_CODE_ALIASES,
  LEGACY_POSE_CODE_ALIASES,
  LEGACY_RELATION_CODE_ALIASES,
  LEGACY_RULE_CODE_ALIASES,
} from '../src/registry/legacy-aliases.mjs';

const registry = await loadRegistry();
const HEADER = 'W seed=38 u=m tod=day';
const realInventory = JSON.parse(
  await readFile(new URL('../generated/bench/xai-grok-4.3-mnemonic-inventory.json', import.meta.url), 'utf8'),
);

test('target-tokenizer migration removes fragmented spellings from the canonical registry', () => {
  const namespaces = [
    [registry.entries, LEGACY_OBJECT_CODE_ALIASES],
    [registry.relations, LEGACY_RELATION_CODE_ALIASES],
    [registry.poses, LEGACY_POSE_CODE_ALIASES],
    [registry.rules, LEGACY_RULE_CODE_ALIASES],
  ];
  for (const [items, aliases] of namespaces) {
    const codes = new Set(items.map((item) => item.code));
    for (const [legacy, canonical] of Object.entries(aliases)) {
      assert.equal(codes.has(legacy), false, legacy + ' must not remain a canonical catalog code');
      assert.equal(codes.has(canonical), true, canonical + ' must be published');
    }
  }
});

test('every pre-freeze object spelling remains accepted and canonicalizes to its measured replacement', () => {
  for (const [legacy, canonical] of Object.entries(LEGACY_OBJECT_CODE_ALIASES)) {
    const ast = parseSpatialLang([HEADER, 'P ' + legacy + ' item @0,0,0'].join('\n'));
    assert.match(serializeSpatialLang(ast), new RegExp('^P ' + canonical + ' item ', 'm'));
    assert.ok(registry.byCode.has(legacy), legacy + ' compatibility lookup');
  }
});

test('legacy relation, pose, and assembly spellings migrate without breaking old source', () => {
  const relation = serializeSpatialLang(parseSpatialLang([
    HEADER,
    'P ch seat @0,0,0',
    'C beth @seat',
    'L beth knl=seat grb=seat',
  ].join('\n')));
  assert.match(relation, /gra=seat kne=seat/u);

  const pose = serializeSpatialLang(parseSpatialLang([HEADER, 'C beth @0,0,0 pose=cbt(2)'].join('\n')));
  assert.match(pose, /pose=war\(2\)/u);

  const building = compileSpatialLang([HEADER, 'R bld(rm=1) *'].join('\n'), registry);
  assert.match(building.canonicalSource, /^R hs\(/mu);
  assert.equal(building.resolutionManifest.rules[0].code, 'hs');

  const arrangement = compileSpatialLang([HEADER, 'R bds() set1'].join('\n'), registry);
  assert.match(arrangement.canonicalSource, /^R bed\(\) set1$/mu);
  assert.equal(arrangement.resolutionManifest.rules[0].code, 'bed');
});

test('official Grok 4.3 inventory certifies every canonical mnemonic as one token', () => {
  assert.equal(realInventory.provider, 'xai');
  assert.equal(realInventory.model, 'grok-4.3');
  assert.equal(realInventory.endpoint, '/v1/tokenize-text');
  assert.deepEqual(realInventory.registry, { id: registry.id, version: registry.version });
  assert.equal(realInventory.totalMnemonics, listAllMnemonics(registry).length);
  assert.equal(realInventory.singleTokenCount, realInventory.totalMnemonics);
  assert.equal(realInventory.multiTokenCount, 0);
  assert.deepEqual(realInventory.multiTokenCodes, []);
  assert.match(realInventory.stamp, /^sha256:[0-9a-f]{64}$/u);
});
