import type { ReactNode } from 'react';
import { parseMarkdown, scrubIds, type Block, type Inline } from './chat-text';
import './chat.css';

function inlines(list: Inline[], prefix: string): ReactNode[] {
  return list.map((n, i) => {
    const key = prefix + i;
    if (n.t === 'text') return n.v === '\n' ? <br key={key} /> : n.v;
    if (n.t === 'code') return <code key={key}>{n.v}</code>;
    if (n.t === 'img') return <img key={key} className="st-chat-image" src={n.src} alt={n.alt} loading="lazy" />;
    if (n.t === 'b') return <strong key={key}>{inlines(n.c, key + '.')}</strong>;
    if (n.t === 'i') return <em key={key}>{inlines(n.c, key + '.')}</em>;
    return <a key={key} href={n.href} target="_blank" rel="noopener noreferrer">{inlines(n.c, key + '.')}</a>;
  });
}

function blocks(list: Block[]): ReactNode[] {
  return list.map((b, i) => {
    if (b.type === 'p') return <p key={i}>{inlines(b.inlines, i + '.')}</p>;
    if (b.type === 'h') return <p key={i} className={'st-h st-h' + b.level}>{inlines(b.inlines, i + '.')}</p>;
    const items = b.items.map((it, j) => <li key={j}>{inlines(it, i + '.' + j + '.')}</li>);
    return b.type === 'ul' ? <ul key={i}>{items}</ul> : <ol key={i}>{items}</ol>;
  });
}

/** The agent's words, made safe: ids hidden, light Markdown drawn as React elements (never raw HTML). */
export function AssistantText({ text, projectId, projectName }: { text: string; projectId?: string; projectName?: string }) {
  return <div className="st-md">{blocks(parseMarkdown(scrubIds(text, { projectId, projectName })))}</div>;
}

/** The person's own words: plain, exactly as typed. */
export function UserText({ text }: { text: string }) {
  return <p>{text}</p>;
}
