// Studio editor timeline model (pure, no I/O). Contract: logs/p6-editor-contract.md.
//   starterTimeline() -> empty version-1 timeline (v1, v2, a1, a2, d1)
//   newId(prefix) -> prefix + '_' + 8 hex
//   validateTimeline(input, { media }) -> { ok, errors, timeline }   structure only; media = Map(id -> { kind, duration, has_audio, has_video })
//   timelineDuration(t), clipEnd(clip)
//   mapWords(words, clip) -> source-time words that overlap [clip.in, clip.out], clamped and shifted onto the timeline
//   dialogueFromTranscript({ words, segments }, clip) -> DialogueClip[] (one per segment or sentence)
//   mergeDialogue(timeline, sourceClipId, dialogueClips) -> new timeline with that source clip's dialogue replaced
// Normalization: times rounded to 3 decimals, defaults filled, unknown keys dropped. No semantic judgement of the edit.
import { randomBytes } from 'node:crypto';

export const LIMITS = Object.freeze({
  maxVideoTracks: 8, maxAudioTracks: 8, maxClips: 500, maxText: 500, maxDuration: 1200,
  minSize: 16, maxSize: 3840, minFps: 1, maxFps: 60, maxImageOut: 600, durationSlack: 0.05,
  maxWordsPerClip: 1000, maxVolume: 4, maxTransition: 10, minTransition: 0.05,
});
export const OVERLAY_TYPES = ['title', 'lower_third', 'caption', 'fade_black', 'fade_white'];
export const POSITIONS = ['center', 'top', 'bottom', 'lower_left'];
export const TRANSITION_TYPES = ['fade', 'dissolve'];
const TRACK_KINDS = ['video', 'audio', 'dialogue'];
const DEFAULT_SIZE = { title: 64, lower_third: 36, caption: 32, fade_black: 64, fade_white: 64 };
const DEFAULT_POSITION = { title: 'center', lower_third: 'lower_left', caption: 'bottom', fade_black: 'center', fade_white: 'center' };
const ID = /^[A-Za-z0-9_-]{1,64}$/;
const COLOR = /^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$/;

export const r3 = n => Math.round(n * 1000) / 1000;
const isNum = v => typeof v === 'number' && Number.isFinite(v);
const isObj = v => v !== null && typeof v === 'object' && !Array.isArray(v);

export function newId(prefix) {
  return `${prefix}_${randomBytes(4).toString('hex')}`;
}

export function starterTimeline() {
  return {
    version: 1, width: 1280, height: 720, fps: 30,
    tracks: [
      { id: 'v1', kind: 'video', name: 'Video 1', muted: false, clips: [] },
      { id: 'v2', kind: 'video', name: 'Video 2', muted: false, clips: [] },
      { id: 'a1', kind: 'audio', name: 'Audio 1', muted: false, clips: [] },
      { id: 'a2', kind: 'audio', name: 'Audio 2', muted: false, clips: [] },
      { id: 'd1', kind: 'dialogue', name: 'Dialogue', muted: false, clips: [] },
    ],
    overlays: [],
    captions: false,
  };
}

/** End time (seconds, timeline) of a media clip, dialogue clip or overlay. */
export function clipEnd(clip) {
  if (isNum(clip?.end)) return r3(clip.end);
  return r3(clip.start + (clip.out - clip.in));
}

export function timelineDuration(t) {
  let max = 0;
  for (const track of t?.tracks || []) for (const c of track.clips || []) max = Math.max(max, clipEnd(c));
  for (const o of t?.overlays || []) max = Math.max(max, clipEnd(o));
  return r3(max);
}

// ---------------------------------------------------------------- validation

