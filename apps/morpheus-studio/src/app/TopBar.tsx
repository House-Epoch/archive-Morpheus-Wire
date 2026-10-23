import { BrandMark } from '../components/studio/BrandMark';
import type { MediaProvider, Project, Provider } from '../lib/engine';
import { shortName } from '../lib/names';

/** Logo + project crumb | the connected CLIs + engine state + settings | media provider. */
export function TopBar({ project, providers, engineUp, onHome, onSettings, media, onMedia }: {
  project: Project | null; providers: Provider[] | null; engineUp: boolean | null; onHome: () => void; onSettings: () => void;
  media: MediaProvider[]; onMedia: () => void;
}) {
  const connected = (providers ?? []).filter(p => p.state === 'connected');
  const higgs = media.find(m => m.id === 'higgsfield');
  return (
    <header className="mw-topbar">
      <div className="mw-topbar-left">
        <button className="mw-brand" onClick={onHome} aria-label="All projects">
          <BrandMark size={26} strokeWidth={170} />
          <span>Morpheus <em>Wire</em></span>
        </button>
        {project && <><span className="mw-crumb-sep">/</span><span className="mw-crumb">{project.name}</span></>}
      </div>
      <div className="mw-topbar-center">
        <button className="mw-pill mw-pill-cli" onClick={onSettings} title="Your connected CLIs">
          <span className="mw-mono">&gt;_</span>
          <span>{connected.length ? connected.map(p => shortName(p.provider, p.name)).join(' · ') : providers ? 'Connect a CLI' : 'Checking CLIs…'}</span>
        </button>
        <span className={'mw-pill mw-engine ' + (engineUp ? 'is-up' : engineUp === false ? 'is-down' : '')}>
          <i className="mw-dot" />Engine
        </span>
        <button className="mw-icon-btn" onClick={onSettings} aria-label="Settings">⚙</button>
      </div>
      <div className="mw-topbar-right">
        <button className="mw-pill mw-pill-media" onClick={onMedia} title="Media accounts">
          <i className={'mw-dot' + (higgs?.connected ? '' : ' is-idle')} />Higgsfield<span className="mw-muted">{higgs?.connected ? 'connected' : 'connect'}</span>
        </button>
      </div>
    </header>
  );
}
