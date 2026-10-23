import { useCallback, useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react';
import { shortName } from '../lib/names';
import { engine, type EngineEvent, type GraphPayload, type Project, type Provider } from '../lib/engine';
import { Chat, type ChatHandle } from './Chat';
import { GraphTab, StoryAtomBadge } from './GraphTab';
import { VideoTab } from './VideoTab';
import { ConnectApps } from './ConnectApps';
import { ApprovalHost } from './ApprovalHost';
import { formatDuration, SECONDS_PER_TIME_POINT } from '../lib/duration';
import './studio/base.css';
import './studio/studio.css';
import './studio/room.css';
import './studio/chat.css';
import './studio/editor.cloud.css';
import './studio/local.css';

type TabItem<T extends string> = { id: T; label: string; title?: string; count?: number };
/** Cloud Studio's accessible tab row: roving tabIndex, Arrow/Home/End move focus and selection. */
function Tabs<T extends string>({ items, value, onChange, prefix, label, className, controls }: { items: TabItem<T>[]; value: T; onChange: (id: T) => void; prefix: string; label: string; className: string; controls: (id: T) => string }) {
  const row = useRef<HTMLDivElement>(null);
  const key = (e: ReactKeyboardEvent) => {
    const i = items.findIndex(x => x.id === value);
    const next = e.key === 'ArrowRight' ? (i + 1) % items.length : e.key === 'ArrowLeft' ? (i - 1 + items.length) % items.length : e.key === 'Home' ? 0 : e.key === 'End' ? items.length - 1 : -1;
    if (next < 0) return;
    e.preventDefault();
    onChange(items[next].id);
    row.current?.querySelectorAll<HTMLButtonElement>('[role=tab]')[next]?.focus();
  };
  return (
    <div ref={row} className={className} role="tablist" aria-label={label} onKeyDown={key}>
      {items.map(t => (
        <button key={t.id} type="button" role="tab" id={prefix + t.id} aria-selected={value === t.id} aria-controls={controls(t.id)} tabIndex={value === t.id ? 0 : -1} title={t.title} onClick={() => onChange(t.id)}>
          {t.label}{t.count !== undefined ? <span className="st-count">{t.count.toLocaleString('en-US')}</span> : null}
        </button>
      ))}
    </div>
  );
}
function useMobile() {
  const q = '(max-width: 760px)';
  const [m, setM] = useState(() => typeof window !== 'undefined' && window.matchMedia(q).matches);
  useEffect(() => {
    const mq = window.matchMedia(q);
    const on = () => setM(mq.matches);
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, []);
  return m;
}

/** The project: the director chat on the left, the Graph Navigator and the Video editor on the right. Design: Cloud Studio's room. */
export function Workspace({ project, providers, lastEvent }: { project: Project; providers: Provider[]; lastEvent: EngineEvent | null }) {
  const [tab, setTab] = useState<'graph' | 'video'>('graph');
  const [mview, setMview] = useState<'chat' | 'graph' | 'video'>('chat');
  const mobile = useMobile();
  const chat = useRef<ChatHandle>(null);
  const [data, setData] = useState<GraphPayload | null>(null);
  const [stage1, setStage1] = useState<{ applied: number; total: number; running: boolean; written?: number; rejected?: number }>({ applied: 0, total: 0, running: project.running?.includes('stage1') ?? false });
  const [stage2, setStage2] = useState<{ running: boolean; round?: number; last?: string }>({ running: project.running?.includes('stage2') ?? false });
  const [chatWidth, setChatWidth] = useState(() => Number(localStorage.getItem('mw.chatWidth')) || 460);
  const pending = useRef<number | null>(null);
  const [connectOpen, setConnectOpen] = useState(false);
  const [planKey, setPlanKey] = useState(0);   // bumps when the chat selection changes, so the derived Stage 1 setting is re-read

  const [sourceCount, setSourceCount] = useState(project.sources?.length ?? 0);   // scripts AND songs/clips the person added
  const load = useCallback(async () => {
    try { setData(await engine.graph(project.id)); } catch { /* shown as empty */ }
    try { setSourceCount((await engine.projects()).projects.find(p => p.id === project.id)?.sources?.length ?? 0); } catch { /* keep the last count */ }
  }, [project.id]);
  useEffect(() => { load(); }, [load]);

  // first paint and while a job runs: ask the engine what is running (jobs survive closing and reopening a project)
  const syncJobs = useCallback(() => engine.jobs(project.id).then(r => {
    const kinds = r.running.map(j => j.kind);
    setStage1(s => ({ ...s, running: kinds.includes('stage1') }));
    setStage2(s => ({ ...s, running: kinds.includes('stage2') }));
  }).catch(() => {}), [project.id]);
  useEffect(() => { syncJobs(); }, [syncJobs]);
  const anyRunning = stage1.running || stage2.running;
  useEffect(() => { if (!anyRunning) return; const t = window.setInterval(syncJobs, 5000); return () => window.clearInterval(t); }, [anyRunning, syncJobs]);

  // live: progress events and graph changes from the engine (debounced reloads keep the navigator smooth)
  useEffect(() => {
    const e = lastEvent;
    if (!e || e.project !== project.id) return;
    if (e.type === 'stage1_start') setStage1({ applied: e.total - e.remaining, total: e.total, running: true });
    if (e.type === 'stage1_progress') setStage1(s => ({ ...s, applied: e.applied, total: e.total, written: e.written, rejected: e.rejected, running: true }));
    if (e.type === 'stage1_done' || e.type === 'stage1_error' || e.type === 'stage1_cancelled') load();   // the cursor and counts come from the graph, so refresh them now
    if (e.type === 'stage1_done' || e.type === 'stage1_error' || e.type === 'stage1_cancelled') setStage1(s => ({ ...s, running: false, ...(e.applied ? { applied: e.applied } : {}) }));
    if (e.type === 'stage2_start' || e.type === 'stage2_progress') setStage2(s => ({ ...s, running: true }));
    if (e.type === 'stage2_round') setStage2(s => ({ ...s, round: e.round + 1, last: e.status }));
    if (e.type === 'stage2_done' || e.type === 'stage2_error' || e.type === 'stage2_cancelled') { setStage2({ running: false, last: e.error || e.status }); load(); }
    if (e.graph_changed && pending.current === null) pending.current = window.setTimeout(() => { pending.current = null; load(); }, 900);
  }, [lastEvent, project.id, load]);

  const total = data?.graph.timepoints.length ?? 0;
  // the current stage's cursor: extract / align (cleanup) / structure (L5) walk the time points; later stages are whole-story
  const windowed = ['extract', 'cleanup', 'l5_pass'].includes(data?.job?.stage ?? '');
  const cursor = windowed ? Math.max(0, (data?.job?.time_points?.[0] ? Number(data.job.time_points[0].replace(/\D+/g, '')) - 1 : 0)) : total;
  const progress = stage1.running ? stage1.applied : cursor;

  // The gap between the chat and the views is the resize handle (no visible splitter, as in Cloud Studio).
  const drag = (ev: React.PointerEvent) => {
    const x0 = ev.clientX, w0 = chatWidth;
    const clamp = (x: number) => Math.min(820, Math.max(320, w0 + x - x0));
    const move = (m: PointerEvent) => setChatWidth(clamp(m.clientX));
    const up = (u: PointerEvent) => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); localStorage.setItem('mw.chatWidth', String(clamp(u.clientX))); };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
  };

  const graphShown = tab === 'graph' && !(mobile && mview === 'chat');
  const videoShown = tab === 'video' && !(mobile && mview === 'chat');
  // The graph stays mounted while hidden; nudge it to re-measure when it is shown again.
  useEffect(() => {
    if (!graphShown) return;
    const f = requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
    return () => cancelAnimationFrame(f);
  }, [graphShown]);
  const panelTabs: TabItem<'graph' | 'video'>[] = [{ id: 'graph', label: 'Graph', title: 'Graph Navigator', count: data?.graph.nodes.length ?? 0 }, { id: 'video', label: 'Video', title: 'Video Editor' }];
  const roomTabs: TabItem<'chat' | 'graph' | 'video'>[] = [{ id: 'chat', label: 'Chat' }, ...panelTabs];

  return (
    <div className={'st-room ' + (mview === 'chat' ? 'is-m-chat' : 'is-m-panel')} data-testid="studio-room" style={{ ['--st-chat-w' as string]: chatWidth + 'px' }}>
      <Tabs className="st-tabs st-mtabs" label="Room view" prefix="st-mtab-" items={roomTabs} value={mview}
        controls={id => id === 'chat' ? 'st-chat' : 'st-tabpanel'} onChange={id => { setMview(id); if (id !== 'chat') setTab(id); }} />
      <Chat ref={chat} project={project} providers={providers} lastEvent={lastEvent} hasSource={Boolean(data?.graph.timepoints.length) || sourceCount > 0} onSourceAdded={load} onSelectionChanged={() => setPlanKey(k => k + 1)} />
      <div className="st-split" onPointerDown={drag} role="separator" aria-orientation="vertical" aria-label="Resize the chat" title="Drag to resize the chat" />
      <section className="st-panel" aria-label="Project views">
        <div className="st-panel-head">
          <Tabs className="st-tabs st-ptabs" label="Project view" prefix="st-tab-" items={panelTabs} value={tab} controls={() => 'st-tabpanel'} onChange={setTab} />
          <div className="st-ops">
            {total > 0 && <span className="st-est" title="1 time point = 5 s of calculated time">Est. {formatDuration(total * SECONDS_PER_TIME_POINT)} · {total.toLocaleString('en-US')} time points</span>}
            <StoryAtomBadge done={progress} total={total} stage={data?.job?.stage} running={stage1.running} />
            <PregraphControls planKey={planKey} project={project} total={total} extracted={progress} stage={data?.job?.stage} running={stage1.running} aligning={stage2.running} round={stage2.round} />
            <button type="button" className="st-icon-btn" title="Use this project from another AI app" aria-label="Use from another AI app" onClick={() => setConnectOpen(true)}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6" /><path d="M20 4l-9 9" /><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" /></svg>
            </button>
          </div>
        </div>
        <div className="st-panel-body" role="tabpanel" id="st-tabpanel" aria-labelledby={'st-tab-' + tab}>
          <div className="st-pane" hidden={!graphShown}><GraphTab data={data} /></div>
          {videoShown ? <div className="st-pane"><VideoTab project={project} lastEvent={lastEvent} onAsk={t => { if (mobile) setMview('chat'); chat.current?.ask(t); }} /></div> : null}
        </div>
      </section>
      {connectOpen && <ConnectApps project={project} onClose={() => setConnectOpen(false)} />}
      <ApprovalHost project={project} lastEvent={lastEvent} />
    </div>
  );
}

