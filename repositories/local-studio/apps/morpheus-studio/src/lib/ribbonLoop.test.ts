/** @vitest-environment jsdom */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  RIBBON_MAX_STEP_S,
  RIBBON_PERIOD_S,
  RIBBON_WATCHDOG_MS,
  ribbonDeltaSeconds,
  startImmortalRaf,
  stepRibbonClock,
  wrapRibbonClock,
} from './ribbonLoop';

describe('ribbon clock', () => {
  it('wraps onto one rotation so the loop is a true cycle', () => {
    expect(wrapRibbonClock(0)).toBe(0);
    expect(wrapRibbonClock(RIBBON_PERIOD_S)).toBe(0);
    expect(wrapRibbonClock(RIBBON_PERIOD_S * 3)).toBeCloseTo(0, 10);
    expect(wrapRibbonClock(-0.25)).toBeCloseTo(RIBBON_PERIOD_S - 0.25, 10);
  });

  it('steps without drifting off the period', () => {
    let clock = 0;
    for (let i = 0; i < 500; i++) {
      clock = stepRibbonClock(clock, 0.04);
    }
    expect(clock).toBeGreaterThanOrEqual(0);
    expect(clock).toBeLessThan(RIBBON_PERIOD_S);
  });

  it('caps a background-tab gap so resume does not teleport', () => {
    expect(ribbonDeltaSeconds(10_000, 0)).toBe(RIBBON_MAX_STEP_S);
    expect(ribbonDeltaSeconds(1040, 1000)).toBeCloseTo(0.04, 8);
    expect(ribbonDeltaSeconds(900, 1000)).toBe(0);
  });
});

describe('startImmortalRaf', () => {
  let nextId = 1;
  const pending = new Map<number, (now: number) => void>();

  function stubRaf() {
    nextId = 1;
    pending.clear();
    vi.stubGlobal(
      'requestAnimationFrame',
      vi.fn((cb: (now: number) => void) => {
        const id = nextId++;
        pending.set(id, cb);
        return id;
      }),
    );
    vi.stubGlobal(
      'cancelAnimationFrame',
      vi.fn((id: number) => {
        pending.delete(id);
      }),
    );
  }

  function flush(now: number) {
    const queued = [...pending.entries()];
    pending.clear();
    for (const [, cb] of queued) cb(now);
  }

  beforeEach(() => {
    stubRaf();
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
  });

  it('keeps scheduling frames after a hidden tab comes back', () => {
    const ticks: number[] = [];
    const stop = startImmortalRaf((_now, dt) => {
      ticks.push(dt);
    });

    flush(1000);
    expect(ticks.length).toBe(1);

    Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
    flush(1600);
    const hiddenCount = ticks.length;

    Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
    document.dispatchEvent(new Event('visibilitychange'));
    flush(1610);
    expect(ticks.length).toBeGreaterThan(hiddenCount);

    stop();
  });

  it('re-kicks the loop if rAF silently dies', () => {
    vi.useFakeTimers();
    stubRaf();
    let fakeNow = 1000;
    vi.spyOn(performance, 'now').mockImplementation(() => fakeNow);

    const ticks: number[] = [];
    const stop = startImmortalRaf(() => {
      ticks.push(1);
    });

    flush(fakeNow);
    expect(ticks.length).toBe(1);

    pending.clear();
    fakeNow += RIBBON_WATCHDOG_MS;
    vi.advanceTimersByTime(RIBBON_WATCHDOG_MS);
    flush(fakeNow);
    expect(ticks.length).toBeGreaterThan(1);

    stop();
  });
});
