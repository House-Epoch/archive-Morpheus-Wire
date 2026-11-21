import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtemp, rm, stat } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createQueue, defaultFontFile, probe, renderTimeline, runFfmpeg } from './render.mjs';
import { starterTimeline, timelineDuration, validateTimeline } from './model.mjs';

const haveFfmpeg = spawnSync('ffmpeg', ['-version']).status === 0 && spawnSync('ffprobe', ['-version']).status === 0;
const skip = haveFfmpeg ? false : 'ffmpeg not installed';
const sleep = ms => new Promise(r => setTimeout(r, ms));

function gen(dir, name, inputs, extra = []) {
  const file = path.join(dir, name);
  const r = spawnSync('ffmpeg', ['-hide_banner', '-loglevel', 'error', ...inputs, ...extra, '-y', file], { encoding: 'utf8' });
  assert.equal(r.status, 0, `generating ${name}: ${r.stderr}`);
  return file;
}

test('ffmpeg integration: preview and final render of a multi-track timeline', { skip, timeout: 240000 }, async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'editor-render-'));
  try {
    const enc = ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac'];
    const A = gen(dir, 'a.mp4', ['-f', 'lavfi', '-i', 'testsrc2=s=640x480:r=30:d=3', '-f', 'lavfi', '-i', 'sine=f=440:d=3'], [...enc, '-shortest']);
    const B = gen(dir, 'b.mp4', ['-f', 'lavfi', '-i', 'smptebars=s=640x360:r=25:d=3', '-f', 'lavfi', '-i', 'sine=f=660:d=3'], [...enc, '-shortest']);
    const S = gen(dir, 's.wav', ['-f', 'lavfi', '-i', 'sine=f=300:d=4']);
    const Q = gen(dir, 'q.mp4', ['-f', 'lavfi', '-i', 'color=c=red:s=320x180:r=30:d=3'], ['-c:v', 'libx264', '-pix_fmt', 'yuv420p']);
    const P = gen(dir, 'p.png', ['-f', 'lavfi', '-i', 'color=c=blue:s=200x100'], ['-frames:v', '1']);

    const files = new Map();
    const put = async (id, file) => { const p = await probe(file); files.set(id, { path: file, kind: p.kind, has_audio: p.has_audio, has_video: p.has_video }); return p; };
    const pa = await put('em_a', A);
    await put('em_b', B);
    const ps = await put('em_s', S);
    const pq = await put('em_q', Q);
    const pp = await put('em_p', P);
    assert.deepEqual([pa.kind, pa.has_video, pa.has_audio, pa.width, pa.height], ['video', true, true, 640, 480]);
    assert.ok(Math.abs(pa.duration - 3) < 0.15);
    assert.deepEqual([ps.kind, ps.has_video, ps.has_audio], ['audio', false, true]);
    assert.deepEqual([pq.kind, pq.has_audio], ['video', false]);
    assert.equal(pp.kind, 'image');

    const t = starterTimeline();
    t.tracks[0].clips.push(
      { id: 'c1', media_id: 'em_a', start: 0, in: 0, out: 3, volume: 1, transition_in: null, transition_out: { type: 'dissolve', duration: 0.5 } },
      { id: 'c2', media_id: 'em_b', start: 2.5, in: 0, out: 3, volume: 0.7, transition_in: { type: 'dissolve', duration: 0.5 }, transition_out: { type: 'fade', duration: 0.4 } },
    );
    t.tracks[1].clips.push(
      { id: 'c3', media_id: 'em_q', start: 1, in: 0, out: 2, volume: 1, transition_in: null, transition_out: null },
      { id: 'c6', media_id: 'em_p', start: 4, in: 0, out: 1, volume: 1, transition_in: { type: 'fade', duration: 0.3 }, transition_out: null },
    );
    t.tracks[2].clips.push({ id: 'c4', media_id: 'em_s', start: 0, in: 0, out: 4, volume: 0.8, fade_in: 0.3, fade_out: 0.5 });
    t.tracks[3].clips.push({ id: 'c5', media_id: 'em_s', start: 3, in: 1, out: 3.5, volume: 0.5, fade_in: 0, fade_out: 0 });
    t.overlays.push({ id: 'o1', type: 'title', text: 'It\'s 50% done: "yes", [ok]', start: 0, end: 2, position: 'center', size: 64, color: '#ffffff', background: '#00000099' });
    t.overlays.push({ id: 'o2', type: 'fade_black', text: '', start: 4.5, end: 5.5, position: 'center', size: 64, color: '#ffffff', background: null });
    t.tracks[4].clips.push({ id: 'd', start: 2, end: 3, text: 'Caption, with: punctuation', source_clip: 'c1', words: [] });
    t.captions = true;

    const media = new Map([...files].map(([id, f]) => [id, { kind: f.kind, duration: 10, has_audio: f.has_audio, has_video: f.has_video }]));
    const v = validateTimeline(t, { media });
    assert.deepEqual(v.errors, []);
    const expected = timelineDuration(v.timeline);
    assert.equal(expected, 5.5);

    const font = defaultFontFile();
    assert.ok(font, 'no font file found on this machine');
    for (const [quality, w, h] of [['preview', 640, 360], ['final', 1280, 720]]) {
      const out = path.join(dir, 'renders', `${quality}.mp4`);
      const seen = [];
      const info = await renderTimeline({ timeline: v.timeline, files, quality, fontFile: font, out, workDir: path.join(dir, 'work'), onProgress: p => seen.push(p) });
      assert.equal(info.has_video, true, quality);
      assert.equal(info.has_audio, true, quality);
      assert.ok(Math.abs(info.duration - expected) < 0.15, `${quality} duration ${info.duration} vs ${expected}`);
      assert.deepEqual([info.width, info.height], [w, h], quality);
      assert.equal(seen.at(-1), 1);
      assert.ok(seen.every((p, i) => i === 0 || p >= seen[i - 1]), 'progress is monotonic');
      await assert.rejects(stat(out + '.part.mp4'), 'part file renamed away');
    }

    // an all-silent timeline still has an audio stream
    const s = starterTimeline();
    s.tracks[0].clips.push({ id: 'c1', media_id: 'em_q', start: 0, in: 0, out: 2, volume: 1, transition_in: null, transition_out: null });
    const outS = path.join(dir, 'silent.mp4');
    const infoS = await renderTimeline({ timeline: s, files, quality: 'preview', fontFile: font, out: outS, workDir: dir });
    assert.deepEqual([infoS.has_video, infoS.has_audio], [true, true]);

    // a bad input surfaces render_failed and leaves no part file
    const broken = new Map(files);
    broken.set('em_q', { ...files.get('em_q'), path: path.join(dir, 'does-not-exist.mp4') });
    const outF = path.join(dir, 'fail.mp4');
    await assert.rejects(renderTimeline({ timeline: s, files: broken, quality: 'preview', fontFile: font, out: outF, workDir: dir }),
      e => e.status === 500 && /^render_failed: /.test(e.message));
    await assert.rejects(stat(outF + '.part.mp4'));
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test('runFfmpeg kills a render whose output time never advances and fails it as render_stalled', async () => {
  const t0 = Date.now();
  await assert.rejects(
    runFfmpeg({ args: ['-e', 'setInterval(() => process.stdout.write("progress=continue\\n"), 50)'], duration: 1, bin: process.execPath, stallMs: 1000 }),
    e => e.status === 500 && /^render_stalled: /.test(e.message));
  assert.ok(Date.now() - t0 < 10000, 'fails fast instead of hanging');
});

test('runFfmpeg reports a missing binary as render_failed', async () => {
  await assert.rejects(runFfmpeg({ args: ['-version'], duration: 1, bin: 'definitely-not-ffmpeg-xyz' }), e => e.status === 500 && /^render_failed: /.test(e.message));
});

test('queue runs jobs in order with concurrency 1', async () => {
  const q = createQueue({ concurrency: 1 });
  const log = [];
  let release;
  const gate = new Promise(r => { release = r; });
  const j1 = q.enqueue('alice', async progress => { log.push('1 start'); progress(0.4); await gate; log.push('1 end'); return { id: 'rnd_1' }; });
  const j2 = q.enqueue('alice', async progress => { log.push('2 start'); progress(0.5); await sleep(5); log.push('2 end'); return { id: 'rnd_2' }; });
  assert.match(j1.id, /^job_[0-9a-f]{16}$/);
  assert.equal(j1.status, 'running');
  assert.equal(j2.status, 'queued');
  assert.equal(j2.position, 1);
  await sleep(10);
  assert.deepEqual(log, ['1 start']);
  assert.equal(q.get(j1.id, 'alice').progress, 0.4);
  assert.equal(q.get(j2.id, 'alice').position, 1);
  release();
  const f1 = await q.settled(j1.id);
  const f2 = await q.settled(j2.id);
  assert.deepEqual(log, ['1 start', '1 end', '2 start', '2 end']);
  assert.deepEqual([f1.status, f1.progress, f1.render], ['done', 1, { id: 'rnd_1' }]);
  assert.deepEqual([f2.status, f2.progress, f2.render], ['done', 1, { id: 'rnd_2' }]);
  assert.equal(q.get(j1.id, 'alice').position, undefined);
  assert.equal(q.list('alice').length, 2);
});

test('queue failure surfaces an error without a stack; other owners cannot read', async () => {
  const q = createQueue();
  const j = q.enqueue('alice', async () => { throw Object.assign(new Error('render_failed: boom\n    at secret.js:1'), { status: 500 }); });
  const done = await q.settled(j.id);
  assert.equal(done.status, 'failed');
  assert.equal(done.error, 'render_failed: boom');
  assert.equal(done.render, undefined);
  assert.equal(q.get(j.id, 'bob'), null);
  assert.deepEqual(q.list('bob'), []);
  assert.equal(q.get('job_nope', 'alice'), null);
  // the queue keeps going after a failure
  const ok = q.enqueue('alice', async () => ({ ok: 1 }));
  assert.equal((await q.settled(ok.id)).status, 'done');
});

test('queue keeps at most 200 jobs, dropping the oldest finished', async () => {
  const q = createQueue({ concurrency: 4 });
  const ids = [];
  for (let i = 0; i < 230; i++) {
    const j = q.enqueue('alice', async () => i);
    ids.push(j.id);
    await q.settled(j.id);
  }
  assert.equal(q.list('alice').length, 200);
  assert.equal(q.get(ids[0], 'alice'), null);
  assert.equal(q.get(ids.at(-1), 'alice').status, 'done');
});

test('queue keeps a failed job readable as failed (not missing) for 10 minutes, across repeated reads', async () => {
  let clock = 1000;
  const q = createQueue({ now: () => clock });
  const j = q.enqueue('alice', async () => { throw new Error('render_failed: boom'); });
  await q.settled(j.id);
  for (let i = 0; i < 3; i++) assert.equal(q.get(j.id, 'alice').status, 'failed');
  clock += 9 * 60 * 1000;
  assert.equal(q.get(j.id, 'alice').status, 'failed');
  clock += 2 * 60 * 1000;
  assert.equal(q.get(j.id, 'alice'), null);
});
