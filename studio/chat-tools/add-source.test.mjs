import test from 'node:test';
import assert from 'node:assert/strict';
import { TOOLS, POLL } from './add-source.mjs';
import { createMemoryStore } from '../store.mjs';

const P = 'project_julie_opening';
const TP = 'time_point_0121';
const ok = data => ({ structuredContent: data, content: [{ type: 'text', text: JSON.stringify(data) }] });
const tool = TOOLS[0];
const IDS = /time_point_|node_|project_|wave_|media_/;

const FORM = {
  after_time_point: TP,
  reason: 'The harbor scene follows the bar scene.',
  who: [{ mention: 'Rosa', node_id: 'character_rosa', why: 'counts the crates' }, { mention: 'Evan', node_id: 'new', why: 'enters' }],
  per_new_time_point: [{ place: 'Harbor Office', time_of_day: 'night' }, { place: 'Harbor Office', time_of_day: 'night' }],
  relations: [],
  evidence: [],
};

/** A fake ctx. `views` is the queue of addSource.view answers (the last one repeats). */
function fakeCtx({ views = [], submitReply = { id: 'as_1', status: 'running' }, window = { time_points: [{ time_point: TP, text: 'Julie sits at the bar and waits for the call that never comes.', location: 'The Bar', time_of_day: 'NIGHT' }] }, extra } = {}) {
  const calls = [];
  const queue = [...views];
  const store = createMemoryStore();
  const ctx = {
    person: { id: 'u1', email: 'x@example.invalid' }, project: P, store, calls,
    async sa(name, args) {
      calls.push(['sa', name, args]);
      if (name === 'story_atom_window') return window instanceof Error ? Promise.reject(window) : ok(window);
      return ok({ stub: name });
    },
    addSource: {
      async suggest(project, args) { calls.push(['suggest', project, args]); return { id: 'as_1', project, status: 'running' }; },
      async view(project) { calls.push(['view', project]); return queue.length > 1 ? queue.shift() : queue[0]; },
      async submit(project, args) { calls.push(['submit', project, args]); return submitReply; },
      async cancel(project) { calls.push(['cancel', project]); return { id: 'as_1', cancelling: true }; },
    },
    ...extra,
  };
  return ctx;
}

const suggestedView = { status: 'suggested', result: { project: P, form: FORM, stats: {} } };

function fastPoll() {
  const saved = { ...POLL };
  POLL.intervalMs = 1;
  POLL.timeoutMs = 60;
  return () => Object.assign(POLL, saved);
}

test('add_source is one tool with the four actions and a description carrying the triggers and the confirm rule', () => {
  assert.equal(TOOLS.length, 1);
  assert.equal(tool.name, 'add_source');
  assert.deepEqual(tool.params.properties.action.enum, ['suggest', 'confirm', 'status', 'cancel']);
  assert.deepEqual(tool.params.required, ['action']);
  assert.match(tool.description, /I wrote a new scene/);
  assert.match(tool.description, /writes NOTHING/);
  assert.match(tool.description, /ONLY after the person explicitly agreed/);
});

test('suggest polls until the placement is ready, writes nothing, and tells the placement in plain words', async () => {
  const restore = fastPoll();
  try {
    const ctx = fakeCtx({ views: [{ status: 'running' }, { status: 'running' }, suggestedView] });
    const out = await tool.handler(ctx, { action: 'suggest', text: 'INT. HARBOR OFFICE - NIGHT\n\nRosa counts the crates.', name: 'Harbor scene' });
    assert.equal(out.status, 'suggested');
    assert.equal(out.suggested_after, TP);
    assert.equal(out.reason, FORM.reason);
    assert.deepEqual(out.who, [{ name: 'Rosa', is_new: false, why: 'counts the crates' }, { name: 'Evan', is_new: true, why: 'enters' }]);
    assert.deepEqual(out.places, ['Harbor Office']);
    assert.equal(out.where_in_story, 'the scene at The Bar at night, which opens "Julie sits at the bar and waits for..."');
    assert.equal(out.tell, `This scene fits after ${out.where_in_story}. Shall I put it there?`);
    assert.equal(IDS.test(out.tell), false, 'tell carries no ids');
    const kinds = ctx.calls.map(c => c[0]);
    assert.equal(kinds.includes('submit'), false, 'suggest never submits');
    assert.equal(kinds.filter(k => k === 'view').length, 3, 'polls view until suggested');
    assert.deepEqual(ctx.calls.find(c => c[0] === 'suggest'), ['suggest', P, { text: 'INT. HARBOR OFFICE - NIGHT\n\nRosa counts the crates.', name: 'Harbor scene' }]);
    assert.deepEqual(ctx.calls.find(c => c[0] === 'sa'), ['sa', 'story_atom_window', { project_id: P, from: TP, to: TP }]);
  } finally { restore(); }
});

