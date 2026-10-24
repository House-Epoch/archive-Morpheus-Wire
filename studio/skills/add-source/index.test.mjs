import test from 'node:test';
import assert from 'node:assert/strict';
import { ADD_SOURCE, addSource, locationCarry } from './index.mjs';

const OLD = [
  { id: 'T_0001', text: 'Rosa opens the door at dawn.', order: 1 },
  { id: 'T_0002', text: 'Evan waits in the bar.', order: 2 },
  { id: 'T_0003', text: 'Rosa leaves the bar at night.', order: 3 },
];
const NEW_TEXT = 'INT. HARBOR OFFICE - NIGHT\n\nRosa counts the crates. Evan enters.';

/** A fake Story Atom: graph read, window read (with location), add_source that appends time points after the last id, change writes. */
function fakeStoryAtom({ addedIds = ['T_0004', 'T_0005'], failAdd = false } = {}) {
  const tps = OLD.map(t => ({ ...t, location: null }));
  const calls = [];
  const client = {
    calls,
    tps,
    call: async (name, args) => {
      calls.push([name, args]);
      if (name === 'story_atom_graph') return { structuredContent: { time_points: tps.map(({ id, order, text }) => ({ id, order, text })), nodes: [], parents: {}, semantic: [] } };
      if (name === 'story_atom_window') return { structuredContent: { time_points: tps.map(windowRow) } };
      if (name === 'story_atom_change') return { structuredContent: { written: args.forms.time_point.length } };
      if (name === 'story_atom_add_source') {
        if (failAdd) return { isError: true };
        addedIds.forEach((id, i) => tps.push({ id, text: NEW_TEXT.split('\n\n')[i] ?? '', order: tps.length + 1, location: i === 0 ? 'location_marina' : null }));
        return { structuredContent: { project_id: args.project_id, run: 'run_1' } };
      }
      throw new Error('unexpected call ' + name);
    },
  };
  return client;
}

/** A window row as Story Atom gives it: the id is `time_point`, with order and location. */
const windowRow = t => ({ time_point: t.id, order: t.order, text: t.text, location: t.location ?? null });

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

test('descriptor names both entry calls and their required fields', () => {
  assert.equal(ADD_SOURCE.name, 'add-source');
  assert.deepEqual(ADD_SOURCE.input_schema.suggest.required, ['project_id', 'text']);
  assert.deepEqual(ADD_SOURCE.input_schema.submit.required, ['project_id', 'text', 'confirmed_after']);
  assert.equal(ADD_SOURCE.input_schema.submit.additionalProperties, false);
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

test('locationCarry: an in-scope time point with no location takes the nearest earlier stated one, never overwrites', () => {
  const tps = [
    { id: 'T_0001', order: 1, location: 'location_bar' },
    { id: 'T_0002', order: 2, location: null },
    { id: 'T_0003', order: 3, location: 'location_marina' },
    { id: 'T_0004', order: 4, location: null },
    { id: 'T_0005', order: 5, location: 'location_wall' },
    { id: 'T_0006', order: 6, location: null },
  ];
  const scope = new Set(['T_0003', 'T_0004', 'T_0005', 'T_0006']);
  assert.deepEqual(locationCarry(tps, scope), [
    { time_point: 'T_0004', location: 'location_marina' },
    { time_point: 'T_0006', location: 'location_wall' },
  ]);
});

test('locationCarry: nothing outside the scope is written, and no earlier location means nothing carried', () => {
  const tps = [{ id: 'T_0001', order: 1, location: null }, { id: 'T_0002', order: 2, location: 'location_bar' }, { id: 'T_0003', order: 3, location: null }];
  assert.deepEqual(locationCarry(tps, new Set(['T_0001', 'T_0003'])), [{ time_point: 'T_0003', location: 'location_bar' }]);
  assert.deepEqual(locationCarry([{ id: 'T_0001', order: 1, location: null }], new Set(['T_0001'])), []);
});

test('addSource writes the carried locations of the new time points to Story Atom and reports them', async () => {
  const sa = fakeStoryAtom();
  const out = await addSource({ client: sa, project: 'project_julie', text: NEW_TEXT, poll: noSleep, run: fakeRun([]) });
  const writes = sa.calls.filter(([n]) => n === 'story_atom_change');
  assert.equal(writes.length, 1);
  assert.deepEqual(writes[0][1].forms.time_point, [{ time_point: 'T_0005', location: 'location_marina' }]);
  assert.deepEqual(out.location_carried, [{ time_point: 'T_0005', location: 'location_marina' }]);
});

test('the location read is in parts of at most 90 time points (Story Atom refuses a window of more than 96)', async () => {
  const sa = fakeStoryAtom({ addedIds: ['T_0201', 'T_0202'] });
  const big = Array.from({ length: 200 }, (_, i) => ({ id: 'T_' + String(i + 1).padStart(4, '0'), order: i + 1, text: 'x', location: i === 0 ? 'location_bar' : null }));
  sa.tps.splice(0, sa.tps.length, ...big);
  const call = sa.call;
  sa.call = async (name, args) => {
    if (name === 'story_atom_window') {
      const from = sa.tps.findIndex(t => t.id === args.from), to = sa.tps.findIndex(t => t.id === args.to);
      if (to - from + 1 > 96) return { isError: true };
      return { structuredContent: { time_points: sa.tps.slice(from, to + 1).map(windowRow) } };
    }
    return call(name, args);
  };
  const out = await addSource({ client: sa, project: 'project_julie', text: NEW_TEXT, poll: noSleep, run: fakeRun([]) });
  assert.deepEqual(out.new_time_points, ['T_0201', 'T_0202']);
  assert.equal(out.location_carry_error, undefined);
  assert.ok(out.location_carried.length > 0);
  assert.deepEqual(out.location_carried, [{ time_point: 'T_0202', location: 'location_marina' }]);
});
