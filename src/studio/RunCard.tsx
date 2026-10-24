import { useEffect, useMemo, useRef, useState } from 'react';
import type { Graph } from '../vendor/graph-navigator/graph-navigator.js';
import { StateBadge } from './ChatMessage';
import { kindLabel } from './IdentityPanel';
import './run.css';

// What the operator says about a graph build (GET /studio-api/pregraph/:id) and its Graph Note loop (GET /studio-api/graph-note/:project).
type PgEvent = { at?: string; type?: string; stage?: string; time_points?: number; round?: number; mode?: string; event?: string; level?: number };
type PgView = { id: string; status: string; mvg?: boolean; words?: number | null; started?: string | null; finished?: string | null; events?: PgEvent[]; stage2_mode?: string; result?: Record<string, unknown> | null };
type InboxItem = { id: string; kind: 'note' | 'source'; status: 'pending' | 'triaged' | 'applied' | 'failed'; text?: string; name?: string; levels?: number[]; pending_levels?: number[]; at?: string; applied_at?: string };
type GnView = { running?: boolean; started?: boolean; current_level?: number | null; queue?: { level: number }[]; completed?: { level: number; at?: string }[]; failed?: { level: number }[]; inbox?: InboxItem[]; last_error?: string | null; events?: PgEvent[] };
export type RunState = { pg: PgView | null; pgGone: boolean; gn: GnView | null; seen: number };

const LEVELS = ['Root atoms', 'Story foundations', 'World and events', 'People and threads', 'How the story grows', 'Expression'];
const levelName = (n: number) => LEVELS[n - 1] ?? 'Level ' + n;

async function get<T>(token: string, url: string): Promise<{ ok: boolean; status: number; body: T | null }> {
  const r = await fetch(url, { headers: { Authorization: 'Bearer ' + token } });
  return { ok: r.ok, status: r.status, body: r.ok ? await r.json().catch(() => null) as T | null : null };
}

/** Polls the build and its Graph Note loop while there is something to watch; one shared state for every card in the chat. */
export function useRun(token: string, project: string, runId: string | null, notes: number): RunState {
  const [s, setS] = useState<RunState>({ pg: null, pgGone: false, gn: null, seen: 0 });
  useEffect(() => { setS({ pg: null, pgGone: false, gn: null, seen: 0 }); }, [project, runId]);
  useEffect(() => {
    if (!runId) return;
    let live = true, timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      let pg: PgView | null = null, pgGone = false, gn: GnView | null = null;
      try {
        const r = await get<PgView>(token, '/studio-api/pregraph/' + encodeURIComponent(runId));
        if (r.ok) pg = r.body; else if (r.status === 404) pgGone = true;
      } catch { /* the next tick tries again */ }
      // Graph Note is read once the minimum viable graph is in (or the build is no longer held by the operator).
      if (pgGone || pg?.mvg || pg?.status === 'done') {
        try { const r = await get<GnView>(token, '/studio-api/graph-note/' + encodeURIComponent(project)); if (r.ok) gn = r.body; } catch { /* next tick */ }
      }
      if (!live) return;
      setS(prev => ({ pg: pg ?? (pgGone ? null : prev.pg), pgGone, gn: gn ?? prev.gn, seen: Date.now() }));
      const idle = pg?.status === 'awaiting_approval' || pg?.status === 'declined';
      timer = setTimeout(tick, document.hidden ? 15000 : idle ? 6000 : 4000);
    };
    void tick();
    return () => { live = false; clearTimeout(timer); };
  }, [token, project, runId, notes]);
  return s;
}

type Step = 'time' | 'binding' | 'note' | 'done';
type View = { step: Step; tone: 'cyan' | 'mint' | 'amber' | 'red' | 'muted'; badge: string; line: string; pct: number | null; failed?: boolean; paused?: boolean };

const last = <T,>(xs: T[] | undefined, f: (x: T) => boolean) => { for (let i = (xs?.length ?? 0) - 1; i >= 0; i--) if (f(xs![i])) return xs![i]; return undefined; };

