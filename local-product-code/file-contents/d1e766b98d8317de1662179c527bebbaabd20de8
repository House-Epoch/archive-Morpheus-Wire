import test from 'node:test';
import assert from 'node:assert/strict';
import { decideCaller } from '../../service/sa/decide-model.mjs';

test('the state decision reaches the real model function with a model and a prompt, and returns its parsed answer', async () => {
  const seen = [];
  // the real pregraph callModel needs model and prompt: without a model it throws, which is the live INTERNAL_ERROR
  const callModel = async a => {
    seen.push(a);
    if (typeof a.model !== 'string' || typeof a.prompt !== 'string') throw new TypeError('model and prompt are required');
    return { text: '{"decisions":[{"time_point":"time_point_0001","answer":"SAME"}]}' };
  };
  const call = decideCaller(callModel, { repairModel: 'fixture-model', repairMaxTokens: 1000 });
  const out = await call({ task: 'decide_states', system: 'rules', input: { cast: { id: 'character_a' } } });
  assert.deepEqual(out, { decisions: [{ time_point: 'time_point_0001', answer: 'SAME' }] });
  assert.equal(seen[0].callType, 'decide_states');
  assert.equal(seen[0].model, 'fixture-model');
  assert.equal(seen[0].system, 'rules');
  assert.deepEqual(JSON.parse(seen[0].prompt), { cast: { id: 'character_a' } });
});
