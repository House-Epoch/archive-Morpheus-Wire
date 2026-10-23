import { useEffect, useRef, useState } from 'react';
import './outputs.css';
import { comicZipPath, errorText, fetchBlob, fileName, getComicPages, listWorkspaces, saveBlob, type ComicPages, type OutputWorkspace } from './outputs-api';

const REFRESH_MS = 240000;

/** The comic's pages in order, with a one-click download of the finished comic. */
export function ComicPanel({ token, project }: { token: string; project: string }) {
  const [workspaces, setWorkspaces] = useState<OutputWorkspace[] | null>(null);
  const [wsId, setWsId] = useState('');
  const [pages, setPages] = useState<ComicPages | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const life = useRef(new AbortController());
  const reload = useRef<() => void>(() => {});
  const lastReload = useRef(0);

  useEffect(() => {
    const c = new AbortController();
    life.current = c;
    return () => c.abort();
  }, []);

  useEffect(() => {
    const c = new AbortController();
    setWorkspaces(null);
    listWorkspaces(token, project, c.signal)
      .then(list => {
        if (c.signal.aborted) return;
        const comics = list.filter(w => w.output === 'comic');
        setWorkspaces(comics);
        setWsId(id => comics.some(w => w.id === id) ? id : comics[0]?.id ?? '');
      })
      .catch(e => { if (!c.signal.aborted) { setError(errorText(e)); setWorkspaces([]); } });
    return () => c.abort();
  }, [token, project]);

  useEffect(() => {
    if (!wsId) { setPages(null); return; }
    const c = new AbortController();
    setPages(null);
    const load = () => getComicPages(token, project, wsId, c.signal)
      .then(p => { if (!c.signal.aborted) { setPages(p); setError(''); } })
      .catch(e => { if (!c.signal.aborted) setError(errorText(e)); });
    reload.current = load;
    void load();
    const t = setInterval(load, REFRESH_MS);
    return () => { c.abort(); clearInterval(t); };
  }, [token, project, wsId]);

  const onImgError = () => {
    if (Date.now() - lastReload.current < 20000) return;
    lastReload.current = Date.now();
    reload.current();
  };

  const download = async () => {
    const ws = workspaces?.find(w => w.id === wsId);
    if (!ws || busy) return;
    setBusy(true); setError('');
    try {
      const blob = await fetchBlob(token, comicZipPath(project, wsId), life.current.signal);
      if (life.current.signal.aborted) return;
      saveBlob(blob, fileName(ws.name, '-comic.zip'));
    } catch (e) {
      if (!life.current.signal.aborted) setError(errorText(e));
    } finally {
      if (!life.current.signal.aborted) setBusy(false);
    }
  };

  if (!workspaces) return <p role="status" className="splash-hint st-pad">Loading your comic…</p>;
  const list = pages?.pages.slice().sort((a, b) => a.index - b.index) ?? [];
  return (
    <div className="st-cm">
      {workspaces.length > 1 ? (
        <label className="st-cm-pick">
          <span>Comic</span>
          <select value={wsId} onChange={e => setWsId(e.target.value)}>
            {workspaces.map(w => <option key={w.id} value={w.id}>{w.name || w.id}</option>)}
          </select>
        </label>
      ) : null}
      {error ? <p role="alert" className="splash-error st-cm-msg">{error}</p> : null}
      {!workspaces.length || (pages && !list.length) ? (
        <p className="splash-hint st-cm-empty">Your comic pages will appear here once they are generated.</p>
      ) : !pages ? (
        error ? null : <p role="status" className="splash-hint st-cm-msg">Loading pages…</p>
      ) : (
        <>
          <ol className="st-cm-grid">
            {list.map(p => (
              <li key={p.media_id} className="st-cm-card">
                <div className="st-cm-thumb"><img src={p.url} alt={`Page ${p.index}`} loading="lazy" onError={onImgError} /></div>
                <span className="st-cm-num">{p.index}</span>
              </li>
            ))}
          </ol>
          <div className="st-cm-bar">
            <button type="button" className="splash-button" disabled={busy} onClick={() => void download()}>{busy ? 'Preparing download…' : 'Download comic'}</button>
            <small className="st-cm-note">PDF plus each page as PNG.</small>
          </div>
        </>
      )}
    </div>
  );
}
