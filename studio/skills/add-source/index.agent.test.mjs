import test from 'node:test';
import assert from 'node:assert/strict';
import { ADD_SOURCE, addSource, suggestPlacement, submitPlacement, formOf, READ_TOOLS, AGENT_PROMPT } from './index.mjs';

// The agent (directive 70b): suggestPlacement fills the form with read tools only; submitPlacement needs the person's confirmation.
// The shared fakes: a Story Atom that appends on add_source and a time point window read; the pre-graph is a recording seam.
const OLD = [
  { id: 'time_point_0001', text: 'Rosa opens the door at dawn.', order: 1 },
  { id: 'time_point_0002', text: 'Evan waits in the bar.', order: 2 },
  { id: 'time_point_0003', text: 'Rosa leaves the bar at night.', order: 3 },
];
const NEW_TEXT = 'INT. HARBOR OFFICE - NIGHT\n\nRosa counts the crates. Evan enters.';
const noSleep = { tries: 3, pollMs: 0 };
const fakeRun = log => async args => { log.push(args); return { done: true, stage1: null, tally: 0 }; };

function fakeStoryAtom() {
  const tps = OLD.map(t => ({ ...t, location: null }));
  const calls = [];
  return {
    calls,
    call: async (name, args) => {
      calls.push([name, args]);
      if (name === 'story_atom_graph') return { structuredContent: { time_points: tps.map(({ id, order, text }) => ({ id, order, text })), nodes: [], parents: {}, semantic: [] } };
      if (name === 'story_atom_window') return { structuredContent: { time_points: tps.map(t => ({ time_point: t.id, order: t.order, text: t.text, location: t.location ?? null })) } };
      if (name === 'story_atom_change') return { structuredContent: { written: 0 } };
      if (name === 'story_atom_add_source') {
        const parts = NEW_TEXT.split('\n\n');
        if (args.after_time_point) {
          const anchor = tps.find(t => t.id === args.after_time_point);
          const next = tps.filter(t => t.order > anchor.order).sort((a, b) => a.order - b.order)[0];
          const hi = next ? next.order : anchor.order + 1;
          parts.forEach((text, i) => tps.push({ id: `${anchor.id}_0${i + 1}`, text, order: anchor.order + (hi - anchor.order) * (i + 1) / (parts.length + 1), location: null }));
        } else {
          parts.forEach((text, i) => tps.push({ id: `time_point_000${tps.length + 1}`, text, order: tps.length + 1, location: null }));
        }
        return { structuredContent: { project_id: args.project_id, run: 'run_1' } };
      }
      throw new Error('unexpected call ' + name);
    },
  };
}

const PROVIDER = { provider: 'openai', repairModel: 'gpt-6-luna' };
const FORM = {
  placement: { after_time_point: 'time_point_0002', before_time_point: 'time_point_0003', at_end: false, reason: 'Rosa is at the bar; the harbor scene follows Evan waiting.', evidence: [{ time_point: 'time_point_0002', quote: 'Evan waits in the bar.' }] },
  blocks: [{ index: 1, place: { node: 'location_harbor_office', name: 'harbor office', from: 'text', evidence: 'INT. HARBOR OFFICE' }, time_of_day: { value: 'night', from: 'text', evidence: 'NIGHT' }, cast: [{ mention: 'Rosa', node: 'character_rosa', new: false, evidence: 'Rosa counts the crates.' }] }],
  who: [{ mention: 'Evan', node: 'character_evan', decision: 'existing', evidence: 'Evan enters.' }],
  relations: [{ relation: 'continues', from: 'character_rosa', to: 'character_rosa', time_points: ['time_point_0003'], evidence: 'Rosa leaves the bar at night.' }],
  open: [],
};

/** A scripted provider call: one reply per round; records every call it was given. */
function scriptedModel(replies, log = []) {
  let i = 0;
  return async args => {
    log.push(args);
    const r = replies[i++];
    if (!r) throw new Error('model called more times than scripted');
    return { text: r.text ?? '', calls: r.calls ?? [], input: 10, output: 5, cached: 0, reasoning: 0 };
  };
}
const toolCall = (id, name, args) => ({ id, type: 'function', function: { name, arguments: JSON.stringify(args) } });

