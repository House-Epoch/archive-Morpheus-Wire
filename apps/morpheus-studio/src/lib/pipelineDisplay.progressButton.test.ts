import { describe, expect, it } from 'vitest';
import {
  isOutlineJobPending,
  outlineWaitLabel,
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

describe('outline wait helpers', () => {
  it('treats draft/onboarding/generating_assets as outline-pending', () => {
    expect(isOutlineJobPending('generating_assets')).toBe(true);
    expect(isOutlineJobPending('onboarding')).toBe(true);
    expect(isOutlineJobPending('draft')).toBe(true);
    expect(isOutlineJobPending('skeleton_review')).toBe(false);
    expect(outlineWaitLabel()).toBe('~5min wait');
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
    expect(state.transport).toBeNull();
  });

  it('soft-floors outline fill on cold project start with no measured progress', () => {
    const state = progressButtonState({
      status: 'generating_assets',
      projectProgress: 0,
      workerProgress: null,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('outlining');
    expect(state.fillPercent).toBe(8);
  });

  it('soft-floors outlining when workers are active before status flips', () => {
    const state = progressButtonState({
      status: 'onboarding',
      projectProgress: 0,
      workerProgress: 5,
      hasActiveWorkers: true,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('outlining');
    expect(state.fillPercent).toBe(5);
  });

  it('uses the higher of worker and project progress', () => {
    const state = progressButtonState({
      status: 'generating_assets',
      projectProgress: 40,
      workerProgress: 12,
    });
    expect(state.fillPercent).toBe(40);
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
    expect(state.transport).toBeNull();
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
    expect(state.transport).toBeNull();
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
    expect(state.transport).toBeNull();
  });

  it('exposes play transport while frame stills are generating', () => {
    const state = progressButtonState({
      status: 'generating_frames',
      projectProgress: 40,
      workerProgress: 55,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('framing');
    expect(state.label).toBe('framing');
    expect(state.transport).toBe('playing');
    expect(state.fillPercent).toBe(55);
  });

  it('exposes play transport while film clips are generating', () => {
    const state = progressButtonState({
      status: 'generating_video',
      projectProgress: 80,
      workerProgress: 12,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('produce');
    expect(state.transport).toBe('playing');
  });

  it('freezes paused frame/video stage with pause transport', () => {
    const state = progressButtonState({
      status: 'generating_frames',
      projectProgress: 62,
      workerProgress: 62,
      isPaused: true,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('framing');
    expect(state.transport).toBe('paused');
    expect(state.fillPercent).toBe(62);
    expect(state.label).toBe('framing');
  });

  it('does not offer transport on scripting generation', () => {
    const state = progressButtonState({
      status: 'generating_script',
      projectProgress: 30,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('scripting');
    expect(state.transport).toBeNull();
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
