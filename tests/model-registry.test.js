// Phase 8 (2026-11-10): the model registry is the single record. These pins keep it that way:
// every routed model resolves in the registry with a valid reference-priority order, the
// adapters' provider ids ARE the registry values (no literals of their own), and the skills
// folder on disk holds exactly the registered skills (no duplicate or orphan jobs).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync } from 'node:fs';
import { MODELS, REF_JOBS, ROUTES, modelOf, providerModelId } from '../src/core/execution/routes.js';
import { REPLICATE_NANO_MODEL, REPLICATE_ZIMAGE_MODEL } from '../src/core/execution/replicate-images.js';
import { OPENAI_IMAGE_MODEL } from '../src/core/execution/openai-images.js';
import { SEEDANCE_ENDPOINT } from '../src/core/execution/native-higgsfield.js';
import { SKILLS } from '../src/core/orchestration-skills.js';

test('registry: every routed model resolves, with a valid ref_priority', () => {
  const routed = new Set(Object.values(ROUTES).flatMap(r => [r.model, r.fallback]).filter(Boolean));
  assert.ok(routed.size >= 4);
  for (const key of routed) {
    const m = modelOf(key);
    assert.ok(m, 'routed model missing from the registry: ' + key);
    assert.ok(Array.isArray(m.ref_priority), key);
    assert.equal(new Set(m.ref_priority).size, m.ref_priority.length, key + ' ref_priority has duplicates');
    for (const job of m.ref_priority) assert.ok(REF_JOBS.includes(job), key + ' names a non-job: ' + job);
  }
  for (const [key, m] of Object.entries(MODELS)) {
    assert.ok(m.label && m.providers && Object.keys(m.providers).length > 0, key + ' incomplete');
  }
});

test('registry: adapter provider ids are the registry values', () => {
  assert.equal(REPLICATE_NANO_MODEL, 'google/nano-banana-2.1');
  assert.equal(REPLICATE_NANO_MODEL, providerModelId('nano_banana_2_1', 'replicate'));
  assert.equal(REPLICATE_ZIMAGE_MODEL, providerModelId('zimage_turbo', 'replicate'));
  assert.equal(OPENAI_IMAGE_MODEL, providerModelId('gpt_image_2_5_openai', 'openai'));
  assert.equal(SEEDANCE_ENDPOINT, providerModelId('seedance_2_5', 'higgsfield_endpoint'));
  assert.equal(providerModelId('seedance_2_5', 'replicate'), 'bytedance/seedance-2.5');
});

test('registry: flagship routes carry ref_priority matching their model', () => {
  assert.deepEqual(ROUTES.board_frame.ref_priority, modelOf(ROUTES.board_frame.model).ref_priority);
  assert.deepEqual(ROUTES.clip.ref_priority, modelOf(ROUTES.clip.model).ref_priority);
});

test('skills: the folders on disk are exactly the registered skills (no duplicate jobs)', () => {
  const dirs = readdirSync(new URL('../skills/', import.meta.url), { withFileTypes: true })
    .filter(d => d.isDirectory()).map(d => d.name).sort();
  const registered = SKILLS.map(s => s.path.split('/')[1]).sort();
  assert.deepEqual(dirs, registered);
  const names = SKILLS.map(s => s.name);
  assert.equal(new Set(names).size, names.length, 'duplicate skill names');
});
