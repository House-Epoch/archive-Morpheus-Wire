import type { VideoPlaybackMode } from '../types';
import type { VideoClipSegment } from './videoClipSegments';

export interface PlaybackPreferences {
  mode: VideoPlaybackMode;
  repeat: boolean;
}

export type ClipEndDecision =
  | { kind: 'repeat' }
  | { kind: 'advance'; index: number }
  | { kind: 'wait'; index: number }
  | { kind: 'stop' };

/**
 * What the player does when the clip at `index` finishes.
 *
 * Timeline order is authoritative: play-through advances to the next clip in
 * the timeline, never to "the next clip that happens to have media". A next
 * clip that is still rendering makes the player wait for it, so a sequence
 * never silently skips a shot. Repeat replays the current clip in either mode.
 */
export function decideAfterClipEnds(
  segments: readonly VideoClipSegment[],
  index: number,
  prefs: PlaybackPreferences,
): ClipEndDecision {
  if (prefs.repeat) {
    return { kind: 'repeat' };
  }
  if (prefs.mode !== 'playthrough' || index < 0) {
    return { kind: 'stop' };
  }
  const next = index + 1;
  if (next >= segments.length) {
    return { kind: 'stop' };
  }
  return segments[next].videoUrl ? { kind: 'advance', index: next } : { kind: 'wait', index: next };
}

/** Index of the nearest clip with media in `direction`, or -1 when none. */
export function nextPlayableIndex(
  segments: readonly VideoClipSegment[],
  from: number,
  direction: -1 | 1,
): number {
  let cursor = from + direction;
  while (cursor >= 0 && cursor < segments.length) {
    if (segments[cursor].videoUrl) {
      return cursor;
    }
    cursor += direction;
  }
  return -1;
}

/** Index of the first clip with media, or -1. */
export function firstPlayableIndex(segments: readonly VideoClipSegment[]): number {
  return nextPlayableIndex(segments, -1, 1);
}

export interface SequenceProgress {
  totalSeconds: number;
  elapsedSeconds: number;
  /** 0..1 across the whole sequence. */
  percent: number;
  /** 0..1 inside the active clip. */
  clipPercent: number;
  /** Start offset of every clip, in seconds, in timeline order. */
  offsets: number[];
}

function clipSeconds(segment: VideoClipSegment): number {
  return Math.max(0, Number.isFinite(segment.duration) ? segment.duration : 0);
}

/**
 * Editor-style progress across the sequence. The active clip's real media time
 * drives the playhead; other clips contribute their authored durations, so
 * the bar stays proportional even while some clips are still rendering.
 */
export function sequenceProgress(
  segments: readonly VideoClipSegment[],
  activeIndex: number,
  currentTime: number,
  activeDuration?: number,
): SequenceProgress {
  const offsets: number[] = [];
  let total = 0;
  segments.forEach((segment, index) => {
    offsets.push(total);
    const seconds = index === activeIndex && Number.isFinite(activeDuration) && (activeDuration ?? 0) > 0
      ? (activeDuration as number)
      : clipSeconds(segment);
    total += seconds;
  });
  if (activeIndex < 0 || activeIndex >= segments.length) {
    return { totalSeconds: total, elapsedSeconds: 0, percent: 0, clipPercent: 0, offsets };
  }
  const activeSeconds = Number.isFinite(activeDuration) && (activeDuration ?? 0) > 0
    ? (activeDuration as number)
    : clipSeconds(segments[activeIndex]);
  const within = Math.max(0, Math.min(activeSeconds, Number.isFinite(currentTime) ? currentTime : 0));
  const elapsed = offsets[activeIndex] + within;
  return {
    totalSeconds: total,
    elapsedSeconds: elapsed,
    percent: total > 0 ? Math.max(0, Math.min(1, elapsed / total)) : 0,
    clipPercent: activeSeconds > 0 ? Math.max(0, Math.min(1, within / activeSeconds)) : 0,
    offsets,
  };
}

/** `m:ss` for transport clocks; never NaN. */
export function formatClock(seconds: number): string {
  const safe = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0;
  const minutes = Math.floor(safe / 60);
  const rest = safe % 60;
  return `${minutes}:${rest.toString().padStart(2, '0')}`;
}

export function playbackModeLabel(mode: VideoPlaybackMode, repeat: boolean): string {
  if (repeat) {
    return 'Repeating clip';
  }
  return mode === 'playthrough' ? 'Playing through' : 'Single clip';
}
