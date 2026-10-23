import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ChangeEvent, type KeyboardEvent as RKeyboardEvent } from 'react';
import { createPortal } from 'react-dom';
import './editor.css';
import {
  EditorError, editorErrorText, getJob, importWorkspace, listRenders, listWorkspaces, loadEditor, planEdit, saveTimeline, startRender, transcribeClip, uploadMedia,
  type Job, type MediaItem, type Overlay, type OverlayType, type Position, type Render, type Timeline,
} from './editor-api';
import {
  MAX_TRACKS, addClip, addTrack, clipEnd, compatibleTracks, displayName, fadeOpacity, findClip, fmtClock, fmtDur, mergeDialogue, newOverlay, removeItem, splitClip, timelineEnd, videoTracks, r3,
} from './editor-model';
import { EditorTimeline } from './EditorTimeline';
import { openVideoStatus, useVideoStatus } from './Balances';

const TRAY_TEXT: { type: OverlayType; label: string }[] = [
  { type: 'title', label: 'Title' }, { type: 'lower_third', label: 'Name caption' }, { type: 'caption', label: 'Caption' },
];
const TRAY_FADES: { type: OverlayType; label: string }[] = [
  { type: 'fade_black', label: 'Fade to black' }, { type: 'fade_white', label: 'Fade to white' },
];
const POSITIONS: { id: Position; label: string }[] = [{ id: 'center', label: 'Center' }, { id: 'top', label: 'Top' }, { id: 'bottom', label: 'Bottom' }, { id: 'lower_left', label: 'Lower left' }];
const CLIP_HINT = 'Select a clip to split, delete or transcribe.';
const SAVE_MS = 800;
const POLL_MS = 1000;
const RECONNECT_MS = 60000;
type Quality = 'preview' | 'final';
type Active = { id: string; quality: Quality };
type RenderFail = 'failed' | 'interrupted';
const FAIL_TEXT: Record<RenderFail, { title: string; body: string }> = {
  failed: { title: "The video didn't finish rendering", body: 'Something went wrong while rendering. Your edit is saved, so you can try again.' },
  interrupted: { title: 'The render stopped', body: 'The Studio restarted while your video was rendering. Your edit is saved, so you can start it again.' },
};
const jobKey = (project: string) => 'ed-job:' + project;
const readJob = (project: string): Active | null => {
  try {
    const v = JSON.parse(sessionStorage.getItem(jobKey(project)) || 'null') as Active | null;
    return v && typeof v.id === 'string' && (v.quality === 'preview' || v.quality === 'final') ? v : null;
  } catch { return null; }
};
const writeJob = (project: string, a: Active | null) => {
  try { if (a) sessionStorage.setItem(jobKey(project), JSON.stringify(a)); else sessionStorage.removeItem(jobKey(project)); } catch { /* storage unavailable */ }
};

type Status = { text: string; bad?: boolean };

