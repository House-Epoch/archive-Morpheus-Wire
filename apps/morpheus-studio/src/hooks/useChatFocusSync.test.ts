// @vitest-environment jsdom
import { renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import API from '../services/api';
import { useChatFocusSync } from './useChatFocusSync';

afterEach(() => {
  vi.restoreAllMocks();
});

describe('useChatFocusSync', () => {
  it('does not abort and repost focus when a workspace poll replaces the project object', async () => {
    vi.useFakeTimers();
    const signals: AbortSignal[] = [];
    const setFocus = vi.spyOn(API.chat, 'setFocus').mockImplementation(
      async (_projectId, _focus, signal) => {
        if (signal) signals.push(signal);
      },
    );
    const { rerender, unmount } = renderHook(
      ({ project }: { project: { id: string } }) =>
        useChatFocusSync(project.id, null),
      { initialProps: { project: { id: 'project_1' } } },
    );

    await vi.advanceTimersByTimeAsync(250);
    rerender({ project: { id: 'project_1' } });
    await vi.advanceTimersByTimeAsync(250);

    expect(setFocus).toHaveBeenCalledTimes(1);
    expect(signals[0].aborted).toBe(false);
    unmount();
    expect(signals[0].aborted).toBe(true);
    vi.useRealTimers();
  });

  it('does not abort and repost when the same card is rebuilt as a new object', async () => {
    vi.useFakeTimers();
    const setFocus = vi.spyOn(API.chat, 'setFocus').mockResolvedValue(undefined);
    const { rerender } = renderHook(
      ({ focus }: { focus: { type: string; id: string; name: string } }) =>
        useChatFocusSync('project_1', focus),
      { initialProps: { focus: { type: 'cast', id: 'cast_keeper', name: 'The Keeper' } } },
    );

    await vi.advanceTimersByTimeAsync(250);
    rerender({ focus: { type: 'cast', id: 'cast_keeper', name: 'The Keeper' } });
    await vi.advanceTimersByTimeAsync(250);

    expect(setFocus).toHaveBeenCalledTimes(1);
    vi.useRealTimers();
  });

  it('uses the latest same-card payload when it changes during the debounce', async () => {
    vi.useFakeTimers();
    const setFocus = vi.spyOn(API.chat, 'setFocus').mockResolvedValue(undefined);
    const { rerender } = renderHook(
      ({ focus }: { focus: { type: string; id: string; name: string } }) =>
        useChatFocusSync('project_1', focus),
      { initialProps: { focus: { type: 'cast', id: 'cast_keeper', name: 'The Keeper' } } },
    );

    await vi.advanceTimersByTimeAsync(100);
    const updatedFocus = { type: 'cast', id: 'cast_keeper', name: 'Keeper Updated' };
    rerender({ focus: updatedFocus });
    await vi.advanceTimersByTimeAsync(150);

    expect(setFocus).toHaveBeenCalledTimes(1);
    expect(setFocus).toHaveBeenCalledWith('project_1', updatedFocus, expect.any(AbortSignal));
    vi.useRealTimers();
  });
});
