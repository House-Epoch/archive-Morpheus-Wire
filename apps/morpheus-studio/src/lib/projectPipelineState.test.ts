import { describe, expect, it } from 'vitest';
import type { Project } from '../types';
import { projectPipelineAttention } from './projectPipelineState';

function project(
  status: Project['status'],
  pipelineJob: Project['pipelineJob'],
): Pick<Project, 'status' | 'pipelineJob'> {
  return { status, pipelineJob };
}

describe('projectPipelineAttention', () => {
  it('surfaces a failed latest job while a card remains in a generating status', () => {
    expect(projectPipelineAttention(project('generating_frames', {
      key: 'frame_generation:5',
      status: 'error',
      progress: 62,
      message: 'Frame rendering stopped.',
    }))).toEqual({
      tone: 'error',
      label: 'Needs attention',
      detail: 'Frame rendering stopped.',
    });
  });

  it('distinguishes cancellation from failure', () => {
    expect(projectPipelineAttention(project('generating_video', {
      key: 'video_generation:6',
      status: 'error',
      progress: 20,
      cancelRequested: true,
    }))?.tone).toBe('paused');
  });

  it('flags a completed job that did not advance the project', () => {
    expect(projectPipelineAttention(project('generating_export', {
      key: 'export:7',
      status: 'complete',
      progress: 100,
    }))?.label).toBe('Waiting to resume');
  });

  it('does not add an alert to active jobs or review gates', () => {
    expect(projectPipelineAttention(project('generating_script', {
      key: 'script_generation:5',
      status: 'running',
      progress: 40,
    }))).toBeNull();
    expect(projectPipelineAttention(project('video_review', {
      key: 'video_generation:6',
      status: 'complete',
      progress: 100,
    }))).toBeNull();
  });
});