/** One plain reading of where the build is: which step, how far, and what the person sees on the badge. */
export function readRun(s: RunState, moments = 0): View | null {
  const { pg, gn } = s;
  if (pg && (pg.status === 'awaiting_approval' || pg.status === 'declined')) return null;
  const gnDone = new Set((gn?.completed ?? []).map(c => c.level));
  if (gn?.started) {
    const cur = gn.current_level ?? null;
    const doneN = Math.min(6, gnDone.size);
    if (!gn.running && !(gn.queue?.length) && doneN >= 6) return { step: 'done', tone: 'mint', badge: 'Done', line: 'Your story graph is complete.', pct: 100 };
    if (cur) return { step: 'note', tone: 'cyan', badge: 'Building', line: `Level ${cur} of 6 · ${levelName(cur)}`, pct: Math.round(((doneN + 0.35) / 6) * 100) };
    if (gn.running) return { step: 'note', tone: 'cyan', badge: 'Building', line: 'Reading your notes', pct: Math.round((doneN / 6) * 100) };
    if (gn.queue?.length) return { step: 'note', tone: 'amber', badge: 'Paused', line: `Level ${gn.queue[0].level} of 6 is next`, pct: Math.round((doneN / 6) * 100), paused: true };
    return { step: 'note', tone: 'amber', badge: 'Paused', line: `${doneN} of 6 levels done`, pct: Math.round((doneN / 6) * 100), paused: true };
  }
  if (!pg) return s.pgGone ? { step: 'time', tone: 'amber', badge: 'Paused', line: 'The build stopped before it finished.', pct: null, paused: true } : null;
  if (pg.status === 'failed' || pg.status === 'blocked' || pg.status === 'needs_repair') return { step: pg.mvg ? 'note' : 'time', tone: 'red', badge: "Didn't finish", line: 'The build stopped. Your work so far is kept.', pct: null, failed: true };
  if (pg.status === 'stopped') return { step: 'time', tone: 'muted', badge: 'Stopped', line: 'The build was stopped.', pct: null, paused: true };
  if (pg.mvg || pg.status === 'done') return { step: 'note', tone: 'cyan', badge: 'Building', line: 'Starting Graph Note', pct: 0 };
  const ev = pg.events ?? [];
  if (last(ev, e => e.type === 'waiting_for_session') && !last(ev, e => e.type === 'progress' || e.type === 'binding_write')) return { step: 'time', tone: 'amber', badge: 'Waiting', line: 'Waiting for your sign-in to refresh', pct: null };
  const bind = last(ev, e => e.type === 'binding_write' || e.type === 'stage2_mode' || e.type === 'stage2_pass');
  if (bind) { const r = bind.round ?? 1; return { step: 'binding', tone: 'cyan', badge: 'Building', line: `Linking who, where and what · round ${r} of 2`, pct: Math.round(((r - 1) / 2 + 0.25) * 100) }; }
  // The total: the graph's own time points (about 25 words each), else the script's word count.
  const total = moments || (pg.words ? Math.max(1, Math.ceil(pg.words / 25)) : 0);
  const prog = last(ev, e => e.type === 'progress' && e.stage === 'stage1');
  const done = prog?.time_points ?? 0;
  if (total && done) return { step: 'time', tone: 'cyan', badge: 'Building', line: `Reading the story · ${Math.min(done, total).toLocaleString()} of ${total.toLocaleString()} moments`, pct: Math.min(99, Math.round((done / total) * 100)) };
  return { step: 'time', tone: 'cyan', badge: 'Building', line: 'Reading the story', pct: null };
}

const STEPS: { id: Exclude<Step, 'done'>; label: string }[] = [{ id: 'time', label: 'Time Graph' }, { id: 'binding', label: 'Binding' }, { id: 'note', label: 'Graph Note' }];
const ORDER: Record<Step, number> = { time: 0, binding: 1, note: 2, done: 3 };

function ago(at: number, now: number) {
  const s = Math.max(0, Math.round((now - at) / 1000));
  return s < 8 ? 'just now' : s < 60 ? s + ' s ago' : Math.round(s / 60) + ' min ago';
}
function useNow(ms = 1000) { const [n, setN] = useState(Date.now()); useEffect(() => { const t = setInterval(() => setN(Date.now()), ms); return () => clearInterval(t); }, [ms]); return n; }
function elapsed(from: string | null | undefined, now: number) {
  const t = from ? Date.parse(from) : NaN;
  if (!Number.isFinite(t)) return '';
  const m = Math.max(0, Math.floor((now - t) / 60000));
  return m < 1 ? 'under a minute' : m < 60 ? m + ' min' : Math.floor(m / 60) + ' h ' + (m % 60) + ' min';
}

