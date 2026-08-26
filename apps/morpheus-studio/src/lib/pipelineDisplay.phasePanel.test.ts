import { describe, expect, it } from 'vitest';

import {
  OUTLINE_JOB_KEYS,
  humanizeMissingMediaRetry,
  humanizeWorkerFailure,
  phasePanelState,
} from './pipelineDisplay';

const failedOutlineWorker = {
  id: 'atom_outline',
  status: 'error',
  message:
    "Pipeline job failed (exit 1): UnicodeDecodeError: 'utf-8' codec can't decode byte 0x89 in position 0",
};

const outline = (
  input: Omit<Parameters<typeof phasePanelState>[0], 'jobKeys'>,
) => phasePanelState({ ...input, jobKeys: OUTLINE_JOB_KEYS });

describe('humanizeWorkerFailure', () => {
  it('never leaks a raw decode error to a member', () => {
    const copy = humanizeWorkerFailure(failedOutlineWorker.message);
    expect(copy).not.toMatch(/UnicodeDecodeError|0x89|utf-8/i);
    expect(copy).toMatch(/one of your files couldn't be read/i);
  });

  it('maps Replicate high-demand leftovers to the rate-limit sentence', () => {
    expect(
      humanizeWorkerFailure(
        'replicate.exceptions.ModelRateLimitError: Service is currently unavailable due to high demand. Please try again later.',
      ),
    ).toBe('Things are busy right now. Try again in a minute.');
    expect(humanizeWorkerFailure('provider_transient leftover packages pkg_xtr_ernie_freeman')).toBe(
      'Things are busy right now. Try again in a minute.',
    );
  });

  it('maps leftover Story Atom clips to the wait sentence', () => {
    expect(
      humanizeWorkerFailure('waiting_for_story_atom leftover clips clip_scene_0002_0002'),
    ).toBe('Some clips are waiting for Story Atom. Ready clips already rendered.');
  });

  it('maps the new phase-0 guard message', () => {
    expect(
      humanizeWorkerFailure('ValueError: onboarding sourceFiles declares no readable narrative source (1 entry)'),
    ).toMatch(/No readable story file/i);
  });

  it('collapses unknown tracebacks instead of showing them', () => {
    const copy = humanizeWorkerFailure('Traceback (most recent call last): ... RuntimeError: boom');
    expect(copy).toBe('Something went wrong. Try again.');
  });

  it('does not expose a provider brand from otherwise plain prose', () => {
    expect(humanizeWorkerFailure('Replicate rejected every frame')).toBe(
      'Something went wrong. Try again.',
    );
  });

  it('never pastes a raw Supabase failure onto the page', () => {
    // Seen live in the top bar on a finished comic — the retry button's
    // tooltip and its screen-reader label were the whole wire response.
    const raw =
      'Worker error: Supabase request failed: PUT /storage/v1/object/project-assets/'
      + 'interknotted_issue_1/comic/export/pages.zip -> 400 {"statusCode":"413",'
      + '"error":"Payload too large","message":"The object exceeded the maximum allowed size",'
      + '"code":"EntityTooLarge"}';
    const copy = humanizeWorkerFailure(raw);

    expect(copy).not.toMatch(/storage\/v1|statusCode|EntityTooLarge|\{"/);
    expect(copy).toMatch(/too big to package/i);
  });

  it('collapses any other message still carrying wire debris', () => {
    expect(humanizeWorkerFailure('GET /rest/v1/foo -> 500 {"hint":null}')).toBe(
      'Something went wrong. Try again.',
    );
    expect(humanizeWorkerFailure('failed: https://example.supabase.co/x')).toBe(
      'Something went wrong. Try again.',
    );
  });

  it('still lets a plain human sentence through untouched', () => {
    expect(humanizeWorkerFailure('The scene had no dialogue to render.')).toBe(
      'The scene had no dialogue to render.',
    );
  });

  it('falls back to a plain sentence when there is no message', () => {
    expect(humanizeWorkerFailure(null)).toBe('This stopped before it finished.');
  });

  it('names the exact missing still instead of leaking an httpx line', () => {
    expect(
      humanizeMissingMediaRetry(
        'Pipeline job failed (exit 1, unknown): INFO httpx: HTTP Request: POST https://api.x.ai/v1/chat/completions "HTTP/1.1 200 OK"',
        ['frame_scene_0004_0011'],
      ),
    ).toBe('1 frame still needs to be drawn. Try again.');
  });
});

describe('phasePanelState', () => {
  it('reports failed when the outline job errored — the Interknotted case', () => {
    // Project status stays `generating_assets` after the job dies, which is
    // exactly why deriving from status alone said "generating" forever.
    const state = outline({
      status: 'generating_assets',
      workers: [failedOutlineWorker],
      hasContent: false,
    });
    expect(state.kind).toBe('failed');
    expect(state.reason).toMatch(/one of your files couldn't be read/i);
  });

  it('still reports pending while the job is actually running', () => {
    const state = outline({
      status: 'generating_assets',
      workers: [{ id: 'atom_outline', status: 'running', message: 'Running Story Atom outline' }],
      hasContent: false,
    });
    expect(state.kind).toBe('pending');
    expect(state.reason).toBeNull();
  });

  it('treats an authoring revision refresh as pending, not as a failed phase', () => {
    const state = outline({
      status: 'generating_assets',
      workers: [{
        ...failedOutlineWorker,
        execution: {
          state: 'replanning',
          readiness: 'stale',
          reasonCode: 'authoring_revision_mismatch',
          displayMessage: 'Story changes were detected. The generation plan is being refreshed.',
          action: 'replan',
          retryable: true,
        },
      }],
      hasContent: false,
    });
    expect(state).toEqual({ kind: 'pending', reason: null });
  });

  it('uses the typed safe failure copy without parsing provider prose', () => {
    const state = outline({
      status: 'generating_assets',
      workers: [{
        ...failedOutlineWorker,
        message: 'provider_sdk.InternalFailure: secret path',
        execution: {
          state: 'failed',
          reasonCode: 'execution_failed',
          displayMessage: 'This step stopped before it finished.',
          action: 'retry',
          retryable: true,
        },
      }],
      hasContent: false,
    });
    expect(state).toEqual({
      kind: 'failed',
      reason: 'This step stopped before it finished.',
    });
  });

  it('does not flash failure while a retry of the same job is in flight', () => {
    const state = outline({
      status: 'generating_assets',
      workers: [failedOutlineWorker, { id: 'atom_outline', status: 'queued', message: 'Requeued' }],
      hasContent: false,
    });
    expect(state.kind).toBe('pending');
  });

  it('ignores a failed /workers poll (connectivity, not a failed job)', () => {
    const state = outline({
      status: 'generating_assets',
      workers: [
        {
          id: 'pipeline-queue-status',
          status: 'error',
          message: 'Pipeline queue status unavailable',
          subProgress: { kind: 'status_unavailable', retryable: false },
        },
      ],
      hasContent: false,
    });
    expect(state.kind).toBe('pending');
  });

  it('keeps committed content visible when a LATER phase fails', () => {
    const state = outline({
      status: 'generating_references',
      workers: [{ id: 'reference_build', status: 'error', message: 'reference render failed' }],
      hasContent: true,
    });
    expect(state.kind).toBe('ready');
    expect(state.reason).toBeNull();
  });

  it('honours the retired skeleton_generation alias', () => {
    // Queue rows outlive deploys and the backend still treats this key as an
    // outline job. Missing it would fall through to the status-derived
    // fallback and recreate the "Outline is generating" hang.
    const state = outline({
      status: 'generating_assets',
      workers: [{ ...failedOutlineWorker, id: 'skeleton_generation' }],
      hasContent: false,
    });
    expect(state.kind).toBe('failed');
  });

  it('does not blame the outline for another phase failing', () => {
    // Without job-key scoping, any project-wide error became "Outline failed".
    const state = outline({
      status: 'generating_assets',
      workers: [{ id: 'video_generation', status: 'error', message: 'clip render failed' }],
      hasContent: false,
    });
    expect(state.kind).toBe('pending');
  });

  it('does not let an unrelated running job mask the outline failure', () => {
    // Without job-key scoping, any in-flight worker suppressed the failure.
    const state = outline({
      status: 'generating_assets',
      workers: [failedOutlineWorker, { id: 'project_cover', status: 'running', message: 'cover art' }],
      hasContent: false,
    });
    expect(state.kind).toBe('failed');
  });

  it('falls back to project status when there are no job rows at all', () => {
    expect(outline({ status: 'generating_assets', workers: [] }).kind).toBe('pending');
    expect(outline({ status: 'skeleton_review', workers: [] }).kind).toBe('empty');
    expect(outline({ status: 'skeleton_review', workers: null }).kind).toBe('empty');
  });
});
