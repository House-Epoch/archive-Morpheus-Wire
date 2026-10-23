import { useEffect, useRef, useState, type FormEvent } from 'react';
import { GraphNavigator, type Graph } from '../vendor/graph-navigator/graph-navigator.js';
import '../vendor/graph-navigator/graph-navigator.css';
import { ComicPanel } from './ComicPanel';
import { readEvents, studio, type ChatMessage, type ChatTool, type StudioProject } from './api';

type ToolChip = Omit<ChatTool, 'state'> & { state: 'running' | 'ok' | 'failed' };
type Message = Omit<ChatMessage, 'tools'> & { tools: ToolChip[] };
const TOOL_LABELS: Record<string, string> = { projects: 'Projects', add_source: 'Add source', graph_find: 'Search graph', graph_node: 'Read node', graph_window: 'Read time points', graph_flags: 'Flags', build_graph: 'Build graph', build_graph_status: 'Build status', workspace: 'Workspaces', media: 'Media', wave: 'Spending estimate', read_skill: 'Read guide' };
const toolLabel = (name: string) => TOOL_LABELS[name] ?? name;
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
          // Story Atom sends a keep-alive about every 10 s, so 35 s of silence means the stream is dead.
          await readEvents('/studio-api/stream?project=' + encodeURIComponent(project), { token, idleMs: 35000 }, (event, data) => {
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
  const box = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [attached, setAttached] = useState<Attached | null>(null);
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
    const source = attached;
    if ((!text && !source) || busy || loading) return;
    const shown = text || (source ? 'Here is my script.' : '');
    const history = [...messages, { role: 'user' as const, content: shown, tools: [], ...(source ? { attachment: { name: source.name, words: source.words } } : {}) }];
    setMessages([...history, { role: 'assistant', content: '', tools: [] }]);
    setDraft(''); setAttached(null); setBusy(true); setError('');
    if (box.current) box.current.style.height = '';
    const update = (fn: (m: Message) => Message) => setMessages(all => all.length ? [...all.slice(0, -1), fn(all[all.length - 1])] : all);
    const stop = new AbortController();
    turn.current = stop;
    readEvents('/studio-api/chat', { token, method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project, text, ...(source ? { source: { name: source.name, text: source.text } } : {}) }) }, (event, data) => {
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
        if (msg === 'chat_busy') { setMessages(all => all.slice(0, -2)); setDraft(text); setAttached(source); setError('The agent is still answering. Try again in a moment.'); }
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
              {m.attachment ? <span className="st-attach is-sent" data-testid="chat-attachment">{m.attachment.name} · {m.attachment.words.toLocaleString()} words</span> : null}
              {m.content ? <p>{m.content}</p> : null}
              {m.tools.length ? <div className="st-tools">{m.tools.map(t => <span key={t.id} className={'st-tool is-' + t.state} title={t.text}>{toolLabel(t.name)}</span>)}</div> : null}
              {m.tools.filter(t => t.structured?.status === 'awaiting_approval' && typeof t.structured.run_id === 'string').map(t => <ApproveRun key={t.id} token={token} run={t.structured!.run_id as string} />)}
              {m.tools.filter(approvalUrl).map(t => <ApproveSpend key={t.id} url={approvalUrl(t)!} estimate={typeof t.structured?.estimate_credits === 'number' ? t.structured.estimate_credits : undefined} />)}
            </div>
          ))}
          {error ? <p role="alert" className="splash-error">{error}</p> : null}
          <div ref={end} />
        </div>
        {attached ? (
          <div className="st-attach" data-testid="composer-attachment">
            <span>{attached.name} · {attached.words.toLocaleString()} words</span>
            <button type="button" aria-label="Remove the attached script" onClick={() => setAttached(null)} disabled={busy}>×</button>
          </div>
        ) : null}
        <form className="splash-field st-composer" onSubmit={send}>
          <input ref={picker} type="file" accept=".txt,.fountain,.md,text/plain" hidden data-testid="attach-input"
            onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) void attachFile(f); }} />
          <button type="button" className="st-attach-btn" aria-label="Attach a script" title="Attach a script (.txt)" disabled={busy} onClick={() => picker.current?.click()} data-testid="attach-script">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11.5 12.5 19a5 5 0 0 1-7-7l8-8a3.3 3.3 0 0 1 4.7 4.7l-8 8a1.7 1.7 0 0 1-2.4-2.4l7.3-7.3" /></svg>
          </button>
          <textarea ref={box} rows={1} value={draft} placeholder="Message the Morpheus agent" aria-label="Message the Morpheus agent" disabled={busy} data-testid="studio-input"
            onChange={e => { setDraft(e.target.value); const t = e.currentTarget; t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 200) + 'px'; }}
            onPaste={e => { const t = e.clipboardData.getData('text/plain'); if (t.length >= PASTE_AS_SCRIPT) { e.preventDefault(); attachText('Pasted script', t); } }}
            onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
          <button aria-label="Send" disabled={busy || (!draft.trim() && !attached)} data-testid="studio-send"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6" /></svg></button>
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
