import { useCallback, useEffect, useRef } from 'react';

const STUDIO_PROJECT_HISTORY_VIEW = 'project';
export const STUDIO_PROJECT_NAVIGATION_CANCEL_EVENT = 'morpheus:cancel-studio-project-navigation';

export interface StudioProjectHistoryPlan {
  method: 'push' | 'replace' | 'none';
  state: Record<string, unknown>;
  url: string;
}

interface StudioProjectHistorySyncOptions {
  renderedView: string;
  renderedProjectId: string | null;
  pendingProjectRef: { current: boolean };
  readLiveRouteState(): { currentView: string; currentProjectId: string | null };
  persistProjectLink(projectId: string): void;
}

export function useStudioProjectHistoryNavigationEpoch(): {
  begin(): number;
  isCurrent(generation: number): boolean;
} {
  const generationRef = useRef(0);
  const begin = useCallback(() => ++generationRef.current, []);
  const isCurrent = useCallback((generation: number) => generationRef.current === generation, []);

  useEffect(() => {
    const cancel = () => {
      generationRef.current += 1;
    };
    window.addEventListener(STUDIO_PROJECT_NAVIGATION_CANCEL_EVENT, cancel);
    return () => window.removeEventListener(STUDIO_PROJECT_NAVIGATION_CANCEL_EVENT, cancel);
  }, []);

  return { begin, isCurrent };
}

export function useStudioProjectHistorySync({
  renderedView,
  renderedProjectId,
  pendingProjectRef,
  readLiveRouteState,
  persistProjectLink,
}: StudioProjectHistorySyncOptions): void {
  useEffect(() => {
    const liveState = readLiveRouteState();
    syncStudioProjectHistoryForCurrentView({
      renderedView,
      renderedProjectId,
      liveView: liveState.currentView,
      liveProjectId: liveState.currentProjectId,
      explicitProjectPending: pendingProjectRef.current,
      persistProjectLink,
    });
  }, [pendingProjectRef, persistProjectLink, readLiveRouteState, renderedProjectId, renderedView]);
}

export function syncStudioProjectHistoryForCurrentView({
  renderedView,
  renderedProjectId,
  liveView,
  liveProjectId,
  explicitProjectPending,
  persistProjectLink,
}: {
  renderedView: string;
  renderedProjectId: string | null;
  liveView: string;
  liveProjectId: string | null;
  explicitProjectPending: boolean;
  persistProjectLink(projectId: string): void;
}): void {
  if (
    explicitProjectPending ||
    renderedView !== 'project' ||
    !renderedProjectId ||
    liveView !== 'project' ||
    liveProjectId !== renderedProjectId
  ) {
    return;
  }
  persistProjectLink(renderedProjectId);
}

export function ownsStudioProjectHistoryNavigation({
  generationCurrent,
  targetProjectId,
  locationProjectId,
  liveView,
  liveProjectId,
  startingView,
  startingProjectId,
}: {
  generationCurrent: boolean;
  targetProjectId: string;
  locationProjectId: string | null;
  liveView: string;
  liveProjectId: string | null;
  startingView: string;
  startingProjectId: string | null;
}): boolean {
  if (!generationCurrent || locationProjectId !== targetProjectId) {
    return false;
  }
  const routeIsStillTheStartingDestination =
    liveView === startingView && liveProjectId === startingProjectId;
  const targetWorkspaceWasCommitted = liveProjectId === targetProjectId;
  return routeIsStillTheStartingDestination || targetWorkspaceWasCommitted;
}

function isPlainHistoryState(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function studioDirectoryHistoryState(value: unknown): Record<string, unknown> {
  if (!isPlainHistoryState(value)) {
    return {};
  }
  const {
    morpheusSurface: _surface,
    morpheusStudioView: _view,
    morpheusProjectId: _projectId,
    ...state
  } = value;
  return state;
}

/**
 * Keep a rendered project addressable after reload while preserving browser
 * Back behavior. A direct deep link decorates its existing entry; a project
 * opened from the directory gets a new entry.
 */
export function planStudioProjectHistoryEntry(
  href: string,
  historyState: unknown,
  projectId: string,
): StudioProjectHistoryPlan {
  const url = new URL(href);
  url.searchParams.set('surface', 'studio');
  url.searchParams.set('project', projectId);
  const currentState = isPlainHistoryState(historyState) ? historyState : {};
  const alreadyMarked =
    currentState.morpheusStudioView === STUDIO_PROJECT_HISTORY_VIEW &&
    currentState.morpheusProjectId === projectId;
  const alreadyAddressed = new URL(href).searchParams.get('project') === projectId;

  return {
    method: alreadyMarked && alreadyAddressed
      ? 'none'
      : alreadyMarked || alreadyAddressed
        ? 'replace'
        : 'push',
    state: {
      ...currentState,
      morpheusSurface: 'studio',
      morpheusStudioView: STUDIO_PROJECT_HISTORY_VIEW,
      morpheusProjectId: projectId,
    },
    url: `${url.pathname}${url.search}${url.hash}`,
  };
}

/** Remove the explicit workspace target when the user deliberately leaves it. */
export function studioDirectoryUrl(href: string): string {
  const url = new URL(href);
  url.searchParams.delete('project');
  return `${url.pathname}${url.search}${url.hash}`;
}

export function clearStudioProjectLinkFromLocation(): void {
  if (typeof window === 'undefined') {
    return;
  }
  window.dispatchEvent(new Event(STUDIO_PROJECT_NAVIGATION_CANCEL_EVENT));
  const next = studioDirectoryUrl(window.location.href);
  const state = studioDirectoryHistoryState(window.history.state);
  const currentPath = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  const currentState = window.history.state;
  const stateChanged =
    isPlainHistoryState(currentState) &&
    ['morpheusSurface', 'morpheusStudioView', 'morpheusProjectId'].some((key) => key in currentState);
  if (next === currentPath && !stateChanged) {
    return;
  }
  window.history.replaceState(state, document.title, next);
}
