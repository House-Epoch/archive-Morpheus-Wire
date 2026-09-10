import { describe, expect, it } from 'vitest';

import { ApiProblemError, isAuthoringPackageBlock } from './api';

describe('ApiProblemError', () => {
  it('retains typed revision and recovery extensions', () => {
    const error = new ApiProblemError({
      status: 409,
      code: 'authoring_revision_mismatch',
      detail: 'Story changes were detected.',
      state: 'replanning',
      action: 'replan',
      retryable: true,
      revisions: { current: 'B', expected: 'A', match: false },
      correlation_id: 'corr-1',
    });

    expect(error.message).toBe('Story changes were detected.');
    expect(error.code).toBe('authoring_revision_mismatch');
    expect(error.status).toBe(409);
    expect(error.problem.state).toBe('replanning');
    expect(error.problem.revisions).toEqual({ current: 'B', expected: 'A', match: false });
    expect(error.problem.correlation_id).toBe('corr-1');
  });

  it('treats an unfinished authoring package as a hard block', () => {
    expect(
      isAuthoringPackageBlock(
        new ApiProblemError({
          status: 409,
          code: 'storyatom_package_incomplete',
          detail: 'authoring_incomplete@viewer_agent:main',
        }),
      ),
    ).toBe(true);
    expect(
      isAuthoringPackageBlock(
        new ApiProblemError({
          status: 500,
          detail: 'Unexpected',
        }),
      ),
    ).toBe(false);
  });

  it('prefers the safe display extension over technical detail', () => {
    const error = new ApiProblemError({
      status: 503,
      code: 'worker_unavailable',
      detail: 'provider_sdk.ConnectionError at /private/runtime/path',
      displayMessage: 'Generation is temporarily unavailable. Try again.',
    });

    expect(error.message).toBe('Generation is temporarily unavailable. Try again.');
    expect(error.problem.detail).toContain('provider_sdk.ConnectionError');
  });
});
