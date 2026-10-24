import test from 'node:test';
import assert from 'node:assert/strict';
import { BUILD_STORYBOARD, REVIEW_STORYBOARD, buildStoryboard, reviewStoryboard } from './index.mjs';

const stub = (reply = { ok: true, data: { wave: 'storyboards', state: 'pending_approval' } }) => {
  const calls = [];
  const run = async (ctx, name, json) => { calls.push([name, JSON.parse(json)]); return reply; };
  return { calls, run };
};
const PROJECT = 'project_julie';
const TPS = ['time_point_0001', 'time_point_0002', 'time_point_0003'];

test('descriptor speaks of frames, never of a board, and allows at most six time points', () => {
  assert.equal(BUILD_STORYBOARD.name, 'build-storyboard');
  assert.match(BUILD_STORYBOARD.description, /frame/);
  assert.doesNotMatch(JSON.stringify(BUILD_STORYBOARD), /director|board_|compose/i);
  assert.deepEqual(BUILD_STORYBOARD.input_schema.required, ['project_id', 'time_points']);
});

test('estimate maps to the wave tool for storyboards, one prefix per time point', async () => {
  const s = stub();
  const out = await buildStoryboard({ ctx: {}, run: s.run, project_id: PROJECT, time_points: TPS });
  assert.deepEqual(s.calls, [['wave', { action: 'estimate', project_id: PROJECT, wave: 'storyboards', include: TPS.map(t => `${t}:`) }]]);
  assert.equal(out.wave, 'storyboards');
});

test('step request asks for approval of the storyboard frames', async () => {
  const s = stub();
  await buildStoryboard({ ctx: {}, run: s.run, project_id: PROJECT, time_points: TPS.slice(0, 1), step: 'request' });
  assert.equal(s.calls[0][1].action, 'request_approval');
  assert.equal(s.calls[0][1].wave, 'storyboards');
});

test('more than six frames, no frames, repeats and bad ids are refused before any call', async () => {
  const seven = Array.from({ length: 7 }, (_, i) => `time_point_000${i + 1}`);
  const bad = [
    { project_id: PROJECT, time_points: seven },
    { project_id: PROJECT, time_points: [] },
    { project_id: PROJECT, time_points: [TPS[0], TPS[0]] },
    { project_id: PROJECT, time_points: ['scene_1'] },
    { project_id: PROJECT, time_points: TPS, board: true },
    { time_points: TPS },
  ];
  for (const input of bad) {
    const s = stub();
    await assert.rejects(buildStoryboard({ ctx: {}, run: s.run, ...input }), e => e.code === 'invalid_request');
    assert.equal(s.calls.length, 0);
  }
});

test('a refused wave call keeps the tool error as the code', async () => {
  const s = stub({ ok: false, data: { error: 'board_internal' } });
  await assert.rejects(buildStoryboard({ ctx: {}, run: s.run, project_id: PROJECT, time_points: TPS }), e => e.code === 'board_internal');
});

const WAVE = 'wave_' + 'd'.repeat(32);

test('review descriptor: frames only, never a board; approval comes before video', () => {
  assert.equal(REVIEW_STORYBOARD.name, 'build-storyboard-review');
  assert.deepEqual(REVIEW_STORYBOARD.input_schema.properties.action.enum, ['results', 'submit', 'approve_storyboard']);
  assert.deepEqual(REVIEW_STORYBOARD.input_schema.required, ['project_id', 'action']);
  assert.match(REVIEW_STORYBOARD.description, /only rejected frames are redone/);
  assert.match(REVIEW_STORYBOARD.description, /after that approval/);
  assert.doesNotMatch(JSON.stringify(REVIEW_STORYBOARD), /director|compose/i);
});

test('results and submit go to the review tool with the wave; submit carries one decision per frame', async () => {
  const s = stub({ ok: true, data: { title: 'Storyboard', rows: [] } });
  await reviewStoryboard({ ctx: {}, run: s.run, project_id: PROJECT, action: 'results', wave_id: WAVE });
  const decisions = [{ item: 'time_point_0001:frame', decision: 'keep' }, { item: 'time_point_0002:frame', decision: 'redo' }];
  await reviewStoryboard({ ctx: {}, run: s.run, project_id: PROJECT, action: 'submit', wave_id: WAVE, decisions });
  assert.deepEqual(s.calls, [
    ['review', { action: 'results', project_id: PROJECT, wave_id: WAVE }],
    ['review', { action: 'submit', project_id: PROJECT, wave_id: WAVE, decisions }],
  ]);
});

test('approve_storyboard sends the workspace and the storyboard, and nothing else', async () => {
  const s = stub({ ok: true, data: { frames: 6 } });
  const out = await reviewStoryboard({ ctx: {}, run: s.run, project_id: PROJECT, action: 'approve_storyboard', workspace_id: 'ws_1', storyboard: 'bar_scene' });
  assert.deepEqual(s.calls, [['review', { action: 'approve_storyboard', project_id: PROJECT, workspace_id: 'ws_1', storyboard: 'bar_scene' }]]);
  assert.equal(out.frames, 6);
});

test('review refusals come before any call: wrong fields for the action, repeats, bad values', async () => {
  const dup = [{ item: 'time_point_0001:frame', decision: 'keep' }, { item: 'time_point_0001:frame', decision: 'redo' }];
  const bad = [
    { project_id: PROJECT, action: 'results' },
    { project_id: PROJECT, action: 'submit', wave_id: WAVE },
    { project_id: PROJECT, action: 'submit', wave_id: WAVE, decisions: dup },
    { project_id: PROJECT, action: 'results', wave_id: WAVE, decisions: dup },
    { project_id: PROJECT, action: 'results', wave_id: WAVE, workspace_id: 'ws_1' },
    { project_id: PROJECT, action: 'approve_storyboard', storyboard: 'bar_scene' },
    { project_id: PROJECT, action: 'approve_storyboard', workspace_id: 'ws_1', storyboard: 'bar_scene', wave_id: WAVE },
    { project_id: PROJECT, action: 'approve_storyboard', workspace_id: 'ws_1', storyboard: 'bar scene' },
    { project_id: PROJECT, action: 'publish', wave_id: WAVE },
    { action: 'results', wave_id: WAVE },
  ];
  for (const input of bad) {
    const s = stub();
    await assert.rejects(reviewStoryboard({ ctx: {}, run: s.run, ...input }), e => e.code === 'invalid_request', JSON.stringify(input));
    assert.equal(s.calls.length, 0, JSON.stringify(input));
  }
});
