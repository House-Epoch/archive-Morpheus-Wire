import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react';
import { AssistantText, UserText } from './ChatText';
import type { ChatMessage, ChatSegment, ChatTool } from './api';
import { dropCardStatus } from './chat-text';
import './chat.css';

/** A live line counting down to the next automatic attempt. Hidden from screen readers so it does not chatter. */
export function Countdown({ at }: { at: number }) {
  const left = () => Math.max(1, Math.ceil((at - Date.now()) / 1000));
  const [n, setN] = useState(left);
  useEffect(() => {
    setN(left());
    const t = setInterval(() => setN(left()), 500);
    return () => clearInterval(t);
  }, [at]);
  return <p className="st-retry-line" aria-hidden="true">Trying again in {n} {n === 1 ? 'second' : 'seconds'}…</p>;
}

export type ToolChip = Omit<ChatTool, 'state'> & { state: 'running' | 'ok' | 'failed' };
export type Message = Omit<ChatMessage, 'tools'> & { tools: ToolChip[] };

const LABELS: Record<string, [string, string]> = {
  projects: ['Checking your projects', 'Checked your projects'],
  add_source: ['Working on your scene', 'Worked on your scene'],
  graph_note: ['Working on your note', 'Worked on your note'],
  graph_find: ['Looking through your story', 'Looked through your story'],
  graph_node: ['Looking through your story', 'Read part of your story'],
  graph_window: ['Looking through your story', 'Read part of your story'],
  graph_flags: ['Checking your story for problems', 'Checked your story for problems'],
  build_graph: ['Getting your script ready', 'Script ready for Approve'],
  build_graph_status: ['Checking the build', 'Checked the build'],
  workspace: ['Checking what you have made', 'Checked what you have made'],
  media: ['Checking your images and video', 'Checked your images and video'],
  wave: ['Working out the cost', 'Worked out the cost'],
  generate_image: ['Getting your image ready', 'Image ready to approve'],
};
const FAILED: Record<string, string> = {
  add_source: "Couldn't work on your scene", graph_note: "Couldn't work on your note", build_graph: "Couldn't prepare your story graph",
  wave: "Couldn't work out the cost", generate_image: "Couldn't get your image ready",
};
const chipText = (t: ToolChip) => {
  const [running, done] = LABELS[t.name] ?? ['Working on it', 'Done'];
  return t.state === 'running' ? running + '…' : t.state === 'ok' ? done : FAILED[t.name] ?? "Couldn't finish that";
};

/** A short, muted reference code (E-…) the person can quote to support; the text is selectable. */
export function RefNote({ code }: { code: string }) {
  return <span className="st-ref" data-testid="error-ref">Ref {code}</span>;
}

/** One small status pill for a card or a tool: tone sets the colour, the label says the state in plain words. */
export function StateBadge({ tone, label }: { tone: 'amber' | 'cyan' | 'mint' | 'red' | 'muted'; label: string }) {
  return <span className={'st-badge is-' + tone} data-state={tone}>{label}</span>;
}

/** The text and tool events of a streaming reply, kept in the order they arrived. */
export function addText(m: Message, delta: string): Message {
  const segments = [...(m.segments ?? [])];
  const last = segments[segments.length - 1];
  if (last && typeof last.text === 'string') segments[segments.length - 1] = { text: last.text + delta };
  else segments.push({ text: delta });
  return { ...m, content: m.content + delta, segments };
}
export function addTool(m: Message, tool: ToolChip): Message {
  const segments = [...(m.segments ?? [])];
  const last = segments[segments.length - 1];
  if (last && last.tools) segments[segments.length - 1] = { tools: [...last.tools, tool.id] };
  else segments.push({ tools: [tool.id] });
  return { ...m, tools: [...m.tools, tool], segments };
}

