import { useEffect, useRef, useState, type PointerEvent as RPointerEvent, type ReactNode } from 'react';
import type { Clip, MediaItem, Timeline, Track } from './editor-api';
import { MIN_LEN, clipEnd, clipLen, dialogueTrack, displayName, fmt, maxOut, r3, snap, snapPoints, timelineEnd } from './editor-model';

type Mode = 'move' | 'in' | 'out';
type Drag = { id: string; kind: 'clip' | 'overlay'; mode: Mode; x0: number; start0: number; in0: number; out0: number; end0: number; track0: string; max: number };
const OV_NAME: Record<string, string> = { title: 'Title', lower_third: 'Name caption', caption: 'Caption', fade_black: 'Fade to black', fade_white: 'Fade to white' };
const isFade = (type: string) => type === 'fade_black' || type === 'fade_white';
/** What a text-track block is called: a fade is always named as a transition; text shows its own words. */
export const overlayName = (o: { type: string; text?: string }) => isFade(o.type) ? OV_NAME[o.type] : (o.text || '').trim() || OV_NAME[o.type] || 'Text';
type AVTrack = Extract<Track, { kind: 'video' | 'audio' }>;

const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));
const CH = 6.5; // average width of a label character at 11.5px
const PAD = 16; // the label's side padding (8px each side), clear of the trim grips
const STRIP_H = 28; // the "more tracks below" strip under the last visible row (matches .ed-below in editor.css)
/**
 * A block's label always stays inside the block: the full name when it fits, otherwise CSS cuts it with "…" at the
 * block's own edge. A block too narrow for at least three characters and "…" shows no text (a fade shows its glyph).
 * The full name is always the block's tooltip.
 */
let measureCtx: CanvasRenderingContext2D | null | undefined;
let measureExact = false; // true once the font is read from a real label on the page
const textW = (s: string): number => {
  try {
    if (measureCtx === undefined) measureCtx = typeof document !== 'undefined' ? document.createElement('canvas').getContext('2d') : null;
    if (measureCtx && !measureExact) {
      const real = document.querySelector('.ed-clip-label');
      const cs = getComputedStyle(real || document.body);
      measureCtx.font = (real ? cs.fontWeight + ' ' + cs.fontSize : '11.5px') + ' ' + (cs.fontFamily || 'system-ui, sans-serif');
      measureExact = !!real;
    }
  } catch { measureCtx = null; }
  return measureCtx ? measureCtx.measureText(s).width : s.length * CH;
};
export const blockLabel = (px: number, text: string): string => {
  const t = text.trim() || text;
  const least = t.length <= 3 ? t : t.slice(0, 3) + '…';
  // Either the whole name fits, or at least three characters and "…" do.
  return px - PAD >= Math.ceil(Math.min(textW(t), textW(least) + 3)) + 1 ? t : '';
};
const fadeGlyph = (
  <svg className="ed-fade-glyph" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M1.5 10.5 L10.5 1.5 L10.5 10.5 Z" fill="currentColor" /></svg>
);
const label = (px: number, text: string, max?: number, fade?: boolean) => {
  const t = blockLabel(px, text);
  if (t) return <span className="ed-clip-label" style={{ maxWidth: max }}>{t}</span>;
  return fade && px >= 14 ? fadeGlyph : null;
};

/** Moves a clip to another track of the same kind with new values. */
function placeClip(t: Timeline, id: string, trackId: string, patch: Partial<Clip>): Timeline {
  let moving: Clip | undefined;
  for (const tr of t.tracks) if (tr.kind !== 'dialogue') { const c = tr.clips.find(x => x.id === id); if (c) moving = c; }
  if (!moving) return t;
  const next: Clip = { ...moving, ...patch };
  return { ...t, tracks: t.tracks.map(tr => {
    if (tr.kind === 'dialogue') return tr;
    const without = tr.clips.filter(c => c.id !== id);
    if (tr.id === trackId) return { ...tr, clips: [...without, next] };
    return { ...tr, clips: without };
  }) as Track[] };
}