test('suggest says a start-of-story placement plainly', async () => {
  const restore = fastPoll();
  try {
    const ctx = fakeCtx({ views: [{ status: 'suggested', result: { form: { ...FORM, after_time_point: null } } }] });
    const out = await tool.handler(ctx, { action: 'suggest', text: 'A prologue.' });
    assert.equal(out.suggested_after, null);
    assert.equal(out.tell, 'This scene fits at the very start of the story. Shall I put it there?');
  } finally { restore(); }
});

test('suggest still tells a placement when the time point cannot be read', async () => {
  const restore = fastPoll();
  try {
    const ctx = fakeCtx({ views: [suggestedView], window: new Error('window down') });
    const out = await tool.handler(ctx, { action: 'suggest', text: 'More pages.' });
    assert.equal(out.where_in_story, null);
    assert.equal(out.tell, 'This scene has a place in the story. Shall I put it there?');
  } finally { restore(); }
});

test('suggest reports running when the placement is not ready within the timeout', async () => {
  const restore = fastPoll();
  try {
    const ctx = fakeCtx({ views: [{ status: 'running' }] });
    const out = await tool.handler(ctx, { action: 'suggest', text: 'More pages.' });
    assert.equal(out.status, 'running');
    assert.equal(ctx.calls.some(c => c[0] === 'submit'), false);
  } finally { restore(); }
});

test('suggest reports a failed suggestion and writes nothing', async () => {
  const restore = fastPoll();
  try {
    const ctx = fakeCtx({ views: [{ status: 'failed', result: { error: 'form_unreadable' } }] });
    const out = await tool.handler(ctx, { action: 'suggest', text: 'More pages.' });
    assert.equal(out.status, 'failed');
    assert.equal(out.error, 'form_unreadable');
    assert.match(out.tell, /Nothing was written/);
  } finally { restore(); }
});

test('suggest with attached: true sends the attached script, and needs one', async () => {
  const restore = fastPoll();
  try {
    const ctx = fakeCtx({ views: [suggestedView] });
    await ctx.store.putSource('u1', P, { name: 'extra.txt', text: 'The attached extra scene.' });
    await tool.handler(ctx, { action: 'suggest', attached: true });
    assert.deepEqual(ctx.calls.find(c => c[0] === 'suggest'), ['suggest', P, { text: 'The attached extra scene.', name: 'extra.txt' }]);
    const bare = fakeCtx({ views: [suggestedView] });
    await assert.rejects(tool.handler(bare, { action: 'suggest', attached: true }), /no_attached_script/);
    await assert.rejects(tool.handler(fakeCtx(), { action: 'suggest' }), /text_or_attached_required/);
  } finally { restore(); }
});

test('confirm submits only the time point the person agreed to and says it is going in', async () => {
  const ctx = fakeCtx({ submitReply: { id: 'as_1', project: P, status: 'running' } });
  const out = await tool.handler(ctx, { action: 'confirm', after: TP });
  assert.deepEqual(ctx.calls, [['submit', P, { after: TP }]]);
  assert.equal(out.status, 'running');
  assert.equal(out.tell, 'Putting the new scene in now.');
});

test('confirm without after is refused and calls nothing', async () => {
  for (const args of [{ action: 'confirm' }, { action: 'confirm', after: null }, { action: 'confirm', after: '' }]) {
    const ctx = fakeCtx();
    await assert.rejects(tool.handler(ctx, args), /after_required/);
    assert.equal(ctx.calls.length, 0);
  }
});

test('status reports done with the count of new time points', async () => {
  const ctx = fakeCtx({ views: [{ status: 'done', result: { new_time_points: [1, 2, 3] } }] });
  const out = await tool.handler(ctx, { action: 'status' });
  assert.equal(out.status, 'done');
  assert.equal(out.new_time_points, 3);
  assert.equal(out.tell, 'The new scene is in, with its people and places. It adds 3 new time points.');
});

