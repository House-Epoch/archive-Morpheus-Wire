import test from 'node:test';
import assert from 'node:assert/strict';
import { TOOLS } from './graph-note.mjs';

const P = 'project_julie_opening';
const tool = TOOLS.find(t => t.name === 'graph_note');

// A status object shaped like GraphNoteMesh.status() (studio/skill/graph-note-mesh.mjs) as the route returns it.
// receipts is an ARRAY of the person's notes: { id, kind, status }.
const status = (s = {}) => ({
  project: P, mode: 'mesh', started: false, running: false, settled: true, running_levels: [], max_parallel: 6,
  postman: { running: false, items: 0 }, postbox: [], inboxes: { L1: [], L2: [], L3: [], L4: [], L5: [], L6: [] },
  completed: [], failed: [], receipts: [], runs: 0, last_error: null, ...s,
});

// Fake ctx.graphNote (CONTRACT.md + Amendment 1). start() flips the fake loop to running, as the real mesh does.
function fakeCtx({ running = false, started = false, receipts = [], postbox = [], inboxes, failed = [], settled } = {}) {
  const calls = [];
  const state = { running, started, receipts, postbox, inboxes, failed, settled };
  const view = () => status({
    started: state.started, running: state.running, settled: state.settled ?? !state.running,
    receipts: state.receipts, postbox: state.postbox, failed: state.failed,
    ...(state.inboxes ? { inboxes: state.inboxes } : {}),
  });
  return {
    calls, project: P, person: { id: 'u1', email: 'x@example.invalid' },
    graphNote: {
      async status(project) { calls.push(['status', project]); return view(); },
      async start(project) { calls.push(['start', project]); state.started = true; state.running = true; return view(); },
      async note(project, body) { calls.push(['note', project, body]); return { id: 'inbox_3' }; },
      async receipt(project, id) { calls.push(['receipt', project, id]); return state.receiptById?.[id] ?? null; },
    },
  };
}

test('note when the loop is stopped: starts it, then sends the note as kind note by default', async () => {
  const ctx = fakeCtx({ running: false, started: false });
  const out = await tool.handler(ctx, { action: 'note', text: "Rosa is Julie's cousin" });
  assert.deepEqual(ctx.calls.map(c => c[0]), ['status', 'start', 'note']);
  assert.deepEqual(ctx.calls[2], ['note', P, { text: "Rosa is Julie's cousin", kind: 'note' }]);
  assert.equal(out.accepted, true);
  assert.equal(out.note_id, 'inbox_3');
  assert.equal(out.tell, 'Noted.');
  assert.doesNotMatch(out.tell, /Added|update the story/);
});

test('note with kind correction sends kind correction', async () => {
  const ctx = fakeCtx({ running: true, started: true });
  await tool.handler(ctx, { action: 'note', kind: 'correction', text: "That's wrong, the bathroom is in Julie's house" });
  assert.deepEqual(ctx.calls.map(c => c[0]), ['status', 'note']);
  assert.deepEqual(ctx.calls[1], ['note', P, { text: "That's wrong, the bathroom is in Julie's house", kind: 'correction' }]);
});

test('note when the loop is running: sends the note without starting it', async () => {
  const ctx = fakeCtx({ running: true, started: true });
  const out = await tool.handler(ctx, { action: 'note', text: 'Rosa is a cousin' });
  assert.deepEqual(ctx.calls.map(c => c[0]), ['status', 'note']);
  assert.equal(out.accepted, true);
  assert.equal(out.note_id, 'inbox_3');
});

test('note that the loop does not accept comes back as not accepted, in plain words', async () => {
  const ctx = fakeCtx({ running: true, started: true });
  ctx.graphNote.note = async () => ({});
  const out = await tool.handler(ctx, { action: 'note', text: "Rosa is Julie's cousin" });
  assert.equal(out.accepted, false);
  assert.equal(out.note_id, null);
  assert.equal(out.tell, "That didn't land. Do you want me to send it again?");
});

