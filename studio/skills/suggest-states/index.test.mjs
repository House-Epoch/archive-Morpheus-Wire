import test from 'node:test';
import assert from 'node:assert/strict';
import { SUGGEST_STATES, STATE_ACTIONS, suggestStates } from './index.mjs';

const stub = (reply = { ok: true, data: { states: [] } }) => {
  const calls = [];
  const run = async (ctx, name, json) => { calls.push([name, JSON.parse(json)]); return reply; };
  return { calls, run };
};
const PROJECT = 'project_julie';

test('descriptor names the skill and lists the eight actions', () => {
  assert.equal(SUGGEST_STATES.name, 'suggest-states');
  assert.deepEqual(SUGGEST_STATES.input_schema.properties.action.enum, STATE_ACTIONS);
  assert.deepEqual(STATE_ACTIONS, ['list', 'suggest', 'accept', 'decline', 'confirm', 'drop', 'add', 'swap']);
});

test('each action goes to the states tool with its fields', async () => {
  const s = stub();
  await suggestStates({ ctx: {}, run: s.run, project_id: PROJECT, action: 'list' });
  await suggestStates({ ctx: {}, run: s.run, project_id: PROJECT, action: 'suggest', decide: false });
  await suggestStates({ ctx: {}, run: s.run, project_id: PROJECT, action: 'accept', suggestions: [1, 3] });
  await suggestStates({ ctx: {}, run: s.run, project_id: PROJECT, action: 'confirm', states: ['julie_wet_hair'] });
  await suggestStates({ ctx: {}, run: s.run, project_id: PROJECT, action: 'add', of_node: 'julie', differences: 'wet hair', time_points: ['time_point_0004'] });
  assert.deepEqual(s.calls.map(([n]) => n), ['states', 'states', 'states', 'states', 'states']);
  assert.deepEqual(s.calls[0][1], { project_id: PROJECT, action: 'list' });
  assert.deepEqual(s.calls[2][1].suggestions, [1, 3]);
  assert.equal(s.calls[4][1].of_node, 'julie');
});

test('an action without its fields is refused before any call', async () => {
  const cases = [
    { action: 'accept' },
    { action: 'confirm', states: [] },
    { action: 'add', of_node: 'julie', differences: 'wet hair' },
    { action: 'swap', differences: 'broken arm' },
  ];
  for (const c of cases) {
    const s = stub();
    await assert.rejects(suggestStates({ ctx: {}, run: s.run, project_id: PROJECT, ...c }), e => e.code === 'invalid_request');
    assert.equal(s.calls.length, 0, c.action);
  }
});

test('bad input is invalid_request: unknown action, duplicate suggestions, extra fields, bad ids', async () => {
  const bad = [
    { project_id: PROJECT, action: 'generate' },
    { project_id: PROJECT, action: 'accept', suggestions: [1, 1] },
    { project_id: PROJECT, action: 'list', prompt: 'make it' },
    { project_id: 'julie', action: 'list' },
    { action: 'list' },
  ];
  for (const input of bad) {
    const s = stub();
    await assert.rejects(suggestStates({ ctx: {}, run: s.run, ...input }), e => e.code === 'invalid_request');
    assert.equal(s.calls.length, 0);
  }
});

test('GRAPH_NOT_MATURE from the states tool passes through as the code', async () => {
  const s = stub({ ok: false, data: { error: 'GRAPH_NOT_MATURE' } });
  await assert.rejects(suggestStates({ ctx: {}, run: s.run, project_id: PROJECT, action: 'suggest' }), e => e.code === 'GRAPH_NOT_MATURE');
});
