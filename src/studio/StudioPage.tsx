import { useEffect, useState } from 'react';
import '../cloud-connectors.css';
import './studio.css';
import { Balances } from './Balances';
import { StudioRoom } from './StudioRoom';
import { StudioShelf } from './StudioShelf';
import { DebugPanel } from './DebugPanel';
import { ErrorBoundary } from './ErrorBoundary';
import { installErrorCapture } from './observe';
import { setReportProject, setReportToken, studio, type StudioProject } from './api';

/**
 * The Studio, full window: the shelf of projects, or one project's room. The top bar goes back (room to shelf, shelf
 * to home) and shows the two balances: the credit wallet and the Higgsfield connection.
 */
export function StudioPage({ token, project, onGo }: { token: string; project: string | null; onGo: (route: string) => void }) {
  const [name, setName] = useState('');
  const [nameState, setNameState] = useState<'loading' | 'ready' | 'failed'>('loading');
  // Browser errors go to the operator's log under the person's token; the capture is installed once.
  useEffect(() => { setReportToken(token); }, [token]);
  useEffect(() => { setReportProject(project); }, [project]);
  useEffect(() => { installErrorCapture(); }, []);
  useEffect(() => {
    setName(''); setNameState('loading');
    if (!project) return;
    let live = true;
    studio<StudioProject>(token, '/projects/' + encodeURIComponent(project))
      .then(p => { if (!live) return; if (p.name) { setName(p.name); setNameState('ready'); } else setNameState('failed'); })
      .catch(() => { if (live) setNameState('failed'); });
    return () => { live = false; };
  }, [token, project]);
  const back = project ? 'Projects' : 'Homepage';
  return (
    <div className={'st-page' + (project ? ' in-room' : '')}>
      <header className="st-bar">
        <div className="st-bar-left">
          <button type="button" className="st-back has-label" aria-label={project ? 'Back to projects' : 'Back to the homepage'} title={project ? 'Back to projects' : 'Back to the homepage'} onClick={() => onGo(project ? 'studio' : '')}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5m6-6-6 6 6 6" /></svg>
            <span className="st-back-label" aria-hidden="true">{back}</span>
          </button>
          <span className="mobile-bar-mark">MORPHEUS <em>WIRE</em></span>
          {project ? (nameState === 'loading'
            ? <span className="st-bar-name st-bar-name-skel"><span className="st-name-skel" aria-hidden="true" /><span className="cc-sr">Loading project name</span></span>
            : <span className="st-bar-name" title={name || undefined}>{name || 'Untitled project'}</span>) : null}
          <span className="st-crumb">Studio</span>
        </div>
        <Balances token={token} showVideo={!!project} />
        {project ? <DebugPanel token={token} project={project} /> : null}
      </header>
      <ErrorBoundary key={project ?? 'shelf'}>
        {project ? <StudioRoom token={token} project={project} onOpen={id => onGo('studio/' + id)} /> : <StudioShelf token={token} onOpen={id => onGo('studio/' + id)} />}
      </ErrorBoundary>
    </div>
  );
}
