import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, useLoad } from '../../api';
import type { ExportInput, Job, MediaItem } from '../../api/types';
import { Page, type Crumb } from '../../components/AppBar';
import { SpatialViewport } from '../../components/SpatialViewport';
import { Avatar, Icon, Loading, type IconName } from '../../components/ui';
import { useProjectCrumb } from '../shell/Shell';

export const WIRE = '#08806F';
export const KIND = { img: { c: '#3A6EA5', l: 'IMG' }, vid: { c: '#16806F', l: 'VID' }, aud: { c: '#6E45D0', l: 'AUD' }, card: { c: '#4F5BD5', l: 'STORY' } } as const;
export function useWireCrumbs(label?: string) {
  const { pid, crumb } = useProjectCrumb();
  const c: Crumb[] = [crumb, label ? { label: 'Morpheus Wire', to: `/p/${pid}/wire`, surface: 'wire' } : { label: 'Morpheus Wire', surface: 'wire' }];
  return { pid, crumbs: label ? c.concat({ label }) : c };
}

export function WireHome() {
  const { pid, crumbs } = useWireCrumbs();
  const t = (to: string, icon: IconName, name: string) => <Link to={`/p/${pid}/wire/${to}`} className="tile" style={{ ['--c' as any]: WIRE, minHeight: 220 }}><span className="mark"><Icon name={icon} size={28} /></span><span className="tile-t">{name}</span></Link>;
  return (
    <Page crumbs={crumbs}>
      <main className="wrap"><h1 className="h1">Pilot cut</h1>
        <div className="tiles">{t('create', 'image', 'Create')}{t('stage', 'cube', 'Stage')}{t('edit', 'film', 'Edit')}{t('export', 'export', 'Export')}</div>
      </main>
    </Page>
  );
}

