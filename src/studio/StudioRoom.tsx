import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent as ReactKeyboardEvent } from 'react';
import { GraphNavigator, type Graph } from '../vendor/graph-navigator/graph-navigator.js';
import '../vendor/graph-navigator/graph-navigator.css';
import './room.css';
import { ComicPanel } from './ComicPanel';
import { EditorPanel } from './EditorPanel';
import { ImageCard, WaveCard } from './SpendCards';
import { readEvents, studio, type ChatMessage, type StudioProject } from './api';
import { shapeIdentities, type Shaped } from './identity';
import { IdentityPanel } from './IdentityPanel';
import { AssistantText } from './ChatText';
import { Countdown, CopyReply, MessageView, StateBadge, addText, addTool, type Message, type ToolChip } from './ChatMessage';

type Attached = { name: string; text: string; words: number };
// A paste this long is a script, not a message: it is attached and sent exactly as pasted.
const PASTE_AS_SCRIPT = 3000;
const MAX_SCRIPT = 600000;
const countWords = (text: string) => text.trim().split(/\s+/).filter(Boolean).length;
type Change<T> = { upsert: T[]; remove: string[] };
type Patch = { project: Graph['project']; base: string; revision: string; nodes: Change<Graph['nodes'][number]>; timepoints: Change<Graph['timepoints'][number]>; edges: Change<Graph['edges'][number]> };

const edgeKey = (e: Graph['edges'][number]) => JSON.stringify([e.source, e.target, e.kind || '']);
function apply<T>(items: T[], change: Change<T>, key: (x: T) => string): T[] {
  const map = new Map(items.map(x => [key(x), x]));
  for (const id of change.remove) map.delete(id);
  for (const item of change.upsert) map.set(key(item), item);
  return [...map.values()];
}