const name_is_action = (n: string) => n in FAILED;
/** Tools whose result is shown as a card are never shown as chips. */
const hasCardResult = (t: ToolChip) => {
  const st = t.structured;
  if (!st || typeof st !== 'object') return false;
  return (t.name === 'generate_image' && typeof st.image_id === 'string') || (!!st.approve && typeof st.approve === 'object') || (t.name === 'build_graph' && st.status === 'awaiting_approval');
};
const visibleTool = (t: ToolChip) => !hasCardResult(t) && (t.name in LABELS ? t.state !== 'failed' || name_is_action(t.name) : t.state === 'running');

function Chips({ ids, tools, only }: { ids: string[]; tools: ToolChip[]; only?: 'failed' | 'rest' }) {
  const shown = ids.map(id => tools.find(t => t.id === id)).filter((t): t is ToolChip => !!t && visibleTool(t) && (only === 'failed' ? t.state === 'failed' : only === 'rest' ? t.state !== 'failed' : true));
  const groups: { text: string; state: ToolChip['state']; n: number; error?: string; ref?: string }[] = [];
  for (const t of shown) {
    const text = chipText(t);
    const g = groups.find(x => x.text === text);
    const st = t.structured && typeof t.structured === 'object' ? t.structured : null;
    const error = st && typeof st.error === 'string' ? st.error : undefined;
    const ref = st && typeof st.ref === 'string' ? st.ref : undefined;
    if (!g) groups.push({ text, state: t.state, n: 1, error, ref });
    else { g.n++; if (t.state === 'running') g.state = 'running'; if (!g.error && error) g.error = error; if (!g.ref && ref) g.ref = ref; }
  }
  if (!groups.length) return null;
  return (
    <div className="st-tools">
      {groups.map(g => {
        const detail = [g.error, g.ref ? 'Ref ' + g.ref : ''].filter(Boolean).join(' · ');
        return (
          <Fragment key={g.text}>
            <span className={'st-tool is-' + g.state} title={detail || undefined}>
              <i className="st-tool-ico" aria-hidden="true">{g.state === 'ok' ? '✓' : g.state === 'failed' ? '!' : ''}</i>
              {g.text}{g.n > 1 ? ' · ' + g.n : ''}
            </span>
            {g.state === 'failed' && g.ref ? <RefNote code={g.ref} /> : null}
          </Fragment>
        );
      })}
    </div>
  );
}

