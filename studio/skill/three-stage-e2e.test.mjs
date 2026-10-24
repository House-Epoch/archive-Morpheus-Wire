// Three-stage binding, end to end with the real fast-bind.mjs and binding.mjs: a fake Story Atom client and a fake model.
// Default config (bindingStages 'three'): fast-bind calls come first (stage 'binding'), then the cleanup calls (stage 'cleanup').
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { runPregraph } from '../pregraph.mjs';
import { loadDefs } from './schema.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
await loadDefs();

const tp = i => `time_point_${String(i + 1).padStart(4, '0')}`;
const TPS = ['Tony Stark walks into the lab.', 'Stark looks at the suit.', 'Pepper Potts calls Stark.', 'Stark leaves the lab.'];
const sc = x => ({ structuredContent: x });

// Story Atom: a graph with Tony Stark and Stark already merged by fast-bind (born_from), and the phone already same_as.
function fakeStoryAtom(job) {
  const st = {
    tps: TPS.map((text, i) => ({ id: tp(i), order: i + 1, text })),
    nodes: new Map(), parents: { c2: ['c1'] }, semantic: [{ node: 'p2', relation: 'same_as', target: 'p1', time_points: [tp(2)] }],
  };
  for (const n of [
    { id: 'c1', kind: 'characters', name: 'Tony Stark', time_points: [tp(0)] },
    { id: 'c2', kind: 'characters', name: 'Stark', time_points: [tp(1), tp(3)] },
    { id: 'c3', kind: 'characters', name: 'Pepper Potts', time_points: [tp(2)] },
    { id: 'p1', kind: 'props', name: 'PHONE', time_points: [tp(0)] },
    { id: 'p2', kind: 'props', name: "STARK'S PHONE", time_points: [tp(2)] },
  ]) st.nodes.set(n.id, { version: 1, description: '', fields: {}, ...n });
  let next = 0;
  const client = {
    calls: [],
    async call(name) {
      client.calls.push(name);
      if (name === 'story_atom_next') return sc(next++ === 0 ? job : { done: true, stage: 'satisfied' });
      if (name === 'story_atom_submit') return sc({ accepted: true });
      if (name === 'story_atom_graph') return sc({ time_points: st.tps, nodes: [...st.nodes.values()], parents: st.parents, semantic: st.semantic, counts: {} });
      if (name === 'story_atom_change') return sc({ written: 0, rejected: [] });
      throw new Error('unexpected tool ' + name);
    },
  };
  return client;
}

test('three (default): fast-bind model calls come before the cleanup calls, with the stage events in order', async () => {
  const job = { stage: 'cleanup', job: 'cleanup_1', instructions: 'C', forms: {} };
  const client = fakeStoryAtom(job);
  const log = [], reports = [], recs = [];
  const callModel = async ({ cacheKey }) => {
    log.push('model');
    return { text: '{}', input: 1, output: 1, reasoning: 0, cached: 0, format: 'json_schema', cache_key: cacheKey };
  };
  const loadStage = async name => (name === 'fast-bind' ? import('./fast-bind.mjs') : import('./binding.mjs'));
  const config = { provider: 'test', repairModel: 'm-test', repairEffort: 'low', repairMaxTokens: 1000, replicateToken: 'k', callModel, loadStage };
  const report = r => { reports.push(r); if (r.type === 'stage') log.push(`${r.stage}:${r.state}`); };
  const record = async r => { recs.push(r); if (r.kind === 'model') log.push(`record:${r.stage}`); };

  const result = await runPregraph({ client, project: 'p1', stage2Mode: 'binding', config, report, record });
  assert.equal(result.done, true);

  // the stage events, in order, each start before its done, with ms on done
  const stages = reports.filter(r => r.type === 'stage');
  assert.deepEqual(stages.map(r => [r.stage, r.state]), [
    ['time_graph', 'start'], ['time_graph', 'done'],
    ['binding', 'start'], ['binding', 'done'],
    ['cleanup', 'start'], ['cleanup', 'done'],
  ]);
  for (const r of stages.filter(r => r.state === 'done')) assert.equal(typeof r.ms, 'number');
  assert.deepEqual(recs.filter(r => r.kind === 'stage_done').map(r => r.stage), ['time_graph', 'binding', 'cleanup']);

  // model calls: all inside the binding window come first, then all inside the cleanup window; none before binding starts
  const b0 = log.indexOf('binding:start'), b1 = log.indexOf('binding:done'), c0 = log.indexOf('cleanup:start'), c1 = log.indexOf('cleanup:done');
  const models = log.map((e, i) => [e, i]).filter(([e]) => e === 'model').map(([, i]) => i);
  assert.ok(models.length > 0);
  assert.ok(models.every(i => (i > b0 && i < b1) || (i > c0 && i < c1)), 'every model call sits inside the binding or the cleanup window');
  assert.ok(models.some(i => i > b0 && i < b1), 'fast-bind made model calls');
  assert.ok(models.some(i => i > c0 && i < c1), 'cleanup made model calls');
  assert.ok(b1 < c0, 'binding finishes before cleanup starts');

  // records carry their stage: fast-bind rows say binding, cleanup rows say cleanup
  const modelRecs = recs.filter(r => r.kind === 'model');
  assert.ok(modelRecs.some(r => r.stage === 'binding'));
  assert.ok(modelRecs.some(r => r.stage === 'cleanup'));
  assert.ok(modelRecs.every(r => r.stage === 'binding' || r.stage === 'cleanup'));
  assert.ok(modelRecs.findIndex(r => r.stage === 'cleanup') > modelRecs.map(r => r.stage).lastIndexOf('binding'));
});
