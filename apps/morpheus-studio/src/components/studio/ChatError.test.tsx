import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ChatError } from './ChatError';

const longError = 'ENOENT: no such file or directory, open C:\\Users\\someone\\AppData\\Local\\MorpheusWire\\projects\\harbor_light\\references\\dropbox\\a_very_long_file_name_without_any_breaks_at_all.png';

afterEach(cleanup);

describe('ChatError', () => {
  it('puts the message first, the minimize and dismiss controls beside it, and Retry under it', () => {
    render(<ChatError message={longError} onRetry={() => undefined} onDismiss={() => undefined} />);
    const block = screen.getByTestId('chat-error');
    expect(block.getAttribute('role')).toBe('alert');
    const [head, actions] = Array.from(block.children);
    expect(head?.classList.contains('studio-error-head')).toBe(true);
    expect(head?.contains(screen.getByTestId('chat-error-text'))).toBe(true);
    expect(head?.contains(screen.getByRole('button', { name: 'Minimize error' }))).toBe(true);
    expect(head?.contains(screen.getByRole('button', { name: 'Dismiss error' }))).toBe(true);
    expect(actions?.classList.contains('studio-error-actions')).toBe(true);
    expect(actions?.contains(screen.getByRole('button', { name: 'Retry' }))).toBe(true);
    expect(screen.getByTestId('chat-error-text').textContent).toBe(longError);
  });

  it('retries and dismisses through its callbacks', () => {
    const onRetry = vi.fn();
    const onDismiss = vi.fn();
    render(<ChatError message="The director did not answer." onRetry={onRetry} onDismiss={onDismiss} />);
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss error' }));
    expect(onRetry).toHaveBeenCalledTimes(1);
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it('minimizes to one line without Retry, and expands again', () => {
    render(<ChatError message="The director did not answer." onRetry={() => undefined} onDismiss={() => undefined} />);
    const minimize = screen.getByRole('button', { name: 'Minimize error' });
    expect(minimize.getAttribute('aria-expanded')).toBe('true');
    fireEvent.click(minimize);
    expect(screen.getByTestId('chat-error').classList.contains('is-minimized')).toBe(true);
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Dismiss error' })).toBeTruthy();
    const expand = screen.getByRole('button', { name: 'Expand error' });
    expect(expand.getAttribute('aria-expanded')).toBe('false');
    fireEvent.click(expand);
    expect(screen.getByTestId('chat-error').classList.contains('is-minimized')).toBe(false);
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy();
  });

  it('disables Retry while the director is busy', () => {
    render(<ChatError message="x" onRetry={() => undefined} onDismiss={() => undefined} retryDisabled />);
    expect((screen.getByRole('button', { name: 'Retry' }) as HTMLButtonElement).disabled).toBe(true);
  });
});
