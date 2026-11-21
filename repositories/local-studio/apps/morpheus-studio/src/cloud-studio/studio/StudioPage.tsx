import { useEffect, useState } from 'react';
import '../cloud-connectors.css';
import './studio.css';
import { Balances } from './Balances';
import { StudioRoom } from './StudioRoom';
import { StudioShelf } from './StudioShelf';
import { isStudioUnavailable, studio, type StudioProject } from './api';
import { pickProject } from './landing';

/**
 * The Studio, full window: the shelf of projects, or one project's room. The top bar goes back (room to shelf, shelf
 * to home) and shows the payer picker: who pays for generation and their balance.
 * When this site has no Studio service, a plain notice replaces the page instead of a blank screen.
 */
export function StudioPage({ token, project, onGo, onSignOut }: { token: string; project: string | null; onGo: (route: string) => void; onSignOut?: () => void }) {
  const [name, setName] = useState('');
  const [nameState, setNameState] = useState<'loading' | 'ready' | 'failed'>('loading');
  const [unavailable, setUnavailable] = useState(false);
  useEffect(() => {
    // One probe decides whether the Studio exists here; the page's own calls then fail quietly as before.
    let live = true;
    studio(token, '/projects').catch(e => { if (live && isStudioUnavailable(e)) setUnavailable(true); });
    return () => { live = false; };
  }, [token]);
  useEffect(() => {
    setName(''); setNameState('loading');
    if (!project) return;
    let live = true;
    studio<StudioProject>(token, '/projects/' + encodeURIComponent(project))
      .then(p => { if (!live) return; if (p.name) { setName(p.name); setNameState('ready'); } else setNameState('failed'); })
      .catch(() => { if (live) setNameState('failed'); });
    return () => { live = false; };
  }, [token, project]);
  if (unavailable) {
    return (
      <div className="st-page">
        <main className="st-unavailable" role="status" data-testid="studio-unavailable">
          <h1>The Studio is not available on this site yet.</h1>
          <p>Your account is not affected. Go back to the homepage{onSignOut ? ' or sign out' : ''}.</p>
          <div className="st-unavailable-actions">
            <button type="button" onClick={() => onGo('')}>Back to the homepage</button>
            {onSignOut ? <button type="button" className="is-quiet" onClick={onSignOut}>Sign out</button> : null}
          </div>
        </main>
      </div>
    );
  }
  // A pick is the only way into a room: a tape, a new project, or a room's "Open it".
  const open = (id: string) => { pickProject(id); onGo('studio/' + id); };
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
        <Balances token={token} />
      </header>
      {project ? <StudioRoom token={token} project={project} onOpen={open} /> : <StudioShelf token={token} onOpen={open} />}
    </div>
  );
}
