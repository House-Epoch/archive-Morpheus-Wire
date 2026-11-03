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

test('descriptor speaks of frames, never of a board, and allows at most four time points', () => {
  assert.equal(BUILD_STORYBOARD.name, 'build-storyboard');
  assert.match(BUILD_STORYBOARD.description, /frame/);
  assert.doesNotMatch(JSON.stringify(BUILD_STORYBOARD), /director|board_|compose/i);
  assert.deepEqual(BUILD_STORYBOARD.input_schema.required, ['project_id', 'time_points']);
});

test('the storyboard frames go to the wave tool for approval, one prefix per time point', async () => {
  const s = stub();
  const out = await buildStoryboard({ ctx: {}, run: s.run, project_id: PROJECT, time_points: TPS });
  assert.deepEqual(s.calls, [['wave', { action: 'request_approval', project_id: PROJECT, wave: 'storyboards', include: TPS.map(t => `${t}:`) }]]);
  assert.equal(out.wave, 'storyboards');
});

test('step request asks for approval of the storyboard frames', async () => {
  const s = stub();
  await buildStoryboard({ ctx: {}, run: s.run, project_id: PROJECT, time_points: TPS.slice(0, 1) });
  assert.equal(s.calls[0][1].action, 'request_approval');
  assert.equal(s.calls[0][1].wave, 'storyboards');
});

test('more than four frames, no frames, repeats and bad ids are refused before any call', async () => {
  const five = Array.from({ length: 5 }, (_, i) => `time_point_000${i + 1}`);
  const bad = [
    { project_id: PROJECT, time_points: five },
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

test('review descriptor: frames only, never a board; no approval in chat', () => {
  assert.equal(REVIEW_STORYBOARD.name, 'build-storyboard-review');
  assert.deepEqual(REVIEW_STORYBOARD.input_schema.properties.action.enum, ['results', 'submit']);
  assert.deepEqual(REVIEW_STORYBOARD.input_schema.required, ['project_id', 'wave_id', 'action']);
  assert.equal(REVIEW_STORYBOARD.input_schema.properties.storyboard, undefined);
  assert.match(REVIEW_STORYBOARD.description, /only rejected frames are redone/);
  assert.match(REVIEW_STORYBOARD.description, /approve_storyboard\) once every frame is kept/);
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

test('review refusals come before any call: approval or unknown actions, wrong fields, repeats', async () => {
  const dup = [{ item: 'time_point_0001:frame', decision: 'keep' }, { item: 'time_point_0001:frame', decision: 'redo' }];
  const bad = [
    { project_id: PROJECT, action: 'results' },
    { project_id: PROJECT, action: 'submit', wave_id: WAVE },
    { project_id: PROJECT, action: 'submit', wave_id: WAVE, decisions: dup },
    { project_id: PROJECT, action: 'results', wave_id: WAVE, decisions: dup },
    { project_id: PROJECT, action: 'approve_storyboard', wave_id: WAVE },
    { project_id: PROJECT, action: 'approve_storyboard', wave_id: WAVE, storyboard: 'bar_scene', workspace_id: 'ws_1' },
    { project_id: PROJECT, action: 'publish', wave_id: WAVE },
    { project_id: PROJECT, action: 'results', wave_id: WAVE, storyboard: 'bar_scene' },
    { action: 'results', wave_id: WAVE },
  ];
  for (const input of bad) {
    const s = stub();
    await assert.rejects(reviewStoryboard({ ctx: {}, run: s.run, ...input }), e => e.code === 'invalid_request', JSON.stringify(input));
    assert.equal(s.calls.length, 0, JSON.stringify(input));
  }
});

// Grounding media (optional): linked to each time point's grounding_frame slot with role board, before the wave call.
const GM1 = 'media_' + '1'.repeat(32);
const GM2 = 'media_' + '2'.repeat(32);

test('grounding: schema exposes the optional field with the SpatialLang sentence, and it is not required', () => {
  const g = BUILD_STORYBOARD.input_schema.properties.grounding;
  assert.equal(g.type, 'array');
  assert.ok(g.description.includes('Grounding media, e.g. from SpatialLang, if applicable.'));
  assert.deepEqual(Object.keys(g.items.properties), ['time_point', 'media_id']);
  assert.equal(BUILD_STORYBOARD.input_schema.required.includes('grounding'), false);
});

test('grounding: each picture is linked to its time point before the wave call', async () => {
  const s = stub();
  await buildStoryboard({ ctx: {}, run: s.run, project_id: PROJECT, time_points: TPS, grounding: [{ time_point: TPS[0], media_id: GM1 }, { time_point: TPS[2], media_id: GM2 }] });
  assert.deepEqual(s.calls.map(c => c[0]), ['media', 'media', 'wave']);
  assert.deepEqual(s.calls[0][1], { action: 'ground', project_id: PROJECT, node: TPS[0], slot: 'grounding_frame', media_id: GM1 });
  assert.deepEqual(s.calls[1][1], { action: 'ground', project_id: PROJECT, node: TPS[2], slot: 'grounding_frame', media_id: GM2 });
  assert.equal(s.calls[2][1].wave, 'storyboards');
});

test('grounding: a time point outside time_points, or two pictures for one, is invalid and nothing is called', async () => {
  for (const grounding of [[{ time_point: 'time_point_0009', media_id: GM1 }], [{ time_point: TPS[0], media_id: GM1 }, { time_point: TPS[0], media_id: GM2 }]]) {
    const s = stub();
    await assert.rejects(buildStoryboard({ ctx: {}, run: s.run, project_id: PROJECT, time_points: TPS, grounding }), e => e.code === 'invalid_request');
    assert.equal(s.calls.length, 0);
  }
});
