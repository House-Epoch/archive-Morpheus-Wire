import { afterEach, expect, it, vi } from 'vitest';
import API, { type ProductionRun } from './api';

afterEach(() => vi.restoreAllMocks());

const run: ProductionRun = {
  run_id: 'run-1', version: 3, status: 'ready', context_reference: {},
  context: { format: 'ms.director_runtime/v1', mode: 'ms.director', project_id: 'project-1',
    authoring_revision: 'story-1', revision_stamp: {}, review_policy: 'automatic_clear', refs: {}, prerequisites: [] },
};

it.each([false, true])('refuses direct resume while a replacement needs authorization (conflicting resolution: %s)', async conflicting => {
  vi.spyOn(API.productionRuns, 'current').mockResolvedValue({ enabled: true, run });
  vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [], diagnostic: {
    job_id: 'job-1', message: 'Original charge remains uncertain.', reference: {},
    replacement: { attempt_id: 'attempt-1', stage: 'frames', failure_kind: 'provider_response_unavailable' },
    ...(conflicting ? { resolution: { action: 'resume_authorized_replacement' as const, stage: 'clips' as const } } : {}),
  } });
  const approve = vi.spyOn(API.productionRuns, 'approveStage');
  await expect(API.productionRuns.startFromProject('project-1')).rejects.toThrow('authorize the replacement');
  expect(approve).not.toHaveBeenCalled();
});

it('resumes the exact stage after durable replacement authorization', async () => {
  vi.spyOn(API.productionRuns, 'current').mockResolvedValue({ enabled: true, run });
  vi.spyOn(API.productionRuns, 'get').mockResolvedValue({ run, budget: {}, reviews: [], diagnostic: {
    job_id: 'job-1', message: 'Replacement authorized.', reference: {},
    resolution: { action: 'resume_authorized_replacement', stage: 'clips' },
  } });
  const approve = vi.spyOn(API.productionRuns, 'approveStage').mockResolvedValue({});
  await API.productionRuns.startFromProject('project-1', 'frames');
  expect(approve).toHaveBeenCalledExactlyOnceWith('project-1', run, 'clips');
});