/** The Story Atom Graph Navigator on the project's live graph: the snapshot, then each revision-checked patch. */
function GraphPanel({ token, project, onGraph, openRef }: { token: string; project: string; onGraph?: (g: Graph | null) => void; openRef?: { current: ((id: string) => void) | null } }) {
  const box = useRef<HTMLDivElement>(null);
  const [phase, setPhase] = useState<'loading' | 'error' | 'live' | 'reconnecting'>('loading');
  const [nodes, setNodes] = useState(-1);
  const [inflight, setInflight] = useState(false);
  const [nextAt, setNextAt] = useState<number | null>(null);
  const retry = useRef<() => void>(() => {});
  const navRef = useRef<GraphNavigator | null>(null);
  const rawRef = useRef<Graph | null>(null);
  const shapedRef = useRef<Shaped | null>(null);
  const [detail, setDetail] = useState<string | null>(null);
  // The time points in view (timeline positions, inclusive); the details panel shows only what they touch.
  const [range, setRange] = useState<[number, number] | null>(null);
  const [, setRev] = useState(0);
  const [slow, setSlow] = useState(false);
  const onGraphRef = useRef(onGraph);
  onGraphRef.current = onGraph;
  useEffect(() => {
    setSlow(false);
    if (phase !== 'loading') return;
    const t = setTimeout(() => setSlow(true), 10000);
    return () => clearTimeout(t);
  }, [phase, project]);
  useEffect(() => {
    if (!box.current) return;
    setPhase('loading'); setNodes(-1); setInflight(false); setNextAt(null); setDetail(null);
    shapedRef.current = null; rawRef.current = null; setRange(null);
    let built: GraphNavigator | null = null; // the navigator reports view changes while it is still being built
    const readWindow = () => {
      if (!built) return;
      const [lo, hi] = built.windowRange();
      setRange(r => r && r[0] === lo && r[1] === hi ? r : [lo, hi]);
    };
    const nav = built = new GraphNavigator(box.current, { onWindow: readWindow, onViewChange: readWindow });
    navRef.current = nav;
    onGraphRef.current?.(null);
    // The chat's name buttons open a node here: its identity's node, selected, with its details.
    if (openRef) openRef.current = (id: string) => {
      const canon = shapedRef.current?.canonicalOf.get(id) ?? id;
      if (!shapedRef.current?.graph.nodes.some(n => n.id === canon)) return;
      nav.selectById(canon); setDetail(canon);
    };
    const el = box.current;
    // Local dev only: browser checks read node positions and counts, and can add a relation to the loaded graph (__inject).
    if (import.meta.env.DEV) (el as HTMLDivElement & { __nav?: GraphNavigator }).__nav = nav;
    // Double-click opens the details of the node the navigator just selected (never a time point).
    const onDouble = () => setTimeout(() => {
      const sel = nav.snapshot().selected;
      if (!sel || sel.type === 'TIME_POINT' || rawRef.current?.timepoints.some(t => t.id === sel.id)) return;
      setDetail(sel.id);
    }, 0);
    el.addEventListener('dblclick', onDouble);
    const stop = new AbortController();
    let graph: Graph | null = null, revision = '', wait = 1000;
    let attempt: AbortController | null = null, wake: (() => void) | null = null, skip = false;
    // One node per identity: the navigator gets the shaped graph; the panel keeps the raw one for every name's evidence.
    const show = (g: Graph, keepView: boolean) => {
      const shaped = shapeIdentities(g);
      rawRef.current = g; shapedRef.current = shaped; setNodes(shaped.graph.nodes.length); setRev(x => x + 1);
      onGraphRef.current?.(shaped.graph);
      setDetail(d => d && shaped.graph.nodes.some(n => n.id === d) ? d : null);
      if (import.meta.env.DEV) Object.assign(el, { __shaped: shaped, __inject: (edit: (g: Graph) => Graph) => { if (graph) show(graph = edit(structuredClone(graph)), true); } });
      void nav.load(shaped.graph, keepView ? nav.captureView() : undefined).then(readWindow);
    };
    retry.current = () => { wait = 1000; skip = true; setInflight(true); setNextAt(null); attempt?.abort(); wake?.(); };
    const run = async () => {
      while (!stop.signal.aborted) {
        attempt = new AbortController(); setInflight(true); setNextAt(null);
        const cur = attempt;
        const onStop = () => cur.abort();
        stop.signal.addEventListener('abort', onStop);
        try {
          // Story Atom sends a keep-alive about every 10 s, so 35 s of silence means the stream is dead.
          await readEvents('/studio-api/stream?project=' + encodeURIComponent(project), { token, idleMs: 35000 }, (event, data) => {
            if (event === 'snapshot') {
              const d = data as { revision: string; graph: Graph };
              graph = d.graph; revision = d.revision; wait = 1000; setPhase('live');
              show(graph, false);
            } else if (event === 'patch') {
              const d = data as Patch;
              if (!graph || d.base !== revision) throw Error('revision gap');
              graph = { ...graph, project: d.project, nodes: apply(graph.nodes, d.nodes, x => x.id),
                timepoints: apply(graph.timepoints, d.timepoints, x => x.id).sort((a, b) => a.index - b.index), edges: apply(graph.edges, d.edges, edgeKey) };
              revision = d.revision;
              show(graph, true);
            }
          }, cur.signal);
        } catch (e) {
          if (stop.signal.aborted) return;
          setInflight(false);
          if (!skip) setPhase(graph ? 'reconnecting' : 'error');
        } finally {
          stop.signal.removeEventListener('abort', onStop);
        }
        if (skip) { skip = false; continue; }
        setNextAt(Date.now() + wait);
        await new Promise<void>(r => { const t = setTimeout(r, wait); wake = () => { clearTimeout(t); r(); }; });
        wake = null; setNextAt(null);
        if (skip) { skip = false; continue; }
        wait = Math.min(wait * 2, 30000);
      }
    };
    void run();
    return () => { stop.abort(); retry.current = () => {}; el.removeEventListener('dblclick', onDouble); navRef.current = null; if (box.current) box.current.replaceChildren(); };
  }, [token, project]);
  return (
    <div className="st-graph">
      <div ref={box} className="st-graph-root" />
      {detail && navRef.current && rawRef.current && shapedRef.current && shapedRef.current.graph.nodes.some(n => n.id === detail) ? (
        <IdentityPanel token={token} project={project} graph={rawRef.current} shaped={shapedRef.current} nodeId={detail} nav={navRef.current} range={range}
          onClose={() => setDetail(null)} onOpen={setDetail} />
      ) : null}
      {phase === 'loading' ? (
        <div className="st-fill st-graph-overlay"><div role="status"><p className="st-wait"><span className="st-spin" aria-hidden="true" />Opening your story graph…</p>{slow ? <p className="st-wait-slow">This is taking longer than usual.</p> : null}</div></div>
      ) : phase === 'error' ? (
        <div className="st-fill st-graph-overlay">
          <div className="st-empty" role="alert">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3l18 18" /><path d="M7.6 7.9A5 5 0 0 0 7 17.5h10.5a3.5 3.5 0 0 0 1.6-.4" /><path d="M10.2 5.5A5 5 0 0 1 16.9 9.6a3.5 3.5 0 0 1 3.1 3.1" /></svg>
            <strong>Couldn't load your story graph</strong>
            <p>Your work is safe.</p>
            {inflight ? <p className="st-retry-line"><span className="st-spin" aria-hidden="true" />Trying…</p>
              : nextAt ? <Countdown at={nextAt} /> : null}
            <button type="button" className="cc-btn-quiet" disabled={inflight} onClick={() => retry.current()}>Try again</button>
          </div>
        </div>
      ) : phase === 'reconnecting' ? <p className="st-graph-status" role="status">Reconnecting…</p> : null}
      {phase === 'live' && nodes === 0 ? (
        <div className="st-fill st-graph-overlay" data-testid="graph-empty">
          <div className="st-empty"><strong>No story yet</strong><p>Send Morpheus a script in the chat and your graph appears here.</p></div>
        </div>
      ) : null}
    </div>
  );
}

