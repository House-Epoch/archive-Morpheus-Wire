import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ChangeEvent, type KeyboardEvent as RKeyboardEvent } from 'react';
import './editor.css';
import {
  EditorError, editorErrorText, getJob, importWorkspace, listRenders, listWorkspaces, loadEditor, planEdit, saveTimeline, startRender, transcribeClip, uploadMedia,
  type Job, type MediaItem, type Overlay, type OverlayType, type Position, type Render, type Timeline,
} from './editor-api';
import {
  MAX_TRACKS, addClip, addTrack, clipEnd, compatibleTracks, fadeOpacity, findClip, fmtClock, fmtDur, mergeDialogue, newOverlay, removeItem, splitClip, timelineEnd, videoTracks, r3,
} from './editor-model';
import { EditorTimeline } from './EditorTimeline';

const TRAY: { type: OverlayType; label: string }[] = [
  { type: 'title', label: 'Title' }, { type: 'lower_third', label: 'Lower third' }, { type: 'caption', label: 'Caption' },
  { type: 'fade_black', label: 'Fade to black' }, { type: 'fade_white', label: 'Fade to white' },
];
const POSITIONS: { id: Position; label: string }[] = [{ id: 'center', label: 'Center' }, { id: 'top', label: 'Top' }, { id: 'bottom', label: 'Bottom' }, { id: 'lower_left', label: 'Lower left' }];
const SAVE_MS = 800;
const INTERRUPTED = 'The render was interrupted. Try again.';

type Status = { text: string; bad?: boolean };