export function validateTimeline(input, { media } = {}) {
  const errors = [];
  const err = (where, msg) => { errors.push(where ? `${where}: ${msg}` : msg); };
  if (!isObj(input)) return { ok: false, errors: ['timeline: must be an object'], timeline: null };

  const ids = new Set();
  const claim = (where, id) => {
    if (typeof id !== 'string' || !ID.test(id)) return err(where, 'id must be 1-64 letters, digits, _ or -');
    if (ids.has(id)) return err(where, `duplicate id "${id}"`);
    ids.add(id);
  };
  const num = (where, name, v, { min = -Infinity, max = Infinity, def } = {}) => {
    if (v === undefined && def !== undefined) return def;
    if (!isNum(v)) { err(where, `${name} must be a number`); return undefined; }
    if (v < min || v > max) { err(where, `${name} must be between ${min} and ${max}`); return undefined; }
    return r3(v);
  };
  const text = (where, name, v, def = '') => {
    if (v === undefined || v === null) return def;
    if (typeof v !== 'string') { err(where, `${name} must be a string`); return def; }
    if (v.length > LIMITS.maxText) { err(where, `${name} must be at most ${LIMITS.maxText} characters`); return def; }
    return v;
  };

  if (input.version !== 1) err('version', 'must be 1');
  const dim = (name, v) => {
    if (!Number.isInteger(v) || v < LIMITS.minSize || v > LIMITS.maxSize || v % 2) { err(name, `must be an even integer from ${LIMITS.minSize} to ${LIMITS.maxSize}`); return undefined; }
    return v;
  };
  const width = dim('width', input.width);
  const height = dim('height', input.height);
  let fps = input.fps;
  if (!isNum(fps) || fps < LIMITS.minFps || fps > LIMITS.maxFps) { err('fps', `must be a number from ${LIMITS.minFps} to ${LIMITS.maxFps}`); fps = undefined; } else fps = r3(fps);

  let captions = false;
  if (input.captions !== undefined) {
    if (typeof input.captions !== 'boolean') err('captions', 'must be true or false'); else captions = input.captions;
  }

  function transition(cw, name, v) {
    if (v === undefined || v === null) return null;
    if (!isObj(v)) { err(cw, `${name} must be an object or null`); return null; }
    if (!TRANSITION_TYPES.includes(v.type)) err(cw, `${name}.type must be one of ${TRANSITION_TYPES.join(', ')}`);
    const duration = num(cw, `${name}.duration`, v.duration, { min: LIMITS.minTransition, max: LIMITS.maxTransition });
    return { type: v.type, duration };
  }

  function mediaClip(cw, c, kind) {
    claim(cw, c.id);
    const start = num(cw, 'start', c.start, { min: 0 });
    const tin = num(cw, 'in', c.in, { min: 0 });
    const tout = num(cw, 'out', c.out, { min: 0 });
    if (tin !== undefined && tout !== undefined && !(tout > tin)) err(cw, 'out must be greater than in');
    if (typeof c.media_id !== 'string' || !c.media_id) err(cw, 'media_id must be a string');
    else if (media) {
      const item = media.get(c.media_id);
      if (!item) err(cw, `media "${c.media_id}" not found`);
      else {
        const okKinds = kind === 'video' ? ['video', 'image'] : ['audio', 'video'];
        if (!okKinds.includes(item.kind)) err(cw, `a ${item.kind} item cannot go on a ${kind} track`);
        if (tout !== undefined) {
          if (item.kind === 'image') { if (tout > LIMITS.maxImageOut) err(cw, `out must be at most ${LIMITS.maxImageOut} for images`); }
          else if (isNum(item.duration) && item.duration > 0 && tout > item.duration + LIMITS.durationSlack) err(cw, `out exceeds the media duration (${r3(item.duration)} s)`);
        }
      }
    }
    const volume = num(cw, 'volume', c.volume, { min: 0, max: LIMITS.maxVolume, def: 1 });
    const clean = { id: c.id, media_id: c.media_id, start, in: tin, out: tout, volume };
    if (kind === 'video') {
      clean.transition_in = transition(cw, 'transition_in', c.transition_in);
      clean.transition_out = transition(cw, 'transition_out', c.transition_out);
    } else {
      clean.fade_in = num(cw, 'fade_in', c.fade_in, { min: 0, max: LIMITS.maxDuration, def: 0 });
      clean.fade_out = num(cw, 'fade_out', c.fade_out, { min: 0, max: LIMITS.maxDuration, def: 0 });
    }
    return clean;
  }

  function dialogueClip(cw, c) {
    claim(cw, c.id);
    const start = num(cw, 'start', c.start, { min: 0 });
    const end = num(cw, 'end', c.end, { min: 0 });
    if (start !== undefined && end !== undefined && !(end > start)) err(cw, 'end must be greater than start');
    const txt = text(cw, 'text', c.text);
    let source = null;
    if (c.source_clip !== undefined && c.source_clip !== null) {
      if (typeof c.source_clip !== 'string') err(cw, 'source_clip must be a string or null'); else source = c.source_clip;
    }
    const words = [];
    if (c.words !== undefined) {
      if (!Array.isArray(c.words)) err(cw, 'words must be an array');
      else if (c.words.length > LIMITS.maxWordsPerClip) err(cw, `words must have at most ${LIMITS.maxWordsPerClip} entries`);
      else c.words.forEach((w, wi) => {
        const ww = `${cw}.words[${wi}]`;
        if (!isObj(w)) return err(ww, 'must be an object');
        const wt = text(ww, 'text', w.text);
        const ws = num(ww, 'start', w.start, { min: 0 });
        const we = num(ww, 'end', w.end, { min: 0 });
        if (ws !== undefined && we !== undefined && we < ws) err(ww, 'end must not be before start');
        words.push({ text: wt, start: ws, end: we });
      });
    }
    return { id: c.id, start, end, text: txt, source_clip: source, words };
  }

  const tracks = [];
  let clipCount = 0;
  const counts = { video: 0, audio: 0, dialogue: 0 };
  if (!Array.isArray(input.tracks)) err('tracks', 'must be an array');
  else input.tracks.forEach((tr, ti) => {
    const tw = `tracks[${ti}]`;
    if (!isObj(tr)) return err(tw, 'must be an object');
    claim(tw, tr.id);
    if (!TRACK_KINDS.includes(tr.kind)) return err(tw, `kind must be one of ${TRACK_KINDS.join(', ')}`);
    counts[tr.kind]++;
    if (tr.muted !== undefined && typeof tr.muted !== 'boolean') err(tw, 'muted must be true or false');
    const name = typeof tr.name === 'string' && tr.name ? tr.name.slice(0, 80) : String(tr.id);
    const out = { id: tr.id, kind: tr.kind, name, muted: tr.muted === true, clips: [] };
    if (!Array.isArray(tr.clips)) err(tw, 'clips must be an array');
    else tr.clips.forEach((c, ci) => {
      clipCount++;
      const cw = `${tw}.clips[${ci}]`;
      if (!isObj(c)) return err(cw, 'must be an object');
      out.clips.push(tr.kind === 'dialogue' ? dialogueClip(cw, c) : mediaClip(cw, c, tr.kind));
    });
    tracks.push(out);
  });
  if (counts.video > LIMITS.maxVideoTracks) err('tracks', `at most ${LIMITS.maxVideoTracks} video tracks`);
  if (counts.audio > LIMITS.maxAudioTracks) err('tracks', `at most ${LIMITS.maxAudioTracks} audio tracks`);
  if (counts.dialogue > 1) err('tracks', 'at most 1 dialogue track');
  if (clipCount > LIMITS.maxClips) err('tracks', `at most ${LIMITS.maxClips} clips`);

  const overlays = [];
  if (input.overlays !== undefined) {
    if (!Array.isArray(input.overlays)) err('overlays', 'must be an array');
    else input.overlays.forEach((o, oi) => {
      const ow = `overlays[${oi}]`;
      if (!isObj(o)) return err(ow, 'must be an object');
      claim(ow, o.id);
      if (!OVERLAY_TYPES.includes(o.type)) return err(ow, `type must be one of ${OVERLAY_TYPES.join(', ')}`);
      const start = num(ow, 'start', o.start, { min: 0 });
      const end = num(ow, 'end', o.end, { min: 0 });
      if (start !== undefined && end !== undefined && !(end > start)) err(ow, 'end must be greater than start');
      const txt = text(ow, 'text', o.text);
      let position = DEFAULT_POSITION[o.type];
      if (o.position !== undefined) { if (POSITIONS.includes(o.position)) position = o.position; else err(ow, `position must be one of ${POSITIONS.join(', ')}`); }
      const size = num(ow, 'size', o.size, { min: 8, max: 400, def: DEFAULT_SIZE[o.type] });
      let color = '#ffffff';
      if (o.color !== undefined) { if (typeof o.color === 'string' && COLOR.test(o.color)) color = o.color.toLowerCase(); else err(ow, 'color must look like #rrggbb or #rrggbbaa'); }
      let background = null;
      if (o.background !== undefined && o.background !== null) { if (typeof o.background === 'string' && COLOR.test(o.background)) background = o.background.toLowerCase(); else err(ow, 'background must be null or look like #rrggbb or #rrggbbaa'); }
      overlays.push({ id: o.id, type: o.type, text: txt, start, end, position, size, color, background });
    });
  }

  const timeline = { version: 1, width, height, fps, tracks, overlays, captions };
  if (!errors.length && timelineDuration(timeline) > LIMITS.maxDuration) err('timeline', `total length must be at most ${LIMITS.maxDuration} s`);
  return errors.length ? { ok: false, errors, timeline: null } : { ok: true, errors: [], timeline };
}

