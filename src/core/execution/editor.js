import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { bytesOf, storeDerived } from '../compose/service.js';
import { ffmpegRunner, mp4Info } from '../compose/assembly.js';
import { linkMedia } from './links.js';

export const FPS = 24;
export const ASPECTS = {
  '16:9': { width: 1280, height: 720 },
  '9:16': { width: 720, height: 1280 },
  '1:1': { width: 1080, height: 1080 },
  '4:5': { width: 1080, height: 1350 },
};

const round3 = n => Math.round(Number(n) * 1000) / 1000;
const clamp = (n, lo, hi) => Math.max(lo, Math.min(hi, n));

export function clipEnd(clip) {
  const speed = clamp(Number(clip.speed) || 1, 0.25, 4);
  const span = Math.max(0.05, (Number(clip.out) - Number(clip.in)) / speed);
  return round3((Number(clip.start) || 0) + span);
}

export function timelineDuration(timeline) {
  let end = 0;
  for (const c of timeline?.video || []) end = Math.max(end, clipEnd(c));
  for (const a of timeline?.audio || []) end = Math.max(end, clipEnd(a));
  for (const t of timeline?.text || []) end = Math.max(end, round3((Number(t.start) || 0) + (Number(t.duration) || 0)));
  return round3(end);
}

export function starterTimeline({ workspaceId, title = 'Untitled Cut', aspect = '16:9', sources = [] }) {
  const dims = ASPECTS[aspect] || ASPECTS['16:9'];
  const video = [];
  const audio = [];
  let cursor = 0;

  for (let i = 0; i < sources.length; i += 1) {
    const src = sources[i];
    const dur = round3(Math.max(0.5, Number(src.duration) || 5));
    if (src.kind === 'audio') {
      audio.push({
        id: src.id || `aud_${i + 1}`,
        source_id: src.source_id || src.media_id || `src_${i + 1}`,
        media_id: src.media_id || src.source_id || undefined,
        label: src.label || `Audio ${i + 1}`,
        lane: src.lane || 'music',
        start: 0,
        in: 0,
        out: dur,
        gain_db: src.lane === 'music' ? -8 : 0,
        fade_in: 0.2,
        fade_out: 0.4,
        duck_db: src.lane === 'music' ? -10 : 0,
      });
      continue;
    }
    const overlap = i > 0 && src.transition && src.transition !== 'cut' ? round3(Math.min(0.5, Number(src.transition_duration) || 0.35)) : 0;
    const start = round3(Math.max(0, cursor - overlap));
    video.push({
      id: src.id || `clip_${i + 1}`,
      source_id: src.source_id || src.media_id || `src_${i + 1}`,
      media_id: src.media_id || src.source_id || undefined,
      node: src.node || null,
      label: src.label || `Shot ${i + 1}`,
      start,
      in: 0,
      out: dur,
      speed: 1,
      volume: src.muted ? 0 : 1,
      muted: Boolean(src.muted),
      transition: i === 0 ? 'cut' : src.transition || 'cut',
      transition_duration: overlap,
      crop: src.crop || 'fill',
      words: Array.isArray(src.words) ? src.words : [],
    });
    cursor = round3(start + dur);
  }

  return {
    version: 1,
    workspace_id: workspaceId,
    title,
    fps: FPS,
    aspect: ASPECTS[aspect] ? aspect : '16:9',
    width: dims.width,
    height: dims.height,
    sources: sources.map((s, i) => ({
      id: s.source_id || s.media_id || `src_${i + 1}`,
      media_id: s.media_id || s.source_id || undefined,
      kind: s.kind || 'video',
      label: s.label || `Source ${i + 1}`,
      node: s.node || null,
      duration: round3(Math.max(0.5, Number(s.duration) || 5)),
      url: s.url || null,
      path: s.path || null,
      words: Array.isArray(s.words) ? s.words : [],
    })),
    video,
    audio,
    text: [],
    dialogue: dialogueFromVideo(video),
  };
}

