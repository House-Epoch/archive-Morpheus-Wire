// Pure parts of the render: time-point ordering and the assembly -> FFmpeg plan.   node --test engine/test/render.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { buildPlan, orderByTimePoint, timePointIndex, STILL_S } from '../render.mjs';

const tps = [{ id: 'tp_a', index: 1 }, { id: 'tp_b', index: 2 }, { id: 'tp_c', index: 3 }];

test('fallback order: earliest linked time point first, unlinked last, ties keep list order', () => {
  const items = [{ n: 'x', time_point: null }, { n: 'c', time_point: 'tp_c' }, { n: 'a', time_point: 'tp_a' }, { n: 'a2', time_point: 'tp_a' }, { n: 'y' }];
  assert.deepEqual(orderByTimePoint(items, tps).map(m => m.n), ['a', 'a2', 'c', 'x', 'y']);
});
test('time point index from id, number or label digits', () => {
  assert.equal(timePointIndex('tp_b', tps), 2);
  assert.equal(timePointIndex(7, tps), 7);
  assert.equal(timePointIndex('TP-012', []), 12);
  assert.equal(timePointIndex(null, tps), null);
});
test('stills hold 5 s', () => assert.equal(STILL_S, 5));

const plan = () => buildPlan({
  clips: [{ kind: 'image', file: 'a.png', dur_s: 5 }, { kind: 'video', file: 'b.mp4', dur_s: 2, muted: true, has_audio: true }, { kind: 'video', file: 'c.mp4', dur_s: 3, muted: false, has_audio: true }],
  a1: { file: 'song.mp3' }, voiceovers: [{ file: 'vo.mp3', at_seconds: 1.5 }] });

test('plan keeps clip order, sums the picture length and never uses -shortest', () => {
  const p = plan();
  assert.equal(p.picture_s, 10);
  assert.deepEqual(p.starts, [0, 5, 7]);
  assert.ok(!p.args.includes('-shortest'));
  const ins = p.args.map((a, i) => (a === '-i' ? p.args[i + 1] : null)).filter(Boolean);
  assert.deepEqual(ins, ['a.png', 'b.mp4', 'c.mp4', 'song.mp3', 'vo.mp3']);
  assert.deepEqual(p.args.slice(p.args.indexOf('-t', p.args.indexOf('-map')) , p.args.indexOf('-t', p.args.indexOf('-map')) + 2), ['-t', '10']);
});
test('muted clip drops its own audio (silence), unmuted video keeps it, stills are silent', () => {
  const f = plan().args[plan().args.indexOf('-filter_complex') + 1];
  assert.match(f, /anullsrc=r=48000:cl=stereo,atrim=duration=5,asetpts=PTS-STARTPTS\[a0\]/);
  assert.match(f, /anullsrc=r=48000:cl=stereo,atrim=duration=2,asetpts=PTS-STARTPTS\[a1\]/);
  assert.match(f, /\[2:a\]aresample=48000.*\[a2\]/);
  assert.ok(!/\[1:a\]/.test(f));
});
test('A1 trimmed + faded out over its last second, padded to picture length; voiceover adelay at 1.5 s', () => {
  const f = plan().args[plan().args.indexOf('-filter_complex') + 1];
  assert.match(f, /\[3:a\]atrim=0:10,asetpts=PTS-STARTPTS,afade=t=out:st=9:d=1,apad=whole_dur=10,volume=0\.5/);
  assert.match(f, /\[4:a\]adelay=1500\|1500,apad=whole_dur=10/);
  assert.match(f, /\[acut\]\[music\]\[vo0\]amix=inputs=3:duration=first/);
});
test('no A1 and no voiceover: picture audio only', () => {
  const f = buildPlan({ clips: [{ kind: 'image', file: 'a.png', dur_s: 5 }] }).args.join(' ');
  assert.match(f, /\[acut\]anull\[aout\]/);
});
test('empty clips and unknown length are refused', () => {
  assert.throws(() => buildPlan({ clips: [] }), /No picture clips/);
  assert.throws(() => buildPlan({ clips: [{ kind: 'video', file: 'x.mp4', dur_s: 0 }] }), /length unknown/);
});

// ---- fallback: story moments with sound -------------------------------------------------------------------------------
import { selectShots, placeVoiceovers, pickAudioRow, linkTimePoint } from '../render-plan.mjs';

const L = (link_id, media_id, role, o = {}) => ({ link_id, media_id, role, node: null, time_point: null, workspace_id: 'w1', created_at: '2026-01-01T00:00:00Z', ...o });

test('shots: only frame/clip/comic_page on known time points; clip > frame > comic_page; newest wins; ordered by index', () => {
  const links = [
    L('1', 'm_sheet', 'sheet', { time_point: 'tp_a' }),
    L('2', 'm_ref', 'reference', { time_point: 'tp_a' }),
    L('3', 'm_f_old', 'frame', { time_point: 'tp_c', created_at: '2026-01-01T00:00:00Z' }),
    L('4', 'm_f_new', 'frame', { time_point: 'tp_c', created_at: '2026-02-01T00:00:00Z' }),
    L('5', 'm_clip', 'clip', { node: 'tp_b' }),            // node is a time point id
    L('6', 'm_frame_b', 'frame', { time_point: 'tp_b', created_at: '2026-03-01T00:00:00Z' }),
    L('7', 'm_comic', 'comic_page', { time_point: 'tp_a' }),
    L('8', 'm_unknown', 'frame', { time_point: 'tp_zzz' }),
  ];
  const s = selectShots(links, tps);
  assert.deepEqual(s.map(x => [x.time_point, x.link.media_id]), [['tp_a', 'm_comic'], ['tp_b', 'm_clip'], ['tp_c', 'm_f_new']]);
  assert.deepEqual(selectShots([L('1', 'x', 'sheet', { time_point: 'tp_a' })], tps), []);
  assert.equal(linkTimePoint({ node: 'char_1', time_point: null }, tps), null);
});
test('voiceover lands at its shot start, or the nearest following shot; none after -> dropped', () => {
  const shots = [{ time_point: 'tp_a', start_s: 0 }, { time_point: 'tp_c', start_s: 5 }];   // tp_b has no shot
  const vo = placeVoiceovers([L('1', 'v_a', 'voiceover', { time_point: 'tp_a' }), L('2', 'v_b', 'voiceover', { time_point: 'tp_b' }), L('3', 'v_none', 'voiceover', { node: 'tp_d' })],
    shots, [...tps, { id: 'tp_d', index: 4 }]);
  assert.deepEqual(vo.map(v => [v.media_id, v.time_point, v.at_seconds]), [['v_a', 'tp_a', 0], ['v_b', 'tp_c', 5]]);
});
test('A1 row: workspace owning most shots, else newest', () => {
  const rows = [{ workspace_id: 'w1', a1: 'a', updated_at: '2026-01-02' }, { workspace_id: 'w2', a1: 'b', updated_at: '2026-01-01' }];
  assert.equal(pickAudioRow(rows, [{ workspace_id: 'w2' }, { workspace_id: 'w2' }, { workspace_id: 'w1' }]).a1, 'b');
  assert.equal(pickAudioRow(rows, []).a1, 'a');
  assert.equal(pickAudioRow([], []), null);
});