test('status counts only the person\'s receipts; postbox and inboxes are not counted', async () => {
  const ctx = fakeCtx({
    started: true, running: true, settled: false,
    postbox: [{ id: 'x1' }, { id: 'x2' }],
    inboxes: { L1: [], L2: [{ item: 'inbox_4' }], L3: [], L4: [], L5: [], L6: [] },
    receipts: [
      { id: 'inbox_1', kind: 'note', status: 'applied' },
      { id: 'inbox_2', kind: 'correction', status: 'routed' },
      { id: 'inbox_3', kind: 'note', status: 'applied_rippling' },
      { id: 'inbox_4', kind: 'note', status: 'queued' },
    ],
  });
  const out = await tool.handler(ctx, { action: 'status' });
  assert.deepEqual(ctx.calls.map(c => c[0]), ['status']);
  assert.equal(out.started, true);
  assert.equal(out.running, true);
  assert.equal(out.settled, false);
  assert.equal(out.notes_waiting, 3);
  assert.equal(out.notes_applied, 1);
  assert.equal(out.notes_failed, 0);
  assert.equal(out.tell, 'Your notes are being worked into the story.');
  assert.doesNotMatch(out.tell, /L[1-6]\b|inbox_|project_|ripple|investigator|level|receipt/i);
  assert.doesNotMatch(out.tell, /\d/, 'the person-visible tell carries no digit');
});

test('status when settled with no notes waiting says so; a failed note is named without detail', async () => {
  const ok = await tool.handler(fakeCtx({ started: true, running: false }), { action: 'status' });
  assert.equal(ok.settled, true);
  assert.equal(ok.tell, 'The story is up to date.');
  const failed = await tool.handler(fakeCtx({
    started: true, running: false,
    receipts: [{ id: 'inbox_1', kind: 'note', status: 'failed' }, { id: 'inbox_2', kind: 'note', status: 'applied' }],
  }), { action: 'status' });
  assert.equal(failed.notes_failed, 1);
  assert.equal(failed.notes_applied, 1);
  assert.equal(failed.tell, 'The story is up to date. Some of your notes did not land yet.');
  assert.doesNotMatch(failed.tell, /level|\d/i);
});

test('no graph_note tell carries a digit: status, start, note and receipt, whatever the counts', async () => {
  const busy = fakeCtx({
    started: true, running: true, settled: false,
    receipts: [
      { id: 'inbox_1', kind: 'note', status: 'queued' }, { id: 'inbox_2', kind: 'note', status: 'applied' },
      { id: 'inbox_3', kind: 'note', status: 'failed' },
    ],
  });
  const tells = [
    (await tool.handler(busy, { action: 'status' })).tell,
    (await tool.handler(fakeCtx({ running: false, started: false }), { action: 'start' })).tell,
    (await tool.handler(fakeCtx({ running: true, started: true }), { action: 'note', text: 'Rosa is a cousin' })).tell,
  ];
  for (const t of tells) assert.doesNotMatch(t, /\d/, t);
});

const receiptWith = async body => {
  const ctx = fakeCtx();
  ctx.graphNote.receipt = async () => ({ id: 'inbox_3', kind: 'note', ...body });
  return tool.handler(ctx, { action: 'receipt', id: 'inbox_3' });
};

test('receipt: applied with a write -> Added. and changed true', async () => {
  const out = await receiptWith({ status: 'applied', deliveries: [{ level: 3, status: 'applied', applied: 'L3: 2 added, 0 updated, 1 linked' }], ripples: [] });
  assert.equal(out.tell, 'Added.');
  assert.equal(out.changed, true);
  assert.equal(out.status, 'applied');
  assert.equal(out.note_id, 'inbox_3');
});

test('receipt: applied with a write only in a ripple -> Added. and changed true', async () => {
  const out = await receiptWith({ status: 'applied', deliveries: [{ level: 3, status: 'applied', applied: 'L3: nothing new to write' }], ripples: [{ level: 4, status: 'applied', applied: 'L4: 1 updated' }] });
  assert.equal(out.tell, 'Added.');
  assert.equal(out.changed, true);
});

test('receipt: applied with zero writes -> not Added; the story did not change; changed false', async () => {
  const cases = [
    { deliveries: [], ripples: [] },
    { deliveries: [{ status: 'applied', applied: null }], ripples: [] },
    { deliveries: [{ status: 'applied', applied: 'L3: nothing new to write' }], ripples: [] },
    { deliveries: [{ status: 'applied', applied: 'L3: 0 added, 0 updated, 0 linked' }], ripples: [{ status: 'applied', applied: null }] },
  ];
  for (const c of cases) {
    const out = await receiptWith({ status: 'applied', ...c });
    assert.equal(out.changed, false, JSON.stringify(c));
    assert.equal(out.tell, 'That note did not change the story. Do you want me to try saying it another way?', JSON.stringify(c));
    assert.doesNotMatch(out.tell, /Added/);
  }
});

test('receipt: a bounced or failed delivery is not a write', async () => {
  const out = await receiptWith({ status: 'applied', deliveries: [{ status: 'bounced', applied: 'L3 bounced: wrong level' }], ripples: [] });
  assert.equal(out.changed, false);
  assert.doesNotMatch(out.tell, /Added/);
});