export function mapWords(clip) {
  const words = Array.isArray(clip.words) ? clip.words : [];
  const cIn = Number(clip.in) || 0;
  const cOut = Number(clip.out) || 0;
  const speed = clamp(Number(clip.speed) || 1, 0.25, 4);
  const start = Number(clip.start) || 0;
  const out = [];
  for (let i = 0; i < words.length; i += 1) {
    const w = words[i];
    const wStart = Number(w.start);
    const wEnd = Number(w.end);
    if (!Number.isFinite(wStart) || !Number.isFinite(wEnd)) continue;
    if (wEnd <= cIn || wStart >= cOut) continue;
    const clippedIn = Math.max(cIn, wStart);
    const clippedOut = Math.min(cOut, wEnd);
    out.push({
      id: w.id || `${clip.id}_w_${i}`,
      clip_id: clip.id,
      word: String(w.word || '').trim(),
      speaker: w.speaker || null,
      source_start: round3(wStart),
      source_end: round3(wEnd),
      start: round3(start + (clippedIn - cIn) / speed),
      end: round3(start + (clippedOut - cIn) / speed),
    });
  }
  return out;
}

export function dialogueFromVideo(video = []) {
  return video.flatMap(mapWords);
}

export function dialogueFromTranscript(segments = [], clipId = 'clip_1') {
  const words = [];
  let idx = 0;
  for (const seg of segments) {
    if (Array.isArray(seg.words) && seg.words.length) {
      for (const w of seg.words) {
        idx += 1;
        words.push({
          id: `${clipId}_w_${idx}`,
          word: String(w.word || w.text || '').trim(),
          speaker: seg.speaker || w.speaker || null,
          start: round3(Number(w.start) || 0),
          end: round3(Number(w.end ?? (Number(w.start) || 0) + 0.25)),
        });
      }
      continue;
    }
    const tokens = String(seg.text || '').trim().split(/\s+/).filter(Boolean);
    if (!tokens.length) continue;
    const s0 = Number(seg.start) || 0;
    const s1 = Math.max(s0 + 0.2, Number(seg.end) || s0 + tokens.length * 0.32);
    const step = (s1 - s0) / tokens.length;
    tokens.forEach((tok, i) => {
      idx += 1;
      words.push({
        id: `${clipId}_w_${idx}`,
        word: tok,
        speaker: seg.speaker || null,
        start: round3(s0 + i * step),
        end: round3(s0 + (i + 1) * step),
      });
    });
  }
  return words.filter(w => w.word);
}

export function mergeDialogue(words = [], gapSec = 0.6) {
  const lines = [];
  for (const w of words) {
    const prev = lines[lines.length - 1];
    if (prev && prev.speaker === (w.speaker || null) && w.start - prev.end <= gapSec) {
      prev.text = `${prev.text} ${w.word}`.trim();
      prev.end = round3(Math.max(prev.end, w.end));
      prev.word_ids.push(w.id);
    } else {
      lines.push({
        speaker: w.speaker || null,
        clip_id: w.clip_id || null,
        start: round3(w.start),
        end: round3(w.end),
        text: w.word,
        word_ids: [w.id],
      });
    }
  }
  return lines;
}

