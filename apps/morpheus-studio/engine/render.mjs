// RENDER: the Video tab's timeline (picture clips in story order on V1, audio on A1) to an MP4 in <project>/renders/,
// with the FFmpeg on this machine. Same clip order and lengths the Remotion preview shows: images hold 3 s, video and
// audio play their own length. Nothing is uploaded anywhere.
import fs from 'node:fs';
import path from 'node:path';
import { spawn, execFileSync } from 'node:child_process';

const FPS = 30, STILL_S = 3, W = 1920, H = 1080;

export function findFfmpeg() {
  for (const c of [process.env.FFMPEG_PATH, 'ffmpeg']) {
    if (!c) continue;
    try { execFileSync(c, ['-version'], { stdio: 'ignore' }); return c; } catch {}
  }
  return null;
}

/**
 * clips: [{kind:'image'|'video', file}] in order; audio: [{file}] in order. Files are absolute paths in the project.
 * Returns {file, seconds}.
 */
export async function renderTimeline(projectDir, { clips, audio = [] }, onProgress = () => {}) {
  const ffmpeg = findFfmpeg();
  if (!ffmpeg) throw Object.assign(new Error('FFmpeg is not installed on this computer'), { status: 409 });
  if (!clips.length) throw Object.assign(new Error('No picture clips on the timeline yet'), { status: 409 });
  const outDir = path.join(projectDir, 'renders');
  fs.mkdirSync(outDir, { recursive: true });
  const out = path.join(outDir, `render-${new Date().toISOString().replace(/[:.]/g, '-')}.mp4`);

  const args = ['-y', '-hide_banner'];
  clips.forEach(c => { if (c.kind === 'image') args.push('-loop', '1', '-t', String(STILL_S), '-i', c.file); else args.push('-i', c.file); });
  audio.forEach(a => args.push('-i', a.file));
  // every picture clip: fit 1920x1080, letterbox, constant frame rate, no audio of its own (A1 carries the sound)
  const v = clips.map((_, i) => `[${i}:v]scale=${W}:${H}:force_original_aspect_ratio=decrease,pad=${W}:${H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=${FPS},format=yuv420p[v${i}]`);
  const filter = [...v, `${clips.map((_, i) => `[v${i}]`).join('')}concat=n=${clips.length}:v=1:a=0[vout]`];
  if (audio.length) filter.push(`${audio.map((_, j) => `[${clips.length + j}:a]`).join('')}concat=n=${audio.length}:v=0:a=1[aout]`);
  args.push('-filter_complex', filter.join(';'), '-map', '[vout]');
  if (audio.length) args.push('-map', '[aout]', '-c:a', 'aac', '-b:a', '192k', '-shortest');
  args.push('-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-movflags', '+faststart', '-progress', 'pipe:1', out);

  await new Promise((resolve, reject) => {
    const p = spawn(ffmpeg, args, { windowsHide: true });
    let err = '';
    p.stdout.on('data', d => { const m = /out_time_ms=(\d+)/.exec(String(d)); if (m) onProgress(Number(m[1]) / 1e6); });
    p.stderr.on('data', d => { err = (err + d).slice(-4000); });
    p.on('error', reject);
    p.on('close', code => (code === 0 ? resolve() : reject(new Error('FFmpeg failed: ' + err.split('\n').filter(Boolean).slice(-3).join(' | ')))));
  });
  const seconds = Number(execFileSync(ffmpeg.replace(/ffmpeg(\.exe)?$/i, 'ffprobe$1'), ['-v', 'error', '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', out]).toString().trim()) || null;
  return { file: out, seconds };
}
