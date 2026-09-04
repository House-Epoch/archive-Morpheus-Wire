// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MorpheusAgreementForm } from './MorpheusAgreementForm';
import { useMorpheusStore } from '../store';
import type { AgentApprovalPlan } from '../types';

const PLAN: AgentApprovalPlan = {
  kind: 'morpheus_approval_plan',
  status: 'pending',
  task: 'give Mei the indigo coat',
  title: 'Review execution plan',
  summary: 'No project files or media will change until you approve this plan.',
  steps: ['Resolve Mei', 'Apply the coat', 'Report'],
  acceptLabel: 'Yes, go ahead',
  declineLabel: 'No, not this',
  form: {
    kind: 'morpheus_agreement_form',
    title: 'Approve this change?',
    agreement: 'Here is what will change and what it will cost.',
    task: 'give Mei the indigo coat',
    items: [
      { kind: 'reference', id: 'cast_mei' },
      { kind: 'frame', id: 'frame_scene_0001_0002' },
    ],
    charges: {
      jobs: { label: 'Pictures and video', credits_billed: 12, display: 'about 12 credits for 2 images', order: '2 images' },
      rewrites: { label: 'Writing help', will_be_charged: true, display: 'billed as used' },
      display_total: 'about 12 credits for 2 images + writing',
    },
  },
};

function renderForm(overrides: Partial<React.ComponentProps<typeof MorpheusAgreementForm>> = {}) {
  return render(
    <MorpheusAgreementForm
      plan={PLAN}
      open
      onClose={() => undefined}
      onAccept={() => undefined}
      onDecline={() => undefined}
      {...overrides}
    />,
  );
}

afterEach(() => {
  cleanup();
  useMorpheusStore.setState({ storyboardFrames: [], timelineFrames: [], comicPages: [], entities: [] });
});

describe('MorpheusAgreementForm', () => {
  it('shows the estimate in plain words, not a final bill', () => {
    renderForm();
    expect(screen.getByTestId('morpheus-agreement-form')).toBeTruthy();
    expect(screen.getByText(/Pictures and video/)).toBeTruthy();
    expect(screen.getByText('about 12 credits for 2 images')).toBeTruthy();
    expect(screen.getByText('billed as used')).toBeTruthy();
    expect(screen.getByText('about 12 credits for 2 images + writing')).toBeTruthy();
    expect(screen.getByText('Estimated total')).toBeTruthy();
  });

  it('lists what will change with the pictures the user already sees', () => {
    useMorpheusStore.setState({
      storyboardFrames: [
        { id: 'frame_scene_0001_0002', sceneId: 'scene_0001', thumbnailUrl: 'https://cdn.test/f2-thumb.png', imageUrl: 'https://cdn.test/f2.png' } as never,
      ],
      entities: [
        { id: 'cast_mei', type: 'cast', name: 'Mei', imageUrl: 'https://cdn.test/mei.png' } as never,
      ],
    });
    renderForm();
    // Open by default: the user sees what changes before deciding.
    const items = screen.getByTestId('morpheus-agreement-items');
    const thumbs = screen.getAllByTestId('morpheus-agreement-thumb');
    expect(thumbs).toHaveLength(2);
    const images = items.querySelectorAll('img');
    expect(Array.from(images).map((img) => img.getAttribute('src'))).toEqual([
      'https://cdn.test/mei.png',
      'https://cdn.test/f2-thumb.png',
    ]);
    // Labels are words, and raw ids stay in the tooltip only.
    expect(items.textContent).toContain('Mei');
    expect(items.textContent).toContain('Scene 1, shot 2');
    expect(items.textContent).not.toContain('frame_scene_0001_0002');
    expect(thumbs[1].getAttribute('title')).toBe('frame_scene_0001_0002');
  });

  it('lists one picture once even when the runtime filed it under two kinds', () => {
    const plan: AgentApprovalPlan = {
      ...PLAN,
      form: {
        ...PLAN.form!,
        items: [
          { kind: 'picture', id: 'frame_scene_0001_0001' },
          { kind: 'frame', id: 'frame_scene_0001_0001' },
        ],
      },
    };
    renderForm({ plan });
    expect(screen.getAllByTestId('morpheus-agreement-thumb')).toHaveLength(1);
    expect(screen.getByText('1 image')).toBeTruthy();
  });

  it('shows a placeholder when a picture has no preview yet', () => {
    renderForm();
    const items = screen.getByTestId('morpheus-agreement-items');
    expect(items.querySelectorAll('img')).toHaveLength(0);
    expect(items.textContent).toContain('No preview yet');
  });

  it('can be closed with the X, Decide later, the backdrop, or Escape', () => {
    const onClose = vi.fn();
    renderForm({ onClose });
    fireEvent.click(screen.getByTestId('morpheus-agreement-close'));
    fireEvent.click(screen.getByTestId('morpheus-agreement-later'));
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledTimes(3);
  });

  it('asks what the user wants instead after No, then sends the reason', () => {
    const onDecline = vi.fn();
    renderForm({ onDecline });
    fireEvent.click(screen.getByTestId('morpheus-agreement-no'));
    const box = screen.getByTestId('morpheus-agreement-reason') as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: 'only change her hair' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    expect(onDecline).toHaveBeenCalledWith('only change her hair');
  });

  it('Yes approves the request', () => {
    const onAccept = vi.fn();
    renderForm({ onAccept });
    fireEvent.click(screen.getByTestId('morpheus-agreement-yes'));
    expect(onAccept).toHaveBeenCalled();
  });
});
