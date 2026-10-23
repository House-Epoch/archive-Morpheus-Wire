// Pure timeline helpers for the video editor: ids, lengths, adding, splitting, snapping.
import type { Clip, DialogueClip, MediaItem, Overlay, OverlayType, Timeline, Track } from './editor-api';

export const MIN_LEN = 0.1;
export const IMAGE_MAX = 600;
export const IMAGE_DEFAULT = 4;
export const MAX_TRACKS = 8;

export const r3 = (n: number) => Math.round(n * 1000) / 1000;
export const uid = (prefix: string) => prefix + '_' + Math.random().toString(16).slice(2, 10);
export const clipLen = (c: Clip) => c.out - c.in;
export const clipEnd = (c: Clip) => c.start + clipLen(c);

export function fmt(sec: number): string {
  if (!isFinite(sec) || sec < 0) sec = 0;
  const m = Math.floor(sec / 60);
  const s = sec - m * 60;
  return m + ':' + (s < 10 ? '0' : '') + s.toFixed(1);
}

/** Player clock: 0:03 (whole seconds, rounded down). */
export function fmtClock(sec: number): string {
  if (!isFinite(sec) || sec < 0) sec = 0;
  const t = Math.floor(sec + 1e-6);
  return Math.floor(t / 60) + ':' + String(t % 60).padStart(2, '0');
}

/** Short length for lists: 8s, 1m 05s. */
export function fmtDur(sec: number): string {
  if (!isFinite(sec) || sec <= 0) return '';
  const t = Math.max(1, Math.round(sec));
  return t < 60 ? t + 's' : Math.floor(t / 60) + 'm ' + String(t % 60).padStart(2, '0') + 's';
}

/** Opacity of a fade overlay at time t: 0 -> 1 over the first half, 1 -> 0 over the second (as the render does). */
export function fadeOpacity(o: { start: number; end: number }, t: number): number {
  const len = o.end - o.start;
  if (!(len > 0)) return 0;
  const p = Math.min(1, Math.max(0, (t - o.start) / len));
  return p < 0.5 ? p * 2 : (1 - p) * 2;
}

export function timelineEnd(t: Timeline): number {
  let end = 0;
  for (const tr of t.tracks) {
    if (tr.kind === 'dialogue') for (const c of tr.clips) end = Math.max(end, c.end);
    else for (const c of tr.clips) end = Math.max(end, clipEnd(c));
  }
  for (const o of t.overlays) end = Math.max(end, o.end);
  return end;
}

export const videoTracks = (t: Timeline) => t.tracks.filter((x): x is Extract<Track, { kind: 'video' | 'audio' }> => x.kind === 'video');
export const audioTracks = (t: Timeline) => t.tracks.filter((x): x is Extract<Track, { kind: 'video' | 'audio' }> => x.kind === 'audio');
export const dialogueTrack = (t: Timeline) => t.tracks.find((x): x is Extract<Track, { kind: 'dialogue' }> => x.kind === 'dialogue');

/** The tracks a library item can be added to. */
export function compatibleTracks(t: Timeline, item: MediaItem) {
  if (item.kind === 'audio') return audioTracks(t);
  if (item.kind === 'image') return videoTracks(t);
  return [...videoTracks(t), ...(item.has_audio ? audioTracks(t) : [])];
}

/** The longest a clip's out point may be: the media's length, or 600 s for stills. */
export function maxOut(item: MediaItem | undefined): number {
  if (!item) return Infinity;
  if (item.kind === 'image') return IMAGE_MAX;
  return item.duration > 0 ? item.duration : Infinity;
}

export function findClip(t: Timeline, id: string): { track: Extract<Track, { kind: 'video' | 'audio' }>; clip: Clip } | null {
  for (const tr of t.tracks) {
    if (tr.kind === 'dialogue') continue;
    const clip = tr.clips.find(c => c.id === id);
    if (clip) return { track: tr, clip };
  }
  return null;
}

export function addClip(t: Timeline, trackId: string, item: MediaItem): { timeline: Timeline; clipId: string } {
  const clipId = uid('c');
  const len = item.kind === 'image' || !(item.duration > 0) ? IMAGE_DEFAULT : item.duration;
  const tracks = t.tracks.map(tr => {
    if (tr.id !== trackId || tr.kind === 'dialogue') return tr;
    const start = tr.clips.reduce((m, c) => Math.max(m, clipEnd(c)), 0);
    const clip: Clip = { id: clipId, media_id: item.id, start: r3(start), in: 0, out: r3(len), volume: 1, ...(tr.kind === 'video' ? { transition_in: null, transition_out: null } : { fade_in: 0, fade_out: 0 }) };
    return { ...tr, clips: [...tr.clips, clip] };
  });
  return { timeline: { ...t, tracks }, clipId };
}

