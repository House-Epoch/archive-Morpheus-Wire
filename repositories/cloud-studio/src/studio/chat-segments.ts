// The streamed reply's segments (text and tool chips, in arrival order). Kept apart from ChatMessage.tsx so the page's tests can load them.
import type { Message, ToolChip } from './ChatMessage.tsx';

/** The text and tool events of a streaming reply, kept in the order they arrived. */
export function addText(m: Message, delta: string): Message {
  const segments = [...(m.segments ?? [])];
  const last = segments[segments.length - 1];
  if (last && typeof last.text === 'string') segments[segments.length - 1] = { text: last.text + delta };
  else segments.push({ text: delta });
  return { ...m, content: m.content + delta, segments };
}
/**
 * Swaps the streamed end of the reply (`from`) for the server's checked text; nothing changes when the reply does not end with it.
 * N70: `from` can span text, tool chips and text again (a turn's parts). The text segments of that end are cut, the checked text takes the place of
 * the first cut one, and the chips between stay where they are (the order transcript() shows).
 */
export function replaceText(m: Message, from: string, to: string): Message {
  if (!from || !m.content.endsWith(from)) return m;
  const content = m.content.slice(0, m.content.length - from.length) + to;
  if (!m.segments) return { ...m, content };
  const cut = m.content.length - from.length;
  const segments: NonNullable<Message['segments']> = [];
  let off = 0, placed = false;
  const place = () => { if (!placed && to) segments.push({ text: to }); placed = true; };
  for (const s of m.segments) {
    if (typeof s.text !== 'string') { segments.push(s); continue; }
    const end = off + s.text.length;
    if (end <= cut) segments.push(s);
    else { if (off < cut) segments.push({ text: s.text.slice(0, cut - off) }); place(); }
    off = end;
  }
  place();
  return { ...m, content, segments };
}
export function addTool(m: Message, tool: ToolChip): Message {
  const segments = [...(m.segments ?? [])];
  const last = segments[segments.length - 1];
  if (last && last.tools) segments[segments.length - 1] = { tools: [...last.tools, tool.id] };
  else segments.push({ tools: [tool.id] });
  return { ...m, tools: [...m.tools, tool], segments };
}
