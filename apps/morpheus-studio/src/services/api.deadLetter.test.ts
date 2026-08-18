import { describe, expect, it } from 'vitest';

import { ApiProblemError, isDeadLetteredJobError } from './api';

describe('isDeadLetteredJobError', () => {
  it('matches the stable sidecar problem code', () => {
    const err = new ApiProblemError({
      status: 409,
      code: 'job_dead_lettered',
      detail: "Worker 'atom_outline' is dead-lettered.",
      action: 'clear_failure',
    });
    expect(isDeadLetteredJobError(err)).toBe(true);
  });

  it('does not classify prose as a contract code', () => {
    expect(isDeadLetteredJobError(new Error('job_dead_lettered'))).toBe(false);
    expect(isDeadLetteredJobError(new Error("Worker is dead-lettered; clear-failure"))).toBe(false);
  });

  it('does not swallow unrelated failures', () => {
    expect(isDeadLetteredJobError(new Error('Not enough credits to run this step.'))).toBe(false);
    expect(isDeadLetteredJobError(new Error('HTTP 500'))).toBe(false);
    expect(isDeadLetteredJobError(null)).toBe(false);
    expect(isDeadLetteredJobError(undefined)).toBe(false);
  });
});