export function Create() {
  const { pid, crumbs } = useWireCrumbs('Create');
  const [items, setItems] = useState<MediaItem[] | null>(null);
  const [f, setF] = useState<'all' | 'img' | 'vid'>('all'), [sel, setSel] = useState('m3');
  const [prompt, setPrompt] = useState('Ines’s hand closes over the ledger key in the open drawer. Lamp light.');
  const [msgs, setMsgs] = useState([{ me: true, text: 'Make the key shot feel stolen.' }, { me: false, text: 'Low angle, tight on the brass. Using Shot B.' }]);
  const [ask, setAsk] = useState('');
  useEffect(() => { api.wire.media(pid).then(setItems); }, [pid]);
  useEffect(() => {
    const busy = items?.filter((m) => m.progress !== undefined) || [];
    if (!busy.length) return;
    const t = setTimeout(async () => { const upd = await Promise.all(busy.map((m) => api.wire.job(pid, m.id))); setItems((cur) => cur && cur.map((m) => upd.find((u) => u.id === m.id) || m)); }, 300);
    return () => clearTimeout(t);
  }, [items, pid]);
  const gen = async (kind: 'img' | 'vid') => { const m = await api.wire.generate(pid, { kind, prompt, references: ['ines', 'key', 'shot-b'] }); setItems((c) => [m, ...(c || [])]); setSel(m.id); };
  const cur = items?.find((m) => m.id === sel) || items?.[0];
  return (
    <Page crumbs={crumbs}>
      <div className="cols">
        <aside aria-label="Media" style={{ flex: '1 1 260px', maxWidth: 300, display: 'flex', flexDirection: 'column', gap: 12, padding: '20px 16px' }}>
          <div className="seg" role="tablist" style={{ alignSelf: 'flex-start' }}>{([['all', 'All'], ['img', 'Images'], ['vid', 'Video']] as const).map(([k, l]) => <button key={k} role="tab" aria-selected={f === k} onClick={() => setF(k)}>{l}</button>)}</div>
          {!items ? <Loading /> : <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2,minmax(0,1fr))', gap: 10, alignContent: 'start' }}>
            {items.filter((m) => (f === 'all' ? m.kind !== 'aud' : m.kind === f)).map((m) => (
              <button key={m.id} onClick={() => setSel(m.id)} aria-label={m.name} style={{ display: 'flex', flexDirection: 'column', gap: 6, padding: 6, borderRadius: 16, cursor: 'pointer', color: '#17181B', background: m.id === sel ? '#fff' : 'transparent', border: `2px solid ${m.id === sel ? WIRE : 'transparent'}` }}>
                <span className="thumb" style={{ background: m.tint, outline: m.kind === 'card' ? '2px dashed #7C86F0' : undefined, outlineOffset: -4 }}>
                  <span className="badge" style={{ background: KIND[m.kind].c }}>{KIND[m.kind].l}</span>
                  {m.progress !== undefined && <span style={{ position: 'absolute', inset: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 800, fontSize: 12, color: '#fff', background: 'rgba(0,0,0,.45)' }}>{Math.round(m.progress * 100)}%</span>}
                </span>
                <span style={{ fontWeight: 600, fontSize: 13, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', textAlign: 'left' }}>{m.name}</span>
              </button>))}
          </div>}
        </aside>
        <main style={{ flex: '999 1 520px', minWidth: 0, display: 'flex', flexDirection: 'column', gap: 16, padding: 20 }}>
          <div style={{ width: '100%', aspectRatio: '16/9', maxHeight: 520, borderRadius: 24, display: 'flex', alignItems: 'center', justifyContent: 'center', background: cur?.tint || '#222' }}><span style={{ font: "800 26px 'Plus Jakarta Sans',sans-serif", color: 'rgba(255,255,255,.95)' }}>{cur?.name}</span></div>
          <div className="panel" style={{ padding: 18, display: 'flex', flexDirection: 'column', gap: 14 }}>
            <label className="sr" htmlFor="pr">Prompt</label>
            <textarea className="input" id="pr" rows={2} value={prompt} onChange={(e) => setPrompt(e.target.value)} style={{ font: "400 18px/1.5 'Literata',serif", resize: 'none' }} />
            <div className="row" style={{ gap: 8 }}>
              {([['Ines Varro', '#4F5BD5'], ['Ledger Key', '#946A10'], ['Shot B', WIRE]] as const).map(([n, c]) => <span key={n} className="pill" style={{ background: '#ECEAE3', height: 36, padding: '0 12px 0 4px' }}><Avatar name={n} color={c} size={28} />{n}</span>)}
              <span className="spacer" />
              <button className="btn sm" onClick={() => gen('img')}><Icon name="image" size={18} />Image</button>
              <button className="btn sm c" style={{ ['--c' as any]: WIRE }} onClick={() => gen('vid')}><Icon name="play" size={18} />Video</button>
            </div>
          </div>
        </main>
        <aside aria-label="Morpheus" className="agent">
          <div className="agent-head"><span className="mark" style={{ ['--c' as any]: WIRE, width: 38, height: 38, borderRadius: 12 }}><Icon name="wire" size={18} /></span><strong style={{ fontSize: 18 }}>Morpheus</strong></div>
          <div className="agent-feed">
            {msgs.map((m, i) => <div key={i} className={'bubble ' + (m.me ? 'me' : 'them')} style={m.me ? { background: WIRE } : undefined}>{m.text}</div>)}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, padding: '14px 16px', borderRadius: 18, background: '#F5F1FE' }}>
              <span className="row" style={{ gap: 8, fontWeight: 800, color: '#4A2BA0' }}><Icon name="diamond" size={16} />Lower Shot B 40 cm</span>
              <div className="row" style={{ gap: 6 }}><button className="btn sm p">Accept</button><Link to={`/p/${pid}/wire/stage`} className="btn sm">Show</Link></div>
            </div>
          </div>
          <form className="row agent-foot" style={{ flexDirection: 'row', flexWrap: 'nowrap', gap: 8 }} onSubmit={(e) => { e.preventDefault(); if (ask.trim()) { setMsgs([...msgs, { me: true, text: ask.trim() }, { me: false, text: 'Drafting a prompt from the approved staging.' }]); setAsk(''); } }}>
            <label className="sr" htmlFor="mq">Ask Morpheus</label><input className="input" id="mq" placeholder="Ask Morpheus" value={ask} onChange={(e) => setAsk(e.target.value)} style={{ height: 50 }} />
            <button className="ibtn" aria-label="Send" style={{ width: 50, height: 50, background: WIRE, color: '#fff' }}><Icon name="send" /></button>
          </form>
        </aside>
      </div>
    </Page>
  );
}

