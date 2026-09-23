import { describe, expect, it } from 'vitest';
import { applyProgressiveRunEvent, emptyProgressiveRun, normalizeProgressiveRunEvent, settledRunCost } from './progressiveRun';

const event = (sequence: number, kind: 'story_atom' | 'reference_asset' | 'frame' | 'video_clip' | 'settled_operation', extra = {}) => ({
  scope: 'run' as const,
  runId: 'run-1',
  eventId: `${kind}-${sequence}`,
  sequence,
  kind,
  durable: true as const,
  ...extra,
});

describe('progressive run projection', () => {
  it('retains ordered Story Atom, references, and frames as they arrive', () => {
    let projection = emptyProgressiveRun();
    projection = applyProgressiveRunEvent(projection, event(1, 'story_atom', { payload: { step: 'chrono' } }));
    projection = applyProgressiveRunEvent(projection, event(2, 'reference_asset', { artifactId: 'cast_1' }));
    projection = applyProgressiveRunEvent(projection, event(3, 'frame', { artifactId: 'frame_1' }));
    expect(projection.storyAtom).toHaveLength(1);
    expect(projection.references.has('cast_1')).toBe(true);
    expect(projection.frames.has('frame_1')).toBe(true);
  });

  it('uses generated-media UUIDs as frame and clip preview identities', () => {
    const frameId = '11111111-1111-4111-8111-111111111111';
    const clipId = '22222222-2222-4222-8222-222222222222';
    const frame = normalizeProgressiveRunEvent({event_id: 'frame-1', sequence: 1,
      kind: 'frame', artifact_id: frameId, metadata: {target_id: 'scene-1'}})!;
    const clip = normalizeProgressiveRunEvent({event_id: 'clip-1', sequence: 2,
      kind: 'video_clip', artifact_id: clipId, metadata: {target_id: 'clip-1'}})!;
    let projection = emptyProgressiveRun();
    projection = applyProgressiveRunEvent(projection, frame);
    projection = applyProgressiveRunEvent(projection, clip);
    expect([...projection.frames.keys()]).toEqual([frameId]);
    expect([...projection.videoClips.keys()]).toEqual([clipId]);
  });

  it('ignores duplicate and stale reconnect events', () => {
    let projection = emptyProgressiveRun();
    const first = event(1, 'frame', { artifactId: 'frame_1' });
    projection = applyProgressiveRunEvent(projection, first);
    expect(applyProgressiveRunEvent(projection, first)).toBe(projection);
    expect(applyProgressiveRunEvent(projection, event(0, 'frame', { artifactId: 'old' }))).toBe(projection);
  });

  it('keeps project and run cursors independent and accepts a new run sequence', () => {
    let projection = emptyProgressiveRun();
    projection = applyProgressiveRunEvent(projection, {
      ...event(1, 'story_atom'), scope: 'project', runId: undefined, eventId: 'project:step-1',
    });
    projection = applyProgressiveRunEvent(projection, event(1, 'frame', { artifactId: 'frame-1' }));
    expect(projection.storyAtom).toHaveLength(1);
    expect(projection.frames.has('frame-1')).toBe(true);
    projection = applyProgressiveRunEvent(projection, event(1, 'video_clip', {
      runId: 'run-2', eventId: 'run:clip-1', artifactId: 'clip-1',
    }));
    expect(projection.runId).toBe('run-2');
    expect(projection.runSequence).toBe(1);
    expect(projection.videoClips.has('clip-1')).toBe(true);
  });

  it('counts settled operations once and excludes unsettled values', () => {
    let projection = emptyProgressiveRun();
    projection = applyProgressiveRunEvent(projection, event(1, 'settled_operation', {
      settlement: { usageJobId: 'job-1', creditFee: 4, providerActualCostUsd: 0.2 },
    }));
    const duplicate = { ...event(2, 'settled_operation'), settlement: { usageJobId: 'job-1', creditFee: 4, providerActualCostUsd: 0.2 } };
    projection = applyProgressiveRunEvent(projection, duplicate);
    expect(settledRunCost(projection)).toEqual({ creditFee: 4, providerActualCostUsd: 0.2 });
  });

  it('projects a durable director settlement emitted with the persisted camelCase contract', () => {
    const normalized = normalizeProgressiveRunEvent({
      scope: 'run',
      run_id: 'run-1',
      event_id: 'director_cost_settled:job-2:attempt-2',
      sequence: 4,
      kind: 'director_cost_settled',
      metadata: {
        format: 'ms.media_cost_settled/v1',
      settlement: {
          usageJobId: 'job-2',
          attemptId: 'attempt-2',
          operationId: 'operation-2',
          creditFee: 7,
          providerActualCostUsd: 0.25,
          costRoutes: [{ component: 'media', basis: 'provider_invoice' }],
        },
      },
    });
    expect(normalized).not.toBeNull();
    let projection = emptyProgressiveRun();
    projection = applyProgressiveRunEvent(projection, normalized!);
    expect(settledRunCost(projection)).toEqual({ creditFee: 7, providerActualCostUsd: 0.25 });
    expect(projection.settlements.get('operation-2:attempt-2:job-2')?.attemptId).toBe('attempt-2');
  });

  it('keeps separate operations that share a usage job and clears run-scoped state on run change', () => {
    let projection = emptyProgressiveRun();
    projection = applyProgressiveRunEvent(projection, event(1, 'settled_operation', {
      settlement: { usageJobId: 'job-1', attemptId: 'attempt-1', operationId: 'op-1', creditFee: 2, providerActualCostUsd: 0.1 },
    }));
    projection = applyProgressiveRunEvent(projection, event(2, 'settled_operation', {
      settlement: { usageJobId: 'job-1', attemptId: 'attempt-2', operationId: 'op-2', creditFee: 3, providerActualCostUsd: 0.2 },
    }));
    expect(projection.settlements.size).toBe(2);
    projection = applyProgressiveRunEvent(projection, event(1, 'frame', { runId: 'run-2', eventId: 'run:frame-2', artifactId: 'frame-2' }));
    expect(projection.settlements.size).toBe(0);
    expect(projection.frames.has('frame-2')).toBe(true);
  });

  it('keeps projection work bounded by unique event identities during replay', () => {
    let projection = emptyProgressiveRun();
    for (let sequence = 1; sequence <= 1000; sequence += 1) {
      projection = applyProgressiveRunEvent(projection, event(sequence, 'video_clip', {
        eventId: `run:clip-${sequence}`,
        artifactId: `clip-${sequence}`,
      }));
    }
    const replay = applyProgressiveRunEvent(projection, event(1001, 'video_clip', {
      eventId: 'run:clip-1000', artifactId: 'clip-1000',
    }));
    expect(replay).toBe(projection);
    expect(projection.videoClips.size).toBe(1000);
    expect(projection.runSequence).toBe(1000);
  });
});
