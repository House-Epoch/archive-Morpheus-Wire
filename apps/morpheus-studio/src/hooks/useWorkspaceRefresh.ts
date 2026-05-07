import { useCallback } from 'react';
import { useMorpheusStore } from '../store';
import API from '../services/api';
import type { WorkspaceSnapshot, WorkerStatus } from '../types';

export function useWorkspaceRefresh(projectId: string | null) {
  const hydrateWorkspace = useMorpheusStore((state) => state.hydrateWorkspace);

  return useCallback(async (snapshotOverride?: WorkspaceSnapshot & { workers?: WorkerStatus[] }) => {
    if (snapshotOverride) {
      hydrateWorkspace(snapshotOverride);
      return snapshotOverride;
    }
    if (!projectId) return null;
    const snapshot = await API.workspace.get(projectId);
    hydrateWorkspace(snapshot);
    return snapshot;
  }, [hydrateWorkspace, projectId]);
}
