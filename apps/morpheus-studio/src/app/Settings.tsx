import { useState } from 'react';
import { engine, type Provider } from '../lib/engine';
import { versionLabel } from '../lib/names';

const ACTION: Record<Provider['state'], string> = { not_installed: 'Install', needs_auth: 'Authorize', connected: 'Connected' };

/** Connect your own CLIs (INSTALL -> AUTHORIZE -> CONNECTED), and the Stage 1 worker count. */
export function Settings({ providers, onClose, onChanged }: { providers: Provider[]; onClose: () => void; onChanged: () => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<Record<string, string>>({});
  const [cap, setCap] = useState(() => Number(localStorage.getItem('mw.stage1Cap')) || 10);
  const act = async (p: Provider) => {
    if (p.state === 'connected') return;
    setBusy(p.provider); setNote(n => ({ ...n, [p.provider]: p.state === 'not_installed' ? 'Installing…' : 'Opening sign-in in your browser…' }));
    try {
      const r: any = p.state === 'not_installed' ? await engine.install(p.provider) : await engine.authorize(p.provider);
      setNote(n => ({ ...n, [p.provider]: r.state === 'connected' ? 'Connected' : r.authUrl ? `Finish sign-in: ${r.authUrl}` : r.output || r.detail || 'Not finished yet' }));
    } catch (e: any) { setNote(n => ({ ...n, [p.provider]: e.message })); }
    finally { setBusy(null); onChanged(); }
  };
  return (
    <div className="mw-modal-back" onClick={onClose}>
      <div className="mw-modal is-wide" onClick={e => e.stopPropagation()} role="dialog" aria-label="Settings">
        <h3>Your AI tools</h3>
        <p className="mw-muted">Morpheus Wire works through the command-line tools you already use, signed in with your own accounts. Nothing is set up behind your back: install and sign-in run only when you press the button.</p>
        <ul className="mw-providers">
          {providers.map(p => (
            <li key={p.provider}>
              <div><b>{p.name}</b><span className="mw-muted">{p.version ? versionLabel(p.version) : p.state === 'not_installed' ? 'Not installed' : ''}</span>{note[p.provider] && <small>{note[p.provider]}</small>}</div>
              <button className={'mw-btn mw-btn-sm ' + (p.state === 'connected' ? 'is-connected' : 'mw-btn-primary')} disabled={busy !== null || p.state === 'connected'} onClick={() => act(p)}>
                {busy === p.provider ? '…' : ACTION[p.state]}
              </button>
            </li>
          ))}
        </ul>
        <h3>Story extraction</h3>
        <label className="mw-inline">Workers at once
          <input type="number" min={1} max={40} value={cap} onChange={e => {
            // the field shows exactly what is typed; only a whole number from 1 to 40 is saved
            setCap(e.target.value as unknown as number);
            const v = Number(e.target.value);
            if (Number.isInteger(v) && v >= 1 && v <= 40) localStorage.setItem('mw.stage1Cap', String(v));
          }} onBlur={() => setCap(Number(localStorage.getItem('mw.stage1Cap')) || 10)} />
        </label>
        <p className="mw-muted">Each 25-token moment is read by one short-lived worker. More workers finish sooner and use your plan's limits faster.</p>
        <div className="mw-actions"><button className="mw-btn" onClick={onClose}>Done</button></div>
      </div>
    </div>
  );
}