export function validateTimeline(raw = {}) {
  const aspect = ASPECTS[raw.aspect] ? raw.aspect : '16:9';
  const dims = ASPECTS[aspect];
  const sources = Array.isArray(raw.sources) ? raw.sources : [];

  const video = (Array.isArray(raw.video) ? raw.video : []).map((c, i) => {
    const cIn = round3(Math.max(0, Number(c.in) || 0));
    const cOut = round3(Math.max(cIn + 0.1, Number(c.out) || cIn + 3));
    const speed = clamp(Number(c.speed) || 1, 0.25, 4);
    const transition = ['cut', 'crossfade', 'dip_to_black'].includes(c.transition) ? c.transition : 'cut';
    const maxTrans = round3(Math.min(1.5, ((cOut - cIn) / speed) * 0.45));
    return {
      id: String(c.id || `clip_${i + 1}`),
      source_id: String(c.source_id || c.media_id || `src_${i + 1}`),
      media_id: c.media_id || c.source_id || undefined,
      node: c.node || null,
      label: String(c.label || `Shot ${i + 1}`),
      start: round3(Math.max(0, Number(c.start) || 0)),
      in: cIn,
      out: cOut,
      speed,
      volume: clamp(Number(c.volume ?? 1), 0, 2),
      muted: Boolean(c.muted),
      transition: i === 0 ? 'cut' : transition,
      transition_duration: i === 0 || transition === 'cut' ? 0 : clamp(round3(Number(c.transition_duration) || 0.35), 0.1, maxTrans),
      crop: c.crop === 'fit' ? 'fit' : 'fill',
      words: Array.isArray(c.words) ? c.words : [],
    };
  });

  video.sort((a, b) => a.start - b.start);

  const audio = (Array.isArray(raw.audio) ? raw.audio : []).map((a, i) => {
    const aIn = round3(Math.max(0, Number(a.in) || 0));
    const aOut = round3(Math.max(aIn + 0.1, Number(a.out) || aIn + 5));
    return {
      id: String(a.id || `aud_${i + 1}`),
      source_id: String(a.source_id || a.media_id || `aud_src_${i + 1}`),
      media_id: a.media_id || a.source_id || undefined,
      label: String(a.label || `Audio ${i + 1}`),
      lane: ['music', 'vo', 'sfx', 'dialogue'].includes(a.lane) ? a.lane : 'music',
      start: round3(Math.max(0, Number(a.start) || 0)),
      in: aIn,
      out: aOut,
      gain_db: clamp(Number(a.gain_db ?? 0), -36, 12),
      fade_in: clamp(round3(Number(a.fade_in) || 0), 0, 5),
      fade_out: clamp(round3(Number(a.fade_out) || 0), 0, 5),
      duck_db: clamp(Number(a.duck_db ?? 0), -24, 0),
      muted: Boolean(a.muted),
    };
  });

  const text = (Array.isArray(raw.text) ? raw.text : []).map((t, i) => ({
    id: String(t.id || `txt_${i + 1}`),
    text: String(t.text || '').slice(0, 240),
    style: ['title', 'subtitle', 'lower_third', 'caption'].includes(t.style) ? t.style : 'caption',
    position: ['top', 'center', 'bottom', 'lower_left'].includes(t.position) ? t.position : 'bottom',
    start: round3(Math.max(0, Number(t.start) || 0)),
    duration: round3(clamp(Number(t.duration) || 2.5, 0.2, 30)),
    color: /^#[0-9a-fA-F]{6}$/.test(String(t.color || '')) ? t.color : '#FFFFFF',
  })).filter(t => t.text.trim());

  const out = {
    version: 1,
    workspace_id: raw.workspace_id || null,
    title: String(raw.title || 'Untitled Cut'),
    fps: FPS,
    aspect,
    width: dims.width,
    height: dims.height,
    sources,
    video,
    audio,
    text,
    dialogue: dialogueFromVideo(video),
  };
  out.duration = timelineDuration(out);
  return out;
}

const STYLES = {
  title: { fontsize: 56, box: 1, boxcolor: 'black@0.45', boxborderw: 18 },
  subtitle: { fontsize: 34, box: 1, boxcolor: 'black@0.55', boxborderw: 12 },
  lower_third: { fontsize: 30, box: 1, boxcolor: 'black@0.65', boxborderw: 14 },
  caption: { fontsize: 32, box: 1, boxcolor: 'black@0.6', boxborderw: 10 },
};

