import test from 'node:test';
import assert from 'node:assert/strict';
import { ADD_SOURCE, suggestPlacement, submitPlacement, formOf, READ_TOOLS, AGENT_PROMPT, PLACEMENT_RESPONSE_FORMAT, timelineLine } from './index.mjs';

// correction.wadd.6 (V2): suggestPlacement is ONE model call with no tools, the input is the timeline index plus the new text, and it
// writes nothing. submitPlacement needs the person's confirmation and inserts after exactly the confirmed time point.
const NEW_TEXT = 'INT. HARBOR OFFICE - NIGHT\n\nRosa counts the crates. Evan enters.';
const noSleep = { tries: 3, pollMs: 0 };

/** A fake Story Atom: graph, windows (rows carry place, time of day, cast), and add_source that appends or inserts after the anchor. */
function fakeStoryAtom(points = [
  { id: 'time_point_0001', text: 'Rosa opens the door at dawn.', order: 1, location: 'location_bar', time_of_day: 'morning', cast: ['character_rosa'] },
  { id: 'time_point_0002', text: 'Evan waits in the bar.', order: 2, location: 'location_bar', time_of_day: 'night', cast: ['character_evan'] },
  { id: 'time_point_0003', text: 'Rosa leaves the bar at night.', order: 3, location: 'location_bar', time_of_day: 'night', cast: ['character_rosa'] },
]) {
  const tps = points.map(t => ({ ...t }));
  const calls = [];
  return {
    calls, tps,
    call: async (name, args) => {
      calls.push([name, args]);
      if (name === 'story_atom_graph') return { structuredContent: { time_points: tps.map(({ id, order, text }) => ({ id, order, text })), nodes: [], parents: {}, semantic: [] } };
      if (name === 'story_atom_window') {
        const from = tps.findIndex(t => t.id === args.from), to = tps.findIndex(t => t.id === args.to);
        if (to - from + 1 > 96) return { isError: true };
        return { structuredContent: { time_points: tps.slice(from, to + 1).map(t => ({ time_point: t.id, order: t.order, text: t.text, location: t.location ?? null, time_of_day: t.time_of_day ?? null, cast: t.cast ?? [] })) } };
      }
      if (name === 'story_atom_add_source') {
        const parts = NEW_TEXT.split('\n\n');
        if (args.after_time_point) {
          const anchor = tps.find(t => t.id === args.after_time_point);
          if (!anchor) return { isError: true };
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

const V2_FORM = {
  after_time_point: 'time_point_0002', reason: 'Rosa is still at the bar; the harbor scene follows Evan waiting.',
  evidence: [{ time_point: 'time_point_0002', quote: 'Evan waits in the bar.' }],
  who: [{ mention: 'Evan', node_id: 'character_evan', why: 'the same man in the bar' }, { mention: 'Rosa', node_id: 'character_rosa', why: 'the same woman' }],
  per_new_time_point: [{ place: 'harbor office', time_of_day: 'night' }, { place: 'harbor office', time_of_day: 'night' }],
  relations: [{ to_node_id: 'character_rosa', kind: 'continues', why: 'Rosa leaves the bar at night.' }],
};

/** A scripted model call: records what it was given and returns one reply. */
function scriptedModel(reply, log = []) {
  return async args => { log.push(args); return { text: reply, calls: [], input: 100, output: 20, cached: 0, reasoning: 5 }; };
}

test('descriptor: the suggest and submit entries', () => {
  assert.deepEqual(ADD_SOURCE.input_schema.suggest.required, ['project_id', 'text']);
  assert.deepEqual(ADD_SOURCE.input_schema.submit.required, ['project_id', 'text']);
});

test('READ_TOOLS (kept for the bench) offers only the four read tools, no write tool', () => {
  assert.deepEqual(READ_TOOLS.map(t => t.function.name), ['story_atom_find', 'story_atom_node', 'story_atom_window', 'story_atom_source']);
});

test('timelineLine is the bench V2 index: id | place | time | cast | the first 15 words', () => {
  const line = timelineLine({ id: 'time_point_0002', location: 'location_bar', time_of_day: 'night', cast: ['character_evan'], text: 'Evan waits in the bar and orders a drink while the jukebox plays on and on and on again' });
  assert.equal(line, 'time_point_0002 | place location_bar | time night | cast character_evan | Evan waits in the bar and orders a drink while the jukebox plays on and');
  assert.equal(timelineLine({ id: 'x', text: 'a' }), 'x | place - | time - | cast - | a');
});

test('suggestPlacement: ONE model call, no tools, with the placement form as structured output; the input is the index and the new text', async () => {
  const sa = fakeStoryAtom();
  const log = [];
  const out = await suggestPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, config: { provider: 'openai', repairModel: 'gpt-6-luna' }, callModel: scriptedModel(JSON.stringify(V2_FORM), log) });
  assert.equal(log.length, 1, 'one model call');
  assert.equal(log[0].tools, undefined, 'no tools');
  assert.deepEqual(log[0].responseFormat, PLACEMENT_RESPONSE_FORMAT);
  assert.equal(log[0].effort, 'high');
  assert.equal(log[0].model, 'gpt-6-luna');
  assert.equal(log[0].messages[0].content, AGENT_PROMPT, 'the placement prompt, verbatim');
  const user = log[0].messages[1].content;
  assert.match(user, /^TIMELINE \(number \| place \| time of day \| cast \| summary; the new text is not in it\)\n/);
  assert.match(user, /time_point_0002 \| place location_bar \| time night \| cast character_evan \| Evan waits in the bar\./);
  assert.match(user, /NEW TEXT \(the added part only\):\nINT\. HARBOR OFFICE/);
  assert.deepEqual(out.form, V2_FORM, 'the form is kept exactly as the model wrote it');
  assert.equal(out.stats.model_calls, 1);
  assert.equal(out.stats.index_lines, 3);
});

test('suggestPlacement writes nothing: only the graph and window reads', async () => {
  const sa = fakeStoryAtom();
  await suggestPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, config: { provider: 'openai', repairModel: 'gpt-6-luna' }, callModel: scriptedModel(JSON.stringify(V2_FORM)) });
  assert.ok(sa.calls.every(([n]) => n === 'story_atom_graph' || n === 'story_atom_window'));
  assert.equal(sa.tps.length, 3, 'no time point added');
});

test('the index is read in windows of at most 90 time points (Story Atom refuses more than 96)', async () => {
  const many = Array.from({ length: 200 }, (_, i) => ({ id: 'time_point_' + String(i + 1).padStart(4, '0'), order: i + 1, text: 'x', location: null, time_of_day: null, cast: [] }));
  const sa = fakeStoryAtom(many);
  const out = await suggestPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, config: { provider: 'openai', repairModel: 'gpt-6-luna' }, callModel: scriptedModel(JSON.stringify(V2_FORM)) });
  const windows = sa.calls.filter(([n]) => n === 'story_atom_window');
  assert.equal(windows.length, 3);
  assert.equal(out.stats.index_windows, 3);
  assert.equal(out.stats.index_lines, 200);
});

