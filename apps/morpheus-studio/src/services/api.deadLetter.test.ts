import { describe, expect, it } from 'vitest';

import { isDeadLetteredJobError } from './api';

describe('isDeadLetteredJobError', () => {
  it('matches the sidecar 409 body the spawn guard raises', () => {
    // Exactly what web/sidecar_app.py puts in detail.message, which fetchApi
    // flattens into Error.message.
    const err = new Error(
      "Worker 'atom_outline' is dead-lettered. " +
        'POST /api/projects/interknotted_123/workers/atom_outline/clear-failure ' +
        'to clear the failure before re-queuing.',
    );
    expect(isDeadLetteredJobError(err)).toBe(true);
  });

  it('matches the raw error code if the message is not flattened', () => {
    expect(isDeadLetteredJobError(new Error('job_dead_lettered'))).toBe(true);
  });

  it('does not swallow unrelated failures', () => {
    expect(isDeadLetteredJobError(new Error('Not enough credits to run this step.'))).toBe(false);
    expect(isDeadLetteredJobError(new Error('HTTP 500'))).toBe(false);
    expect(isDeadLetteredJobError(null)).toBe(false);
    expect(isDeadLetteredJobError(undefined)).toBe(false);
  });
});
