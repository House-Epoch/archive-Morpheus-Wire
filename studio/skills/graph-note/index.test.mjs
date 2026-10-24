import test from 'node:test';
import assert from 'node:assert/strict';
import { GRAPH_NOTE, graphNote } from './index.mjs';

const fakeLoop = () => {
  const calls = [];
  return { calls, ready: Promise.resolve(),
    start: async () => { calls.push(['start']); return { running: true }; },
    status: () => { calls.push(['status']); return { running: false }; },
    inbox: async item => { calls.push(['inbox', item]); return 'inbox_1'; },
    receipt: id => { calls.push(['receipt', id]); return id === 'inbox_1' ? { id, kind: 'note', status: 'applied', deliveries: [], ripples: [] } : null; } };
};

test('descriptor is a valid schema object', () => {
  assert.equal(GRAPH_NOTE.name, 'graph-note');
  assert.equal(GRAPH_NOTE.input_schema.type, 'object');
  assert.deepEqual(GRAPH_NOTE.input_schema.properties.action.enum, ['start', 'resume', 'status', 'note', 'source', 'correction', 'receipt']);
  assert.ok('id' in GRAPH_NOTE.input_schema.properties);
  assert.deepEqual(GRAPH_NOTE.input_schema.required, ['project_id', 'action']);
});
test('start and resume call loop.start', async () => {
  for (const action of ['start', 'resume']) {
    const loop = fakeLoop();
    assert.deepEqual(await graphNote(loop, { action }), { running: true });
    assert.deepEqual(loop.calls, [['start']]);
  }
});
test('status reads the loop status', async () => {
  const loop = fakeLoop();
  assert.deepEqual(await graphNote(loop, { action: 'status' }), { running: false });
});
test('note and source go to the inbox and return the id', async () => {
  const loop = fakeLoop();
  assert.deepEqual(await graphNote(loop, { action: 'note', text: 'hi' }), { id: 'inbox_1' });
  assert.deepEqual(await graphNote(loop, { action: 'source', text: 'body', name: 'Ep2' }), { id: 'inbox_1' });
  assert.deepEqual(loop.calls, [['inbox', { kind: 'note', text: 'hi' }], ['inbox', { kind: 'source', text: 'body', name: 'Ep2' }]]);
});
test('bad input is invalid_request', async () => {
  const loop = fakeLoop();
  for (const bad of [{}, { action: 'nope' }, { action: 'note' }, { action: 'source', text: '  ' }, { action: 'note', text: 5 }, { action: 'correction' }, { action: 'receipt' }, { action: 'receipt', id: 'x' }, { action: 'receipt', id: 'inbox_' }])
    await assert.rejects(graphNote(loop, bad), { code: 'invalid_request' });
  await assert.rejects(graphNote(null, { action: 'status' }), { code: 'invalid_request' });
  assert.deepEqual(loop.calls, []);
});
test('correction goes to the inbox with kind correction', async () => {
  const loop = fakeLoop();
  assert.deepEqual(await graphNote(loop, { action: 'correction', text: 'Mara is 40, not 30' }), { id: 'inbox_1' });
  assert.deepEqual(loop.calls, [['inbox', { kind: 'correction', text: 'Mara is 40, not 30' }]]);
});
test('receipt returns loop.receipt(id)', async () => {
  const loop = fakeLoop();
  assert.deepEqual(await graphNote(loop, { action: 'receipt', id: 'inbox_1' }), { id: 'inbox_1', kind: 'note', status: 'applied', deliveries: [], ripples: [] });
  assert.deepEqual(loop.calls, [['receipt', 'inbox_1']]);
});
test('unknown receipt id is not_found', async () => {
  await assert.rejects(graphNote(fakeLoop(), { action: 'receipt', id: 'inbox_99' }), { code: 'not_found' });
});
test('a loop without receipt() is invalid_request', async () => {
  const { receipt, ...old } = fakeLoop();
  await assert.rejects(graphNote(old, { action: 'receipt', id: 'inbox_1' }), { code: 'invalid_request' });
});
