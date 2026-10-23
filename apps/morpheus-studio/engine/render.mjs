// RENDER: the Video tab's timeline to an MP4 in <project>/renders/ with the FFmpeg on this machine, plus a render receipt
// JSON next to it. Nothing is uploaded anywhere.
//   mode 'assembly': Morpheus Wire's durable assembly receipt decides everything (cut order, muted clips, A1, voiceovers).
//   mode 'fallback': no ready assembly -> picture clips by earliest linked time point, ONE audio track.
// The picture decides the length: output = sum of the clip lengths. A1 is trimmed (faded out over its last second) or padded
// with silence to that length; there is no -shortest.
import fs from 'node:fs';
import path from 'node:path';
import { spawn, execFileSync } from 'node:child_process';

export const FPS = 30, STILL_S = 5, W = 1920, H = 1080, A1_VOLUME = 0.5, VO_VOLUME = 1.0;   // Q10: 1 time point = 5 s

export function findFfmpeg() {
  for (const c of [process.env.FFMPEG_PATH, 'ffmpeg']) {
    if (!c) continue;
    try { execFileSync(c, ['-version'], { stdio: 'ignore' }); return c; } catch {}
  }
  return null;
}
const ffprobeOf = ffmpeg => (ffmpeg === 'ffmpeg' ? 'ffprobe' : ffmpeg.replace(/ffmpeg(\.exe)?$/i, 'ffprobe$1'));

/** ffprobe a file: {duration, streams:[{codec_type, codec_name, width, height}]}; null when it cannot be read. */
export function probeFile(file, ffmpeg = findFfmpeg()) {
  if (!ffmpeg) return null;
  try {
    const j = JSON.parse(execFileSync(ffprobeOf(ffmpeg), ['-v', 'error', '-show_entries', 'format=duration:stream=codec_type,codec_name,width,height', '-of', 'json', file], { windowsHide: true }).toString());
    const duration = Number(j.format?.duration);
    return { duration: Number.isFinite(duration) ? duration : null,
      streams: (j.streams || []).map(s => ({ codec_type: s.codec_type, codec_name: s.codec_name, ...(s.width ? { width: s.width, height: s.height } : {}) })) };
  } catch { return null; }
}

// ---- pure parts ---------------------------------------------------------------------------------------------------

/** Which time point (1-based index) a media link points at: its id in the graph's time points, a number, or digits in the label. */
export function timePointIndex(tp, timepoints = []) {
  if (tp === null || tp === undefined || tp === '') return null;
  const hit = timepoints.find(t => t.id === tp);
  if (hit && Number.isFinite(Number(hit.index))) return Number(hit.index);
  if (typeof tp === 'number') return tp;
  const d = /\d+/.exec(String(tp));
  return d ? Number(d[0]) : null;
}

/** Fallback order: earliest linked time point first, unlinked last; ties and unlinked keep their list order. */
export function orderByTimePoint(items, timepoints = []) {
  return items.map((m, i) => ({ m, i, t: timePointIndex(m.time_point, timepoints) }))
    .sort((a, b) => (a.t === null) - (b.t === null) || (a.t ?? 0) - (b.t ?? 0) || a.i - b.i).map(x => x.m);
}

/**
 * clips: [{kind:'image'|'video', file, dur_s, muted?, has_audio?}] in cut order · a1: {file, dur_s?} | null · voiceovers: [{file, at_seconds}]
 * Returns {args (everything before the output file), picture_s, starts:[start_s per clip]}.
 */
