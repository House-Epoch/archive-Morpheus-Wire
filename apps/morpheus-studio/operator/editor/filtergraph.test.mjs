import test from 'node:test';
import assert from 'node:assert/strict';
import { buildRender, ffmpegArgs, escapeDrawtext, escapeFilterPath } from './filtergraph.mjs';
import { starterTimeline } from './model.mjs';

const files = new Map([
  ['em_v', { path: 'C:/m/a.mp4', kind: 'video', has_audio: true, has_video: true }],
  ['em_q', { path: 'C:/m/quiet.mp4', kind: 'video', has_audio: false, has_video: true }],
  ['em_a', { path: 'C:/m/s.wav', kind: 'audio', has_audio: true, has_video: false }],
  ['em_i', { path: 'C:/m/p.png', kind: 'image', has_audio: false, has_video: true }],
]);
const FONT = 'C:\\Windows\\Fonts\\arial.ttf';

function timeline() {
  const t = starterTimeline();
  t.tracks[0].clips.push({ id: 'c1', media_id: 'em_v', start: 0, in: 1, out: 5, volume: 1, transition_in: null, transition_out: { type: 'dissolve', duration: 1 } });
  t.tracks[0].clips.push({ id: 'c2', media_id: 'em_q', start: 4, in: 0, out: 3, volume: 1, transition_in: { type: 'dissolve', duration: 1 }, transition_out: null });
  t.tracks[1].clips.push({ id: 'c3', media_id: 'em_i', start: 2, in: 0, out: 2, volume: 1, transition_in: { type: 'fade', duration: 0.5 }, transition_out: null });
  t.tracks[2].clips.push({ id: 'c4', media_id: 'em_a', start: 1.5, in: 0, out: 4, volume: 0.8, fade_in: 0.3, fade_out: 0.5 });
  t.tracks[3].clips.push({ id: 'c5', media_id: 'em_a', start: 0, in: 2, out: 3, volume: 1, fade_in: 0, fade_out: 0 });
  t.overlays.push({ id: 'o1', type: 'title', text: 'Night Train', start: 0, end: 3, position: 'center', size: 64, color: '#ffffff', background: '#00000099' });
  t.overlays.push({ id: 'o2', type: 'fade_black', text: '', start: 5, end: 7, position: 'center', size: 64, color: '#ffffff', background: null });
  return t;
}

test('escaping of drawtext text and Windows font paths', () => {
  assert.equal(escapeFilterPath(FONT), 'C\\\\:/Windows/Fonts/arial.ttf');
  const e = escapeDrawtext('It\'s 50% done: "yes", [ok]');
  assert.equal(e, 'It\\\\\\\'s 50\\\\\\\\% done\\\\: "yes"\\, \\[ok\\]');
  assert.equal(escapeDrawtext('a;b\\c'), 'a\\;b' + '\\'.repeat(8) + 'c');
  assert.equal(escapeDrawtext('two\nlines'), 'two lines');
});

test('filter graph for 2 video + 2 audio tracks, title, dissolve, fade_black', () => {
  const b = buildRender(timeline(), files, { quality: 'final', fontFile: FONT, out: 'out.mp4' });
  const f = b.filter;
  assert.equal(b.duration, 7);
  assert.equal(b.inputs.length, 5);
  assert.deepEqual(b.inputs[0], ['-ss', '1', '-t', '4', '-i', 'C:/m/a.mp4']);
  assert.deepEqual(b.inputs[2], ['-loop', '1', '-framerate', '30', '-t', '2', '-i', 'C:/m/p.png']);
  assert.match(f, /^color=c=black:s=1280x720:r=30:d=7\[base\]/);
  // overlay order: v1 clips, then v2, then overlays
  const order = [...f.matchAll(/\[(base|c\d+)\]\[(v\d+)\]overlay/g)].map(m => m[2]);
  assert.deepEqual(order, ['v0', 'v1', 'v2']);
  assert.match(f, /\[base\]\[v0\]overlay=x=0:y=0:eof_action=pass:enable=between\(t\\,0\\,4\)\[c0\]/);
  assert.match(f, /\[c0\]\[v1\]overlay=.*enable=between\(t\\,4\\,7\)\[c1\]/);
  assert.match(f, /\[c1\]\[v2\]overlay=.*enable=between\(t\\,2\\,4\)\[c2\]/);
  // dissolve uses alpha, fade does not
  assert.match(f, /\[0:v\]setpts=PTS-STARTPTS.*fade=t=out:st=3:d=1:alpha=1,setpts=PTS\+0\/TB\[v0\]/);
  assert.match(f, /fade=t=in:st=0:d=1:alpha=1,setpts=PTS\+4\/TB\[v1\]/);
  assert.match(f, /fade=t=in:st=0:d=0\.5,setpts=PTS\+2\/TB\[v2\]/);
  assert.doesNotMatch(f, /fade=t=in:st=0:d=0\.5:alpha/);
  // title, then the fade overlay on top
  assert.match(f, /\[c2\]drawtext=fontfile=C\\\\:\/Windows\/Fonts\/arial\.ttf:text=Night Train:fontsize=64:fontcolor=0xffffff:x=\(w-text_w\)\/2:y=\(h-text_h\)\/2:box=1:boxcolor=0x00000099/);
  assert.match(f, /color=c=black:s=1280x720:r=30:d=7,format=yuva420p,fade=t=in:st=5:d=1:alpha=1,fade=t=out:st=6:d=1:alpha=1\[f4\]/);
  assert.match(f, /\[c3\]\[f4\]overlay=.*enable=between\(t\\,5\\,7\)\[c4\]/);
  assert.match(f, /\[c4\]format=yuv420p\[vout\]/);
  // audio: v1 clip c1 (has audio), c2 silent (no), a1 clip, a2 clip => 3 streams
  assert.match(f, /\[0:a\]asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo,volume=1,afade=t=out:st=3:d=1,adelay=0\|0\[a0\]/);
  assert.match(f, /\[3:a\]asetpts=PTS-STARTPTS.*volume=0\.8,afade=t=in:st=0:d=0\.3,afade=t=out:st=3\.5:d=0\.5,adelay=1500\|1500\[a1\]/);
  assert.match(f, /\[a0\]\[a1\]\[a2\]amix=inputs=3:normalize=0:duration=longest,apad,atrim=start=0:end=7\[aout\]/);
  assert.doesNotMatch(f, /anullsrc/);
  assert.deepEqual(b.maps, ['[vout]', '[aout]']);
  const o = b.outputArgs;
  assert.deepEqual(o.slice(0, 4), ['-map', '[vout]', '-map', '[aout]']);
  assert.ok(o.includes('medium') && o.includes('20') && o.includes('160k'));
  assert.deepEqual(o.slice(-4), ['-t', '7', '-y', 'out.mp4']);
});

