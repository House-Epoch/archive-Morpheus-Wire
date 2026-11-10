// SA-2: TIME POINT and STATE forms, time_of_day enum, CAST billing counted by code (review fix 6).
import test from 'node:test';
import assert from 'node:assert/strict';
import { submitForm } from '../../service/sa/forms.mjs';
import { loadGraph, validateProject } from '../../service/sa/validator.mjs';
import { openFlags, raiseFlag } from '../../service/sa/flags.mjs';
import { TIME_OF_DAY, buildTimePointForm, submitTimePointForm, resolveTimeOfDay, castBilling, castFor } from '../../service/sa/time_points.mjs';
import { buildStateForm, submitStateForm, resolveAt } from '../../service/sa/states.mjs';
import { propagateStale } from '../../service/sa/stale.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

async function castAndPlaces(n = 4) {
  const fx = await projectWithTimePoints(n);
  const tps = Array.from({ length: n }, (_, i) => `time_point_${String(i + 1).padStart(4, '0')}`);
  await submitForm(fx.store, { project_id: fx.project_id, kind: 'characters', entries: [
    { name: 'Evan Mercer', time_points: [tps[0]] }, { name: 'Julie', time_points: tps.slice(0, 2) }, { name: 'Bob', time_points: [tps[3]] }] });
  await submitForm(fx.store, { project_id: fx.project_id, kind: 'locations', entries: [{ name: 'Last Light Bar', time_points: tps }] });
  await submitForm(fx.store, { project_id: fx.project_id, kind: 'props', entries: [{ name: 'Lighter', time_points: [tps[0]] }] });
  return { ...fx, tps };
}

test('TIME POINT FORM: options from the graph; code owns id, order and source_span; time_of_day is an enum', async () => {
  const { store, project_id } = await castAndPlaces();
  const form = buildTimePointForm(await loadGraph(store, project_id));
  assert.deepEqual(form.fields.time_of_day.enum, TIME_OF_DAY);
  assert.deepEqual(form.fields.cast.options, ['character_bob', 'character_evan_mercer', 'character_julie']);
  assert.deepEqual(form.fields.location.options, ['location_last_light_bar']);
  for (const own of ['id', 'order', 'source_span']) assert.equal(form.fields[own], undefined);
  const r = await submitTimePointForm(store, { project_id, entries: [
    { time_point: 'time_point_0001', location: 'location_last_light_bar', cast: ['character_evan_mercer'], props: ['prop_lighter'], action: 'Evan lights a cigarette.', dialogue: ['"Closing time."'], time_of_day: 'night' },
    { time_point: 'time_point_0002', time_of_day: 'midnight' },
    { time_point: 'time_point_0003', order: 9 },
    { time_point: 'time_point_0004', cast: ['character_nobody'] },
    { time_point: 'time_point_0099', action: 'x' },
  ] });
  assert.deepEqual(r.written.map(w => w.time_point), ['time_point_0001', 'time_point_0002', 'time_point_0003', 'time_point_0004', null]);
  assert.deepEqual(r.rejected, []);
  assert.deepEqual(r.written.map(w => w.notes_added), [[], ['time_of_day: midnight'], ['order: 9'], ['cast: ["character_nobody"]'], ['time_point: time_point_0099', 'action: x']]);
  const row = await store.get('sa_time_points', { project_id, id: 'time_point_0001' });
  assert.deepEqual([row.location, row.cast, row.time_of_day, row.order], ['location_last_light_bar', ['character_evan_mercer'], 'night', 1]);
  assert.equal((await store.get('sa_time_points', { project_id, id: 'time_point_0003' })).order, 3);   // code-owned order is not overwritten
  const notes = n => store.get('sa_nodes', { project_id, id: n });
  assert.equal((await notes(r.written[1].notes_node)).fields.notes, 'time_of_day: midnight');
  assert.deepEqual((await notes(r.written[1].notes_node)).time_points, ['time_point_0002']);
  assert.equal((await notes(r.written[4].notes_node)).fields.notes, ['time_point: time_point_0099', 'action: x'].join('\n'));
});

test('TIME POINT FORM: a field left out is a counted notice, never a stored flag; an explicit empty means none', async () => {
  const { store, project_id } = await castAndPlaces();
  const r = await submitTimePointForm(store, { project_id, entries: [
    { time_point: 'time_point_0001', location: 'location_last_light_bar', cast: [], props: [], action: '', dialogue: [] },
    { time_point: 'time_point_0002', location: 'location_last_light_bar' },
  ] });
  assert.equal(r.written.length, 2);
  // WP4: the not-yet-captured notice for time_point_0002 is counted (raiseFlag returns counted), so no flag row is stored
  assert.deepEqual(r.flags, []);
  const flags = (await openFlags(store, project_id)).filter(f => f.kind === 'empty_optional_field' && f.node?.startsWith('time_point_'));
  assert.deepEqual(flags, []);
  assert.deepEqual(await store.list('sa_flags', { project_id, kind: 'empty_optional_field' }), []);
  const counted = await raiseFlag(store, { project_id, kind: 'empty_optional_field', node: 'time_point_0002', message: 'time_point_0002: not yet captured: cast, props, action, dialogue' });
  assert.deepEqual([counted.id, counted.status], [null, 'counted']);
});

