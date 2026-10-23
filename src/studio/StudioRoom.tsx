import { useEffect, useRef, useState, type FormEvent } from 'react';
import { GraphNavigator, type Graph } from '../vendor/graph-navigator/graph-navigator.js';
import '../vendor/graph-navigator/graph-navigator.css';
import { callTool, readEvents } from './api';

type ToolChip = { id: string; name: string; state: 'running' | 'ok' | 'failed'; text?: string; structured?: { run_id?: string; project_id?: string; status?: string } | null };
type Message = { role: 'user' | 'assistant'; content: string; tools: ToolChip[] };
type Change<T> = { upsert: T[]; remove: string[] };
type Patch = { project: Graph['project']; base: string; revision: string; nodes: Change<Graph['nodes'][number]>; timepoints: Change<Graph['timepoints'][number]>; edges: Change<Graph['edges'][number]> };
type Workspace = { workspace_id?: string; id?: string; name?: string; output?: string };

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

/** A project's workspaces of one kind, read live; each output shows its own state from the service. */
function OutputPanel({ token, project, kind }: { token: string; project: string; kind: 'video' | 'comic' }) {
  const [workspaces, setWorkspaces] = useState<Workspace[] | null>(null);
  const [error, setError] = useState('');
  const [state, setState] = useState<Record<string, string>>({});
  useEffect(() => {
    callTool<{ workspaces?: Workspace[] }>(token, 'sa', 'story_atom_workspace', { project_id: project, action: 'list' })
      .then(r => setWorkspaces((r.data.workspaces ?? []).filter(w => (kind === 'comic') === (w.output === 'comic'))))
      .catch(e => setError(e.message));
  }, [token, project, kind]);
  const read = (w: Workspace) => {
    const id = w.workspace_id ?? w.id ?? '';
    setState(s => ({ ...s, [id]: 'Reading…' }));
    callTool(token, 'sdk', 'morpheus_read_assembly', { project_id: project, workspace_id: id })
      .then(r => setState(s => ({ ...s, [id]: r.text || JSON.stringify(r.data) })))
      .catch(e => setState(s => ({ ...s, [id]: e.message })));
  };
  if (error) return <p role="alert" className="splash-error st-pad">{error}</p>;
  if (!workspaces) return <p role="status" className="splash-hint st-pad">Reading workspaces…</p>;
  if (!workspaces.length) return <p className="splash-hint st-pad">No {kind === 'comic' ? 'comic' : 'video'} workspace yet. Ask the operator to create one.</p>;
  return (
    <ul className="st-outputs">
      {workspaces.map(w => {
        const id = w.workspace_id ?? w.id ?? '';
        return (
          <li key={id}>
            <div><strong>{w.name || id}</strong><small>{w.output}</small></div>
            <button type="button" className="cc-btn-quiet" onClick={() => read(w)}>{kind === 'comic' ? 'Pages and export' : 'Assembly'}</button>
            {state[id] ? <pre>{state[id]}</pre> : null}
          </li>
        );
      })}
    </ul>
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
      <p>Runs the Story Atom pregraph on Replicate with your credit: every time point extracted in parallel, then the cleanup windows.</p>
      {state === 'waiting' || state === 'busy' ? (
        <div className="cc-actions">
          <button type="button" className="cc-btn-quiet" disabled={state === 'busy'} onClick={() => act(false)}>Not yet</button>
          <button type="button" className="splash-button" disabled={state === 'busy'} onClick={() => act(true)} data-testid="approve-build">Approve</button>
        </div>
      ) : <p role="status" className={state === 'approved' || state === 'declined' ? 'st-approve-done' : 'splash-error'}>{state === 'approved' ? 'Approved. The graph is building.' : state === 'declined' ? 'Not started.' : state}</p>}
    </div>
  );
}

/** One project: the operator chat beside the Graph Navigator, the Video Editor and the Comic output. */
export function StudioRoom({ token, project }: { token: string; project: string }) {
  const [tab, setTab] = useState<'graph' | 'video' | 'comic'>('graph');
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [name, setName] = useState(project);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }); }, [messages]);
  useEffect(() => {
    callTool<{ name?: string }>(token, 'sa', 'story_atom_projects', { action: 'open', project_id: project })
      .then(r => { if (r.data.name) setName(r.data.name); }).catch(() => undefined);
  }, [token, project]);

  const send = (e: FormEvent) => {
    e.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    const history = [...messages, { role: 'user' as const, content: text, tools: [] }];
    setMessages([...history, { role: 'assistant', content: '', tools: [] }]);
    setDraft(''); setBusy(true); setError('');
    const update = (fn: (m: Message) => Message) => setMessages(all => [...all.slice(0, -1), fn(all[all.length - 1])]);
    const stop = new AbortController();
    readEvents('/studio-api/chat', { token, method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project, messages: history.map(m => ({ role: m.role, content: m.content })) }) }, (event, data) => {
      const d = data as { delta?: string; id?: string; name?: string; ok?: boolean; text?: string; message?: string; structured?: ToolChip['structured'] };
      if (event === 'text') update(m => ({ ...m, content: m.content + (d.delta ?? '') }));
      else if (event === 'tool') update(m => ({ ...m, tools: [...m.tools, { id: d.id ?? '', name: d.name ?? '', state: 'running' }] }));
      else if (event === 'tool_result') update(m => ({ ...m, tools: m.tools.map(t => t.id === d.id ? { ...t, state: d.ok ? 'ok' : 'failed', text: d.text, structured: d.structured } : t) }));
      else if (event === 'error') setError(d.message ?? 'The Morpheus agent stopped.');
    }, stop.signal).catch(err => setError(err.message)).finally(() => setBusy(false));
  };

  return (
    <div className="st-room" data-testid="studio-room">
      <section className="st-chat" aria-label="Chat">
        <header className="st-chat-head"><strong>{name}</strong><small>Morpheus agent · Grok on xAI · Story Atom + Morpheus Wire tools</small></header>
        <div className="st-messages">
          {messages.length ? null : <p className="splash-hint">Tell the Morpheus agent what you're making, add a source, or ask where the project stands.</p>}
          {messages.map((m, i) => (
            <div key={i} className={'st-msg is-' + m.role}>
              {m.content ? <p>{m.content}</p> : null}
              {m.tools.length ? <div className="st-tools">{m.tools.map(t => <span key={t.id} className={'st-tool is-' + t.state} title={t.text}>{t.name}</span>)}</div> : null}
              {m.tools.filter(t => t.structured?.status === 'awaiting_approval' && t.structured.run_id).map(t => <ApproveRun key={t.id} token={token} run={t.structured!.run_id!} />)}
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
          {tab === 'graph' ? <GraphPanel token={token} project={project} /> : <OutputPanel token={token} project={project} kind={tab} />}
        </div>
      </section>
    </div>
  );
}
