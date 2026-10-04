/** @vitest-environment jsdom */

import { describe, expect, it, vi } from 'vitest';
import { act, render } from '@testing-library/react';
import { useEffect, useLayoutEffect } from 'react';
import { openDeepLinkedProject } from './deepLinkProject';
import {
  clearStudioProjectLinkFromLocation,
  ownsStudioProjectHistoryNavigation,
  planStudioProjectHistoryEntry,
  studioDirectoryHistoryState,
  studioDirectoryUrl,
  syncStudioProjectHistoryForCurrentView,
  useStudioProjectHistoryNavigationEpoch,
  useStudioProjectHistorySync,
} from './studioProjectHistory';

const projectState = {
  morpheusSurface: 'studio',
  morpheusStudioView: 'project',
  morpheusProjectId: 'project_1',
};

describe('studio project history', () => {
  it('adds a project address and browser entry when opening from the directory', () => {
    const plan = planStudioProjectHistoryEntry(
      'https://example.test/?surface=studio',
      {},
      'project_1',
    );

    expect(plan.method).toBe('push');
    expect(plan.url).toBe('/?surface=studio&project=project_1');
    expect(plan.state).toMatchObject(projectState);
  });

  it('marks an explicit deep-link entry in place without adding a duplicate', () => {
    const href = 'https://example.test/?surface=studio&project=project_1';
    const plan = planStudioProjectHistoryEntry(href, {}, 'project_1');

    expect(plan.method).toBe('replace');
    expect(plan.url).toBe('/?surface=studio&project=project_1');
  });

  it('does nothing after a reload when URL and history state already name the project', () => {
    const plan = planStudioProjectHistoryEntry(
      'https://example.test/?surface=studio&project=project_1',
      projectState,
      'project_1',
    );

    expect(plan.method).toBe('none');
  });

  it('does not let a stale first-render effect replace the reconciled route', () => {
    const persistProjectLink = vi.fn();
    syncStudioProjectHistoryForCurrentView({
      renderedView: 'project',
      renderedProjectId: 'persisted-old-project',
      liveView: 'home',
      liveProjectId: null,
      explicitProjectPending: false,
      persistProjectLink,
    });
    syncStudioProjectHistoryForCurrentView({
      renderedView: 'project',
      renderedProjectId: 'persisted-old-project',
      liveView: 'project',
      liveProjectId: 'persisted-old-project',
      explicitProjectPending: true,
      persistProjectLink,
    });

    expect(persistProjectLink).not.toHaveBeenCalled();
  });

  it('writes only the matching live project after explicit reconciliation settles', () => {
    const persistProjectLink = vi.fn();
    syncStudioProjectHistoryForCurrentView({
      renderedView: 'project',
      renderedProjectId: 'project_1',
      liveView: 'project',
      liveProjectId: 'project_1',
      explicitProjectPending: false,
      persistProjectLink,
    });

    expect(persistProjectLink).toHaveBeenCalledOnce();
    expect(persistProjectLink).toHaveBeenCalledWith('project_1');
  });

  it('mounts the caller effect through plain Studio startup and explicit-target resolution', () => {
    const live = { currentView: 'project', currentProjectId: 'persisted_old' as string | null };
    const pendingProjectRef = { current: false };
    const persistProjectLink = vi.fn();
    const readLiveRouteState = () => live;
    function Harness({ renderedView, renderedProjectId }: { renderedView: string; renderedProjectId: string | null }) {
      useLayoutEffect(() => {
        // Mirrors Studio's startup layout effect before passive history effects flush.
        live.currentView = 'home';
        live.currentProjectId = null;
      }, []);
      useStudioProjectHistorySync({
        renderedView,
        renderedProjectId,
        pendingProjectRef,
        readLiveRouteState,
        persistProjectLink,
      });
      return null;
    }

    const view = render(<Harness renderedView="project" renderedProjectId="persisted_old" />);
    expect(persistProjectLink).not.toHaveBeenCalled();
    act(() => {
      pendingProjectRef.current = true;
      live.currentView = 'project';
      live.currentProjectId = 'persisted_old';
    });
    view.rerender(<Harness renderedView="home" renderedProjectId={null} />);
    expect(persistProjectLink).not.toHaveBeenCalled();

    view.rerender(<Harness renderedView="project" renderedProjectId="persisted_old" />);
    expect(persistProjectLink).not.toHaveBeenCalled();

    pendingProjectRef.current = false;
    live.currentProjectId = 'explicit_new';
    view.rerender(<Harness renderedView="project" renderedProjectId="explicit_new" />);
    expect(persistProjectLink).toHaveBeenCalledOnce();
    expect(persistProjectLink).toHaveBeenCalledWith('explicit_new');
  });

  it('repairs an older marked workspace entry in place', () => {
    const plan = planStudioProjectHistoryEntry(
      'https://example.test/?surface=studio',
      projectState,
      'project_1',
    );

    expect(plan.method).toBe('replace');
    expect(plan.url).toBe('/?surface=studio&project=project_1');
  });

  it('clears only the project identity when returning to the directory', () => {
    expect(
      studioDirectoryUrl('https://example.test/?surface=studio&project=project_1&tab=files#top'),
    ).toBe('/?surface=studio&tab=files#top');
    expect(studioDirectoryHistoryState({ ...projectState, other: 'kept' })).toEqual({ other: 'kept' });
  });

  it('keeps Back and Forward in the directory after the user leaves a workspace', async () => {
    window.history.replaceState({}, '', '/?surface=studio');
    const plan = planStudioProjectHistoryEntry(
      window.location.href,
      window.history.state,
      'project_1',
    );
    window.history.pushState(plan.state, '', plan.url);

    clearStudioProjectLinkFromLocation();
    expect(new URL(window.location.href).searchParams.has('project')).toBe(false);
    expect(window.history.state).toEqual({});

    const back = new Promise<PopStateEvent>((resolve) => {
      window.addEventListener('popstate', resolve, { once: true });
    });
    window.history.back();
    await back;
    const forward = new Promise<PopStateEvent>((resolve) => {
      window.addEventListener('popstate', resolve, { once: true });
    });
    window.history.forward();
    const forwardEvent = await forward;

    expect(forwardEvent.state).toEqual({});
    expect(new URL(window.location.href).searchParams.has('project')).toBe(false);
  });

  it('cancels an in-flight history bind when Back or home clears the project route', async () => {
    let generation = 0;
    let isCurrent: ((candidate: number) => boolean) | null = null;
    let releaseBind: ((value: unknown) => void) | null = null;
    function EpochHarness() {
      const { begin, isCurrent: isGenerationCurrent } = useStudioProjectHistoryNavigationEpoch();
      useEffect(() => {
        generation = begin();
        isCurrent = isGenerationCurrent;
      }, [begin, isGenerationCurrent]);
      return null;
    }
    render(<EpochHarness />);

    const selectProject = vi.fn();
    const openTargetView = vi.fn();
    const opening = openDeepLinkedProject({
      target: { id: 'project_1' },
      currentProjectId: null,
      backendProjectId: null,
      bindProject: () => new Promise((resolve) => { releaseBind = resolve; }),
      selectProject,
      preserveProjectLink: vi.fn(),
      openTargetView,
      isCancelled: () => !isCurrent?.(generation),
    });

    act(() => clearStudioProjectLinkFromLocation());
    releaseBind?.({ projectId: 'project_1' });

    expect(await opening).toBe(false);
    expect(selectProject).not.toHaveBeenCalled();
    expect(openTargetView).not.toHaveBeenCalled();
  });

  it('keeps a newer HomeScreen selection C when an earlier Forward bind for B completes late', async () => {
    window.history.replaceState({}, '', '/?surface=studio');
    const projectBEntry = planStudioProjectHistoryEntry(window.location.href, window.history.state, 'project_B');
    window.history.pushState(projectBEntry.state, '', projectBEntry.url);

    const live = { currentView: 'home', currentProjectId: null as string | null };
    const pendingProjectRef = { current: false };
    const readLiveRouteState = () => live;
    const persistProjectLink = (projectId: string) => {
      const plan = planStudioProjectHistoryEntry(window.location.href, window.history.state, projectId);
      if (plan.method !== 'none') {
        window.history[plan.method === 'replace' ? 'replaceState' : 'pushState'](plan.state, '', plan.url);
      }
    };
    let generation = 0;
    let isCurrent: ((candidate: number) => boolean) | null = null;
    function Harness({ view, projectId }: { view: string; projectId: string | null }) {
      const { begin, isCurrent: isGenerationCurrent } = useStudioProjectHistoryNavigationEpoch();
      useEffect(() => {
        generation = begin();
        isCurrent = isGenerationCurrent;
      }, [begin, isGenerationCurrent]);
      useStudioProjectHistorySync({
        renderedView: view,
        renderedProjectId: projectId,
        pendingProjectRef,
        readLiveRouteState,
        persistProjectLink,
      });
      return null;
    }
    const mounted = render(<Harness view="home" projectId={null} />);

    let releaseBind: ((value: unknown) => void) | null = null;
    const selectProject = vi.fn();
    const openTargetView = vi.fn();
    const isCancelled = () => !ownsStudioProjectHistoryNavigation({
      generationCurrent: Boolean(isCurrent?.(generation)),
      targetProjectId: 'project_B',
      locationProjectId: new URL(window.location.href).searchParams.get('project'),
      liveView: live.currentView,
      liveProjectId: live.currentProjectId,
      startingView: 'home',
      startingProjectId: null,
    });
    const openingB = openDeepLinkedProject({
      target: { id: 'project_B' },
      currentProjectId: null,
      backendProjectId: null,
      bindProject: () => new Promise((resolve) => { releaseBind = resolve; }),
      selectProject,
      preserveProjectLink: persistProjectLink,
      openTargetView,
      isCancelled,
    });

    act(() => {
      live.currentView = 'project';
      live.currentProjectId = 'project_C';
    });
    expect(isCancelled()).toBe(true);
    mounted.rerender(<Harness view="project" projectId="project_C" />);
    expect(new URL(window.location.href).searchParams.get('project')).toBe('project_C');
    releaseBind?.({ projectId: 'project_B' });

    expect(await openingB).toBe(false);
    expect(selectProject).not.toHaveBeenCalled();
    expect(openTargetView).not.toHaveBeenCalled();
    expect(live).toEqual({ currentView: 'project', currentProjectId: 'project_C' });
    expect(new URL(window.location.href).searchParams.get('project')).toBe('project_C');
  });

  it('allows mounted ordinary A to B browser history navigation while A is unchanged', async () => {
    const projectAEntry = planStudioProjectHistoryEntry(window.location.href, {}, 'project_A');
    window.history.replaceState(projectAEntry.state, '', projectAEntry.url);
    const live = { currentView: 'project', currentProjectId: 'project_A' as string | null };
    const pendingProjectRef = { current: false };
    const readLiveRouteState = () => live;
    const persistProjectLink = (projectId: string) => {
      const plan = planStudioProjectHistoryEntry(window.location.href, window.history.state, projectId);
      if (plan.method !== 'none') {
        window.history[plan.method === 'replace' ? 'replaceState' : 'pushState'](plan.state, '', plan.url);
      }
    };
    let generation = 0;
    let isCurrent: ((candidate: number) => boolean) | null = null;
    function Harness() {
      const { begin, isCurrent: isGenerationCurrent } = useStudioProjectHistoryNavigationEpoch();
      useEffect(() => {
        generation = begin();
        isCurrent = isGenerationCurrent;
      }, [begin, isGenerationCurrent]);
      useStudioProjectHistorySync({
        renderedView: 'project',
        renderedProjectId: 'project_A',
        pendingProjectRef,
        readLiveRouteState,
        persistProjectLink,
      });
      return null;
    }
    render(<Harness />);

    // Model browser Forward/Back changing the active entry while A is still rendered.
    const projectBEntry = planStudioProjectHistoryEntry(window.location.href, {}, 'project_B');
    window.history.pushState(projectBEntry.state, '', projectBEntry.url);
    const startingView = live.currentView;
    const startingProjectId = live.currentProjectId;
    const navigationGeneration = generation;
    const selectProject = vi.fn();
    const openTargetView = vi.fn();
    const preserveProjectLink = vi.fn();
    const isCancelled = () => !ownsStudioProjectHistoryNavigation({
      generationCurrent: Boolean(isCurrent?.(navigationGeneration)),
      targetProjectId: 'project_B',
      locationProjectId: new URL(window.location.href).searchParams.get('project'),
      liveView: live.currentView,
      liveProjectId: live.currentProjectId,
      startingView,
      startingProjectId,
    });

    const opened = await openDeepLinkedProject({
      target: { id: 'project_B' },
      currentProjectId: live.currentProjectId,
      backendProjectId: null,
      bindProject: async () => ({ projectId: 'project_B' }),
      selectProject,
      preserveProjectLink,
      openTargetView,
      isCancelled,
    });

    expect(opened).toBe(true);
    expect(selectProject).toHaveBeenCalledWith({ id: 'project_B' });
    expect(preserveProjectLink).toHaveBeenCalledWith('project_B');
    expect(openTargetView).toHaveBeenCalledWith({ id: 'project_B' });
  });
});
