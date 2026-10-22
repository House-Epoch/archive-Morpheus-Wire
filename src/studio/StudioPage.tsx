import '../cloud-connectors.css';
import './studio.css';
import { StudioRoom } from './StudioRoom';
import { StudioShelf } from './StudioShelf';

/**
 * The Studio, full window: the shelf of projects, or one project's room. The top bar goes back (room to shelf, shelf
 * to home) and shows the two balances; they are stubs until credit tracking exists.
 */
export function StudioPage({ token, project, onGo }: { token: string; project: string | null; onGo: (route: string) => void }) {
  return (
    <div className="st-page">
      <header className="st-bar">
        <div className="st-bar-left">
          <button type="button" className="st-back" aria-label={project ? 'Back to the shelf' : 'Back to home'} onClick={() => onGo(project ? 'studio' : '')}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12H5m6-6-6 6 6 6" /></svg>
          </button>
          <span className="mobile-bar-mark">MORPHEUS <em>WIRE</em></span>
          <span className="st-crumb">Studio</span>
        </div>
        <div className="st-balances" title="Balances are not tracked yet">
          <span>Wallet <b>—</b></span>
          <span>Higgsfield <b>—</b></span>
        </div>
      </header>
      {project ? <StudioRoom token={token} project={project} /> : <StudioShelf token={token} onOpen={id => onGo('studio/' + id)} />}
    </div>
  );
}