test('descriptor: the suggest and submit entries', () => {
  assert.deepEqual(ADD_SOURCE.input_schema.suggest.required, ['project_id', 'text']);
  assert.deepEqual(ADD_SOURCE.input_schema.submit.required, ['project_id', 'text', 'confirmed_after']);
});

test('READ_TOOLS offers only the four read tools, no write tool', () => {
  assert.deepEqual(READ_TOOLS.map(t => t.function.name), ['story_atom_find', 'story_atom_node', 'story_atom_window', 'story_atom_source']);
});

test('suggestPlacement: the agent reads through the read tools, the form comes back as given, nothing is written', async () => {
  const sa = fakeStoryAtom();
  sa.call = async (name, args) => {
    sa.calls.push([name, args]);
    if (name === 'story_atom_find') return { structuredContent: { matches: [{ id: 'character_evan', name: 'Evan' }] } };
    if (name === 'story_atom_window') return { structuredContent: { time_points: OLD.map(t => ({ time_point: t.id, order: t.order, text: t.text, location: null })) } };
    if (name === 'story_atom_node') return { structuredContent: { id: args.node, name: 'Evan' } };
    throw new Error('unexpected ' + name);
  };
  const log = [];
  const model = scriptedModel([
    { calls: [toolCall('c1', 'story_atom_find', { query: 'Evan' }), toolCall('c2', 'story_atom_window', { from: 'time_point_0001', to: 'time_point_0003' })] },
    { calls: [toolCall('c3', 'story_atom_node', { node: 'character_evan' })] },
    { text: JSON.stringify(FORM) },
  ], log);
  const out = await suggestPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, config: PROVIDER, callModel: model });
  assert.deepEqual(out.form, FORM, 'the form is kept exactly as the agent wrote it');
  assert.deepEqual(out.stats.tool_calls, { story_atom_find: 1, story_atom_window: 1, story_atom_node: 1 });
  assert.equal(out.stats.rounds, 3);
  assert.ok(out.stats.nodes_read >= 1, 'distinct nodes read are counted');
  assert.ok(sa.calls.every(([n]) => n.startsWith('story_atom_') && !/add_source|change/.test(n)), 'read calls only');
  assert.ok(sa.calls.every(([, a]) => a.project_id === 'project_julie'), 'project_id set on every read');
  assert.ok(log.every(a => a.effort === 'high' && a.model === 'gpt-6-luna'), 'strongest model, reasoning effort high');
  assert.equal(log[0].messages[0].content, AGENT_PROMPT, 'the brief sent is the prompt file, verbatim');
});

test('suggestPlacement: a refused read goes back to the agent as its error text and the loop goes on', async () => {
  const sa = fakeStoryAtom();
  sa.call = async () => ({ isError: true, content: [{ type: 'text', text: 'WINDOW_TOO_LARGE' }] });
  const log = [];
  const model = scriptedModel([{ calls: [toolCall('c1', 'story_atom_window', { from: 'time_point_0001', to: 'T_0999' })] }, { text: JSON.stringify(FORM) }], log);
  const out = await suggestPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, config: PROVIDER, callModel: model });
  assert.deepEqual(JSON.parse(log[1].messages.find(m => m.role === 'tool').content), { error: 'WINDOW_TOO_LARGE' });
  assert.deepEqual(out.form, FORM);
});

test('suggestPlacement: a write tool name is answered with the read tool list and never run', async () => {
  const sa = fakeStoryAtom();
  const log = [];
  const model = scriptedModel([{ calls: [toolCall('c1', 'story_atom_add_source', { text: 'x' })] }, { text: JSON.stringify(FORM) }], log);
  await suggestPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, config: PROVIDER, callModel: model });
  assert.equal(sa.calls.length, 0, 'the write tool is not called');
  assert.match(JSON.parse(log[1].messages.find(m => m.role === 'tool').content).error, /unknown tool story_atom_add_source/);
});

