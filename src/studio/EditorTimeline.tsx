import { useEffect, useRef, useState, type PointerEvent as RPointerEvent, type ReactNode } from 'react';
import type { Clip, MediaItem, Timeline, Track } from './editor-api';
import { MIN_LEN, clipEnd, clipLen, dialogueTrack, displayName, fmt, maxOut, r3, snap, snapPoints, timelineEnd } from './editor-model';

type Mode = 'move' | 'in' | 'out';
type Drag = { id: string; kind: 'clip' | 'overlay'; mode: Mode; x0: number; start0: number; in0: number; out0: number; end0: number; track0: string; max: number };
const OV_NAME: Record<string, string> = { title: 'title', lower_third: 'name caption', caption: 'caption', fade_black: 'fade to black', fade_white: 'fade to white' };
type AVTrack = Extract<Track, { kind: 'video' | 'audio' }>;

const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));
/**
 * What a block of this width can show: the full name when a readable part of it fits, otherwise a short label (the
 * first word, cut with an ellipsis) when at least three characters fit, otherwise nothing. The full name stays the tooltip.
 */
export const blockLabel = (px: number, text: string): { text: string; short: boolean } | null => {
  const room = px - 20;
  if (room >= Math.min(text.length * 6.5, 48)) return { text, short: false };
  const n = Math.floor((px - 16) / 6.5);
  if (n < 3) return null;
  const word = (text.trim().split(/[\s,.;:!?…]+/)[0] || text.trim());
  return { text: word.length <= n ? word : word.slice(0, n - 1) + '…', short: true };
};
const label = (px: number, text: string, max?: number) => {
  const l = blockLabel(px, text);
  return l ? <span className={'ed-clip-label' + (l.short ? ' is-short' : '')} style={l.short ? undefined : { maxWidth: max }}>{l.text}</span> : null;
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
    const lane = view.width - view.head - 24;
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
  for (let s = 0; s <= total; s += step) ticks.push(s);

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
    return (
      <div key={c.id} className={'ed-clip is-' + tr.kind + (selected === c.id ? ' is-selected' : '') + (tr.muted ? ' is-muted' : '')} role="button" tabIndex={0}
        title={name} aria-label={name + ', ' + fmt(clipLen(c)) + (selected === c.id ? ', selected' : '')} aria-pressed={selected === c.id}
        data-testid="editor-clip" data-id={c.id} data-track={tr.id}
        style={{ left: c.start * zoom, width: Math.max(clipLen(c) * zoom, 8) }}
        onPointerDown={e => begin(e, c.id, 'clip', c.start, c.in, c.out, clipEnd(c), tr.id, maxOut(m))} onPointerMove={move} onPointerUp={end} onPointerCancel={end}
        onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(c.id); } }}>
        <span className="ed-grip is-in" data-edge="in" aria-hidden="true" />
        {label(clipLen(c) * zoom, name, labelMax(c.start * zoom))}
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
    <div className={'ed-tl-wrap' + (more ? ' has-more' : '')}>
    <div className="ed-tl" ref={scroller} data-testid="editor-timeline" role="group" aria-label="Timeline">
      <div className="ed-tl-inner" style={{ width: 'calc(var(--ed-head) + ' + width + 'px)' }}>
        <div className="ed-row ed-ruler-row">
          <div className="ed-head ed-ruler-head">
            <button type="button" className="cc-btn-quiet ed-mini ed-square" aria-label="Zoom out" title="Zoom out" onClick={() => onZoom(-1)}>&minus;</button>
            <button type="button" className="cc-btn-quiet ed-mini ed-square" aria-label="Zoom in" title="Zoom in" onClick={() => onZoom(1)}>+</button>
          </div>
          <div className="ed-lane ed-ruler" ref={rulerRef} style={{ width }} data-testid="editor-ruler"
            onPointerDown={e => { try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* ignore */ } seekFrom(e); }}
            onPointerMove={e => { if (e.buttons & 1) seekFrom(e); }}>
            {ticks.map(s => <span key={s} className="ed-tick" style={{ left: s * zoom }}>{s < 60 ? s + 's' : Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0')}</span>)}
          </div>
        </div>
        <div className="ed-rows">
          <div className="ed-playhead" style={{ left: 'calc(var(--ed-head) + ' + playhead * zoom + 'px)' }} aria-hidden="true" data-testid="editor-playhead" />
          {lane('overlays', 'overlay', 'overlays', 'Text and titles', timeline.overlays.map(o => (
            <div key={o.id} className={'ed-overlay' + (selected === o.id ? ' is-selected' : '')} role="button" tabIndex={0} data-testid="editor-overlay" title={o.text || OV_NAME[o.type] || 'text'} data-id={o.id} data-type={o.type}
              aria-label={(o.text || OV_NAME[o.type] || 'text') + ', text' + (selected === o.id ? ', selected' : '')} aria-pressed={selected === o.id}
              style={{ left: o.start * zoom, width: Math.max((o.end - o.start) * zoom, 8) }}
              onPointerDown={e => begin(e, o.id, 'overlay', o.start, 0, 0, o.end, 'overlays', Infinity)} onPointerMove={move} onPointerUp={end} onPointerCancel={end}
              onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(o.id); } }}>
              <span className="ed-grip is-in" data-edge="in" aria-hidden="true" />
              {label((o.end - o.start) * zoom, o.text || OV_NAME[o.type] || 'text', labelMax(o.start * zoom))}
              <span className="ed-grip is-out" data-edge="out" aria-hidden="true" />
            </div>
          )))}
          {vids.map(tr => lane(tr.id, 'video', tr.id, tr.name, tr.clips.map(c => clipBlock(c, tr)), 'editor-track-' + tr.id, muteBtn(tr)))}
          {auds.map(tr => lane(tr.id, 'audio', tr.id, tr.name, tr.clips.map(c => clipBlock(c, tr)), 'editor-track-' + tr.id, muteBtn(tr)))}
          {dlg ? lane(dlg.id, 'dialogue', dlg.id, 'Dialogue', dlg.clips.map(c => (
            <div key={c.id} className={'ed-dialogue' + (selected === c.id ? ' is-selected' : '')} role="button" tabIndex={0} data-testid="editor-dialogue-clip" data-id={c.id} aria-label={'Dialogue: ' + c.text}
              aria-pressed={selected === c.id} title={c.text} style={{ left: c.start * zoom, width: Math.max((c.end - c.start) * zoom, 8) }}
              onPointerDown={e => { if (e.button === 0) onSelect(c.id); }} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(c.id); } }}>
              {label((c.end - c.start) * zoom, c.text, labelMax(c.start * zoom))}
            </div>
          )), 'editor-track-' + dlg.id, capsBtn) : null}
          <div className="ed-row ed-add-row">
            <div className="ed-add-track" role="group" aria-label="Add a track">
              <button type="button" className="cc-btn-quiet ed-mini ed-ghost" data-testid="editor-add-video-track" onClick={() => onAddTrack('video')}>+ Video track</button>
              <button type="button" className="cc-btn-quiet ed-mini ed-ghost" data-testid="editor-add-audio-track" onClick={() => onAddTrack('audio')}>+ Audio track</button>
            </div>
          </div>
        </div>
      </div>
    </div>
    {empty ? (
      <div className="ed-tl-empty" data-testid="editor-timeline-empty">
        <strong>Your timeline is empty</strong>
        <span><span className="ed-wide-text">Use Add on a clip in the Library to place it here.</span><span className="ed-stack-text">Use Add on a clip in the Library above to place it here.</span></span>
      </div>
    ) : null}
    </div>
  );
}
