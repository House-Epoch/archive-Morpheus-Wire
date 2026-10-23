import { useEffect, useState } from 'react';
import { engine, type MediaProvider } from '../lib/engine';

/** The person's own media accounts (Higgsfield). Sign-in happens on the provider's site; tokens stay sealed on this machine. */
export function MediaAccounts({ project, onClose, onChanged }: { project?: string; onClose: () => void; onChanged: () => void }) {
  const [list, setList] = useState<MediaProvider[] | null>(null);
  const [note, setNote] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const load = () => engine.media(project).then(r => setList(r.providers.filter(p => p.id !== 'runway'))).catch(e => setNote({ _: e.message }));
  useEffect(() => { load(); }, []);   // eslint-disable-line react-hooks/exhaustive-deps

  const connect = async (p: MediaProvider) => {
    setBusy(p.id); setNote(n => ({ ...n, [p.id]: 'Opening sign-in…' }));
    try {
      const { url } = await engine.mediaConnect(p.id, project);
      window.open(url, '_blank', 'noopener');
      setNote(n => ({ ...n, [p.id]: `Finish signing in to ${p.name} in the window that opened, then come back here.` }));
    } catch (e: any) { setNote(n => ({ ...n, [p.id]: e.message })); } finally { setBusy(null); }
  };
  const check = async (p: MediaProvider) => {
    setBusy(p.id);
    try { const r = await engine.mediaCheck(p.id, project); setNote(n => ({ ...n, [p.id]: `Signed in · ${r.tools.length} tools available` })); }
    catch (e: any) { setNote(n => ({ ...n, [p.id]: e.message })); } finally { setBusy(null); }
  };
  const remove = async (p: MediaProvider) => { setBusy(p.id); try { await engine.mediaDisconnect(p.id, project); await load(); onChanged(); } finally { setBusy(null); } };

  return (
    <div className="mw-modal-back" onClick={onClose}>
      <div className="mw-modal is-wide" onClick={e => e.stopPropagation()} role="dialog" aria-label="Media accounts">
        <h3>Media accounts</h3>
        <p className="mw-muted">Images and video are made with your own account. Morpheus Wire asks before anything spends credits.</p>
        {note._ && <p className="mw-error">{note._}</p>}
        <ul className="mw-providers">
          {(list ?? []).map(p => (
            <li key={p.id}>
              <div><b>{p.name}</b><span className="mw-muted">{p.about}</span>{note[p.id] && <small>{note[p.id]}</small>}</div>
              <div style={{ display: 'flex', gap: 8 }}>
                {p.connected && <button className="mw-btn mw-btn-sm" disabled={!!busy} onClick={() => check(p)}>Check</button>}
                {p.connected
                  ? <button className="mw-btn mw-btn-sm" disabled={!!busy} onClick={() => remove(p)}>Disconnect</button>
                  : <button className="mw-btn mw-btn-sm mw-btn-primary" disabled={!!busy} onClick={() => connect(p)}>{busy === p.id ? '…' : 'Connect'}</button>}
              </div>
            </li>
          ))}
          {!list && <li className="mw-muted">Loading…</li>}
        </ul>
        <div className="mw-actions"><button className="mw-btn" onClick={() => { onChanged(); onClose(); }}>Done</button></div>
      </div>
    </div>
  );
}
