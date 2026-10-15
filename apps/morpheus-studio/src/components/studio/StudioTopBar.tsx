import { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Server, Settings, Terminal } from 'lucide-react';
import { AnimatedLogo } from '../MorpheusLogo';
import { rankProviders, selectionLabel, useChatModel, type ChatEffort } from '../../store/chatModel';

const EFFORTS: { id: ChatEffort; label: string }[] = [
  { id: 'low', label: 'Low' }, { id: 'medium', label: 'Med' }, { id: 'high', label: 'High' }, { id: 'max', label: 'Max' },
];

function ModelSwitcher({ onManage }: { onManage: () => void }) {
  const { selection, providers, loaded, signedIn, setSelection, loadProviders, loadAuth } = useChatModel();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const label = selectionLabel(providers, selection);
  const ranked = rankProviders(providers, signedIn);
  const current = providers.find((p) => p.providerId === selection.provider);

  useEffect(() => { if (!loaded) void loadProviders(); }, [loaded, loadProviders]);
  // Sign-in can change in Settings or a browser; re-read it each time the menu opens.
  useEffect(() => { if (open) void loadAuth(); }, [open, loadAuth]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!rootRef.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    window.addEventListener('mousedown', close);
    window.addEventListener('keydown', esc);
    return () => { window.removeEventListener('mousedown', close); window.removeEventListener('keydown', esc); };
  }, [open]);

  return (
    <div className="studio-model" ref={rootRef}>
      <button type="button" className={`studio-cluster-btn${open ? ' is-open' : ''}`} aria-haspopup="listbox" aria-expanded={open}
        onClick={() => setOpen((v) => !v)} data-testid="model-switcher">
        <Terminal size={15} className="studio-accent" aria-hidden="true" />
        <span>{label.cli}</span>
        <span className="studio-muted studio-hide-sm">{[label.model, label.effort].filter(Boolean).join(' · ')}</span>
        <ChevronDown size={14} className="studio-faint" aria-hidden="true" />
      </button>
      {open ? (
        <div className="studio-model-menu" role="listbox" aria-label="Chat model" data-testid="model-menu">
          {ranked.length === 0 ? <p className="studio-model-empty">{loaded ? 'No supported CLI was found on this computer.' : 'Looking for installed CLIs…'}</p> : null}
          {ranked.flatMap(({ provider, connected, reason }) => provider.models.map((model) => {
            const active = provider.providerId === selection.provider && model.modelId === selection.model;
            return (
              <button key={`${provider.providerId}:${model.modelId}`} type="button" role="option" aria-selected={active}
                aria-disabled={!connected} disabled={!connected} title={reason ? `${provider.label}: ${reason.toLowerCase()} — connect it in Manage adapters` : undefined}
                className={`studio-model-option${active ? ' is-active' : ''}${connected ? '' : ' is-unavailable'}`}
                onClick={() => setSelection({ provider: provider.providerId, model: model.modelId })}>
                <span><strong>{provider.label}</strong><small>{model.label}</small></span>
                {active ? <Check size={16} className="studio-accent" aria-hidden="true" /> : reason ? <em className="studio-model-reason">{reason}</em> : null}
              </button>
            );
          }))}
          {current && current.efforts.length > 0 ? (
            <div className="studio-model-effort">
              <span>Effort</span>
              <div role="group" aria-label="Effort">
                {EFFORTS.map((effort) => (
                  <button key={effort.id} type="button" aria-pressed={selection.effort === effort.id}
                    className={selection.effort === effort.id ? 'is-active' : ''}
                    onClick={() => setSelection({ effort: effort.id })}>{effort.label}</button>
                ))}
              </div>
            </div>
          ) : null}
          <button type="button" className="studio-model-manage" onClick={() => { setOpen(false); onManage(); }}>Manage adapters…</button>
        </div>
      ) : null}
    </div>
  );
}

