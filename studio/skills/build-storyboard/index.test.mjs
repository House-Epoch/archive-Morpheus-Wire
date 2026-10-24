import test from 'node:test';
import assert from 'node:assert/strict';
import { BUILD_STORYBOARD, buildStoryboard } from './index.mjs';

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