/** A quiet action that copies a reply's plain text and says "Copied" for a moment. */
export function CopyReply({ text, label = 'Copy this reply', word = 'Copy' }: { text: string; label?: string; word?: string }) {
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

/** A small glyph per attachment kind; the file name next to it says the rest. */
export function KindIcon({ kind }: { kind: string }) {
  const d = kind === 'image' ? 'M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4' : kind === 'pdf' ? 'M7 3h7l5 5v13H7zM14 3v5h5'
    : kind === 'audio' ? 'M9 18V6l10-2v12M9 18a2.5 2.5 0 1 1-2-2.4M19 16a2.5 2.5 0 1 1-2-2.4'
    : kind === 'video' ? 'M4 6h11v12H4zM15 10l5-3v10l-5-3' : kind === 'doc' ? 'M7 3h7l5 5v13H7zM14 3v5h5M9.5 12.5h6M9.5 16h6'
    : 'M6 4h12M6 9h12M6 14h8M6 19h10';
  return <svg className="st-chip-icon" viewBox="0 0 24 24" aria-hidden="true"><path d={d} /></svg>;
}
export const fileSize = (bytes: number) => bytes < 1024 * 1024 ? Math.max(1, Math.round(bytes / 1024)) + ' KB' : (bytes / 1024 / 1024).toFixed(1) + ' MB';

/** One message: the person's words as typed, or the agent's segments in order with cards after them. */
export function MessageView({ m, projectId, projectName, children }: { m: Message; projectId?: string; projectName?: string; children?: ReactNode }) {
  if (m.role === 'user') {
    return (
      <>
        {m.attachment ? <span className="st-attach is-sent" data-testid="chat-attachment">{m.attachment.name} · {m.attachment.words.toLocaleString()} words</span> : null}
        {m.content ? <UserText text={m.content} /> : null}
        {m.files?.length ? (
          <div className="st-attach-row is-sent" data-testid="chat-files">
            {m.files.map(f => <span key={f.id} className="st-chip is-sent" data-testid="chat-file"><KindIcon kind={f.kind} /><span className="st-chip-name" title={f.name}>{f.name}</span></span>)}
          </div>
        ) : null}
        {children}
      </>
    );
  }
  const hasCard = m.tools.some(t => {
    const st = t.structured;
    if (!st || typeof st !== 'object') return false;
    return (t.name === 'generate_image' && typeof st.image_id === 'string') || !!st.approve || st.status === 'awaiting_approval';
  });
  const raw: ChatSegment[] = m.segments ?? [...(m.content ? [{ text: m.content }] : []), ...(m.tools.length ? [{ tools: m.tools.map(t => t.id) }] : [])];
  const segments: ChatSegment[] = hasCard ? raw.map(s => (typeof s.text === 'string' ? { ...s, text: dropCardStatus(s.text) } : s)) : raw;
  const lastText = segments.reduce((at, s, i) => (typeof s.text === 'string' && s.text.trim() ? i : at), -1);
  const lastToolSeg = segments.reduce((at, s, i) => (s.tools ? i : at), -1);
  const running = m.tools.some(t => t.state === 'running');
  const finished = !running && (!m.tools.length || lastText > lastToolSeg);
  const isLead = (s: ChatSegment, i: number) => typeof s.text === 'string' && !!s.text.trim() && i < lastText;
  const toolIds = segments.flatMap(s => s.tools ?? []);
  const counted = toolIds.map(id => m.tools.find(t => t.id === id)).filter((t): t is ToolChip => !!t && visibleTool(t) && t.state !== 'failed');
  const firstFold = segments.findIndex((s, i) => !!s.tools || isLead(s, i));
  const fold = finished && firstFold >= 0;
  const action = [...counted].reverse().find(t => name_is_action(t.name));
  const summary = action ? chipText(action) : 'Looked through your story';
  const answerText = plain(segments.filter((s, i) => typeof s.text === 'string' && !isLead(s, i)).map(s => s.text).join('\n\n'));
  const answer = (s: ChatSegment, i: number) => (
    <div key={i} className={'st-answer' + (lastText > 0 && segments.slice(0, i).some(x => typeof x.text === 'string' && x.text.trim()) ? ' is-after-lead' : '')}><AssistantText text={s.text ?? ''} projectId={projectId} projectName={projectName} /></div>
  );
  return (
    <>
      {segments.map((s, i) => {
        if (fold) {
          if (i === firstFold) {
            return (
              <div key={i}>
                <details className="st-activity">
                  <summary>
                    <svg className="st-activity-ok" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M2.5 6.4l2.3 2.3 4.7-5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
                    <span>{summary}</span>
                    {counted.length > 1 ? <span className="st-activity-n">{' · ' + counted.length + ' steps'}</span> : null}
                    <svg className="st-activity-chev" viewBox="0 0 12 12" width="10" height="10" aria-hidden="true"><path d="M4 2.5L7.5 6 4 9.5" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" /></svg>
                  </summary>
                  <div className="st-activity-body">
                    {segments.map((x, j) => x.tools
                      ? <Chips key={j} ids={x.tools} tools={m.tools} only="rest" />
                      : isLead(x, j) ? <div key={j} className="st-lead"><AssistantText text={x.text ?? ''} projectId={projectId} projectName={projectName} /></div> : null)}
                  </div>
                </details>
                <Chips ids={toolIds} tools={m.tools} only="failed" />
              </div>
            );
          }
          if (s.tools || isLead(s, i) || !s.text?.trim()) return null;
          return answer(s, i);
        }
        if (s.tools) return <Chips key={i} ids={s.tools} tools={m.tools} />;
        if (!s.text?.trim()) return null;
        return i < lastText
          ? <div key={i} className="st-lead"><AssistantText text={s.text} projectId={projectId} projectName={projectName} /></div>
          : answer(s, i);
      })}
      {children}
      {finished && answerText ? <CopyReply text={answerText} /> : null}
    </>
  );
}
