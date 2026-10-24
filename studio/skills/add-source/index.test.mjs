import test from 'node:test';
import assert from 'node:assert/strict';
import { ADD_SOURCE, addSource } from './index.mjs';

const OLD = [
  { id: 'T_0001', text: 'Rosa opens the door at dawn.', order: 1 },
  { id: 'T_0002', text: 'Evan waits in the bar.', order: 2 },
  { id: 'T_0003', text: 'Rosa leaves the bar at night.', order: 3 },
];
const NEW_TEXT = 'INT. HARBOR OFFICE - NIGHT\n\nRosa counts the crates. Evan enters.';

/** A fake Story Atom: a graph read, add_source that appends time points after the last id (T_0004...), and call log. */
function fakeStoryAtom({ addedIds = ['T_0004', 'T_0005'], failAdd = false } = {}) {
  const tps = OLD.map(t => ({ ...t }));
  const calls = [];
  const client = {
    calls,
    tps,
    call: async (name, args) => {
      calls.push([name, args]);
      if (name === 'story_atom_graph') return { structuredContent: { time_points: tps.map(t => ({ ...t })), nodes: [], parents: {}, semantic: [] } };
      if (name === 'story_atom_add_source') {
        if (failAdd) return { isError: true };
        addedIds.forEach((id, i) => tps.push({ id, text: NEW_TEXT.split('\n\n')[i] ?? '', order: tps.length + 1 }));
        return { structuredContent: { project_id: args.project_id, run: 'run_1' } };
      }
      throw new Error('unexpected call ' + name);
    },
  };
  return client;
}

/** A fake Graph Note mesh: records the inbox items it is given. */
function fakeLoop() {
  const items = [];
  return { items, inbox: async item => { items.push(item); return 'inbox_1'; } };
}

/** A fake pre-graph runner: records what it was told and returns a finished run. */
function fakeRun(log) {
  return async args => { log.push(args); return { done: true, stage1: null, tally: 0 }; };
}

const noSleep = { tries: 3, pollMs: 0 };

test('descriptor is a valid schema object', () => {
  assert.equal(ADD_SOURCE.name, 'add-source');
  assert.equal(ADD_SOURCE.input_schema.type, 'object');
  assert.deepEqual(ADD_SOURCE.input_schema.required, ['project_id', 'text']);
  assert.equal(ADD_SOURCE.input_schema.additionalProperties, false);
});

test('only the new text goes to Story Atom and to the pipeline', async () => {
  const sa = fakeStoryAtom();
  const runs = [];
  const loop = fakeLoop();
  await addSource({ client: sa, project: 'project_julie', text: NEW_TEXT, loop, poll: noSleep, run: fakeRun(runs) });
  const adds = sa.calls.filter(([n]) => n === 'story_atom_add_source');
  assert.equal(adds.length, 1);
  assert.deepEqual(adds[0][1], { project_id: 'project_julie', text: NEW_TEXT });
  assert.equal(runs.length, 1);
  assert.deepEqual([...runs[0].scope], ['T_0004', 'T_0005']);
  assert.equal(runs[0].stage2Mode, 'binding');
  assert.equal(runs[0].project, 'project_julie');
});

test('new time point ids continue the sequence after the last existing one', async () => {
  const sa = fakeStoryAtom();
  const out = await addSource({ client: sa, project: 'project_julie', text: NEW_TEXT, poll: noSleep, run: fakeRun([]) });
  assert.deepEqual(out.new_time_points, ['T_0004', 'T_0005']);
  const last = Math.max(...OLD.map(t => Number(t.id.slice(2))));
  assert.ok(out.new_time_points.every(id => Number(id.slice(2)) > last));
});

test('existing time points are unchanged', async () => {
  const sa = fakeStoryAtom();
  const before = JSON.stringify(OLD);
  await addSource({ client: sa, project: 'project_julie', text: NEW_TEXT, poll: noSleep, run: fakeRun([]) });
  const after = sa.tps.filter(t => OLD.some(o => o.id === t.id));
  assert.equal(JSON.stringify(after.map(({ id, text, order }) => ({ id, text, order }))), before);
});

test('the result goes to the mesh inbox as a source pointing at the new time points', async () => {
  const sa = fakeStoryAtom();
  const loop = fakeLoop();
  const out = await addSource({ client: sa, project: 'project_julie', text: NEW_TEXT, name: 'Scene 9', loop, poll: noSleep, run: fakeRun([]) });
  assert.deepEqual(loop.items, [{ kind: 'source', text: NEW_TEXT, name: 'Scene 9', time_points: ['T_0004', 'T_0005'] }]);
  assert.equal(out.inbox, 'inbox_1');
});

test('without a loop nothing is posted and the inbox is null', async () => {
  const out = await addSource({ client: fakeStoryAtom(), project: 'project_julie', text: NEW_TEXT, poll: noSleep, run: fakeRun([]) });
  assert.equal(out.inbox, null);
  assert.equal(out.done, true);
  assert.equal(out.status, 'done');
});

test('a source that yields no new time points throws and posts nothing', async () => {
  const sa = fakeStoryAtom({ addedIds: [] });
  const loop = fakeLoop();
  await assert.rejects(addSource({ client: sa, project: 'project_julie', text: NEW_TEXT, loop, poll: noSleep, run: fakeRun([]) }), { code: 'add_source_no_time_points' });
  assert.deepEqual(loop.items, []);
});

test('a refused add_source throws and runs nothing', async () => {
  const runs = [];
  await assert.rejects(addSource({ client: fakeStoryAtom({ failAdd: true }), project: 'project_julie', text: NEW_TEXT, poll: noSleep, run: fakeRun(runs) }), { code: 'add_source_failed' });
  assert.equal(runs.length, 0);
});

test('bad input is invalid_request and touches nothing', async () => {
  const sa = fakeStoryAtom();
  for (const bad of [{ project: '', text: NEW_TEXT }, { project: 'p', text: '  ' }, { project: 'p', text: 5 }])
    await assert.rejects(addSource({ client: sa, ...bad, poll: noSleep, run: fakeRun([]) }), { code: 'invalid_request' });
  await assert.rejects(addSource({ client: null, project: 'p', text: NEW_TEXT }), { code: 'invalid_request' });
  assert.deepEqual(sa.calls, []);
});
