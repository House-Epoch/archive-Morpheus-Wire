import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

// ASSEMBLY (03 §9, 12 EDITOR SCOPE LIMIT): a Morpheus code job, deterministic stitch + render only (no editing, no motion
// graphics): the clips in cut order, A1 (the master song) under them, voiceover over them. A muted clip (set_clip_audio)
// plays silent. One FFmpeg command; the plan is pure so the exact command is testable without FFmpeg.
export const A1_VOLUME = 0.5, VO_VOLUME = 1.0, CLIP_DUCK_VOLUME = 0.25, DEFAULT_VO_DURATION_S = 4;
export const DEFAULT_SIZE = Object.freeze({ width: 854, height: 480 });

// What an MP4 (or WAV) holds, read from its header boxes (no FFmpeg needed): whether a track's handler is 'soun' (an audio track) and the
// movie duration from mvhd (or WAV RIFF data/byteRate). A silent clip gets generated silence of its length so the cut still concatenates.
export function mp4Info(bytes) {
  const b = Buffer.from(bytes);
  let has_audio = false, duration_s = null;
  for (let i = b.indexOf('hdlr'); i >= 0; i = b.indexOf('hdlr', i + 4)) if (b.toString('latin1', i + 12, i + 16) === 'soun') { has_audio = true; break; }
  const m = b.indexOf('mvhd');
  if (m >= 0 && m + 32 <= b.length) {
    const v1 = b[m + 4] === 1;
    const scale = v1 ? b.readUInt32BE(m + 24) : b.readUInt32BE(m + 16);
    const dur = v1 ? Number(b.readBigUInt64BE(m + 28)) : b.readUInt32BE(m + 20);
    if (scale > 0 && dur > 0) duration_s = dur / scale;
  } else if (b.length >= 44 && b.toString('latin1', 0, 4) === 'RIFF' && b.toString('latin1', 8, 12) === 'WAVE') {
    has_audio = true;
    const byteRate = b.readUInt32LE(28);
    const dataIdx = b.indexOf('data', 12);
    if (byteRate > 0 && dataIdx >= 0 && dataIdx + 8 <= b.length) {
      const dataSize = b.readUInt32LE(dataIdx + 4);
      if (dataSize > 0) duration_s = +(dataSize / byteRate).toFixed(3);
    }
  }
  return { has_audio, duration_s };
}

// clips: [{ path, muted, has_audio = true, seconds }] in cut order · a1: { path } | null · voiceovers: [{ path, at_seconds, duration_s, seconds }].
export function assemblyPlan({ clips, a1 = null, voiceovers = [], output, size = DEFAULT_SIZE }) {
  if (!Array.isArray(clips) || !clips.length) throw Object.assign(Error('no_clips'), { status: 400 });
  const { width, height } = size;
  const inputs = [], f = [];
  const add = (...a) => { inputs.push(a); return inputs.length - 1; };
  clips.forEach((c, i) => {
    const v = add('-i', c.path);
    let a = v;
    if (c.has_audio === false) {
      if (!(c.seconds > 0)) throw Object.assign(Error('clip_duration_unknown'), { status: 422 });
      a = add('-f', 'lavfi', '-t', String(c.seconds), '-i', 'anullsrc=r=48000:cl=stereo');
    }
    f.push('[' + v + ':v]scale=' + width + ':' + height + ':force_original_aspect_ratio=decrease,pad=' + width + ':' + height + ':(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24[v' + i + ']');
    f.push('[' + a + ':a]' + (c.muted ? 'volume=0' : 'anull') + ',aresample=48000[a' + i + ']');
  });
  const hasVo = Array.isArray(voiceovers) && voiceovers.length > 0;
  const acutRaw = hasVo ? '[acut_raw]' : '[acut]';
  f.push(clips.map((_, i) => '[v' + i + '][a' + i + ']').join('') + 'concat=n=' + clips.length + ':v=1:a=1[vcut]' + acutRaw);
  if (hasVo) {
    const spans = voiceovers.map(v => {
      const t0 = Math.max(0, +(Number(v.at_seconds) || 0).toFixed(3));
      const dur = Number(v.duration_s ?? v.seconds) > 0 ? +Number(v.duration_s ?? v.seconds).toFixed(3) : DEFAULT_VO_DURATION_S;
      const t1 = +(t0 + dur).toFixed(3);
      return `between(t,${t0},${t1})`;
    });
    f.push(`${acutRaw}volume='if(gt(${spans.join('+')},0),${CLIP_DUCK_VOLUME},1)':eval=frame[acut]`);
  }
  const mix = ['[acut]'];
  if (a1) { f.push('[' + add('-i', a1.path) + ':a]volume=' + A1_VOLUME + ',aresample=48000[music]'); mix.push('[music]'); }
  voiceovers.forEach((v, k) => {
    const ms = Math.max(0, Math.round((v.at_seconds || 0) * 1000));
    f.push('[' + add('-i', v.path) + ':a]adelay=' + ms + '|' + ms + ',volume=' + VO_VOLUME + ',aresample=48000[vo' + k + ']');
    mix.push('[vo' + k + ']');
  });
  f.push(mix.length > 1 ? mix.join('') + 'amix=inputs=' + mix.length + ':duration=first:dropout_transition=0:normalize=0[aout]' : '[acut]anull[aout]');
  const args = ['-hide_banner', '-loglevel', 'error', ...inputs.flat(), '-filter_complex', f.join(';'), '-map', '[vcut]', '-map', '[aout]',
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart', '-y', output];
  return { args, inputs: inputs.length };
}

// FFMPEG_PATH, else ffmpeg on PATH. Unavailable → assembly_unavailable (flagged, never guessed).
export function ffmpegRunner(env) {
  const bin = env.FFMPEG_PATH || 'ffmpeg';
  return (args, { signal } = {}) => new Promise((resolve, reject) => {
    const p = spawn(bin, args, { stdio: 'ignore', signal, killSignal: 'SIGKILL', timeout: 240000 });
    p.on('error', () => reject(Object.assign(Error('assembly_unavailable'), { status: 503 })));
    p.on('close', code => (code === 0 ? resolve() : reject(Object.assign(Error('assembly_failed'), { status: 502 }))));
  });
}

// Files in, one MP4 out, in a private temporary folder removed afterwards.
export async function renderAssembly(run, { clips, a1, voiceovers, size, signal }) {
  const dir = await mkdtemp(join(tmpdir(), 'mw-assembly-'));
  try {
    const put = async (name, bytes) => { const path = join(dir, name); await writeFile(path, bytes); return path; };
    const plan = assemblyPlan({
      clips: await Promise.all(clips.map(async (c, i) => ({ path: await put('clip_' + i + '.mp4', c.bytes), muted: c.muted, has_audio: c.has_audio, seconds: c.seconds }))),
      a1: a1 ? { path: await put('a1.audio', a1.bytes) } : null,
      voiceovers: await Promise.all((voiceovers || []).map(async (v, k) => {
        const info = v.bytes ? mp4Info(v.bytes) : { duration_s: null };
        const duration_s = v.duration_s ?? v.seconds ?? info.duration_s ?? DEFAULT_VO_DURATION_S;
        return { path: await put('vo_' + k + '.audio', v.bytes), at_seconds: v.at_seconds, duration_s };
      })),
      output: join(dir, 'assembly.mp4'), size,
    });
    signal?.throwIfAborted();
    await run(plan.args, { signal });
    return await readFile(join(dir, 'assembly.mp4'));
  } finally { await rm(dir, { recursive: true, force: true }); }
}
