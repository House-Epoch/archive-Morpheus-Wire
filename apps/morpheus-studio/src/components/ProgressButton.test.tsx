// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { ProgressButton } from './ProgressButton';

afterEach(cleanup);

it('opens read-only autonomous progress while preparation has no media transport', () => {
  const open = vi.fn();
  render(<ProgressButton status="script_review" progressView canApprove={false}
    ariaLabel="View autonomous production progress" onClick={open} />);
  const button = screen.getByRole('button', { name: 'View autonomous production progress' });
  expect((button as HTMLButtonElement).disabled).toBe(false);
  fireEvent.click(button);
  expect(open).toHaveBeenCalledOnce();
});

it('keeps explicit disabled state for progress views', () => {
  render(<ProgressButton progressView disabled ariaLabel="View production" />);
  expect((screen.getByRole('button', { name: 'View production' }) as HTMLButtonElement).disabled).toBe(true);
});

it('shows retry when saved production can resume', () => {
  render(<ProgressButton status="script_review" canApprove reviewLabel="Retry production" />);
  const button = screen.getByRole('button', { name: 'Retry production' });
  expect(button.textContent).toContain('retry');
});

for (const recoveryMode of ['system', 'automatic'] as const) {
  it(`never offers a user retry while ${recoveryMode} repair owns the failure`, () => {
    const retry = vi.fn();
    render(<ProgressButton status="entity_review" hasFailed canApprove onClick={retry}
      execution={{ state: 'failed', action: 'retry', retryable: true,
        reasonCode: 'storyatom_authoring_incomplete', displayMessage: 'Story authoring needs repair',
        requiresUserInput: false, recoveryMode }} />);
    const button = screen.getByRole('button', { name: 'Story authoring needs repair' }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.textContent).toContain(recoveryMode === 'automatic' ? 'repairing story' : 'story needs repair');
    fireEvent.click(button);
    expect(retry).not.toHaveBeenCalled();
  });
}