export function noteState(i: InboxItem | undefined): { tone: View['tone']; label: string; line: string } {
  if (!i) return { tone: 'cyan', label: 'Received', line: 'It is applied at the next level.' };
  if (i.status === 'applied') return { tone: 'mint', label: 'Applied', line: i.levels?.length ? 'Added to the graph at level ' + i.levels.join(', ') + '.' : 'Read. Nothing in the graph needed to change.' };
  if (i.status === 'failed') return { tone: 'red', label: "Didn't apply", line: 'Send it again in a moment.' };
  if (i.status === 'triaged') return { tone: 'cyan', label: 'Queued', line: 'Applies at level ' + (i.pending_levels?.[0] ?? i.levels?.[0] ?? '?') + ', when the current level finishes.' };
  return { tone: 'cyan', label: 'Received', line: 'It is applied when the current level finishes.' };
}

/** The card for one note sent from the chat: received, queued for a level, applied. */
export function NoteCard({ run, inboxId, kind }: { run: RunState; inboxId: string; kind?: string }) {
  const item = run.gn?.inbox?.find(i => i.id === inboxId);
  const st = noteState(item);
  return (
    <div className="st-approve st-note" data-testid="note-card" data-note-state={item?.status ?? 'pending'}>
      <div className="st-card-head"><strong>{(item?.kind ?? kind) === 'source' ? 'Added source' : 'Your note'}</strong><StateBadge tone={st.tone} label={st.label} /></div>
      {item?.text && item.kind === 'note' ? <p className="st-note-text">“{item.text}”</p> : null}
      <p className="st-note-line">{st.tone === 'cyan' ? <span className="st-pulse" aria-hidden="true" /> : null}{st.line}</p>
    </div>
  );
}

// The showcase lists names a person would recognise; pronouns and one-letter labels stay in the graph, not on the buttons.
const PRONOUNS = new Set(['i', 'me', 'my', 'he', 'him', 'his', 'she', 'her', 'hers', 'they', 'them', 'their', 'we', 'us', 'our', 'you', 'your', 'it', 'its', 'here', 'there', 'this room', 'the room']);
const showable = (label: string | undefined) => !!label && label.trim().length > 1 && !PRONOUNS.has(label.trim().toLowerCase());
type Built = { characters: number; places: number; props: number; moments: number; newest: { id: string; label: string; kind: string; thumb?: string }[]; pictures: { id: string; label: string; thumb: string }[] };
const SHOWN_KINDS: Record<string, keyof Pick<Built, 'characters' | 'places' | 'props'>> = { Character: 'characters', Location: 'places', Prop: 'props' };

/** What the graph holds right now, newest names first (first seen in this session's stream, then graph order). */
function useBuilt(graph: Graph | null): Built {
  const order = useRef(new Map<string, number>());
  const batch = useRef(0);
  return useMemo(() => {
    const b: Built = { characters: 0, places: 0, props: 0, moments: graph?.timepoints.length ?? 0, newest: [], pictures: [] };
    if (!graph) return b;
    const seq = ++batch.current;
    const named: Built['newest'] = [];
    for (const n of graph.nodes) {
      const k = kindLabel(n.type), slot = SHOWN_KINDS[k];
      if (!order.current.has(n.id)) order.current.set(n.id, seq);
      const thumb = n.thumbnail_url || n.media?.[0]?.thumbnail_url;
      if (thumb) b.pictures.push({ id: n.id, label: n.label, thumb });
      if (!slot) continue;
      b[slot]++;
      if (showable(n.label) && (slot === 'characters' || slot === 'places')) named.push({ id: n.id, label: n.label, kind: k === 'Location' ? 'Place' : k, thumb });
    }
    // Newest batch first; within a batch characters before places, proper names before descriptions ("the room").
    const rank = (x: Built['newest'][number]) => (x.kind === 'Character' ? 0 : 2) + (/^\p{Lu}/u.test(x.label) ? 0 : 1);
    b.newest = named.sort((a, z) => (order.current.get(z.id) ?? 0) - (order.current.get(a.id) ?? 0) || rank(a) - rank(z)).slice(0, 8);
    b.pictures = b.pictures.slice(-6);
    return b;
  }, [graph]);
}

