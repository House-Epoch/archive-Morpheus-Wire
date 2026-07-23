// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react';
import type { SupabaseClient } from '@supabase/supabase-js';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { useStaffPipelineStream } from './useStaffPipelineStream';


describe('useStaffPipelineStream', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it('authenticates, subscribes privately, debounces invalidations, and removes the channel', async () => {
    vi.useFakeTimers();
    const invalidated = vi.fn();
    const handlers = new Map<string, () => void>();
    let subscription: ((status: string) => void) | null = null;
    const channel = {
      on: vi.fn((_type: string, filter: { event: string }, callback: () => void) => {
        handlers.set(filter.event, callback);
        return channel;
      }),
      subscribe: vi.fn((callback: (status: string) => void) => {
        subscription = callback;
        return channel;
      }),
    };
    const client = {
      realtime: { setAuth: vi.fn(async () => undefined) },
      channel: vi.fn(() => channel),
      removeChannel: vi.fn(async () => 'ok'),
    } as unknown as SupabaseClient;

    const { result, unmount } = renderHook(() =>
      useStaffPipelineStream(client, true, invalidated),
    );
    await act(async () => undefined);
    expect(client.realtime.setAuth).toHaveBeenCalledTimes(1);
    expect(client.channel).toHaveBeenCalledWith(
      'staff:pipeline',
      { config: { private: true } },
    );
    act(() => subscription?.('SUBSCRIBED'));
    expect(result.current).toBe('live');

    act(() => {
      handlers.get('pipeline_job_changed')?.();
      handlers.get('pipeline_event_created')?.();
      vi.advanceTimersByTime(250);
    });
    expect(invalidated).toHaveBeenCalledTimes(1);

    unmount();
    expect(client.removeChannel).toHaveBeenCalledWith(channel);
  });

  it('surfaces channel failure while polling remains available', async () => {
    let subscription: ((status: string) => void) | null = null;
    const channel = {
      on: vi.fn(() => channel),
      subscribe: vi.fn((callback: (status: string) => void) => {
        subscription = callback;
        return channel;
      }),
    };
    const client = {
      realtime: { setAuth: vi.fn(async () => undefined) },
      channel: vi.fn(() => channel),
      removeChannel: vi.fn(async () => 'ok'),
    } as unknown as SupabaseClient;
    const { result } = renderHook(() => useStaffPipelineStream(client, true, vi.fn()));
    await act(async () => undefined);
    act(() => subscription?.('CHANNEL_ERROR'));
    expect(result.current).toBe('fallback');
  });
});
