import { describe, expect, it } from 'vitest';
import {
  progressButtonState,
  progressWaveForStatus,
  scriptWaitLabel,
  scriptWaitMinutesForProjectSize,
} from './pipelineDisplay';

describe('progressWaveForStatus', () => {
  it('maps statuses onto the five waves', () => {
    expect(progressWaveForStatus('generating_assets')).toBe('outlining');
    expect(progressWaveForStatus('skeleton_review')).toBe('outlining');
    expect(progressWaveForStatus('entity_review')).toBe('casting');
    expect(progressWaveForStatus('generating_references')).toBe('casting');
    expect(progressWaveForStatus('generating_script')).toBe('scripting');
    expect(progressWaveForStatus('generating_frames')).toBe('framing');
    expect(progressWaveForStatus('generating_video')).toBe('produce');
    expect(progressWaveForStatus('complete')).toBe('produce');
  });
});

describe('progressButtonState', () => {
  it('fills hollow outlining text while generating', () => {
    const state = progressButtonState({
      status: 'generating_assets',
      projectProgress: 20,
      workerProgress: 35,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('outlining');
    expect(state.label).toBe('outlining');
    expect(state.fillPercent).toBe(35);
  });

  it('shows approve at review gates', () => {
    const state = progressButtonState({
      status: 'skeleton_review',
      projectProgress: 20,
      canApprove: true,
    });
    expect(state.mode).toBe('approve');
    expect(state.label).toBe('approve');
    expect(state.fillPercent).toBe(100);
  });

  it('shows produce for complete/export', () => {
    const state = progressButtonState({
      status: 'complete',
      isExport: true,
      exportReady: true,
    });
    expect(state.mode).toBe('export');
    expect(state.wave).toBe('produce');
    expect(state.label).toBe('produce');
  });

  it('shows red retry when failed', () => {
    const state = progressButtonState({
      status: 'generating_references',
      hasFailed: true,
      workerProgress: 40,
    });
    expect(state.mode).toBe('retry');
    expect(state.label).toBe('retry');
    expect(state.wave).toBe('casting');
  });
});

describe('scriptWaitMinutesForProjectSize', () => {
  it('defaults to a ~10min band for modest packs', () => {
    expect(
      scriptWaitMinutesForProjectSize({
        castCount: 4,
        locationCount: 3,
        propCount: 2,
        sceneCount: 4,
        beatBudget: 8,
      }),
    ).toBe(10);
    expect(scriptWaitLabel(10)).toBe('~10min wait');
  });

  it('uses a ~30min band for large packs', () => {
    expect(
      scriptWaitMinutesForProjectSize({
        castCount: 12,
        locationCount: 12,
        propCount: 8,
        sceneCount: 14,
        beatBudget: 'auto',
      }),
    ).toBe(30);
    expect(scriptWaitLabel(30)).toBe('~30min wait');
  });
});