/** The Studio's video editor: library, preview, effects tray and a multi-track timeline. */
export function EditorPanel({ token, project, onAsk, onContent }: { token: string; project: string; onAsk?: (text: string) => void; onContent?: () => void }) {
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
  const [active, setActive] = useState<Active | null>(null);
  const [rq, setRq] = useState<Quality>('final');
  const [fail, setFail] = useState<RenderFail | null>(null);
  const [reconnecting, setReconnecting] = useState(false);
  const [prompt, setPrompt] = useState('');
  const [plan, setPlan] = useState<{ summary: string; timeline: Timeline } | null>(null);
  const [undo, setUndo] = useState<Timeline | null>(null);
  const [playing, setPlaying] = useState(false);
  const [vtime, setVtime] = useState(0);
  const [vdur, setVdur] = useState(0);
  const [mid, setMid] = useState(false);
  const [stacked, setStacked] = useState(false);
  const [side, setSide] = useState<'library' | 'ai'>('library');
  const [sheet, setSheet] = useState(false);
  // The same Higgsfield status the header's Video pill shows (one source for the whole page).
  const video_status = useVideoStatus();
  const [below, setBelow] = useState(0);
  const chipsRef = useRef<HTMLDivElement>(null);
  const [chipsMore, setChipsMore] = useState(false);
  const fitted = useRef('');
  const rootEl = useRef<HTMLDivElement>(null);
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

  useEffect(() => {
    if (!sheet) return;
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') setSheet(false); };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [sheet]);
  useEffect(() => { if (!stacked) setSheet(false); }, [stacked]);

  // Load the timeline, library, renders and workspaces.
  useEffect(() => {
    let off = false;
    setTimeline(null); setLoadError(''); setSelected(null); dirty.current = false;
    loadEditor(token, project).then(s => {
      if (off) return;
      setTimeline(s.timeline); setMedia(s.media); setLocalMedia(s.local_media);
      if (s.media.length || s.timeline.tracks.some(t => t.clips.length) || s.timeline.overlays.length) onContent?.();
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
  }, [listReady, side, stacked]);
  // Rows of the library hidden below the list's edge, so the panel can say so ("2 more below").
  useEffect(() => {
    const list = listWrap.current?.querySelector<HTMLElement>('.ed-list');
    if (!list) { setBelow(0); return; }
    const count = () => {
      const edge = list.getBoundingClientRect().bottom + 2;
      setBelow(Array.from(list.children).filter(li => li.getBoundingClientRect().bottom > edge).length);
    };
    count();
    list.addEventListener('scroll', count, { passive: true });
    const ro = new ResizeObserver(count);
    ro.observe(list);
    return () => { list.removeEventListener('scroll', count); ro.disconnect(); };
  }, [listReady, side, stacked, media.length]);

  // A pane 560-800px wide (the Studio at 1024px, next to the chat) gets a compact layout; this matches the container queries in editor.css.
  const ready = !!timeline && !loadError;
  useLayoutEffect(() => {
    const el = rootEl.current;
    if (!el) return;
    const ro = new ResizeObserver(entries => { const w = entries[0]?.contentRect.width ?? 0; setMid(w >= 560 && w <= 800); setStacked(w > 0 && w < 560); });
    ro.observe(el);
    return () => ro.disconnect();
  }, [ready]);

  // The pinned render bar's height, so the timeline's "more tracks below" cue and scroll-into-view stop just above it.
  useLayoutEffect(() => {
    const root = rootEl.current;
    const foot = root?.querySelector<HTMLElement>('.ed-render');
    if (!root || !foot) return;
    const apply = () => root.style.setProperty('--ed-foot-h', (mid || stacked ? foot.offsetHeight : 0) + 'px');
    apply();
    const ro = new ResizeObserver(apply);
    ro.observe(foot);
    return () => ro.disconnect();
  }, [ready, mid, stacked]);
  // The add-text/transition tray scrolls sideways when it doesn't fit: a "More" chip says so until the end is reached.
  useEffect(() => {
    const el = chipsRef.current;
    if (!el) return;
    const check = () => setChipsMore(el.scrollLeft + el.clientWidth < el.scrollWidth - 4);
    check();
    el.addEventListener('scroll', check, { passive: true });
    const ro = new ResizeObserver(check);
    ro.observe(el);
    return () => { el.removeEventListener('scroll', check); ro.disconnect(); };
  }, [ready, mid, stacked]);

  const total = timeline ? timelineEnd(timeline) : 0;
  const noClips = !timeline || !timeline.tracks.some(t => t.kind !== 'dialogue' && t.clips.length > 0);
  const tlEmpty = !timeline || (!timeline.tracks.some(t => t.clips.length > 0) && timeline.overlays.length === 0);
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

  // The hint sits on its own line at every size, so the dimmed clip tools always say why they are dimmed.
  const hintText = selected ? (selClip && !canTranscribe && !busy ? 'This clip has no sound to transcribe.' : '') : CLIP_HINT;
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

  // Rendering. The active job is kept in sessionStorage so a reload resumes polling it.
  useEffect(() => {
    const a = readJob(project);
    setJob(null); setFail(null); setReconnecting(false); setActive(a);
    if (a) setRq(a.quality);
  }, [project]);
  const activeId = active?.id ?? '';
  useEffect(() => {
    if (!activeId) return;
    let off = false;
    let inflight = false;
    let downSince = 0;
    const end = (f: RenderFail | null) => { off = true; clearInterval(t); writeJob(project, null); setActive(null); setReconnecting(false); if (f) { setJob(null); setFail(f); } };
    const tick = () => {
      if (inflight || off) return;
      inflight = true;
      getJob(token, activeId).then(({ job: j }) => {
        inflight = false;
        if (off || !alive.current) return;
        downSince = 0; setReconnecting(false);
        if (j.status === 'failed') { end('failed'); return; }
        setJob(j);
        if (j.status === 'done') {
          if (!j.render) { end('failed'); return; }
          const rd = j.render;
          setRenders(list => [rd, ...list.filter(x => x.id !== rd.id)]);
          setMode('render'); say('');
          end(null);
        }
      }).catch(e => {
        inflight = false;
        if (off || !alive.current) return;
        if (e instanceof EditorError && e.status === 404) { end('interrupted'); return; }
        if (!downSince) downSince = Date.now();
        setReconnecting(true);
        if (Date.now() - downSince >= RECONNECT_MS) end('interrupted');
      });
    };
    const t = setInterval(tick, POLL_MS);
    tick();
    return () => { off = true; clearInterval(t); };
  }, [activeId, token, project, say]);

  const render = async (quality: Quality) => {
    if (!timeline || active || busy === 'render') return;
    setBusy('render'); setRq(quality); setFail(null); setJob(null); say('Starting the render...');
    try {
      const r = await startRender(token, project, timeline, quality);
      if (alive.current) { const a = { id: r.job.id, quality }; writeJob(project, a); setJob(r.job); setActive(a); say(''); }
    } catch (err) { if (alive.current) say(editorErrorText(err), true); }
    finally { if (alive.current) setBusy(''); }
  };
  const dismissFail = () => { setFail(null); setJob(null); writeJob(project, null); };
  const playFinal = () => { wantPlay.current = true; if (mode === 'render') kick(); else setMode('render'); };
  const rendering = !!active || busy === 'render';
  const pct = job ? Math.round(job.progress * 100) : 0;
  const noun = rq === 'preview' ? 'quick preview' : 'video';
  const waiting = !job || job.status === 'queued';
  const progressText = reconnecting ? 'Reconnecting…'
    : waiting ? 'Waiting to start' + (job?.position ? ' · ' + job.position + ' ahead' : '')
    : 'Rendering your ' + noun + ' · ' + pct + '%';
  const barPct = waiting ? 0 : pct;
  const busyLabel = (q: Quality, idle: string) => rendering && rq === q ? <><span className="ed-spin" aria-hidden="true" />Rendering…</> : idle;

  if (loadError) return (
    <div className="ed-root" data-testid="editor-root"><div className="ed-empty ed-fail" role="alert"><strong>The editor couldn't open</strong><p>{loadError}</p>
      <button type="button" className="splash-button" data-testid="editor-retry" onClick={() => setAttempt(n => n + 1)}>Retry</button></div></div>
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
      <button type="button" className="cc-btn-quiet ed-mini" disabled={uploadDisabled} onClick={() => fileInput.current?.click()}>{busy === 'upload' ? 'Adding...' : 'Upload'}</button>
    </>
  );
  const importRow = workspaces.length ? (
    <div className="ed-import">
      <label><span className="ed-sr">From workspace</span>
        <select value={wsId} onChange={e => setWsId(e.target.value)} aria-label="From workspace">
          {workspaces.map(w => <option key={w.id} value={w.id}>{w.name}</option>)}
        </select></label>
      <button type="button" className="cc-btn-quiet ed-mini" disabled={!wsId || !!busy} onClick={doImport}>{busy === 'import' ? 'Importing...' : 'Import'}</button>
    </div>
  ) : null;

  const libraryBody = (
    <>
      <div className="ed-card-head"><span className="ed-count">{hasClips ? media.length + (media.length === 1 ? ' item' : ' items') : 'No items yet'}</span><div className="ed-actions">{uploadButton}</div></div>
      {!localMedia ? <p className="ed-note">Uploads are only available in the dev Studio.</p> : null}
      {importRow}
      {hasClips ? (
        <><div className="ed-list-wrap" ref={listWrap}><ul className="ed-list">
          {media.map(m => (
            <li key={m.id} className="ed-item" data-testid="editor-library-item" data-id={m.id} data-name={m.name}>
              <div className="ed-item-main"><span className="ed-item-name" title={m.name}>{displayName(m.name)}</span><span className="ed-item-meta" title={m.name}>{m.kind.charAt(0).toUpperCase() + m.kind.slice(1)}{fmtDur(m.duration) ? ' · ' + fmtDur(m.duration) : ''}</span></div>
              <div className="ed-item-add">
                <button type="button" className="cc-btn-quiet ed-mini" aria-haspopup="menu" aria-expanded={menu?.id === m.id} aria-label={'Add ' + displayName(m.name) + ' to a track'} title="Add to a track"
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
        </ul></div>{below > 0 ? (
          <button type="button" className="ed-more" data-testid="editor-library-more" onClick={() => { const l = listWrap.current?.querySelector('.ed-list'); l?.scrollBy({ top: 88, behavior: 'smooth' }); }}>
            {below} more below <span aria-hidden="true">▾</span></button>) : null}</>
      ) : <div className="ed-empty"><strong>Add clips to start editing</strong><p>Upload video, audio or images{workspaces.length ? ', or import from a workspace' : ''}.</p></div>}
    </>
  );

  const aiCard = (
          <section className="ed-card ed-ai" aria-label="Edit with AI">
            <div className="ed-card-head"><h3>Edit with AI</h3>{undo ? <button type="button" className="cc-btn-quiet ed-mini" data-testid="editor-ai-undo" onClick={undoPlan}>Undo</button> : null}</div>
            <label className="ed-sr" htmlFor="ed-ai-input">Describe the edit</label>
            <div className="ed-ai-row">
              <textarea id="ed-ai-input" data-testid="editor-ai-input" rows={2} value={prompt} placeholder="For example: trim the first clip to five seconds." onChange={e => setPrompt(e.target.value)} />
              <button type="button" className="cc-btn-quiet" data-testid="editor-ai-submit" disabled={!prompt.trim() || !!busy} title={prompt.trim() ? undefined : 'Type an edit first'} onClick={suggest}>{busy === 'plan' ? 'Working...' : 'Suggest edit'}</button>
            </div>
            {plan ? (
              <div className="ed-plan">
                <p data-testid="editor-ai-summary">{plan.summary}</p>
                <div className="ed-actions">
                  <button type="button" className="splash-button" data-testid="editor-ai-apply" onClick={applyPlan}>Apply</button>
                  <button type="button" className="cc-btn-quiet" data-testid="editor-ai-discard" onClick={() => setPlan(null)}>Discard</button>
                </div>
              </div>
            ) : null}
          </section>
  );
  const clipTools = !tlEmpty ? (
    <div className="ed-actions ed-quiet-group" role="group" aria-label="Clip tools">
      <button type="button" className="cc-btn-quiet ed-mini ed-muted" disabled={!selClip} onClick={split} title={selClip ? 'Split at the playhead (S)' : CLIP_HINT}>Split</button>
      <button type="button" className="cc-btn-quiet ed-mini ed-muted" disabled={!selected || !(selClip || selOverlay || selDialogue)} data-testid="editor-delete" onClick={deleteSelected} title={selected ? 'Delete (Delete key)' : CLIP_HINT}>Delete</button>
      <button type="button" className="cc-btn-quiet ed-mini ed-muted" data-testid="editor-transcribe" disabled={!canTranscribe} onClick={transcribe} title={canTranscribe ? "Turn the selected clip's speech into dialogue" : selClip ? 'This clip has no sound to transcribe.' : CLIP_HINT}>{busy === 'transcribe' ? 'Transcribing...' : 'Transcribe'}</button>
    </div>
  ) : null;
  return (
    <div className={'ed-root' + (mid ? ' is-mid' : '') + (stacked ? ' is-stacked' : '')} ref={rootEl} data-testid="editor-root" tabIndex={-1} onKeyDown={onKey}>
      {video_status === 'paused' || video_status === 'disconnected' ? (
        <div className="ed-paused" data-testid="editor-paused" role="status">
          <p>{video_status === 'paused'
            ? "Making new AI clips is paused because our video service isn't responding. You can still edit and export."
            : 'Connect your Higgsfield account to make new AI clips. You can still edit and export.'}</p>
          <button type="button" className="cc-btn-quiet ed-mini" data-testid="editor-paused-check" onClick={openVideoStatus}>{video_status === 'paused' ? 'Check connection' : 'Connect'}</button>
        </div>
      ) : null}
      <div className="ed-top">
        <section className="ed-player-col" aria-label="Preview">
          <div className="ed-stage-wrap">
            <div className="ed-stage">
              <video ref={video} className="ed-video" data-testid="editor-player" playsInline preload="metadata" onLoadedMetadata={onMeta} onDurationChange={onMeta} onTimeUpdate={sync}
                onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onEnded={() => setPlaying(false)} aria-label="Preview player" />
              {mode === 'timeline' && under?.item.kind === 'image' ? <img className="ed-still" src={under.item.url} alt={displayName(under.item.name)} /> : null}
              {!playUrl && mode === 'timeline' && !(under?.item.kind === 'image') ? <p className="ed-stage-note">{noClips ? 'Add a clip from your library to start.' : 'Nothing at this point. Move the playhead onto a clip.'}</p> : null}
              {mode === 'render' && rendering ? (
                <div className="ed-stage-empty" data-testid="editor-stage-progress">
                  <strong>{progressText}</strong>
                  <div className="ed-bar ed-stage-bar"><span style={{ width: barPct + '%' }} /></div>
                </div>
              ) : mode === 'render' && !latestRender ? (
                <div className="ed-stage-empty">
                  <strong>No exported video yet</strong>
                  <button type="button" className="cc-btn-quiet" onClick={() => setMode('timeline')}>Back to the timeline</button>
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
            {latestRender || rendering ? (
              <div className="ed-seg" role="group" aria-label="What the player shows">
                <button type="button" aria-pressed={mode === 'timeline'} onClick={() => setMode('timeline')}>Timeline</button>
                <button type="button" aria-pressed={mode === 'render'} onClick={() => setMode('render')}>Last export</button>
              </div>
            ) : null}
          </div>
        </section>

        <aside className="ed-side">
          {stacked ? null : <>
          <div className="ed-side-tabs" role="tablist" aria-label="Library and editing help">
            <button type="button" role="tab" id="ed-tab-library" aria-selected={side === 'library'} aria-controls="ed-panel-library" tabIndex={side === 'library' ? 0 : -1} onClick={() => setSide('library')}>Library</button>
            <button type="button" role="tab" id="ed-tab-ai" aria-selected={side === 'ai'} aria-controls="ed-panel-ai" tabIndex={side === 'ai' ? 0 : -1} onClick={() => setSide('ai')}>Edit with AI</button>
          </div>
          <section className="ed-card ed-library" id="ed-panel-library" role="tabpanel" aria-labelledby="ed-tab-library" hidden={side !== 'library'}>{libraryBody}</section>
          <div className="ed-side-ai" id="ed-panel-ai" role="tabpanel" aria-labelledby="ed-tab-ai" hidden={side !== 'ai'}>{aiCard}</div>
          </>}
        </aside>
      </div>

      {selOverlay ? <Inspector o={selOverlay} onChange={patch => edit(t => ({ ...t, overlays: t.overlays.map(o => o.id === selOverlay.id ? { ...o, ...patch } : o) }))} onDelete={deleteSelected} /> : null}

      <section className="ed-timeline" aria-label="Timeline editor">
        <div className="ed-tl-tools" role="toolbar" aria-label="Timeline tools">
          {stacked ? <button type="button" className="cc-btn-quiet ed-mini ed-libbtn" data-testid="editor-library-open" aria-haspopup="dialog" aria-expanded={sheet} onClick={() => setSheet(true)}>Library ({media.length})<span aria-hidden="true">▴</span></button> : null}
          <div className={'ed-chips-box' + (chipsMore ? ' has-more' : '')}>
          <div className="ed-chips" ref={chipsRef}>
            <div className="ed-chip-group" role="group" aria-label="Text" title="Text">
              <span className="ed-tl-label" aria-hidden="true">Text</span>
              {TRAY_TEXT.map(t => <button key={t.type} type="button" className="cc-btn-quiet ed-mini ed-chip" data-testid={'editor-tray-' + t.type} onClick={() => addOverlay(t.type)}><span aria-hidden="true">+</span> {t.label}</button>)}
            </div>
            <span className="ed-chip-div" aria-hidden="true" />
            <div className="ed-chip-group" role="group" aria-label="Transitions" title="Transitions">
              <span className="ed-tl-label" aria-hidden="true">Transitions</span>
              {TRAY_FADES.map(t => <button key={t.type} type="button" className="cc-btn-quiet ed-mini ed-chip" data-testid={'editor-tray-' + t.type} onClick={() => addOverlay(t.type)}><span aria-hidden="true">+</span> {t.label}</button>)}
            </div>
          </div>
          {chipsMore ? <button type="button" className="ed-chips-more" data-testid="editor-tray-more" aria-label="Show more text and transition options" onClick={() => chipsRef.current?.scrollBy({ left: 160, behavior: 'smooth' })}>More <span aria-hidden="true">›</span></button> : null}
          </div>
          {stacked || mid ? null : clipTools}
        </div>
        {(stacked || mid) && clipTools ? <div className="ed-tl-sub">{hintText ? <p className="ed-hint ed-tl-hint">{hintText}</p> : <span />}{clipTools}</div>
          : !tlEmpty && hintText ? <p className="ed-hint ed-tl-hint">{hintText}</p> : null}
        <EditorTimeline onFit={z => { if (fitted.current !== project) { fitted.current = project; setZoom(z); } }} onZoom={d => setZoom(z => d > 0 ? Math.min(300, Math.round(z * 1.5)) : Math.max(10, Math.round(z / 1.5)))} empty={tlEmpty} timeline={timeline} media={mediaMap} zoom={zoom} playhead={playhead} selected={selected} onSelect={setSelected} onSeek={setPlayhead} onEdit={edit} onAddTrack={addTrackOf} />
      </section>

      <section className="ed-render" aria-label="Render">
        <div className="ed-actions ed-render-actions">
          <button type="button" className="splash-button" data-testid="editor-render-final" disabled={rendering} onClick={() => render('final')}>{busyLabel('final', 'Make final video')}</button>
          {onAsk ? <button type="button" className="cc-btn-quiet ed-ask" onClick={() => onAsk('What can you make for the video so far?')}><svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M3 2.5h10a1.5 1.5 0 0 1 1.5 1.5v6A1.5 1.5 0 0 1 13 11.5H7.5L4.5 14v-2.5H3A1.5 1.5 0 0 1 1.5 10V4A1.5 1.5 0 0 1 3 2.5z" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" /></svg>Ask Morpheus</button> : null}
        </div>
        <p className="ed-hint ed-render-note">Makes a video file from this timeline. No credits used.{' '}
          {rendering && rq === 'preview' ? <span>Making a quick preview…</span>
            : <button type="button" className="ed-link" data-testid="editor-render-preview" disabled={rendering} onClick={() => render('preview')}>Quick preview instead</button>}</p>
        {rendering && !fail ? (
          <div className="ed-progress" data-testid="editor-render-progress" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={barPct} aria-valuetext={progressText} aria-label="Render progress">
            <div className="ed-bar"><span style={{ width: barPct + '%' }} /></div>
            <span className="ed-progress-text">{progressText}</span>
          </div>
        ) : null}
        {fail ? (
          <div className="ed-rfail" data-testid="editor-render-failed" data-reason={fail} role="alert">
            <div className="ed-rfail-text"><strong>{FAIL_TEXT[fail].title}</strong><p>{FAIL_TEXT[fail].body}</p></div>
            <div className="ed-actions">
              <button type="button" className="splash-button" data-testid="editor-render-retry" disabled={rendering} onClick={() => render(rq)}>Try again</button>
              <button type="button" className="cc-btn-quiet" data-testid="editor-render-dismiss" onClick={dismissFail}>Dismiss</button>
            </div>
          </div>
        ) : null}
        {!active && job?.status === 'done' && job.render ? (
          <div className="ed-done" data-testid="editor-render-done">
            <span>Your video is ready.</span>
            <a className="splash-button" data-testid="editor-download" href={job.render.download_url} download>Download</a>
            <button type="button" className="cc-btn-quiet" onClick={playFinal}>Play it</button>
          </div>
        ) : null}
        <p className={'ed-status' + (status.bad ? ' is-bad' : '')} data-testid="editor-status" aria-live="polite">{status.text}</p>
        <span className="ed-save" aria-hidden="true">{saving === 'saving' ? 'Saving...' : saving === 'saved' ? 'Saved' : ''}</span>
      </section>

      {stacked ? aiCard : null}

      {sheet && stacked ? createPortal(
        <div className="ed-root ed-sheet-host">
          <div className="ed-sheet-backdrop" data-testid="editor-library-backdrop" onClick={() => setSheet(false)} />
          <div className="ed-sheet" role="dialog" aria-label="Library" data-testid="editor-library-sheet">
            <div className="ed-sheet-head"><h3>Library ({media.length})</h3><button type="button" className="cc-btn-quiet ed-mini" onClick={() => setSheet(false)}>Done</button></div>
            <div className="ed-sheet-body ed-library">{libraryBody}</div>
          </div>
        </div>, document.body) : null}

      {menu && menuItem ? createPortal(
        <div className="ed-menu" role="menu" aria-label={'Add ' + displayName(menuItem.name) + ' to'} style={{ left: menu.x, top: menu.y, transform: 'translate(-100%, ' + (menu.up ? '-100%' : '0') + ')' }}>
          {compatibleTracks(timeline, menuItem).map(tr => (
            <button key={tr.id} type="button" role="menuitem" className="ed-menu-item" data-testid={'editor-add-to-' + tr.id} onClick={() => { addToTrack(menuItem, tr.id); setMenu(null); setSheet(false); }}>Add to {tr.name}</button>
          ))}
        </div>, document.body) : null}
    </div>
  );
}

function Inspector({ o, onChange, onDelete }: { o: Overlay; onChange: (p: Partial<Overlay>) => void; onDelete: () => void }) {
  const isFade = o.type === 'fade_black' || o.type === 'fade_white';
  const num = (v: string, fallback: number) => { const n = parseFloat(v); return isFinite(n) ? n : fallback; };
  return (
    <section className="ed-inspector" aria-label="Selected text" data-testid="editor-inspector">
      {isFade ? <strong className="ed-insp-title">{o.type === 'fade_black' ? 'Fade to black' : 'Fade to white'}</strong> : (
        <label><span>Text</span><input type="text" maxLength={500} value={o.text} data-testid="editor-overlay-text" onChange={e => onChange({ text: e.target.value })} /></label>
      )}
      <label><span>Start (s)</span><input type="number" min={0} step={0.1} value={o.start} onChange={e => { const s = Math.max(0, num(e.target.value, o.start)); onChange({ start: r3(s), end: r3(Math.max(o.end, s + 0.1)) }); }} /></label>
      <label><span>Length (s)</span><input type="number" min={0.1} step={0.1} value={r3(o.end - o.start)} onChange={e => onChange({ end: r3(o.start + Math.max(0.1, num(e.target.value, o.end - o.start))) })} /></label>
      {isFade ? null : (
        <label><span>Position</span>
          <select value={o.position} onChange={e => onChange({ position: e.target.value as Position })}>{POSITIONS.map(p => <option key={p.id} value={p.id}>{p.label}</option>)}</select></label>
      )}
      <button type="button" className="cc-btn-quiet" onClick={onDelete}>Delete</button>
    </section>
  );
}
