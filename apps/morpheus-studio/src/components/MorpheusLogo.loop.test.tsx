/** @vitest-environment jsdom */
//
// The nav icon used to freeze mid-pose: IntersectionObserver on the <svg>
// (under a CSS filter) reported it off-screen, and rAF died after a hidden
// tab. These assert the path keeps changing after those events.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AnimatedLogo } from './MorpheusLogo';

const REDUCE_QUERY = '(prefers-reduced-motion: reduce)';

describe('AnimatedLogo infinite loop', () => {
  let nextId = 1;
  const pending = new Map<number, (now: number) => void>();
  let observerConstructed = 0;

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
    observerConstructed = 0;
    stubRaf();
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
    vi.stubGlobal(
      'matchMedia',
      vi.fn((query: string) => {
        expect(query).toBe(REDUCE_QUERY);
        return {
          matches: false,
          media: query,
          addEventListener: () => undefined,
          removeEventListener: () => undefined,
        } as unknown as MediaQueryList;
      }),
    );
    vi.stubGlobal(
      'IntersectionObserver',
      class {
        constructor() {
          observerConstructed += 1;
        }
        observe() {
          return undefined;
        }
        disconnect() {
          return undefined;
        }
      },
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
  });

  it('keeps rewriting the path and never observes the SVG', () => {
    render(<AnimatedLogo density="low" glow={false} size={36} />);
    const path = screen.getByTestId('mw-logo-path');
    const first = path.getAttribute('d');

    flush(1000);
    flush(1080);
    const second = path.getAttribute('d');
    expect(second).not.toBe(first);

    flush(1160);
    const third = path.getAttribute('d');
    expect(third).not.toBe(second);
    expect(observerConstructed).toBe(0);
  });

  it('resumes after the tab is hidden and shown again', () => {
    render(<AnimatedLogo density="low" glow={false} size={36} />);
    const path = screen.getByTestId('mw-logo-path');

    flush(1000);
    flush(1080);
    const beforeHide = path.getAttribute('d');

    Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
    flush(2080);
    expect(path.getAttribute('d')).toBe(beforeHide);

    Object.defineProperty(document, 'hidden', { configurable: true, get: () => false });
    document.dispatchEvent(new Event('visibilitychange'));
    flush(2160);
    flush(2240);
    expect(path.getAttribute('d')).not.toBe(beforeHide);
  });

  it('studio project chrome mounts the live icon, not the still snapshot', () => {
    const desktopWorkspace = readFileSync(join(__dirname, 'LocalDesktopWorkspace.tsx'), 'utf8');
    expect(desktopWorkspace).toContain('<Wordmark');
    expect(desktopWorkspace).not.toContain('morpheus-icon-canonical.svg');
  });
});
