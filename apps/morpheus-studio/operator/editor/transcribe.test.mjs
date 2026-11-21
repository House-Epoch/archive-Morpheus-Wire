import test from 'node:test';
import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { transcribeFile } from './transcribe.mjs';

const extract = async (_file, out) => { await writeFile(out, Buffer.from('fake-mp3')); };
const reply = body => async () => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });

test('posts multipart with both granularities and maps words', async () => {
  const calls = [];
  const fetchImpl = async (url, init) => {
    calls.push({ url, init });
    return reply({
      text: ' Hello there. ', duration: 120,
      words: [{ word: 'Hello', start: 0.1, end: 0.4 }, { word: 'there.', start: 0.5, end: 0.9 }],
      segments: [{ start: 0.1, end: 0.9, text: ' Hello there.' }],
    })();
  };
  const out = await transcribeFile('/in.mp4', { key: 'sk-test', fetchImpl, ffmpegExtract: extract });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, 'https://api.openai.com/v1/audio/transcriptions');
  assert.equal(calls[0].init.method, 'POST');
  assert.equal(calls[0].init.headers.Authorization, 'Bearer sk-test');
  const form = calls[0].init.body;
  assert.equal(form.get('model'), 'whisper-1');
  assert.equal(form.get('response_format'), 'verbose_json');
  assert.deepEqual(form.getAll('timestamp_granularities[]'), ['word', 'segment']);
  assert.equal(form.get('file').type, 'audio/mpeg');
  assert.deepEqual(out.words, [{ text: 'Hello', start: 0.1, end: 0.4 }, { text: 'there.', start: 0.5, end: 0.9 }]);
  assert.deepEqual(out.segments, [{ start: 0.1, end: 0.9, text: 'Hello there.' }]);
  assert.equal(out.text, 'Hello there.');
  assert.equal(out.duration, 120);
  assert.equal(out.model, 'whisper-1');
  assert.equal(out.cost_usd, 0.012); // 2 min at $0.006/min
});

test('no key -> 503 transcription_unavailable, nothing fetched', async () => {
  let fetched = false;
  await assert.rejects(transcribeFile('/in.mp4', { key: '', fetchImpl: async () => { fetched = true; }, ffmpegExtract: extract }),
    e => e.status === 503 && e.message === 'transcription_unavailable');
  assert.equal(fetched, false);
});

test('source without audio -> 422 no_audio', async () => {
  const noAudio = async () => { throw Object.assign(new Error('no_audio'), { status: 422 }); };
  await assert.rejects(transcribeFile('/in.mp4', { key: 'k', fetchImpl: async () => { throw new Error('should not fetch'); }, ffmpegExtract: noAudio }),
    e => e.status === 422 && e.message === 'no_audio');
  const empty = async (_f, out) => { await writeFile(out, ''); };
  await assert.rejects(transcribeFile('/in.mp4', { key: 'k', fetchImpl: async () => { throw new Error('should not fetch'); }, ffmpegExtract: empty }),
    e => e.status === 422 && e.message === 'no_audio');
});

test('provider error -> 502 without leaking the body', async () => {
  const fetchImpl = async () => new Response(JSON.stringify({ error: { message: 'secret detail sk-abc' } }), { status: 400 });
  await assert.rejects(transcribeFile('/in.mp4', { key: 'k', fetchImpl, ffmpegExtract: extract }),
    e => e.status === 502 && e.message === 'transcription_failed');
});
