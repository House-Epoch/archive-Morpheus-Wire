import { webcrypto } from 'node:crypto';
import { beforeEach, afterEach, expect, it, vi } from 'vitest';
import { captureEditObservation, observeEditWorkspace, publishObservedEdit,
  publishNativeStage, resetEditCommandState, type EditAuthoritySnapshot } from './checkpointEdits';

function authority(revision = 1, owner = 'owner-one'): EditAuthoritySnapshot {
  return { ownerUserId: owner, approvalRevision: revision, sourceAssets: [{ assetId: 'source' }],
    sourceContext: { launch_input_revision: 'source-v1' }, nativeRun: null,
    publications: [{ gate: 'timeline', publicationId: '11111111-1111-4111-8111-111111111111',
      inputRevision: 'i1', outputRevision: 'o1', reviewAssets: [{ assetId: 'proof' }] }],
    humanEditPolicies: [{ path_pattern: '^logs/ui_timeline_overrides[.]json$', gate: 'timeline' },
      { path_pattern: '^frames/composed/f_one_gen[.]jpg$', gate: 'timeline' }] };
}
function observe(revision = 1, owner = 'owner-one'): void {
  observeEditWorkspace('project', authority(revision, owner), [{ id: 'f_one' }]);
}
beforeEach(() => { vi.stubGlobal('crypto', webcrypto); sessionStorage.clear(); resetEditCommandState(); observe(); });
afterEach(() => vi.unstubAllGlobals());

it('retains the original observed envelope and command after lost ACK and refresh', async () => {
  const headers: Record<string, string>[] = [];
  const send = vi.fn(async (h: Record<string, string>) => {
    headers.push(h); if (headers.length === 1) throw new Error('network acknowledgement lost'); return 'accepted';
  });
  await expect(publishObservedEdit('project', 'hero', { beatId: 'beat', frameId: 'f_one' }, send)).rejects.toThrow('lost');
  resetEditCommandState(); observe(2);
  expect(await publishObservedEdit('project', 'hero', { beatId: 'beat', frameId: 'f_one' }, send)).toBe('accepted');
  expect(headers[1]).toEqual(headers[0]);
  expect(JSON.parse(headers[1]['X-Morpheus-Edit-Authority']).approvalRevision).toBe(1);
});

it('captures authority at the user gesture before a delayed send', async () => {
  const click = captureEditObservation('project'); observe(2);
  const send = vi.fn(async (h: Record<string, string>) => h);
  const headers = await publishObservedEdit('project', 'hero', { beatId: 'beat', frameId: 'f_one' }, send, undefined, click);
  expect(JSON.parse(headers['X-Morpheus-Edit-Authority']).approvalRevision).toBe(1);
});

it('clears a definitive stale refusal so the same intent can use newly observed evidence', async () => {
  const old = vi.fn(async () => { throw Object.assign(new Error('stale'), { code: 'human_edit_observed_authority_stale' }); });
  await expect(publishObservedEdit('project', 'frame', { frameId: 'f_one', duration: 4 }, old)).rejects.toThrow('stale');
  observe(2);
  const result = await publishObservedEdit('project', 'frame', { frameId: 'f_one', duration: 4 }, async h => h);
  expect(JSON.parse(result['X-Morpheus-Edit-Authority']).approvalRevision).toBe(2);
});

it('keeps busy and postcommit refresh failures retryable without replacing original intent', async () => {
  const seen: Record<string, string>[] = [];
  for (const code of ['approval_authority_busy', 'human_edit_current_projection_unavailable']) {
    await expect(publishObservedEdit('project', 'hero', { beatId: 'beat', frameId: 'f_one' }, async h => {
      seen.push(h); throw Object.assign(new Error(code), { code });
    })).rejects.toThrow(code);
    observe(2);
  }
  expect(seen[1]).toEqual(seen[0]);
});

it('does not restore another owner pending command', async () => {
  let first = '';
  await expect(publishObservedEdit('project', 'hero', { beatId: 'beat', frameId: 'f_one' }, async h => {
    first = h['X-Morpheus-Command-Id']; throw new Error('lost');
  })).rejects.toThrow('lost');
  observe(1, 'owner-two');
  const result = await publishObservedEdit('project', 'hero', { beatId: 'beat', frameId: 'f_one' }, async h => h);
  expect(result['X-Morpheus-Command-Id']).not.toBe(first);
});

it('rejects editing without an observed paired workspace before transport', async () => {
  resetEditCommandState(); const send = vi.fn();
  await expect(publishObservedEdit('project', 'hero', {}, send)).rejects.toThrow('Refresh');
  expect(send).not.toHaveBeenCalled();
});

it('sends a single batch with full affected proof vector and matching command headers', async () => {
  const h = await publishObservedEdit('project', 'frame_batch', { frames: [{ frameId: 'f_one', duration: 3 }] }, async h => h);
  expect(h['Idempotency-Key']).toBe(h['X-Morpheus-Command-Id']);
  expect(JSON.parse(h['X-Morpheus-Edit-Authority']).publication.affectedPublications).toEqual(authority().publications);
});

it('binds file bytes as well as filename and normalizes the registered upload suffix', async () => {
  const file = (data: string) => ({ name: 'picture.JPG', arrayBuffer: async () => new TextEncoder().encode(data).buffer }) as File;
  const seen: string[] = [];
  for (const data of ['one', 'two']) {
    await expect(publishObservedEdit('project', 'upload', { frameId: 'f_one', filename: 'picture.JPG' }, async h => {
      seen.push(h['X-Morpheus-Command-Id']); throw new Error('lost');
    }, file(data))).rejects.toThrow('lost');
  }
  expect(seen[1]).not.toBe(seen[0]);
});

it('native retry restores original run/version/body after a refreshed run advances', async () => {
  const calls: Array<Record<string, unknown>> = [];
  const send = vi.fn(async (body: Record<string, unknown>) => {
    calls.push(body); if (calls.length === 1) throw new Error('lost'); return body;
  });
  const intent = { runId: 'old-run', stage: 'frames', expected_version: 1,
    authoring_revision: 'completed-v1', approvalAuthority: { command_id: 'approval-one', revision: 1 } };
  await expect(publishNativeStage('owner', 'project', intent, send)).rejects.toThrow('lost');
  resetEditCommandState();
  await publishNativeStage('owner', 'project', { ...intent, runId: 'later-run', expected_version: 9 }, send);
  expect(calls[1]).toEqual(calls[0]);
});

it('native definitive stale refusal permits reviewed retry without carrying old run version', async () => {
  const intent = { runId: 'run', stage: 'frames', expected_version: 1, approvalAuthority: { command_id: 'approval-one' } };
  await expect(publishNativeStage('owner', 'project', intent, async () => {
    throw Object.assign(new Error('stale'), { code: 'native_dispatch_context_stale' });
  })).rejects.toThrow('stale');
  const result = await publishNativeStage('owner', 'project', { ...intent, expected_version: 2 }, async body => body);
  expect(result.expected_version).toBe(2);
});
