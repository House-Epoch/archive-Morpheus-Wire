import test from 'node:test';
import assert from 'node:assert/strict';

import { compileSpatialLang } from '../src/mtl/compiler.mjs';
import { loadRegistry } from '../src/registry.mjs';

const registry = await loadRegistry();
const HEADER = 'W seed=42 u=m tod=day scope=region mn=3 cld=4';

test('named population settlement honors disclosure and keeps it canonical', () => {
  const source = [
    HEADER,
    'R stl(pop=200) tn1',
    'P sy tn1.twr1 @120,80 label="Water Tower"',
  ].join('\n');
  const first = compileSpatialLang(source, registry);
  const second = compileSpatialLang(first.canonicalSource, registry);
  const rule = first.resolutionManifest.rules.find((item) => item.rootId === 'tn1');
  assert.equal(rule.code, 'stl');
  assert.equal(rule.population, 200);
  assert.deepEqual(rule.disclosures, ['tn1.twr1']);
  assert.equal(first.worldState.entities.find((entity) => entity.id === 'tn1.twr1').origin, 'explicit');
  assert.deepEqual(first.scene.anchorPositions['tn1.twr1'], [106, 0, 80]);
  assert.equal(first.worldHash, second.worldHash);
  assert.equal(second.canonicalSource, first.canonicalSource);
});

test('large vehicle occupants inherit seat and vehicle movement', () => {
  const result = compileSpatialLang([
    HEADER,
    'R bus(rows=3,seats=2) bs1',
    'C beth @bs1.st2 sit=bs1.st2 label="Beth"',
    'D mov bs1 @40,0,10',
  ].join('\n'), registry);
  assert.equal(result.scene.parenting.parents['bs1.st2'], 'bs1');
  assert.equal(result.scene.parenting.parents.beth, 'bs1.st2');
  assert.deepEqual(result.scene.anchorPositions.bs1, [40, 0, 10]);
  const seat = result.scene.anchorPositions['bs1.st2'];
  assert.deepEqual(result.scene.anchorPositions.beth, seat);
  assert.ok(result.scene.parenting.immutableAnchors.includes('bs1.st2'));
  assert.equal(result.resolutionManifest.rules[0].rulePackVersion, '1.0.0');
});

test('vehicle sockets reject mutation', () => {
  assert.throws(
    () => compileSpatialLang([
      HEADER,
      'R bus(rows=2,seats=2) bs1',
      'D del bs1.st1',
    ].join('\n'), registry),
    (error) => error.code === 'MCG311' && /^E! /u.test(error.repairLine),
  );
});

test('room, story, and arrangement assemblies are first-class compressed rules', () => {
  const room = compileSpatialLang([HEADER, 'R rom(type=bth) bath1'].join('\n'), registry);
  const story = compileSpatialLang([HEADER, 'R sty(rm=2,kit=1) story1 *'].join('\n'), registry);
  const arrangement = compileSpatialLang([HEADER, 'R din() meal1'].join('\n'), registry);
  assert.equal(room.resolutionManifest.rules[0].gateAssertions.gate1.passed, true);
  assert.ok(Object.keys(room.scene.anchorPositions).some((id) => id === 'bath1.tl1'));
  assert.equal(story.resolutionManifest.rules[0].code, 'sty');
  assert.ok(Object.keys(story.scene.anchorPositions).some((id) => id.startsWith('story1.')));
  assert.equal(arrangement.resolutionManifest.rules[0].compressed, true);
  assert.deepEqual(
    Object.keys(arrangement.scene.anchorPositions).filter((id) => id.startsWith('meal1.')).sort(),
    ['meal1.ch1', 'meal1.ch2', 'meal1.ch3', 'meal1.ch4', 'meal1.tb1'],
  );
  assert.match(arrangement.canonicalSource, /^W[^\n]*\nR din\(\) meal1$/u);
});

test('explicit dep= creates the only non-hermetic dependency cluster', () => {
  const result = compileSpatialLang([
    HEADER,
    'R bld(rm=0,kit=1,liv=1) home *',
    'L kit dep=liv',
  ].join('\n'), registry);
  assert.equal(result.scene.hermetic.default, true);
  assert.deepEqual(result.scene.hermetic.dependencies, [
    { source: 'home.kit', target: 'home.liv', mode: 'atomic-hermetic-cluster' },
  ]);
});

test('D add accepts C and X payloads as well as P', () => {
  const result = compileSpatialLang([
    HEADER,
    'P pz plaza @0,0,0 label="Plaza"',
    'D add C ada @plaza label="Ada"',
    'D add X 2 @plaza',
    'D add P ch seat @1,0,0 label="Seat"',
  ].join('\n'), registry);
  assert.ok(result.scene.anchorPositions.ada);
  assert.ok(result.scene.anchorPositions.Xt1);
  assert.ok(result.scene.anchorPositions.Xt2);
  assert.ok(result.scene.anchorPositions.seat);
  assert.match(result.canonicalSource, /D add C ada @plaza/u);
  assert.match(result.canonicalSource, /D add X 2 @plaza/u);
  assert.match(result.canonicalSource, /D add P ch seat/u);
});

