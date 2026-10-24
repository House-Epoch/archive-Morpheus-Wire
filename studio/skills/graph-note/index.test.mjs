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

// ---------------------------------------------------------------- the Investigator starts with the entry call (correction 4)
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const here = path.dirname(fileURLToPath(import.meta.url));
if (!process.env.STAGE2_SA_ROOT) {
  const guess = path.resolve(here, '../../../../storyatom/storyatom-cloud-mcp-commit');
  if (fs.existsSync(guess)) process.env.STAGE2_SA_ROOT = guess;
}
const { Investigator } = await import('../../skill/investigator.mjs');

/** A Story Atom with one open unresolved character, so the investigator has one flag to take. */
function openSA() {
  const g = {
    time_points: [{ id: 'time_point_0001', order: 1, text: 'A stranger leaned on the bar.' }],
    nodes: [{ id: 'character_stranger', kind: 'characters', name: 'a stranger', description: '', fields: { notes: 'unresolved: true (time points: time_point_0001)' }, time_points: ['time_point_0001'], version: 1 }],
    parents: {}, semantic: [],
  };
  return { async call(name) {
    if (name === 'story_atom_graph') return { structuredContent: g };
    if (name === 'story_atom_flags') return { structuredContent: { flags: [] } };
    if (name === 'story_atom_node') return { structuredContent: { versions: [] } };
    throw new Error('unexpected ' + name);
  } };
}
const openAnswer = async () => ({ text: JSON.stringify({ decision: 'open', relation: 'none', target_id: '', evidence_chain: [], reason: 'no evidence' }), input: 1, output: 1 });
const invConfig = { provider: 'test', repairModel: 'm', repairMaxTokens: 1000, investigator: { pollMs: 1000000 } };

test('graphNote start and resume start the attached Investigator; the mesh result is unchanged', async () => {
  for (const action of ['start', 'resume']) {
    const loop = fakeLoop();
    let started = 0;
    loop.investigator = { start: async () => { started++; return { running: true }; } };
    assert.deepEqual(await graphNote(loop, { action }), { running: true });
    assert.equal(started, 1, action + ': the investigator started once');
  }
});

test('a loop without an Investigator (sequential mode) starts normally', async () => {
  const loop = fakeLoop();
  assert.deepEqual(await graphNote(loop, { action: 'start' }), { running: true });
  assert.deepEqual(loop.calls, [['start']]);
});

test('start twice: one Investigator, one watcher, and it runs its flag', async () => {
  const inv = new Investigator({ project: 'project_x', client: openSA(), ask: openAnswer, config: invConfig });
  const loop = fakeLoop();
  loop.investigator = inv;
  await graphNote(loop, { action: 'start' });
  const timer = inv.timer;
  assert.ok(timer, 'the watcher is running after start');
  await graphNote(loop, { action: 'start' });
  assert.equal(inv.timer, timer, 'the second start keeps the same watcher (no second one)');
  await inv.idle();
  assert.equal(inv.counts.in, 1, 'one flag queued');
  assert.equal(inv.counts.calls, 1, 'one call, not one per start');
  inv.stop();
});
