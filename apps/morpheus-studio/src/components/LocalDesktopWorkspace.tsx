import { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import { projectFromSnapshot, useMorpheusStore } from '../store';
import type { Project, WorkspaceSnapshot } from '../types';
import { CloudStudioMount } from '../cloud-studio/CloudStudioMount';
import { SettingsPage, type SettingsSection } from './studio/SettingsPage';
import { Splash } from './studio/Splash';
import { StudioTopBar } from './studio/StudioTopBar';
import { GuidedTour } from './tour/GuidedTour';
import { HelpButton, OPEN_TOUR_EVENT } from './tour/HelpButton';
import { markTourSeen, tourSeen, type TourActions } from './tour/tourSteps';
import './studio/studio.css';

const SPLASH_MIN_MS = 1400;
const LAST_PROJECT_KEY = 'morpheus.lastProjectPath';

function openedProject(snapshot: WorkspaceSnapshot, inspection: Extract<LocalProjectInspection, { outcome: 'ok' }>): Project {
  return { ...projectFromSnapshot(snapshot.project), id: inspection.identity.projectId, name: inspection.display.name, localPath: inspection.path };
}

/**
 * The desktop studio shell: splash, then the project shelf, a project's
 * chat-driven workspace, or Settings — all under one top bar.
 */
export function LocalDesktopWorkspace() {
  const currentView = useMorpheusStore((state) => state.currentView);
  const currentProject = useMorpheusStore((state) => state.currentProject);
  const [splash, setSplash] = useState(true);
  const [settings, setSettings] = useState<SettingsSection | null>(null);
  const [touring, setTouring] = useState(false);

  const openProject = useCallback((project: Project) => {
    if (!project.localPath) { toast.error('This project has no folder on this computer.'); return; }
    const state = useMorpheusStore.getState();
    state.clearSelection();
    state.selectProject(project);
    state.setCurrentView('project');
    setSettings(null);
    try { localStorage.setItem(LAST_PROJECT_KEY, project.localPath); } catch { /* best effort */ }
  }, []);

  const openPath = useCallback(async (projectDir: string) => {
    const api = window.electronAPI;
    if (!api) return;
    const inspection = await api.readProject(projectDir);
    if (inspection?.outcome !== 'ok') throw new Error('That folder no longer holds a Morpheus project.');
    const snapshot = await api.getWorkspaceSnapshot(inspection.path);
    const project = openedProject(snapshot, inspection);
    useMorpheusStore.getState().hydrateWorkspace({ ...snapshot, project: { ...snapshot.project, localPath: inspection.path } });
    openProject(project);
  }, [openProject]);

  // Splash stays up briefly so the mark reads; optionally reopen the last project.
  useEffect(() => {
    const timer = window.setTimeout(async () => {
      let reopen = false;
      let last: string | null = null;
      try { reopen = localStorage.getItem('morpheus.reopenLast') === '1'; last = localStorage.getItem(LAST_PROJECT_KEY); } catch { /* none */ }
      if (reopen && last) await openPath(last).catch(() => undefined);
      setSplash(false);
    }, SPLASH_MIN_MS);
    return () => window.clearTimeout(timer);
  }, [openPath]);

  const goProjects = useCallback(() => {
    const state = useMorpheusStore.getState();
    state.clearSelection();
    state.selectProject(null);
    state.setCurrentView('home');
    setSettings(null);
    // The Studio's own shelf is the projects list.
    if (window.location.hash !== '#/studio') window.location.hash = '/studio';
  }, []);

  // Harbor Light, the demo the tour walks through: copied into the projects folder on first use.
  const ensureDemo = useCallback(async (): Promise<string | null> => {
    const result = await window.electronAPI?.ensureDemoProject?.().catch(() => null);
    if (!result?.ok || !result.path) return null;
    if (result.installed) window.dispatchEvent(new Event('morpheus:projects-changed'));
    return result.path;
  }, []);

  const tourActions = useMemo<TourActions>(() => ({
    openSettings: (section) => setSettings(section),
    closeSettings: () => setSettings(null),
    goProjects,
    ensureDemo: async () => Boolean(await ensureDemo()),
    openDemo: async () => {
      const demo = await ensureDemo();
      if (!demo) return false;
      try { await openPath(demo); return true; } catch { return false; }
    },
  }), [ensureDemo, goProjects, openPath]);

  // The first time the studio opens on this computer, the tour offers itself; the help button replays it.
  useEffect(() => {
    if (!splash && !tourSeen()) setTouring(true);
  }, [splash]);
  useEffect(() => {
    const open = () => setTouring(true);
    window.addEventListener(OPEN_TOUR_EVENT, open);
    return () => window.removeEventListener(OPEN_TOUR_EVENT, open);
  }, []);

  if (splash) return <Splash />;

  const inProject = currentView === 'project' && Boolean(currentProject);
  return (
    <div className="app local-desktop-shell studio-shell">
      <StudioTopBar
        projectName={null}
        onProjects={goProjects}
        onSettings={(section) => setSettings((section as SettingsSection) || 'models')}
        settingsActive={Boolean(settings)}
      />
      <main className="studio-main">
        {settings ? (
          <SettingsPage section={settings} onSection={setSettings} onBack={() => setSettings(null)}
            backLabel={inProject ? (currentProject?.name ?? 'Project') : 'Projects'} />
        ) : null}
        {/* The workspace stays mounted under Settings so a running stage keeps reporting. */}
        <div className="studio-view" hidden={Boolean(settings)}>
          <CloudStudioMount />
        </div>
      </main>
      <HelpButton />
      {touring ? <GuidedTour actions={tourActions} onClose={() => { markTourSeen(); setTouring(false); }} /> : null}
    </div>
  );
}
