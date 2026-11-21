// Studio editor render planner (pure). Turns a validated timeline into an FFmpeg filter graph.
//   buildRender(timeline, files, { quality, fontFile, out }) -> { inputs, filter, maps, duration, outputArgs, width, height }
//   ffmpegArgs(build, scriptPath) -> full argv; the filter text is written to scriptPath and passed with -filter_complex_script
//   escapeFilterPath(p), escapeDrawtext(s) -> text safe to paste into the filter script (see comments below)
// files: Map(media_id -> { path, kind: 'video'|'audio'|'image', has_audio, has_video }).
// Layout: a black canvas, video tracks overlaid bottom (v1) to top, then text/fade overlays, then captions.
// Audio: every unmuted audio clip and every video clip with sound is delayed to its start and mixed; silence is generated
// when nothing makes sound so the MP4 always has an audio stream.
import { clipEnd, timelineDuration, r3 } from './model.mjs';

const fail = (status, message) => Object.assign(new Error(message), { status });

// FFmpeg parses filter text in layers. Escaping with backslashes (no quotes) at each layer is the unambiguous form:
//   layer 1 (drawtext text only): \ and % are special.
//   layer 2 (option value inside filter args): \ ' : are special.
//   layer 3 (filtergraph): \ ' [ ] , ; are special.
const esc = (s, chars) => s.replace(chars, m => '\\' + m);
const optionLayer = s => esc(s, /[\\':]/g);
const graphLayer = s => esc(s, /[\\'[\],;]/g);

/** Font/file path for fontfile=...: C:\Windows\Fonts\arial.ttf -> C\\:/Windows/Fonts/arial.ttf */
export function escapeFilterPath(p) {
  return graphLayer(optionLayer(String(p).replace(/\\/g, '/')));
}

/** Text for drawtext text=...: handles ' : , % \ [ ] ; and flattens newlines. */
export function escapeDrawtext(s) {
  const flat = String(s ?? '').replace(/\r?\n|\r/g, ' ');
  return graphLayer(optionLayer(flat.replace(/\\/g, '\\\\').replace(/%/g, '\\%')));
}

const num = n => String(r3(n));
const even = n => Math.max(2, Math.round(n / 2) * 2);

function colorArg(hex, fallback = '#ffffff') {
  const h = String(hex || fallback).replace('#', '');
  return '0x' + h;
}

function renderSize(timeline, quality) {
  if (quality === 'preview') {
    const height = 360;
    return { width: even((timeline.width * height) / timeline.height), height };
  }
  return { width: timeline.width, height: timeline.height };
}

function textPosition(position) {
  switch (position) {
    case 'top': return 'x=(w-text_w)/2:y=h*0.08';
    case 'bottom': return 'x=(w-text_w)/2:y=h-text_h-h*0.08';
    case 'lower_left': return 'x=w*0.06:y=h-text_h-h*0.14';
    default: return 'x=(w-text_w)/2:y=(h-text_h)/2';
  }
}

function drawtext({ text, size, color, background, position, start, end }, H, fontFile) {
  const fs = Math.max(8, Math.round((size * H) / 720));
  const parts = [];
  if (fontFile) parts.push(`fontfile=${escapeFilterPath(fontFile)}`);
  parts.push(`text=${escapeDrawtext(text)}`, `fontsize=${fs}`, `fontcolor=${colorArg(color)}`, textPosition(position));
  if (background) parts.push('box=1', `boxcolor=${colorArg(background)}`, `boxborderw=${Math.round(fs * 0.3)}`);
  parts.push(`enable=${escapeFilterPath(`between(t,${num(start)},${num(end)})`)}`);
  return 'drawtext=' + parts.join(':');
}

export function buildRender(timeline, files, opts = {}) {
  const { quality = 'final', fontFile, out } = opts;
  const duration = timelineDuration(timeline);
  if (!(duration > 0)) throw fail(400, 'empty_timeline');
  const fps = timeline.fps;
  const { width: W, height: H } = renderSize(timeline, quality);

  const inputs = [];
  const statements = [`color=c=black:s=${W}x${H}:r=${num(fps)}:d=${num(duration)}[base]`];
  const audioLabels = [];
  let cur = 'base';
  let n = 0;

  const fileOf = clip => {
    const f = files.get(clip.media_id);
    if (!f) throw fail(400, `missing_media: ${clip.media_id}`);
    return f;
  };
  const addInput = (clip, file, still) => {
    const len = r3(clip.out - clip.in);
    inputs.push(still
      ? ['-loop', '1', '-framerate', num(fps), '-t', num(len), '-i', file.path]
      : ['-ss', num(clip.in), '-t', num(len), '-i', file.path]);
    return { idx: inputs.length - 1, len };
  };
  const audioChain = (idx, clip, len, fadeIn, fadeOut) => {
    const chain = [`[${idx}:a]asetpts=PTS-STARTPTS`, 'aformat=sample_rates=48000:channel_layouts=stereo', `volume=${num(clip.volume ?? 1)}`];
    if (fadeIn > 0) chain.push(`afade=t=in:st=0:d=${num(Math.min(fadeIn, len))}`);
    if (fadeOut > 0) chain.push(`afade=t=out:st=${num(Math.max(0, len - fadeOut))}:d=${num(Math.min(fadeOut, len))}`);
    const ms = Math.round(clip.start * 1000);
    chain.push(`adelay=${ms}|${ms}`);
    const label = `a${audioLabels.length}`;
    statements.push(`${chain.join(',')}[${label}]`);
    audioLabels.push(label);
  };

  for (const track of timeline.tracks) {
    if (track.kind === 'video') {
      for (const clip of track.clips) {
        const file = fileOf(clip);
        if (file.kind !== 'video' && file.kind !== 'image') throw fail(400, `media_kind_mismatch: ${clip.media_id}`);
        const still = file.kind === 'image';
        const { idx, len } = addInput(clip, file, still);
        const start = clip.start;
        const end = clipEnd(clip);
        const chain = [`[${idx}:v]setpts=PTS-STARTPTS`, `fps=${num(fps)}`,
          `scale=${W}:${H}:force_original_aspect_ratio=decrease`, `pad=${W}:${H}:(ow-iw)/2:(oh-ih)/2:color=black`, 'setsar=1', 'format=yuva420p'];
        const tin = clip.transition_in;
        const tout = clip.transition_out;
        const fade = (kind, t, st) => {
          const d = num(Math.min(t.duration, len));
          chain.push(`fade=t=${kind}:st=${num(st)}:d=${d}` + (t.type === 'dissolve' ? ':alpha=1' : ''));
        };
        if (tin) fade('in', tin, 0);
        if (tout) fade('out', tout, Math.max(0, len - Math.min(tout.duration, len)));
        chain.push(`setpts=PTS+${num(start)}/TB`);
        const v = `v${n}`;
        statements.push(`${chain.join(',')}[${v}]`);
        const next = `c${n}`;
        statements.push(`[${cur}][${v}]overlay=x=0:y=0:eof_action=pass:enable=${escapeFilterPath(`between(t,${num(start)},${num(end)})`)}[${next}]`);
        cur = next;
        n++;
        if (!track.muted && file.has_audio && !still) audioChain(idx, clip, len, tin ? tin.duration : 0, tout ? tout.duration : 0);
      }
    } else if (track.kind === 'audio') {
      for (const clip of track.clips) {
        const file = fileOf(clip);
        if (file.kind !== 'audio' && file.kind !== 'video') throw fail(400, `media_kind_mismatch: ${clip.media_id}`);
        const { idx, len } = addInput(clip, file, false);
        if (!track.muted && file.has_audio !== false) audioChain(idx, clip, len, clip.fade_in || 0, clip.fade_out || 0);
      }
    }
  }

  for (const o of timeline.overlays || []) {
    const next = `c${n}`;
    if (o.type === 'fade_black' || o.type === 'fade_white') {
      const half = r3((o.end - o.start) / 2);
      const c = o.type === 'fade_black' ? 'black' : 'white';
      const f = `f${n}`;
      statements.push(`color=c=${c}:s=${W}x${H}:r=${num(fps)}:d=${num(o.end)},format=yuva420p,`
        + `fade=t=in:st=${num(o.start)}:d=${num(half)}:alpha=1,fade=t=out:st=${num(o.start + half)}:d=${num(half)}:alpha=1[${f}]`);
      statements.push(`[${cur}][${f}]overlay=x=0:y=0:eof_action=pass:enable=${escapeFilterPath(`between(t,${num(o.start)},${num(o.end)})`)}[${next}]`);
    } else {
      statements.push(`[${cur}]${drawtext(o, H, fontFile)}[${next}]`);
    }
    cur = next;
    n++;
  }

  if (timeline.captions) {
    for (const track of timeline.tracks) {
      if (track.kind !== 'dialogue') continue;
      for (const clip of track.clips) {
        if (!clip.text) continue;
        const next = `c${n}`;
        statements.push(`[${cur}]${drawtext({ text: clip.text, size: 36, color: '#ffffff', background: '#000000aa', position: 'bottom', start: clip.start, end: clip.end }, H, fontFile)}[${next}]`);
        cur = next;
        n++;
      }
    }
  }
  statements.push(`[${cur}]format=yuv420p[vout]`);

  if (audioLabels.length === 0) {
    statements.push(`anullsrc=r=48000:cl=stereo,atrim=start=0:end=${num(duration)}[aout]`);
  } else {
    const tail = `apad,atrim=start=0:end=${num(duration)}[aout]`;
    if (audioLabels.length === 1) statements.push(`[${audioLabels[0]}]${tail}`);
    else statements.push(`${audioLabels.map(l => `[${l}]`).join('')}amix=inputs=${audioLabels.length}:normalize=0:duration=longest,${tail}`);
  }

  const preview = quality === 'preview';
  const maps = ['[vout]', '[aout]'];
  const outputArgs = [
    '-map', '[vout]', '-map', '[aout]',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-preset', preview ? 'ultrafast' : 'medium', '-crf', preview ? '30' : '20',
    '-r', num(fps), '-c:a', 'aac', '-b:a', preview ? '96k' : '160k',
    '-movflags', '+faststart', '-t', num(duration), '-y', out,
  ];
  return { inputs, filter: statements.join(';\n'), maps, duration, outputArgs, width: W, height: H };
}

export function ffmpegArgs(build, scriptPath) {
  return ['-hide_banner', '-nostats', '-loglevel', 'error', '-progress', 'pipe:1',
    ...build.inputs.flat(), '-filter_complex_script', scriptPath, ...build.outputArgs];
}
