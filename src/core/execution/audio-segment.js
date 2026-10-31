// The board's piece of the workspace song (A1), the ChatWrite cut_audio_segment step (Nik D-20261028-023): a music video clip is made
// with its own slice of the song as an audio reference and the "maintain original audio from sample audio" preset, so the picture
// moves to the real track. The slice sits where the board sits in the running order: 8 s per time point.
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

import { SECONDS_PER_TIME_POINT } from './routes.js';
export { SECONDS_PER_TIME_POINT };

/** { start_sec, duration_sec } of a board on the song, or null when it falls outside it (or the offset is unknown). */
export function audioWindow({ offset, seconds, song_seconds = null }) {
  if (!Number.isInteger(offset) || offset < 0 || !(seconds > 0)) return null;
  const start_sec = offset * SECONDS_PER_TIME_POINT;
  if (Number.isFinite(song_seconds) && start_sec >= song_seconds) return null;
  const duration_sec = Number.isFinite(song_seconds) ? Math.min(seconds, +(song_seconds - start_sec).toFixed(3)) : seconds;
  return duration_sec > 0 ? { start_sec, duration_sec } : null;
}

/** The FFmpeg arguments for one slice, re-encoded to MP3 so any source cuts cleanly at any second. */
export function sliceArgs(input, output, { start_sec, duration_sec }) {
  return ['-hide_banner', '-loglevel', 'error', '-y', '-ss', String(start_sec), '-t', String(duration_sec), '-i', input, '-vn', '-ac', '2', '-ar', '44100', '-b:a', '192k', output];
}

/** Cuts the slice with run(args) (the app's FFmpeg runner); the MP3 bytes. */
export async function cutAudio(run, bytes, window) {
  const dir = await mkdtemp(join(tmpdir(), 'mw-slice-'));
  try {
    const input = join(dir, 'song.audio'), output = join(dir, 'slice.mp3');
    await writeFile(input, bytes);
    await run(sliceArgs(input, output, window));
    return await readFile(output);
  } finally { await rm(dir, { recursive: true, force: true }); }
}

// A frame where nobody sings or speaks: the song plays, mouths stay closed (ChatWrite shot_prompt, music video rule).
const SINGS_RE = /\b(sing|sings|singing|sang|lip[- ]?sync|vocals?|chorus|perform(?:s|ing|ance)?|raps?|rapping)\b/i;
export const NO_MOUTHING = 'No lyrics to mouth unless the action says a character sings: characters in frame keep lips closed and expressions natural while the song plays.';
/** The lip-sync choice for a clip: true when an action says someone sings, false for spoken dialogue, else null. */
export function lipsyncFor(timePoints = [], hasSong = false) {
  if (hasSong && timePoints.some(tp => SINGS_RE.test(String(tp.action ?? tp.source ?? '')))) return true;
  if (timePoints.some(tp => (tp.dialogue ?? []).length)) return false;
  return null;
}