test('status with one new time point and a running add', async () => {
  const done = await tool.handler(fakeCtx({ views: [{ status: 'done', result: { new_time_points: [TP] } }] }), { action: 'status' });
  assert.equal(done.tell, 'The new scene is in, with its people and places. It adds 1 new time point.');
  const running = await tool.handler(fakeCtx({ views: [{ status: 'running' }] }), { action: 'status' });
  assert.equal(running.tell, 'Still adding the new scene.');
});

test('status reports a failed add without claiming success', async () => {
  const out = await tool.handler(fakeCtx({ views: [{ status: 'failed', result: { error: 'add_source_failed' } }] }), { action: 'status' });
  assert.equal(out.status, 'failed');
  assert.equal(out.tell, 'The new scene could not be added.');
});

test('cancel stops the running add', async () => {
  const ctx = fakeCtx();
  const out = await tool.handler(ctx, { action: 'cancel' });
  assert.deepEqual(ctx.calls, [['cancel', P]]);
  assert.equal(out.status, 'cancelled');
  assert.equal(out.tell, 'Stopping the new scene now.');
});

test('the project defaults to the open project and an explicit project_id wins', async () => {
  const ctx = fakeCtx({ views: [{ status: 'running' }] });
  await tool.handler(ctx, { action: 'status', project_id: 'project_other' });
  assert.deepEqual(ctx.calls[0], ['view', 'project_other']);
});

test('an unknown action is refused', async () => {
  await assert.rejects(tool.handler(fakeCtx(), { action: 'build' }), /unknown_action/);
});

/** A route refusal as the ctx rethrows it: the code is the message, the HTTP status rides along. */
const refusal = code => Object.assign(new Error(code), { status: 409 });

test('confirm while story notes are still being applied answers busy with retry, and submits nothing more', async () => {
  const ctx = fakeCtx();
  ctx.addSource.submit = async (project, args) => { ctx.calls.push(['submit', project, args]); throw refusal('graph_note_running'); };
  const out = await tool.handler(ctx, { action: 'confirm', after: TP });
  assert.equal(out.status, 'busy');
  assert.equal(out.retry, true);
  assert.equal(out.error, 'graph_note_running');
  assert.equal(out.tell, "I'm still updating the story from your last note. I'll put the scene in as soon as that's done.");
  assert.deepEqual(ctx.calls, [['submit', P, { after: TP }]], 'one submit, no retry inside the tool');
});

test('confirm while another build runs answers busy with the pregraph wording', async () => {
  const ctx = fakeCtx();
  ctx.addSource.submit = async () => { throw refusal('pregraph_already_running'); };
  const out = await tool.handler(ctx, { action: 'confirm', after: TP });
  assert.equal(out.status, 'busy');
  assert.equal(out.retry, true);
  assert.equal(out.tell, "Something else is still being built. I'll try again in a moment.");
});

test('suggest while another build runs answers busy and never polls', async () => {
  const ctx = fakeCtx({ views: [suggestedView] });
  ctx.addSource.suggest = async () => { throw refusal('pregraph_already_running'); };
  const out = await tool.handler(ctx, { action: 'suggest', text: 'More pages.' });
  assert.equal(out.status, 'busy');
  assert.equal(out.retry, true);
  assert.equal(ctx.calls.some(c => c[0] === 'view'), false);
});

test('other route refusals propagate unchanged', async () => {
  const ctx = fakeCtx();
  ctx.addSource.submit = async () => { throw refusal('unknown_time_point'); };
  await assert.rejects(tool.handler(ctx, { action: 'confirm', after: TP }), /unknown_time_point/);
  const other = fakeCtx();
  other.addSource.suggest = async () => { throw refusal('pregraph_not_allowed'); };
  await assert.rejects(tool.handler(other, { action: 'suggest', text: 'More pages.' }), /pregraph_not_allowed/);
});

test('confirm again with the same after, once the busy work is done, goes in', async () => {
  const ctx = fakeCtx({ submitReply: { id: 'as_1', status: 'running' } });
  let first = true;
  ctx.addSource.submit = async (project, args) => { ctx.calls.push(['submit', project, args]); if (first) { first = false; throw refusal('graph_note_running'); } return { id: 'as_1', status: 'running' }; };
  assert.equal((await tool.handler(ctx, { action: 'confirm', after: TP })).status, 'busy');
  const again = await tool.handler(ctx, { action: 'confirm', after: TP });
  assert.equal(again.status, 'running');
  assert.equal(again.tell, 'Putting the new scene in now.');
  assert.deepEqual(ctx.calls.filter(c => c[0] === 'submit').map(c => c[2]), [{ after: TP }, { after: TP }]);
});
