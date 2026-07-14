import test from 'node:test';
import assert from 'node:assert/strict';

import {
  SpatialLangSyntaxError,
  parseSpatialLang,
  serializeSpatialLang,
} from '../src/mtl/parser.mjs';
import { SpatialLangSemanticError } from '../src/mtl/errors.mjs';
import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';

const HEADER = 'W seed=38 u=m tod=dusk';
const registry = await loadRegistry();

test('v3.8 W fields parse, range-check, and canonicalize in fixed order', () => {
  const ast = parseSpatialLang('W cld=9 scope=region seed=38 mn=7 tod=dusk u=m');
  assert.equal(ast.header.scope, 'region');
  assert.equal(ast.header.mn, 7);
  assert.equal(ast.header.cld, 9);
  assert.equal(serializeSpatialLang(ast), 'W seed=38 u=m tod=dusk scope=region mn=7 cld=9');
  assert.throws(() => parseSpatialLang('W seed=1 u=m tod=day mn=8'), /mn must be between 0 and 7/);
  assert.throws(() => parseSpatialLang('W seed=1 u=m tod=day cld=10'), /cld must be between 0 and 9/);
});

test('R accepts compact assembly codes, instance IDs, and legacy built-ins', () => {
  const source = [HEADER, 'R stl(pop=200) tn1 dn=4 *', 'R city(hs=2)'].join('\n');
  const ast = parseSpatialLang(source);
  const settlement = ast.statements.find((statement) => statement.code === 'stl');
  assert.equal(settlement.instanceId, 'tn1');
  assert.equal(settlement.args.pop, 200);
  assert.match(serializeSpatialLang(ast), /R stl\(pop=200\) tn1 dn=4 \*/);
  assert.ok(ast.statements.some((statement) => statement.code === 'city'));
  assert.throws(() => parseSpatialLang(HEADER + '\nR settlement(pop=2)'), /Invalid assembly code/);
});

test('dep links and intentional sizes round-trip canonically', () => {
  const source = [HEADER, 'L kit dep=liv', 'P bx island @0,0,0 s!=3.2,2,1'].join('\n');
  const ast = parseSpatialLang(source);
  const place = ast.statements.find((statement) => statement.type === 'place');
  assert.equal(place.sizeIntentional, true);
  const canonical = serializeSpatialLang(ast);
  assert.match(canonical, /L kit dep=liv/);
  assert.match(canonical, /s!=3.2,2,1/);
  assert.equal(serializeSpatialLang(parseSpatialLang(canonical)), canonical);
});

test('catalog size sanity warnings distinguish unconfirmed and intentional overrides', () => {
  const unconfirmed = compileSpatialLang([HEADER, 'P bx island @0,0,0 s=3.2,2,1'].join('\n'), registry);
  const intentional = compileSpatialLang([HEADER, 'P bx island @0,0,0 s!=3.2,2,1'].join('\n'), registry);
  assert.ok(unconfirmed.diagnostics.some((item) => item.code === 'MCG-SIZE-WARN' && /s!=/u.test(item.repairLine)));
  assert.ok(intentional.diagnostics.some((item) => item.code === 'MCG-SIZE-INTENTIONAL' && /confirmed=yes/u.test(item.repairLine)));
  assert.match(intentional.canonicalSource, /s!=3.2,2,1/u);
});

test('cut compiles to a concrete dollhouse shot with visibility metadata', () => {
  const source = [
    HEADER,
    'P hs hs2 @0,0,0 s=10,8,6',
    'K cut(hs2,story=1) @t=4.5',
  ].join('\n');
  const parsed = parseSpatialLang(source);
  assert.match(serializeSpatialLang(parsed), /K @t=4.5 cut\(hs2,story=1\)/);
  const result = compileSpatialLang(source, registry);
  const shot = result.scene.cameras[0];
  assert.equal(shot.operation, 'cut');
  assert.equal(shot.cutaway.mode, 'dollhouse');
  assert.equal(shot.cutaway.story, 1);
  assert.equal(shot.visibility.hideCeiling, true);
  assert.equal(shot.visibility.hideRoof, true);
  assert.equal(shot.visibility.hideOccludingNearWalls, true);
  assert.equal(shot.visibility.targetId, 'hs2');
  assert.deepEqual(shot.visibility.targetEnvelopeM, [10, 8]);
  assert.deepEqual(shot.visibility.cutawayCenterM, [0, 0]);
  assert.equal(shot.visibility.occlusionMode, 'target-envelope');
  assert.ok(Array.isArray(shot.eye) && Array.isArray(shot.look));
  assert.throws(() => parseSpatialLang(HEADER + '\nK cut(hs2)'), /requires story=N/);
});

test('E severities parse while legacy E canonicalizes to hard E!', () => {
  const source = [
    HEADER,
    'E P:2 legacy-error msg=old',
    'E! P:3 hard-error msg=bad',
    'E? P:4 size-warning msg=large',
  ].join('\n');
  const ast = parseSpatialLang(source);
  const errors = ast.statements.filter((statement) => statement.type === 'error');
  assert.deepEqual(errors.map((statement) => statement.severity), ['hard', 'hard', 'warning']);
  const canonical = serializeSpatialLang(ast);
  assert.equal(canonical.includes('\nE P:'), false);
  assert.match(canonical, /E! P:2 legacy-error/);
  assert.match(canonical, /E\? P:4 size-warning/);
  assert.match(new SpatialLangSyntaxError('bad', 2, 1, 'P').repairLine, /^E! /);
  assert.match(new SpatialLangSemanticError('bad', 'MCG200', 'P:2').repairLine, /^E! /);
});

test('D add accepts exactly P, C, or X payloads and preserves legacy P input', () => {
  const source = [
    HEADER,
    'D add ch legacy @0,0,0',
    'D add P ch chair @1,0,0',
    'D add C carla @chair',
    'D add X 3 @chair',
  ].join('\n');
  const canonical = serializeSpatialLang(parseSpatialLang(source));
  assert.match(canonical, /D add P ch legacy @0,0,0/);
  assert.match(canonical, /D add P ch chair @1,0,0/);
  assert.match(canonical, /D add C carla @chair/);
  assert.match(canonical, /D add X 3 @chair/);
  assert.equal(serializeSpatialLang(parseSpatialLang(canonical)), canonical);
  assert.throws(() => parseSpatialLang(HEADER + '\nD add M chair wd'), SpatialLangSyntaxError);
});

test('targeted relations remove a redundant targeted pose from canonical form', () => {
  const source = [
    HEADER,
    'P ch seat @0,0,0',
    'C beth @seat pose=sit sit=seat',
    'A @t=0 beth pose=sit sit=seat face=seat',
  ].join('\n');
  const canonical = serializeSpatialLang(parseSpatialLang(source));
  assert.equal(canonical.includes('pose=sit'), false);
  assert.match(canonical, /C beth @seat sit=seat/);
  assert.match(canonical, /A @t=0 beth face=seat sit=seat/);
});