export function Stage() {
  const { pid, crumbs } = useWireCrumbs('Stage');
  const [cards, reload] = useLoad(() => api.wire.stageCards(pid), [pid]);
  const [sel, setSel] = useState('st-3');
  const DOT = { approved: '#2DB59E', stale: '#F06A6A', staging: '#A3A7B0', none: '#4A4D55' } as const;
  return (
    <Page crumbs={crumbs} dark>
      <div className="cols">
        <nav aria-label="Scenes" style={{ flex: '1 1 210px', maxWidth: 240, padding: '16px 12px', display: 'flex', flexDirection: 'column', gap: 6, borderRight: '1px solid #222327' }}>
          {cards?.map((c) => <button key={c.id} onClick={() => setSel(c.id)} style={{ display: 'flex', alignItems: 'center', gap: 10, width: '100%', minHeight: 48, padding: '0 14px', border: 0, borderRadius: 14, cursor: 'pointer', textAlign: 'left', font: "700 14px 'Plus Jakarta Sans',sans-serif", background: sel === c.id ? '#222327' : 'transparent', color: sel === c.id ? '#fff' : '#A3A7B0' }}>
            <span style={{ width: 10, height: 10, borderRadius: 99, flex: 'none', background: DOT[c.status] }} />{c.name}</button>)}
        </nav>
        <div style={{ flex: '999 1 640px', minWidth: 0 }}>
          <SpatialViewport mode="stage" height="calc(100vh - 69px)" onEvent={async (ev) => { if (ev.kind === 'approved') { await api.spatial.approveStaging(pid, { sceneId: sel, cameraId: ev.camera, digest: ev.digest, png: ev.png.slice(0, 64) }); reload(); } }} />
        </div>
      </div>
    </Page>
  );
}

const FORMATS: { id: ExportInput['format']; label: string; icon: string }[] = [{ id: 'mp4', label: 'MP4', icon: 'M7 4l13 8-13 8V4z' }, { id: 'pdf', label: 'PDF', icon: 'M6 3h9l4 4v14H6zM14 3v5h5' }, { id: 'png', label: 'PNG', icon: 'M3 4h18v16H3zM21 17l-6-6-9 9' }];
export function Export() {
  const { pid, crumbs } = useWireCrumbs('Export');
  const [fmt, setFmt] = useState<ExportInput['format']>('mp4'), [size, setSize] = useState<ExportInput['size']>('1920x1080');
  const [job, setJob] = useState<Job | null>(null);
  useEffect(() => {
    if (!job || job.state !== 'running') return;
    const t = setTimeout(async () => setJob(await api.wire.exportStatus(pid, job.id)), 150);
    return () => clearTimeout(t);
  }, [job, pid]);
  return (
    <Page crumbs={crumbs}>
      <main className="wrap narrow">
        <h1 className="h1">Export</h1>
        <div role="radiogroup" aria-label="Format" style={{ display: 'grid', gridTemplateColumns: 'repeat(3,minmax(0,1fr))', gap: 12 }}>
          {FORMATS.map((f) => <button key={f.id} role="radio" aria-checked={fmt === f.id} onClick={() => { setFmt(f.id); setJob(null); }} className="tile" style={{ minHeight: 170, border: fmt === f.id ? '2.5px solid #17181B' : undefined }}>
            <span className="mark" style={{ background: '#DEF3EF', color: WIRE, width: 48, height: 48, borderRadius: 14 }}><svg className="ic" viewBox="0 0 24 24" style={{ width: 24, height: 24 }}><path d={f.icon} /></svg></span><span className="tile-t" style={{ fontSize: 22 }}>{f.label}</span></button>)}
        </div>
        <div className="field"><label className="label" htmlFor="rs">Size</label><select className="input" id="rs" value={size} onChange={(e) => setSize(e.target.value as ExportInput['size'])}><option value="1920x1080">1920 × 1080</option><option value="3840x2160">3840 × 2160</option><option value="1280x720">1280 × 720</option></select></div>
        {job && <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
          <div style={{ height: 10, borderRadius: 5, background: '#E2E0D9' }}><div style={{ height: 10, borderRadius: 5, background: WIRE, width: `${job.progress * 100}%` }} /></div>
          <span style={{ fontWeight: 700 }}>{job.state === 'done' ? 'Saved ' + job.label : 'Rendering ' + Math.round(job.progress * 100) + '%'}</span></div>}
        <div className="row"><Link to={`/p/${pid}/wire/edit`} className="btn">Back to edit</Link><button className="btn c" style={{ ['--c' as any]: WIRE }} onClick={async () => setJob(await api.wire.exportCut(pid, { format: fmt, size }))}><Icon name="export" />Export {FORMATS.find((x) => x.id === fmt)!.label}</button></div>
      </main>
    </Page>
  );
}
