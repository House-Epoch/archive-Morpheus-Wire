import { useCallback, useEffect, useState } from 'react';
import './app/app.css';
import { toast } from 'sonner';
import { engine, type EngineEvent, type MediaProvider, type Project, type Provider } from './lib/engine';
import { MediaAccounts } from './app/MediaAccounts';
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

  // media accounts (Higgsfield): status for the top bar; the provider's sign-in returns to ?media=<id>&status=<connected|error>
  const [media, setMedia] = useState<MediaProvider[]>([]);
  const [mediaOpen, setMediaOpen] = useState(false);
  const refreshMedia = useCallback(async () => { try { setMedia((await engine.media(current?.id)).providers); } catch { /* no project yet */ } }, [current?.id]);
  useEffect(() => { if (engineUp && projects.length) refreshMedia(); }, [engineUp, projects.length, refreshMedia]);
  useEffect(() => {
    const q = new URLSearchParams(location.search);
    if (!q.get('media')) return;
    const ok = q.get('status') === 'connected';
    (ok ? toast.success : toast.error)(ok ? `${q.get('media')} connected` : `Could not connect ${q.get('media')}: ${q.get('reason') || 'try again'}`);
    history.replaceState(null, '', location.pathname);
    refreshMedia();
  }, [refreshMedia]);

  // the engine says which pregraph jobs are already running (started earlier, or by the chat), so the workspace shows them
  const openProject = async (p: Project) => { const o = await engine.openProject(p.id); setCurrent({ ...p, running: o.running }); refreshProjects(); };
  const leaveProject = () => { setCurrent(null); refreshProjects(); };

  return (
    <div className="mw-app" data-morpheus-app-rendered>
      <TopBar project={current} providers={providers} engineUp={engineUp} onHome={leaveProject} onSettings={() => setSettingsOpen(true)}
        media={media} onMedia={() => setMediaOpen(true)} />
      <main className="mw-main">
        {current
          ? <Workspace key={current.id} project={current} providers={providers ?? []} lastEvent={lastEvent} />
          : <Shelf projects={projects} root={root} onOpen={openProject} onCreated={async p => { await refreshProjects(); await openProject(p); }} />}
      </main>
      {settingsOpen && <Settings providers={providers ?? []} onClose={() => setSettingsOpen(false)} onChanged={refreshProviders} />}
      {mediaOpen && <MediaAccounts project={current?.id} onClose={() => setMediaOpen(false)} onChanged={refreshMedia} />}
    </div>
  );
}
