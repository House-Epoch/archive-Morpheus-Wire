import test from 'node:test';
import assert from 'node:assert/strict';
import { TIME_POINT, timePoint } from '../src/core/ids.js';
import { schemas } from '../src/core/tools/schemas.js';
import { composeTools } from '../src/core/tools/compose.js';

// Story Atom issues time_point_NNNN, and Add Source inserts sub-points as time_point_NNNN_KK (gap 8, mediamap-mw).
const VALID = ['time_point_0001', 'time_point_0023', 'time_point_0001_01', 'time_point_0001_12', 'time_point_0023_100', 'time_point_12345_07'];
const INVALID = [
  'time_point_001', // base number needs 4+ digits
  'time_point_0001_1', // sub-point needs 2+ digits
  'time_point_0001_', // dangling underscore
  'time_point_0001_01_01', // one sub level only
  'time_point_0001_0a', // hex or letters
  'time_point_0001 ', // trailing space
  ' time_point_0001', // leading space
  'TIME_POINT_0001', // lowercase snake_case only
  'time_point_0001\n', // newline does not slip past the anchors
  'time-point_0001', // wrong separator
  'time_point_',
  '',
];
const MEDIA = 'media_' + 'a'.repeat(32);
const base = { project_id: 'project_julie', idempotency_key: 'link-tpid-0001', media_id: MEDIA, role: 'frame', workspace_id: 'workspace_trailer' };

test('the time point pattern accepts time_point_NNNN and time_point_NNNN_KK', () => {
  for (const id of VALID) assert.ok(TIME_POINT.test(id), id);
});

test('the time point pattern rejects malformed numbers, sub-points and separators', () => {
  for (const id of INVALID) assert.equal(TIME_POINT.test(id), false, JSON.stringify(id));
});

test('the timePoint zod type takes sub-points and refuses the rest', () => {
  for (const id of VALID) assert.equal(timePoint.safeParse(id).success, true, id);
  for (const id of INVALID.filter(s => s)) assert.equal(timePoint.safeParse(id).success, false, JSON.stringify(id));
  assert.equal(timePoint.safeParse('time_point_0001_01').data, 'time_point_0001_01');
});

test('link_node_media accepts a sub-point as the link time_point', () => {
  const r = schemas.link_node_media.safeParse({ ...base, node: 'time_point_0001_02', time_point: 'time_point_0001_02' });
  assert.equal(r.success, true, r.error?.message);
  assert.equal(r.data.time_point, 'time_point_0001_02');
});

test('link_node_media accepts sub-points in targets (snap-back to several time points)', () => {
  const targets = [{ node: 'time_point_0001', time_point: 'time_point_0001' }, { node: 'time_point_0001_01', time_point: 'time_point_0001_01' }, { node: 'time_point_0002_10' }];
  const r = schemas.link_node_media.safeParse({ ...base, targets });
  assert.equal(r.success, true, r.error?.message);
  assert.deepEqual(r.data.targets.map(t => t.time_point), ['time_point_0001', 'time_point_0001_01', undefined]);
});

test('link_node_media still refuses a malformed sub-point in targets and at the top level', () => {
  assert.equal(schemas.link_node_media.safeParse({ ...base, targets: [{ node: 'time_point_0001_1', time_point: 'time_point_0001_1' }] }).success, false);
  assert.equal(schemas.link_node_media.safeParse({ ...base, node: 'time_point_0001', time_point: 'time_point_0001_001_1' }).success, false);
});

test('link_node_media keeps the one-target rule with sub-points', () => {
  assert.equal(schemas.link_node_media.safeParse({ ...base, node: 'time_point_0001_01', targets: [{ node: 'time_point_0002' }] }).success, false);
});

test('plan_boards accepts sub-points in its time_points input', () => {
  const plan = composeTools.find(t => t.name === 'plan_boards');
  assert.ok(plan, 'plan_boards is registered');
  const r = plan.input.safeParse({ project_id: 'project_julie', workspace_id: 'workspace_trailer', time_points: [
    { time_point: 'time_point_0001', location: 'location_diner' }, { time_point: 'time_point_0001_01', location: 'location_diner' }] });
  assert.equal(r.success, true, r.error?.message);
  assert.equal(plan.input.safeParse({ project_id: 'project_julie', workspace_id: 'workspace_trailer', time_points: [{ time_point: 'time_point_0001_1' }] }).success, false);
});
