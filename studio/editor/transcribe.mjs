// Speech to text for the editor: OpenAI whisper-1 (the only model on this account that returns word timestamps).
// Audio is first extracted with ffmpeg to 16 kHz mono 48k mp3 so uploads stay far under the 25 MB limit.
import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm, stat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';

const USD_PER_MIN = 0.006; // whisper-1
const fail = (status, message) => Object.assign(new Error(message), { status });

/** Extracts the first audio stream of file to out (mp3, 16 kHz mono 48k). Throws 422 'no_audio' when there is none. */
export function ffmpegExtractDefault(file, out) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.env.FFMPEG_PATH || 'ffmpeg',
      ['-v', 'error', '-y', '-i', file, '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '16000', '-b:a', '48k', '-f', 'mp3', out],
      { stdio: ['ignore', 'ignore', 'pipe'], windowsHide: true,
        // Explicit minimal environment: ffmpeg needs the path and temp dirs, never the service's secrets.
        env: { PATH: process.env.PATH, SystemRoot: process.env.SystemRoot, TEMP: process.env.TEMP, TMP: process.env.TMP, TMPDIR: process.env.TMPDIR } });
    let err = '';
    child.stderr.on('data', d => { if (err.length < 4000) err += d; });
    child.on('error', () => reject(fail(503, 'transcription_unavailable')));
    child.on('close', code => {
      if (code === 0) return resolve();
      if (/matches no streams|does not contain any stream|no audio/i.test(err)) return reject(fail(422, 'no_audio'));
      reject(fail(422, 'unreadable_media'));
    });
  });
}

/** -> { text, words: [{text,start,end}], segments: [{start,end,text}], duration, model, usage, cost_usd } */
export async function transcribeFile(file, {
  key = process.env.OPENAI_API_KEY, model = process.env.STUDIO_TRANSCRIBE_MODEL || 'whisper-1',
  fetchImpl = fetch, ffmpegExtract = ffmpegExtractDefault,
} = {}) {
  if (!key) throw fail(503, 'transcription_unavailable');
  const dir = await mkdtemp(path.join(tmpdir(), 'mw-tr-'));
  try {
    const mp3 = path.join(dir, 'audio.mp3');
    await ffmpegExtract(file, mp3);
    if (!(await stat(mp3).then(s => s.size > 0, () => false))) throw fail(422, 'no_audio');
    const form = new FormData();
    form.append('file', new Blob([await readFile(mp3)], { type: 'audio/mpeg' }), 'audio.mp3');
    form.append('model', model);
    form.append('response_format', 'verbose_json');
    form.append('timestamp_granularities[]', 'word');
    form.append('timestamp_granularities[]', 'segment');
    const r = await fetchImpl('https://api.openai.com/v1/audio/transcriptions', {
      method: 'POST', headers: { Authorization: 'Bearer ' + key }, body: form, signal: AbortSignal.timeout(300000),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw fail(502, 'transcription_failed');
    const words = (data.words || []).map(w => ({ text: String(w.word ?? w.text ?? '').trim(), start: Number(w.start), end: Number(w.end) }))
      .filter(w => w.text && Number.isFinite(w.start) && Number.isFinite(w.end));
    const segments = (data.segments || []).map(s => ({ start: Number(s.start), end: Number(s.end), text: String(s.text ?? '').trim() }))
      .filter(s => s.text && Number.isFinite(s.start) && Number.isFinite(s.end));
    const duration = Number(data.duration) || (words.length ? words[words.length - 1].end : 0);
    const cost_usd = Math.round(duration / 60 * USD_PER_MIN * 1e6) / 1e6;
    return { text: String(data.text ?? '').trim(), words, segments, duration, model, usage: { seconds: duration }, cost_usd };
  } finally { await rm(dir, { recursive: true, force: true }); }
}
