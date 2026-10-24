import test from 'node:test';
import assert from 'node:assert/strict';
import { TOOLS, POLL, firstSentence, placeName } from './add-source.mjs';
import { createMemoryStore } from '../store.mjs';
import { readFile } from 'node:fs/promises';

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

const GRAPH = { time_points: [{ id: 'time_point_0120', order: 1 }, { id: TP, order: 2 }, { id: 'time_point_0122', order: 3 }, { id: 'time_point_0123', order: 4 }] };
/** A fake ctx. `views` is the queue of addSource.view answers (the last one repeats). `window` and `graph` are the story_atom answers; an Error makes that read fail. */
function fakeCtx({ views = [], submitReply = { id: 'as_1', status: 'running' }, window = { time_points: [{ time_point: TP, text: 'Julie sits at the bar and waits for the call that never comes.', location: 'The Bar', time_of_day: 'NIGHT' }] }, graph = GRAPH, extra } = {}) {
  const calls = [];
  const queue = [...views];
  const store = createMemoryStore();
  const ctx = {
    person: { id: 'u1', email: 'x@example.invalid' }, project: P, store, calls,
    async sa(name, args) {
      calls.push(['sa', name, args]);
      if (name === 'story_atom_window') return window instanceof Error ? Promise.reject(window) : ok(window);
      if (name === 'story_atom_graph') return graph instanceof Error ? Promise.reject(graph) : ok(graph);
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
    assert.equal(out.where_in_story, 'The Bar (night), where Julie sits at the bar and waits for the call that never comes, about 50% into the story');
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

test('status reports done with the count only in the structured field, never in the tell', async () => {
  const ctx = fakeCtx({ views: [{ status: 'done', result: { new_time_points: [1, 2, 3, 4, 5] } }] });
  const out = await tool.handler(ctx, { action: 'status' });
  assert.equal(out.status, 'done');
  assert.equal(out.new_time_points, 5);
  assert.equal(out.tell, 'The new scene is in, with its people and places.');
  assert.doesNotMatch(out.tell, /time point|\d/);
});

test('status with one new time point and a running add', async () => {
  const done = await tool.handler(fakeCtx({ views: [{ status: 'done', result: { new_time_points: [TP] } }] }), { action: 'status' });
  assert.equal(done.new_time_points, 1);
  assert.equal(done.tell, 'The new scene is in, with its people and places.');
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

test('suggest describes a place id in words, strips screenplay cues, and gives the position in the story', async () => {
  const restore = fastPoll();
  try {
    const window = { time_points: [{
      time_point: TP, order: 14, location: 'location_julies_house', time_of_day: 'EVENING', cast: ['character_julie'],
      text: 'INT. JULIES HOUSE - EVENING\n\nJULIE (30s) sets the table for two. The chairs are still wrapped in plastic. JULIE Sweetheart, people in old houses keep their dead.',
    }] };
    const graph = { time_points: Array.from({ length: 8 }, (_, i) => ({ id: i === 1 ? TP : `time_point_${i}`, order: i + 1 })) };
    const ctx = fakeCtx({ views: [suggestedView], window, graph });
    const out = await tool.handler(ctx, { action: 'suggest', text: 'More pages.' });
    assert.equal(out.where_in_story, 'Julies House (evening), where Julie sets the table for two, about 25% into the story');
    assert.equal(out.tell, `This scene fits after ${out.where_in_story}. Shall I put it there?`);
    assert.doesNotMatch(out.where_in_story, /[A-Z]{3,}|INT\.|EXT\.|location_|time_point_/);
  } finally { restore(); }
});

test('suggest drops the percentage when the graph cannot be read, and keeps the rest', async () => {
  const restore = fastPoll();
  try {
    const ctx = fakeCtx({ views: [suggestedView], graph: new Error('graph down') });
    const out = await tool.handler(ctx, { action: 'suggest', text: 'More pages.' });
    assert.equal(out.where_in_story, 'The Bar (night), where Julie sits at the bar and waits for the call that never comes');
  } finally { restore(); }
});

test('the place is the scene when the row has no location, and the clause is left out when no sentence is readable', async () => {
  const restore = fastPoll();
  try {
    const window = { time_points: [{ time_point: TP, order: 2, location: null, time_of_day: null, text: 'EXT. ROOF - DAY' }] };
    const ctx = fakeCtx({ views: [suggestedView], window });
    const out = await tool.handler(ctx, { action: 'suggest', text: 'More pages.' });
    assert.equal(out.where_in_story, 'The scene, about 50% into the story');
  } finally { restore(); }
});

test('placeName turns a location node id into words and keeps a plain place name', () => {
  assert.equal(placeName('location_julies_house'), 'Julies House');
  assert.equal(placeName('location_harbor_office'), 'Harbor Office');
  assert.equal(placeName('The Bar'), 'The Bar');
  assert.equal(placeName(null), '');
});

test('firstSentence takes the first full sentence without cues or headers and caps it at 14 words', () => {
  assert.equal(firstSentence('INT. HARBOR OFFICE - NIGHT\n\nRosa counts the crates. Evan enters.'), 'Rosa counts the crates.');
  assert.equal(firstSentence('He tripped me out. JULIE Sweetheart, people in old houses keep their dead.'), 'He tripped me out.');
  assert.equal(firstSentence('One two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen.'), 'One two three four five six seven eight nine ten eleven twelve thirteen fourteen…');
  assert.equal(firstSentence('EXT. ROOF - DAY'), '');
  assert.equal(firstSentence(''), '');
});

test('no tell the person reads says "time point"', async () => {
  const src = await readFile(new URL('./add-source.mjs', import.meta.url), 'utf8');
  const tells = src.split('\n').filter(line => /\btell\b/.test(line));
  assert.ok(tells.length >= 8, 'found the tells');
  for (const line of tells) assert.doesNotMatch(line, /time points?/i, line.trim());
});
