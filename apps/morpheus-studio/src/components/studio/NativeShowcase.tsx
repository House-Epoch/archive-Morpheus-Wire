import { useEffect, useState } from 'react';
import { useMorpheusStore } from '../../store';
import { GraphNavigator } from './GraphNavigator';
import { VideoEditor } from './VideoEditor';
import type { NavigatorData } from './navigatorData';
import './navigator.css';

export function Showcase() {
  const project = useMorpheusStore(s => s.currentProject);
  const [tab, setTab] = useState<'graph' | 'video'>('graph');
  const [data, setData] = useState<NavigatorData | null>(null), [error, setError] = useState('');
  useEffect(() => {
    let active = true, pending = false;
    setData(null); setError('');
    const read = async () => {
      if (pending || !project?.localPath) return;
      pending = true;
      try {
        const next = await window.electronAPI!.graphOpen!(project.localPath);
        if (active) { setData(old => old?.revision === next.revision ? old : next); setError(''); }
      } catch (e) { if (active) setError(e instanceof Error ? e.message : String(e)); }
      finally { pending = false; }
    };
    void read(); const timer = setInterval(() => void read(), 3000);
    return () => { active = false; clearInterval(timer); };
  }, [project?.localPath]);
  return <section className="phase6-showcase" aria-label="Project views"><nav role="tablist" aria-label="Project views">
    <button data-testid="showcase-tab-project" role="tab" aria-selected={tab === 'graph'} onClick={() => setTab('graph')}>Graph Navigator</button>
    <button data-testid="showcase-tab-video" role="tab" aria-selected={tab === 'video'} onClick={() => setTab('video')}>Video</button><span>LOCAL STUDIO</span></nav>
    {error && <p role="alert">{error}</p>}
    {!data && !error && <p role="status">Reading the project graph…</p>}
    {data && project?.localPath && <><div hidden={tab !== 'graph'}><GraphNavigator data={data} projectId={project.id} /></div><div hidden={tab !== 'video'}><VideoEditor key={project.localPath} data={data} projectDir={project.localPath} projectId={project.id} /></div></>}
  </section>;
}
