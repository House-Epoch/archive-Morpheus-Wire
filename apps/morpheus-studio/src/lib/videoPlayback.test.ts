import { describe, expect, it } from 'vitest';

import {
  CLIP_HANDOFF_LEAD_SECONDS,
  nextPlaybackIndex,
  remainingClipTime,
  shouldHandoffToNextClip,
} from './videoPlayback';

describe('videoPlayback', () => {
  it('hands off before the current clip reports ended', () => {
    expect(shouldHandoffToNextClip(4.9, 5, 0.12)).toBe(true);
    expect(shouldHandoffToNextClip(4.7, 5, 0.12)).toBe(false);
    expect(remainingClipTime(4.95, 5)).toBeCloseTo(0.05);
    expect(CLIP_HANDOFF_LEAD_SECONDS).toBeGreaterThan(0);
  });

  it('advances one clip at a time and stops at the last', () => {
    expect(nextPlaybackIndex(0, 2)).toBe(1);
    expect(nextPlaybackIndex(1, 2)).toBeNull();
    expect(nextPlaybackIndex(-1, 2)).toBeNull();
  });

  it('ignores incomplete media timing', () => {
    expect(shouldHandoffToNextClip(0, Number.NaN)).toBe(false);
    expect(remainingClipTime(1, 0)).toBe(Number.POSITIVE_INFINITY);
  });
});
