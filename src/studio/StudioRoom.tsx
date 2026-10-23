import { useEffect, useRef, useState, type FormEvent } from 'react';
import { GraphNavigator, type Graph } from '../vendor/graph-navigator/graph-navigator.js';
import '../vendor/graph-navigator/graph-navigator.css';
import { ComicPanel } from './ComicPanel';
import { readEvents, studio, type ChatMessage, type ChatTool, type StudioProject } from './api';

type ToolChip = Omit<ChatTool, 'state'> & { state: 'running' | 'ok' | 'failed' };
type Message = Omit<ChatMessage, 'tools'> & { tools: ToolChip[] };
const TOOL_LABELS: Record<string, string> = { projects: 'Projects', add_source: 'Add source', graph_find: 'Search graph', graph_node: 'Read node', graph_window: 'Read time points', graph_flags: 'Flags', build_graph: 'Build graph', build_graph_status: 'Build status', workspace: 'Workspaces', media: 'Media', wave: 'Spending estimate', read_skill: 'Read guide' };
const toolLabel = (name: string) => TOOL_LABELS[name] ?? name;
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
function GraphPanel({ token, project }: { token: string; project: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState('Opening the graph…');
  useEffect(() => {
    if (!box.current) return;
    const nav = new GraphNavigator(box.current, {});
    const stop = new AbortController();
    let graph: Graph | null = null, revision = '', wait = 1000;
    const run = async () => {
      while (!stop.signal.aborted) {
        try {
          await readEvents('/studio-api/stream?project=' + encodeURIComponent(project), { token }, (event, data) => {
            if (event === 'snapshot') {
              const d = data as { revision: string; graph: Graph };
              graph = d.graph; revision = d.revision; wait = 1000; setStatus('');
              void nav.load(graph, undefined);
            } else if (event === 'patch') {
              const d = data as Patch;
              if (!graph || d.base !== revision) throw Error('revision gap');
              graph = { ...graph, project: d.project, nodes: apply(graph.nodes, d.nodes, x => x.id),
                timepoints: apply(graph.timepoints, d.timepoints, x => x.id).sort((a, b) => a.index - b.index), edges: apply(graph.edges, d.edges, edgeKey) };
              revision = d.revision;
              void nav.load(graph, nav.captureView());
            }
          }, stop.signal);
        } catch (e) {
          if (stop.signal.aborted) return;
          setStatus(graph ? 'Live view reconnecting; showing the last graph.' : (e instanceof Error ? e.message : 'The graph did not open.'));
        }
        await new Promise(r => setTimeout(r, wait));
        wait = Math.min(wait * 2, 30000);
      }
    };
    void run();
    return () => { stop.abort(); if (box.current) box.current.replaceChildren(); };
  }, [token, project]);
  return (
    <div className="st-graph">
      <div ref={box} className="st-graph-root" />
      {status ? <p className="st-graph-status" role="status">{status}</p> : null}
    </div>
  );
}

/** The person's approval for a graph build the Morpheus agent asked for: nothing spends until Approve. */
function ApproveRun({ token, run }: { token: string; run: string }) {
  const [state, setState] = useState<'waiting' | 'busy' | 'approved' | 'declined' | string>('waiting');
  const act = (approve: boolean) => {
    setState('busy');
    fetch('/studio-api/pregraph/' + encodeURIComponent(run) + (approve ? '/approve' : ''), { method: approve ? 'POST' : 'DELETE', headers: { Authorization: 'Bearer ' + token } })
      .then(async r => { const b = await r.json().catch(() => ({})) as { error?: string }; if (!r.ok) throw Error(b.error || 'It did not go through.'); setState(approve ? 'approved' : 'declined'); })
      .catch(e => setState(e.message));
  };
  return (
    <div className="st-approve" role="group" aria-label="Approve the graph build">
      <strong>Build the graph</strong>
      <p>Reads your script in small pieces at the same time, then connects everything into the graph. This uses credit.</p>
      {state === 'waiting' || state === 'busy' ? (
        <div className="cc-actions">
          <button type="button" className="cc-btn-quiet" disabled={state === 'busy'} onClick={() => act(false)}>Not yet</button>
          <button type="button" className="splash-button" disabled={state === 'busy'} onClick={() => act(true)} data-testid="approve-build">Approve</button>
        </div>
      ) : <p role="status" className={state === 'approved' || state === 'declined' ? 'st-approve-done' : 'splash-error'}>{state === 'approved' ? 'Approved. The graph is building.' : state === 'declined' ? 'Not started.' : state}</p>}
    </div>
  );
}

/** A wave spend the agent asked for: the person approves on Morpheus Wire's own page; the chat can never approve. */
function ApproveSpend({ url, estimate }: { url: string; estimate?: number }) {
  return (
    <div className="st-approve" role="group" aria-label="Approve spending">
      <strong>Approve spending</strong>
      {typeof estimate === 'number' ? <p>Estimate: {estimate} credits</p> : null}
      <a className="splash-button st-approve-link" href={url} target="_blank" rel="noopener noreferrer" data-testid="approve-spend">Review and approve</a>
      <small>Nothing is spent until you approve.</small>
    </div>
  );
}
const approvalUrl = (t: ToolChip) => { const u = t.structured?.approval_url; return typeof u === 'string' && /^https:\/\//i.test(u) ? u : null; };

/** One project: the operator chat beside the Graph Navigator, the Video Editor and the Comic output. */
export function StudioRoom({ token, project }: { token: string; project: string }) {
  const [tab, setTab] = useState<'graph' | 'video' | 'comic'>('graph');
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [name, setName] = useState(project);
  const [loading, setLoading] = useState(true);
  const end = useRef<HTMLDivElement>(null);
  const turn = useRef<AbortController | null>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }); }, [messages]);
  useEffect(() => {
    let live = true;
    setName(project); setMessages([]); setError(''); setBusy(false); setLoading(true);
    studio<StudioProject>(token, '/projects/' + encodeURIComponent(project))
      .then(p => { if (live && p.name) setName(p.name); }).catch(() => undefined);
    studio<{ messages?: ChatMessage[] }>(token, '/chat?project=' + encodeURIComponent(project))
      .then(r => { if (live) setMessages((r.messages ?? []).map(m => ({ ...m, tools: m.tools ?? [] }))); })
      .catch(() => { if (live) setError('The earlier conversation could not be loaded.'); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; turn.current?.abort(); turn.current = null; };
  }, [token, project]);

  const reset = () => {
    if (busy || !window.confirm('Start a new conversation? The current one will be cleared.')) return;
    setError('');
    studio<{ ok: boolean }>(token, '/chat?project=' + encodeURIComponent(project), { method: 'DELETE' })
      .then(() => setMessages([])).catch(e => setError(e.message));
  };

  const send = (e: FormEvent) => {
    e.preventDefault();
    const text = draft.trim();
    if (!text || busy || loading) return;
    const history = [...messages, { role: 'user' as const, content: text, tools: [] }];
    setMessages([...history, { role: 'assistant', content: '', tools: [] }]);
    setDraft(''); setBusy(true); setError('');
    const update = (fn: (m: Message) => Message) => setMessages(all => all.length ? [...all.slice(0, -1), fn(all[all.length - 1])] : all);
    const stop = new AbortController();
    turn.current = stop;
    readEvents('/studio-api/chat', { token, method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project, text }) }, (event, data) => {
      if (stop.signal.aborted) return;
      const d = data as { delta?: string; id?: string; name?: string; ok?: boolean; text?: string; message?: string; structured?: ToolChip['structured'] };
      if (event === 'text') update(m => ({ ...m, content: m.content + (d.delta ?? '') }));
      else if (event === 'tool') update(m => ({ ...m, tools: [...m.tools, { id: d.id ?? '', name: d.name ?? '', state: 'running' }] }));
      else if (event === 'tool_result') update(m => ({ ...m, tools: m.tools.map(t => t.id === d.id ? { ...t, state: d.ok ? 'ok' : 'failed', text: d.text, structured: d.structured } : t) }));
      else if (event === 'error') setError(d.message ?? 'The Morpheus agent stopped.');
    }, stop.signal)
      .catch(err => {
        if (stop.signal.aborted || (err instanceof DOMException && err.name === 'AbortError')) return;
        const msg = err instanceof Error ? err.message : '';
        if (msg === 'chat_busy') { setMessages(all => all.slice(0, -2)); setDraft(text); setError('The agent is still answering. Try again in a moment.'); }
        else setError(msg || 'The Morpheus agent stopped.');
      })
      .finally(() => { if (!stop.signal.aborted) setBusy(false); if (turn.current === stop) turn.current = null; });
  };

  return (
    <div className="st-room" data-testid="studio-room">
      <section className="st-chat" aria-label="Chat">
        <header className="st-chat-head"><strong>{name}</strong><small>Morpheus agent · Grok on xAI</small>
          <button type="button" className="cc-btn-quiet st-chat-new" onClick={reset} disabled={busy || loading} data-testid="studio-new-conversation">New conversation</button></header>
        <div className="st-messages">
          {loading ? <p role="status" className="splash-hint">Loading the conversation…</p> : null}
          {messages.length || loading ? null : <p className="splash-hint">Tell the Morpheus agent what you're making, add a source, or ask where the project stands.</p>}
          {messages.map((m, i) => (
            <div key={i} className={'st-msg is-' + m.role}>
              {m.content ? <p>{m.content}</p> : null}
              {m.tools.length ? <div className="st-tools">{m.tools.map(t => <span key={t.id} className={'st-tool is-' + t.state} title={t.text}>{toolLabel(t.name)}</span>)}</div> : null}
              {m.tools.filter(t => t.structured?.status === 'awaiting_approval' && typeof t.structured.run_id === 'string').map(t => <ApproveRun key={t.id} token={token} run={t.structured!.run_id as string} />)}
              {m.tools.filter(approvalUrl).map(t => <ApproveSpend key={t.id} url={approvalUrl(t)!} estimate={typeof t.structured?.estimate_credits === 'number' ? t.structured.estimate_credits : undefined} />)}
            </div>
          ))}
          {error ? <p role="alert" className="splash-error">{error}</p> : null}
          <div ref={end} />
        </div>
        <form className="splash-field st-composer" onSubmit={send}>
          <input value={draft} onChange={e => setDraft(e.target.value)} placeholder="Message the Morpheus agent" aria-label="Message the Morpheus agent" disabled={busy} data-testid="studio-input" />
          <button aria-label="Send" disabled={busy || !draft.trim()} data-testid="studio-send"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6" /></svg></button>
        </form>
      </section>
      <section className="st-panel" aria-label="Project views">
        <div className="cc-tabs st-tabs" role="tablist" aria-label="Project view">
          {(['graph', 'video', 'comic'] as const).map(id => (
            <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}>{id === 'graph' ? 'Graph Navigator' : id === 'video' ? 'Video Editor' : 'Comic'}</button>
          ))}
        </div>
        <div className="st-panel-body">
          {tab === 'graph' ? <GraphPanel token={token} project={project} />
            : tab === 'comic' ? <ComicPanel token={token} project={project} />
            : <p className="splash-hint st-pad">The video editor arrives in a later update.</p>}
        </div>
      </section>
    </div>
  );
}
