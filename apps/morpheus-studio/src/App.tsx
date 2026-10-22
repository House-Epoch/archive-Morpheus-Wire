import { useCallback, useEffect, useState } from 'react';
import './app/app.css';
import { engine, type EngineEvent, type Project, type Provider } from './lib/engine';
import { TopBar } from './app/TopBar';
import { Shelf } from './app/Shelf';
import { Workspace } from './app/Workspace';
import { Settings } from './app/Settings';

/** Morpheus Wire, local: project shelf -> workspace (chat left, Graph / Video right). The engine owns every operation. */
export default function App() {
  const [providers, setProviders] = useState<Provider[] | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [root, setRoot] = useState('');
  const [current, setCurrent] = useState<Project | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [engineUp, setEngineUp] = useState<boolean | null>(null);
  const [lastEvent, setLastEvent] = useState<EngineEvent | null>(null);

  const refreshProviders = useCallback(async () => { try { setProviders((await engine.providers()).providers); } catch { setProviders(null); } }, []);
  const refreshProjects = useCallback(async () => {
    try { const r = await engine.projects(); setProjects(r.projects); setRoot(r.root); setEngineUp(true); } catch { setEngineUp(false); }
  }, []);

  useEffect(() => { refreshProjects(); refreshProviders(); }, [refreshProjects, refreshProviders]);
  // the engine may start after the page or restart under it: keep asking until it answers, then load everything again
  useEffect(() => {
    if (engineUp === true && providers) return;
    const t = window.setInterval(() => { refreshProjects(); refreshProviders(); }, 3000);
    return () => window.clearInterval(t);
  }, [engineUp, providers, refreshProjects, refreshProviders]);
  useEffect(() => engine.events(e => {
    setLastEvent(e);
    if (e.type === 'provider_progress') refreshProviders();
    if (e.type === 'source_added' || e.type === 'stage1_done') refreshProjects();
  }), [refreshProjects, refreshProviders]);

  const openProject = async (p: Project) => { await engine.openProject(p.id); setCurrent(p); refreshProjects(); };
  const leaveProject = () => { setCurrent(null); refreshProjects(); };

  return (
    <div className="mw-app" data-morpheus-app-rendered>
      <TopBar project={current} providers={providers} engineUp={engineUp} onHome={leaveProject} onSettings={() => setSettingsOpen(true)} />
      <main className="mw-main">
        {current
          ? <Workspace key={current.id} project={current} providers={providers ?? []} lastEvent={lastEvent} />
          : <Shelf projects={projects} root={root} onOpen={openProject} onCreated={async p => { await refreshProjects(); await openProject(p); }} />}
      </main>
      {settingsOpen && <Settings providers={providers ?? []} onClose={() => setSettingsOpen(false)} onChanged={refreshProviders} />}
    </div>
  );
}
