import { forwardRef, useEffect, useImperativeHandle, useRef, useState, type FormEvent } from 'react';
import { engine, type EngineEvent, type Project, type Provider } from '../lib/engine';
import { shortName, EFFORTS } from '../lib/names';
import { AssistantText, UserText } from './studio/ChatText';
import { nextSteps } from './studio/chat-text';

/** One entry in the conversation. Activity lines are the engine's own progress, shown as Cloud Studio's status chips. */
type Line =
  | { id: string; role: 'user'; text: string }
  | { id: string; role: 'assistant'; text: string }
  | { id: string; role: 'failed'; text: string; error: string }
  | { id: string; role: 'activity'; text: string; state: 'ok' | 'running' | 'failed' };

type NewLine = Line extends infer L ? (L extends Line ? Omit<L, 'id'> : never) : never;
export type ChatHandle = { ask: (text: string) => void };

/** Status pill for the engine's progress, in Cloud Studio's chip style. */
function Chip({ line }: { line: Extract<Line, { role: 'activity' }> }) {
  return (
    <span className={'st-tool is-' + line.state}>
      <i className="st-tool-ico" aria-hidden="true">{line.state === 'ok' ? '✓' : line.state === 'failed' ? '!' : ''}</i>{line.text}
    </span>
  );
}