export function buildPlan({ clips, a1 = null, voiceovers = [] }) {
  if (!Array.isArray(clips) || !clips.length) throw Object.assign(new Error('No picture clips on the timeline yet'), { status: 409 });
  const num = x => Number(Number(x).toFixed(3));
  const inputs = [], f = [], starts = [];
  let t = 0;
  clips.forEach((c, i) => {
    if (!(c.dur_s > 0)) throw Object.assign(new Error('Clip length unknown: ' + c.file), { status: 422 });
    const d = num(c.dur_s);
    starts.push(num(t)); t += d;
    if (c.kind === 'image') inputs.push('-loop', '1', '-framerate', String(FPS), '-t', String(d), '-i', c.file); else inputs.push('-i', c.file);
    f.push(`[${i}:v]scale=${W}:${H}:force_original_aspect_ratio=decrease,pad=${W}:${H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=${FPS},trim=duration=${d},setpts=PTS-STARTPTS,format=yuv420p[v${i}]`);
    // its own sound only when it is a video that has audio and is not muted; otherwise silence of exactly its length
    if (c.kind === 'video' && !c.muted && c.has_audio !== false) f.push(`[${i}:a]aresample=48000,aformat=channel_layouts=stereo,apad=whole_dur=${d},atrim=duration=${d},asetpts=PTS-STARTPTS[a${i}]`);
    else f.push(`anullsrc=r=48000:cl=stereo,atrim=duration=${d},asetpts=PTS-STARTPTS[a${i}]`);
  });
  const P = num(t);
  f.push(`${clips.map((_, i) => `[v${i}][a${i}]`).join('')}concat=n=${clips.length}:v=1:a=1[vcut][acut]`);
  const mix = ['[acut]'];
  if (a1) {
    const k = inputs.filter(x => x === '-i').length;   // index of the next input
    inputs.push('-i', a1.file);
    f.push(`[${k}:a]atrim=0:${P},asetpts=PTS-STARTPTS,afade=t=out:st=${num(Math.max(0, P - 1))}:d=1,apad=whole_dur=${P},volume=${A1_VOLUME},aresample=48000,aformat=channel_layouts=stereo[music]`);
    mix.push('[music]');
  }
  voiceovers.forEach((v, j) => {
    const idx = inputs.filter(x => x === '-i').length;
    inputs.push('-i', v.file);
    const ms = Math.max(0, Math.round((v.at_seconds || 0) * 1000));
    f.push(`[${idx}:a]adelay=${ms}|${ms},apad=whole_dur=${P},atrim=duration=${P},volume=${VO_VOLUME},aresample=48000,aformat=channel_layouts=stereo[vo${j}]`);
    mix.push(`[vo${j}]`);
  });
  f.push(mix.length > 1 ? `${mix.join('')}amix=inputs=${mix.length}:duration=first:dropout_transition=0:normalize=0[aout]` : '[acut]anull[aout]');
  const args = ['-hide_banner', ...inputs, '-filter_complex', f.join(';'), '-map', '[vcut]', '-map', '[aout]',
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-c:a', 'aac', '-b:a', '192k', '-t', String(P), '-movflags', '+faststart'];
  return { args, picture_s: P, starts };
}

// ---- the run ------------------------------------------------------------------------------------------------------

/**
 * plan = {mode, assembly:{idempotency_key,state,media_id}|null, clips:[{kind, file, dur_s, muted, has_audio, media_id, time_point}],
 *         a1:{media_id?, file, dur_s?}|null, voiceovers:[{media_id?, file, at_seconds}]}. Files are absolute paths.
 * Writes renders/render-<stamp>.mp4 and render-<stamp>.json. Returns {file, receipt, receiptFile, seconds}.
 */
export async function renderTimeline(projectDir, plan, onProgress = () => {}) {
  const ffmpeg = findFfmpeg();
  if (!ffmpeg) throw Object.assign(new Error('FFmpeg is not installed on this computer'), { status: 409 });
  const { clips, a1 = null, voiceovers = [] } = plan;
  const built = buildPlan({ clips, a1, voiceovers });
  const outDir = path.join(projectDir, 'renders');
  fs.mkdirSync(outDir, { recursive: true });
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  const out = path.join(outDir, `render-${stamp}.mp4`), receiptFile = path.join(outDir, `render-${stamp}.json`);
  const ffmpeg_args = [...built.args, '-progress', 'pipe:1', '-y', out];
  const started_at = new Date().toISOString();

  await new Promise((resolve, reject) => {
    const p = spawn(ffmpeg, ffmpeg_args, { windowsHide: true, env: { ...process.env } });
    let err = '';
    p.stdout.on('data', d => { const m = /out_time_ms=(\d+)/.exec(String(d)); if (m) onProgress(Number(m[1]) / 1e6); });
    p.stderr.on('data', d => { err = (err + d).slice(-4000); });
    p.on('error', reject);
    p.on('close', code => (code === 0 ? resolve() : reject(new Error('FFmpeg failed: ' + err.split('\n').filter(Boolean).slice(-3).join(' | ')))));
  });
  const probe = probeFile(out, ffmpeg);
  const rel = f => (f && path.isAbsolute(f) && path.resolve(f).startsWith(path.resolve(projectDir) + path.sep) ? path.relative(projectDir, f).split(path.sep).join('/') : f);
  const receipt = {
    mode: plan.mode || 'fallback',
    ...(plan.warning ? { warning: plan.warning } : {}),
    assembly: plan.assembly || null,
    clips: clips.map((c, i) => ({ media_id: c.media_id ?? null, file: rel(c.file), start_s: built.starts[i], dur_s: Number(Number(c.dur_s).toFixed(3)), muted: Boolean(c.muted), time_point: c.time_point ?? null, role: c.role ?? null })),
    a1: a1 ? { ...(a1.media_id ? { media_id: a1.media_id } : {}), file: rel(a1.file) } : null,
    voiceovers: voiceovers.map(v => ({ ...(v.media_id ? { media_id: v.media_id } : {}), file: rel(v.file), at_seconds: v.at_seconds || 0 })),
    output: { file: rel(out), ffprobe: probe },
    ffmpeg_args,
    started_at, finished_at: new Date().toISOString(),
  };
  fs.writeFileSync(receiptFile, JSON.stringify(receipt, null, 2));
  return { file: out, receipt, receiptFile, seconds: probe?.duration ?? null };
}