test('preview halves the canvas, scales text and uses fast settings', () => {
  const b = buildRender(timeline(), files, { quality: 'preview', fontFile: FONT, out: 'p.mp4' });
  assert.match(b.filter, /color=c=black:s=640x360/);
  assert.match(b.filter, /scale=640:360:force_original_aspect_ratio=decrease,pad=640:360/);
  assert.match(b.filter, /fontsize=32:/);
  assert.ok(b.outputArgs.includes('ultrafast') && b.outputArgs.includes('30') && b.outputArgs.includes('96k'));
  assert.deepEqual([b.width, b.height], [640, 360]);
});

test('silent timeline generates anullsrc, muted tracks are skipped, captions burn in', () => {
  const t = starterTimeline();
  t.tracks[0].clips.push({ id: 'c1', media_id: 'em_v', start: 0, in: 0, out: 2, volume: 1, transition_in: null, transition_out: null });
  t.tracks[0].muted = true;
  t.tracks[2].clips.push({ id: 'c2', media_id: 'em_a', start: 0, in: 0, out: 2, volume: 1, fade_in: 0, fade_out: 0 });
  t.tracks[2].muted = true;
  t.tracks[4].clips.push({ id: 'c3', start: 0.5, end: 1.5, text: 'It\'s 50% done: "yes", [ok]', source_clip: 'c1', words: [] });
  t.captions = true;
  const b = buildRender(t, files, { quality: 'final', fontFile: FONT, out: 'o.mp4' });
  assert.match(b.filter, /anullsrc=r=48000:cl=stereo,atrim=start=0:end=2\[aout\]/);
  assert.doesNotMatch(b.filter, /amix/);
  assert.match(b.filter, new RegExp('text=It\\\\\\\\\\\\\'s 50\\\\\\\\\\\\\\\\% done'));
  assert.match(b.filter, /y=h-text_h-h\*0\.08/);
  assert.match(b.filter, /enable=between\(t\\,0\.5\\,1\.5\)/);
  t.captions = false;
  assert.doesNotMatch(buildRender(t, files, { out: 'o.mp4' }).filter, /drawtext/);
});

test('single audio stream passes through without amix', () => {
  const t = starterTimeline();
  t.tracks[2].clips.push({ id: 'c2', media_id: 'em_a', start: 0, in: 0, out: 2, volume: 1, fade_in: 0, fade_out: 0 });
  const b = buildRender(t, files, { out: 'o.mp4' });
  assert.doesNotMatch(b.filter, /amix/);
  assert.match(b.filter, /\[a0\]apad,atrim=start=0:end=2\[aout\]/);
});

test('errors: empty timeline, missing and mismatched media', () => {
  assert.throws(() => buildRender(starterTimeline(), files, { out: 'x' }), e => e.status === 400 && e.message === 'empty_timeline');
  const t = starterTimeline();
  t.tracks[0].clips.push({ id: 'c1', media_id: 'em_nope', start: 0, in: 0, out: 1 });
  assert.throws(() => buildRender(t, files, { out: 'x' }), e => e.status === 400 && /missing_media/.test(e.message));
  t.tracks[0].clips[0].media_id = 'em_a';
  assert.throws(() => buildRender(t, files, { out: 'x' }), e => e.status === 400 && /media_kind_mismatch/.test(e.message));
});

test('ffmpegArgs uses a filter script file', () => {
  const b = buildRender(timeline(), files, { fontFile: FONT, out: 'out.mp4' });
  const a = ffmpegArgs(b, '/tmp/f.txt');
  assert.deepEqual(a.slice(0, 7), ['-hide_banner', '-nostats', '-loglevel', 'error', '-progress', 'pipe:1', '-ss']);
  assert.equal(a[a.indexOf('-filter_complex_script') + 1], '/tmp/f.txt');
  assert.equal(a.includes('-filter_complex'), false);
  assert.ok(a.indexOf('-filter_complex_script') > a.lastIndexOf('-i'));
  assert.equal(a.at(-1), 'out.mp4');
});
