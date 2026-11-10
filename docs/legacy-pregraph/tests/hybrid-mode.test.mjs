import test from 'node:test';
import assert from 'node:assert/strict';
import { buildMode, HYBRID_STEPS } from '../../service/sa/hybrid/mode.mjs';

test('the hybrid is the default build', () => {
  assert.equal(buildMode({}, {}), 'hybrid');
  assert.equal(buildMode(undefined, {}), 'hybrid');
  assert.equal(buildMode({}, { STORY_ATOM_BUILD: '' }), 'hybrid');
  assert.equal(buildMode({}, { STORY_ATOM_BUILD: 'something-else' }), 'hybrid');
});

test('legacy is only the rollback: env STORY_ATOM_BUILD=legacy or config.build = legacy', () => {
  assert.equal(buildMode({}, { STORY_ATOM_BUILD: 'legacy' }), 'legacy');
  assert.equal(buildMode({}, { STORY_ATOM_BUILD: ' Legacy ' }), 'legacy');
  assert.equal(buildMode({ build: 'legacy' }, {}), 'legacy');
});

test('config.build wins over the environment', () => {
  assert.equal(buildMode({ build: 'hybrid' }, { STORY_ATOM_BUILD: 'legacy' }), 'hybrid');
  assert.equal(buildMode({ build: 'legacy' }, { STORY_ATOM_BUILD: 'hybrid' }), 'legacy');
});

test('the hybrid step list is the contract list', () => {
  assert.deepEqual([...HYBRID_STEPS], ['roster', 'time_graph', 'grouped', 'culture_bind', 'enrich', 'l5', 'l6', 'staging', 'compile', 'write']);
  assert.ok(Object.isFrozen(HYBRID_STEPS));
});
