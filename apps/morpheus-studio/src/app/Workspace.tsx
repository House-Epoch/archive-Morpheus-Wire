import { useCallback, useEffect, useRef, useState } from 'react';
import { shortName } from '../lib/names';
import { engine, type EngineEvent, type GraphPayload, type Project, type Provider } from '../lib/engine';
import { Chat } from './Chat';
import { GraphTab, StoryAtomBadge } from './GraphTab';
import { VideoTab } from './VideoTab';
import { ConnectApps } from './ConnectApps';
import { ApprovalHost } from './ApprovalHost';
import { formatDuration, SECONDS_PER_TIME_POINT } from '../lib/duration';

/** The project: the director chat on the left, the Graph Navigator and the Video editor on the right. */
export function Workspace({ project, providers, lastEvent }: { project: Project; providers: Provider[]; lastEvent: EngineEvent | null }) {
  const [tab, setTab] = useState<'graph' | 'video'>('graph');
  const [data, setData] = useState<GraphPayload | null>(null);
  const [stage1, setStage1] = useState<{ applied: number; total: number; running: boolean; written?: number; rejected?: number }>({ applied: 0, total: 0, running: project.running?.includes('stage1') ?? false });
  const [stage2, setStage2] = useState<{ running: boolean; round?: number; last?: string }>({ running: project.running?.includes('stage2') ?? false });
  const [chatWidth, setChatWidth] = useState(() => Number(localStorage.getItem('mw.chatWidth')) || 520);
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

  const drag = (ev: React.PointerEvent) => {
    const x0 = ev.clientX, w0 = chatWidth;
    const move = (m: PointerEvent) => setChatWidth(Math.min(820, Math.max(340, w0 + m.clientX - x0)));
    const up = (u: PointerEvent) => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); localStorage.setItem('mw.chatWidth', String(Math.min(820, Math.max(340, w0 + u.clientX - x0)))); };
    window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
  };

  return (
    <div className="mw-workspace" style={{ gridTemplateColumns: `${chatWidth}px 8px minmax(0,1fr)` }}>
      <Chat project={project} providers={providers} lastEvent={lastEvent} hasSource={Boolean(data?.graph.timepoints.length) || sourceCount > 0} onSourceAdded={load} onSelectionChanged={() => setPlanKey(k => k + 1)} />
      <div className="mw-splitter" onPointerDown={drag} role="separator" aria-orientation="vertical"><span /></div>
      <section className="mw-right">
        <nav className="mw-tabs">
          <button className={tab === 'graph' ? 'is-on' : ''} onClick={() => setTab('graph')}>Graph <span className="mw-count">{data?.graph.nodes.length ?? 0}</span></button>
          <button className={tab === 'video' ? 'is-on' : ''} onClick={() => setTab('video')}>Video</button>
          <div className="mw-tabs-right">
            {total > 0 && <span className="mw-muted mw-est" title="1 time point = 5 s of calculated time">Est. {formatDuration(total * SECONDS_PER_TIME_POINT)} · {total.toLocaleString('en-US')} time points</span>}
            <StoryAtomBadge done={progress} total={total} stage={data?.job?.stage} running={stage1.running} />
            <PregraphControls planKey={planKey} project={project} total={total} extracted={progress} stage={data?.job?.stage} running={stage1.running} aligning={stage2.running} round={stage2.round} />
            <button className="mw-icon-btn" title="Use this project from another AI app" aria-label="Use from another AI app" onClick={() => setConnectOpen(true)}>⧉</button>
          </div>
        </nav>
        <div className="mw-tab-body">
          {tab === 'graph' ? <GraphTab data={data} /> : <VideoTab project={project} lastEvent={lastEvent} />}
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
  const cancelBtn = (which: 1 | 2) => <button className="mw-btn mw-btn-sm" onClick={() => cancel(which)} title="Stop this run; saved work is kept">Cancel</button>;
  if (!total) return null;
  if (running || aligning) return (   // a job is already running (possibly started before this view opened): no second start, only Cancel
    <>
      <button className={'mw-btn mw-btn-sm' + (running ? ' mw-btn-primary' : '')} disabled title="A run is in progress; the graph updates as it goes">
        {running ? `Extracting ${extracted} / ${total}` : `Aligning…${round && round > 1 ? ` (round ${round})` : ''}`}
      </button>
      {cancelBtn(running ? 1 : 2)}
    </>);
  if (stage === 'extract') return (
    <>
      {planLabel && <span className="mw-muted" title={planNote}>{planLabel}</span>}
      <button className="mw-btn mw-btn-sm mw-btn-primary" disabled={!!busy} title={planNote} onClick={() => run(1)}>
        {busy || (extracted ? `Continue extract (${extracted}/${total})` : `Extract ${total} moments`)}
      </button>
    </>);
  if (stage && stage !== 'satisfied') return (
    <button className="mw-btn mw-btn-sm" disabled={!!busy} onClick={() => run(2)}>
      {busy || 'Align graph (Stage 2)'}
    </button>);
  return <span className="mw-tag is-good">Graph satisfied</span>;
}