/** A quiet action that copies text and says "Copied" for a moment (Cloud Studio's CopyReply). */
function CopyReply({ text, label = 'Copy this reply', word = 'Copy' }: { text: string; label?: string; word?: string }) {
  const [done, setDone] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const copy = () => {
    const ok = () => { setDone(true); clearTimeout(timer.current); timer.current = setTimeout(() => setDone(false), 1500); };
    if (navigator.clipboard?.writeText) navigator.clipboard.writeText(text).then(ok, () => undefined);
  };
  return <button type="button" className="cc-btn-quiet st-copy" onClick={copy} aria-label={label}>
    <svg viewBox="0 0 24 24" aria-hidden="true">{done ? <path d="m5 12.5 4.5 4.5L19 7.5" /> : <><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V6a2 2 0 0 1 2-2h8" /></>}</svg>
    <span aria-live="polite">{done ? 'Copied' : word}</span></button>;
}
const plain = (t: string) => t.replace(/\*\*(.+?)\*\*/g, '$1').replace(/`([^`]+)`/g, '$1').replace(/^#{1,3}\s+/gm, '').trim();

/** The project's one persistent conversation, driven through the person's own CLI with the local tools. Design: Cloud Studio's chat column. */
export const Chat = forwardRef<ChatHandle, {
  project: Project; providers: Provider[]; lastEvent: EngineEvent | null; hasSource: boolean; onSourceAdded: () => void; onSelectionChanged?: () => void;
}>(function Chat({ project, providers, lastEvent, hasSource, onSourceAdded, onSelectionChanged }, ref) {
  const [lines, setLines] = useState<Line[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [sel, setSel] = useState<{ provider: string; model?: string; effort?: string } | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const stick = useRef(true);
  const [scrolled, setScrolled] = useState(false);
  const [aboveEnd, setAboveEnd] = useState(false);
  const add = (l: NewLine) => setLines(ls => [...ls, { ...l, id: Math.random().toString(36).slice(2) } as Line]);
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
    let live = true;
    stick.current = true; setLines([]); setError(''); setBusy(false); setLoading(true);
    engine.chat(project.id).then(c => {
      if (!live) return;
      setSel(c.selection ? { provider: c.selection.provider, model: c.selection.model, effort: c.selection.reasoningEffort } : null);
      setLines(c.history.flatMap((h: any, i: number): Line[] => {
        const failed = h.result?.status && h.result.status !== 'ok';
        const user: Line = { id: 'u' + i, role: 'user', text: h.userInput ?? '' };
        const reply: Line = failed ? { id: 'd' + i, role: 'failed', text: h.userInput ?? '', error: h.result?.error?.message || h.result?.text || '' }
          : { id: 'd' + i, role: 'assistant', text: h.result?.text || '' };
        return [user, reply];
      }).filter(l => l.role === 'failed' || l.text));
    }).catch(() => { if (live) setError('The earlier conversation could not be loaded.'); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [project.id]);

  const linesNow = useRef(lines);
  useEffect(() => { linesNow.current = lines; }, [lines]);
  const seen = useRef(new Set<string>());
  useEffect(() => {
    const e = lastEvent;
    if (!e || e.project !== project.id) return;
    const key = e.type + ':' + e.at;   // each engine event is shown once, however often React re-runs this effect
    if (seen.current.has(key)) return;
    seen.current.add(key);
    const last = () => [...linesNow.current].reverse().find(l => l.role === 'user')?.text ?? '';
    if (e.type === 'chat_reply') { setBusy(false); add(e.status === 'ok' ? { role: 'assistant', text: e.text || 'No reply.' } : { role: 'failed', text: last(), error: e.error?.message || e.text || '' }); }
    if (e.type === 'chat_error') { setBusy(false); add({ role: 'failed', text: last(), error: e.error }); }
    if (e.type === 'chat_resume') add({ role: 'activity', state: 'running', text: `Picking up ${e.queued} queued task${e.queued === 1 ? '' : 's'}` });
    if (e.type === 'source_added') add({ role: 'activity', state: 'ok', text: `Added ${e.file}, cutting it into moments` });
    if (e.type === 'stage1_start') add({ role: 'activity', state: 'running', text: `Extracting ${e.remaining} moments with ${e.cap} workers` });
    if (e.type === 'stage1_done') add({ role: 'activity', state: 'ok', text: `Extracted ${e.this_run} moments · ${e.written} writes · ${e.rejected} rejected · ${e.flagged} flagged` });
    if (e.type === 'stage1_cancelled') add({ role: 'activity', state: 'failed', text: `Extraction stopped: ${e.applied} of ${e.total} moments are in the graph` });
    if (e.type === 'stage2_cancelled') add({ role: 'activity', state: 'failed', text: 'Alignment stopped' });
    if (e.type === 'stage2_start') add({ role: 'activity', state: 'running', text: `Aligning the graph with ${label(e.provider, e.model)}${e.effort ? ' · ' + e.effort : ''}` });
    if (e.type === 'stage2_done') add(e.status === 'ok' ? { role: 'assistant', text: e.text || `Stage 2 ended at ${e.stage}` } : { role: 'activity', state: 'failed', text: e.text || `Stage 2 ended at ${e.stage}` });
  }, [lastEvent, project.id]);   // eslint-disable-line react-hooks/exhaustive-deps

  // Follow new messages only while the reader is near the bottom; a finished load opens at the newest.
  const toEnd = () => { const s = scroller.current; if (s) s.scrollTop = s.scrollHeight; };
  useEffect(() => { if (stick.current) toEnd(); }, [lines, busy, loading]);

  const grow = (t: HTMLTextAreaElement) => { t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 200) + 'px'; };
  // Pre-fill the composer from a suggestion and focus it (never sends on its own).
  const ask = (text: string) => {
    setDraft(text);
    setTimeout(() => { const t = box.current; if (!t) return; t.focus(); grow(t); t.setSelectionRange(t.value.length, t.value.length); }, 60);
  };
  useImperativeHandle(ref, () => ({ ask }));

  const submit = async (t: string) => {
    if (!t || busy || loading) return;
    setDraft(''); setError(''); stick.current = true;
    if (box.current) box.current.style.height = '';
    add({ role: 'user', text: t }); setBusy(true);
    try { await engine.send(project.id, t); } catch (e: any) { setBusy(false); add({ role: 'failed', text: t, error: e.message }); }
  };
  const send = (e: FormEvent) => { e.preventDefault(); submit(draft.trim()); };
  // Try again: drop the failed card and the person's message it answered, then send the same words again.
  const retry = (id: string, text: string) => {
    setLines(ls => { const at = ls.findIndex(l => l.id === id); const cut = at > 0 && ls[at - 1].role === 'user' ? at - 1 : at; return ls.slice(0, cut); });
    submit(text);
  };
  const choose = async (provider: string, model: string | undefined, effort?: string) => {
    const ok = effortsFor(provider, model);
    const want = effort ?? sel?.effort ?? 'medium';
    const next = { provider, model, effort: ok.length ? (ok.includes(want) ? want : ok.includes('medium') ? 'medium' : ok[0]) : undefined };
    const prev = sel;
    setSel(next);   // show the choice at once; roll back if the engine refuses it
    try { await engine.select(project.id, next); onSelectionChanged?.(); } catch (e: any) { setSel(prev); setError(e.message); }
  };
  const attach = async (f: File) => {
    add({ role: 'activity', state: 'running', text: `Reading ${f.name}…` });
    try { await engine.addSource(project.id, f); onSourceAdded(); } catch (e: any) { add({ role: 'activity', state: 'failed', text: `Couldn't add ${f.name}: ${e.message}` }); }
  };

  // Consecutive activity lines share one chip row.
  const rows: (Line | Extract<Line, { role: 'activity' }>[])[] = [];
  for (const l of lines) {
    const prev = rows[rows.length - 1];
    if (l.role === 'activity' && Array.isArray(prev)) prev.push(l);
    else rows.push(l.role === 'activity' ? [l] : l);
  }
  const lastReply = [...lines].reverse().find(l => l.role !== 'activity');
  const efforts = sel ? effortsFor(sel.provider, sel.model) : [];

  return (
    <section className="st-chat" id="st-chat" aria-label="Chat">
      <header className="st-chat-head">
        <div className="st-chat-who"><strong className="st-who-name" title={project.name}>{project.name}</strong></div>
        <div className="st-pick" role="group" aria-label="Model for this project">
          <select className="st-pick-model" value={sel ? sel.provider + '|' + (sel.model ?? '') : ''} aria-label="Provider and model" data-testid="chat-model"
            title="Provider and model for this project's chat and graph work. Stage 2 works best with a strong model such as Opus."
            onChange={e => { const [p, m] = e.target.value.split('|'); if (p) choose(p, m || undefined); }}>
            {!sel && <option value="">Model: auto</option>}
            {connected.map(p => (
              <optgroup key={p.provider} label={shortName(p.provider, p.name)}>
                <option value={p.provider + '|'}>{shortName(p.provider, p.name)} default</option>
                {(p.models ?? []).map(m => <option key={m.id} value={p.provider + '|' + m.id}>{m.label}</option>)}
              </optgroup>
            ))}
            <option disabled value="hint" data-testid="model-hint">Stage 2 works best with a strong model such as Opus.</option>
          </select>
          {efforts.length > 0 && (
            <select className="st-pick-effort" value={sel?.effort ?? 'medium'} aria-label="Reasoning effort" title="Reasoning effort" onChange={e => sel && choose(sel.provider, sel.model, e.target.value)}>
              {efforts.map(x => <option key={x} value={x}>{x}</option>)}
            </select>
          )}
          {sel && <span className="st-sr-only" data-testid="chat-selection">{label(sel.provider, sel.model)}{sel.effort ? ' · ' + sel.effort : ''}</span>}
        </div>
      </header>
      <div ref={scroller} className={'st-messages' + (scrolled ? ' is-scrolled' : '') + (aboveEnd ? ' is-above-end' : '')}
        onScroll={e => { const s = e.currentTarget, d = s.scrollHeight - s.scrollTop - s.clientHeight; stick.current = d < 80; setScrolled(s.scrollTop > 4); setAboveEnd(d > 8); }}>
        {loading ? <p role="status" className="st-wait st-chat-wait"><span className="st-spin" aria-hidden="true" />Loading the conversation…</p> : null}
        {lines.length || loading ? null : hasSource ? (
          <div className="st-empty st-empty-chat" data-testid="chat-empty" data-content="yes"><strong>Ask Morpheus about this project</strong><p>Ask where the story stands, or what to make next.</p>
            <div className="st-suggest"><button type="button" className="cc-btn-quiet" onClick={() => ask('Where does my story stand?')}>Where does my story stand?</button>
              <button type="button" className="cc-btn-quiet" onClick={() => ask('What can you make for the video so far?')}>What can you make for the video?</button></div></div>
        ) : <div className="st-empty st-empty-chat" data-testid="chat-empty"><strong>Start with your story</strong><p>Attach a script, treatment or song, or ask Morpheus where the project stands.</p>
          <div className="st-suggest"><button type="button" className="cc-btn-quiet" onClick={() => picker.current?.click()}>Attach a script</button>
            <button type="button" className="cc-btn-quiet" onClick={() => ask('Where does my story stand?')}>Where does my story stand?</button></div></div>}
        {rows.map((r, i) => {
          if (Array.isArray(r)) return <div key={r[0].id} className="st-msg is-assistant st-activity-row"><div className="st-tools">{r.map(l => <Chip key={l.id} line={l} />)}</div></div>;
          if (r.role === 'user') return <div key={r.id} className="st-msg is-user"><UserText text={r.text} /></div>;
          if (r.role === 'failed') return (
            <div key={r.id} className="st-msg is-assistant st-failed" role="alert">
              <p>Morpheus couldn't reply just now.</p>
              <p className="st-failed-sub">{r.error ? r.error : 'Your message is kept.'}</p>
              <div className="st-failed-row">
                {r.text ? <button type="button" className="cc-btn-quiet st-copy" onClick={() => retry(r.id, r.text)} disabled={busy}>Try again</button> : null}
                {r.text ? <CopyReply text={r.text} label="Copy your message" word="Copy message" /> : null}
              </div>
            </div>);
          if (r.role === 'assistant') {
            const isLast = r === lastReply && i === rows.length - 1;
            const steps = isLast && !busy && !loading ? nextSteps(r.text) : [];
            return (
              <div key={r.id} className="st-msg is-assistant">
                <div className="st-answer"><AssistantText text={r.text} projectName={project.name} /></div>
                <CopyReply text={plain(r.text)} />
                {steps.length ? <div className="st-next" role="group" aria-label="Suggested next steps" data-testid="chat-next">
                  {steps.map(s => <button key={s} type="button" className="cc-btn-quiet" onClick={() => ask(s)}>{s}</button>)}</div> : null}
              </div>);
          }
          return null;
        })}
        {busy ? <div className="st-msg is-assistant"><span className="st-typing" role="status"><i /><i /><i /><span className="st-typing-label">Thinking…</span></span></div> : null}
        {error ? <p role="alert" className="splash-error">{error}</p> : null}
      </div>
      <form className="splash-field st-composer" onSubmit={send}>
        <input ref={picker} type="file" hidden data-testid="attach-input" onChange={e => { const f = e.target.files?.[0]; e.target.value = ''; if (f) attach(f); }} />
        <button type="button" className="st-attach-btn is-quiet" aria-label="Attach a script, treatment or song" title="Attach a script, treatment or song" disabled={busy} onClick={() => picker.current?.click()} data-testid="attach-script">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11.5 12.5 19a5 5 0 0 1-7-7l8-8a3.3 3.3 0 0 1 4.7 4.7l-8 8a1.7 1.7 0 0 1-2.4-2.4l7.3-7.3" /></svg>
        </button>
        <textarea ref={box} rows={1} value={draft} placeholder={busy ? 'Write your next message…' : 'Message Morpheus'} aria-label="Message Morpheus" data-testid="studio-input"
          onChange={e => { setDraft(e.target.value); grow(e.currentTarget); }}
          onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
        <button type="submit" className="st-send" aria-label="Send" title={busy ? 'Morpheus is still answering' : 'Send'} disabled={busy || loading || !draft.trim()} data-testid="studio-send">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6" /></svg>
        </button>
      </form>
    </section>
  );
});
