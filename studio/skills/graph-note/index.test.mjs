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
test('the module exports exactly GRAPH_NOTE and graphNote', async () => {
  const mod = await import('./index.mjs');
  assert.deepEqual(Object.keys(mod).sort(), ['GRAPH_NOTE', 'graphNote']);
  assert.equal(typeof mod.graphNote, 'function');
});
test('descriptor: project_id pattern, id pattern, no extra properties', () => {
  const p = GRAPH_NOTE.input_schema.properties;
  assert.equal(GRAPH_NOTE.input_schema.additionalProperties, false);
  assert.equal(p.project_id.pattern, '^project_[a-z0-9_]{1,160}$');
  assert.equal(p.id.pattern, '^inbox_\\d+$');
  assert.deepEqual(Object.keys(p).sort(), ['action', 'id', 'name', 'project_id', 'text']);
});
test('status waits for loop.ready before it reads the loop', async () => {
  const loop = fakeLoop();
  let open;
  loop.ready = new Promise(r => { open = r; });
  loop.status = () => { loop.calls.push(['status']); return { running: true }; };
  const pending = graphNote(loop, { action: 'status' });
  assert.deepEqual(loop.calls, []);
  open();
  assert.deepEqual(await pending, { running: true });
  assert.deepEqual(loop.calls, [['status']]);
});
test('a loop error from inbox() propagates unchanged', async () => {
  const loop = fakeLoop();
  loop.inbox = async () => { throw Object.assign(new Error('inbox_full'), { code: 'inbox_full' }); };
  await assert.rejects(graphNote(loop, { action: 'note', text: 'hi' }), { message: 'inbox_full' });
});
test('a correction on a loop without receipt() (sequential) is refused with code unsupported_kind, HTTP 400', async () => {
  const { receipt, ...seq } = fakeLoop();
  await assert.rejects(graphNote(seq, { action: 'correction', text: 'Mara is 40' }), err => err.code === 'unsupported_kind' && err.status === 400);
  assert.deepEqual(seq.calls ?? [], []);
  assert.deepEqual(await graphNote(seq, { action: 'note', text: 'hi' }), { id: 'inbox_1' });
});
test('a full inbox keeps code inbox_full and its status 429 through graphNote', async () => {
  const loop = fakeLoop();
  loop.inbox = async () => { throw Object.assign(new Error('inbox_full'), { code: 'inbox_full', status: 429 }); };
  await assert.rejects(graphNote(loop, { action: 'note', text: 'hi' }), err => err.code === 'inbox_full' && err.status === 429);
});
test('descriptor output lists the receipt pointer, unplaced and the ripple statuses', () => {
  for (const word of ['pointer', 'spans', 'unplaced', 'capped', 'bounced', 'unsupported_kind', 'inbox_full', 'settled'])
    assert.ok(GRAPH_NOTE.output.includes(word), 'output mentions ' + word);
});

test('descriptor output names the applied_rippling receipt status and its meaning', () => {
  assert.ok(GRAPH_NOTE.output.includes('applied_rippling'));
  assert.ok(GRAPH_NOTE.output.includes('(not final)'));
});