test('receipt: held or unplaced items add "Part of it needs a closer look." to the outcome', async () => {
  const held = await receiptWith({ status: 'applied', deliveries: [{ status: 'applied', applied: 'L2: 1 added, 0 updated, 0 linked' }], ripples: [], held: [{ level: 4, reason: 'inferred', text: 'x' }] });
  assert.equal(held.tell, 'Added. Part of it needs a closer look.');
  const unplaced = await receiptWith({ status: 'applied', deliveries: [], ripples: [], unplaced: [{ from_level: 1, level: 5, text: 'y' }] });
  assert.equal(unplaced.tell, 'That note did not change the story. Part of it needs a closer look. Do you want me to try saying it another way?');
  assert.equal(unplaced.changed, false);
});

test('receipt: a held part is never "Added." when nothing was written', async () => {
  const out = await receiptWith({ status: 'applied', deliveries: [], ripples: [], held: [{ level: 4, reason: 'x', text: 'y' }] });
  assert.doesNotMatch(out.tell, /^Added/);
  assert.match(out.tell, /Part of it needs a closer look\./);
});

test('receipt: a sum of counts across deliveries and ripples decides changed', async () => {
  const { writesIn } = await import('./graph-note.mjs');
  assert.equal(writesIn({ deliveries: [{ status: 'applied', applied: 'L1: 1 added, 2 updated, 0 linked' }], ripples: [{ status: 'applied', applied: 'L2: 0 added, 0 updated, 1 linked' }] }), 4);
  assert.equal(writesIn({ deliveries: [{ status: 'queued', applied: 'L1: 5 added, 0 updated, 0 linked' }] }), 0);
  assert.equal(writesIn({}), 0);
});

test('receipt: queued, routed and applied_rippling -> Still working on that.', async () => {
  for (const status of ['queued', 'routed', 'applied_rippling']) {
    const ctx = fakeCtx();
    ctx.graphNote.receipt = async () => ({ id: 'inbox_3', status });
    const out = await tool.handler(ctx, { action: 'receipt', id: 'inbox_3' });
    assert.equal(out.tell, 'Still working on that.', status);
  }
});

test('receipt: failed -> the retry question', async () => {
  const ctx = fakeCtx();
  ctx.graphNote.receipt = async () => ({ id: 'inbox_3', status: 'failed' });
  const out = await tool.handler(ctx, { action: 'receipt', id: 'inbox_3' });
  assert.equal(out.tell, "That didn't land. Do you want me to send it again?");
});

test('receipt: a bad id or an unknown receipt is refused before any answer', async () => {
  const ctx = fakeCtx();
  await assert.rejects(tool.handler(ctx, { action: 'receipt' }), /invalid_id/);
  await assert.rejects(tool.handler(ctx, { action: 'receipt', id: 'note_3' }), /invalid_id/);
  await assert.rejects(tool.handler(ctx, { action: 'receipt', id: 'inbox_9' }), /not_found/);
  assert.deepEqual(ctx.calls, [['receipt', P, 'inbox_9']]);
});

test('start: starts the loop and says so', async () => {
  const ctx = fakeCtx();
  const out = await tool.handler(ctx, { action: 'start' });
  assert.deepEqual(ctx.calls.map(c => c[0]), ['start']);
  assert.equal(out.started, true);
  assert.equal(out.tell, "Okay, I've started updating the story.");
});

test('bad args: a note needs text, not blank, not over 20000 characters; kind must be known', async () => {
  await assert.rejects(tool.handler(fakeCtx(), { action: 'note' }), /text_required/);
  await assert.rejects(tool.handler(fakeCtx(), { action: 'note', text: '   ' }), /text_required/);
  await assert.rejects(tool.handler(fakeCtx(), { action: 'note', text: 'x'.repeat(20001) }), /text_too_long/);
  await assert.rejects(tool.handler(fakeCtx(), { action: 'note', kind: 'source', text: 'x' }), /invalid_kind/);
  const ctx = fakeCtx();
  await tool.handler(ctx, { action: 'note', text: 'x'.repeat(20000) });
  assert.equal(ctx.calls.at(-1)[0], 'note');
});

test('bad args: an unknown action, and no project open or passed', async () => {
  await assert.rejects(tool.handler(fakeCtx(), { action: 'resume' }), /invalid_action/);
  const ctx = { ...fakeCtx(), project: undefined };
  await assert.rejects(tool.handler(ctx, { action: 'status' }), /project_id_required/);
  assert.deepEqual(ctx.calls, []);
});

