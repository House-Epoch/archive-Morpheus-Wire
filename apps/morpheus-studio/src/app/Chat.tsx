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

  /** "Codex GPT-6 Sol" / "Codex" (no model chosen = the CLI's own default). */
  const label = (provider: string, model?: string | null) => {
    const p = providers.find(x => x.provider === provider);
    const m = model ? p?.models?.find(x => x.id === model)?.label ?? model : '';
    return shortName(provider, p?.name) + (m ? ' ' + m : '');
  };
  const effortsFor = (provider?: string, model?: string): string[] => {
    const ms = providers.find(x => x.provider === provider)?.models ?? [];
    const m = ms.find(x => x.id === model);
    const set = new Set(m ? m.efforts : ms.flatMap(x => x.efforts));
    return EFFORTS.filter(x => set.has(x));
  };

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
    if (e.type === 'stage1_cancelled') add({ role: 'activity', text: `Extraction cancelled; ${e.applied} of ${e.total} moments are in the graph, saved replies will be reused` });
    if (e.type === 'stage2_cancelled') add({ role: 'activity', text: 'Alignment cancelled' });
    if (e.type === 'stage2_start') add({ role: 'activity', text: `Aligning the graph with ${label(e.provider, e.model)}${e.effort ? ' · ' + e.effort : ''}` });
    if (e.type === 'stage2_done') add({ role: e.status === 'ok' ? 'director' : 'error', text: e.text || `Stage 2 ended at ${e.stage}` });
  }, [lastEvent, project.id]);

  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: 'smooth' }); }, [lines]);

  const send = async () => {
    const t = text.trim();
    if (!t || busy) return;
    setText(''); add({ role: 'user', text: t }); setBusy(true);
    try { await engine.send(project.id, t); } catch (e: any) { setBusy(false); add({ role: 'error', text: e.message }); }
  };
  const choose = async (provider: string, model: string | undefined, effort?: string) => {
    const ok = effortsFor(provider, model);
    const want = effort ?? sel?.effort ?? 'medium';
    const next = { provider, model, effort: ok.length ? (ok.includes(want) ? want : ok.includes('medium') ? 'medium' : ok[0]) : undefined };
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
          <select className="mw-select" value={sel ? sel.provider + '|' + (sel.model ?? '') : ''} title="Provider and model for this project's chat. Stage 2 works best with a strong model such as Opus."
            onChange={e => { const [p, m] = e.target.value.split('|'); choose(p, m || undefined); }}>
            {!sel && <option value="">Model: auto</option>}
            {connected.map(p => (
              <optgroup key={p.provider} label={shortName(p.provider, p.name)}>
                <option value={p.provider + '|'}>{shortName(p.provider, p.name)} default</option>
                {(p.models ?? []).map(m => <option key={m.id} value={p.provider + '|' + m.id}>{m.label}</option>)}
              </optgroup>
            ))}
          </select>
          <select className="mw-select" value={sel?.effort ?? 'medium'} disabled={!sel || !effortsFor(sel.provider, sel.model).length} onChange={e => sel && choose(sel.provider, sel.model, e.target.value)} title="Reasoning effort">
            {(sel ? effortsFor(sel.provider, sel.model) : EFFORTS).map(x => <option key={x} value={x}>{x}</option>)}
          </select>
          {sel && <span className="mw-activity" style={{ fontSize: 11.5 }} data-testid="chat-selection">{label(sel.provider, sel.model)}{sel.effort ? ' · ' + sel.effort : ''}</span>}
          <span className="mw-muted mw-model-hint" style={{ fontSize: 11 }} data-testid="model-hint">Stage 2 works best with a strong model such as Opus.</span>
          <button className="mw-send" onClick={send} disabled={busy || !text.trim()} aria-label="Send">↑</button>
        </div>
      </div>
    </section>
  );
}