export function EditorTimeline(props: {
  onZoom: (dir: 1 | -1) => void; onFit?: (zoom: number) => void; onAddTrack: (kind: 'video' | 'audio') => void; empty?: boolean; timeline: Timeline; media: Map<string, MediaItem>; zoom: number; playhead: number; selected: string | null;
  onSelect: (id: string | null) => void; onSeek: (t: number) => void; onEdit: (fn: (t: Timeline) => Timeline) => void;
}) {
  const { onZoom, onFit, onAddTrack, empty, timeline, media, zoom, playhead, selected, onSelect, onSeek, onEdit } = props;
  const drag = useRef<Drag | null>(null);
  const live = useRef({ timeline, playhead, zoom });
  live.current = { timeline, playhead, zoom };
  const rulerRef = useRef<HTMLDivElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState(false);
  const [view, setView] = useState({ left: 0, width: 0, head: 150 });
  // The visible track area is always a whole number of rows: its height is the ruler plus the rows that fit above the
  // pinned render bar (or in the timeline's own space). Rows that don't fit scroll inside it, and a strip directly under
  // the last visible row says how many are below. Nothing is drawn over the clips.
  const [fitH, setFitH] = useState<number | null>(null);
  const [rulerH, setRulerH] = useState(27);
  const [below, setBelow] = useState<{ n: number; add: boolean }>({ n: 0, add: false });
  const measure = () => {
    const el = scroller.current;
    const wrap = el?.parentElement;
    if (!el || !wrap) return;
    const root = el.closest<HTMLElement>('.ed-root');
    const foot = root?.querySelector<HTMLElement>('.ed-render');
    const ruler = el.querySelector<HTMLElement>('.ed-ruler-row')?.offsetHeight ?? 0;
    const rows = Array.from(el.querySelectorAll<HTMLElement>('.ed-rows > .ed-row')).map(r => r.offsetHeight);
    const frame = el.offsetHeight - el.clientHeight; // borders plus a horizontal scrollbar, if any
    const all = ruler + rows.reduce((a, b) => a + b, 0) + frame;
    const strip = STRIP_H;
    let avail: number;
    if (foot && getComputedStyle(foot).position === 'sticky') {
      // The editor scrolls (compact pane, phone): fit above where the render bar pins, measured from the top of the scroll.
      let sc: HTMLElement | null = el.parentElement;
      while (sc && !/(auto|scroll)/.test(getComputedStyle(sc).overflowY)) sc = sc.parentElement;
      const viewBottom = Math.min(sc ? sc.getBoundingClientRect().top + sc.clientTop + sc.clientHeight : window.innerHeight, window.innerHeight);
      const top0 = el.getBoundingClientRect().top + (sc ? sc.scrollTop : 0);
      avail = viewBottom - foot.offsetHeight - top0 - 6;
    } else {
      avail = wrap.clientHeight;
    }
    let next: number | null = null;
    if (all > avail + 0.5 && rows.length > 2) {
      let k = 0, h = ruler + frame;
      while (k < rows.length && h + rows[k] <= avail - strip) h += rows[k++];
      if (k < 2) { k = 2; h = ruler + frame + rows[0] + rows[1]; }
      if (k < rows.length) next = h;
    }
    setFitH(v => (v === next ? v : next));
    setRulerH(v => (v === ruler || !ruler ? v : ruler));
  };
  const countBelow = () => {
    const el = scroller.current;
    if (!el) return;
    const edge = el.getBoundingClientRect().top + el.clientTop + el.clientHeight;
    const rows = Array.from(el.querySelectorAll<HTMLElement>('.ed-rows > .ed-row:not(.ed-add-row)'));
    const n = rows.filter(r => r.getBoundingClientRect().bottom > edge + 1).length;
    const addRow = el.querySelector<HTMLElement>('.ed-rows > .ed-add-row');
    const add = !!addRow && addRow.getBoundingClientRect().bottom > edge + 1;
    setBelow(b => (b.n === n && b.add === add ? b : { n, add }));
  };
  const fns = useRef({ measure, countBelow });
  fns.current = { measure, countBelow };
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    let raf = 0;
    const soon = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; fns.current.measure(); fns.current.countBelow(); }); };
    soon();
    const onScroll = () => fns.current.countBelow();
    el.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', soon);
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(soon) : null;
    const root = el.closest('.ed-root');
    ro?.observe(el);
    if (el.parentElement) ro?.observe(el.parentElement);
    if (el.firstElementChild) ro?.observe(el.firstElementChild);
    if (root) ro?.observe(root);
    const foot = root?.querySelector('.ed-render');
    if (foot) ro?.observe(foot);
    return () => { el.removeEventListener('scroll', onScroll); window.removeEventListener('resize', soon); ro?.disconnect(); if (raf) cancelAnimationFrame(raf); };
  }, []);
  useEffect(() => { fns.current.countBelow(); }, [fitH, timeline.tracks.length]);
  const showBelow = () => {
    const el = scroller.current;
    if (!el) return;
    if (!below.n && !below.add) { el.scrollTo({ top: 0, behavior: 'smooth' }); return; }
    const ruler = el.querySelector<HTMLElement>('.ed-ruler-row')?.offsetHeight ?? 0;
    el.scrollBy({ top: Math.max(el.clientHeight - ruler, 30), behavior: 'smooth' });
  };
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const check = () => {
      // Only clips past the right edge count as "more": the empty lane after the last clip is not a reason to scroll.
      const z = live.current.zoom, head0 = el.querySelector('.ed-head')?.getBoundingClientRect().width ?? 150;
      setMore(el.scrollLeft + el.clientWidth < head0 + timelineEnd(live.current.timeline) * z - 4);
      const head = el.querySelector('.ed-head')?.getBoundingClientRect().width ?? 150;
      setView(v => v.left === el.scrollLeft && v.width === el.clientWidth && v.head === head ? v : { left: el.scrollLeft, width: el.clientWidth, head });
    };
    check();
    el.addEventListener('scroll', check, { passive: true });
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(check) : null;
    ro?.observe(el);
    if (el.firstElementChild) ro?.observe(el.firstElementChild);
    return () => { el.removeEventListener('scroll', check); ro?.disconnect(); };
  }, []);

  // Fit the whole edit to the visible width once, when the timeline is first measured, so nothing starts off-screen.
  const end0 = timelineEnd(timeline);
  const fitRef = useRef(onFit);
  fitRef.current = onFit;
  useEffect(() => {
    if (!view.width || end0 <= 0) return;
    // Leave room after the last block so its label and the last ruler number are never cut at the right edge.
    const lane = view.width - view.head - 64;
    if (lane > 40) fitRef.current?.(clamp(Math.floor(lane / end0), 12, 120));
  }, [view.width, view.head, end0]);
  useEffect(() => {
    const el = scroller.current;
    if (el) setMore(el.scrollLeft + el.clientWidth < view.head + end0 * zoom - 4);
  }, [zoom, end0, view.head]);
  const total = Math.max(30, Math.ceil(end0) + 10, view.width ? Math.ceil((view.width - view.head) / zoom) : 0);
  const width = total * zoom;
  const step = [1, 2, 5, 10, 30, 60, 120].find(s => s * zoom >= 56) ?? 120;
  const ticks: number[] = [];
  const tickText = (s: number) => s < 60 ? s + 's' : Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
  // A ruler number that would be cut by the visible right edge is left out until the timeline is panned to it.
  const tickRight = view.width ? view.left + view.width - view.head - 2 : Infinity;
  for (let s = 0; s <= total; s += step) if (s * zoom + 8 + tickText(s).length * 6 <= tickRight) ticks.push(s);

  // A block running past the right edge of the visible area keeps its label inside it, ending in an ellipsis rather than being cut mid-word.
  const labelMax = (x: number): number | undefined => view.width ? Math.max(24, view.left + view.width - (view.head + x) - 44) : undefined;

  const begin = (e: RPointerEvent<HTMLElement>, id: string, kind: 'clip' | 'overlay', start0: number, in0: number, out0: number, end0: number, track0: string, max: number) => {
    if (e.button !== 0) return;
    onSelect(id);
    const edge = (e.target as HTMLElement).dataset.edge;
    drag.current = { id, kind, mode: edge === 'in' ? 'in' : edge === 'out' ? 'out' : 'move', x0: e.clientX, start0, in0, out0, end0, track0, max };
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* pointer already gone */ }
  };

  const move = (e: RPointerEvent<HTMLElement>) => {
    const d = drag.current;
    if (!d) return;
    const { timeline: tl, playhead: ph, zoom: z } = live.current;
    const dx = (e.clientX - d.x0) / z;
    const reach = 6 / z;
    const pts = snapPoints(tl, d.id, ph);
    if (d.kind === 'clip') {
      const len = d.out0 - d.in0;
      if (d.mode === 'move') {
        const s = Math.max(0, d.start0 + dx);
        const a = snap(s, pts, reach);
        const b = snap(s + len, pts, reach);
        const start = Math.max(0, a.hit || !b.hit ? a.t : r3(b.t - len));
        let trackId = d.track0;
        const lane = document.elementFromPoint(e.clientX, e.clientY)?.closest<HTMLElement>('[data-lane-kind]');
        const from = tl.tracks.find(x => x.id === d.track0);
        if (lane && from && lane.dataset.laneKind === from.kind && lane.dataset.trackId) trackId = lane.dataset.trackId;
        onEdit(t => placeClip(t, d.id, trackId, { start }));
      } else if (d.mode === 'in') {
        const s = snap(Math.max(0, d.start0 + dx), pts, reach).t;
        const delta = clamp(s - d.start0, Math.max(-d.start0, -d.in0), len - MIN_LEN);
        onEdit(t => placeClip(t, d.id, d.track0, { start: r3(d.start0 + delta), in: r3(d.in0 + delta) }));
      } else {
        const end = snap(d.start0 + len + dx, pts, reach).t;
        const out = clamp(d.in0 + (end - d.start0), d.in0 + MIN_LEN, d.max);
        onEdit(t => placeClip(t, d.id, d.track0, { out: r3(out) }));
      }
    } else {
      const len = d.end0 - d.start0;
      if (d.mode === 'move') {
        const s = Math.max(0, d.start0 + dx);
        const a = snap(s, pts, reach);
        const b = snap(s + len, pts, reach);
        const start = Math.max(0, a.hit || !b.hit ? a.t : r3(b.t - len));
        onEdit(t => ({ ...t, overlays: t.overlays.map(o => o.id === d.id ? { ...o, start, end: r3(start + len) } : o) }));
      } else if (d.mode === 'in') {
        const start = clamp(snap(d.start0 + dx, pts, reach).t, 0, d.end0 - MIN_LEN);
        onEdit(t => ({ ...t, overlays: t.overlays.map(o => o.id === d.id ? { ...o, start: r3(start) } : o) }));
      } else {
        const end = Math.max(d.start0 + MIN_LEN, snap(d.end0 + dx, pts, reach).t);
        onEdit(t => ({ ...t, overlays: t.overlays.map(o => o.id === d.id ? { ...o, end: r3(end) } : o) }));
      }
    }
  };
  const end = () => { drag.current = null; };

  const seekFrom = (e: RPointerEvent<HTMLDivElement>) => {
    const r = rulerRef.current?.getBoundingClientRect();
    if (r) onSeek(Math.max(0, r3((e.clientX - r.left) / zoom)));
  };

  const lane = (key: string, kind: string, trackId: string, label: string, children: ReactNode, testid?: string, head?: ReactNode) => (
    <div className="ed-row" key={key}>
      <div className="ed-head"><span className="ed-head-name" title={label}>{label}</span>{head}</div>
      <div className="ed-lane" style={{ width }} data-lane-kind={kind} data-track-id={trackId} data-testid={testid} onPointerDown={e => { if (e.target === e.currentTarget) onSelect(null); }}>{children}</div>
    </div>
  );

  const clipBlock = (c: Clip, tr: AVTrack) => {
    const m = media.get(c.media_id);
    const name = m ? displayName(m.name) : 'Clip';
    const l = label(clipLen(c) * zoom, name, labelMax(c.start * zoom));
    return (
      <div key={c.id} className={'ed-clip is-' + tr.kind + (selected === c.id ? ' is-selected' : '') + (tr.muted ? ' is-muted' : '')} role="button" tabIndex={0}
        title={name} aria-label={name + ', ' + fmt(clipLen(c)) + (selected === c.id ? ', selected' : '')} aria-pressed={selected === c.id}
        data-testid="editor-clip" data-id={c.id} data-track={tr.id}
        style={{ left: c.start * zoom, width: Math.max(clipLen(c) * zoom, 8) }}
        onPointerDown={e => begin(e, c.id, 'clip', c.start, c.in, c.out, clipEnd(c), tr.id, maxOut(m))} onPointerMove={move} onPointerUp={end} onPointerCancel={end}
        onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(c.id); } }}>
        <span className="ed-grip is-in" data-edge="in" aria-hidden="true" />
        {l}
        <span className="ed-grip is-out" data-edge="out" aria-hidden="true" />
      </div>
    );
  };

  const vids = timeline.tracks.filter((x): x is AVTrack => x.kind === 'video').reverse();
  const auds = timeline.tracks.filter((x): x is AVTrack => x.kind === 'audio');
  const dlg = dialogueTrack(timeline);
  const muteBtn = (tr: AVTrack) => (
    <button type="button" className={'ed-mute' + (tr.muted ? ' is-on' : '')} aria-pressed={!!tr.muted} aria-label={(tr.muted ? 'Unmute ' : 'Mute ') + tr.name} title={tr.muted ? 'Unmute' : 'Mute'}
      onClick={() => onEdit(t => ({ ...t, tracks: t.tracks.map(x => x.id === tr.id ? { ...x, muted: !x.muted } : x) as Track[] }))}>{tr.muted ? 'Muted' : 'Mute'}</button>
  );

  const capsBtn = (
    <button type="button" className={'ed-mute' + (timeline.captions ? ' is-on' : '')} aria-pressed={!!timeline.captions} aria-label="Captions" title="Show the dialogue as captions in the video"
      onClick={() => onEdit(t => ({ ...t, captions: !t.captions }))}><span className="ed-caps-long">Captions</span><span className="ed-caps-short" aria-hidden="true">CC</span></button>
  );

  return (
    <div className={'ed-tl-wrap' + (more ? ' has-more' : '') + (fitH != null && !empty ? ' has-strip' : '')}>
    <div className={'ed-tl' + (fitH != null ? ' is-fit' : '')} ref={scroller} style={fitH != null ? { height: fitH, scrollPaddingTop: rulerH } : undefined} data-testid="editor-timeline" role="group" aria-label="Timeline">
      <div className="ed-tl-inner" style={{ width: 'calc(var(--ed-head) + ' + width + 'px)' }}>
        <div className="ed-row ed-ruler-row">
          <div className="ed-head ed-ruler-head">
            <button type="button" className="cc-btn-quiet ed-mini ed-square" aria-label="Zoom out" title="Zoom out" onClick={() => onZoom(-1)}>&minus;</button>
            <button type="button" className="cc-btn-quiet ed-mini ed-square" aria-label="Zoom in" title="Zoom in" onClick={() => onZoom(1)}>+</button>
          </div>
          <div className="ed-lane ed-ruler" ref={rulerRef} style={{ width }} data-testid="editor-ruler"
            onPointerDown={e => { try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* ignore */ } seekFrom(e); }}
            onPointerMove={e => { if (e.buttons & 1) seekFrom(e); }}>
            {ticks.map(s => <span key={s} className="ed-tick" style={{ left: s * zoom }}>{tickText(s)}</span>)}
          </div>
        </div>
        <div className="ed-rows">
          <div className="ed-playhead" style={{ left: 'calc(var(--ed-head) + ' + playhead * zoom + 'px)' }} aria-hidden="true" data-testid="editor-playhead" />
          {lane('overlays', 'overlay', 'overlays', 'Titles and fades', timeline.overlays.map(o => { const l = label((o.end - o.start) * zoom, overlayName(o), labelMax(o.start * zoom), isFade(o.type)); return (
            <div key={o.id} className={'ed-overlay' + (isFade(o.type) ? ' is-fade is-' + o.type : '') + (selected === o.id ? ' is-selected' : '')} role="button" tabIndex={0} data-testid="editor-overlay" title={overlayName(o)} data-id={o.id} data-type={o.type}
              aria-label={overlayName(o) + (isFade(o.type) ? ', transition' : ', text') + (selected === o.id ? ', selected' : '')} aria-pressed={selected === o.id}
              style={{ left: o.start * zoom, width: Math.max((o.end - o.start) * zoom, 8) }}
              onPointerDown={e => begin(e, o.id, 'overlay', o.start, 0, 0, o.end, 'overlays', Infinity)} onPointerMove={move} onPointerUp={end} onPointerCancel={end}
              onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(o.id); } }}>
              <span className="ed-grip is-in" data-edge="in" aria-hidden="true" />
              {l}
              <span className="ed-grip is-out" data-edge="out" aria-hidden="true" />
            </div>
          ); }))}
          {vids.map(tr => lane(tr.id, 'video', tr.id, tr.name, tr.clips.map(c => clipBlock(c, tr)), 'editor-track-' + tr.id, muteBtn(tr)))}
          {auds.map(tr => lane(tr.id, 'audio', tr.id, tr.name, tr.clips.map(c => clipBlock(c, tr)), 'editor-track-' + tr.id, muteBtn(tr)))}
          {dlg ? lane(dlg.id, 'dialogue', dlg.id, 'Dialogue', dlg.clips.map(c => { const l = label((c.end - c.start) * zoom, c.text, labelMax(c.start * zoom)); return (
            <div key={c.id} className={'ed-dialogue' + (selected === c.id ? ' is-selected' : '')} role="button" tabIndex={0} data-testid="editor-dialogue-clip" data-id={c.id} aria-label={'Dialogue: ' + c.text}
              aria-pressed={selected === c.id} title={c.text} style={{ left: c.start * zoom, width: Math.max((c.end - c.start) * zoom, 8) }}
              onPointerDown={e => { if (e.button === 0) onSelect(c.id); }} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(c.id); } }}>
              {l}
            </div>
          ); }), 'editor-track-' + dlg.id, capsBtn) : null}
          <div className="ed-row ed-add-row">
            <div className="ed-add-track" role="group" aria-label="Add a track">
              <button type="button" className="cc-btn-quiet ed-mini ed-ghost" data-testid="editor-add-video-track" onClick={() => onAddTrack('video')}>+ Video track</button>
              <button type="button" className="cc-btn-quiet ed-mini ed-ghost" data-testid="editor-add-audio-track" onClick={() => onAddTrack('audio')}>+ Audio track</button>
            </div>
          </div>
        </div>
      </div>
    </div>
    {fitH != null && !empty ? (
      <div className="ed-below" data-testid="editor-tracks-below">
        <button type="button" className="ed-below-btn" onClick={showBelow}>
          {below.n ? <>{below.n === 1 ? '1 more track below' : below.n + ' more tracks below'} <span aria-hidden="true">▾</span></>
            : below.add ? <>Add a track <span aria-hidden="true">▾</span></>
            : <>Back to the top tracks <span aria-hidden="true">▴</span></>}
        </button>
      </div>
    ) : null}
    {empty ? (
      <div className="ed-tl-empty" data-testid="editor-timeline-empty">
        <strong>Your timeline is empty</strong>
        <span><span className="ed-wide-text">Use Add on a clip in the Library to place it here.</span><span className="ed-stack-text">Use Add on a clip in the Library above to place it here.</span></span>
      </div>
    ) : null}
    </div>
  );
}