/** The person's approval for a graph build the Morpheus agent asked for: nothing spends until Approve. */
function ApproveRun({ token, run, known }: { token: string; run: string; known: string | null }) {
  const [state, setState] = useState<'waiting' | 'busy' | 'approved' | 'declined' | string>('waiting');
  // After a reload the operator's word wins: an approved, declined or ended request never shows live buttons again.
  useEffect(() => {
    if (!known || known === 'awaiting_approval') return;
    setState(s => s === 'busy' ? s : known === 'declined' ? 'declined' : known === 'closed' ? 'closed' : 'approved');
  }, [known]);
  const act = (approve: boolean) => {
    setState('busy');
    fetch('/studio-api/pregraph/' + encodeURIComponent(run) + (approve ? '/approve' : ''), { method: approve ? 'POST' : 'DELETE', headers: { Authorization: 'Bearer ' + token } })
      .then(async r => { const b = await r.json().catch(() => ({})) as { error?: string }; if (!r.ok) throw Error(b.error || 'It did not go through.'); setState(approve ? 'approved' : 'declined'); })
      .catch(e => setState(e.message));
  };
  return (
    <div className="st-approve" role="group" aria-label="Approve the graph build">
      <div className="st-card-head"><strong>Build the graph</strong>
        {state === 'waiting' ? <StateBadge tone="amber" label="Needs your approval" />
          : state === 'busy' ? <StateBadge tone="cyan" label="Making…" />
          : state === 'approved' ? <StateBadge tone="mint" label="Approved" />
          : state === 'declined' ? <StateBadge tone="muted" label="Not approved" />
          : state === 'closed' ? <StateBadge tone="muted" label="Ended" />
          : <StateBadge tone="red" label="Didn't finish" />}</div>
      <p>Reads your script and builds the story graph. Uses credits.</p>
      {state === 'waiting' || state === 'busy' ? (
        <div className="cc-actions">
          <button type="button" className="cc-btn-quiet" disabled={state === 'busy'} onClick={() => act(false)}>Not yet</button>
          <button type="button" className="splash-button" disabled={state === 'busy'} onClick={() => act(true)} data-testid="approve-build">Approve</button>
        </div>
      ) : <p role="status" className={state === 'approved' || state === 'declined' || state === 'closed' ? 'st-approve-done' + (state === 'approved' ? '' : ' is-neutral') : 'splash-error'}>{state === 'approved' ? "Approved. I'll keep you posted here." : state === 'declined' ? 'Not started.' : state === 'closed' ? 'This request has ended.' : state}</p>}
    </div>
  );
}

