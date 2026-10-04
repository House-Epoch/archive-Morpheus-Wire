import { describe, expect, it, vi } from 'vitest';
import {
  pendingStudioProjectLinkId,
  reconcileStudioProjectDestination,
  retainStudioProjectLinkAfterAttempt,
} from './studioProjectReconciliation';

describe('studio project startup reconciliation', () => {
  it('keeps an invalid explicit target out of persisted-selection recovery', async () => {
    const resolveExplicitProject = vi.fn().mockResolvedValue(null);
    const openExplicitProject = vi.fn().mockResolvedValue(false);
    const rejectExplicitProject = vi.fn();
    const reconcilePersistedSelection = vi.fn();

    const result = await reconcileStudioProjectDestination({
      explicitProjectId: 'deleted-or-foreign-project',
      resolveExplicitProject,
      openExplicitProject,
      rejectExplicitProject,
      reconcilePersistedSelection,
      isCancelled: () => false,
    });

    expect(result).toBe('explicit-project');
    expect(openExplicitProject).toHaveBeenCalledWith(null);
    expect(rejectExplicitProject).toHaveBeenCalledOnce();
    expect(reconcilePersistedSelection).not.toHaveBeenCalled();
  });

  it('does not reject, open a stale target, or resume selection after cancellation', async () => {
    const resolveExplicitProject = vi.fn().mockResolvedValue({ id: 'project_1' });
    const openExplicitProject = vi.fn().mockResolvedValue(false);
    const rejectExplicitProject = vi.fn();
    const reconcilePersistedSelection = vi.fn();
    const isCancelled = vi.fn().mockReturnValueOnce(false).mockReturnValueOnce(true);

    const result = await reconcileStudioProjectDestination({
      explicitProjectId: 'project_1',
      resolveExplicitProject,
      openExplicitProject,
      rejectExplicitProject,
      reconcilePersistedSelection,
      isCancelled,
    });

    expect(result).toBe('cancelled');
    expect(openExplicitProject).toHaveBeenCalledOnce();
    expect(rejectExplicitProject).not.toHaveBeenCalled();
    expect(reconcilePersistedSelection).not.toHaveBeenCalled();
  });

  it('uses persisted-selection recovery only when there is no explicit URL target', async () => {
    const reconcilePersistedSelection = vi.fn().mockResolvedValue(undefined);

    const result = await reconcileStudioProjectDestination({
      explicitProjectId: null,
      resolveExplicitProject: vi.fn(),
      openExplicitProject: vi.fn(),
      rejectExplicitProject: vi.fn(),
      reconcilePersistedSelection,
      isCancelled: () => false,
    });

    expect(result).toBe('persisted-selection');
    expect(reconcilePersistedSelection).toHaveBeenCalledOnce();
  });

  it('retries a canceled explicit bind on the next reconciliation while the URL still names it', async () => {
    let pendingId: string | null = 'project_1';
    const locationId = 'project_1';
    const reconcilePersistedSelection = vi.fn();
    const firstOpen = vi.fn().mockResolvedValue(false);
    const cancelledDuringBind = vi.fn().mockReturnValueOnce(false).mockReturnValueOnce(true);

    const firstResult = await reconcileStudioProjectDestination({
      explicitProjectId: pendingStudioProjectLinkId(pendingId, locationId),
      resolveExplicitProject: vi.fn().mockResolvedValue({ id: 'project_1' }),
      openExplicitProject: firstOpen,
      rejectExplicitProject: vi.fn(),
      reconcilePersistedSelection,
      isCancelled: cancelledDuringBind,
    });
    pendingId = retainStudioProjectLinkAfterAttempt(pendingId, locationId, firstResult);

    expect(firstResult).toBe('cancelled');
    expect(pendingId).toBe('project_1');
    const secondResult = await reconcileStudioProjectDestination({
      explicitProjectId: pendingStudioProjectLinkId(pendingId, locationId),
      resolveExplicitProject: vi.fn().mockResolvedValue({ id: 'project_1' }),
      openExplicitProject: vi.fn().mockResolvedValue(true),
      rejectExplicitProject: vi.fn(),
      reconcilePersistedSelection,
      isCancelled: () => false,
    });
    pendingId = retainStudioProjectLinkAfterAttempt(pendingId, locationId, secondResult);

    expect(secondResult).toBe('explicit-project');
    expect(pendingId).toBeNull();
    expect(reconcilePersistedSelection).not.toHaveBeenCalled();
  });

  it('drops a canceled startup target before a deliberate URL-clearing rerender', async () => {
    const pendingId = pendingStudioProjectLinkId('project_1', null);
    const reconcilePersistedSelection = vi.fn().mockResolvedValue(undefined);

    const result = await reconcileStudioProjectDestination({
      explicitProjectId: pendingId,
      resolveExplicitProject: vi.fn(),
      openExplicitProject: vi.fn(),
      rejectExplicitProject: vi.fn(),
      reconcilePersistedSelection,
      isCancelled: () => false,
    });

    expect(pendingId).toBeNull();
    expect(result).toBe('persisted-selection');
    expect(reconcilePersistedSelection).toHaveBeenCalledOnce();
  });
});