const POSITIONS = {
  top: { x: '(w-text_w)/2', y: 'h*0.10' },
  center: { x: '(w-text_w)/2', y: '(h-text_h)/2' },
  bottom: { x: '(w-text_w)/2', y: 'h*0.84-text_h' },
  lower_left: { x: 'w*0.06', y: 'h*0.80-text_h' },
};

export function escapeFilterPath(filePath) {
  return String(filePath || '')
    .replace(/\\/g, '/')
    .replace(/:/g, '\\:')
    .replace(/'/g, "\\'")
    .replace(/,/g, '\\,')
    .replace(/\[/g, '\\[')
    .replace(/\]/g, '\\]');
}

export function escapeDrawtext(text) {
  return String(text || '')
    .replace(/\\/g, '\\\\')
    .replace(/:/g, '\\:')
    .replace(/'/g, "\u2019")
    .replace(/%/g, '\\%')
    .replace(/\r?\n/g, ' ');
}

function dbToLinear(db) {
  return round3(Math.pow(10, (Number(db) || 0) / 20));
}

export function buildRender(rawTimeline, opts = {}) {
  const tl = validateTimeline(rawTimeline);
  const { width, height, fps } = tl;
  const sourceMap = opts.sourcePaths || {};
  const inputOrder = [];
  const inputIndex = new Map();

  function indexFor(sourceId) {
    if (inputIndex.has(sourceId)) return inputIndex.get(sourceId);
    const src = tl.sources.find(s => s.id === sourceId) || {};
    const resolved = sourceMap[sourceId] || src.path || src.url || sourceId;
    const idx = inputOrder.length;
    inputOrder.push({ source_id: sourceId, path: resolved, kind: src.kind || 'video' });
    inputIndex.set(sourceId, idx);
    return idx;
  }

  for (const clip of tl.video) indexFor(clip.source_id);
  for (const track of tl.audio) if (!track.muted) indexFor(track.source_id);

  const stages = [];
  const clipStreams = [];
  const clipAudioStreams = [];

  tl.video.forEach((clip, i) => {
    const idx = indexFor(clip.source_id);
    const speed = clip.speed || 1;
    const ptsExpr = speed === 1 ? 'PTS-STARTPTS' : `(PTS-STARTPTS)/${round3(speed)}`;
    const scaleChain =
      clip.crop === 'fit'
        ? `scale=${width}:${height}:force_original_aspect_ratio=decrease,pad=${width}:${height}:(ow-iw)/2:(oh-ih)/2:black`
        : `scale=${width}:${height}:force_original_aspect_ratio=increase,crop=${width}:${height}`;
    const dip =
      clip.transition === 'dip_to_black' && clip.transition_duration > 0
        ? `,fade=t=in:st=0:d=${round3(clip.transition_duration)}`
        : '';
    const vLabel = `v${i}`;
    stages.push(
      `[${idx}:v]trim=start=${clip.in}:end=${clip.out},setpts=${ptsExpr},fps=${fps},${scaleChain},format=yuv420p,setsar=1${dip}[${vLabel}]`,
    );
    const dur = round3((clip.out - clip.in) / speed);
    clipStreams.push({ label: vLabel, clip, duration: dur });

    const src = tl.sources.find(s => s.id === clip.source_id);
    if (!clip.muted && (clip.volume ?? 1) > 0 && src?.has_audio === true) {
      const aLabel = `va${i}`;
      const atempo = speed !== 1 ? `,atempo=${clamp(round3(speed), 0.5, 2)}` : '';
      const delayMs = Math.max(0, Math.round(clip.start * 1000));
      stages.push(
        `[${idx}:a]atrim=start=${clip.in}:end=${clip.out},asetpts=PTS-STARTPTS${atempo},volume=${round3(clip.volume ?? 1)},adelay=${delayMs}|${delayMs}[${aLabel}]`,
      );
      clipAudioStreams.push(`[${aLabel}]`);
    }
  });

  let videoOut = 'vbase';
  if (clipStreams.length === 0) {
    const dur = Math.max(1, tl.duration || 3);
    stages.push(`color=c=black:s=${width}x${height}:r=${fps}:d=${dur},format=yuv420p[vbase]`);
  } else if (clipStreams.length === 1) {
    stages.push(`[${clipStreams[0].label}]null[vbase]`);
  } else {
    let current = clipStreams[0].label;
    let accum = clipStreams[0].duration;
    for (let i = 1; i < clipStreams.length; i += 1) {
      const next = clipStreams[i];
      const outLabel = i === clipStreams.length - 1 ? 'vbase' : `vx${i}`;
      const useXfade = next.clip.transition === 'crossfade' && next.clip.transition_duration > 0;
      if (useXfade) {
        const d = round3(Math.min(next.clip.transition_duration, accum * 0.5, next.duration * 0.5));
        const offset = round3(Math.max(0, accum - d));
        stages.push(
          `[${current}][${next.label}]xfade=transition=fade:duration=${d}:offset=${offset}[${outLabel}]`,
        );
        accum = round3(accum + next.duration - d);
      } else {
        stages.push(`[${current}][${next.label}]concat=n=2:v=1:a=0[${outLabel}]`);
        accum = round3(accum + next.duration);
      }
      current = outLabel;
    }
    videoOut = current;
  }

  if (tl.text.length > 0) {
    const fontOpt = opts.fontFile ? `fontfile='${escapeFilterPath(opts.fontFile)}':` : '';
    const draws = tl.text.map(t => {
      const st = STYLES[t.style] || STYLES.caption;
      const pos = POSITIONS[t.position] || POSITIONS.bottom;
      const end = round3(t.start + t.duration);
      const fontcolor = t.color || '#FFFFFF';
      return (
        `drawtext=${fontOpt}text='${escapeDrawtext(t.text)}'` +
        `:fontsize=${st.fontsize}:fontcolor=${fontcolor}` +
        `:box=${st.box}:boxcolor=${st.boxcolor}:boxborderw=${st.boxborderw}` +
        `:x=${pos.x}:y=${pos.y}:enable='between(t,${t.start},${end})'`
      );
    });
    stages.push(`[${videoOut}]${draws.join(',')}[vout]`);
    videoOut = 'vout';
  }

  const audioStreams = [...clipAudioStreams];
  tl.audio.forEach((track, i) => {
    if (track.muted) return;
    const idx = indexFor(track.source_id);
    const dur = round3(track.out - track.in);
    const gain = dbToLinear(track.gain_db);
    const delayMs = Math.max(0, Math.round(track.start * 1000));
    const fades = [
      track.fade_in > 0 ? `,afade=t=in:st=0:d=${round3(track.fade_in)}` : '',
      track.fade_out > 0 ? `,afade=t=out:st=${round3(Math.max(0, dur - track.fade_out))}:d=${round3(track.fade_out)}` : '',
    ].join('');
    const aLabel = `aud${i}`;
    stages.push(
      `[${idx}:a]atrim=start=${track.in}:end=${track.out},asetpts=PTS-STARTPTS,volume=${gain}${fades},adelay=${delayMs}|${delayMs}[${aLabel}]`,
    );
    audioStreams.push(`[${aLabel}]`);
  });

  let audioOut = null;
  if (audioStreams.length === 1) {
    stages.push(`${audioStreams[0]}apad=whole_dur=${Math.max(0.5, tl.duration)}[aout]`);
    audioOut = 'aout';
  } else if (audioStreams.length > 1) {
    stages.push(
      `${audioStreams.join('')}amix=inputs=${audioStreams.length}:duration=longest:dropout_transition=0,alimiter=limit=0.95[aout]`,
    );
    audioOut = 'aout';
  }

  return {
    timeline: tl,
    inputs: inputOrder,
    filterComplex: stages.join(';\n'),
    videoMap: `[${videoOut}]`,
    audioMap: audioOut ? `[${audioOut}]` : null,
  };
}

export function ffmpegArgs(renderPlan, outPath) {
  const args = ['-y'];
  for (const inp of renderPlan.inputs) {
    args.push('-i', inp.path);
  }
  args.push('-filter_complex', renderPlan.filterComplex);
  args.push('-map', renderPlan.videoMap);
  if (renderPlan.audioMap) {
    args.push('-map', renderPlan.audioMap, '-c:a', 'aac', '-b:a', '192k');
  } else {
    args.push('-an');
  }
  args.push(
    '-c:v', 'libx264',
    '-preset', 'veryfast',
    '-crf', '20',
    '-pix_fmt', 'yuv420p',
    '-movflags', '+faststart',
    outPath,
  );
  return args;
}

export async function planTimelineEdit(ctx, p) {
  const base = p.timeline
    ? validateTimeline({ ...p.timeline, workspace_id: p.workspace_id, aspect: p.aspect || p.timeline.aspect })
    : starterTimeline({
        workspaceId: p.workspace_id,
        title: p.title || 'Timeline Cut',
        aspect: p.aspect || '16:9',
        sources: p.sources || [],
      });
  if (Array.isArray(p.text) && p.text.length) {
    base.text = validateTimeline({ ...base, text: p.text }).text;
  }
  base.duration = timelineDuration(base);
  const plan = buildRender(base);
  return {
    project_id: p.project_id,
    workspace_id: p.workspace_id,
    timeline: plan.timeline,
    duration: plan.timeline.duration,
    filter_complex: plan.filterComplex,
    inputs: plan.inputs,
  };
}

export async function renderTimelineEdit(ctx, p) {
  const tl = validateTimeline({ ...p.timeline, workspace_id: p.workspace_id });
  const dir = await mkdtemp(join(tmpdir(), 'mw-editor-'));
  try {
    const sourcePaths = {};
    const enrichedSources = [];
    for (let i = 0; i < tl.sources.length; i++) {
      const src = { ...tl.sources[i] };
      const mediaId = src.media_id || src.id;
      const bytes = await bytesOf(ctx, p.project_id, mediaId, { tagged: false });
      const ext = src.kind === 'audio' ? '.audio' : '.mp4';
      const localPath = join(dir, `src_${i}${ext}`);
      await writeFile(localPath, bytes);
      sourcePaths[src.id] = localPath;
      if (src.kind !== 'audio') {
        const info = mp4Info(bytes);
        src.has_audio = info.has_audio;
      } else {
        src.has_audio = true;
      }
      enrichedSources.push(src);
    }
    const plan = buildRender({ ...tl, sources: enrichedSources }, { sourcePaths });
    const outPath = join(dir, 'render.mp4');
    const args = ffmpegArgs(plan, outPath);
    const run = ctx.runFfmpeg || ffmpegRunner(process.env);
    await run(args, { signal: ctx.assemblySignal });
    const bytes = await readFile(outPath);

    const details = {
      workspace_id: p.workspace_id,
      title: tl.title,
      aspect: tl.aspect,
      duration: plan.timeline.duration,
      clips: tl.video.length,
      audio_tracks: tl.audio.length,
      text_overlays: tl.text.length,
    };
    const media_id = await storeDerived(ctx, p.project_id, {
      bytes,
      mime_type: 'video/mp4',
      filename: 'timeline_render.mp4',
      kind: 'morpheus.timeline_render/v1',
      details,
    });
    await linkMedia(
      ctx,
      p.project_id,
      {
        node: p.workspace_id,
        media_id,
        role: 'assembly',
        slot: 'timeline_render',
        workspace_id: p.workspace_id,
        association_meta: { ...details, idempotency_key: p.idempotency_key },
      },
      { idempotency_key: 'timeline-render-' + p.idempotency_key },
    );
    return {
      project_id: p.project_id,
      workspace_id: p.workspace_id,
      media_id,
      duration: plan.timeline.duration,
      ...details,
    };
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}
