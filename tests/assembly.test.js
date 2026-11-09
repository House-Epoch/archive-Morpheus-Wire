import test from 'node:test';
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { assemblyPlan, renderAssembly, mp4Info, CLIP_DUCK_VOLUME, ffmpegRunner } from '../src/core/compose/assembly.js';
const exec = promisify(execFile);

const fakeMp4 = ({ seconds = 5, audio = true } = {}) => {
  const mvhd = Buffer.alloc(32); mvhd.write('mvhd', 0, 'latin1'); mvhd.writeUInt32BE(1000, 16); mvhd.writeUInt32BE(seconds * 1000, 20);
  const hdlr = type => { const b = Buffer.alloc(20); b.write('hdlr', 0, 'latin1'); b.write(type, 12, 'latin1'); return b; };
  return Buffer.concat([Buffer.from('ftypisom'), mvhd, hdlr('vide'), ...(audio ? [hdlr('soun')] : [])]);
};

const fakeWav = ({ seconds = 3, byteRate = 96000 } = {}) => {
  const dataSize = Math.round(seconds * byteRate);
  const b = Buffer.alloc(44 + 16);
  b.write('RIFF', 0, 'latin1');
  b.writeUInt32LE(36 + dataSize, 4);
  b.write('WAVE', 8, 'latin1');
  b.write('fmt ', 12, 'latin1');
  b.writeUInt32LE(16, 16);
  b.writeUInt32LE(byteRate, 28);
  b.write('data', 36, 'latin1');
  b.writeUInt32LE(dataSize, 40);
  return b;
};

test('assemblyPlan: without voiceover keeps [acut] un-ducked; with voiceovers ducks [acut_raw] to CLIP_DUCK_VOLUME (0.25) during each voiceover window', () => {
  assert.equal(CLIP_DUCK_VOLUME, 0.25);

  const noVo = assemblyPlan({ clips: [{ path: 'c0.mp4' }, { path: 'c1.mp4' }], output: 'out.mp4' });
  assert.equal(noVo.args.includes('-r:v'), false, 'legacy assembly keeps its previous frame-rate arguments');
  assert.equal(noVo.args.includes('-vsync'), false, 'legacy assembly keeps its previous frame-rate arguments');
  const fcNoVo = noVo.args[noVo.args.indexOf('-filter_complex') + 1];
  assert.match(fcNoVo, /concat=n=2:v=1:a=1\[vcut\]\[acut\]/);
  assert.match(fcNoVo, /\[acut\]anull\[aout\]/);

  const withVo = assemblyPlan({
    clips: [{ path: 'c0.mp4' }, { path: 'c1.mp4' }],
    voiceovers: [
      { path: 'vo0.mp3', at_seconds: 1.5, duration_s: 3 },
      { path: 'vo1.mp3', at_seconds: 8, duration_s: 2.5 },
    ],
    output: 'out.mp4',
  });
  const fcVo = withVo.args[withVo.args.indexOf('-filter_complex') + 1];
  assert.match(fcVo, /concat=n=2:v=1:a=1\[vcut\]\[acut_raw\]/);
  assert.match(fcVo, /\[acut_raw\]volume='if\(gt\(between\(t,1\.5,4\.5\)\+between\(t,8,10\.5\),0\),0\.25,1\)':eval=frame\[acut\]/);
  assert.match(fcVo, /\[2:a\]adelay=1500\|1500,volume=1,aresample=48000\[vo0\]/);
  assert.match(fcVo, /\[3:a\]adelay=8000\|8000,volume=1,aresample=48000\[vo1\]/);
  assert.match(fcVo, /\[acut\]\[vo0\]\[vo1\]amix=inputs=3:duration=first:dropout_transition=0:normalize=0\[aout\]/);
});

test('renderAssembly: inspects WAV/MP4 voiceover duration for automatic clip-audio ducking', async () => {
  const wav = fakeWav({ seconds: 3.5 });
  assert.deepEqual(mp4Info(wav), { has_audio: true, duration_s: 3.5 });

  let capturedArgs = null;
  const run = async args => {
    capturedArgs = args;
    await writeFile(args.at(-1), Buffer.from('rendered-mp4'));
  };

  const out = await renderAssembly(run, {
    clips: [{ bytes: fakeMp4({ seconds: 8 }), muted: false, has_audio: true, seconds: 8 }],
    a1: null,
    voiceovers: [{ bytes: wav, at_seconds: 2 }],
  });
  assert.equal(out.toString(), 'rendered-mp4');
  const fc = capturedArgs[capturedArgs.indexOf('-filter_complex') + 1];
  assert.match(fc, /between\(t,2,5\.5\)/);
  assert.match(fc, /0\.25,1\)':eval=frame\[acut\]/);
});

