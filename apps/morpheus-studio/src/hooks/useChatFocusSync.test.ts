// @vitest-environment jsdom
import { renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import API from '../services/api';
import { useChatFocusSync } from './useChatFocusSync';

afterEach(() => {
  vi.restoreAllMocks();
});

describe('useChatFocusSync', () => {
  it('does not abort and repost focus when a workspace poll replaces the project object', () => {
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

    rerender({ project: { id: 'project_1' } });

    expect(setFocus).toHaveBeenCalledTimes(1);
    expect(signals[0].aborted).toBe(false);
    unmount();
    expect(signals[0].aborted).toBe(true);
  });
});
