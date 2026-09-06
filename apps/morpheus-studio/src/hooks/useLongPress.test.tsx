// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useLongPress } from './useLongPress';

afterEach(() => { cleanup(); vi.useRealTimers(); });

function Control({ focus, preview }: { focus: () => void; preview: () => void }) {
  const { handlers } = useLongPress({ onLongPress: focus, onClick: preview, ms: 600 });
  return <div role="button" {...handlers}>Image</div>;
}

it.each(['tap', 'hold', 'scroll', 'cancel'] as const)(
  'suppresses compatibility mouse events after %s and permits a later real mouse press', (gesture) => {
    vi.useFakeTimers();
    const focus = vi.fn();
    const preview = vi.fn();
    render(<Control focus={focus} preview={preview} />);
    const card = screen.getByRole('button');
    fireEvent.touchStart(card);
    if (gesture === 'hold') act(() => vi.advanceTimersByTime(600));
    if (gesture === 'scroll') fireEvent.touchMove(card);
    if (gesture === 'cancel') fireEvent.touchCancel(card);
    fireEvent.touchEnd(card);
    fireEvent.mouseDown(card);
    fireEvent.mouseUp(card);
    fireEvent.click(card);
    expect(focus).toHaveBeenCalledTimes(gesture === 'hold' ? 1 : 0);
    expect(preview).toHaveBeenCalledTimes(gesture === 'tap' ? 1 : 0);
    act(() => vi.advanceTimersByTime(801));
    fireEvent.mouseDown(card);
    fireEvent.mouseUp(card);
    fireEvent.click(card);
    expect(preview).toHaveBeenCalledTimes(gesture === 'tap' ? 2 : 1);
  },
);