/** The Studio's video editor: library, preview, effects tray and a multi-track timeline. */
export function EditorPanel({ token, project, onAsk }: { token: string; project: string; onAsk?: (text: string) => void }) {
  const [timeline, setTimeline] = useState<Timeline | null>(null);
  const [media, setMedia] = useState<MediaItem[]>([]);
  const [localMedia, setLocalMedia] = useState(true);
  const [workspaces, setWorkspaces] = useState<{ id: string; name: string; output: string }[]>([]);
  const [wsId, setWsId] = useState('');
  const [loadError, setLoadError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [status, setStatus] = useState<Status>({ text: '' });
  const [saving, setSaving] = useState<'' | 'saving' | 'saved'>('');
  const [selected, setSelected] = useState<string | null>(null);
  const [playhead, setPlayhead] = useState(0);
  const [zoom, setZoom] = useState(60);
  const [busy, setBusy] = useState('');
  const [mode, setMode] = useState<'timeline' | 'render'>('timeline');
  const [renders, setRenders] = useState<Render[]>([]);
  const [job, setJob] = useState<Job | null>(null);
  const [prompt, setPrompt] = useState('');
  const [plan, setPlan] = useState<{ summary: string; timeline: Timeline } | null>(null);
  const [undo, setUndo] = useState<Timeline | null>(null);
  const [playing, setPlaying] = useState(false);
  const [vtime, setVtime] = useState(0);
  const [vdur, setVdur] = useState(0);
  const [menu, setMenu] = useState<{ id: string; x: number; y: number; up: boolean } | null>(null);

  const dirty = useRef(false);
  const latest = useRef<Timeline | null>(null);
  const alive = useRef(true);
  const video = useRef<HTMLVideoElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const listWrap = useRef<HTMLDivElement>(null);
  const seekTo = useRef<number | null>(null);
  const wantPlay = useRef(false);
  latest.current = timeline;

  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const say = useCallback((text: string, bad = false) => setStatus({ text, bad }), []);

  // Load the timeline, library, renders and workspaces.
  useEffect(() => {
    let off = false;
    setTimeline(null); setLoadError(''); setSelected(null); dirty.current = false;
    loadEditor(token, project).then(s => {
      if (off) return;
      setTimeline(s.timeline); setMedia(s.media); setLocalMedia(s.local_media);
    }).catch(e => { if (!off) setLoadError(editorErrorText(e)); });
    listRenders(token, project).then(r => {
      if (off) return;
      setRenders(r.renders);
    }).catch(() => {});
    listWorkspaces(token, project).then(w => {
      if (off) return;
      setWorkspaces(w.workspaces);
      setWsId(w.workspaces[0]?.id ?? '');
    }).catch(() => {});
    return () => { off = true; };
  }, [token, project, attempt]);

  // Signed media links expire; refresh the library now and then.
  useEffect(() => {
    const t = setInterval(() => {
      loadEditor(token, project).then(s => { if (alive.current) setMedia(s.media); }).catch(() => {});
    }, 10 * 60 * 1000);
    return () => clearInterval(t);
  }, [token, project]);

  // Autosave, 800 ms after the last edit.
  useEffect(() => {
    if (!timeline || !dirty.current) return;
    setSaving('saving');
    const t = setTimeout(() => {
      const snapshot = timeline;
      saveTimeline(token, project, snapshot).then(() => {
        if (!alive.current) return;
        if (latest.current === snapshot) dirty.current = false;
        setSaving('saved');
        setStatus(s => s.bad && s.text.startsWith("The timeline isn't valid") ? { text: '' } : s);
      }).catch(e => { if (alive.current) { setSaving(''); say(editorErrorText(e), true); } });
    }, SAVE_MS);
    return () => clearTimeout(t);
  }, [timeline, token, project, say]);

  const edit = useCallback((fn: (t: Timeline) => Timeline) => {
    dirty.current = true;
    setTimeline(t => t ? fn(t) : t);
  }, []);

  const mediaMap = useMemo(() => new Map(media.map(m => [m.id, m])), [media]);

  // The source clip under the playhead, from the top-most video track.
  const under = useMemo(() => {
    if (!timeline) return null;
    const tracks = videoTracks(timeline).slice().reverse();
    for (const tr of tracks) {
      const c = tr.clips.find(x => playhead >= x.start && playhead < clipEnd(x));
      if (c) { const m = mediaMap.get(c.media_id); if (m) return { clip: c, item: m }; }
    }
    return null;
  }, [timeline, playhead, mediaMap]);

  const latestRender = renders[0] ?? null;
  const playUrl = mode === 'render' && latestRender ? latestRender.url : mode === 'timeline' && under && under.item.kind !== 'image' ? under.item.url : '';
  seekTo.current = mode === 'timeline' && under && under.item.kind !== 'image' ? under.clip.in + (playhead - under.clip.start) : null;

  useEffect(() => {
    const v = video.current;
    if (!v) return;
    if (playUrl) { if (v.getAttribute('src') !== playUrl) { v.setAttribute('src', playUrl); v.load(); } }
    else if (v.getAttribute('src')) { v.pause(); v.removeAttribute('src'); v.load(); }
  }, [playUrl]);

  const kick = () => {
    const v = video.current;
    if (v && wantPlay.current && v.readyState > 0 && v.getAttribute('src')) { wantPlay.current = false; v.play().catch(() => {}); }
  };
  useEffect(() => {
    const v = video.current;
    const t = seekTo.current;
    if (v && t !== null && v.readyState > 0 && Math.abs(v.currentTime - t) > 0.25) v.currentTime = t;
    kick();
  }, [playhead, under, mode]);

  const onMeta = () => {
    const v = video.current; const t = seekTo.current;
    if (v && t !== null) v.currentTime = t;
    if (v) setVdur(isFinite(v.duration) ? v.duration : 0);
    if (v && t === null && v.currentTime < 0.01) v.currentTime = 0.01;
    kick();
  };
  const sync = () => {
    const v = video.current;
    if (!v) return;
    if (mode === 'render') { setVtime(v.currentTime); return; }
    if (!under) return;
    const t = under.clip.start + v.currentTime - under.clip.in;
    if (t >= clipEnd(under.clip) - 0.03) { wantPlay.current = !v.paused; v.pause(); setPlayhead(r3(clipEnd(under.clip))); return; }
    const next = r3(Math.max(0, t));
    setPlayhead(p => Math.abs(p - next) < 0.02 ? p : next);
  };
  const syncRef = useRef(sync);
  syncRef.current = sync;
  useEffect(() => {
    if (!playing) return;
    let raf = 0;
    const loop = () => { syncRef.current(); raf = requestAnimationFrame(loop); };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [playing]);
  useEffect(() => { setVtime(0); setVdur(0); wantPlay.current = false; }, [mode, latestRender?.id]);

  useEffect(() => {
    if (!menu) return;
    const close = (e: Event) => { if ((e.target as HTMLElement).closest?.('.ed-menu, [aria-haspopup="menu"]')) return; setMenu(null); };
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') setMenu(null); };
    document.addEventListener('pointerdown', close, true);
    document.addEventListener('keydown', key);
    window.addEventListener('resize', close);
    document.addEventListener('wheel', close, true);
    return () => { document.removeEventListener('pointerdown', close, true); document.removeEventListener('keydown', key); window.removeEventListener('resize', close); document.removeEventListener('wheel', close, true); };
  }, [menu]);

  // Keep the library list a whole number of rows tall (no half rows) at any pane height.
  const listReady = !!timeline && media.length > 0;
  useLayoutEffect(() => {
    const w = listWrap.current;
    if (!w) return;
    const apply = () => {
      const rows = Math.max(1, Math.floor((w.clientHeight + 4) / 44));
      w.style.setProperty('--ed-list-h', rows * 44 - 4 + 'px');
    };
    apply();
    const ro = new ResizeObserver(apply);
    ro.observe(w);
    return () => ro.disconnect();
  }, [listReady]);

  const total = timeline ? timelineEnd(timeline) : 0;
  const canPlay = mode === 'render' ? !!latestRender : total > 0;
  const togglePlay = () => {
    const v = video.current;
    if (!v) return;
    if (playing) { wantPlay.current = false; v.pause(); return; }
    if (mode === 'render') { if (v.ended) v.currentTime = 0; v.play().catch(() => {}); return; }
    if (!timeline) return;
    wantPlay.current = true;
    if (!under) {
      let best = Infinity;
      for (const tr of videoTracks(timeline)) for (const c of tr.clips) { const k = mediaMap.get(c.media_id); if (k && k.kind !== 'image' && c.start >= playhead - 1e-6 && c.start < best) best = c.start; }
      if (!isFinite(best)) for (const tr of videoTracks(timeline)) for (const c of tr.clips) { const k = mediaMap.get(c.media_id); if (k && k.kind !== 'image' && c.start < best) best = c.start; }
      if (!isFinite(best)) { wantPlay.current = false; say('Add a video clip to the timeline to play it.'); return; }
      setPlayhead(r3(best));
      return;
    }
    kick();
  };
  const seekMax = Math.max(0.05, mode === 'render' ? vdur || latestRender?.duration || 0 : total);
  const onSeekBar = (val: number) => {
    if (mode === 'render') { const v = video.current; if (v) { v.currentTime = val; setVtime(val); } }
    else setPlayhead(r3(val));
  };

  const activeOverlays = useMemo(() => timeline && mode === 'timeline' ? timeline.overlays.filter(o => playhead >= o.start && playhead < o.end) : [], [timeline, playhead, mode]);

  // Library actions.
  const mergeItems = (items: MediaItem[]) => setMedia(m => [...m.filter(x => !items.some(i => i.id === x.id)), ...items]);
  const onFiles = async (e: ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []);
    e.target.value = '';
    for (const f of files) {
      setBusy('upload'); say('Adding ' + f.name + '...');
      try {
        const { item } = await uploadMedia(token, project, f);
        if (!alive.current) return;
        mergeItems([item]); say('Added ' + item.name + '.');
      } catch (err) { if (alive.current) say(editorErrorText(err), true); }
    }
    if (alive.current) setBusy('');
  };
  const doImport = async () => {
    if (!wsId || busy) return;
    setBusy('import'); say('Importing clips...');
    try {
      const { items } = await importWorkspace(token, project, wsId);
      if (!alive.current) return;
      mergeItems(items); say(items.length ? 'Imported ' + items.length + (items.length === 1 ? ' clip.' : ' clips.') : 'Nothing to import from that workspace yet.');
    } catch (err) { if (alive.current) say(editorErrorText(err), true); }
    finally { if (alive.current) setBusy(''); }
  };
  const addToTrack = (item: MediaItem, trackId: string) => {
    if (!timeline) return;
    const r = addClip(timeline, trackId, item);
    dirty.current = true; setTimeline(r.timeline); setSelected(r.clipId);
    say('Added ' + item.name + ' to ' + (timeline.tracks.find(t => t.id === trackId)?.name ?? 'the timeline') + '.');
  };

  // Tray and tracks.
  const addOverlay = (type: OverlayType) => {
    const o = newOverlay(type, playhead);
    edit(t => ({ ...t, overlays: [...t.overlays, o] }));
    setSelected(o.id);
  };
  const addTrackOf = (kind: 'video' | 'audio') => {
    if (!timeline) return;
    const next = addTrack(timeline, kind);
    if (!next) { say('You can have up to ' + MAX_TRACKS + ' ' + kind + ' tracks.', true); return; }
    dirty.current = true; setTimeline(next);
  };

  const selClip = timeline && selected ? findClip(timeline, selected) : null;
  const selOverlay = timeline && selected ? timeline.overlays.find(o => o.id === selected) ?? null : null;
  const selDialogue = timeline && selected ? timeline.tracks.flatMap(t => t.kind === 'dialogue' ? t.clips : []).find(c => c.id === selected) ?? null : null;
  const selItem = selClip ? mediaMap.get(selClip.clip.media_id) : undefined;
  const canTranscribe = !!selClip && !!selItem && selItem.kind !== 'image' && selItem.has_audio && !busy;

  const deleteSelected = () => { if (!selected) return; edit(t => removeItem(t, selected)); setSelected(null); };
  const split = () => {
    if (!timeline || !selClip) return;
    const r = splitClip(timeline, selClip.clip.id, playhead);
    if (!r.ok) { say('Move the playhead over the selected clip to split it.', true); return; }
    dirty.current = true; setTimeline(r.timeline);
  };
  const onKey = (e: RKeyboardEvent<HTMLDivElement>) => {
    const tag = (e.target as HTMLElement).tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    if (e.key === 'Delete' || e.key === 'Backspace') { if (selected) { e.preventDefault(); deleteSelected(); } }
    else if ((e.key === 's' || e.key === 'S') && !e.ctrlKey && !e.metaKey && selClip) { e.preventDefault(); split(); }
  };

  const transcribe = async () => {
    if (!timeline || !selClip || !canTranscribe) return;
    const id = selClip.clip.id;
    setBusy('transcribe'); say('Transcribing...');
    try {
      const r = await transcribeClip(token, project, id, timeline);
      if (!alive.current) return;
      edit(t => mergeDialogue(t, id, r.dialogue));
      say(r.dialogue.length ? 'Dialogue added to the timeline.' : 'No speech was found in that clip.');
    } catch (err) { if (alive.current) say(editorErrorText(err), true); }
    finally { if (alive.current) setBusy(''); }
  };

  // Edit with AI.
  const suggest = async () => {
    if (!timeline || !prompt.trim() || busy) return;
    setBusy('plan'); setPlan(null); say('Thinking about your edit...');
    try {
      const r = await planEdit(token, project, prompt.trim(), timeline);
      if (!alive.current) return;
      setPlan({ summary: r.summary, timeline: r.timeline }); say('A suggested edit is ready to review.');
    } catch (err) { if (alive.current) say(editorErrorText(err), true); }
    finally { if (alive.current) setBusy(''); }
  };
  const applyPlan = () => {
    if (!plan || !timeline) return;
    setUndo(timeline); dirty.current = true; setTimeline(plan.timeline); setPlan(null); setSelected(null); say('Edit applied. You can undo it.');
  };
  const undoPlan = () => {
    if (!undo) return;
    dirty.current = true; setTimeline(undo); setUndo(null); setSelected(null); say('Edit undone.');
  };

  // Rendering.
  const jobId = job && (job.status === 'queued' || job.status === 'running') ? job.id : '';
  useEffect(() => {
    if (!jobId) return;
    let off = false;
    let misses = 0;
    const stop = () => { off = true; clearInterval(t); setJob(null); say(INTERRUPTED, true); };
    const t = setInterval(() => {
      getJob(token, jobId).then(({ job: j }) => {
        if (off || !alive.current) return;
        misses = 0;
        if (j.status === 'failed') { stop(); return; }
        setJob(j);
        if (j.status === 'done' && j.render) {
          const r = j.render;
          setRenders(list => [r, ...list.filter(x => x.id !== r.id)]);
          setMode('render'); say('');
        }
      }).catch(e => {
        if (off || !alive.current) return;
        misses += 1;
        if ((e instanceof EditorError && e.status === 404) || misses >= 3) stop();
      });
    }, 1000);
    return () => { off = true; clearInterval(t); };
  }, [jobId, token, say]);

  const render = async (quality: 'preview' | 'final') => {
    if (!timeline || jobId || busy === 'render') return;
    setBusy('render'); say('Starting the render...');
    try {
      const r = await startRender(token, project, timeline, quality);
      if (alive.current) { setJob(r.job); say(''); }
    } catch (err) { if (alive.current) say(editorErrorText(err), true); }
    finally { if (alive.current) setBusy(''); }
  };
  const rendering = !!jobId;
  const pct = job ? Math.round(job.progress * 100) : 0;
  const progressText = !job ? '' : job.status === 'queued' ? 'Waiting in line' + (job.position ? ' (' + job.position + ')' : '')
    : job.status === 'running' ? 'Rendering ' + pct + '%' : job.status === 'done' ? 'Done' : 'Stopped';

  if (loadError) return (
    <div className="ed-root" data-testid="editor-root"><div className="ed-empty ed-fail" role="alert"><strong>The editor couldn't open</strong><p>{loadError}</p>
      <button type="button" className="ed-btn is-primary" data-testid="editor-retry" onClick={() => setAttempt(n => n + 1)}>Retry</button></div></div>
  );
  if (!timeline) return (
    <div className="ed-root is-loading" data-testid="editor-root" aria-busy="true">
      <p className="ed-wait" role="status"><span className="ed-spin" aria-hidden="true" />Loading the editor…</p>
      <div className="ed-top" aria-hidden="true">
        <div className="ed-player-col"><div className="ed-stage-wrap"><div className="ed-stage ed-skel" /></div><div className="ed-controls"><span className="ed-skel ed-skel-bar" /></div></div>
        <div className="ed-side"><div className="ed-card ed-skel-card"><span className="ed-skel ed-skel-line" /><span className="ed-skel ed-skel-row" /><span className="ed-skel ed-skel-row" /></div><div className="ed-card ed-skel-card"><span className="ed-skel ed-skel-line" /><span className="ed-skel ed-skel-row" /></div></div>
      </div>
      <div className="ed-skel ed-skel-tl" aria-hidden="true" />
    </div>
  );

  const hasClips = media.length > 0;
  const menuItem = menu ? mediaMap.get(menu.id) : undefined;
  const uploadDisabled = !localMedia || busy === 'upload';

  const uploadButton = (
    <>
      <input ref={fileInput} type="file" multiple accept="video/*,audio/*,image/*" hidden data-testid="editor-upload-input" onChange={onFiles} />
      <button type="button" className="ed-btn is-primary" disabled={uploadDisabled} onClick={() => fileInput.current?.click()}>{busy === 'upload' ? 'Adding...' : 'Upload'}</button>
    </>
  );
  const importRow = workspaces.length ? (
    <div className="ed-import">
      <label><span className="ed-sr">From workspace</span>
        <select value={wsId} onChange={e => setWsId(e.target.value)} aria-label="From workspace">
          {workspaces.map(w => <option key={w.id} value={w.id}>{w.name}</option>)}
        </select></label>
      <button type="button" className="ed-btn" disabled={!wsId || !!busy} onClick={doImport}>{busy === 'import' ? 'Importing...' : 'Import'}</button>
    </div>
  ) : null;

  return (
    <div className="ed-root" data-testid="editor-root" tabIndex={-1} onKeyDown={onKey}>
      <div className="ed-top">
        <section className="ed-player-col" aria-label="Preview">
          <div className="ed-stage-wrap">
            <div className="ed-stage">
              <video ref={video} className="ed-video" data-testid="editor-player" playsInline preload="metadata" onLoadedMetadata={onMeta} onDurationChange={onMeta} onTimeUpdate={sync}
                onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)} aria-label="Preview player" />
              {mode === 'timeline' && under?.item.kind === 'image' ? <img className="ed-still" src={under.item.url} alt={under.item.name} /> : null}
              {!playUrl && mode === 'timeline' && !(under?.item.kind === 'image') ? <p className="ed-stage-note">Nothing under the playhead.</p> : null}
              {mode === 'render' && !latestRender ? (
                <div className="ed-stage-empty">
                  <strong>No final video yet</strong>
                  <button type="button" className="ed-btn is-primary" disabled={rendering || busy === 'render'} onClick={() => render('preview')}>{rendering ? 'Rendering...' : 'Make a quick preview'}</button>
                </div>
              ) : null}
              {activeOverlays.map(o => o.type === 'fade_black' || o.type === 'fade_white'
                ? <div key={o.id} className="ed-fade" style={{ background: o.type === 'fade_black' ? '#000' : '#fff', opacity: fadeOpacity(o, playhead) }} />
                : <div key={o.id} className={'ed-ov is-' + o.position} style={{ color: o.color, background: o.background ?? 'transparent', fontSize: (o.size / 720 * timeline.height / timeline.width * 100) + 'cqw' }}>{o.text}</div>)}
            </div>
          </div>
          <div className="ed-controls">
            <button type="button" className="ed-play" onClick={togglePlay} disabled={!canPlay} aria-label={playing ? 'Pause' : 'Play'} title={playing ? 'Pause' : 'Play'}>
              {playing ? <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><rect x="3" y="2" width="3.5" height="12" rx="1" fill="currentColor" /><rect x="9.5" y="2" width="3.5" height="12" rx="1" fill="currentColor" /></svg>
                : <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M4 2.5v11l9-5.5z" fill="currentColor" /></svg>}
            </button>
            <span className="ed-time" data-testid="editor-time" title={mode === 'render' ? 'Time in the final video' : 'Playhead'}>{mode === 'render' ? fmtClock(vtime) + ' / ' + fmtClock(vdur || latestRender?.duration || 0) : fmtClock(playhead) + ' / ' + fmtClock(total)}</span>
            <input type="range" className="ed-seek" aria-label="Seek" min={0} step={0.05} disabled={!canPlay} max={seekMax}
              value={Math.min(mode === 'render' ? vtime : playhead, seekMax)} onChange={e => onSeekBar(parseFloat(e.target.value))} />
            <div className="ed-seg" role="group" aria-label="Preview source">
              <button type="button" aria-pressed={mode === 'timeline'} onClick={() => setMode('timeline')}>Edit preview</button>
              <button type="button" aria-pressed={mode === 'render'} onClick={() => setMode('render')}>Final video</button>
            </div>
          </div>
        </section>

        <aside className="ed-side">
          <section className="ed-card ed-library" aria-label="Library">
            <div className="ed-card-head"><h3>Library</h3><div className="ed-actions">{uploadButton}</div></div>
            {!localMedia ? <p className="ed-note">Uploads are only available in the dev Studio.</p> : null}
            {importRow}
            {hasClips ? (
              <div className="ed-list-wrap" ref={listWrap}><ul className="ed-list">
                {media.map(m => (
                  <li key={m.id} className="ed-item" data-testid="editor-library-item" data-id={m.id}>
                    <div className="ed-item-main"><span className="ed-item-name" title={m.name}>{m.name}</span><span className="ed-item-meta" title={m.name}>{m.kind.charAt(0).toUpperCase() + m.kind.slice(1)}{fmtDur(m.duration) ? ' · ' + fmtDur(m.duration) : ''}</span></div>
                    <div className="ed-item-add">
                      <button type="button" className="ed-btn is-mini" aria-haspopup="menu" aria-expanded={menu?.id === m.id} aria-label={'Add ' + m.name + ' to a track'} title="Add to a track"
                        onClick={e => {
                          if (menu?.id === m.id) { setMenu(null); return; }
                          const r = e.currentTarget.getBoundingClientRect();
                          const n = compatibleTracks(timeline, m).length;
                          const up = r.bottom + n * 32 + 16 > window.innerHeight;
                          setMenu({ id: m.id, x: Math.max(8, Math.min(r.right, window.innerWidth - 8)), y: up ? r.top - 4 : r.bottom + 4, up });
                        }}>Add <span aria-hidden="true">▾</span></button>
                    </div>
                  </li>
                ))}
              </ul></div>
            ) : <div className="ed-empty"><strong>Add clips to start editing</strong><p>Upload video, audio or images{workspaces.length ? ', or import from a workspace' : ''}.</p></div>}
          </section>

          <section className="ed-card ed-ai" aria-label="Edit with AI">
            <div className="ed-card-head"><h3>Edit with AI</h3>{undo ? <button type="button" className="ed-btn is-mini" data-testid="editor-ai-undo" onClick={undoPlan}>Undo</button> : null}</div>
            <label className="ed-sr" htmlFor="ed-ai-input">Describe the edit</label>
            <div className="ed-ai-row">
              <textarea id="ed-ai-input" data-testid="editor-ai-input" rows={2} value={prompt} placeholder="For example: trim the first clip to five seconds." onChange={e => setPrompt(e.target.value)} />
              <button type="button" className="ed-btn" data-testid="editor-ai-submit" disabled={!prompt.trim() || !!busy} aria-describedby="ed-ai-help" onClick={suggest}>{busy === 'plan' ? 'Working...' : 'Suggest edit'}</button>
            </div>
            <p id="ed-ai-help" className={'ed-hint ed-ai-help' + (prompt.trim() ? ' is-off' : '')}>Describe an edit to enable</p>
            {plan ? (
              <div className="ed-plan">
                <p data-testid="editor-ai-summary">{plan.summary}</p>
                <div className="ed-actions">
                  <button type="button" className="ed-btn is-primary" data-testid="editor-ai-apply" onClick={applyPlan}>Apply</button>
                  <button type="button" className="ed-btn" data-testid="editor-ai-discard" onClick={() => setPlan(null)}>Discard</button>
                </div>
              </div>
            ) : null}
          </section>
        </aside>
      </div>

      {selOverlay ? <Inspector o={selOverlay} onChange={patch => edit(t => ({ ...t, overlays: t.overlays.map(o => o.id === selOverlay.id ? { ...o, ...patch } : o) }))} onDelete={deleteSelected} /> : null}

      <section className="ed-timeline" aria-label="Timeline editor">
        <div className="ed-tl-tools">
          <div className="ed-chips" role="group" aria-label="Add graphics">
            <span className="ed-tl-label">Add graphics:</span>
            {TRAY.map(t => <button key={t.type} type="button" className="ed-btn is-chip" data-testid={'editor-tray-' + t.type} onClick={() => addOverlay(t.type)}><span aria-hidden="true">+</span> {t.label}</button>)}
          </div>
          <div className="ed-tl-right">
            <label className="ed-check"><input type="checkbox" checked={timeline.captions} onChange={e => edit(t => ({ ...t, captions: e.target.checked }))} /><span>Show dialogue as captions</span></label>
            <span className="ed-zoom" role="group" aria-label="Zoom">
              <span className="ed-tl-label" aria-hidden="true">Zoom</span>
              <button type="button" className="ed-btn is-mini is-square" aria-label="Zoom out" title="Zoom out" onClick={() => setZoom(z => Math.max(10, Math.round(z / 1.5)))}>&minus;</button>
              <button type="button" className="ed-btn is-mini is-square" aria-label="Zoom in" title="Zoom in" onClick={() => setZoom(z => Math.min(300, Math.round(z * 1.5)))}>+</button>
            </span>
          </div>
        </div>
        <div className="ed-tl-bar">
          <div className="ed-actions">
            <button type="button" className="ed-btn is-mini" data-testid="editor-add-video-track" onClick={() => addTrackOf('video')}>Add video track</button>
            <button type="button" className="ed-btn is-mini" data-testid="editor-add-audio-track" onClick={() => addTrackOf('audio')}>Add audio track</button>
          </div>
          <p className="ed-hint ed-tl-hint">{!selected ? 'Select a clip to split, delete or transcribe.' : selClip && !canTranscribe && !busy ? 'This clip has no sound to transcribe.' : ''}</p>
          <div className="ed-actions ed-quiet-group" role="group" aria-label="Clip tools">
            <button type="button" className="ed-btn is-mini is-quiet" disabled={!selClip} onClick={split} title={selClip ? 'Split at the playhead (S)' : 'Select a clip to split it'}>Split</button>
            <button type="button" className="ed-btn is-mini is-quiet" disabled={!selected || !(selClip || selOverlay || selDialogue)} data-testid="editor-delete" onClick={deleteSelected} title={selected ? 'Delete (Delete key)' : 'Select a clip to delete it'}>Delete</button>
            <button type="button" className="ed-btn is-mini is-quiet" data-testid="editor-transcribe" disabled={!canTranscribe} onClick={transcribe} title={canTranscribe ? "Turn the selected clip's speech into dialogue" : 'Select a clip with sound to transcribe it'}>{busy === 'transcribe' ? 'Transcribing...' : 'Transcribe'}</button>
          </div>
        </div>
        <EditorTimeline timeline={timeline} media={mediaMap} zoom={zoom} playhead={playhead} selected={selected} onSelect={setSelected} onSeek={setPlayhead} onEdit={edit} />
      </section>

      <section className="ed-render" aria-label="Render">
        <div className="ed-actions">
          <button type="button" className="ed-btn" data-testid="editor-render-preview" disabled={rendering || busy === 'render'} onClick={() => render('preview')}>Quick preview</button>
          <button type="button" className="ed-btn is-primary" data-testid="editor-render-final" disabled={rendering || busy === 'render'} onClick={() => render('final')}>Render video</button>
          {onAsk ? <button type="button" className="ed-btn is-ghost" onClick={() => onAsk('What can you make for the video so far?')}>Ask Morpheus</button> : null}
        </div>
        {job && job.status !== 'failed' ? (
          <div className="ed-progress" data-testid="editor-render-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.status === 'done' ? 100 : pct} aria-label="Render progress">
            <div className="ed-bar"><span style={{ width: (job.status === 'done' ? 100 : pct) + '%' }} /></div>
            <span className="ed-progress-text">{progressText}</span>
          </div>
        ) : null}
        {job?.status === 'done' && job.render ? (
          <div className="ed-done" data-testid="editor-render-done">
            <span>Your video is ready.</span>
            <a className="ed-btn is-primary" data-testid="editor-download" href={job.render.download_url} download>Download</a>
          </div>
        ) : null}
        <p className={'ed-status' + (status.bad ? ' is-bad' : '')} data-testid="editor-status" aria-live="polite">{status.text}</p>
        <span className="ed-save" aria-hidden="true">{saving === 'saving' ? 'Saving...' : saving === 'saved' ? 'Saved' : ''}</span>
      </section>

      {menu && menuItem ? (
        <div className="ed-menu" role="menu" aria-label={'Add ' + menuItem.name + ' to'} style={{ left: menu.x, top: menu.y, transform: 'translate(-100%, ' + (menu.up ? '-100%' : '0') + ')' }}>
          {compatibleTracks(timeline, menuItem).map(tr => (
            <button key={tr.id} type="button" role="menuitem" className="ed-menu-item" data-testid={'editor-add-to-' + tr.id} onClick={() => { addToTrack(menuItem, tr.id); setMenu(null); }}>Add to {tr.name}</button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function Inspector({ o, onChange, onDelete }: { o: Overlay; onChange: (p: Partial<Overlay>) => void; onDelete: () => void }) {
  const isFade = o.type === 'fade_black' || o.type === 'fade_white';
  const num = (v: string, fallback: number) => { const n = parseFloat(v); return isFinite(n) ? n : fallback; };
  return (
    <section className="ed-inspector" aria-label="Selected overlay" data-testid="editor-inspector">
      {isFade ? <strong className="ed-insp-title">{o.type === 'fade_black' ? 'Fade to black' : 'Fade to white'}</strong> : (
        <label><span>Text</span><input type="text" maxLength={500} value={o.text} data-testid="editor-overlay-text" onChange={e => onChange({ text: e.target.value })} /></label>
      )}
      <label><span>Start (s)</span><input type="number" min={0} step={0.1} value={o.start} onChange={e => { const s = Math.max(0, num(e.target.value, o.start)); onChange({ start: r3(s), end: r3(Math.max(o.end, s + 0.1)) }); }} /></label>
      <label><span>Length (s)</span><input type="number" min={0.1} step={0.1} value={r3(o.end - o.start)} onChange={e => onChange({ end: r3(o.start + Math.max(0.1, num(e.target.value, o.end - o.start))) })} /></label>
      {isFade ? null : (
        <label><span>Position</span>
          <select value={o.position} onChange={e => onChange({ position: e.target.value as Position })}>{POSITIONS.map(p => <option key={p.id} value={p.id}>{p.label}</option>)}</select></label>
      )}
      <button type="button" className="ed-btn" onClick={onDelete}>Delete overlay</button>
    </section>
  );
}
