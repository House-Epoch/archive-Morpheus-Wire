/** @vitest-environment jsdom */
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../lib/clientIdentity', () => ({
  getClientBuild: () => 'test-build',
  getClientUserId: () => 'user-1',
}));

import { ErrorBoundary, isStaleChunkError, shouldAutoReloadForStaleChunk } from './ErrorBoundary';

function Boom({ message }: { message: string }): never {
  throw new Error(message);
}

describe('ErrorBoundary stale-chunk recovery', () => {
  const reload = vi.fn();

  beforeEach(() => {
    window.sessionStorage.clear();
    reload.mockReset();
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...window.location, reload },
    });
    vi.spyOn(console, 'error').mockImplementation(() => {});
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true }));
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('recognises every browser phrasing of a stale dynamic import', () => {
    for (const message of [
      'Failed to fetch dynamically imported module: https://app/assets/LandingPage-abc.js',
      'error loading dynamically imported module',
      'Importing a module script failed.',
    ]) {
      expect(isStaleChunkError(new Error(message))).toBe(true);
    }
    const chunk = new Error('Loading chunk 12 failed');
    chunk.name = 'ChunkLoadError';
    expect(isStaleChunkError(chunk)).toBe(true);
    expect(isStaleChunkError(new Error('Cannot read properties of undefined'))).toBe(false);
  });

  it('reloads once per window, then shows the screen instead of looping', () => {
    expect(shouldAutoReloadForStaleChunk(1_000)).toBe(true);
    expect(shouldAutoReloadForStaleChunk(2_000)).toBe(false);
    expect(shouldAutoReloadForStaleChunk(1_000 + 60_001)).toBe(true);
  });

  it('auto-reloads on the first stale chunk after a deploy', () => {
    render(
      <ErrorBoundary>
        <Boom message="Failed to fetch dynamically imported module: https://app/assets/LandingPage-9mWijoWw.js" />
      </ErrorBoundary>,
    );
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('shows the update screen when a reload already happened just now', () => {
    window.sessionStorage.setItem('mw:stale-chunk-reload-at', String(Date.now()));
    render(
      <ErrorBoundary>
        <Boom message="Failed to fetch dynamically imported module: https://app/assets/LandingPage-9mWijoWw.js" />
      </ErrorBoundary>,
    );
    expect(reload).not.toHaveBeenCalled();
    expect(screen.getByRole('alert').textContent).toContain('A new version of Morpheus Wire is available.');
  });

  it('never reloads for an ordinary render error', () => {
    render(
      <ErrorBoundary>
        <Boom message="Cannot read properties of undefined" />
      </ErrorBoundary>,
    );
    expect(reload).not.toHaveBeenCalled();
    expect(screen.getByRole('alert').textContent).toContain('Morpheus Wire hit an unexpected error.');
  });
});