export function StudioTopBar({
  projectName,
  onProjects,
  onSettings,
  settingsActive = false,
}: {
  projectName?: string | null;
  onProjects: () => void;
  onSettings: (section?: string) => void;
  settingsActive?: boolean;
}) {
  const [engine, setEngine] = useState<'ready' | 'needs-setup' | 'unknown'>('unknown');
  const [higgsfield, setHiggsfield] = useState<'connected' | 'disconnected' | 'unknown'>('unknown');
  const [credits, setCredits] = useState<number | null>(null);

  // The engine is checked once per launch; Settings re-checks it on demand.
  useEffect(() => {
    let cancelled = false;
    window.electronAPI?.getEngineStatus()
      .then((status) => { if (!cancelled) setEngine(status.engine.ok ? 'ready' : 'needs-setup'); })
      .catch(() => { if (!cancelled) setEngine('needs-setup'); });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    const api = window.electronAPI;
    let cancelled = false;
    const check = async () => {
      try {
        // A successful balance read is the connection check: the official CLI
        // only answers it for a signed-in account. The number is shown, never estimated.
        const account = await api?.getHiggsfieldAccount();
        const credits = Number(account?.credits);
        if (!cancelled) {
          setHiggsfield(Number.isFinite(credits) ? 'connected' : 'disconnected');
          setCredits(Number.isFinite(credits) ? credits : null);
        }
      } catch { if (!cancelled) { setHiggsfield('disconnected'); setCredits(null); } }
    };
    void check();
    const timer = window.setInterval(check, 60000);
    const onChange = () => void check();
    window.addEventListener('morpheus:higgsfield-changed', onChange);
    window.addEventListener('morpheus:credits-refresh', onChange);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      window.removeEventListener('morpheus:higgsfield-changed', onChange);
      window.removeEventListener('morpheus:credits-refresh', onChange);
    };
  }, []);

  return (
    <header className="studio-topbar" data-testid="studio-topbar">
      <div className="studio-topbar-left">
        <button type="button" className="studio-brand" onClick={onProjects} aria-label="All projects" data-testid="topbar-projects">
          <span className="studio-brand-mark"><AnimatedLogo size={30} density="low" strokeMul={2.4} /></span>
          <span className="studio-brand-name studio-hide-sm">Morpheus<em>Wire</em></span>
        </button>
        {projectName ? (
          <>
            <span className="studio-crumb-sep" aria-hidden="true">/</span>
            <span className="studio-crumb" title={projectName} data-testid="topbar-project-name">{projectName}</span>
          </>
        ) : settingsActive ? (
          <>
            <span className="studio-crumb-sep" aria-hidden="true">/</span>
            <span className="studio-crumb">Settings</span>
          </>
        ) : null}
      </div>

      <div className="studio-cluster">
        <ModelSwitcher onManage={() => onSettings('models')} />
        <span className="studio-cluster-sep" aria-hidden="true" />
        <button type="button" className="studio-cluster-btn studio-dim" onClick={() => onSettings('engine')}
          title={engine === 'needs-setup' ? 'The engine needs setting up' : 'The engine on this computer'} data-testid="topbar-engine">
          <span className={`studio-dot is-${engine === 'needs-setup' ? 'bad' : 'good'}`} aria-hidden="true" />
          <Server size={15} aria-hidden="true" />
          <span className="studio-hide-sm">Engine</span>
        </button>
        <button type="button" className={`studio-cluster-icon${settingsActive ? ' is-active' : ''}`} aria-label="Settings"
          onClick={() => onSettings()} data-testid="topbar-settings">
          <Settings size={16} />
        </button>
      </div>

      <div className="studio-topbar-right">
        <button type="button" className="studio-pill" onClick={() => onSettings('higgsfield')}
          title={higgsfield === 'connected' ? 'Higgsfield media generation is connected' : 'Connect Higgsfield to render images and video'}
          data-testid="topbar-higgsfield">
          <span className={`studio-dot is-${higgsfield === 'connected' ? 'good' : 'warn'}`} aria-hidden="true" />
          {higgsfield === 'connected' ? 'Higgsfield' : 'Connect Higgsfield'}
          {higgsfield === 'connected' && credits !== null ? (
            <span className="studio-credits" data-testid="topbar-credits" title="Credits left on your Higgsfield account">
              {Math.floor(credits).toLocaleString()} <small>credits</small>
            </span>
          ) : null}
        </button>
      </div>
    </header>
  );
}
