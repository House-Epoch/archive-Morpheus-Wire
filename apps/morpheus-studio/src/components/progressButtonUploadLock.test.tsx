// @vitest-environment jsdom
//
// The approve gate must not open over a reference that is still uploading.
//
// Reference drops used to hold the operator in the detail panel until every
// state had been written, which is why nothing else needed to guard the gate.
// Now they run in the background — so this button is the only thing standing
// between an in-flight photograph and a phase that would render a generated
// stand-in for the person in it. That is the failure applying-one-reference-
// to-many exists to prevent, so it is asserted here rather than left to the
// prop wiring.
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ProgressButton } from './ProgressButton';

afterEach(cleanup);

const progressButton = () => screen.getByTestId('workflow-progress-button') as HTMLButtonElement;

describe('ProgressButton reference-upload lock', () => {
  it('approves normally when nothing is uploading', () => {
    const onClick = vi.fn();
    render(<ProgressButton status="entity_review" canApprove onClick={onClick} />);

    const button = progressButton();
    expect(button.textContent).toContain('approve');
    expect(button.disabled).toBe(false);

    fireEvent.click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('reads "uploading" and refuses the click while uploads are in flight', () => {
    const onClick = vi.fn();
    render(
      <ProgressButton status="entity_review" canApprove uploadsPending={2} onClick={onClick} />,
    );

    const button = progressButton();
    expect(button.textContent).toContain('uploading');
    expect(button.textContent).not.toContain('approve');
    expect(button.disabled).toBe(true);
    expect(button.getAttribute('data-uploads-pending')).toBe('2');

    fireEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it('says why it is locked, in the tooltip and to a screen reader', () => {
    render(<ProgressButton status="entity_review" canApprove uploadsPending={1} />);
    const button = progressButton();
    expect(button.getAttribute('title')).toBe(
      'Uploading a reference — you can approve once it finishes',
    );
    expect(button.getAttribute('aria-label')).toContain('you can approve once');
  });

  it('lets the caller name what is uploading, since the button cannot', () => {
    render(
      <ProgressButton
        status="entity_review"
        canApprove
        uploadsPending={1}
        title="Uploading Nadia — casual — approve unlocks when the upload finishes"
      />,
    );
    expect(progressButton().getAttribute('title')).toContain('Nadia');
  });

  it('leaves a running pipeline reporting its own progress', () => {
    // Mid-generation there is no gate to hold, and the wave label is the only
    // honest thing to show — an upload detail must not paint over it.
    render(
      <ProgressButton status="generating_references" projectProgress={40} uploadsPending={3} />,
    );
    const button = progressButton();
    expect(button.textContent).toContain('casting');
    expect(button.textContent).not.toContain('uploading');
    expect(button.hasAttribute('data-uploads-pending')).toBe(false);
  });

  it('announces the terminal state as complete rather than in progress', () => {
    render(<ProgressButton status="complete" projectProgress={100} />);
    const button = progressButton();
    expect(button.textContent).toContain('complete');
    expect(button.getAttribute('aria-label')).toBe('Project complete');
    expect(button.getAttribute('aria-label')).not.toContain('in progress');
  });

  it('still lets a failed project be retried while an upload lands', () => {
    // The lock exists to stop the pipeline advancing over an unfinished
    // reference. Recovering a broken run is not advancing.
    const onClick = vi.fn();
    render(
      <ProgressButton
        status="generating_references"
        hasFailed
        uploadsPending={1}
        onClick={onClick}
      />,
    );
    const button = progressButton();
    expect(button.textContent).toContain('retry');
    fireEvent.click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it('keeps a revision mismatch as a wait instead of a retry CTA', () => {
    const onClick = vi.fn();
    render(
      <ProgressButton
        status="generating_script"
        execution={{
          state: 'replanning',
          readiness: 'stale',
          reasonCode: 'authoring_revision_mismatch',
          displayMessage: 'Story Atom is refreshing the package. Waiting to continue on the current revision.',
          action: 'wait',
          retryable: false,
          resolutionAction: 'wait_current_revision',
        }}
        onClick={onClick}
      />,
    );

    const button = progressButton();
    expect(button.textContent).toContain('scripting');
    expect(button.textContent).not.toContain('Refreshing changes');
    expect(button.getAttribute('aria-label')?.toLowerCase()).toContain('scripting in progress');
    expect(button.getAttribute('aria-label')).not.toContain('Refreshing changes');
    expect(button.getAttribute('title')).not.toContain('refreshing the package');
    expect(button.textContent).not.toContain('refresh & retry');
    expect(button.textContent).not.toContain('retry');
    fireEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });
});
