import type { ChatMessage } from './api';
import type { Message } from './ChatMessage';

/** A reply's text as letters and digits only, so markdown marks, spacing and punctuation do not change the comparison. */
export const replyKey = (text: string) => text.toLowerCase().replace(/[^a-z0-9]+/g, '');

// A page reply that is only the start of a stored one (the stream was cut before its end) is shorter than this and too common to trust.
const PREFIX_MIN = 20;

/**
 * Brings the page's assistant messages in line with the server's stored chat (N38). A stored reply the page does not show is
 * appended in stored order; a page reply that is only the cut-off start of a stored reply, with no tool cards, takes the stored text.
 * Nothing already on the page is removed or duplicated. Call it only while no turn is running: it does not touch an open reply.
 */
export function reconcileReplies(page: Message[], stored: ChatMessage[]): Message[] {
  let out = page;
  const missing: Message[] = [];
  for (const s of stored) {
    if (s.role !== 'assistant') continue;
    const want = replyKey(s.content);
    if (!want) continue;
    const covered = out.some(m => m.role === 'assistant' && replyKey(m.content).includes(want));
    if (covered) continue;
    const cut = out.findIndex(m => m.role === 'assistant' && !m.tools.length && replyKey(m.content).length >= PREFIX_MIN && want.startsWith(replyKey(m.content)));
    if (cut >= 0) {
      out = out.map((m, i) => i === cut ? { ...m, content: s.content, segments: [{ text: s.content }] } : m);
      continue;
    }
    if (missing.some(m => replyKey(m.content) === want)) continue;
    missing.push({ ...s, tools: s.tools ?? [] });
  }
  // A tool result can land after its turn ended (a sketch that outran the reply): the stored result reaches the card on the page.
  const landed = new Map(stored.flatMap(s => (s.role === 'assistant' ? s.tools ?? [] : [])).map(t => [t.id, t]));
  const newer = (t: Message['tools'][number]) => {
    const l = landed.get(t.id);
    return Boolean(l && (l.state !== t.state || (!t.structured && l.structured)));
  };
  if (out.some(m => m.tools.some(newer))) out = out.map(m => (m.tools.some(newer) ? { ...m, tools: m.tools.map(t => (newer(t) ? { ...t, ...landed.get(t.id) } : t)) } : m));
  return missing.length ? [...out, ...missing] : out;
}
