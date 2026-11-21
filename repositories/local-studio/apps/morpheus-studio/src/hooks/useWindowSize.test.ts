/** @vitest-environment jsdom */
import { afterEach, describe, expect, it } from 'vitest';
import { renderHook } from '@testing-library/react';

import { useWindowSize } from './useWindowSize';

// The studio picks its whole layout from these flags: ProjectWorkspace renders
// MobileDetailView + MobileAgentChat when isMobile, and the desktop two-pane
// grid otherwise. Getting the FIRST render wrong is not a flicker — on a phone
// there is no later resize to correct it, so the desktop layout is what the
// user keeps.

function setViewport(width: number, height: number) {
  Object.defineProperty(window, 'innerWidth', { value: width, configurable: true, writable: true });
  Object.defineProperty(window, 'innerHeight', { value: height, configurable: true, writable: true });
}

const ORIGINAL_WIDTH = window.innerWidth;
const ORIGINAL_HEIGHT = window.innerHeight;

afterEach(() => {
  setViewport(ORIGINAL_WIDTH, ORIGINAL_HEIGHT);
});

describe('useWindowSize', () => {
  it('reports a phone as mobile on the very first render', () => {
    setViewport(390, 844);

    const { result } = renderHook(() => useWindowSize());

    expect(result.current).toMatchObject({
      width: 390,
      isMobile: true,
      isTablet: false,
      isDesktop: false,
    });
  });

  it('reports a tablet as tablet on the very first render', () => {
    setViewport(820, 1180);

    const { result } = renderHook(() => useWindowSize());

    expect(result.current).toMatchObject({ isMobile: false, isTablet: true, isDesktop: false });
  });

  it('reports a laptop as desktop on the very first render', () => {
    setViewport(1512, 760);

    const { result } = renderHook(() => useWindowSize());

    expect(result.current).toMatchObject({ isMobile: false, isTablet: false, isDesktop: true });
  });

  it('never leaves the flags disagreeing with the width it reports', () => {
    // The original bug: the seed carried a real width with hard-coded desktop
    // flags, and the mount-time measure() skipped its own correction because
    // the dimensions already matched.
    for (const width of [320, 390, 767, 768, 1023, 1024, 1440]) {
      setViewport(width, 800);
      const { result, unmount } = renderHook(() => useWindowSize());
      const s = result.current;

      expect(s.isMobile).toBe(s.width < 768);
      expect(s.isTablet).toBe(s.width >= 768 && s.width < 1024);
      expect(s.isDesktop).toBe(s.width >= 1024);
      expect([s.isMobile, s.isTablet, s.isDesktop].filter(Boolean)).toHaveLength(1);
      unmount();
    }
  });
});