type TabItem<T extends string> = { id: T; label: string; title?: string; soon?: boolean };
/** An accessible tab row: roving tabIndex, Arrow/Home/End move focus and selection. */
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
        <button key={t.id} type="button" role="tab" id={prefix + t.id} aria-selected={value === t.id} aria-controls={controls(t.id)} tabIndex={value === t.id ? 0 : -1} title={t.title} onClick={() => onChange(t.id)}>{t.label}{t.soon ? <span className="st-soon">Soon</span> : null}</button>
      ))}
    </div>
  );
}
const PANEL_TABS: TabItem<'graph' | 'video' | 'comic'>[] = [{ id: 'graph', label: 'Graph', title: 'Graph Navigator' }, { id: 'video', label: 'Video', title: 'Video Editor' }, { id: 'comic', label: 'Comic' }];
const MOBILE_TABS: TabItem<'chat' | 'graph' | 'video' | 'comic'>[] = [{ id: 'chat', label: 'Chat' }, { id: 'graph', label: 'Graph', title: 'Graph Navigator' }, { id: 'video', label: 'Video', title: 'Video Editor' }, { id: 'comic', label: 'Comic' }];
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

/** Last known project names, so a failed or slow name fetch never falls back to an id. */
const knownNames = new Map<string, string>();

