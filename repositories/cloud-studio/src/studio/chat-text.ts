// Safe, tiny Markdown for the Studio chat: text in, plain data out. Nothing here ever produces HTML.
export type Inline =
  | { t: 'text'; v: string }
  | { t: 'b'; c: Inline[] }
  | { t: 'i'; c: Inline[] }
  | { t: 'code'; v: string }
  | { t: 'a'; href: string; c: Inline[] }
  | { t: 'img'; src: string; alt: string };
export type Block =
  | { type: 'p'; inlines: Inline[] }
  | { type: 'h'; level: number; inlines: Inline[] }
  | { type: 'ul' | 'ol'; items: Inline[][] };

const isWord = (ch: string | undefined) => ch !== undefined && /[A-Za-z0-9]/.test(ch);

function parseInlines(s: string): Inline[] {
  const out: Inline[] = [];
  let buf = '';
  const flush = () => { if (buf) { out.push({ t: 'text', v: buf }); buf = ''; } };
  let i = 0;
  while (i < s.length) {
    const ch = s[i];
    if (ch === '\n') { flush(); out.push({ t: 'text', v: '\n' }); i++; continue; }
    if (ch === '`') {
      const end = s.indexOf('`', i + 1);
      if (end > i + 1 && !s.slice(i + 1, end).includes('\n')) { flush(); out.push({ t: 'code', v: s.slice(i + 1, end) }); i = end + 1; continue; }
    }
    if (ch === '!' && s[i + 1] === '[') {
      const m = /^!\[([^\]\n]*)\]\((https:\/\/[^)\s]+)\)/i.exec(s.slice(i));
      if (m) { flush(); out.push({ t: 'img', src: m[2], alt: m[1] }); i += m[0].length; continue; }
    }
    if (ch === '[') {
      const m = /^\[([^\]\n]+)\]\(([^)\s]+)\)/.exec(s.slice(i));
      if (m) {
        if (/^https?:\/\//i.test(m[2])) { flush(); out.push({ t: 'a', href: m[2], c: parseInlines(m[1]) }); }
        else buf += m[0];
        i += m[0].length; continue;
      }
    }
    if ((ch === '*' || ch === '_') && s[i + 1] === ch) {
      const end = s.indexOf(ch + ch, i + 2);
      const inner = end > 0 ? s.slice(i + 2, end) : '';
      if (end > i + 2 && !/^\s/.test(inner) && !/\s$/.test(inner) && !(ch === '_' && (isWord(s[i - 1]) || isWord(s[end + 2])))) {
        flush(); out.push({ t: 'b', c: parseInlines(inner) }); i = end + 2; continue;
      }
    }
    if (ch === '*' || ch === '_') {
      if (!(ch === '_' && isWord(s[i - 1]))) {
        let end = i + 1;
        for (;;) {
          end = s.indexOf(ch, end);
          if (end < 0) break;
          if (s[end + 1] === ch) { end += 2; continue; }
          if (ch === '_' && isWord(s[end + 1])) { end++; continue; }
          break;
        }
        const inner = end > 0 ? s.slice(i + 1, end) : '';
        if (end > i + 1 && !/^\s/.test(inner) && !/\s$/.test(inner) && !inner.includes('\n')) {
          flush(); out.push({ t: 'i', c: parseInlines(inner) }); i = end + 1; continue;
        }
      }
    }
    buf += ch; i++;
  }
  flush();
  return out;
}

export function parseMarkdown(text: string): Block[] {
  const lines = String(text ?? '').replace(/\r\n?/g, '\n').split('\n');
  const blocks: Block[] = [];
  let para: string[] = [];
  const endPara = () => { if (para.length) { blocks.push({ type: 'p', inlines: parseInlines(para.join('\n')) }); para = []; } };
  const list = /^\s*(?:([-*])|(\d+)\.)\s+(.*)$/;
  for (const line of lines) {
    if (!line.trim()) { endPara(); continue; }
    const h = /^(#{1,3})\s+(.*\S)\s*$/.exec(line);
    if (h) { endPara(); blocks.push({ type: 'h', level: h[1].length, inlines: parseInlines(h[2]) }); continue; }
    const l = list.exec(line);
    if (l) {
      endPara();
      const type = l[1] ? 'ul' : 'ol';
      const last = blocks[blocks.length - 1];
      const item = parseInlines(l[3]);
      if (last && last.type === type) last.items.push(item);
      else blocks.push({ type, items: [item] });
      continue;
    }
    para.push(line.trim());
  }
  endPara();
  return blocks;
}

const ID = '(?:project|img|pg|ws|wave|run|job|media|user|node|tp)_[A-Za-z0-9][A-Za-z0-9_-]{3,}';

/** A raw tool name ("generate_image:") at the very start of a text segment. */
const TOOL_PREFIX = /^\s*[a-z][a-z0-9]*(?:_[a-z0-9]+)+:\s*/;

/** Hides internal ids from text meant for the person: the project id becomes its name, every other id goes. */
export function scrubIds(text: string, ctx: { projectId?: string; projectName?: string } = {}): string {
  // A link address stays whole: an id inside one is part of where it points (the frames the chat shows).
  const links: string[] = [];
  let s = String(text ?? '').replace(TOOL_PREFIX, '').replace(/https?:\/\/[^\s)]+/g, u => '\u0000' + (links.push(u) - 1) + '\u0000');
  if (ctx.projectId && ctx.projectName) s = s.split(ctx.projectId).join(ctx.projectName);
  s = s.replace(new RegExp('[ \\t]*\\(\\s*(?:ids?\\s*:?\\s*)?`?\\s*' + ID + '\\s*`?\\s*\\)', 'gi'), '');
  s = s.replace(new RegExp('`\\s*' + ID + '\\s*`', 'g'), '');
  s = s.replace(new RegExp('\\b' + ID, 'g'), '');
  s = s.replace(/\*\*\s*\*\*/g, '').replace(/\(\s*\)/g, '');
  s = s.replace(/(\S)[ \t]{2,}/g, '$1 ').replace(/[ \t]+([,.;:!?])/g, '$1');
  return s.replace(/\u0000(\d+)\u0000/g, (_, n) => links[Number(n)]);
}

const APPROVE = /\bapprov(?:e|es|ed|ing|al)\b/i;
const CARD_WORDS = /\b(?:card|wait\w*|press|tap|click|once you|when you|below|above)\b/i;
const WAITING = /waiting (?:on the card|for your)/i;
const EXTRA = [/\buntil you (press|tap|click|approve)/i, /\bnothing is (made|spent|charged|started)\b/i];
const isCardStatus = (s: string) => WAITING.test(s) || EXTRA.some(r => r.test(s)) || (APPROVE.test(s) && CARD_WORDS.test(s));

/** Removes sentences that talk about the card's approval status; the card shows its own live status. */
export function dropCardStatus(text: string): string {
  const lines = String(text ?? '').split('\n').map(line => {
    const m = /^(\s*(?:[-*]|\d+\.)\s+)?([\s\S]*)$/.exec(line);
    const prefix = m?.[1] ?? '';
    const body = m?.[2] ?? line;
    const sentences = body.match(/[^.!?]+(?:[.!?]+[*_`')\]\"]*|$)\s*|[.!?]+[*_`')\]\"]*\s*/g) ?? [];
    if (!sentences.some(isCardStatus)) return line;
    const kept = sentences.filter(s => !isCardStatus(s)).join('').trimEnd();
    return kept ? prefix + kept : null;
  });
  return lines.filter((l): l is string => l !== null).join('\n').replace(/\n{3,}/g, '\n\n');
}
