import { describe, expect, it } from 'vitest';
import { progressButtonState } from './pipelineDisplay';

describe('pipeline control-plane stops', () => {
  it('keeps Script Review on scripting and exposes only the approval stop', () => {
    const state = progressButtonState({ status: 'script_review', canApprove: true });
    expect(state.wave).toBe('scripting');
    expect(state.mode).toBe('approve');
  });

  it('moves to framing only after script approval', () => {
    const state = progressButtonState({ status: 'generating_frames', hasActiveWorkers: true });
    expect(state.wave).toBe('framing');
    expect(state.mode).toBe('progress');
  });

  it('opens Timeline Review only as the framing approval stop', () => {
    const state = progressButtonState({ status: 'timeline_review', canApprove: true });
    expect(state.wave).toBe('framing');
    expect(state.mode).toBe('approve');
  });
});