test('time of day holds until the next stated change', () => {
  const r = resolveTimeOfDay([{ id: 't3', order: 3, time_of_day: null }, { id: 't1', order: 1, time_of_day: null }, { id: 't2', order: 2, time_of_day: 'dusk' }, { id: 't4', order: 4, time_of_day: 'night' }]);
  assert.deepEqual(r.map(x => [x.time_point, x.time_of_day, x.stated]), [['t1', null, false], ['t2', 'dusk', true], ['t3', 'dusk', false], ['t4', 'night', true]]);
});

test('CAST billing is counted by code from time points; the agent cannot fill it', async () => {
  const { store, project_id } = await castAndPlaces();
  await submitTimePointForm(store, { project_id, entries: [{ time_point: 'time_point_0003', cast: ['character_bob'] }, { time_point: 'time_point_0004', cast: ['character_bob'] }] });
  const billing = await castBilling(store, project_id);
  // Bob: 0003+0004 (2, first at 3) · Julie: 0001+0002 (2, first at 1) · Evan: 1
  assert.deepEqual(billing.map(b => [b.node, b.time_points, b.billing]), [['character_julie', 2, 1], ['character_bob', 2, 2], ['character_evan_mercer', 1, 3]]);
  assert.deepEqual((await castFor(store, project_id, ['time_point_0001'])).map(b => b.node), ['character_julie', 'character_evan_mercer']);
  assert.deepEqual((await castFor(store, project_id, ['time_point_0001', 'time_point_0004'], 2)).map(b => b.node), ['character_julie', 'character_bob']);
  const r = await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Zed', billing: 1, time_points: ['time_point_0001'] }] });
  assert.deepEqual(r.rejected, []);
  assert.deepEqual(r.written[0].notes_added, ['billing: 1']);   // text only; billing stays counted by code
  assert.equal((await castBilling(store, project_id)).find(b => b.node === 'character_zed').billing, 4);
});

test('STATE FORM: code builds state ids, differences only, born from one base; base change makes it stale', async () => {
  const { store, project_id } = await castAndPlaces();
  const form = buildStateForm(await loadGraph(store, project_id));
  assert.ok(form.fields.of_node.options.includes('character_julie'));
  assert.equal(form.fields.id, undefined);
  const r = await submitStateForm(store, { project_id, entries: [
    { of_node: 'character_julie', differences: 'soaked hair, torn sleeve', time_points: ['time_point_0002'], confidence: 0.8 },
    { of_node: 'character_julie', differences: 'bandaged hand', time_points: ['time_point_0003'], confidence: 0.6 },
    { of_node: 'state_character_julie_1', differences: 'state from state', time_points: ['time_point_0003'] },
    { of_node: 'character_julie', time_points: ['time_point_0002'] },
    { id: 'state_x', of_node: 'character_julie', differences: 'x', time_points: ['time_point_0002'] },
  ] });
  assert.deepEqual(r.written.map(w => w.node), ['state_character_julie_1', 'state_character_julie_2', 'information_state_character_julie_1', 'state_character_julie_3', 'state_character_julie_4']);
  assert.deepEqual(r.rejected, []);
  assert.equal((await store.get('sa_nodes', { project_id, id: 'information_state_character_julie_1' })).fields.notes,
    ['form: state', 'of_node: state_character_julie_1', 'differences: state from state', 'time_points: ["time_point_0003"]'].join('\n'));
  assert.equal((await store.get('sa_nodes', { project_id, id: 'state_character_julie_3' })).fields.differences, 'not stated');
  assert.equal((await store.get('sa_nodes', { project_id, id: 'state_character_julie_4' })).fields.notes, 'id: state_x');
  const s = await store.get('sa_nodes', { project_id, id: 'state_character_julie_1' });
  assert.deepEqual([s.kind, s.level, s.fields.of_node, s.fields.differences], ['state', 4, 'character_julie', 'soaked hair, torn sleeve']);
  assert.deepEqual(await resolveAt(store, project_id, 'character_julie', 'time_point_0002'), { node: 'character_julie', state: 'state_character_julie_1' });
  assert.deepEqual(await resolveAt(store, project_id, 'character_julie', 'time_point_0001'), { node: 'character_julie', state: null });
  assert.deepEqual(await propagateStale(store, project_id, 'character_julie'), ['state_character_julie_1', 'state_character_julie_2', 'state_character_julie_3', 'state_character_julie_4']);
  // a stale expected_version re-reads and lands on the current version
  const up = await submitStateForm(store, { project_id, entries: [{ node: 'state_character_julie_1', expected_version: 1, differences: 'dry again' }] });
  assert.equal(up.written[0].version, 2);
  const late = await submitStateForm(store, { project_id, entries: [{ node: 'state_character_julie_1', expected_version: 1, differences: 'late' }] });
  assert.deepEqual(late.rejected, []);
  assert.equal(late.written[0].version, 3);
  assert.equal((await store.get('sa_nodes', { project_id, id: 'state_character_julie_1' })).fields.differences, 'late');
  // the project validator accepts states (born from one existing base)
  assert.deepEqual((await validateProject(store, project_id)).problems.filter(p => p.node.startsWith('state_')), []);
});
