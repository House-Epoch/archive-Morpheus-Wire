// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { MorpheusAgreementForm } from './MorpheusAgreementForm';
import type { AgentApprovalPlan } from '../types';

const PLAN: AgentApprovalPlan = {
  task: 'give Mei the indigo coat',
  steps: [],
  acceptLabel: 'Yes, do this',
  declineLabel: 'No',
  form: {
    kind: 'morpheus_agreement_form',
    title: 'Agree to this work?',
    agreement: 'Jobs are charged as jobs. Rewrites are charged as LLM usage.',
    task: 'give Mei the indigo coat',
    items: [
      { kind: 'reference', id: 'cast_mei' },
      { kind: 'frame', id: 'panel_0001' },
    ],
    charges: {
      jobs: { label: 'Media', credits_billed: 12, display: '~12 credits for 2 frames', order: '2 frames' },
      rewrites: { label: 'LLM', will_be_charged: true, display: '+ LLM usage' },
      display_total: '~12 credits for 2 frames + LLM',
    },
  },
};

afterEach(() => {
  cleanup();
});

describe('MorpheusAgreementForm', () => {
  it('quotes ~media from the order plus LLM, not a final bill', () => {
    render(
      <MorpheusAgreementForm
        plan={PLAN}
        open
        onClose={() => undefined}
        onAccept={() => undefined}
        onDecline={() => undefined}
      />,
    );
    expect(screen.getByTestId('morpheus-agreement-form')).toBeTruthy();
    expect(screen.getByText('Media (will be charged)')).toBeTruthy();
    expect(screen.getByText('~12 credits for 2 frames')).toBeTruthy();
    expect(screen.getByText('+ LLM usage')).toBeTruthy();
    expect(screen.getByText('~12 credits for 2 frames + LLM')).toBeTruthy();
  });

  it('expands the items that will change', () => {
    render(
      <MorpheusAgreementForm
        plan={PLAN}
        open
        onClose={() => undefined}
        onAccept={() => undefined}
        onDecline={() => undefined}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: /Items that will change/i }));
    const items = screen.getByTestId('morpheus-agreement-items');
    expect(items.textContent).toContain('cast_mei');
    expect(items.textContent).toContain('panel_0001');
  });

  it('asks why after No, then sends the reason', () => {
    const onDecline = vi.fn();
    render(
      <MorpheusAgreementForm
        plan={PLAN}
        open
        onClose={() => undefined}
        onAccept={() => undefined}
        onDecline={onDecline}
      />,
    );
    fireEvent.click(screen.getByTestId('morpheus-agreement-no'));
    const box = screen.getByTestId('morpheus-agreement-reason') as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: 'only change her hair' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(onDecline).toHaveBeenCalledWith('only change her hair');
  });

  it('Yes approves the request', () => {
    const onAccept = vi.fn();
    render(
      <MorpheusAgreementForm
        plan={PLAN}
        open
        onClose={() => undefined}
        onAccept={onAccept}
        onDecline={() => undefined}
      />,
    );
    fireEvent.click(screen.getByTestId('morpheus-agreement-yes'));
    expect(onAccept).toHaveBeenCalled();
  });
});