// ---------------------------------------------------------------- transcript mapping

/** Source words that overlap [clip.in, clip.out], clamped to it and shifted to timeline time. */
export function mapWords(words, clip) {
  const out = [];
  for (const w of words || []) {
    if (!isNum(w?.start) || !isNum(w?.end)) continue;
    const overlaps = w.end > clip.in && w.start < clip.out;
    const point = w.start === w.end && w.start >= clip.in && w.start <= clip.out;
    if (!overlaps && !point) continue;
    const s = Math.max(w.start, clip.in);
    const e = Math.min(w.end, clip.out);
    out.push({ text: w.text, start: r3(clip.start + (s - clip.in)), end: r3(clip.start + (e - clip.in)) });
  }
  return out;
}

const SENTENCE_END = /[.?!]["')\]]*$/;
const SENTENCE_GAP = 0.8;

function segmentsFromWords(words) {
  const segs = [];
  let cur = [];
  const flush = () => {
    if (cur.length) segs.push({ start: cur[0].start, end: cur[cur.length - 1].end, text: cur.map(w => w.text).join(' ').trim() });
    cur = [];
  };
  words.forEach((w, i) => {
    cur.push(w);
    const next = words[i + 1];
    if (SENTENCE_END.test(String(w.text).trim()) || (next && next.start - w.end > SENTENCE_GAP)) flush();
  });
  flush();
  return segs;
}

export function dialogueFromTranscript({ words, segments } = {}, clip) {
  const all = (words || []).filter(w => isNum(w?.start) && isNum(w?.end));
  const segs = Array.isArray(segments) && segments.length
    ? segments.filter(s => isNum(s?.start) && isNum(s?.end))
    : segmentsFromWords(all);
  const out = [];
  for (const seg of segs) {
    if (!all.length) {
      // Segment without word timings: keep its own span, clamped to the clip.
      const s = Math.max(seg.start, clip.in);
      const e = Math.min(seg.end, clip.out);
      const t = String(seg.text || '').trim();
      if (!(e > s) || !t) continue;
      out.push({ id: newId('c'), start: r3(clip.start + s - clip.in), end: r3(clip.start + e - clip.in), text: t, source_clip: clip.id, words: [] });
      continue;
    }
    const inSeg = all.filter(w => {
      const mid = (w.start + w.end) / 2;
      return mid >= seg.start && mid < seg.end + 1e-6;
    });
    const kept = mapWords(inSeg, clip);
    if (!kept.length) continue;
    const wholeInside = seg.start >= clip.in && seg.end <= clip.out;
    const segText = typeof seg.text === 'string' ? seg.text.trim() : '';
    out.push({
      id: newId('c'),
      start: kept[0].start,
      end: kept[kept.length - 1].end,
      text: wholeInside && segText ? segText : kept.map(w => w.text).join(' ').trim(),
      source_clip: clip.id,
      words: kept,
    });
  }
  return out;
}

export function mergeDialogue(timeline, sourceClipId, dialogueClips) {
  const t = JSON.parse(JSON.stringify(timeline));
  let track = t.tracks.find(tr => tr.kind === 'dialogue');
  if (!track) {
    const taken = new Set(t.tracks.map(tr => tr.id));
    let id = 'd1';
    for (let i = 2; taken.has(id); i++) id = `d${i}`;
    track = { id, kind: 'dialogue', name: 'Dialogue', muted: false, clips: [] };
    t.tracks.push(track);
  }
  const kept = track.clips.filter(c => c.source_clip !== sourceClipId);
  track.clips = [...kept, ...JSON.parse(JSON.stringify(dialogueClips || []))].sort((a, b) => a.start - b.start);
  return t;
}
