import { useEffect, useMemo, useRef, useState, type MouseEvent } from 'react';
import { ChevronLeft, ChevronRight, Download, FolderOpen, Play, Plus } from 'lucide-react';
import { useMorpheusStore } from '../../store';
import type { SelectedItem, StudioEntity, StudioMoment, StudioView } from '../../types';
import { useStageRun } from '../../lib/stageRun';
import { clock, momentSeconds, timelineMoments } from './studioMedia';
import { ProjectTab } from './ProjectGraph';
import { CoverArtTab } from './CoverArtTab';
import './showcase.css';

type Tab = 'project' | 'world' | 'media' | 'video';
type Filter = 'all' | 'cast' | 'locations' | 'props';

/** Shift-click any media to point the director at it. */
function usePointing() {
  const selected = useMorpheusStore((s) => s.selectedItems);
  const toggle = useMorpheusStore((s) => s.toggleItemSelection);
  const list = Array.isArray(selected) ? selected : [];
  return {
    ring: (id: string) => (list.some((i) => i.id === id) ? ' is-pointed' : ''),
    point: (item: SelectedItem) => (e: MouseEvent) => { if (e.shiftKey) { e.preventDefault(); toggle(item, true); } },
  };
}

/** Peaks of an audio file, decoded in the browser, normalised to 0–1. */
function useWaveform(url: string | null | undefined, bars: number): number[] | null {
  const [peaks, setPeaks] = useState<number[] | null>(null);
  useEffect(() => {
    if (!url) return;
    let cancelled = false;
    const context = new AudioContext();
    fetch(url).then((r) => r.arrayBuffer()).then((data) => context.decodeAudioData(data)).then((audio) => {
      const channel = audio.getChannelData(0);
      const step = Math.max(1, Math.floor(channel.length / bars));
      const raw = Array.from({ length: bars }, (_, i) => {
        let peak = 0;
        for (let j = i * step; j < Math.min(channel.length, (i + 1) * step); j += 16) peak = Math.max(peak, Math.abs(channel[j]));
        return peak;
      });
      const top = Math.max(...raw, 0.0001);
      if (!cancelled) setPeaks(raw.map((v) => v / top));
    }).catch(() => undefined).finally(() => { void context.close(); });
    return () => { cancelled = true; };
  }, [url, bars]);
  return url ? peaks : null;
}

function Waveform({ url, bars, tone, label, height = 28 }: { url: string | null; bars: number; tone: 'amber' | 'violet' | 'cyan'; label: string; height?: number }) {
  const peaks = useWaveform(url, bars);
  return (
    <div className={`sc-wave is-${tone}`} role="img" aria-label={label} style={{ height: height + 8 }}>
      {(peaks ?? Array.from({ length: bars }, () => 0.08)).map((v, i) => (
        <span key={i} style={{ height: Math.max(3, Math.round(v * height)) }} />
      ))}
    </div>
  );
}

function Shimmer({ ratio, label }: { ratio: string; label?: string }) {
  return <div className="sc-shim" style={{ aspectRatio: ratio }}>{label}</div>;
}

// ---------------------------------------------------------------------------

function EntityCard({ entity, type, ratio, note }: { entity: StudioEntity; type: SelectedItem['type']; ratio: string; note: string }) {
  const { ring, point } = usePointing();
  // The base plate first, then each state or mode; the chevrons and thumbnails choose which one fills the card.
  const frames = [{ id: entity.id, name: entity.name, imageUrl: entity.imageUrl }, ...(entity.variants ?? [])];
  // A character's base plate is a technical identity reference; the card opens on them dressed for
  // the story (their first rendered wardrobe state) when there is one.
  const dressed = type === 'cast' ? frames.findIndex((f, i) => i > 0 && f.id.startsWith('state_') && f.imageUrl) : -1;
  const [shown, setShown] = useState(dressed > 0 ? dressed : 0);
  const at = Math.min(shown, frames.length - 1);
  const frame = frames[at];
  const step = (by: number) => () => setShown((at + by + frames.length) % frames.length);
  return (
    <div className={`sc-entity${ring(frame.id)}`}>
      <span className="sc-entity-media">
        <button type="button" className="sc-entity-hit" onClick={point({ type, id: frame.id, name: frame.name })}
          title="Shift-click to point the director at this">
          {frame.imageUrl ? <img src={frame.imageUrl} alt={frame.name} style={{ aspectRatio: ratio }} /> : <Shimmer ratio={ratio} label="Not rendered yet" />}
        </button>
        {entity.source && at === 0 ? <span className={`sc-badge${entity.source === 'Your photo' ? ' is-yours' : ''}`}>{entity.source}</span> : null}
        {frames.length > 1 ? (
          <>
            <button type="button" className="sc-entity-step is-prev" onClick={step(-1)} aria-label={`Previous image of ${entity.name}`}><ChevronLeft size={16} aria-hidden="true" /></button>
            <button type="button" className="sc-entity-step is-next" onClick={step(1)} aria-label={`Next image of ${entity.name}`}><ChevronRight size={16} aria-hidden="true" /></button>
            <span className="sc-entity-count sc-mono">{at + 1}/{frames.length}</span>
          </>
        ) : null}
      </span>
      <span className="sc-entity-text"><b>{entity.name}</b><span>{at ? frame.name : note}</span></span>
      {frames.length > 1 ? (
        <span className="sc-variants" role="group" aria-label={`Images of ${entity.name}`}>
          {frames.map((v, i) => (
            <button key={v.id} type="button" className={`sc-variant${i === at ? ' is-on' : ''}`} title={i ? v.name : `${v.name} — base`}
              aria-pressed={i === at} onClick={(e) => { point({ type, id: v.id, name: v.name })(e); if (!e.shiftKey) setShown(i); }}>
              {v.imageUrl ? <img src={v.imageUrl} alt={v.name} /> : <span className="sc-variant-none" aria-label={`${v.name}, not rendered yet`} />}
            </button>
          ))}
        </span>
      ) : null}
    </div>
  );
}