test('arranged native assembly trims three padded sources to exactly 1440 frames and keeps audio mix', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'mw-arranged-qa-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const video = join(dir, 'video.mp4'), audio = join(dir, 'audio.m4a'), source = join(dir, 'source.mp4'), song = join(dir, 'song.wav');
  await exec('ffmpeg', ['-v','error','-f','lavfi','-i','color=c=red:s=64x96:r=24','-frames:v','481','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-y',video]);
  await exec('ffmpeg', ['-v','error','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','20.064','-c:a','aac','-b:a','160k','-y',audio]);
  await exec('ffmpeg', ['-v','error','-i',video,'-i',audio,'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','copy','-y',source]);
  await exec('ffmpeg', ['-v','error','-f','lavfi','-i','sine=frequency=220:sample_rate=48000','-t','3','-y',song]);
  const bytes = await readFile(source), songBytes = await readFile(song);
  const before = (await import('node:crypto')).createHash('sha256').update(bytes).digest('hex');
  const clips = [0, 1, 2].map(i => ({ media_id: 'media_clip_' + i, bytes, muted: i === 1, has_audio: true, seconds: 20,
    target_frames: 480, target_seconds: 20 }));
  const arrangement_plan = { version: 1, workspace_id: 'workspace_arranged', frame_rate: 24, total_frames: 1440,
    clips: clips.map((c, i) => ({ pick_id: 'pick_' + (i + 1), media_id: c.media_id, duration_seconds: 20, frames: 480 })) };
  const command = assemblyPlan({ clips: clips.map((c, i) => ({ path: 'clip' + i + '.mp4', target_frames: 480, target_seconds: 20 })),
    arrangement_plan, output: 'out.mp4' });
  const filter = command.args[command.args.indexOf('-filter_complex') + 1];
  assert.match(filter, /fps=24,trim=end_frame=480,setpts=PTS-STARTPTS/);
  assert.match(filter, /atrim=duration=20,asetpts=PTS-STARTPTS/);
  assert.equal(command.args[command.args.indexOf('-r:v') + 1], '24');
  assert.equal(command.args[command.args.indexOf('-vsync') + 1], 'cfr');
  assert.equal(command.args[command.args.indexOf('-t') + 1], '60');
  const rendered = await renderAssembly(ffmpegRunner({}), {
    clips, a1: { bytes: songBytes }, voiceovers: [{ bytes: songBytes, at_seconds: 2, duration_s: 1 }],
    size: { width: 64, height: 96 }, arrangement_plan,
  });
  const output = join(dir, 'verified.mp4');
  await writeFile(output, rendered);
  const { stdout } = await exec('ffprobe', ['-v','error','-count_frames','-show_entries','stream=codec_type,nb_read_frames','-show_entries','format=duration','-of','json',output]);
  const observed = JSON.parse(stdout);
  assert.equal(observed.streams.find(s => s.codec_type === 'video').nb_read_frames, '1440');
  assert.ok(Number(observed.format.duration) <= 60.064001, 'AAC output padding stays within 64ms');
  assert.ok(observed.streams.some(s => s.codec_type === 'audio'));
  assert.equal((await import('node:crypto')).createHash('sha256').update(await readFile(source)).digest('hex'), before, 'source clip bytes stay unchanged');
});

test('arranged assembly refuses short and over-padded sources before running FFmpeg', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'mw-arranged-bounds-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const makeSource = async (name, frames, rate = 24) => {
    const path = join(dir, name);
    await exec('ffmpeg', ['-v','error','-f','lavfi','-i','color=c=blue:s=64x96:r=' + rate,'-frames:v',String(frames),'-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-y',path]);
    return readFile(path);
  };
  const setup = bytes => ({
    clips: [{ media_id: 'media_clip', bytes, has_audio: false, seconds: 20, target_frames: 480, target_seconds: 20 }],
    arrangement_plan: { version: 1, workspace_id: 'workspace_arranged', frame_rate: 24, total_frames: 480,
      clips: [{ pick_id: 'pick_1', media_id: 'media_clip', duration_seconds: 20, frames: 480 }] },
  });
  for (const [frames, rate, code] of [[479, 24, 'assembly_source_duration_out_of_bounds'], [482, 24, 'assembly_source_duration_out_of_bounds'], [480, 30, 'assembly_source_frame_rate_invalid']]) {
    let runs = 0;
    await assert.rejects(renderAssembly(async () => { runs++; }, { ...setup(await makeSource(frames + '-' + rate + '.mp4', frames, rate)), size: { width: 64, height: 96 } }), new RegExp(code));
    assert.equal(runs, 0, 'invalid sources are rejected before render');
  }
});
