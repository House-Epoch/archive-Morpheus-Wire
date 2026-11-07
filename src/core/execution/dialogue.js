import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { EXTEND_TAIL_SECONDS } from './routes.js';

// Dialogue overrun recovery (docs/samo 03, 01 rule 17). 25 source tokens = 1 time point = 7.5 s is a hard rule; dialogue is
// neither pre-split nor pre-stretched. After a clip renders, code (no agent) transcribes its audio with Whisper and compares
// it word for word with the dialogue of the clip's time points. Each time point whose dialogue is fully present is struck.
// At the first missing or cut-off one, ONE automatic extension runs: the last seconds of the clip are the input video of a
// Seedance edit/extend job with the clip's settings, prompt "Finish scene dialogue." + the unstruck dialogue + the clip's tag
// details. Still missing after it: stop and raise a flag; nothing more runs until the person approves.
export const EXTEND_PREFIX = 'Finish scene dialogue.';
export const STILL_MISSING = 'One extension was tried and the dialogue is still incomplete. No further extensions will run until you approve one.';

export const words = s => String(s || '').toLowerCase().replace(/[‘’]/g, "'").replace(/[^a-z0-9'\s]+/g, ' ').replace(/(^|\s)'+|'+(?=\s|$)/g, ' ').split(/\s+/).filter(Boolean);

// timePoints: [{ time_point, lines: [string] }] in clip order. Every word of a time point must appear in the transcript in
// order (Whisper may add fillers between them), continuing after the previous time point's last word.
export function compareDialogue(transcript, timePoints) {
  const heard = words(transcript);
  let at = 0;
  const struck = [];
  for (const [i, tp] of timePoints.entries()) {
    const want = words((tp.lines || []).join(' '));
    let pos = at, ok = true;
    for (const w of want) {
      const found = heard.indexOf(w, pos);
      if (found < 0) { ok = false; break; }
      pos = found + 1;
    }
    if (!ok) {
      const missing = timePoints.slice(i);
      return { complete: false, struck, first_missing: tp.time_point, missing: missing.map(m => m.time_point), remaining: missing.filter(m => (m.lines || []).length) };
    }
    struck.push(tp.time_point);
    at = pos;
  }
  return { complete: true, struck, first_missing: null, missing: [], remaining: [] };
}

export const extensionPrompt = (remaining, tagDetails = '') =>
  [EXTEND_PREFIX, ...remaining.flatMap(tp => tp.lines || []), String(tagDetails || '').trim()].filter(Boolean).join(' ');

// Whisper behind an OpenAI-compatible transcription endpoint (WHISPER_URL, optional WHISPER_API_KEY and WHISPER_MODEL).
// Not configured: null, and the check is recorded as unavailable and flagged.
export function whisperTranscriber(env, fetchImpl = globalThis.fetch) {
  if (!env.WHISPER_URL) return null;
  return async (bytes, mime) => {
    const form = new FormData();
    form.append('file', new Blob([bytes], { type: mime }), 'clip.' + (mime === 'video/webm' ? 'webm' : 'mp4'));
    form.append('model', env.WHISPER_MODEL || 'whisper-1');
    const r = await fetchImpl(env.WHISPER_URL, { method: 'POST', body: form, signal: AbortSignal.timeout(120000),
      headers: env.WHISPER_API_KEY ? { authorization: 'Bearer ' + env.WHISPER_API_KEY } : {} });
    if (!r.ok) throw Object.assign(Error('transcription_failed'), { status: 502 });
    const data = await r.json();
    if (typeof data?.text !== 'string') throw Object.assign(Error('transcription_failed'), { status: 502 });
    return data.text;
  };
}

// The clip's last seconds, cut with FFmpeg (FFMPEG_PATH, else ffmpeg on PATH) without re-encoding.
export function ffmpegTail(env) {
  const bin = env.FFMPEG_PATH || 'ffmpeg';
  return async (bytes, seconds = EXTEND_TAIL_SECONDS) => {
    const dir = await mkdtemp(join(tmpdir(), 'mw-tail-'));
    try {
      const input = join(dir, 'in.mp4'), output = join(dir, 'tail.mp4');
      await writeFile(input, bytes);
      await new Promise((resolve, reject) => {
        const p = spawn(bin, ['-hide_banner', '-loglevel', 'error', '-sseof', '-' + seconds, '-i', input, '-c', 'copy', '-y', output], { stdio: 'ignore' });
        p.on('error', () => reject(Object.assign(Error('trim_unavailable'), { status: 503 })));
        p.on('close', code => (code === 0 ? resolve() : reject(Object.assign(Error('trim_failed'), { status: 502 }))));
      });
      return await readFile(output);
    } finally { await rm(dir, { recursive: true, force: true }); }
  };
}
