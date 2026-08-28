/** @vitest-environment jsdom */
import { createRef } from 'react';
import { act, cleanup, fireEvent, render, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { DualClipPlayer, type DualClipPlayerHandle } from './DualClipPlayer';

afterEach(() => {
  cleanup();
});

beforeEach(() => {
  Object.defineProperty(HTMLMediaElement.prototype, 'play', {
    configurable: true,
    value: vi.fn().mockResolvedValue(undefined),
  });
  Object.defineProperty(HTMLMediaElement.prototype, 'pause', {
    configurable: true,
    value: vi.fn().mockImplementation(function pause(this: HTMLMediaElement) {
      this.dispatchEvent(new Event('pause'));
    }),
  });
  Object.defineProperty(HTMLMediaElement.prototype, 'load', {
    configurable: true,
    value: vi.fn(),
  });
  Object.defineProperty(HTMLMediaElement.prototype, 'duration', {
    configurable: true,
    get: () => 4,
  });
});

describe('DualClipPlayer', () => {
  it('treats a superseded play request as expected cancellation', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    vi.mocked(HTMLMediaElement.prototype.play).mockRejectedValueOnce(
      new DOMException('The play() request was interrupted by a new load request.', 'AbortError'),
    );
    const playerRef = createRef<DualClipPlayerHandle>();

    const { container } = render(
      <DualClipPlayer
        ref={playerRef}
        current={{ src: 'https://cdn.example/a.mp4' }}
        clipKey="clip-a"
      />,
    );

    await waitFor(() => expect(container.querySelector('video.is-active')?.getAttribute('src')).toBe('https://cdn.example/a.mp4'));
    act(() => playerRef.current?.play());
    await waitFor(() => expect(HTMLMediaElement.prototype.play).toHaveBeenCalled());
    await act(async () => Promise.resolve());
    expect(consoleError).not.toHaveBeenCalledWith('Failed to start clip playback:', expect.anything());
    consoleError.mockRestore();
  });

  it('keeps the preloaded slot muted and continues after ended without treating pause as a stop', () => {
    const onEnded = vi.fn();
    const onPause = vi.fn();
    const onPlay = vi.fn();
    const { rerender, container } = render(
      <DualClipPlayer
        current={{ src: 'https://cdn.example/a.mp4' }}
        next={{ src: 'https://cdn.example/b.mp4' }}
        clipKey="clip-a"
        autoPlay
        onEnded={onEnded}
        onPause={onPause}
        onPlay={onPlay}
      />,
    );

    const videos = () => container.querySelectorAll('video');
    expect(videos()).toHaveLength(2);
    expect(videos()[1].muted).toBe(true);

    act(() => {
      fireEvent.play(videos()[0]);
    });
    expect(onPlay).toHaveBeenCalledTimes(1);

    act(() => {
      fireEvent.ended(videos()[0]);
    });
    expect(onEnded).toHaveBeenCalledTimes(1);
    expect(onPause).not.toHaveBeenCalled();

    rerender(
      <DualClipPlayer
        current={{ src: 'https://cdn.example/b.mp4' }}
        next={null}
        clipKey="clip-b"
        autoPlay
        onEnded={onEnded}
        onPause={onPause}
        onPlay={onPlay}
      />,
    );

    const after = videos();
    const active = Array.from(after).find((node) => node.className.includes('is-active'));
    const preloaded = Array.from(after).find((node) => node.className.includes('is-preloaded'));
    expect(active?.getAttribute('src')).toBe('https://cdn.example/b.mp4');
    expect(preloaded?.muted).toBe(true);
    expect(HTMLMediaElement.prototype.play).toHaveBeenCalled();
  });
});