test('the schema: action enum note|status|start|receipt, kind note|correction, id inbox_N, text 1..20000', () => {
  assert.equal(tool.name, 'graph_note');
  assert.deepEqual(tool.params.required ?? [], []); // words with no action are a note
  assert.deepEqual(tool.params.properties.action.enum, ['note', 'status', 'start', 'receipt']);
  assert.deepEqual(tool.params.properties.kind.enum, ['note', 'correction']);
  assert.equal(tool.params.properties.id.pattern, '^inbox_\\d+$');
  assert.equal(tool.params.properties.text.minLength, 1);
  assert.equal(tool.params.properties.text.maxLength, 20000);
  assert.equal(tool.params.additionalProperties, false);
});

test('graph_note: words with no action are a note', async () => {
  const { TOOLS } = await import('./graph-note.mjs');
  const tool = TOOLS.find(t => t.name === 'graph_note');
  const sent = [];
  const ctx = { project: 'project_one', graphNote: { status: async () => ({ running: true }), start: async () => ({}), note: async (p, n) => { sent.push(n); return { id: 'inbox_1' }; } } };
  const r = await tool.handler(ctx, { text: 'He is a quiet man in his twenties.', kind: 'note' });
  assert.equal(sent.length, 1);
  assert.equal(r.note_id ?? r.id ?? 'inbox_1', 'inbox_1');
});

// Story Atom's graph-note tools (sa-graphnote schema v1): the agent's chosen path is the one taken; code never picks it.
function saCtx(tools, answers = {}) {
  const ctx = fakeCtx({ running: true, started: true });
  ctx.saTools = async () => tools;
  ctx.sa = async (name, args) => { ctx.calls.push(['sa', name, args]); return { structuredContent: answers[name] ?? {} }; };
  return ctx;
}
const BOTH = ['story_atom_graph_note_write', 'story_atom_graph_note_inbox', 'story_atom_run'];

test('path direct: the note goes to story_atom_graph_note_write as given, with the Studio as origin; "Added." only when it changed', async () => {
  const ctx = saCtx(BOTH, { story_atom_graph_note_write: { path: 'direct', written: 1, rejected: 0, changed: true } });
  const out = await tool.handler(ctx, { action: 'note', text: 'Lin wedges the smallest pot', path: 'direct' });
  assert.deepEqual(ctx.calls.at(-1), ['sa', 'story_atom_graph_note_write', { project_id: P, note: { text: 'Lin wedges the smallest pot', kind: 'note' }, origin: { surface: 'studio_chat' } }]);
  assert.equal(out.changed, true);
  assert.equal(out.tell, 'Added.');
  assert.ok(!ctx.calls.some(c => c[0] === 'note'), 'the local loop is not used');
});

test('path inbox: the note goes to story_atom_graph_note_inbox; its receipt reads story_atom_run and says a change only when true', async () => {
  const ctx = saCtx(BOTH, { story_atom_graph_note_inbox: { path: 'inbox', run: 'run_9', status: 'queued' }, story_atom_run: { run: 'run_9', status: 'done', done: true, result: { changed: false } } });
  const out = await tool.handler(ctx, { action: 'note', kind: 'correction', text: 'Mei is sixteen, not seventeen, and she wears an indigo jacket', path: 'inbox' });
  assert.deepEqual(ctx.calls.at(-1), ['sa', 'story_atom_graph_note_inbox', { project_id: P, item: { text: 'Mei is sixteen, not seventeen, and she wears an indigo jacket', kind: 'correction' }, origin: { surface: 'studio_chat' } }]);
  assert.equal(out.run, 'run_9');
  const r = await tool.handler(ctx, { action: 'receipt', run: 'run_9' });
  assert.deepEqual(ctx.calls.at(-1), ['sa', 'story_atom_run', { run: 'run_9' }]);
  assert.equal(r.changed, false);
  assert.match(r.tell, /did not change the story/);
});

test('a Story Atom without the graph-note tools yet: the note goes to the Studio\'s loop as before, whatever path was chosen', async () => {
  const ctx = saCtx(['story_atom_run']);
  const out = await tool.handler(ctx, { action: 'note', text: 'Rosa is Julie\'s cousin', path: 'direct' });
  assert.equal(out.note_id, 'inbox_3');
  assert.ok(ctx.calls.some(c => c[0] === 'note'));
  assert.ok(!ctx.calls.some(c => c[0] === 'sa'));
});
