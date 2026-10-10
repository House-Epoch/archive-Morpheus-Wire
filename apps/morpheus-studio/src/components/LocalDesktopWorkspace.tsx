import { lazy, Suspense, useLayoutEffect, useState } from 'react';
import { Zap, Settings } from 'lucide-react';
import { bridgeService } from '../services/bridge';
import { setLocalOnlyProjectSurface } from '../services/projectSurface';
import { useMorpheusStore } from '../store';
import { HomeScreen } from './HomeScreen';
import { LoadingScreen } from './LoadingScreen';
import { Wordmark } from './MorpheusLogo';
import { LocalAdaptersModal } from './LocalAdaptersModal';
import { LocalSettingsModal } from './LocalSettingsModal';

const ProjectWorkspace = lazy(() =>
  import('./ProjectWorkspace').then((module) => ({ default: module.ProjectWorkspace })),
);

export function LocalDesktopWorkspace() {
  const currentView = useMorpheusStore((state) => state.currentView);
  const [ready, setReady] = useState(false);
  const [showAdaptersModal, setShowAdaptersModal] = useState(false);
  const [showSettingsModal, setShowSettingsModal] = useState(false);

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
      <header className="local-desktop-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <Wordmark size={30} />
          <span className="local-desktop-label">Local projects on this computer</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
          {currentView === 'project' && <button type="button" className="btn btn-ghost" onClick={() => {
            const state = useMorpheusStore.getState();
            state.selectProject(null); state.setCurrentView('home');
          }}>Projects</button>}
          <button
            type="button"
            onClick={() => setShowSettingsModal(true)}
            style={{
              background: 'rgba(30, 41, 59, 0.7)',
              border: '1px solid #334155',
              color: '#cbd5e1',
              padding: '6px 12px',
              borderRadius: '8px',
              fontSize: '12px',
              fontWeight: 600,
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
            }}
            title="Configure file settings and relaunch local servers"
          >
            <span style={{ display: 'inline-block', width: '7px', height: '7px', borderRadius: '50%', backgroundColor: '#4ade80' }} />
            <Settings size={14} />
            <span>Settings & Servers</span>
          </button>
          <button
            type="button"
            onClick={() => setShowAdaptersModal(true)}
            style={{
              background: 'rgba(56, 189, 248, 0.12)',
              border: '1px solid rgba(56, 189, 248, 0.35)',
              color: '#38bdf8',
              padding: '6px 12px',
              borderRadius: '8px',
              fontSize: '12px',
              fontWeight: 600,
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
            }}
            title="Configure local model and media adapters"
          >
            <Zap size={14} />
            <span>Local Providers</span>
          </button>
        </div>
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
      <LocalAdaptersModal isOpen={showAdaptersModal} onClose={() => setShowAdaptersModal(false)} />
      <LocalSettingsModal isOpen={showSettingsModal} onClose={() => setShowSettingsModal(false)} />
    </div>
  );
}
