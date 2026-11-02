import test from 'node:test';
import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { assemblyPlan, renderAssembly, mp4Info, CLIP_DUCK_VOLUME } from '../src/core/compose/assembly.js';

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
