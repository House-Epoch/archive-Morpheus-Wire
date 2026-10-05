import { describe, it, expect } from 'vitest';
import { resolveEffectiveBeatFrameSets, areTimelineFramesReady } from './beatFrameSets';
import type { BeatFrameSet, TimelineFrame } from '../types';

describe('beatFrameSets', () => {
  it('returns existing beatFrameSets when already provided', () => {
    const existing: BeatFrameSet[] = [
      {
        beatId: 'beat_1',
        sequence: 1,
        frameIds: ['f1'],
        frames: [],
        selectedFrameId: 'f1',
        expectedFrameCount: 1,
        readyFrameCount: 1,
        boardApproved: true,
        ready: true,
      },
    ];
    const result = resolveEffectiveBeatFrameSets(existing, []);
    expect(result).toBe(existing);
    expect(areTimelineFramesReady(existing, [])).toBe(true);
  });

  it('resolves effective beat frame sets from timelineFrames when beatFrameSets is empty', () => {
    const frames: TimelineFrame[] = [
      {
        id: 'f1',
        sequence: 1,
        status: 'complete',
        imageUrl: 'https://example.com/f1.png',
        sceneId: 'scene_1',
      },
      {
        id: 'f2',
        sequence: 2,
        status: 'complete',
        imageUrl: 'https://example.com/f2.png',
        sceneId: 'scene_1',
      },
    ];

    const result = resolveEffectiveBeatFrameSets([], frames);
    expect(result.length).toBe(1);
    expect(result[0].frames.length).toBe(2);
    expect(result[0].ready).toBe(true);
    expect(result[0].selectedFrameId).toBe('f1');
    expect(areTimelineFramesReady([], frames)).toBe(true);
  });

  it('marks ready as false if any frame in a beat is incomplete', () => {
    const frames: TimelineFrame[] = [
      {
        id: 'f1',
        sequence: 1,
        status: 'complete',
        imageUrl: 'https://example.com/f1.png',
        sceneId: 'scene_1',
      },
      {
        id: 'f2',
        sequence: 2,
        status: 'generating',
        imageUrl: undefined,
        sceneId: 'scene_1',
      },
    ];

    const result = resolveEffectiveBeatFrameSets([], frames);
    expect(result.length).toBe(1);
    expect(result[0].ready).toBe(false);
    expect(areTimelineFramesReady([], frames)).toBe(false);
  });

  it('considers comic projects always ready for timeline gate', () => {
    expect(areTimelineFramesReady([], [], true)).toBe(true);
  });
});
