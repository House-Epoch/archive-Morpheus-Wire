import { test } from 'node:test';
import assert from 'node:assert/strict';
import { activeBuildOf, graphFinished, graphUnfinished } from './build-facts.mjs';

// The overview shape Story Atom returned live for an unfinished project (story_atom_projects open, dev 3236, 2026-10-24).
const LIVE_UNFINISHED = {
  project_id: 'project_chat_lead_test_5_never_dies', name: 'Chat Lead test 5 never dies', time_points: 830, nodes: 3054,
  levels: { l6: 1905, l3: 11, l5: 25, l4: 1087, l1: 16, l2: 10 }, open_flags: 208, workspaces: [], current_workspace_id: null,
  living_stage_complete: false, job: 'cleanup_time_point_0002',
};

test('graphUnfinished: the live unfinished overview is unfinished', () => {
  assert.equal(graphUnfinished(LIVE_UNFINISHED), true);
});

test('graphUnfinished: a finished graph (living_stage_complete true) is not unfinished', () => {
  assert.equal(graphUnfinished({ ...LIVE_UNFINISHED, living_stage_complete: true, job: null }), false);
});

test('graphUnfinished: a missing living_stage_complete key is unknown, so not unfinished', () => {
  const { living_stage_complete, ...rest } = LIVE_UNFINISHED;
  assert.equal(graphUnfinished(rest), false);
});

test('graphFinished: only an explicit living_stage_complete true with time points is finished', () => {
  assert.equal(graphFinished({ ...LIVE_UNFINISHED, living_stage_complete: true, job: null }), true);
  assert.equal(graphFinished(LIVE_UNFINISHED), false);
  const { living_stage_complete, ...rest } = LIVE_UNFINISHED;
  assert.equal(graphFinished(rest), false, 'a missing key is unknown');
  assert.equal(graphFinished({ ...LIVE_UNFINISHED, time_points: 0, living_stage_complete: true }), false);
  assert.equal(graphFinished(undefined), false);
});

test('graphUnfinished: no time points is not unfinished, and a missing overview is not either', () => {
  assert.equal(graphUnfinished({ ...LIVE_UNFINISHED, time_points: 0 }), false);
  assert.equal(graphUnfinished({ living_stage_complete: false }), false);
  assert.equal(graphUnfinished(undefined), false);
});

test('activeBuildOf: a held run with its launch is live; one restored without it (after a restart) is not', () => {
  const held = { id: 'pg_a', user: 'u1', project: 'project_a', status: 'awaiting_approval', requested: '2026-10-25T00:00:00Z', launch: () => undefined };
  assert.equal(activeBuildOf(new Map([[held.id, held]]), 'u1')?.run_id, 'pg_a');
  const restored = { ...held, launch: undefined };
  assert.equal(activeBuildOf(new Map([[restored.id, restored]]), 'u1'), null);
  const running = { ...restored, id: 'pg_b', status: 'running' };
  assert.equal(activeBuildOf(new Map([[restored.id, restored], [running.id, running]]), 'u1')?.run_id, 'pg_b');
});

test('buildStopped: the newest run stopped, or a source with no time points; a live or finished run is not stopped', async () => {
  const { buildStopped } = await import('./build-facts.mjs');
  for (const status of ['failed', 'stopped', 'blocked', 'needs_repair', 'interrupted', 'graph_missing']) assert.equal(buildStopped([{ status }], { timePoints: 0 }), true, status);
  for (const status of ['running', 'awaiting_approval', 'done', 'expired', 'declined', 'stage1_done']) assert.equal(buildStopped([{ status }], { timePoints: 3 }), false, status);
  assert.equal(buildStopped([{ status: 'done' }, { status: 'failed' }], { timePoints: 3 }), false, 'only the newest run counts');
  assert.equal(buildStopped([], { timePoints: 0, hasSource: true, tried: true }), true, 'a build tried and the story never got in');
  assert.equal(buildStopped([], { timePoints: 0, hasSource: true, tried: false }), false, 'a story just attached: no build has stopped');
  assert.equal(buildStopped([], { timePoints: 0, hasSource: true }), false, 'no word of a try is not a stopped build');
  assert.equal(buildStopped([], { timePoints: 0, hasSource: false }), false, 'an empty project waits for a story');
  assert.equal(buildStopped([], { timePoints: undefined, hasSource: true }), false, 'an unknown count is not stopped');
});
