import { useCallback, useEffect, useLayoutEffect, useRef, useState, type DragEvent, type KeyboardEvent } from 'react';
import './outputs.css';
import { comicZipPath, fetchBlob, fileName, getComicPages, listWorkspaces, saveBlob, saveComicOrder, type ComicPage, type OutputWorkspace } from './outputs-api';

const REFRESH_MS = 240000;
const WIDE_PX = 560;
const COMPACT_PX = 460;
const SKELETONS = [0, 1, 2, 3, 4, 5];

type Save = 'idle' | 'saving' | 'saved';

const Chevron = ({ dir }: { dir: 'left' | 'right' }) => (
  <svg viewBox="0 0 24 24" aria-hidden="true"><path d={dir === 'left' ? 'M15 5l-7 7 7 7' : 'M9 5l7 7-7 7'} /></svg>
);

const Grip = () => (
  <svg viewBox="0 0 24 24" aria-hidden="true" className="st-ce-gripsvg"><g stroke="none" fill="currentColor">{[8, 12, 16].map(y => [9, 15].map(x => <circle key={`${x}${y}`} cx={x} cy={y} r="1.5" />))}</g></svg>
);

const Shift = ({ dir }: { dir: 'left' | 'right' }) => (
  <svg viewBox="0 0 24 24" aria-hidden="true"><path d={dir === 'left' ? 'M4 5v14M20 12H9m4-5l-5 5 5 5' : 'M20 5v14M4 12h11m-4-5l5 5-5 5'} /></svg>
);

const ratio = (p: ComicPage) => (p.width > 0 && p.height > 0 ? `${p.width} / ${p.height}` : '2 / 3');
const comicName = (w: OutputWorkspace, i: number) => w.name?.trim() || `Comic ${i + 1}`;
const pageWord = (n: number) => `${n} ${n === 1 ? 'page' : 'pages'}`;

function Skeleton() {
  return (
    <div className="st-cm st-ce" data-testid="comic-editor" aria-busy="true">
      <p role="status" className="st-ce-sr">Loading your comic…</p>
      <div className="st-ce-head"><span className="st-ce-skel st-ce-skel-title" /><span className="st-ce-skel st-ce-skel-btn" /></div>
      <ol className="st-cm-grid st-ce-grid" aria-hidden="true">
        {SKELETONS.map(i => <li key={i} className="st-ce-card"><span className="st-ce-skel st-ce-skel-thumb" /></li>)}
      </ol>
    </div>
  );
}

