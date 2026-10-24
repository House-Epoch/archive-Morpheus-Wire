import test from 'node:test';
import assert from 'node:assert/strict';
import { addSource, contextOf } from './index.mjs';

// correction.wadd.5/6: addSource inserts after the confirmed time point (or appends), gives the form to the pre-graph as context,
// and writes nothing else: no location carry (directive 69).
const OLD = [
  { id: 'time_point_0001', text: 'Rosa opens the door at dawn.', order: 1 },
  { id: 'time_point_0002', text: 'Evan waits in the bar.', order: 2 },
  { id: 'time_point_0003', text: 'Rosa leaves the bar at night.', order: 3 },
];
const NEW_TEXT = 'INT. HARBOR OFFICE - NIGHT\n\nRosa counts the crates. Evan enters.';
const noSleep = { tries: 3, pollMs: 0 };

/** A fake Story Atom: a graph read, and add_source that appends, or inserts after `after_time_point` (ids `<anchor>_NN`, orders between). */
function fakeStoryAtom({ failAdd = false } = {}) {
  const tps = OLD.map(t => ({ ...t }));
  const calls = [];
  return {
    calls, tps,
    call: async (name, args) => {
      calls.push([name, args]);
      if (name === 'story_atom_graph') return { structuredContent: { time_points: tps.map(({ id, order, text }) => ({ id, order, text })), nodes: [], parents: {}, semantic: [] } };
      if (name === 'story_atom_add_source') {
        if (failAdd) return { isError: true };
        const parts = NEW_TEXT.split('\n\n');
        if (args.after_time_point) {
          const anchor = tps.find(t => t.id === args.after_time_point);
          const next = tps.filter(t => t.order > anchor.order).sort((a, b) => a.order - b.order)[0];
          const hi = next ? next.order : anchor.order + 1;
          parts.forEach((text, i) => tps.push({ id: `${anchor.id}_0${i + 1}`, text, order: anchor.order + (hi - anchor.order) * (i + 1) / (parts.length + 1) }));
        } else {
          parts.forEach((text, i) => tps.push({ id: `time_point_000${tps.length + 1}`, text, order: tps.length + 1 }));
        }
        return { structuredContent: { project_id: args.project_id, run: 'run_1' } };
      }
      throw new Error('unexpected call ' + name);
    },
  };
}

const fakeLoop = () => {
  const items = [];
  return { items, inbox: async item => { items.push(item); return `inbox_${items.length}`; } };
};
const fakeRun = log => async args => { log.push(args); return { done: true, stage1: null, tally: 0 }; };

test('appending (no after_time_point): the text is added at the end and the call carries no insert field', async () => {
  const sa = fakeStoryAtom();
  const log = [];
  const out = await addSource({ client: sa, project: 'project_julie', text: NEW_TEXT, poll: noSleep, run: fakeRun(log) });
  const add = sa.calls.find(([n]) => n === 'story_atom_add_source');
  assert.deepEqual(add[1], { project_id: 'project_julie', text: NEW_TEXT });
  assert.deepEqual(out.new_time_points, ['time_point_0004', 'time_point_0005']);
  assert.equal(log.length, 1, 'the pre-graph ran once');
});

test('the confirmed time point is passed to Story Atom exactly, and the new time points sit between it and its next one', async () => {
  const sa = fakeStoryAtom();
  const out = await addSource({ client: sa, project: 'project_julie', text: NEW_TEXT, after_time_point: 'time_point_0002', poll: noSleep, run: fakeRun([]) });
  const add = sa.calls.find(([n]) => n === 'story_atom_add_source');
  assert.equal(add[1].after_time_point, 'time_point_0002');
  assert.deepEqual(out.new_time_points, ['time_point_0002_01', 'time_point_0002_02']);
  const orders = Object.fromEntries(sa.tps.map(t => [t.id, t.order]));
  assert.ok(orders.time_point_0002 < orders.time_point_0002_01 && orders.time_point_0002_02 < orders.time_point_0003, 'between 0002 and 0003');
});

test('existing time points are unchanged after an insert', async () => {
  const sa = fakeStoryAtom();
  await addSource({ client: sa, project: 'project_julie', text: NEW_TEXT, after_time_point: 'time_point_0002', poll: noSleep, run: fakeRun([]) });
  const before = JSON.stringify(OLD);
  const after = JSON.stringify(sa.tps.filter(t => OLD.some(o => o.id === t.id)).map(({ id, text, order }) => ({ id, text, order })));
  assert.equal(after, before);
});

