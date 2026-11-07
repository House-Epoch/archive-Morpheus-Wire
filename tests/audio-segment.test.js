import test from 'node:test';
import assert from 'node:assert/strict';
import { NO_MOUTHING, audioWindow, lipsyncFor, sliceArgs } from '../src/core/execution/audio-segment.js';
import { LIPSYNC_VOICEOVER_PREPROMPT, MAINTAIN_SAMPLE_AUDIO_SKILL, videoClipPrompt } from '../src/core/prompts/presets.js';

test('audioWindow: the board sits on the song at 7.5 s per time point, clipped to the song end; unknown offset or past the end is none', () => {
  assert.deepEqual(audioWindow({ offset: 0, seconds: 15 }), { start_sec: 0, duration_sec: 15 });
  assert.deepEqual(audioWindow({ offset: 6, seconds: 30, song_seconds: 200 }), { start_sec: 45, duration_sec: 30 });
  assert.deepEqual(audioWindow({ offset: 2, seconds: 30 }), { start_sec: 15, duration_sec: 30 });
  assert.deepEqual(audioWindow({ offset: 23, seconds: 30, song_seconds: 200 }), { start_sec: 172.5, duration_sec: 27.5 });
  assert.deepEqual(audioWindow({ offset: 26, seconds: 30, song_seconds: 200 }), { start_sec: 195, duration_sec: 5 });
  assert.equal(audioWindow({ offset: 27, seconds: 30, song_seconds: 200 }), null);
  assert.equal(audioWindow({ offset: -1, seconds: 30 }), null);
  assert.equal(audioWindow({ offset: undefined, seconds: 30 }), null);
});

test('sliceArgs: one FFmpeg cut at the window, audio only, re-encoded to MP3', () => {
  const a = sliceArgs('in.audio', 'out.mp3', { start_sec: 30, duration_sec: 15 });
  assert.deepEqual(a.slice(a.indexOf('-ss'), a.indexOf('-ss') + 6), ['-ss', '30', '-t', '15', '-i', 'in.audio']);
  assert.ok(a.includes('-vn') && a.at(-1) === 'out.mp3');
});

test('lipsyncFor: singing in the action with a song is a singing lip-sync; on-camera spoken lines are acting (false); voiceover/off-screen only is "voiceover"; else none', () => {
  assert.equal(lipsyncFor([{ action: 'Mei sings the chorus on the rooftop' }], true), true);
  assert.equal(lipsyncFor([{ action: 'Mei sings the chorus' }], false), null);
  assert.equal(lipsyncFor([{ action: 'She walks', dialogue: [{ line: 'Hi' }] }], true), false);
  assert.equal(lipsyncFor([{ action: 'She walks', dialogue: [{ speaker: 'Julie (V.O.)', line: 'I remember.' }] }], false), 'voiceover');
  assert.equal(lipsyncFor([{ action: 'She walks', dialogue: [{ speaker: 'Guard (O.S.)', line: 'Over here!', delivery: 'off_screen' }] }], false), 'voiceover');
  assert.equal(lipsyncFor([{ action: 'She walks', dialogue: [{ speaker: 'Julie (V.O.)', line: 'I remember.' }, { speaker: 'Evan', line: 'Sit.' }] }], false), false, 'mixed V.O. + on-camera uses acting preprompt');
  assert.equal(lipsyncFor([{ action: 'Rain on the window' }], true), null);
  const voPrompt = videoClipPrompt({ action: '0-7.5s: Julie looks out the window.', lipsync: 'voiceover', style_line: 'Noir' });
  assert.ok(voPrompt.startsWith(LIPSYNC_VOICEOVER_PREPROMPT), voPrompt);
  assert.ok(voPrompt.includes('lips closed') && !voPrompt.includes('Visible mouth articulation'));
});

test('the clip preset says "maintain original audio from sample audio" when a song slice goes in', () => {
  assert.equal(MAINTAIN_SAMPLE_AUDIO_SKILL, 'Maintain original audio from sample audio');
  const p = videoClipPrompt({ action: '[Audio1] is the song from 0 s to 15 s. ' + NO_MOUTHING, maintain_sample_audio: true, style_line: '35mm film' });
  assert.match(p, /Maintain original audio from sample audio\./);
  assert.match(p, /keep lips closed/);
});
