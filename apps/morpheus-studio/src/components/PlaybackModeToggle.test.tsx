/** @vitest-environment jsdom */
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { PlaybackModeToggle, RepeatToggle } from './PlaybackModeToggle';

afterEach(() => {
  cleanup();
});

describe('PlaybackModeToggle', () => {
  it('renders the single camera and asks for play-through on click', () => {
    const onChange = vi.fn();
    render(<PlaybackModeToggle mode="single" onChange={onChange} testId="toggle" />);
    const button = screen.getByTestId('toggle');
    expect(button.className).toContain('is-isolate');
    expect(button.getAttribute('aria-pressed')).toBe('false');
    fireEvent.click(button);
    expect(onChange).toHaveBeenCalledWith('playthrough');
  });

  it('renders the extended two-camera state and asks for single on click', () => {
    const onChange = vi.fn();
    render(<PlaybackModeToggle mode="playthrough" onChange={onChange} compact testId="toggle" />);
    const button = screen.getByTestId('toggle');
    expect(button.className).toContain('is-playthrough');
    expect(button.className).toContain('is-compact');
    expect(button.getAttribute('aria-pressed')).toBe('true');
    fireEvent.click(button);
    expect(onChange).toHaveBeenCalledWith('single');
  });
});

describe('RepeatToggle', () => {
  it('flips repeat and exposes the pressed state', () => {
    const onChange = vi.fn();
    const { rerender } = render(<RepeatToggle repeat={false} onChange={onChange} testId="repeat" />);
    fireEvent.click(screen.getByTestId('repeat'));
    expect(onChange).toHaveBeenCalledWith(true);
    rerender(<RepeatToggle repeat onChange={onChange} testId="repeat" />);
    expect(screen.getByTestId('repeat').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('repeat').className).toContain('is-active');
  });
});
