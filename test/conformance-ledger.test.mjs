import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
import { loadRegistry } from '../src/registry.mjs';
import { loadRuleContracts, resolveStoryCounts, validateRuleStatement } from '../src/mtl/rule-contract.mjs';
import { PRNG_ID, seeded } from '../src/pcg/prng.mjs';
import { createEmptyWorldState, hashWorldState } from '../src/world/world-state.mjs';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const matrix = JSON.parse(await readFile(resolve(ROOT, 'spec/conformance-matrix.json'), 'utf8'));
const decisions = await readFile(resolve(ROOT, 'spec/NORMATIVE_DECISIONS.md'), 'utf8');
const resolutionSchema = JSON.parse(await readFile(resolve(ROOT, 'spec/resolution-manifest.schema.json'), 'utf8'));

test('conformance matrix is machine-readable with stable requirement IDs', () => {
  assert.equal(matrix.format, 'spatiallang-conformance-matrix');
  assert.ok(matrix.requirements.length >= 50);
  const ids = matrix.requirements.map((r) => r.id);
  assert.equal(new Set(ids).size, ids.length, 'requirement IDs must be unique');
  for (const req of matrix.requirements) {
    assert.ok(req.id && req.source && req.title);
    assert.ok(['missing', 'partial', 'implemented', 'certified'].includes(req.status));
    assert.ok(Array.isArray(req.implementation));
    assert.ok(Array.isArray(req.tests));
    assert.ok(Array.isArray(req.evidence));
  }
});

test('all 16 conformance test groups and 6 draft review gates are ledgered', () => {
  for (let i = 1; i <= 16; i += 1) {
    const id = 'MCG-CONF-TG-' + String(i).padStart(2, '0');
    assert.ok(matrix.requirements.some((r) => r.id === id), 'missing ' + id);
  }
  for (let i = 1; i <= 6; i += 1) {
    const id = 'MCG-GATE-' + String(i).padStart(2, '0');
    assert.ok(matrix.requirements.some((r) => r.id === id), 'missing ' + id);
  }
});

test('normative decisions document freezes required contradictions', () => {
  for (const id of ['ND-001', 'ND-002', 'ND-003', 'ND-004', 'ND-007', 'ND-008', 'ND-009']) {
    assert.ok(decisions.includes(id), 'missing decision ' + id);
  }
});

test('registry inventory matches ND-008 tier counts and v3.8 assembly catalog', async () => {
  const registry = await loadRegistry();
  assert.equal(registry.entries.length, 117);
  assert.equal(registry.entries.filter((e) => e.tier === 'primitive').length, 7);
  assert.equal(registry.entries.filter((e) => e.tier === 'A').length, 37);
  assert.equal(registry.entries.filter((e) => e.tier === 'B').length, 73);
  assert.equal(registry.rules.length, 13);
  assert.deepEqual(
    registry.rules.map((rule) => rule.code).sort(),
    ['bed', 'boa', 'bus', 'city', 'din', 'hs', 'path', 'pn', 'rom', 'stl', 'stv', 'sty', 'tn'],
  );
});

test('rule contracts reject unknown parameters and resolve story totals', () => {
  const contracts = loadRuleContracts();
  assert.equal(contracts.rules.hs.callParameters.story.default, 1);
  assert.throws(
    () => validateRuleStatement({ code: 'hs', args: { rm: 1, foo: 'bar' }, line: 2 }),
    (error) => error.code === 'MCG310',
  );
  const stories = resolveStoryCounts({ storiesUp: 3, storiesDown: 0, args: {} });
  assert.equal(stories.aboveGround, 3);
  assert.equal(stories.heightM, 9);
  const storyArg = resolveStoryCounts({ storiesUp: 0, storiesDown: 0, args: { story: 3 } });
  assert.equal(storyArg.aboveGround, 3);
  assert.equal(storyArg.heightM, 9);
});

test('SpatialLangPRNG-0.1.1 is deterministic', () => {
  assert.equal(PRNG_ID, 'SpatialLangPRNG-0.1.1');
  const a = seeded(4471);
  const b = seeded(4471);
  assert.deepEqual([a(), a(), a()], [b(), b(), b()]);
});

test('world-state hash is stable for identical entity sets', () => {
  const world = createEmptyWorldState({ seed: 1, unit: 'm', tod: 'day' });
  const h1 = hashWorldState(world);
  const h2 = hashWorldState(world);
  assert.equal(h1, h2);
  assert.equal(h1.length, 64);
});

test('resolution manifest schema declares required fields', () => {
  assert.equal(resolutionSchema.$id, 'urn:spatiallang:schema:resolution-manifest:0.1.1');
  for (const key of ['format', 'entities', 'rules', 'worldHash', 'seed']) {
    assert.ok(resolutionSchema.required.includes(key));
  }
});

test('conformance report script prints summary and exits 0', () => {
  const r = spawnSync(process.execPath, [resolve(ROOT, 'scripts/conformance-report.mjs')], {
    cwd: ROOT,
    encoding: 'utf8',
  });
  assert.equal(r.status, 0, r.stderr || r.stdout);
  assert.match(r.stdout, /conformance ledger/i);
  assert.match(r.stdout, /estimated completeness/i);
});