test('suggestPlacement needs the openai provider, a project and a text', async () => {
  await assert.rejects(suggestPlacement({ client: fakeStoryAtom(), project: 'p', text: NEW_TEXT, config: { provider: 'replicate' }, callModel: scriptedModel([]) }), { code: 'provider_unavailable' });
  await assert.rejects(suggestPlacement({ client: fakeStoryAtom(), project: 'p', text: '  ', config: PROVIDER, callModel: scriptedModel([]) }), { code: 'invalid_request' });
});

test('formOf reads the one JSON object, and an unreadable reply is form_unreadable (its content is not checked)', () => {
  assert.deepEqual(formOf('{"a":1}'), { a: 1 });
  assert.deepEqual(formOf('Here it is:\n```json\n{"a":[1,2]}\n```'), { a: [1, 2] });
  assert.throws(() => formOf('no object here'), { code: 'form_unreadable' });
});

test('submitPlacement without a confirmation returns the suggestion and writes nothing', async () => {
  const sa = fakeStoryAtom();
  const out = await submitPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, form: FORM, poll: noSleep, run: fakeRun([]) });
  assert.equal(out.status, 'needs placement confirmation');
  assert.equal(out.placement_written, false);
  assert.deepEqual(out.suggested, FORM.placement);
  assert.equal(sa.calls.some(([n]) => n === 'story_atom_add_source'), false, 'nothing added');
});

test('submitPlacement: the confirmed time point is used exactly, even when it is not the suggestion', async () => {
  const sa = fakeStoryAtom();
  const log = [];
  const out = await submitPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, form: FORM, confirmed_after: 'time_point_0001', poll: noSleep, run: fakeRun(log) });
  const add = sa.calls.find(([n]) => n === 'story_atom_add_source');
  assert.equal(add[1].after_time_point, 'time_point_0001');
  assert.deepEqual(out.new_time_points, ['time_point_0001_01', 'time_point_0001_02']);
  assert.equal(out.placement.confirmed_after, 'time_point_0001');
  assert.equal(out.placement.suggested, 'time_point_0002');
  assert.equal(out.placement.differs_from_suggestion, true);
  assert.equal(log.length, 1, 'the pre-graph ran once');
});

test('submitPlacement: confirming the suggestion itself is not a difference', async () => {
  const out = await submitPlacement({ client: fakeStoryAtom(), project: 'project_julie', text: NEW_TEXT, form: FORM, confirmed_after: 'time_point_0002', poll: noSleep, run: fakeRun([]) });
  assert.equal(out.placement.differs_from_suggestion, false);
});

test('submitPlacement: an opening placement (null) has no insert in Story Atom and is refused before anything is written', async () => {
  const sa = fakeStoryAtom();
  await assert.rejects(submitPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, form: FORM, confirmed_after: null, poll: noSleep, run: fakeRun([]) }), { code: 'opening_placement_unsupported' });
  assert.equal(sa.calls.some(([n]) => n === 'story_atom_add_source'), false);
});

test('submitPlacement: a confirmed time point that does not exist is refused before anything is written', async () => {
  const sa = fakeStoryAtom();
  await assert.rejects(submitPlacement({ client: sa, project: 'project_julie', text: NEW_TEXT, confirmed_after: 'time_point_0999', poll: noSleep, run: fakeRun([]) }), { code: 'unknown_time_point' });
  assert.equal(sa.calls.some(([n]) => n === 'story_atom_add_source'), false);
});

test('submitPlacement: the form is kept in the result and given to the pre-graph as context', async () => {
  const log = [];
  const out = await submitPlacement({ client: fakeStoryAtom(), project: 'project_julie', text: NEW_TEXT, form: FORM, confirmed_after: 'time_point_0002', poll: noSleep, run: fakeRun(log) });
  assert.deepEqual(out.placement.form, FORM);
  assert.match(log[0].context, /Placement: after time_point_0002/);
});

test('the agent brief names the four questions and says it never writes', () => {
  for (const q of ['WHEN', 'WHERE', 'RELATES', 'WHO']) assert.match(AGENT_PROMPT, new RegExp(q));
  assert.match(AGENT_PROMPT, /never write/i);
});
