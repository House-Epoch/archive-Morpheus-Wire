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
export function assemblyPlan({ clips, a1 = null, voiceovers = [], output, size = DEFAULT_SIZE, arrangement_plan = null }) {
  if (!Array.isArray(clips) || !clips.length) throw Object.assign(Error('no_clips'), { status: 400 });
  const { width, height } = size;
  const inputs = [], f = [];
  const add = (...a) => { inputs.push(a); return inputs.length - 1; };
  if (arrangement_plan && arrangement_plan.clips?.length !== clips.length) throw Object.assign(Error('assembly_arrangement_mismatch'), { status: 409 });
  clips.forEach((c, i) => {
    const v = add('-i', c.path);
    let a = v;
    const targetSeconds = c.target_seconds ?? null;
    if (c.has_audio === false) {
      const silenceSeconds = targetSeconds ?? c.seconds;
      if (!(silenceSeconds > 0)) throw Object.assign(Error('clip_duration_unknown'), { status: 422 });
      a = add('-f', 'lavfi', '-t', String(silenceSeconds), '-i', 'anullsrc=r=48000:cl=stereo');
    }
    const trimVideo = Number.isInteger(c.target_frames) ? ',trim=end_frame=' + c.target_frames + ',setpts=PTS-STARTPTS' : '';
    f.push('[' + v + ':v]scale=' + width + ':' + height + ':force_original_aspect_ratio=decrease,pad=' + width + ':' + height + ':(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24' + trimVideo + '[v' + i + ']');
    const trimAudio = targetSeconds ? 'atrim=duration=' + targetSeconds + ',asetpts=PTS-STARTPTS,' : '';
    f.push('[' + a + ':a]' + trimAudio + (c.muted ? 'volume=0' : 'anull') + ',aresample=48000[a' + i + ']');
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
  const totalSeconds = arrangement_plan ? arrangement_plan.total_frames / arrangement_plan.frame_rate : null;
  const args = ['-hide_banner', '-loglevel', 'error', ...inputs.flat(), '-filter_complex', f.join(';'), '-map', '[vcut]', '-map', '[aout]',
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart',
    ...(arrangement_plan ? ['-r:v', '24', '-vsync', 'cfr'] : []),
    ...(totalSeconds ? ['-t', String(totalSeconds)] : []), '-y', output];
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

function streamSeconds(stream) {
  if (Number.isFinite(Number(stream?.duration_ts)) && /^\d+\/\d+$/.test(stream?.time_base ?? '')) {
    const [n, d] = stream.time_base.split('/').map(Number);
    if (n > 0 && d > 0) return Number(stream.duration_ts) * n / d;
  }
  const value = Number(stream?.duration);
  return Number.isFinite(value) && value > 0 ? value : null;
}
function probeFile(path, env = process.env) {
  const bin = env.FFPROBE_PATH || 'ffprobe';
  return new Promise((resolve, reject) => {
    const child = spawn(bin, ['-v', 'error', '-show_entries', 'stream=codec_type,duration,duration_ts,time_base,nb_frames,avg_frame_rate', '-show_entries', 'format=duration', '-of', 'json', path],
      { stdio: ['ignore', 'pipe', 'ignore'], timeout: 30000 });
    let stdout = '';
    child.stdout.setEncoding('utf8');
    child.stdout.on('data', chunk => { stdout += chunk; if (stdout.length > 128 * 1024) child.kill('SIGKILL'); });
    child.on('error', () => reject(Object.assign(Error('assembly_probe_unavailable'), { status: 503 })));
    child.on('close', code => {
      if (code !== 0) return reject(Object.assign(Error('assembly_probe_failed'), { status: 422 }));
      try {
        const parsed = JSON.parse(stdout);
        resolve({ streams: parsed.streams ?? [], duration: Number(parsed.format?.duration) || null });
      } catch { reject(Object.assign(Error('assembly_probe_failed'), { status: 422 })); }
    });
  });
}
async function validateArrangedClip(path, clip) {
  const measured = await probeFile(path);
  const video = measured.streams.find(stream => stream.codec_type === 'video');
  const targetFrames = clip.target_frames;
  if (!video || !Number.isInteger(targetFrames) || targetFrames <= 0) throw Object.assign(Error('assembly_source_invalid'), { status: 422 });
  const [rateNumerator, rateDenominator] = /^\d+\/\d+$/.test(video.avg_frame_rate ?? '') ? video.avg_frame_rate.split('/').map(Number) : [0, 0];
  if (rateNumerator <= 0 || rateDenominator <= 0 || rateNumerator !== 24 * rateDenominator) throw Object.assign(Error('assembly_source_frame_rate_invalid'), { status: 422 });
  const frameCount = Number(video.nb_frames);
  const measuredSeconds = streamSeconds(video);
  const measuredFrames = Number.isInteger(frameCount) && frameCount > 0 ? frameCount : measuredSeconds * 24;
  const durationFrames = measuredSeconds * 24;
  // A 24fps encoder may add at most one frame; both count and rational duration must fit that single-frame window.
  if (!Number.isFinite(measuredFrames) || !Number.isFinite(durationFrames) ||
      measuredFrames < targetFrames - 1e-6 || measuredFrames > targetFrames + 1 + 1e-6 ||
      durationFrames < targetFrames - 1e-6 || durationFrames > targetFrames + 1 + 1e-6) {
    throw Object.assign(Error('assembly_source_duration_out_of_bounds'), { status: 422 });
  }
  const audio = measured.streams.find(stream => stream.codec_type === 'audio');
  if (audio) {
    const seconds = streamSeconds(audio);
    const targetSeconds = clip.target_seconds;
    if (!Number.isFinite(seconds) || seconds < targetSeconds - 1e-6 || seconds > targetSeconds + 0.064 + 1e-6) {
      throw Object.assign(Error('assembly_source_duration_out_of_bounds'), { status: 422 });
    }
  }
  return measured;
}

// Files in, one MP4 out, in a private temporary folder removed afterwards.
export async function renderAssembly(run, { clips, a1, voiceovers, size, signal, arrangement_plan = null }) {
  const dir = await mkdtemp(join(tmpdir(), 'mw-assembly-'));
  try {
    const put = async (name, bytes) => { const path = join(dir, name); await writeFile(path, bytes); return path; };
    const clipFiles = await Promise.all(clips.map(async (c, i) => ({
      ...c, path: await put('clip_' + i + '.mp4', c.bytes),
    })));
    if (arrangement_plan) {
      if (arrangement_plan.frame_rate !== 24 || arrangement_plan.total_frames !== arrangement_plan.clips.reduce((sum, c) => sum + c.frames, 0) ||
          arrangement_plan.clips.length !== clipFiles.length) throw Object.assign(Error('assembly_arrangement_mismatch'), { status: 409 });
      for (let i = 0; i < clipFiles.length; i++) {
        const c = clipFiles[i], pick = arrangement_plan.clips[i];
        if (c.media_id !== pick.media_id || c.target_frames !== pick.frames || c.target_seconds !== pick.duration_seconds) {
          throw Object.assign(Error('assembly_arrangement_mismatch'), { status: 409 });
        }
        await validateArrangedClip(c.path, c);
      }
    }
    const output = join(dir, 'assembly.mp4');
    const plan = assemblyPlan({
      clips: clipFiles.map(c => ({ path: c.path, muted: c.muted, has_audio: c.has_audio, seconds: c.seconds,
        target_frames: c.target_frames, target_seconds: c.target_seconds })),
      a1: a1 ? { path: await put('a1.audio', a1.bytes) } : null,
      voiceovers: await Promise.all((voiceovers || []).map(async (v, k) => {
        const info = v.bytes ? mp4Info(v.bytes) : { duration_s: null };
        const duration_s = v.duration_s ?? v.seconds ?? info.duration_s ?? DEFAULT_VO_DURATION_S;
        return { path: await put('vo_' + k + '.audio', v.bytes), at_seconds: v.at_seconds, duration_s };
      })),
      output, size, arrangement_plan,
    });
    signal?.throwIfAborted();
    await run(plan.args, { signal });
    const bytes = await readFile(output);
    if (arrangement_plan) {
      const measured = await probeFile(output);
      const targetSeconds = arrangement_plan.total_frames / arrangement_plan.frame_rate;
      const video = measured.streams.find(stream => stream.codec_type === 'video');
      const audio = measured.streams.find(stream => stream.codec_type === 'audio');
      const audioSeconds = streamSeconds(audio);
      const count = Number(video?.nb_frames);
      const videoSeconds = streamSeconds(video);
      const [rateNumerator, rateDenominator] = /^\d+\/\d+$/.test(video?.avg_frame_rate ?? '') ? video.avg_frame_rate.split('/').map(Number) : [0, 0];
      const frameRateMatches = rateNumerator > 0 && rateDenominator > 0 && rateNumerator === 24 * rateDenominator;
      const frameCountMatches = count === arrangement_plan.total_frames;
      const videoDurationFrames = videoSeconds === null ? null : videoSeconds * 24;
      const videoDurationMatches = Number.isFinite(videoSeconds) && Math.abs(videoSeconds * 24 - arrangement_plan.total_frames) <= 1e-6;
      const audioDurationInBounds = Number.isFinite(audioSeconds) && audioSeconds >= targetSeconds - 1e-6 && audioSeconds <= targetSeconds + 0.064 + 1e-6;
      const containerDurationInBounds = Number.isFinite(measured.duration) && measured.duration >= targetSeconds - 1e-6 && measured.duration <= targetSeconds + 0.064 + 1e-6;
      if (!video || !frameCountMatches || !frameRateMatches ||
          !videoDurationMatches ||
          !audio || !audioDurationInBounds ||
          !containerDurationInBounds) {
        const finiteOrNull = value => Number.isFinite(value) ? value : null;
        const diagnostics = {
          target_frames: arrangement_plan.total_frames,
          target_frame_rate: arrangement_plan.frame_rate,
          target_seconds: targetSeconds,
          video_present: Boolean(video),
          video_frame_count: finiteOrNull(count),
          video_frame_count_matches: frameCountMatches,
          video_rate_numerator: finiteOrNull(rateNumerator),
          video_rate_denominator: finiteOrNull(rateDenominator),
          video_rate_matches: frameRateMatches,
          video_seconds: finiteOrNull(videoSeconds),
          video_duration_frames: finiteOrNull(videoDurationFrames),
          video_duration_matches: videoDurationMatches,
          audio_present: Boolean(audio),
          audio_seconds: finiteOrNull(audioSeconds),
          audio_duration_in_bounds: audioDurationInBounds,
          container_seconds: finiteOrNull(measured.duration),
          container_duration_in_bounds: containerDurationInBounds,
        };
        throw Object.assign(Error('assembly_output_duration_out_of_bounds'), { status: 502, diagnostics });
      }
    }
    return bytes;
  } finally { await rm(dir, { recursive: true, force: true }); }
}