/** Stage 1 (parallel extract) and Stage 2 (cleanup to SATISFIED). Explicit buttons; the chat can also start them. */
function PregraphControls({ planKey, project, total, extracted, stage, running, aligning, round }: { planKey: number; project: Project; total: number; extracted: number; stage?: string; running: boolean; aligning: boolean; round?: number }) {
  const [busy, setBusy] = useState('');
  const [plan, setPlan] = useState<{ provider: string; model?: string; effort?: string; source: string } | null>(null);
  useEffect(() => { engine.stage1Plan(project.id).then(setPlan).catch(() => setPlan(null)); }, [project.id, planKey]);
  const planLabel = plan ? `Time points: ${shortName(plan.provider)}${plan.model ? ' ' + plan.model.replace(/^./, c => c.toUpperCase()) : ''} · ${plan.effort ?? 'default'}` : '';
  const planNote = plan ? `Time points run on ${planLabel.replace('Time points: ', '')} (${plan.source === 'chat_selection' ? "the conversation's selection, same as chat and Stage 2" : 'nothing selected yet: first connected provider at its lowest-effort default'})` : undefined;
  const run = async (which: 1 | 2) => {
    setBusy('Starting…');
    try { which === 1 ? await engine.stage1(project.id, { cap: Number(localStorage.getItem('mw.stage1Cap')) || undefined }) : await engine.stage2(project.id); }
    catch (e: any) { alert(e.message); } finally { setBusy(''); }
  };
  const cancel = async (which: 1 | 2) => { try { await (which === 1 ? engine.cancelStage1(project.id) : engine.cancelStage2(project.id)); } catch (e: any) { alert(e.message); } };
  const cancelBtn = (which: 1 | 2) => <button type="button" className="cc-btn-quiet st-op" onClick={() => cancel(which)} title="Stop this run; saved work is kept">Cancel</button>;
  if (!total) return null;
  if (running || aligning) return (   // a job is already running (possibly started before this view opened): no second start, only Cancel
    <>
      <span className="st-badge is-cyan st-op-live" role="status" title="A run is in progress; the graph updates as it goes">
        <span className="st-spin" aria-hidden="true" />{running ? `Extracting ${extracted} / ${total}` : `Aligning…${round && round > 1 ? ` (round ${round})` : ''}`}
      </span>
      {cancelBtn(running ? 1 : 2)}
    </>);
  if (stage === 'extract') return (
    <>
      {planLabel && <span className="st-est" title={planNote}>{planLabel}</span>}
      <button type="button" className="splash-button st-op" disabled={!!busy} title={planNote} onClick={() => run(1)}>
        {busy || (extracted ? `Continue extract (${extracted}/${total})` : `Extract ${total} moments`)}
      </button>
    </>);
  if (stage && stage !== 'satisfied') return (
    <button type="button" className="splash-button st-op" disabled={!!busy} onClick={() => run(2)}>
      {busy || 'Align graph (Stage 2)'}
    </button>);
  return <span className="st-badge is-mint">Graph satisfied</span>;
}