/** The live build card above the composer: the three steps, how far it is, what has been built, and notes in flight. */
export function RunDock({ run, graph, onOpen, onShowGraph, onAsk }: { run: RunState; graph: Graph | null; onOpen: (id: string) => void; onShowGraph: () => void; onAsk: (text: string) => void }) {
  const now = useNow();
  const built = useBuilt(graph);
  const v = readRun(run, built.moments);
  const [open, setOpen] = useState(() => typeof window === 'undefined' || !window.matchMedia('(max-width: 760px)').matches);
  if (!v) return null;
  const at = ORDER[v.step];
  const notes = (run.gn?.inbox ?? []).slice(-2).reverse();
  const live = v.tone === 'cyan';
  const since = elapsed(run.pg?.started, now);
  return (
    <section className={'st-run' + (open ? ' is-open' : '')} aria-label="Graph build" data-testid="run-dock" data-step={v.step}>
      <button type="button" className="st-run-head" aria-expanded={open} onClick={() => setOpen(o => !o)} data-testid="run-toggle">
        <span className="st-run-title"><strong>Story graph</strong><StateBadge tone={v.tone} label={v.badge} /></span>
        <svg className="st-run-chev" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M3 7.5 6 4.5l3 3" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </button>
      <ol className="st-run-steps" aria-label="Steps">
        {STEPS.map((s, i) => {
          const state = i < at ? 'done' : i === at ? (v.failed ? 'failed' : v.paused ? 'paused' : 'now') : 'next';
          return <li key={s.id} className={'is-' + state} aria-current={state === 'now' ? 'step' : undefined}>
            <span><i aria-hidden="true">{state === 'done' ? '✓' : state === 'failed' ? '!' : i + 1}</i>{s.label}</span></li>;
        })}
      </ol>
      <div className="st-run-now" role="status" aria-live="polite" data-testid="run-line">
        {live ? <span className="st-pulse" aria-hidden="true" /> : null}<span>{v.line}</span>
      </div>
      <div className={'st-run-bar' + (v.pct === null && live ? ' is-indeterminate' : '')} aria-hidden="true"><span style={{ width: (v.pct ?? (live ? 30 : 0)) + '%' }} /></div>
      <p className="st-run-meta">{since ? 'Running ' + since + ' · ' : ''}updated {run.seen ? ago(run.seen, now) : '…'}</p>
      {open ? (
        <div className="st-run-body">
          <div className="st-run-counts" data-testid="run-counts">
            <span><b>{built.characters}</b> characters</span><span><b>{built.places}</b> places</span><span><b>{built.props}</b> props</span><span><b>{built.moments}</b> moments</span>
          </div>
          {built.pictures.length ? (
            <div className="st-run-pics">{built.pictures.map(p => <button key={p.id} type="button" onClick={() => onOpen(p.id)} title={'Open ' + p.label}><img src={p.thumb} alt={p.label} /></button>)}</div>
          ) : null}
          {built.newest.length ? (
            <>
              <p className="st-run-sub">New in your graph</p>
              <div className="st-run-names" data-testid="run-names">
                {built.newest.map(n => <button key={n.id} type="button" className="st-run-name" onClick={() => onOpen(n.id)} title={'Open ' + n.label}>
                  {n.thumb ? <img src={n.thumb} alt="" /> : <i className={'is-' + n.kind.toLowerCase()} aria-hidden="true" />}<span>{n.label}</span></button>)}
              </div>
            </>
          ) : <p className="st-run-sub">Names appear here as they are found.</p>}
          {notes.length ? (
            <div className="st-run-notes">
              {notes.map(n => { const st = noteState(n); return <p key={n.id}><StateBadge tone={st.tone} label={st.label} /><span>{n.kind === 'source' ? (n.name || 'Added source') : '“' + (n.text ?? '') + '”'}</span></p>; })}
            </div>
          ) : null}
          <div className="st-run-actions">
            <button type="button" className="cc-btn-quiet" onClick={onShowGraph} data-testid="run-open-graph">Open graph</button>
            {v.failed || v.paused ? <button type="button" className="splash-button" onClick={() => onAsk('Please continue building my story graph.')} data-testid="run-continue">Continue</button>
              : v.step === 'note' || v.step === 'binding' || v.step === 'time' ? <button type="button" className="cc-btn-quiet" onClick={() => onAsk('Note for the graph: ')} data-testid="run-add-note">Add a note</button> : null}
          </div>
        </div>
      ) : null}
    </section>
  );
}
