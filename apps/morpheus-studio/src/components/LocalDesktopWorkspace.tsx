import { lazy, Suspense, useLayoutEffect, useState } from 'react';
import { bridgeService } from '../services/bridge';
import { setLocalOnlyProjectSurface } from '../services/projectSurface';
import { useMorpheusStore } from '../store';
import { HomeScreen } from './HomeScreen';
import { LoadingScreen } from './LoadingScreen';
import { Wordmark } from './MorpheusLogo';

const ProjectWorkspace = lazy(() =>
  import('./ProjectWorkspace').then((module) => ({ default: module.ProjectWorkspace })),
);

export function LocalDesktopWorkspace() {
  const currentView = useMorpheusStore((state) => state.currentView);
  const [ready, setReady] = useState(false);

  useLayoutEffect(() => {
    bridgeService.setLocalMode(true);
    setLocalOnlyProjectSurface(true);
    const state = useMorpheusStore.getState();
    state.selectProject(null);
    state.setProjects([]);
    state.setCurrentView('home');
    setReady(true);
    return () => {
      setLocalOnlyProjectSurface(false);
      bridgeService.setLocalMode(false);
    };
  }, []);

  return (
    <div className="app local-desktop-shell">
      <header className="local-desktop-header">
        <Wordmark size={30} />
        <span className="local-desktop-label">Local projects on this computer</span>
      </header>
      {!ready ? <LoadingScreen message="Opening local workspace…" /> : (
        <main className="main-content">
          {currentView === 'project' ? (
            <Suspense fallback={<LoadingScreen message="Opening local project…" />}>
              <ProjectWorkspace />
            </Suspense>
          ) : <HomeScreen localOnly />}
        </main>
      )}
    </div>
  );
}
