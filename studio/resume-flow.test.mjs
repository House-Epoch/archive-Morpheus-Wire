import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { CONFIG, runPregraph } from './pregraph.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}

const sc = x => ({ structuredContent: x });

// an in-memory checkpoint (get / async set), the same contract as studio/run-journal.mjs
function memCheckpoint() {
  const store = new Map(), log = [];
  return {
    log,
    get: k => (store.has(k) ? JSON.parse(store.get(k)) : undefined),
    async set(k, v) { store.set(k, JSON.stringify(v)); log.push(k); },
  };
}

test('runPregraph passes its checkpoint through runStage2Mode into runBinding: binding keys are set, binding.done last', async () => {
  // the first job is past Stage 1 (stage repair), so runPregraph goes straight to the binding stage on an empty graph
  const client = { call: async name => {
    if (name === 'story_atom_next') return sc({ stage: 'repair', forms: {}, validation: { problems: [] } });
    if (name === 'story_atom_graph') return sc({ time_points: [], nodes: [], parents: {}, semantic: [], counts: {} });
    if (name === 'story_atom_change') return sc({ written: 0, rejected: [] });
    throw new Error('unexpected tool ' + name);
  } };
  const cp = memCheckpoint();
  const config = { ...CONFIG, stage2Mode: 'binding', provider: 'replicate', replicateToken: 'k', bindingPasses: 1, callModel: async () => ({ text: '{}', input: 1, output: 1 }) };
  await runPregraph({ client, project: 'p1', config, checkpoint: cp });
  assert.ok(cp.log.includes('binding.p1.r1.answers'), 'round 1 answers are stored');
  assert.ok(cp.log.includes('binding.p1.r1.done'), 'round 1 is done');
  assert.ok(cp.log.includes('binding.p1.r2.done'), 'round 2 is done');
  assert.equal(cp.log.at(-1), 'binding.done', 'binding.done is the last key');
  assert.notEqual(cp.get('binding.done'), undefined);
});
