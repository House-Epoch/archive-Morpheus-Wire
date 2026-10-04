export type StudioProjectDestinationResult = 'explicit-project' | 'persisted-selection' | 'cancelled';

export function pendingStudioProjectLinkId(
  pendingProjectId: string | null,
  locationProjectId: string | null,
): string | null {
  return pendingProjectId && pendingProjectId === locationProjectId ? pendingProjectId : null;
}

export function retainStudioProjectLinkAfterAttempt(
  projectId: string | null,
  locationProjectId: string | null,
  result: StudioProjectDestinationResult,
): string | null {
  return result === 'cancelled' ? pendingStudioProjectLinkId(projectId, locationProjectId) : null;
}

interface ReconcileStudioProjectDestinationOptions<T> {
  explicitProjectId: string | null;
  resolveExplicitProject(projectId: string): Promise<T | null>;
  openExplicitProject(project: T | null): Promise<boolean>;
  rejectExplicitProject(): void;
  reconcilePersistedSelection(): Promise<void>;
  isCancelled(): boolean;
}

/**
 * An explicit project URL owns startup routing. If it cannot be resolved or
 * opened, stay in the directory instead of falling through to stale selection.
 */
export async function reconcileStudioProjectDestination<T>({
  explicitProjectId,
  resolveExplicitProject,
  openExplicitProject,
  rejectExplicitProject,
  reconcilePersistedSelection,
  isCancelled,
}: ReconcileStudioProjectDestinationOptions<T>): Promise<StudioProjectDestinationResult> {
  if (!explicitProjectId) {
    await reconcilePersistedSelection();
    return isCancelled() ? 'cancelled' : 'persisted-selection';
  }

  const target = await resolveExplicitProject(explicitProjectId);
  if (isCancelled()) {
    return 'cancelled';
  }
  const opened = await openExplicitProject(target);
  if (isCancelled()) {
    return 'cancelled';
  }
  if (!opened) {
    rejectExplicitProject();
  }
  return 'explicit-project';
}
