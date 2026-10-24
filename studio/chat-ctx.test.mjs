import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createSkillOps, skillToolCtx } from './skill-ops.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'allowed@example.invalid' };
const stranger = { id: 'u2', email: 'other@example.invalid' };

/** Fake ops: every operation records its name and arguments and returns a marker. */
function fakeOps() {
  const calls = [];
  const op = name => (...args) => { calls.push([name, ...args]); return { name }; };
  return {
    calls,
    graphNoteStatus: op('graphNoteStatus'), graphNoteStart: op('graphNoteStart'), graphNoteInbox: op('graphNoteInbox'),
    graphNoteReceipt: op('graphNoteReceipt'),
    addSourceSuggest: op('addSourceSuggest'), addSourceView: op('addSourceView'), addSourceSubmit: op('addSourceSubmit'), addSourceCancel: op('addSourceCancel'),
  };
}

test('skillToolCtx: each chat call reaches the same operation with this person bound', () => {
  const ops = fakeOps();
  const ctx = skillToolCtx(ops, person);
  ctx.graphNote.status(P);
  ctx.graphNote.start(P);
  ctx.graphNote.note(P, { text: 'Rosa is Julie\'s cousin.', name: 'Notes' });
  ctx.addSource.suggest(P, { text: 'INT. KITCHEN - NIGHT', name: 'Scene 4' });
  ctx.addSource.view(P);
  ctx.addSource.submit(P, { after: null });
  ctx.addSource.submit(P, { after: 'tp_3' });
  ctx.addSource.submit(P);
  ctx.addSource.cancel(P);
  const [status, start, note, suggest, view, submitNull, submitAfter, submitNone, cancel] = ops.calls;
  assert.deepEqual(status, ['graphNoteStatus', person, P]);
  assert.deepEqual(start, ['graphNoteStart', person, P]);
  assert.deepEqual(note, ['graphNoteInbox', person, P, { kind: 'note', text: 'Rosa is Julie\'s cousin.', name: 'Notes' }]);
  assert.equal(suggest[0], 'addSourceSuggest');
  assert.deepEqual(suggest.slice(1, 3), [person, P]);
  assert.equal(suggest[3].text, 'INT. KITCHEN - NIGHT');
  assert.equal(suggest[3].name, 'Scene 4');
  assert.deepEqual(view, ['addSourceView', person, P]);
  assert.deepEqual(submitNull, ['addSourceSubmit', person, P, { after: null }]);
  assert.deepEqual(submitAfter, ['addSourceSubmit', person, P, { after: 'tp_3' }]);
  assert.deepEqual(submitNone, ['addSourceSubmit', person, P, {}]);   // no placement confirmed yet: the body has no `after` key
  assert.deepEqual(cancel, ['addSourceCancel', person, P]);
});

test('skillToolCtx: note defaults to kind note; a correction is passed as a correction; a source is refused before any call', async () => {
  const ops = fakeOps();
  const ctx = skillToolCtx(ops, person);
  ctx.graphNote.note(P, { text: 'x' });
  ctx.graphNote.note(P, { text: 'no, the bathroom is upstairs', kind: 'correction', name: 'Fix' });
  assert.deepEqual(ops.calls[0], ['graphNoteInbox', person, P, { kind: 'note', text: 'x', name: undefined }]);
  assert.deepEqual(ops.calls[1], ['graphNoteInbox', person, P, { kind: 'correction', text: 'no, the bathroom is upstairs', name: 'Fix' }]);
  assert.throws(() => ctx.graphNote.note(P, { text: 'a scene', kind: 'source' }), { status: 400, message: 'invalid_request' });
  assert.equal(ops.calls.length, 2);
});

test('skillToolCtx: receipt goes to the receipt operation with this person, project and id', () => {
  const ops = fakeOps();
  assert.deepEqual(skillToolCtx(ops, person).graphNote.receipt(P, 'inbox_3'), { name: 'graphNoteReceipt' });
  assert.deepEqual(ops.calls[0], ['graphNoteReceipt', person, P, 'inbox_3']);
});

function realOps(env = {}, dataDir = undefined) {
  return createSkillOps({
    env, dataDir, users: new Set([person.email]), maxWords: 100, maxChars: 1000, pregraphActive: new Set(),
    mcp: async () => { throw new Error('service reached in a test that must stop before it'); },
    livePerson: p => p, callWithSession: fn => fn(), recordCost: async () => undefined,
    providerReady: () => ({ ok: true }), callModel: async () => ({}), config: {},
  });
}

test('operations check the project id first, then the person\'s access, and keep their status and message', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'skill-ops-'));
  try {
    const ops = realOps({}, dir);
    await assert.rejects(ops.graphNoteStatus(person, 'not a project'), { status: 400, message: 'invalid_project' });
    await assert.rejects(ops.addSourceSuggest(person, 'not a project', { text: 'x' }), { status: 400, message: 'invalid_project' });
    await assert.rejects(ops.graphNoteStatus(stranger, P), { status: 403, message: 'pregraph_not_allowed' });
    await assert.rejects(ops.addSourceSuggest(stranger, P, { text: 'x' }), { status: 403, message: 'pregraph_not_allowed' });
    await assert.rejects(ops.addSourceSuggest(person, P, {}), { status: 400, message: 'text_required' });
    await assert.rejects(ops.addSourceSuggest(person, P, { text: 'w '.repeat(500) }), { status: 413, message: 'source_too_long' });
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('graph note inbox: body checks come before the project is opened; sequential mode takes no correction', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'skill-ops-'));
  try {
    const ops = realOps({}, dir);
    await assert.rejects(ops.graphNoteInbox(person, P, { kind: 'bogus', text: 'x' }), { status: 400, message: 'invalid_request' });
    await assert.rejects(ops.graphNoteInbox(person, P, { kind: 'note', text: '   ' }), { status: 400, message: 'invalid_request' });
    await assert.rejects(ops.graphNoteInbox(person, P, { kind: 'note', text: 'x'.repeat(1001) }), { status: 413, message: 'source_too_long' });
    const sequential = realOps({ GRAPH_NOTE_MODE: 'sequential' }, dir);
    await assert.rejects(sequential.graphNoteInbox(person, P, { kind: 'correction', text: 'fix it' }), { status: 400, message: 'unsupported_kind' });
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('add source view, submit and cancel without a run: not found; nothing is busy; the sweep is safe', async () => {
  const dir = await mkdtemp(path.join(tmpdir(), 'skill-ops-'));
  try {
    const ops = realOps({}, dir);
    assert.equal(ops.addSourceBusy(person.id), false);
    assert.throws(() => ops.addSourceView(person, P), { status: 404, message: 'not_found' });
    assert.throws(() => ops.addSourceCancel(person, P), { status: 404, message: 'not_found' });
    await assert.rejects(ops.addSourceSubmit(person, P, {}), { status: 404, message: 'not_found' });
    assert.doesNotThrow(() => ops.sweep());
    assert.throws(() => ops.investigatorStatus(person, P), { status: 404, message: 'not_found' });
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('the chat ctx surfaces the operation\'s own errors unchanged', async () => {
  const ctx = skillToolCtx(realOps(), person);
  await assert.rejects(ctx.graphNote.status('bad'), { status: 400, message: 'invalid_project' });
  await assert.rejects(ctx.addSource.suggest(P, {}), { status: 400, message: 'text_required' });
});
