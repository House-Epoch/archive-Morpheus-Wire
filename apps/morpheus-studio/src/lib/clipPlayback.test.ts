import { describe, expect, it } from 'vitest';

import {
  decideAfterClipEnds,
  firstPlayableIndex,
  formatClock,
  nextPlayableIndex,
  playbackModeLabel,
  sequenceProgress,
} from './clipPlayback';
import type { VideoClipSegment } from './videoClipSegments';
import type { TimelineFrame } from '../types';

function frame(id: string, sequence: number): TimelineFrame {
  return { id, sequence } as TimelineFrame;
}

function segment(id: string, index: number, duration: number, videoUrl = ''): VideoClipSegment {
  const anchor = frame(`frame_${id}`, index + 1);
  return {
    id,
    frames: [anchor],
    anchor,
    frameIds: [anchor.id],
    startIndex: index,
    endIndex: index,
    startSequence: index + 1,
    endSequence: index + 1,
    span: 1,
    duration,
    videoUrl,
    status: videoUrl ? 'ready' : 'queued',
    shape: 'single',
  };
}

const READY = [
  segment('a', 0, 4, 'https://cdn.example/a.mp4'),
  segment('b', 1, 6, 'https://cdn.example/b.mp4'),
  segment('c', 2, 2, 'https://cdn.example/c.mp4'),
];

describe('decideAfterClipEnds', () => {
  it('advances to the next clip in timeline order while playing through', () => {
    expect(decideAfterClipEnds(READY, 0, { mode: 'playthrough', repeat: false })).toEqual({ kind: 'advance', index: 1 });
  });

  it('stops at the end of the sequence', () => {
    expect(decideAfterClipEnds(READY, 2, { mode: 'playthrough', repeat: false })).toEqual({ kind: 'stop' });
  });

  it('stops after one clip in single mode', () => {
    expect(decideAfterClipEnds(READY, 0, { mode: 'single', repeat: false })).toEqual({ kind: 'stop' });
  });

  it('repeats the current clip in either mode', () => {
    expect(decideAfterClipEnds(READY, 1, { mode: 'single', repeat: true })).toEqual({ kind: 'repeat' });
    expect(decideAfterClipEnds(READY, 1, { mode: 'playthrough', repeat: true })).toEqual({ kind: 'repeat' });
  });

  it('waits for a next clip that is still rendering instead of skipping it', () => {
    const pending = [READY[0], segment('b', 1, 6), READY[2]];
    expect(decideAfterClipEnds(pending, 0, { mode: 'playthrough', repeat: false })).toEqual({ kind: 'wait', index: 1 });
  });

  it('treats an unknown active clip as stopped', () => {
    expect(decideAfterClipEnds(READY, -1, { mode: 'playthrough', repeat: false })).toEqual({ kind: 'stop' });
  });
});

describe('nextPlayableIndex', () => {
  it('skips clips without media in both directions', () => {
    const mixed = [READY[0], segment('b', 1, 6), READY[2]];
    expect(nextPlayableIndex(mixed, 0, 1)).toBe(2);
    expect(nextPlayableIndex(mixed, 2, -1)).toBe(0);
    expect(nextPlayableIndex(mixed, 2, 1)).toBe(-1);
    expect(firstPlayableIndex([segment('z', 0, 3), ...mixed])).toBe(1);
  });
});

describe('sequenceProgress', () => {
  it('positions the playhead by authored durations plus real media time', () => {
    const progress = sequenceProgress(READY, 1, 3);
    expect(progress.totalSeconds).toBe(12);
    expect(progress.offsets).toEqual([0, 4, 10]);
    expect(progress.elapsedSeconds).toBe(7);
    expect(progress.percent).toBeCloseTo(7 / 12);
    expect(progress.clipPercent).toBeCloseTo(0.5);
  });

  it('prefers the active clip media duration when known', () => {
    const progress = sequenceProgress(READY, 0, 2, 8);
    expect(progress.totalSeconds).toBe(16);
    expect(progress.clipPercent).toBeCloseTo(0.25);
  });

  it('clamps out-of-range time and handles no active clip', () => {
    expect(sequenceProgress(READY, 2, 99).percent).toBe(1);
    expect(sequenceProgress(READY, -1, 5)).toMatchObject({ elapsedSeconds: 0, percent: 0, clipPercent: 0 });
  });
});

describe('labels', () => {
  it('formats clocks without NaN', () => {
    expect(formatClock(0)).toBe('0:00');
    expect(formatClock(65.9)).toBe('1:05');
    expect(formatClock(Number.NaN)).toBe('0:00');
  });

  it('names the mode', () => {
    expect(playbackModeLabel('playthrough', false)).toBe('Playing through');
    expect(playbackModeLabel('single', false)).toBe('Single clip');
    expect(playbackModeLabel('single', true)).toBe('Repeating clip');
  });
});
