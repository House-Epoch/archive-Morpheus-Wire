export interface DeepLinkProjectTarget {
  id: string;
}

interface OpenDeepLinkedProjectOptions<T extends DeepLinkProjectTarget> {
  target: T | null;
  currentProjectId: string | null;
  backendProjectId: string | null;
  bindProject(projectId: string): Promise<unknown | null>;
  selectProject(project: T): void;
  preserveProjectLink(projectId: string): void;
  openTargetView(project: T): void;
  isCancelled(): boolean;
}

export function deepLinkProjectView(status: string | null | undefined): 'onboarding' | 'project' {
  return ['draft', 'onboarding'].includes(String(status || '').trim().toLowerCase())
    ? 'onboarding'
    : 'project';
}

/**
 * Open an explicit project deep link without relying on persisted UI state.
 *
 * The backend binding and the Zustand selection are independent. In
 * particular, Back-to-projects intentionally leaves the selected project in
 * persisted state while changing the view to home. A deep link to that same
 * project must still reopen the project view.
 */
export async function openDeepLinkedProject<T extends DeepLinkProjectTarget>({
  target,
  currentProjectId,
  backendProjectId,
  bindProject,
  selectProject,
  preserveProjectLink,
  openTargetView,
  isCancelled,
}: OpenDeepLinkedProjectOptions<T>): Promise<boolean> {
  if (!target || isCancelled()) {
    return false;
  }

  if (backendProjectId !== target.id) {
    const bound = await bindProject(target.id);
    if (isCancelled() || !bound) {
      return false;
    }
  }

  if (isCancelled()) {
    return false;
  }
  if (target.id !== currentProjectId) {
    selectProject(target);
  }
  preserveProjectLink(target.id);
  openTargetView(target);
  return true;
}