/** The comic as an editor: pages in reading order, reorder them, preview one large, download the finished comic. */
export function ComicPanel({
  token,
  project,
  workspaceId,
  onWorkspaceChange,
  onAsk,
}: {
  token: string;
  project: string;
  workspaceId?: string | null;
  onWorkspaceChange?: (id: string) => void;
  onAsk?: (text: string) => void;
}) {
  const [workspaces, setWorkspaces] = useState<OutputWorkspace[] | null>(null);
  const [wsId, setWsId] = useState(workspaceId ?? '');
  const [items, setItems] = useState<ComicPage[] | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [save, setSave] = useState<Save>('idle');
  const [selected, setSelected] = useState('');
  const [overlay, setOverlay] = useState(false);
  const [broken, setBroken] = useState<Set<string>>(() => new Set());
  const [dragId, setDragId] = useState('');
  const [overId, setOverId] = useState('');
  const [width, setWidth] = useState(1000);

  const root = useRef<HTMLDivElement>(null);
  const life = useRef(new AbortController());
  const reload = useRef<() => void>(() => {});
  const lastReload = useRef(0);
  const confirmed = useRef<string[]>([]);
  const pending = useRef(0);
  const chain = useRef<Promise<void>>(Promise.resolve());
  const focusAfter = useRef('');
  const closeBtn = useRef<HTMLButtonElement>(null);
  const itemsRef = useRef<ComicPage[] | null>(null);
  itemsRef.current = items;

  const ready = !!items?.length;
  const wide = width >= WIDE_PX;
  const compact = width < COMPACT_PX;

  useEffect(() => {
    const c = new AbortController();
    life.current = c;
    return () => c.abort();
  }, []);

  useLayoutEffect(() => {
    const el = root.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(entries => setWidth(Math.round(entries[0].contentRect.width)));
    ro.observe(el);
    setWidth(Math.round(el.getBoundingClientRect().width));
    return () => ro.disconnect();
  }, [ready]);

  const wsGen = useRef(0);
  useEffect(() => {
    if (workspaceId && workspaceId !== wsId && (!workspaces || workspaces.some(w => w.id === workspaceId))) {
      setWsId(workspaceId);
    }
  }, [workspaceId, wsId, workspaces]);

  useEffect(() => {
    const c = new AbortController();
    const gen = ++wsGen.current;
    setWorkspaces(null); setLoadFailed(false);
    listWorkspaces(token, project, c.signal)
      .then(list => {
        if (c.signal.aborted || gen !== wsGen.current) return;
        const comics = list.filter(w => w.output === 'comic');
        setWorkspaces(comics);
        setWsId(id => {
          if (workspaceId && comics.some(w => w.id === workspaceId)) return workspaceId;
          return comics.some(w => w.id === id) ? id : comics[0]?.id ?? '';
        });
      })
      .catch(() => { if (!c.signal.aborted && gen === wsGen.current) { setLoadFailed(true); setWorkspaces([]); } });
    return () => c.abort();
  }, [token, project, attempt, workspaceId]);

  useEffect(() => {
    setItems(null); setSelected(''); setOverlay(false); setSave('idle'); setNotice('');
    if (!wsId) return;
    const c = new AbortController();
    const load = () => getComicPages(token, project, wsId, c.signal)
      .then(p => {
        if (c.signal.aborted) return;
        // A reorder in flight owns the screen; the next refresh will catch up.
        if (pending.current > 0 && itemsRef.current) return;
        const next = p.pages.slice().sort((a, b) => a.index - b.index);
        confirmed.current = next.map(x => x.media_id);
        setItems(next);
        setBroken(new Set());
        setLoadFailed(false);
        setSelected(s => next.some(x => x.media_id === s) ? s : next[0]?.media_id ?? '');
      })
      .catch(() => { if (!c.signal.aborted && !itemsRef.current) setLoadFailed(true); });
    reload.current = load;
    void load();
    const t = setInterval(load, REFRESH_MS);
    return () => { c.abort(); clearInterval(t); };
  }, [token, project, wsId, attempt]);

  const onImgError = (id: string) => {
    setBroken(b => (b.has(id) ? b : new Set(b).add(id)));
    if (Date.now() - lastReload.current < 20000) return;
    lastReload.current = Date.now();
    reload.current();
  };

  const download = async () => {
    const i = workspaces?.findIndex(w => w.id === wsId) ?? -1;
    const ws = i >= 0 ? workspaces![i] : undefined;
    if (!ws || busy) return;
    setBusy(true); setNotice('');
    try {
      const blob = await fetchBlob(token, comicZipPath(project, wsId), life.current.signal);
      if (life.current.signal.aborted) return;
      saveBlob(blob, fileName(comicName(ws, i), '-comic.zip'));
    } catch {
      if (!life.current.signal.aborted) setNotice('Couldn’t prepare the download. Try again.');
    } finally {
      if (!life.current.signal.aborted) setBusy(false);
    }
  };

  const move = (from: number, to: number, focus = '') => {
    const cur = itemsRef.current;
    if (!cur || from === to || from < 0 || to < 0 || from >= cur.length || to >= cur.length) return;
    const next = cur.slice();
    const [p] = next.splice(from, 1);
    next.splice(to, 0, p);
    const ids = next.map(x => x.media_id);
    itemsRef.current = next;
    setItems(next);
    setNotice('');
    focusAfter.current = focus || `card:${p.media_id}`;
    pending.current += 1;
    setSave('saving');
    const ws = wsId;
    chain.current = chain.current.then(async () => {
      try {
        await saveComicOrder(token, project, ws, ids, life.current.signal);
        if (life.current.signal.aborted) return;
        confirmed.current = ids;
        pending.current -= 1;
        if (pending.current === 0) setSave('saved');
      } catch {
        if (life.current.signal.aborted) return;
        pending.current -= 1;
        // Put everything back to the last order the server accepted.
        const byId = new Map((itemsRef.current ?? []).map(x => [x.media_id, x]));
        const back = confirmed.current.map(id => byId.get(id)).filter((x): x is ComicPage => !!x);
        if (back.length === confirmed.current.length) { itemsRef.current = back; setItems(back); }
        setNotice('Couldn’t save the new order. Try again.');
        if (pending.current === 0) setSave('idle');
      }
    });
  };

  // Keep the keyboard on the thing that was just moved.
  useEffect(() => {
    const want = focusAfter.current;
    if (!want || !root.current) return;
    focusAfter.current = '';
    const [kind, id] = [want.slice(0, want.indexOf(':')), want.slice(want.indexOf(':') + 1)];
    const card = Array.from(root.current.querySelectorAll<HTMLElement>('[data-id]')).find(e => e.dataset.id === id);
    if (!card) return;
    const btn = kind === 'card' ? null : card.querySelector<HTMLButtonElement>(`[data-move="${kind}"]`);
    (btn && !btn.disabled ? btn : card).focus();
  }, [items]);

  const count = items?.length ?? 0;
  const selIdx = items ? items.findIndex(p => p.media_id === selected) : -1;
  const go = useCallback((delta: number) => {
    const cur = itemsRef.current;
    if (!cur?.length) return;
    setSelected(s => {
      const i = cur.findIndex(p => p.media_id === s);
      const n = Math.min(cur.length - 1, Math.max(0, (i < 0 ? 0 : i) + delta));
      return cur[n].media_id;
    });
  }, []);

  useEffect(() => {
    if (!overlay) return;
    closeBtn.current?.focus();
    const onKey = (e: globalThis.KeyboardEvent) => { if (e.key === 'Escape') setOverlay(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [overlay]);

  useEffect(() => { if (wide) setOverlay(false); }, [wide]);

  const onRootKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
    const t = e.target as HTMLElement;
    if (t.tagName === 'SELECT' || t.tagName === 'INPUT' || t.tagName === 'TEXTAREA') return;
    if (e.key === 'ArrowLeft') { e.preventDefault(); go(-1); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); go(1); }
  };

  const onCardKey = (e: KeyboardEvent<HTMLDivElement>, i: number, p: ComicPage) => {
    if (e.target !== e.currentTarget) return;
    if (e.altKey && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
      e.preventDefault();
      move(i, i + (e.key === 'ArrowLeft' ? -1 : 1));
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      setSelected(p.media_id);
      if (!wide) setOverlay(true);
    }
  };

  const dragOver = (e: DragEvent<HTMLDivElement>, id: string) => {
    if (!dragId) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    if (overId !== id) setOverId(id);
  };
  const drop = (e: DragEvent<HTMLDivElement>, to: number) => {
    e.preventDefault();
    const from = (itemsRef.current ?? []).findIndex(p => p.media_id === dragId);
    setDragId(''); setOverId('');
    move(from, to, `card:${dragId}`);
  };

  if (!workspaces || (wsId && !items && !loadFailed)) return <Skeleton />;

  if (loadFailed) {
    return (
      <div className="st-cm st-cm-fill" data-testid="comic-editor">
        <div className="st-empty">
          <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="M12 7v6M12 16.5v.5" /></svg>
          <strong role="alert">Couldn&rsquo;t load your comic.</strong>
          <button type="button" className="splash-button" onClick={() => setAttempt(a => a + 1)}>Try again</button>
        </div>
      </div>
    );
  }

  const wsIndex = workspaces.findIndex(w => w.id === wsId);
  const title = workspaces.length > 1 ? (
    <label className="st-cm-pick st-ce-pick">
      <span className="st-ce-sr">Comic</span>
      <select value={wsId} onChange={e => { setWsId(e.target.value); onWorkspaceChange?.(e.target.value); }} aria-label="Choose a comic">
        {workspaces.map((w, i) => <option key={w.id} value={w.id}>{comicName(w, i)}</option>)}
      </select>
    </label>
  ) : wsIndex >= 0 ? <h2 className="st-ce-title">{comicName(workspaces[wsIndex], wsIndex)}</h2> : null;

  if (!workspaces.length || !count) {
    const none = !workspaces.length;
    return (
      <div className="st-cm st-cm-fill" data-testid="comic-editor">
        {title ? <div className="st-ce-head">{title}</div> : null}
        <div className="st-empty">
          <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="2" /><path d="M3 12h18M12 3v9M9 12v9" /></svg>
          <strong>{none ? 'No comic yet' : 'No pages yet'}</strong>
          <p>Ask Morpheus to turn your story into comic pages.</p>
          <button type="button" className="splash-button" onClick={() => onAsk?.('Make comic pages from my story.')}>Plan comic pages</button>
        </div>
      </div>
    );
  }

  const list = items ?? [];
  const cur = selIdx >= 0 ? list[selIdx] : list[0];
  const curIdx = selIdx >= 0 ? selIdx : 0;
  const showPreview = wide || overlay;

  const preview = cur ? (
    <aside
      className={'st-ce-preview' + (wide ? '' : ' is-overlay')}
      data-testid="comic-preview"
      {...(wide ? { 'aria-label': 'Page preview' } : { role: 'dialog', 'aria-modal': true, 'aria-label': 'Page preview' })}
    >
      {!wide ? (
        <div className="st-ce-ohead">
          <strong className="st-ce-oname">{wsIndex >= 0 ? comicName(workspaces[wsIndex], wsIndex) : 'Comic'}</strong>
        </div>
      ) : null}
      {!wide ? (
        <button type="button" ref={closeBtn} className="st-ce-close" aria-label="Close preview" onClick={() => setOverlay(false)}>
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
        </button>
      ) : null}
      <div className="st-ce-stage">
        {broken.has(cur.media_id) ? (
          <div className="st-ce-broken" style={{ aspectRatio: ratio(cur) }}>Page couldn&rsquo;t load</div>
        ) : (
          <img key={cur.url} src={cur.url} alt={`Page ${curIdx + 1}`} onError={() => onImgError(cur.media_id)} />
        )}
      </div>
      <div className="st-ce-nav">
        <button type="button" className="st-ce-icon" aria-label="Previous page" disabled={curIdx === 0} onClick={() => go(-1)}><Chevron dir="left" /></button>
        <span className="st-ce-which" aria-live="polite">Page {curIdx + 1} of {count}</span>
        <button type="button" className="st-ce-icon" aria-label="Next page" disabled={curIdx === count - 1} onClick={() => go(1)}><Chevron dir="right" /></button>
      </div>
    </aside>
  ) : null;

  return (
    <div
      ref={root}
      className={'st-cm st-ce' + (wide ? ' is-wide' : '') + (compact ? ' is-compact' : '')}
      data-testid="comic-editor"
      onKeyDown={onRootKey}
    >
      <header className="st-ce-head">
        <div className="st-ce-who">
          {title}
          <span className="st-ce-count">{pageWord(count)}</span>
          <span className={'st-ce-save' + (save === 'idle' ? ' is-idle' : '')} role="status">{save === 'saving' ? 'Saving…' : save === 'saved' ? 'Saved' : ''}</span>
        </div>
        <div className="st-ce-dl">
          <button type="button" className="splash-button" data-testid="comic-download" disabled={busy} onClick={() => void download()}>
            {busy ? 'Preparing download…' : 'Download comic'}
          </button>
          <small className="st-cm-note">PDF plus each page as an image.</small>
        </div>
      </header>
      {notice ? <p role="alert" className="splash-error st-cm-msg">{notice}</p> : null}
      <div className="st-ce-body">
        <div className="st-ce-main">
          <ol className="st-cm-grid st-ce-grid">
            {list.map((p, i) => {
              const n = i + 1;
              return (
                <li key={p.media_id} className="st-ce-li">
                  <div
                    className={'st-ce-card' + (p.media_id === cur?.media_id ? ' is-on' : '') + (dragId === p.media_id ? ' is-drag' : '') + (overId === p.media_id && dragId !== p.media_id ? ' is-over' : '')}
                    data-id={p.media_id}
                    data-testid={`comic-page-${n}`}
                    role="group"
                    aria-label={`Page ${n}`}
                    aria-current={p.media_id === cur?.media_id ? 'true' : undefined}
                    tabIndex={0}
                    draggable
                    onClick={() => { setSelected(p.media_id); if (!wide) setOverlay(true); }}
                    onKeyDown={e => onCardKey(e, i, p)}
                    onDragStart={e => { setDragId(p.media_id); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(n)); }}
                    onDragOver={e => dragOver(e, p.media_id)}
                    onDrop={e => drop(e, i)}
                    onDragEnd={() => { setDragId(''); setOverId(''); }}
                  >
                    <div className="st-ce-well">
                      <div className="st-cm-thumb st-ce-thumb">
                        {broken.has(p.media_id)
                          ? <span className="st-ce-broken">Page couldn&rsquo;t load</span>
                          : <img key={p.url} src={p.url} alt={`Page ${n}`} loading="lazy" draggable={false} onError={() => onImgError(p.media_id)} />}
                      </div>
                      <span className="st-cm-num st-ce-num">{n}</span>
                      <span className="st-ce-grip" aria-hidden="true" title="Drag to reorder"><Grip /></span>
                      <button type="button" className="st-ce-icon st-ce-mv st-ce-mv-l" data-tip="Move earlier" data-move="earlier" data-testid={`comic-move-earlier-${n}`} aria-label={`Move page ${n} earlier`} disabled={i === 0}
                        onClick={e => { e.stopPropagation(); move(i, i - 1, `earlier:${p.media_id}`); }}><Shift dir="left" /></button>
                      <button type="button" className="st-ce-icon st-ce-mv st-ce-mv-r" data-tip="Move later" data-move="later" data-testid={`comic-move-later-${n}`} aria-label={`Move page ${n} later`} disabled={i === count - 1}
                        onClick={e => { e.stopPropagation(); move(i, i + 1, `later:${p.media_id}`); }}><Shift dir="right" /></button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ol>
        </div>
        {showPreview ? preview : null}
      </div>
    </div>
  );
}
