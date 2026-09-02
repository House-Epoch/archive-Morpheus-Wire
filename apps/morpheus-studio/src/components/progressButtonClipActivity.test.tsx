// @vitest-environment jsdom
//
// Live on app.morpheuswire.io, 2026-09-01: a video_generation job rendered
// seven clips over 13 minutes with the row's message at "Rendering video
// clips... - artifacts 2/7" and progress 85, yet payload.currentActivity was
// null the whole time. The button therefore read "produce in progress,
// waiting to start — pause" while clips were landing. The clip lane now emits a
// per-clip [ACTIVITY] marker (kind=clip, done/total); this pins how the button
// turns that pointer into "clip 3/7".
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import type { WorkerStatus } from '../types';
import { ProgressButton } from './ProgressButton';

afterEach(cleanup);

const progressButton = () => screen.getByTestId('workflow-progress-button') as HTMLButtonElement;

const clipRenderRow: WorkerStatus = {
  id: 'job-video-1',
  name: 'video_generation',
  status: 'running',
  progress: 85,
  message: 'Rendering video clips... - artifacts 2/7',
  targetPhase: 6,
  activePhase: 6,
  subProgress: null,
  currentActivity: {
    kind: 'clip',
    id: 'clip_scene_0003',
    action: 'render',
    done: 2,
    total: 7,
  },
};

describe('ProgressButton clip render activity', () => {
  it('shows the clip in flight instead of "waiting to start"', () => {
    render(<ProgressButton status="generating_video" projectProgress={85} workers={[clipRenderRow]} />);
    const button = progressButton();

    expect(button.getAttribute('data-progress-detail')).toBe('clip 3/7');
    expect(button.getAttribute('aria-label')).toContain('clip 3/7');
    expect(button.getAttribute('aria-label')).not.toContain('waiting to start');
    expect(button.getAttribute('title')).not.toContain('waiting to start');
    expect(button.hasAttribute('data-indeterminate')).toBe(false);
  });

  it('still reads waiting when the worker has reported no activity', () => {
    render(
      <ProgressButton
        status="generating_video"
        projectProgress={85}
        workers={[{ ...clipRenderRow, currentActivity: null }]}
      />,
    );
    const button = progressButton();

    expect(button.hasAttribute('data-progress-detail')).toBe(false);
    expect(button.getAttribute('data-indeterminate')).toBe('true');
    expect(button.getAttribute('title')).toContain('waiting to start');
  });
});