/** One project: the operator chat beside the Graph Navigator, the Video Editor and the Comic output. */
export function StudioRoom({ token, project }: { token: string; project: string }) {
  const [tab, setTab] = useState<'graph' | 'video' | 'comic'>('graph');
  const [mview, setMview] = useState<'chat' | 'graph' | 'video' | 'comic'>('chat');
  const mobile = useMobile();
  const [seen, setSeen] = useState({ video: false, comic: false });
  const showing = (id: 'graph' | 'video' | 'comic') => tab === id && !(mobile && mview === 'chat');
  const graphShown = showing('graph');
  useEffect(() => { if (showing('video') && !seen.video) setSeen(x => ({ ...x, video: true })); if (showing('comic') && !seen.comic) setSeen(x => ({ ...x, comic: true })); });
  // The graph stays mounted while hidden; nudge it to re-measure when it is shown again.
  useEffect(() => {
    if (!graphShown) return;
    const f = requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
    return () => cancelAnimationFrame(f);
  }, [graphShown]);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState('');
  const box = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [attached, setAttached] = useState<Attached | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [failed, setFailed] = useState<{ text: string; source: Attached | null } | null>(null);
  const [name, setName] = useState(() => knownNames.get(project) ?? '');
  const [loading, setLoading] = useState(true);
  const scroller = useRef<HTMLDivElement>(null);
  const chatBox = useRef<HTMLElement>(null);
  const form = useRef<HTMLFormElement>(null);
  const stick = useRef(true);
  const [scrolled, setScrolled] = useState(false);
  const [aboveEnd, setAboveEnd] = useState(false);
  const turn = useRef<AbortController | null>(null);
  // A graph build this chat asked for: its Approve card follows the operator's word (the stored chat carries the live status).
  const runIds = messages.flatMap(m => m.tools.filter(t => t.name === 'build_graph' && typeof t.structured?.run_id === 'string').map(t => t.structured!.run_id as string));
  const runId = runIds.length ? runIds[runIds.length - 1] : null;
  const known = (id: string, status: unknown) => id !== runId ? 'closed' : status === 'expired' ? 'closed' : typeof status === 'string' ? status : null;
  const toEnd = () => { const s = scroller.current; if (s) s.scrollTop = s.scrollHeight; };
  // Follow new messages only while the reader is near the bottom; a new project or a finished load opens at the newest.
  useEffect(() => { if (stick.current) toEnd(); }, [messages, loading]);
  useEffect(() => {
    if (loading) return;
    stick.current = true; toEnd();
    const ts = [60, 250, 700].map(ms => setTimeout(() => { if (stick.current) toEnd(); }, ms));
    return () => ts.forEach(clearTimeout);
  }, [loading, project]);
  // Keep the last reply clear of the composer on a phone: expose the composer's height to the scroller's padding.
  useEffect(() => {
    const f = form.current, c = chatBox.current;
    if (!f || !c || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => c.style.setProperty('--st-composer-h', f.offsetHeight + 'px'));
    ro.observe(f);
    return () => ro.disconnect();
  }, []);
  useEffect(() => {
    let live = true;
    stick.current = true; setName(knownNames.get(project) ?? ''); setMessages([]); setError(''); setFailed(null); setBusy(false); setLoading(true);
    studio<StudioProject>(token, '/projects/' + encodeURIComponent(project))
      .then(p => { if (p.name) knownNames.set(project, p.name); if (live) setName(p.name || knownNames.get(project) || 'Untitled project'); })
      .catch(() => { if (live) setName(knownNames.get(project) || 'Untitled project'); });
    studio<{ messages?: ChatMessage[] }>(token, '/chat?project=' + encodeURIComponent(project))
      .then(r => { if (live) setMessages((r.messages ?? []).map(m => ({ ...m, tools: m.tools ?? [] }))); })
      .catch(() => { if (live) setError('The earlier conversation could not be loaded.'); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; turn.current?.abort(); turn.current = null; };
  }, [token, project]);
  // While a graph build exists, Morpheus's own progress lines arrive in the stored conversation: read it again between turns.
  const hasBuild = runId !== null;
  useEffect(() => {
    if (!hasBuild || busy || loading) return;
    let live = true, timer: ReturnType<typeof setTimeout> | undefined;
    const tick = () => {
      studio<{ messages?: ChatMessage[] }>(token, '/chat?project=' + encodeURIComponent(project))
        .then(r => {
          if (!live) return;
          const next = (r.messages ?? []).map(m => ({ ...m, tools: m.tools ?? [] }));
          // Only ever grows: a turn in flight or a kept failed message is never replaced by an older copy.
          setMessages(all => next.length > all.length || (next.length === all.length && JSON.stringify(next) !== JSON.stringify(all)) ? next : all);
        })
        .catch(() => undefined)
        .finally(() => { if (live) timer = setTimeout(tick, document.hidden ? 20000 : 4000); });
    };
    timer = setTimeout(tick, 2500);
    return () => { live = false; clearTimeout(timer); };
  }, [token, project, hasBuild, busy, loading]);
  // Record that this project was just opened (for "Recently opened"); silent on failure.
  useEffect(() => {
    studio<{ opened_at?: string }>(token, '/projects/' + encodeURIComponent(project) + '/opened', { method: 'POST' }).catch(() => undefined);
  }, [token, project]);

  // Pre-fill the composer from a panel's call to action, focus it, and on a phone show the chat.
  const ask = (text: string) => {
    setDraft(text);
    if (mobile) setMview('chat');
    setTimeout(() => {
      const t = box.current;
      if (!t) return;
      t.focus();
      t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 200) + 'px';
      t.setSelectionRange(t.value.length, t.value.length);
    }, 60);
  };

  const reset = () => {
    if (busy || !window.confirm('Start a new conversation? The current one will be cleared.')) return;
    setError('');
    studio<{ ok: boolean }>(token, '/chat?project=' + encodeURIComponent(project), { method: 'DELETE' })
      .then(() => setMessages([])).catch(e => setError(e.message));
  };

  const attachText = (name: string, text: string) => {
    if (!text.trim()) { setError('That script is empty.'); return; }
    if (text.length > MAX_SCRIPT) { setError('That script is too long to attach.'); return; }
    setError('');
    setAttached({ name, text, words: countWords(text) });
  };
  const attachFile = async (file: File) => {
    if (file.size > MAX_SCRIPT * 4) { setError('That script is too long to attach.'); return; }
    attachText(file.name, await file.text());
  };

  const send = (e: FormEvent) => {
    e.preventDefault();
    const text = draft.trim();
    if ((!text && !attached) || busy || loading) return;
    submit(text, attached, messages);
  };
  const retrySend = () => {
    if (!failed || busy || loading) return;
    const f = failed;
    setFailed(null);
    // Drop the failed turn (a kept partial reply, then the user's message) so the resend does not repeat it.
    let base = messages;
    if (base.length && base[base.length - 1].role === 'assistant') base = base.slice(0, -1);
    if (base.length && base[base.length - 1].role === 'user') base = base.slice(0, -1);
    submit(f.text, f.source, base);
  };
  const resendLast = () => {
    const last = messages[messages.length - 1];
    if (busy || loading || !last || last.role !== 'user') return;
    submit(last.content, null, messages.slice(0, -1));
  };
  // Stop the running reply: end the stream (the server then stops the model), keep the person's message, drop an empty reply.
  const stopReply = () => {
    const t = turn.current;
    if (!t) return;
    t.abort(); turn.current = null;
    setMessages(all => all.length && all[all.length - 1].role === 'assistant' && !all[all.length - 1].content.trim() ? all.slice(0, -1)
      : all.map((m, i) => i === all.length - 1 ? { ...m, tools: m.tools.map(x => x.state === 'running' ? { ...x, state: 'failed' as const } : x) } : m));
    setBusy(false);
  };
  const submit = (text: string, source: Attached | null, prior: Message[]) => {
    const shown = text || (source ? 'Here is my script.' : '');
    setFailed(null);
    const history = [...prior, { role: 'user' as const, content: shown, tools: [], ...(source ? { attachment: { name: source.name, words: source.words } } : {}) }];
    setMessages([...history, { role: 'assistant', content: '', tools: [], segments: [] }]);
    stick.current = true;
    setDraft(''); setAttached(null); setBusy(true); setError('');
    if (box.current) box.current.style.height = '';
    const update = (fn: (m: Message) => Message) => setMessages(all => all.length ? [...all.slice(0, -1), fn(all[all.length - 1])] : all);
    const stop = new AbortController();
    turn.current = stop;
    let gone = false;
    // A reply that never started is dropped; one that began stays, and the person can resend the same text.
    const fail = () => {
      setError('');
      setMessages(all => all.length && all[all.length - 1].role === 'assistant' && !all[all.length - 1].content && !all[all.length - 1].tools.length ? all.slice(0, -1) : all);
      setFailed({ text, source });
    };
    readEvents('/studio-api/chat', { token, method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project, text, ...(source ? { source: { name: source.name, text: source.text } } : {}) }) }, (event, data) => {
      if (stop.signal.aborted) return;
      const d = data as { delta?: string; id?: string; name?: string; ok?: boolean; text?: string; message?: string; structured?: ToolChip['structured'] };
      if (event === 'text') update(m => addText(m, d.delta ?? ''));
      else if (event === 'tool') update(m => addTool(m, { id: d.id ?? '', name: d.name ?? '', state: 'running' }));
      else if (event === 'tool_result') update(m => ({ ...m, tools: m.tools.map(t => t.id === d.id ? { ...t, state: d.ok ? 'ok' : 'failed', text: d.text, structured: d.structured } : t) }));
      else if (event === 'error') { gone = true; fail(); }
    }, stop.signal)
      .catch(err => {
        if (stop.signal.aborted || (err instanceof DOMException && err.name === 'AbortError')) return;
        const msg = err instanceof Error ? err.message : '';
        if (msg === 'chat_busy') { setMessages(all => all.slice(0, -2)); setDraft(text); setAttached(source); setError('The agent is still answering. Try again in a moment.'); }
        else if (!gone) fail();
      })
      .finally(() => { if (!stop.signal.aborted) setBusy(false); if (turn.current === stop) turn.current = null; });
  };

  return (
    <div className={'st-room ' + (mview === 'chat' ? 'is-m-chat' : 'is-m-panel')} data-testid="studio-room">
      <Tabs className="st-tabs st-mtabs" label="Room view" prefix="st-mtab-" items={MOBILE_TABS} value={mview}
        controls={id => id === 'chat' ? 'st-chat' : 'st-tabpanel'} onChange={id => { setMview(id); if (id !== 'chat') setTab(id); }} />
      <section ref={chatBox} className="st-chat" id="st-chat" aria-label="Chat">
        <header className="st-chat-head">
          <div className="st-chat-who">{name ? <><strong className="st-who-name" title={name}>{name}</strong><strong className="st-who-chat" aria-hidden="true">Chat</strong></> : <><span className="st-skel-name" aria-hidden="true" /><span className="st-sr-only" role="status">Loading project name</span></>}</div>
          <button type="button" className="cc-btn-quiet st-chat-new" onClick={reset} disabled={busy || loading || !messages.length} data-testid="studio-new-conversation">New chat</button></header>
        <div ref={scroller} className={'st-messages' + (scrolled ? ' is-scrolled' : '') + (aboveEnd ? ' is-above-end' : '')}
          onLoadCapture={e => {
            // A picture finishing late grows the list; stay on the newest if the image is in one of the last three messages.
            const s = scroller.current, t = e.target as HTMLElement;
            if (!s || t.tagName !== 'IMG' || !stick.current) return;
            const items = Array.from(s.querySelectorAll('.st-msg')), at = items.indexOf(t.closest('.st-msg') as Element);
            if (at >= 0 && at >= items.length - 3) toEnd();
          }}
          onScroll={e => { const s = e.currentTarget, d = s.scrollHeight - s.scrollTop - s.clientHeight; stick.current = d < 80; setScrolled(s.scrollTop > 4); setAboveEnd(d > 8); }}>
          {loading ? <p role="status" className="st-wait st-chat-wait"><span className="st-spin" aria-hidden="true" />Loading the conversation…</p> : null}
          {messages.length || loading ? null : <div className="st-empty st-empty-chat" data-testid="chat-empty"><strong>Start with your story</strong><p>Attach a script, or ask Morpheus where the project stands.</p>
            <div className="st-suggest"><button type="button" className="cc-btn-quiet" onClick={() => ask('Where does my story stand?')}>Where does my story stand?</button>
              <button type="button" className="cc-btn-quiet" onClick={() => ask('Make a picture of the opening scene')}>Make a picture of the opening scene</button></div></div>}
          {messages.map((m, i) => (
            m.kind === 'update' ? (
              <div key={i} className="st-msg is-assistant is-update" data-testid="chat-update">
                <div className="st-answer"><AssistantText text={m.content} projectId={project} projectName={name || 'this project'} /></div>
              </div>
            ) : <div key={i} className={'st-msg is-' + m.role}>
              <MessageView m={m} projectId={project} projectName={name || 'this project'}>
              {m.tools.filter(t => t.name === 'build_graph' && typeof t.structured?.run_id === 'string' && t.structured.status !== undefined).map(t => <ApproveRun key={t.id} token={token} run={t.structured!.run_id as string} known={known(t.structured!.run_id as string, t.structured!.status)} />)}
              {m.tools.map(t => { const a = t.structured?.approve as Record<string, unknown> | null | undefined;
                return a && typeof a === 'object' && typeof a.project_id === 'string' && typeof a.workspace_id === 'string' && typeof a.wave_id === 'string'
                  ? <WaveCard key={t.id} token={token} binding={{ project_id: a.project_id, workspace_id: a.workspace_id, wave_id: a.wave_id }} /> : null; })}
              {m.tools.map(t => t.name === 'generate_image' && typeof t.structured?.image_id === 'string' ? <ImageCard key={t.id} token={token} imageId={t.structured.image_id} onRetry={() => ask('Try making that image again.')} /> : null)}
              </MessageView>
              {busy && i === messages.length - 1 && m.role === 'assistant' && !m.content.trim() && !m.tools.some(t => t.state === 'running')
                ? <span className="st-typing" role="status"><i /><i /><i /><span className="st-typing-label">{m.tools.length ? 'Working on it…' : 'Thinking…'}</span></span> : null}
            </div>
          ))}
          {!loading && !busy && !failed && messages.length && messages[messages.length - 1].role === 'user' ? (
            <div className="st-msg is-assistant st-failed is-neutral" role="status" data-testid="chat-dangling">
              <p>No reply yet</p>
              <p className="st-failed-sub">This message didn't get an answer.</p>
              {messages[messages.length - 1].attachment ? null : <div className="st-failed-row"><button type="button" className="cc-btn-quiet st-copy" onClick={resendLast}>Try again</button></div>}
            </div>
          ) : null}
          {failed ? (
            <div className="st-msg is-assistant st-failed" role="alert">
              <p>Morpheus couldn't reply just now.</p>
              <p className="st-failed-sub">Your message is kept.</p>
              <div className="st-failed-row">
                <button type="button" className="cc-btn-quiet st-copy" onClick={retrySend} disabled={busy}>Try again</button>
                {failed.text ? <CopyReply text={failed.text} label="Copy your message" word="Copy message" /> : null}
              </div>
            </div>
          ) : null}
          {error ? <p role="alert" className="splash-error">{error}</p> : null}
        </div>
        {attached ? (
          <div className="st-attach" data-testid="composer-attachment">
            <span>{attached.name} · {attached.words.toLocaleString()} words</span>
            <button type="button" aria-label="Remove the attached script" onClick={() => setAttached(null)} disabled={busy}>×</button>
          </div>
        ) : null}
        <form ref={form} className="splash-field st-composer" onSubmit={send}>
          <input ref={picker} type="file" accept=".txt,.fountain,.md,text/plain" hidden data-testid="attach-input"
            onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void attachFile(f); }} />
          <button type="button" className="st-attach-btn is-quiet" aria-label="Attach a script" title="Attach a script (.txt)" disabled={busy} onClick={() => picker.current?.click()} data-testid="attach-script">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11.5 12.5 19a5 5 0 0 1-7-7l8-8a3.3 3.3 0 0 1 4.7 4.7l-8 8a1.7 1.7 0 0 1-2.4-2.4l7.3-7.3" /></svg>
          </button>
          <textarea ref={box} rows={1} value={draft} placeholder={busy ? 'Write your next message…' : 'Message Morpheus'} aria-label="Message Morpheus" data-testid="studio-input"
            onChange={e => { setDraft(e.target.value); const t = e.currentTarget; t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 200) + 'px'; }}
            onPaste={e => { const t = e.clipboardData.getData('text/plain'); if (t.length >= PASTE_AS_SCRIPT) { e.preventDefault(); attachText('Pasted script', t); } }}
            onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
          {busy
            ? <button key="stop" type="button" className="st-send st-stop" aria-label="Stop reply" title="Stop" onClick={stopReply} data-testid="studio-stop"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="2" /></svg></button>
            : <button key="send" type="submit" className="st-send" aria-label="Send" title="Send" disabled={!draft.trim() && !attached} data-testid="studio-send"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6" /></svg></button>}
        </form>
      </section>
      <section className="st-panel" aria-label="Project views">
        <Tabs className="st-tabs st-ptabs" label="Project view" prefix="st-tab-" items={PANEL_TABS} value={tab} controls={() => 'st-tabpanel'} onChange={setTab} />
        <div className="st-panel-body" role="tabpanel" id="st-tabpanel" aria-labelledby={'st-tab-' + tab}>
          <div className="st-pane" hidden={!graphShown}><GraphPanel token={token} project={project} /></div>
          {seen.video ? (
            <div className="st-pane" hidden={!showing('video')}>
              <EditorPanel token={token} project={project} onAsk={ask} />
            </div>
          ) : null}
          {seen.comic ? <div className="st-pane" hidden={!showing('comic')}><ComicPanel token={token} project={project} onAsk={ask} /></div> : null}
        </div>
      </section>
    </div>
  );
}