test('nothing but the reads, the add and the pre-graph: no location carry and no story_atom_change', async () => {
  const sa = fakeStoryAtom();
  await addSource({ client: sa, project: 'project_julie', text: NEW_TEXT, after_time_point: 'time_point_0002', poll: noSleep, run: fakeRun([]) });
  assert.equal(sa.calls.some(([n]) => n === 'story_atom_change' || n === 'story_atom_window'), false);
});

test('the form goes to the pre-graph as its context; without a form no context is forwarded (prompts byte-identical)', async () => {
  const log = [];
  const form = { after_time_point: 'time_point_0002', reason: 'Evan is at the bar.', evidence: [], who: [], per_new_time_point: [], relations: [] };
  const out = await addSource({ client: fakeStoryAtom(), project: 'project_julie', text: NEW_TEXT, after_time_point: 'time_point_0002', context: contextOf(form), form, poll: noSleep, run: fakeRun(log) });
  assert.match(log[0].context, /Placement: after time_point_0002/);
  assert.equal(out.context_sent, true);
  const bare = [];
  await addSource({ client: fakeStoryAtom(), project: 'project_julie', text: NEW_TEXT, poll: noSleep, run: fakeRun(bare) });
  assert.equal(bare[0].context, undefined, 'no context is forwarded, so the prompts stay byte-identical');
});

test('the source goes to the inbox with the new time points, and each relation of the form goes as a note', async () => {
  const loop = fakeLoop();
  const form = { relations: [{ kind: 'continues', to_node_id: 'character_rosa', why: 'Rosa leaves the bar at night.' }] };
  const out = await addSource({ client: fakeStoryAtom(), project: 'project_julie', text: NEW_TEXT, after_time_point: 'time_point_0002', form, loop, poll: noSleep, run: fakeRun([]) });
  assert.equal(loop.items[0].kind, 'source');
  assert.deepEqual(loop.items[0].time_points, ['time_point_0002_01', 'time_point_0002_02']);
  assert.equal(loop.items[1].kind, 'note');
  assert.match(loop.items[1].text, /continues character_rosa\. Rosa leaves the bar at night\./);
  assert.equal(out.relation_notes.length, 1);
});

test('without a loop nothing is posted and the inbox is null', async () => {
  const out = await addSource({ client: fakeStoryAtom(), project: 'project_julie', text: NEW_TEXT, poll: noSleep, run: fakeRun([]) });
  assert.equal(out.inbox, null);
});

test('a source that yields no new time points throws and posts nothing', async () => {
  const sa = fakeStoryAtom();
  sa.call = async (name, args) => (name === 'story_atom_add_source' ? { structuredContent: {} } : (await fakeStoryAtom().call(name, args)));
  const loop = fakeLoop();
  await assert.rejects(addSource({ client: sa, project: 'project_julie', text: NEW_TEXT, loop, poll: noSleep, run: fakeRun([]) }), { code: 'add_source_no_time_points' });
  assert.equal(loop.items.length, 0);
});

test('a refused add_source throws and runs nothing', async () => {
  const log = [];
  await assert.rejects(addSource({ client: fakeStoryAtom({ failAdd: true }), project: 'project_julie', text: NEW_TEXT, poll: noSleep, run: fakeRun(log) }), { code: 'add_source_failed' });
  assert.equal(log.length, 0);
});

test('bad input is invalid_request and touches nothing', async () => {
  const sa = fakeStoryAtom();
  await assert.rejects(addSource({ client: sa, project: '', text: NEW_TEXT, run: fakeRun([]) }), { code: 'invalid_request' });
  await assert.rejects(addSource({ client: sa, project: 'project_julie', text: '   ', run: fakeRun([]) }), { code: 'invalid_request' });
  assert.equal(sa.calls.length, 0);
});

test('contextOf writes the V2 form as plain lines and is null for an empty form', () => {
  const form = {
    after_time_point: 'time_point_0002', reason: 'Evan is at the bar.',
    evidence: [{ time_point: 'time_point_0002', quote: 'Evan waits in the bar.' }],
    who: [{ mention: 'Evan', node_id: 'character_evan', why: 'the same man' }],
    per_new_time_point: [{ place: 'harbor office', time_of_day: 'night' }],
    relations: [{ to_node_id: 'character_rosa', kind: 'continues', why: 'Rosa leaves the bar.' }],
  };
  const text = contextOf(form);
  assert.match(text, /^Placement: after time_point_0002\. Evan is at the bar\./);
  assert.match(text, /Evidence: time_point_0002 "Evan waits in the bar\."/);
  assert.match(text, /Who: Evan -> character_evan \(the same man\)/);
  assert.match(text, /New time point 1: place harbor office; time of day night/);
  assert.match(text, /Relation: continues character_rosa \(Rosa leaves the bar\.\)/);
  assert.equal(contextOf({}), null);
  assert.equal(contextOf(null), null);
});