const inMoments = (e: StudioEntity) => (e.moments.length ? `Moments ${e.moments.slice(0, 4).join(', ')}${e.moments.length > 4 ? '…' : ''}` : 'Not in the story yet');

function WorldTab({ studio, onAdd }: { studio: StudioView; onAdd: () => void }) {
  const [filter, setFilter] = useState<Filter>('all');
  const groups: { id: Filter; label: string; items: StudioEntity[] }[] = [
    { id: 'cast', label: 'Cast', items: studio.cast },
    { id: 'locations', label: 'Locations', items: studio.locations },
    { id: 'props', label: 'Props', items: studio.props },
  ];
  const total = groups.reduce((n, g) => n + g.items.length, 0);
  const moodboard = studio.brief.moodboardUrl;
  if (!total && !moodboard) return <p className="sc-empty">Cast, locations and props appear here once the director builds the world.</p>;
  return (
    <div className="sc-stack">
      <div className="sc-toolbar">
        <div className="sc-pills" role="group" aria-label="Show">
          {[{ id: 'all' as Filter, label: 'All', n: total }, ...groups.map((g) => ({ id: g.id, label: g.label, n: g.items.length }))].map((f) => (
            <button key={f.id} type="button" aria-pressed={filter === f.id} className={filter === f.id ? 'is-on' : ''} onClick={() => setFilter(f.id)}>
              {f.label} <span>{f.n}</span>
            </button>
          ))}
        </div>
        <button type="button" className="sc-btn" onClick={onAdd}><Plus size={14} aria-hidden="true" />Add reference</button>
      </div>
      {moodboard && filter === 'all' ? (
        <section className="sc-group">
          <h2 className="sc-eyebrow">Style</h2>
          <figure className="sc-moodboard"><img src={moodboard} alt="Style reference moodboard" /></figure>
        </section>
      ) : null}
      {groups.filter((g) => g.items.length && (filter === 'all' || filter === g.id)).map((g) => (
        <section key={g.id} className="sc-group">
          <h2 className="sc-eyebrow">{g.label}</h2>
          <div className={g.id === 'locations' ? 'sc-grid-3' : 'sc-grid-4'}>
            {g.items.map((e) => (
              <EntityCard key={e.id} entity={e} type={g.id === 'cast' ? 'cast' : g.id === 'locations' ? 'location' : 'prop'}
                ratio={g.id === 'cast' ? '3 / 4' : g.id === 'locations' ? '16 / 9' : '1 / 1'}
                note={g.id === 'cast' ? (e.description.split(/[.;]/)[0] || inMoments(e)) : inMoments(e)} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------

function MediaTab({ studio }: { studio: StudioView }) {
  const { ring, point } = usePointing();
  const pages = studio.comicPages ?? [];
  const [sub, setSub] = useState<'storyboard' | 'comics' | 'cover'>('storyboard');
  const view = sub === 'cover' || pages.length ? sub : 'storyboard';
  const moments = timelineMoments(studio);
  const seconds = momentSeconds(studio, moments);
  // Consecutive moments in one place form a group.
  const groups: { place: string; start: number; end: number; items: { m: StudioMoment; t: number }[] }[] = [];
  let at = 0;
  moments.forEach((m, i) => {
    const place = studio.locations.find((l) => l.id === m.locationIds[0])?.name ?? 'Unplaced';
    const last = groups[groups.length - 1];
    if (last && last.place === place) { last.items.push({ m, t: at }); last.end = at + seconds[i]; }
    else groups.push({ place, start: at, end: at + seconds[i], items: [{ m, t: at }] });
    at += seconds[i];
  });
  return (
    <div className="sc-stack">
      <div className="sc-segment" role="tablist" aria-label="Media type">
        <button type="button" role="tab" aria-selected={view === 'storyboard'} className={view === 'storyboard' ? 'is-on' : ''} onClick={() => setSub('storyboard')}>Storyboard</button>
        <button type="button" role="tab" aria-selected={view === 'comics'} disabled={!pages.length} title={pages.length ? '' : 'No comic pages yet'}
          className={view === 'comics' ? 'is-on' : ''} onClick={() => setSub('comics')}>Comics</button>
        <button type="button" role="tab" aria-selected={view === 'cover'} className={view === 'cover' ? 'is-on' : ''} onClick={() => setSub('cover')}
          data-testid="media-tab-cover">Cover art</button>
      </div>
      {view === 'cover' ? <CoverArtTab studio={studio} /> : view === 'comics' ? (
        <div className="sc-grid-4">
          {pages.map((p) => (
            <figure key={p.id} className="sc-page"><img src={p.imageUrl} alt={`Page ${p.number}`} /><figcaption>Page {p.number}</figcaption></figure>
          ))}
        </div>
      ) : studio.boards?.length ? <Boards studio={studio} /> : !moments.length ? <p className="sc-empty">Frames appear here once the director boards the story.</p> : groups.map((g, gi) => {
        const done = g.items.every(({ m }) => m.frameUrl);
        const some = g.items.some(({ m }) => m.frameUrl);
        return (
          <section key={gi} className="sc-group">
            <div className="sc-group-head">
              <h2>{g.place}</h2>
              <span className="sc-mono sc-faint">{clock(g.start)}–{clock(g.end)}</span>
              <span className={`sc-tag ${done ? 'is-good' : some ? 'is-accent' : ''}`}>{done ? 'Rendered' : some ? 'Rendering' : 'Boarding'}</span>
            </div>
            <div className="sc-grid-3">
              {g.items.map(({ m, t }) => {
                const id = `frame:${m.id}`;
                return (
                  <div key={m.id} className="sc-frame">
                    {m.frameUrl ? (
                      <button type="button" className={`sc-frame-img${ring(id)}`} onClick={point({ type: 'storyboard', id, name: `Frame ${m.seq}` })} title="Shift-click to point the director at this">
                        <img src={m.frameUrl} alt={`Frame ${m.seq}`} />
                      </button>
                    ) : <Shimmer ratio="16 / 9" />}
                    <div className="sc-frame-cap"><span className="sc-mono sc-faint">{clock(t)}</span><span>{m.line}</span></div>
                  </div>
                );
              })}
            </div>
          </section>
        );
      })}
    </div>
  );
}

/** Each Director Board, then the six storyboard cells cut from it. */
function Boards({ studio }: { studio: StudioView }) {
  const { ring, point } = usePointing();
  const boards = studio.boards ?? [];
  const starts = boards.map((_, i) => boards.slice(0, i).reduce((t, b) => t + b.durationSec, 0));
  return (
    <>
      {boards.map((b, bi) => {
        const id = `board:${b.id}`;
        return (
          <section key={b.id} className="sc-group" data-testid="director-board">
            <div className="sc-group-head">
              <h2>Board {String(b.index).padStart(2, '0')} · {b.place}</h2>
              <span className="sc-mono sc-faint">{clock(starts[bi])}–{clock(starts[bi] + b.durationSec)}</span>
              <span className={`sc-tag ${b.clipUrl ? 'is-good' : b.imageUrl ? 'is-accent' : ''}`}>{b.clipUrl ? 'Clip ready' : b.imageUrl ? 'Boarded' : 'Boarding'}</span>
            </div>
            {b.imageUrl ? (
              <button type="button" className={`sc-board${ring(id)}`} onClick={point({ type: 'storyboard', id, name: `Board ${b.index}` })}
                title="Shift-click to point the director at this board">
                <img src={b.imageUrl} alt={`Director Board ${b.index}`} />
              </button>
            ) : <Shimmer ratio="16 / 9" label="Board not rendered yet" />}
            <div className="sc-grid-3">
              {b.cells.map((c) => {
                const cellId = `frame:${b.id}:${c.shot}`;
                return (
                  <div key={c.shot} className="sc-frame">
                    {c.url ? (
                      <button type="button" className={`sc-frame-img${ring(cellId)}`} onClick={point({ type: 'storyboard', id: cellId, name: `${b.id} ${c.shot}` })}>
                        <img src={c.url} alt={`${c.shot}`} />
                      </button>
                    ) : <Shimmer ratio="16 / 9" />}
                    <div className="sc-frame-cap"><span className="sc-mono sc-faint">{c.shot} · {clock(starts[bi] + c.start)}</span><span>{c.action}</span></div>
                  </div>
                );
              })}
            </div>
          </section>
        );
      })}
    </>
  );
}

// ---------------------------------------------------------------------------

function VideoTab({ studio, onReveal }: { studio: StudioView; onReveal: (url: string) => void }) {
  const { ring, point } = usePointing();
  const running = useStageRun();
  const moments = timelineMoments(studio);
  const seconds = momentSeconds(studio, moments);
  const total = seconds.reduce((a, b) => a + b, 0) || 1;
  const starts = seconds.map((_, i) => seconds.slice(0, i).reduce((a, b) => a + b, 0));
  const finalCut = studio.finalCut?.url ?? null;
  const firstClip = moments.findIndex((m) => m.clipUrl);
  // What plays: the final cut, or one clip at a time from the timeline.
  // A board's clip is shared by its moments: `seek` is where a moment starts inside it.
  const [source, setSource] = useState<{ url: string; offset: number; seek: number } | null>(null);
  const at = (i: number) => ({ url: moments[i].clipUrl!, offset: starts[i] - (moments[i].clipStart ?? 0), seek: moments[i].clipStart ?? 0 });
  const playing = source ?? (finalCut ? { url: finalCut, offset: 0, seek: 0 } : firstClip >= 0 ? at(firstClip) : null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const [time, setTime] = useState(0);
  const poster = moments.find((m) => m.frameUrl)?.frameUrl ?? undefined;
  const firstPending = moments.findIndex((m) => !m.clipUrl);
  const dialogue = moments.flatMap((m, i) => m.dialogue.map((d, j) => ({ key: `${m.id}-${j}`, who: d.speaker, line: d.text, x: starts[i] + (seconds[i] * j) / Math.max(1, m.dialogue.length), w: seconds[i] / Math.max(1, m.dialogue.length) })));
  const lanes = studio.audio.filter((t) => t.url);
  const ticks = Array.from({ length: 7 }, (_, i) => (total * i) / 6);
  const head = Math.min(1, (playing ? playing.offset + time : 0) / total);

  const playClip = (i: number) => {
    if (!moments[i].clipUrl) return;
    const next = at(i);
    setSource(next);
    setTime(next.seek);
    window.setTimeout(() => {
      const video = videoRef.current;
      if (!video) return;
      if (video.readyState > 0) video.currentTime = next.seek;
      void video.play().catch(() => undefined);
    }, 0);
  };

  if (!moments.length) return <p className="sc-empty">The cut appears here once clips render.</p>;
  return (
    <div className="sc-stack">
      <div className="sc-player">
        {playing ? (
          <video ref={videoRef} key={playing.url} src={playing.url} poster={poster} controls preload="metadata"
            onLoadedMetadata={(e) => { if (playing.seek) e.currentTarget.currentTime = playing.seek; }}
            onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
            onEnded={() => {
              if (!source || finalCut) return;
              const last = moments.map((m) => m.clipUrl).lastIndexOf(source.url);
              const next = moments.findIndex((m, i) => i > last && m.clipUrl && m.clipUrl !== source.url);
              if (next >= 0) playClip(next);
            }} />
        ) : (
          <div className="sc-player-empty">
            {poster ? <img src={poster} alt="" /> : null}
            <span><Play size={22} aria-hidden="true" />No clips yet</span>
          </div>
        )}
        <div className="sc-player-bar">
          <span className="sc-mono">{clock(playing ? playing.offset + time : 0)} / {clock(total)}</span>
          <span className="sc-faint">{finalCut && !source ? 'Final cut' : source ? 'Clip' : ''}</span>
          <span style={{ flex: 1 }} />
          {finalCut ? <button type="button" className="sc-btn is-glass" onClick={() => onReveal(finalCut)}><Download size={13} aria-hidden="true" />Export</button> : null}
          {source && finalCut ? <button type="button" className="sc-btn is-glass" onClick={() => setSource(null)}>Final cut</button> : null}
        </div>
      </div>

      <section className="sc-card sc-tracks">
        <div className="sc-track"><span /><div className="sc-ticks sc-mono">{ticks.map((t, i) => <span key={i}>{clock(t)}</span>)}</div></div>
        <div className="sc-track-body">
          <div className="sc-track">
            <span className="sc-track-id is-v">V1</span>
            <div className="sc-clips">
              {moments.map((m, i) => {
                const state = m.clipUrl ? 'ready' : running === 'video' && i === firstPending ? 'rendering' : m.frameUrl ? 'waiting' : 'none';
                const id = `clip:${m.id}`;
                return (
                  <button key={m.id} type="button" style={{ width: `${(seconds[i] / total) * 100}%` }}
                    className={`sc-clip is-${state}${state === 'rendering' ? ' sc-stripe' : ''}${ring(id)}`}
                    title={`${m.line}${m.clipUrl ? ' — click to play, shift-click to point at it' : ''}`}
                    onClick={(e) => { if (e.shiftKey) point({ type: 'frame', id, name: `Clip ${m.seq}` })(e); else playClip(i); }}>
                    {m.frameUrl ? <img src={m.frameUrl} alt="" /> : null}
                    <span className="sc-mono">{i + 1}</span>
                  </button>
                );
              })}
            </div>
          </div>
          {dialogue.length ? (
            <div className="sc-track">
              <span className="sc-track-id">D1</span>
              <div className="sc-dialogue">
                {dialogue.map((d) => <span key={d.key} title={d.line} style={{ left: `${(d.x / total) * 100}%`, width: `${(d.w / total) * 100}%` }}>{d.who}</span>)}
              </div>
            </div>
          ) : null}
          {lanes.map((t) => (
            <div key={t.id} className="sc-track">
              <span className={`sc-track-id ${t.id === 'A1' ? 'is-a' : 'is-vo'}`}>{t.id}</span>
              <div className="sc-lane">
                <div style={{ marginLeft: `${((t.offsetSec ?? 0) / total) * 100}%`, width: `${Math.min(1, (t.durationSec ?? total) / total) * 100}%` }}>
                  <Waveform url={t.url} bars={110} tone={t.id === 'A1' ? 'amber' : 'violet'} label={`${t.name} waveform`} height={24} />
                </div>
              </div>
            </div>
          ))}
          <span className="sc-playhead" aria-hidden="true" style={{ left: `calc(38px + (100% - 38px) * ${head})` }} />
        </div>
      </section>
    </div>
  );
}

// ---------------------------------------------------------------------------

export function Showcase({ onAddReference }: { onAddReference?: () => void }) {
  const studio = useMorpheusStore((s) => s.studio);
  const [tab, setTab] = useState<Tab>('project');
  const counts = useMemo(() => studio ? {
    world: studio.cast.length + studio.locations.length + studio.props.length,
    media: studio.boards?.length ? studio.boards.length : studio.moments.filter((m) => m.frameUrl).length,
    video: studio.moments.filter((m) => m.clipUrl).length + (studio.finalCut ? 1 : 0),
  } : { world: 0, media: 0, video: 0 }, [studio]);
  const reveal = (url: string) => {
    const rel = decodeURIComponent(url.split('/file/')[1]?.split('?')[0] ?? '');
    const dir = useMorpheusStore.getState().currentProject?.localPath;
    if (rel && dir) void window.electronAPI?.openInExplorer(`${dir}/${rel}`);
  };
  const tabs: { id: Tab; label: string; count?: number }[] = [
    { id: 'project', label: 'Project' }, { id: 'world', label: 'World', count: counts.world },
    { id: 'media', label: 'Media', count: counts.media }, { id: 'video', label: 'Video', count: counts.video },
  ];
  return (
    <section className="sc" aria-label="Project showcase" data-testid="showcase">
      <div className="sc-tabs" role="tablist" aria-label="Showcase">
        {tabs.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} className={tab === t.id ? 'is-on' : ''}
            onClick={() => setTab(t.id)} data-testid={`showcase-tab-${t.id}`}>
            {t.label}{t.count ? <span className="sc-count">{t.count}</span> : null}
          </button>
        ))}
      </div>
      <div className={`sc-scroll${tab === 'project' ? ' is-fill' : ''}`}>
        {!studio ? <p className="sc-empty"><FolderOpen size={16} aria-hidden="true" /> Reading the project…</p>
          : tab === 'project' ? <ProjectTab studio={studio} />
          : tab === 'world' ? <WorldTab studio={studio} onAdd={() => onAddReference?.()} />
          : tab === 'media' ? <MediaTab studio={studio} />
          : <VideoTab studio={studio} onReveal={reveal} />}
      </div>
    </section>
  );
}