export function splitClip(t: Timeline, id: string, at: number): { timeline: Timeline; ok: boolean } {
  const f = findClip(t, id);
  if (!f || at <= f.clip.start + MIN_LEN / 2 || at >= clipEnd(f.clip) - MIN_LEN / 2) return { timeline: t, ok: false };
  const cut = r3(f.clip.in + (at - f.clip.start));
  const first: Clip = { ...f.clip, out: cut, transition_out: f.clip.transition_out === undefined ? undefined : null };
  const second: Clip = { ...f.clip, id: uid('c'), start: r3(at), in: cut, transition_in: f.clip.transition_in === undefined ? undefined : null };
  const tracks = t.tracks.map(tr => tr.id === f.track.id && tr.kind !== 'dialogue' ? { ...tr, clips: tr.clips.flatMap(c => c.id === id ? [first, second] : [c]) } : tr);
  return { timeline: { ...t, tracks }, ok: true };
}

export function removeItem(t: Timeline, id: string): Timeline {
  return {
    ...t,
    overlays: t.overlays.filter(o => o.id !== id),
    tracks: t.tracks.map(tr => tr.kind === 'dialogue' ? { ...tr, clips: tr.clips.filter(c => c.id !== id) } : { ...tr, clips: tr.clips.filter(c => c.id !== id) }) as Track[],
  };
}

export function addTrack(t: Timeline, kind: 'video' | 'audio'): Timeline | null {
  const same = t.tracks.filter(x => x.kind === kind);
  if (same.length >= MAX_TRACKS) return null;
  const letter = kind === 'video' ? 'v' : 'a';
  let n = 1;
  while (t.tracks.some(x => x.id === letter + n)) n++;
  const track: Track = { id: letter + n, kind, name: (kind === 'video' ? 'Video ' : 'Audio ') + n, muted: false, clips: [] };
  let at = -1;
  t.tracks.forEach((x, i) => { if (x.kind === kind) at = i; });
  if (at < 0) at = kind === 'video' ? -1 : t.tracks.findIndex(x => x.kind === 'dialogue') - 1;
  const tracks = [...t.tracks];
  tracks.splice(at + 1, 0, track);
  return { ...t, tracks };
}

const OVERLAY_DEFAULTS: Record<OverlayType, Omit<Overlay, 'id' | 'start' | 'end'>> = {
  title: { type: 'title', text: 'Title', position: 'center', size: 64, color: '#ffffff', background: null },
  lower_third: { type: 'lower_third', text: 'Name', position: 'lower_left', size: 40, color: '#ffffff', background: '#00000099' },
  caption: { type: 'caption', text: 'Caption', position: 'bottom', size: 36, color: '#ffffff', background: '#00000099' },
  fade_black: { type: 'fade_black', text: '', position: 'center', size: 64, color: '#000000', background: null },
  fade_white: { type: 'fade_white', text: '', position: 'center', size: 64, color: '#ffffff', background: null },
};

export function newOverlay(type: OverlayType, at: number): Overlay {
  return { id: uid('o'), start: r3(at), end: r3(at + 3), ...OVERLAY_DEFAULTS[type] };
}

export function mergeDialogue(t: Timeline, sourceClip: string, incoming: DialogueClip[]): Timeline {
  const tracks = t.tracks.map(tr => {
    if (tr.kind !== 'dialogue') return tr;
    const kept = tr.clips.filter(c => c.source_clip !== sourceClip);
    return { ...tr, clips: [...kept, ...incoming].sort((a, b) => a.start - b.start) };
  });
  return { ...t, tracks };
}

/** Snaps a time to the 0.1 s grid, or to a nearby edge or the playhead (within `reach` seconds). */
export function snap(time: number, points: number[], reach: number): { t: number; hit: boolean } {
  let best = time;
  let dist = reach;
  let hit = false;
  for (const p of points) {
    const d = Math.abs(p - time);
    if (d <= dist) { best = p; dist = d; hit = true; }
  }
  return hit ? { t: r3(best), hit } : { t: r3(Math.round(time * 10) / 10), hit };
}

export function snapPoints(t: Timeline, skip: string, playhead: number): number[] {
  const pts = [0, playhead];
  for (const tr of t.tracks) {
    if (tr.kind === 'dialogue') continue;
    for (const c of tr.clips) if (c.id !== skip) pts.push(c.start, clipEnd(c));
  }
  for (const o of t.overlays) if (o.id !== skip) pts.push(o.start, o.end);
  return pts;
}

/** A file name without its trailing extension (2-5 letters or digits), for display. */
export function displayName(name: string): string {
  return name.replace(/\.[A-Za-z0-9]{2,5}$/, '');
}
