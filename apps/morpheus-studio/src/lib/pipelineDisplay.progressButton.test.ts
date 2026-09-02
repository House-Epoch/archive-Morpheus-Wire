import { describe, expect, it } from 'vitest';
import {
  formatEtaCompact,
  isOutlineJobPending,
  outlineWaitLabel,
  progressButtonState,
  progressDetailLabels,
  progressWaveForStatus,
  scriptWaitLabel,
  scriptWaitMinutesForProjectSize,
  sliceFillPercent,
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
  it('fills solid outlining text while generating', () => {
    const state = progressButtonState({
      status: 'generating_assets',
      projectProgress: 10,
      workerProgress: 16,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('outlining');
    expect(state.label).toBe('outlining');
    // 16 sits in the outlining slice 0–20 → 80% of the word, not 16% of the film.
    expect(state.fillPercent).toBe(80);
    expect(state.indeterminate).toBe(false);
    expect(state.transport).toBeNull();
  });

  it('reports a true zero (never a fabricated floor) on cold project start', () => {
    const state = progressButtonState({
      status: 'generating_assets',
      projectProgress: 0,
      workerProgress: null,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('outlining');
    expect(state.fillPercent).toBe(0);
    // The button still reads as "started" — via motion, not a fake number.
    expect(state.indeterminate).toBe(true);
  });

  it('marks queued work with no measured progress as indeterminate', () => {
    const state = progressButtonState({
      status: 'onboarding',
      projectProgress: 0,
      workerProgress: 0,
      hasActiveWorkers: true,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('outlining');
    expect(state.fillPercent).toBe(0);
    expect(state.indeterminate).toBe(true);
  });

  it('drops the indeterminate treatment as soon as real progress arrives', () => {
    const state = progressButtonState({
      status: 'onboarding',
      projectProgress: 0,
      workerProgress: 5,
      hasActiveWorkers: true,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('outlining');
    // 5 sits in the outlining slice 0–20 → 25% of the word.
    expect(state.fillPercent).toBe(25);
    expect(state.indeterminate).toBe(false);
  });

  it('never marks review / export states as indeterminate', () => {
    expect(progressButtonState({ status: 'video_review' }).indeterminate).toBe(false);
    expect(progressButtonState({ status: 'complete' }).indeterminate).toBe(false);
    expect(
      progressButtonState({ status: 'generating_frames', hasFailed: true }).indeterminate,
    ).toBe(false);
  });

  it('uses the higher of worker and project progress, remapped into the wave slice', () => {
    const state = progressButtonState({
      status: 'generating_assets',
      projectProgress: 16,
      workerProgress: 12,
    });
    // max(16, 12) = 16 inside outlining 0–20 → 80.
    expect(state.fillPercent).toBe(80);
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
    expect(state.mode).toBe('complete');
    expect(state.wave).toBe('produce');
    expect(state.label).toBe('complete');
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
      projectProgress: 70,
      workerProgress: 73,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('framing');
    expect(state.label).toBe('framing');
    expect(state.transport).toBe('playing');
    // 73 sits in the framing slice 70–75 → 60% of the word.
    expect(state.fillPercent).toBe(60);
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

  it('freezes paused frame/video stage with a resume transport', () => {
    const state = progressButtonState({
      status: 'generating_frames',
      projectProgress: 72,
      workerProgress: 72,
      isPaused: true,
    });
    expect(state.mode).toBe('progress');
    expect(state.wave).toBe('framing');
    expect(state.transport).toBe('paused');
    // 72 sits in the framing slice 70–75 → 40% of the word.
    expect(state.fillPercent).toBe(40);
    expect(state.label).toBe('resume');
    expect(state.indeterminate).toBe(false);
  });

  it('keeps a paused stage at its real fill, even at zero', () => {
    const state = progressButtonState({
      status: 'generating_video',
      projectProgress: 0,
      workerProgress: 0,
      isPaused: true,
    });
    expect(state.fillPercent).toBe(0);
    expect(state.transport).toBe('paused');
    // Paused is not "waiting for a first report" — no motion treatment.
    expect(state.indeterminate).toBe(false);
  });

  it('offers resume for a paused reference build without making casting pausable while running', () => {
    const paused = progressButtonState({
      status: 'generating_references',
      workerProgress: 100,
      isPaused: true,
    });
    expect(paused.mode).toBe('progress');
    expect(paused.wave).toBe('casting');
    expect(paused.label).toBe('resume');
    expect(paused.transport).toBe('paused');
    expect(paused.indeterminate).toBe(false);

    const running = progressButtonState({
      status: 'generating_references',
      workerProgress: 50,
    });
    expect(running.transport).toBeNull();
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

describe('progressDetailLabels', () => {
  it('renders the backend sub-counter as "17/26 frames"', () => {
    expect(
      progressDetailLabels({
        subProgress: { kind: 'frames_composed', done: 17, expected: 26 },
        etaSeconds: null,
      }),
    ).toEqual({ counter: '17/26 frames', eta: null });
  });

  it('maps every known enumerable kind onto operator vocabulary', () => {
    const kinds = [
      ['scenes_written', 'scenes'],
      ['frame_contracts', 'shots'],
      ['reference_entities', 'references'],
      ['frames_composed', 'frames'],
      ['clips_rendered', 'clips'],
      ['future_kind', 'future kind'],
    ] as const;
    for (const [kind, label] of kinds) {
      expect(
        progressDetailLabels({ subProgress: { kind, done: 1, expected: 2 } }).counter,
      ).toBe(`1/2 ${label}`);
    }
  });

  it('renders the backend ETA compactly', () => {
    expect(progressDetailLabels({ etaSeconds: 240 }).eta).toBe('~4m left');
    expect(progressDetailLabels({ subProgress: null, etaSeconds: 20 }).eta).toBe('~20s left');
    expect(formatEtaCompact(75)).toBe('~1m left');
    expect(formatEtaCompact(3900)).toBe('~1h 5m left');
    expect(formatEtaCompact(0)).toBeNull();
    expect(formatEtaCompact(Number.NaN)).toBeNull();
  });

  it('rolls hour boundaries up instead of emitting 60 minutes', () => {
    expect(formatEtaCompact(3599)).toBe('~1h left');
    expect(formatEtaCompact(7199)).toBe('~2h left');
    expect(formatEtaCompact(3540)).toBe('~59m left');
  });

  it('returns nulls when the backend has not populated either signal', () => {
    expect(progressDetailLabels({})).toEqual({ counter: null, eta: null });
    expect(progressDetailLabels({ subProgress: null, etaSeconds: null })).toEqual({
      counter: null,
      eta: null,
    });
  });

  it('ignores sentinel kinds and zero-expected counters', () => {
    expect(
      progressDetailLabels({ subProgress: { kind: 'failure', lastFailureMessage: 'boom' } })
        .counter,
    ).toBeNull();
    expect(progressDetailLabels({ subProgress: { kind: 'paused' } }).counter).toBeNull();
    expect(progressDetailLabels({ subProgress: { kind: 'stalled' } }).counter).toBeNull();
    expect(
      progressDetailLabels({ subProgress: { kind: 'status_unavailable' } }).counter,
    ).toBeNull();
    expect(
      progressDetailLabels({ subProgress: { kind: 'frames_composed', done: 0, expected: 0 } })
        .counter,
    ).toBeNull();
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

describe('an open gate outranks a non-blocking failure', () => {
  // Observed live on railway-dev 2026-07-24: reference_build stamped every
  // cast/prop/location and the project advanced to reference_review, but one
  // cast age variant returned empty_output so the job row went to error. The
  // button offered only "Retry failed project", leaving the operator no way to
  // move forward through a gate that had legitimately opened.
  it('offers approve, not retry, when the review gate is open', () => {
    const state = progressButtonState({
      status: 'reference_review',
      projectProgress: 58,
      hasFailed: true,
    });
    expect(state.mode).toBe('approve');
    expect(state.hadFailure).toBe(true);
  });

  it('offers approve when canApprove is set despite a failure', () => {
    const state = progressButtonState({
      status: 'generating_references',
      canApprove: true,
      hasFailed: true,
    });
    expect(state.mode).toBe('approve');
    expect(state.hadFailure).toBe(true);
  });

  it('still retries when the gate is NOT open', () => {
    const state = progressButtonState({
      status: 'generating_frames',
      projectProgress: 70,
      hasFailed: true,
    });
    expect(state.mode).toBe('retry');
  });

  it('does not flag hadFailure on a clean gate', () => {
    const state = progressButtonState({ status: 'script_review', projectProgress: 66 });
    expect(state.mode).toBe('approve');
    expect(state.hadFailure).toBe(false);
  });
});

describe('generating_assets is emitted at two different ladder points', () => {
  // ensemble_phase_status emits `generating_assets` once before any scene
  // exists (atom_outline running) and again after the outline gate is approved
  // while spatial builds (preproduction_build). Collapsing both to 'outlining'
  // made approving the gate read as bouncing straight back into the stage the
  // user had just signed off.
  it('reads as outlining while atom_outline is still running', () => {
    expect(progressWaveForStatus('generating_assets', 1)).toBe('outlining');
  });

  it('reads as casting once preproduction_build owns the phase', () => {
    expect(progressWaveForStatus('generating_assets', 3)).toBe('casting');
  });

  it('defaults to outlining when no active phase is known', () => {
    expect(progressWaveForStatus('generating_assets')).toBe('outlining');
    expect(progressWaveForStatus('generating_assets', null)).toBe('outlining');
  });

  it('keeps the rest of stage 2 on the casting wave', () => {
    expect(progressWaveForStatus('generating_references')).toBe('casting');
    expect(progressWaveForStatus('reference_review')).toBe('casting');
  });

  it('leaves the outline gate itself on outlining', () => {
    expect(progressWaveForStatus('skeleton_review')).toBe('outlining');
    expect(progressWaveForStatus('onboarding')).toBe('outlining');
  });

  it('surfaces the post-approval stage as casting through the button state', () => {
    const state = progressButtonState({
      status: 'generating_assets',
      projectProgress: 30,
      hasActiveWorkers: true,
      activeTargetPhase: 3,
    });
    expect(state.wave).toBe('casting');
  });
});

describe('sliceFillPercent — each wave owns the word', () => {
  it('fills the current word from an in-lane counter, not the global staircase', () => {
    expect(
      sliceFillPercent({
        wave: 'framing',
        measured: 70,
        done: 13,
        expected: 26,
      }),
    ).toBe(50);
  });

  it('stops short of 100 so the last unit does not look like the gate already opened', () => {
    expect(
      sliceFillPercent({
        wave: 'framing',
        measured: 74,
        done: 26,
        expected: 26,
      }),
    ).toBe(96);
  });

  it('remaps a staircase number into the wave band when there is no counter', () => {
    // framing 70–75: 72.5 would be 50; 73 is 60.
    expect(sliceFillPercent({ wave: 'framing', measured: 73 })).toBe(60);
    expect(sliceFillPercent({ wave: 'outlining', measured: 10 })).toBe(50);
    expect(sliceFillPercent({ wave: 'scripting', measured: 64 })).toBe(50);
  });
});

describe('currentActivity clip counter', () => {
  // The worker row observed live on 2026-09-01: message "Rendering video
  // clips... - artifacts 2/7", progress 85, no subProgress. With the per-clip
  // [ACTIVITY] marker the row now also carries this pointer.
  const clipActivity = {
    kind: 'clip',
    id: 'clip_scene_0003',
    action: 'render',
    done: 2,
    total: 7,
  };

  it('labels the clip in flight when the lane has no subProgress counter', () => {
    expect(progressDetailLabels({ subProgress: null, currentActivity: clipActivity }).counter).toBe(
      'clip 3/7',
    );
  });

  it('lets an enumerable subProgress counter win over the activity pointer', () => {
    const detail = progressDetailLabels({
      subProgress: { kind: 'clips_rendered', done: 2, expected: 7 },
      currentActivity: clipActivity,
    });
    expect(detail.counter).toBe('2/7 clips');
  });

  it('ignores activity markers that carry no total', () => {
    const liveness = { kind: 'storyatom', id: 'vendor', action: 'running', done: 0, total: 0 };
    expect(progressDetailLabels({ currentActivity: liveness }).counter).toBeNull();
    expect(progressDetailLabels({ currentActivity: { kind: 'frame', id: 'f_1', action: 'generate' } }).counter).toBeNull();
  });

  it('never reports a position past the total', () => {
    expect(progressDetailLabels({ currentActivity: { ...clipActivity, done: 7 } }).counter).toBe(
      'clip 7/7',
    );
  });

  it('drives the produce fill from the clip counter instead of reading indeterminate', () => {
    const state = progressButtonState({
      status: 'generating_video',
      projectProgress: 85,
      workerProgress: 85,
      hasActiveWorkers: true,
      activeTargetPhase: 6,
      currentActivity: clipActivity,
    });
    expect(state.wave).toBe('produce');
    expect(state.indeterminate).toBe(false);
    expect(state.fillPercent).toBeGreaterThan(20);
    expect(state.fillPercent).toBeLessThan(40);

    const silent = progressButtonState({
      status: 'generating_video',
      projectProgress: 85,
      workerProgress: 85,
      hasActiveWorkers: true,
      activeTargetPhase: 6,
      currentActivity: null,
    });
    expect(silent.indeterminate).toBe(true);
  });
});
