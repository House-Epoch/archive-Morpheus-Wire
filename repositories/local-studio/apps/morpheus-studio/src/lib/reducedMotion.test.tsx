// @vitest-environment jsdom
//
// The brand ribbons decide whether to run a requestAnimationFrame loop from the
// reduced-motion preference. That decision used to be a one-shot snapshot taken
// when the effect mounted, so a studio left open across a settings change kept
// spinning after the user asked for less motion, and a ribbon mounted under
// reduction stayed frozen after they turned it back off. Neither self-corrects
// without a remount, and the studio is a long-lived single page.
//
// These assert the live behaviour: the hook reports the preference at mount and
// then tracks it, so the consuming effect re-runs and the loop stops or starts.
import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { prefersReducedMotion, useReducedMotion } from './reducedMotion';

const REDUCE_QUERY = '(prefers-reduced-motion: reduce)';

interface FakeMediaQueryList {
  matches: boolean;
  media: string;
  addEventListener: (type: string, listener: () => void) => void;
  removeEventListener: (type: string, listener: () => void) => void;
}

let listeners: Array<() => void>;
let current: FakeMediaQueryList;

function setPreference(reduce: boolean) {
  current.matches = reduce;
  listeners.forEach((listener) => listener());
}

beforeEach(() => {
  listeners = [];
  current = {
    matches: false,
    media: REDUCE_QUERY,
    addEventListener: (_type, listener) => {
      listeners.push(listener);
    },
    removeEventListener: (_type, listener) => {
      listeners = listeners.filter((entry) => entry !== listener);
    },
  };
  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => {
      expect(query).toBe(REDUCE_QUERY);
      return current as unknown as MediaQueryList;
    }),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// Stands in for AnimatedLogo / MorpheusRibbonAnimation: an effect that starts a
// loop, keyed on the hook's value, and reports whether the loop is running.
function RibbonHarness() {
  const reducedMotion = useReducedMotion();
  return <span data-testid="state">{reducedMotion ? 'still' : 'animating'}</span>;
}

describe('useReducedMotion', () => {
  it('reports the preference at mount', () => {
    current.matches = true;
    render(<RibbonHarness />);
    expect(screen.getByTestId('state').textContent).toBe('still');
  });

  it('stops the animation when the user asks for less motion mid-session', () => {
    render(<RibbonHarness />);
    expect(screen.getByTestId('state').textContent).toBe('animating');

    act(() => setPreference(true));

    expect(screen.getByTestId('state').textContent).toBe('still');
  });

  it('resumes the animation when the user turns reduction back off', () => {
    current.matches = true;
    render(<RibbonHarness />);
    expect(screen.getByTestId('state').textContent).toBe('still');

    act(() => setPreference(false));

    expect(screen.getByTestId('state').textContent).toBe('animating');
  });

  it('drops its listener on unmount', () => {
    const { unmount } = render(<RibbonHarness />);
    expect(listeners.length).toBe(1);
    unmount();
    expect(listeners.length).toBe(0);
  });
});

describe('prefersReducedMotion', () => {
  it('reads the current preference', () => {
    expect(prefersReducedMotion()).toBe(false);
    current.matches = true;
    expect(prefersReducedMotion()).toBe(true);
  });

  it('is false where matchMedia does not exist', () => {
    vi.unstubAllGlobals();
    vi.stubGlobal('matchMedia', undefined);
    expect(prefersReducedMotion()).toBe(false);
  });
});
