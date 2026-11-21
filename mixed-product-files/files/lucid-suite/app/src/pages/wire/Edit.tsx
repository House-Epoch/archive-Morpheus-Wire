import { useEffect, useRef, useState, type DragEvent, type MouseEvent } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../../api';
import type { Clip, MediaItem } from '../../api/types';
import { Page } from '../../components/AppBar';
import { Icon, Loading } from '../../components/ui';
import { KIND, WIRE, useWireCrumbs } from './Wire';

const LEN = 90;
const TRACKS: Clip['track'][] = ['V2', 'V1', 'A1', 'A2'];
const tc = (t: number) => { const s = Math.floor(t), f = Math.floor((t - s) * 24), p = (n: number) => ('0' + n).slice(-2); return p(Math.floor(s / 60)) + ':' + p(s % 60) + ':' + p(f); };

export function Edit() {
  const { pid, crumbs } = useWireCrumbs('Edit');
  const [media, setMedia] = useState<MediaItem[] | null>(null);
  const [clips, setClips] = useState<Clip[] | null>(null);
  const [rev, setRev] = useState(0);
  const [zoom, setZoom] = useState(14), [head, setHead] = useState(18), [playing, setPlaying] = useState(false);
  const [tool, setTool] = useState<'sel' | 'blade'>('sel'), [snap, setSnap] = useState(true), [sel, setSel] = useState<string | null>('c2');
  const n = useRef(100), dirty = useRef(false);

  useEffect(() => { api.wire.media(pid).then(setMedia); api.wire.timeline(pid).then((t) => { setClips(t.clips); setRev(t.revision); }); }, [pid]);
  // persist edits (debounced) through the API
  useEffect(() => { if (!clips || !dirty.current) return; const t = setTimeout(async () => { dirty.current = false; setRev((await api.wire.saveTimeline(pid, clips)).revision); }, 500); return () => clearTimeout(t); }, [clips, pid]);
  const edit = (next: Clip[]) => { dirty.current = true; setClips(next); };
  const end = (clips || []).reduce((a, c) => Math.max(a, c.start + c.duration), 0);
  useEffect(() => {
    if (!playing) return;
    const t = setInterval(() => setHead((h) => { if (h + 0.05 >= Math.max(end, 1)) { setPlaying(false); return 0; } return h + 0.05; }), 50);
    return () => clearInterval(t);
  }, [playing, end]);

  if (!media || !clips) return <Page crumbs={crumbs} dark><Loading dark /></Page>;
  const med = (id: string) => media.find((m) => m.id === id)!;
  const fits = (k: MediaItem['kind'], tr: string) => (k === 'aud' ? tr[0] === 'A' : tr[0] === 'V');
  const snapT = (t: number, skip?: string) => {
    t = Math.max(0, t); if (!snap) return Math.round(t * 10) / 10;
    let best = Math.round(t * 2) / 2, d = 0.45;
    clips.forEach((c) => { if (c.id === skip) return; [c.start, c.start + c.duration].forEach((e) => { if (Math.abs(e - t) < d) { d = Math.abs(e - t); best = e; } }); });
    return best;
  };
  const drop = (tr: Clip['track'], e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    const [kind, id, off] = (e.dataTransfer.getData('text/plain') || '').split('|'), x = e.clientX - e.currentTarget.getBoundingClientRect().left;
    if (kind === 'media') { const m = med(id); if (!m || !fits(m.kind, tr)) return; const cid = 'c' + ++n.current; edit([...clips, { id: cid, mediaId: m.id, track: tr, start: snapT(x / zoom), duration: m.duration }]); setSel(cid); }
    if (kind === 'clip') { const c = clips.find((k) => k.id === id); if (!c || !fits(med(c.mediaId).kind, tr)) return; edit(clips.map((k) => (k.id === id ? { ...k, track: tr, start: snapT(x / zoom - parseFloat(off || '0'), id) } : k))); setSel(id); }
  };
  const blade = (c: Clip, e: MouseEvent<HTMLButtonElement>) => {
    const cut = Math.round(((e.clientX - e.currentTarget.getBoundingClientRect().left) / zoom) * 10) / 10;
    if (cut <= 0.2 || cut >= c.duration - 0.2) return;
    const cid = 'c' + ++n.current;
    edit(clips.flatMap((k) => (k.id !== c.id ? [k] : [{ ...k, duration: cut }, { ...k, id: cid, start: k.start + cut, duration: k.duration - cut, contradiction: false }]))); setSel(cid);
  };
  const append = (m: MediaItem) => { const tr: Clip['track'] = m.kind === 'aud' ? 'A1' : 'V1'; const e2 = clips.filter((c) => c.track === tr).reduce((a, c) => Math.max(a, c.start + c.duration), 0); const cid = 'c' + ++n.current; edit([...clips, { id: cid, mediaId: m.id, track: tr, start: e2, duration: m.duration }]); setSel(cid); };
  const at = (tr: string) => clips.find((c) => c.track === tr && head >= c.start && head < c.start + c.duration);
  const show = at('V2') || at('V1'), sm = show && med(show.mediaId), selC = clips.find((c) => c.id === sel);
  const ticks: number[] = []; for (let t = 0; t <= LEN; t += zoom < 10 ? 10 : 5) ticks.push(t);

  return (
    <Page crumbs={crumbs} dark>
      <div style={{ display: 'flex', flexWrap: 'wrap', minHeight: 400 }}>
        <aside aria-label="Media" style={{ flex: '1 1 240px', maxWidth: 280, padding: 14, display: 'flex', flexDirection: 'column', gap: 10, borderRight: '1px solid #222327' }}>
          <div className="row"><span className="eyebrow" style={{ color: '#A3A7B0', flex: 1 }}>Media</span><Link to={`/p/${pid}/wire/create`} className="ibtn" aria-label="Create media" style={{ width: 36, height: 36 }}><Icon name="plus" size={18} /></Link></div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2,minmax(0,1fr))', gap: 8, alignContent: 'start' }}>
            {media.map((m) => <button key={m.id} draggable onDragStart={(e) => { e.dataTransfer.setData('text/plain', 'media|' + m.id); e.dataTransfer.effectAllowed = 'copy'; }} onDoubleClick={() => append(m)} aria-label={m.name + '. Drag to the timeline.'}
              style={{ display: 'flex', flexDirection: 'column', gap: 6, padding: 4, border: 0, borderRadius: 12, background: 'transparent', color: '#ECEDEF', cursor: 'grab', textAlign: 'left' }}>
              <span className="thumb" style={{ background: m.tint, outline: m.kind === 'card' ? '2px dashed #7C86F0' : undefined, outlineOffset: -4 }}><span className="badge" style={{ background: KIND[m.kind].c }}>{KIND[m.kind].l}</span></span>
              <span style={{ fontWeight: 600, fontSize: 12, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{m.name}</span></button>)}
          </div>
        </aside>
        <main style={{ flex: '999 1 480px', minWidth: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 12, padding: 16, background: '#07080A' }}>
          <div style={{ position: 'relative', width: 'min(100%,720px)', aspectRatio: '16/9', borderRadius: 16, display: 'flex', alignItems: 'center', justifyContent: 'center', background: sm ? sm.tint : '#000', outline: sm?.kind === 'card' ? '2px dashed #7C86F0' : undefined, outlineOffset: -12 }}>
            <span style={{ font: "800 22px 'Plus Jakarta Sans',sans-serif", color: 'rgba(255,255,255,.95)' }}>{sm?.name}</span>
            <span style={{ position: 'absolute', left: 14, bottom: 12, font: "600 13px 'JetBrains Mono',monospace" }}>{tc(head)}</span>
            <span style={{ position: 'absolute', right: 14, bottom: 12, font: "600 12px 'JetBrains Mono',monospace", color: '#A3A7B0' }}>cut r{rev}</span>
          </div>
          <div className="row" style={{ gap: 6 }}>
            <button className="ibtn" aria-label="Start" onClick={() => setHead(0)}><Icon name="back" /></button>
            <button className="ibtn" aria-label={playing ? 'Pause' : 'Play'} onClick={() => setPlaying(!playing)} style={{ width: 56, height: 56, background: '#ECEDEF', color: '#0F1012' }}><Icon name={playing ? 'pause' : 'play'} size={22} /></button>
            <button className="ibtn" aria-label="End" onClick={() => setHead(end)}><Icon name="chev" /></button>
          </div>
        </main>
      </div>
      <div role="toolbar" aria-label="Timeline" className="row" style={{ gap: 8, padding: '8px 14px', borderTop: '1px solid #222327', borderBottom: '1px solid #222327' }}>
        <div className="seg" role="radiogroup" aria-label="Tool"><button role="radio" aria-checked={tool === 'sel'} onClick={() => setTool('sel')}>Select</button><button role="radio" aria-checked={tool === 'blade'} onClick={() => setTool('blade')}>Blade</button></div>
        <button className="btn sm" aria-pressed={snap} onClick={() => setSnap(!snap)} style={snap ? { background: '#ECEDEF', color: '#0F1012', borderColor: '#ECEDEF' } : undefined}>Snap</button>
        {selC && <div className="row" style={{ gap: 6, padding: '4px 6px 4px 14px', borderRadius: 999, background: '#18191C' }}>
          <span style={{ fontWeight: 700, fontSize: 14 }}>{med(selC.mediaId).name}</span>
          <button className="ibtn" aria-label="Shorter" onClick={() => edit(clips.map((c) => (c.id === selC.id ? { ...c, duration: Math.max(0.5, c.duration - 0.5) } : c)))} style={{ width: 32, height: 32 }}>−</button>
          <span style={{ font: "600 13px 'JetBrains Mono',monospace", minWidth: 44, textAlign: 'center' }}>{selC.duration.toFixed(1)}s</span>
          <button className="ibtn" aria-label="Longer" onClick={() => edit(clips.map((c) => (c.id === selC.id ? { ...c, duration: c.duration + 0.5 } : c)))} style={{ width: 32, height: 32 }}>+</button>
          <button className="ibtn" aria-label="Remove clip" onClick={() => { edit(clips.filter((c) => c.id !== selC.id)); setSel(null); }} style={{ width: 32, height: 32, color: '#F59B9B' }}><Icon name="x" size={16} /></button>
        </div>}
        <span className="spacer" />
        <label className="sr" htmlFor="zm">Zoom</label><input id="zm" type="range" min={6} max={40} value={zoom} onChange={(e) => setZoom(parseInt(e.target.value, 10) || 14)} style={{ width: 140 }} />
        <Link to={`/p/${pid}/wire/export`} className="btn sm c" style={{ ['--c' as any]: WIRE }}><Icon name="export" size={18} />Export</Link>
      </div>
      <div style={{ flex: 1, minHeight: 280, display: 'flex' }}>
        <div style={{ width: 72, flex: 'none', borderRight: '1px solid #222327' }}><div style={{ height: 30 }} />
          {TRACKS.map((t) => <div key={t} style={{ height: 58, display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 800, fontSize: 13, color: '#A3A7B0' }}>{t}</div>)}</div>
        <div style={{ flex: 1, minWidth: 0, overflowX: 'auto' }}>
          <div style={{ position: 'relative', width: LEN * zoom + 120, minHeight: '100%' }}>
            <button aria-label="Ruler" onClick={(e) => setHead(Math.max(0, Math.min(LEN, (e.clientX - e.currentTarget.getBoundingClientRect().left) / zoom)))} style={{ display: 'block', position: 'relative', width: '100%', height: 30, padding: 0, border: 0, background: 'transparent', cursor: 'pointer' }}>
              {ticks.map((t) => <span key={t} style={{ position: 'absolute', top: 0, left: t * zoom, height: 30, padding: '8px 0 0 5px', borderLeft: '1px solid #2C2E33', font: "600 10px 'JetBrains Mono',monospace", color: '#8D919A', pointerEvents: 'none' }}>{tc(t).slice(0, 5)}</span>)}
            </button>
            {TRACKS.map((tr) => <div key={tr} className="lane" onDragOver={(e) => e.preventDefault()} onDrop={(e) => drop(tr, e)}>
              {clips.filter((c) => c.track === tr).map((c) => { const m = med(c.mediaId), k = m.kind; return (
                <button key={c.id} draggable aria-label={m.name} className="clip"
                  onDragStart={(e) => { e.dataTransfer.setData('text/plain', 'clip|' + c.id + '|' + ((e.nativeEvent.offsetX || 0) / zoom)); e.dataTransfer.effectAllowed = 'move'; }}
                  onClick={(e) => (tool === 'blade' ? blade(c, e) : setSel(c.id))}
                  style={{ left: c.start * zoom, width: Math.max(8, c.duration * zoom - 2), cursor: tool === 'blade' ? 'crosshair' : 'grab',
                    background: k === 'card' ? '#161B33' : c.contradiction ? '#6A2A2E' : KIND[k].c, border: k === 'card' ? '2px dashed #7C86F0' : c.contradiction ? '2px solid #F06A6A' : 0, color: k === 'card' ? '#C3C8FA' : '#fff', boxShadow: c.id === sel ? '0 0 0 2px #fff' : undefined }}>
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>{m.name}</span></button>); })}
            </div>)}
            <span aria-hidden="true" style={{ position: 'absolute', top: 0, bottom: 0, left: head * zoom, width: 2, background: '#F06A6A', pointerEvents: 'none' }} />
          </div>
        </div>
      </div>
    </Page>
  );
}