test('suggestPlacement needs the openai provider, a project and a text', async () => {
  await assert.rejects(suggestPlacement({ client: fakeStoryAtom(), project: 'p', text: NEW_TEXT, config: { provider: 'replicate' }, callModel: scriptedModel('{}') }), { code: 'provider_unavailable' });
  await assert.rejects(suggestPlacement({ client: fakeStoryAtom(), project: 'p', text: '  ', config: { provider: 'openai' }, callModel: scriptedModel('{}') }), { code: 'invalid_request' });
});

test('formOf reads the one JSON object, and an unreadable reply is form_unreadable (its content is not checked)', () => {
  assert.deepEqual(formOf('{"a":1}'), { a: 1 });
  assert.deepEqual(formOf('Here it is:\n```json\n{"a":[1,2]}\n```'), { a: [1, 2] });
  assert.throws(() => formOf('no object here'), { code: 'form_unreadable' });
});

test('submitPlacement without a confirmation returns the suggestion and writes nothing', async () => {
  const sa = fakeStoryAtom();
  const out = await submitPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, form: V2_FORM, poll: noSleep, run: async () => ({ done: true }) });
  assert.equal(out.status, 'needs placement confirmation');
  assert.equal(out.placement_written, false);
  assert.deepEqual(out.suggested, V2_FORM);
  assert.equal(sa.calls.some(([n]) => n === 'story_atom_add_source'), false, 'nothing added');
});

test('submitPlacement: the confirmed time point is used exactly, even when it is not the suggestion', async () => {
  const sa = fakeStoryAtom();
  const log = [];
  const out = await submitPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, form: V2_FORM, confirmed_after: 'time_point_0001', poll: noSleep, run: async args => { log.push(args); return { done: true, status: 'done' }; } });
  const add = sa.calls.find(([n]) => n === 'story_atom_add_source');
  assert.equal(add[1].after_time_point, 'time_point_0001');
  assert.deepEqual(out.new_time_points, ['time_point_0001_01', 'time_point_0001_02']);
  assert.equal(out.placement.confirmed_after, 'time_point_0001');
  assert.equal(out.placement.suggested, 'time_point_0002');
  assert.equal(out.placement.differs_from_suggestion, true);
  assert.equal(log.length, 1, 'the pre-graph ran once on the new part');
  assert.deepEqual(log[0].scope, new Set(['time_point_0001_01', 'time_point_0001_02']));
});

test('submitPlacement: confirming the suggestion itself is not a difference', async () => {
  const out = await submitPlacement({ client: fakeStoryAtom(), project: 'project_julie', text: NEW_TEXT, form: V2_FORM, confirmed_after: 'time_point_0002', poll: noSleep, run: async () => ({ done: true }) });
  assert.equal(out.placement.differs_from_suggestion, false);
});

test('submitPlacement: the form is kept in the result and given to the pre-graph as context', async () => {
  const log = [];
  const out = await submitPlacement({ client: fakeStoryAtom(), project: 'project_julie', text: NEW_TEXT, form: V2_FORM, confirmed_after: 'time_point_0002', poll: noSleep, run: async args => { log.push(args); return { done: true }; } });
  assert.deepEqual(out.placement.form, V2_FORM);
  assert.match(log[0].context, /Placement: after time_point_0002/);
  assert.match(log[0].context, /Who: Evan -> character_evan/);
});

test('submitPlacement: an opening placement (null) has no insert in Story Atom and is refused before anything is written', async () => {
  const sa = fakeStoryAtom();
  await assert.rejects(submitPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, form: V2_FORM, confirmed_after: null, poll: noSleep, run: async () => ({}) }), { code: 'opening_placement_unsupported' });
  assert.equal(sa.calls.some(([n]) => n === 'story_atom_add_source'), false);
});

test('submitPlacement: a confirmed time point that does not exist is refused before anything is written', async () => {
  const sa = fakeStoryAtom();
  await assert.rejects(submitPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, confirmed_after: 'time_point_0999', poll: noSleep, run: async () => ({}) }), { code: 'unknown_time_point' });
  assert.equal(sa.calls.some(([n]) => n === 'story_atom_add_source'), false);
});
