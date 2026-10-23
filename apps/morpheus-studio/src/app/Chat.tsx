import { useEffect, useRef, useState } from 'react';
import { engine, type EngineEvent, type Project, type Provider } from '../lib/engine';
import { BrandMark } from '../components/studio/BrandMark';
import { shortName, EFFORTS } from '../lib/names';

type Line = { id: string; role: 'user' | 'director' | 'activity' | 'error'; text: string };

/** The project's one persistent conversation, driven through the person's own CLI with the local tools. */
export function Chat({ project, providers, lastEvent, hasSource, onSourceAdded, onSelectionChanged }: {
  project: Project; providers: Provider[]; lastEvent: EngineEvent | null; hasSource: boolean; onSourceAdded: () => void; onSelectionChanged?: () => void;
}) {
  const [lines, setLines] = useState<Line[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState<{ provider: string; model?: string; effort?: string } | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const add = (l: Omit<Line, 'id'>) => setLines(ls => [...ls, { ...l, id: Math.random().toString(36).slice(2) }]);
  const connected = providers.filter(p => p.state === 'connected' && p.mcp);   // the director needs a CLI that can load the project's tools

  useEffect(() => {
    engine.chat(project.id).then(c => {
      setSel(c.selection ? { provider: c.selection.provider, model: c.selection.model, effort: c.selection.reasoningEffort } : null);
      setLines(c.history.flatMap((h: any, i: number) => [
        { id: 'u' + i, role: 'user' as const, text: h.userInput ?? '' },
        { id: 'd' + i, role: (h.result?.status && h.result.status !== 'ok' ? 'error' : 'director') as Line['role'], text: h.result?.text || h.result?.error?.message || '' },
      ]).filter(l => l.text));
    }).catch(() => {});
  }, [project.id]);

  const seen = useRef(new Set<string>());
  useEffect(() => {
    const e = lastEvent;
    if (!e || e.project !== project.id) return;
    const key = e.type + ':' + e.at;   // each engine event is shown once, however often React re-runs this effect
    if (seen.current.has(key)) return;
    seen.current.add(key);
    if (e.type === 'chat_reply') { setBusy(false); add({ role: e.status === 'ok' ? 'director' : 'error', text: e.text || e.error?.message || 'No reply.' }); }
    if (e.type === 'chat_error') { setBusy(false); add({ role: 'error', text: e.error }); }
    if (e.type === 'chat_resume') add({ role: 'activity', text: `Picking up ${e.queued} queued task${e.queued === 1 ? '' : 's'}` });
    if (e.type === 'source_added') add({ role: 'activity', text: `Added ${e.file}; cutting it into moments` });
    if (e.type === 'stage1_start') add({ role: 'activity', text: `Extracting ${e.remaining} moments with ${e.cap} workers` });
    if (e.type === 'stage1_done') add({ role: 'activity', text: `Extracted ${e.this_run} moments · ${e.written} writes · ${e.rejected} rejected · ${e.flagged} flagged` });
    if (e.type === 'stage1_cancelled') add({ role: 'activity', text: `Extraction cancelled; ${e.judged} moments are saved and will be reused` });
    if (e.type === 'stage2_cancelled') add({ role: 'activity', text: 'Alignment cancelled' });
    if (e.type === 'stage2_start') add({ role: 'activity', text: `Aligning the graph with ${e.provider}` });
    if (e.type === 'stage2_done') add({ role: e.status === 'ok' ? 'director' : 'error', text: e.text || `Stage 2 ended at ${e.stage}` });
  }, [lastEvent, project.id]);

  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: 'smooth' }); }, [lines]);

  const send = async () => {
    const t = text.trim();
    if (!t || busy) return;
    setText(''); add({ role: 'user', text: t }); setBusy(true);
    try { await engine.send(project.id, t); } catch (e: any) { setBusy(false); add({ role: 'error', text: e.message }); }
  };
  const choose = async (provider: string, effort?: string) => {
    const next = { provider, model: provider === 'codex' ? 'gpt-6-luna' : undefined, effort: effort ?? sel?.effort ?? 'medium' };
    const prev = sel;
    setSel(next);   // show the choice at once; roll back if the engine refuses it
    try { await engine.select(project.id, next); onSelectionChanged?.(); } catch (e: any) { setSel(prev); add({ role: 'error', text: e.message }); }
  };
  const attach = async (f: File) => {
    add({ role: 'activity', text: `Reading ${f.name}…` });
    try { await engine.addSource(project.id, f); onSourceAdded(); } catch (e: any) { add({ role: 'error', text: e.message }); }
  };

  return (
    <section className="mw-chat">
      <div className="mw-chat-scroll" ref={scroller}>
        {!lines.length && (
          <div className="mw-chat-empty">
            <BrandMark size={40} />
            <p>{hasSource ? 'Ask the director to work on the story graph or make media.' : 'Attach a script, treatment or song to begin.'}</p>
          </div>
        )}
        {lines.map(l => l.role === 'user' ? <div key={l.id} className="mw-msg-user">{l.text}</div>
          : l.role === 'activity' ? <div key={l.id} className="mw-activity"><i className="mw-dot" />{l.text}</div>
          : <div key={l.id} className={'mw-msg-director' + (l.role === 'error' ? ' is-error' : '')}><span className="mw-avatar">M</span><div>{l.text}</div></div>)}
        {busy && <div className="mw-activity is-live"><i className="mw-dot" />The director is working…</div>}
      </div>
      <div className="mw-composer">
        <textarea value={text} placeholder="Tell the director what to make next…" rows={2}
          onChange={e => setText(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } }} />
        <div className="mw-composer-row">
          <button className="mw-link" onClick={() => file.current?.click()}>⊕ Attach</button>
          <input ref={file} type="file" hidden onChange={e => { const f = e.target.files?.[0]; if (f) attach(f); e.target.value = ''; }} />
          <select className="mw-select" value={sel?.provider ?? ''} onChange={e => choose(e.target.value)} title="Model for this project's chat">
            {!sel && <option value="">Model: auto</option>}
            {connected.map(p => <option key={p.provider} value={p.provider}>{shortName(p.provider, p.name)}</option>)}
          </select>
          <select className="mw-select" value={sel?.effort ?? 'medium'} disabled={!sel} onChange={e => sel && choose(sel.provider, e.target.value)} title="Reasoning effort">
            {EFFORTS.map(x => <option key={x} value={x}>{x}</option>)}
          </select>
          <button className="mw-send" onClick={send} disabled={busy || !text.trim()} aria-label="Send">↑</button>
        </div>
      </div>
    </section>
  );
}
