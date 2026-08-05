import { createElement, useEffect, useState, type ReactNode } from 'react';
import { fetchLegalDoc } from '../lib/auth';
import { canonicalLegalDocSlug } from '../lib/legalDocuments';

const DOC_TITLES: Record<string, string> = {
  'terms-of-service': 'Terms of Service',
  'privacy-policy': 'Privacy Policy',
  'acceptable-use-policy': 'Acceptable Use Policy',
  'beta-agreement': 'Beta Agreement',
  'billing-terms': 'Billing Terms',
  'refund-policy': 'Refund Policy',
  'cookie-and-ai-notice': 'Cookie & AI Notice',
};

function isMarkdownTableDivider(value: string): boolean {
  const trimmed = value.trim();
  const withoutEdges = trimmed.startsWith('|') ? trimmed.slice(1) : trimmed;
  const body = withoutEdges.endsWith('|') ? withoutEdges.slice(0, -1) : withoutEdges;
  const cells = body.split('|');
  return cells.length > 0 && cells.every((cell) => {
    let marker = cell.trim();
    if (marker.startsWith(':')) marker = marker.slice(1);
    if (marker.endsWith(':')) marker = marker.slice(0, -1);
    return marker.length >= 3 && Array.from(marker).every((character) => character === '-');
  });
}

// Minimal, dependency-free markdown renderer for our first-party legal docs.
// It deliberately favours never dropping content: anything it does not
// recognise is rendered as plain text, and if parsing throws for any reason it
// falls back to the raw markdown in a <pre>.
function renderMarkdown(md: string): ReactNode {
  try {
    let key = 0;
    const nextKey = () => key++;

    const renderInline = (text: string): ReactNode[] => {
      const nodes: ReactNode[] = [];
      const pattern = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\[[^\]]+\]\([^)]+\))/g;
      let last = 0;
      let match: RegExpExecArray | null;
      while ((match = pattern.exec(text)) !== null) {
        if (match.index > last) {
          nodes.push(text.slice(last, match.index));
        }
        const token = match[0];
        if (token.startsWith('`')) {
          nodes.push(<code key={nextKey()}>{token.slice(1, -1)}</code>);
        } else if (token.startsWith('**')) {
          nodes.push(<strong key={nextKey()}>{token.slice(2, -2)}</strong>);
        } else {
          const link = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(token);
          if (link) {
            let href = link[2];
            // Rewrite inter-document links (./privacy-policy.md) to in-app routes.
            const mdLink = /(?:^|\/)([a-z0-9-]+)\.md$/i.exec(href);
            const external = /^https?:/i.test(href);
            if (mdLink && !external) {
              href = `/legal/${mdLink[1].toLowerCase()}`;
            }
            nodes.push(
              <a key={nextKey()} href={href} {...(external ? { target: '_blank', rel: 'noreferrer' } : {})}>
                {link[1]}
              </a>,
            );
          } else {
            nodes.push(token);
          }
        }
        last = pattern.lastIndex;
      }
      if (last < text.length) {
        nodes.push(text.slice(last));
      }
      return nodes;
    };

    const lines = md.replace(/\r\n/g, '\n').split('\n');
    const blocks: ReactNode[] = [];
    let paragraph: string[] = [];
    const flushParagraph = () => {
      if (paragraph.length) {
        blocks.push(<p key={nextKey()}>{renderInline(paragraph.join(' '))}</p>);
        paragraph = [];
      }
    };

    let i = 0;
    while (i < lines.length) {
      const raw = lines[i];
      const line = raw.trim();

      if (!line) {
        flushParagraph();
        i++;
        continue;
      }

      const heading = /^(#{1,6})\s+(.*)$/.exec(line);
      if (heading) {
        flushParagraph();
        const level = Math.min(heading[1].length, 6);
        blocks.push(createElement(`h${level}`, { key: nextKey() }, renderInline(heading[2])));
        i++;
        continue;
      }

      if (/^(-{3,}|\*{3,}|_{3,})$/.test(line)) {
        flushParagraph();
        blocks.push(<hr key={nextKey()} />);
        i++;
        continue;
      }

      if (line.startsWith('>')) {
        flushParagraph();
        const quoted: string[] = [];
        while (i < lines.length && lines[i].trim().startsWith('>')) {
          quoted.push(lines[i].trim().replace(/^>\s?/, ''));
          i++;
        }
        blocks.push(<blockquote key={nextKey()}>{renderInline(quoted.join(' '))}</blockquote>);
        continue;
      }

      const isTableHead =
        line.startsWith('|') &&
        i + 1 < lines.length &&
        lines[i + 1].includes('-') &&
        isMarkdownTableDivider(lines[i + 1]);
      if (isTableHead) {
        flushParagraph();
        const parseRow = (l: string) =>
          l.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
        const header = parseRow(lines[i]);
        i += 2;
        const rows: string[][] = [];
        while (i < lines.length && lines[i].trim().startsWith('|')) {
          rows.push(parseRow(lines[i]));
          i++;
        }
        blocks.push(
          <table key={nextKey()} className="legal-doc-table">
            <thead>
              <tr>
                {header.map((cell, ci) => (
                  <th key={ci}>{renderInline(cell)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, ri) => (
                <tr key={ri}>
                  {row.map((cell, ci) => (
                    <td key={ci}>{renderInline(cell)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>,
        );
        continue;
      }

      const ordered = /^\d+\.\s+/.test(line);
      if (ordered || /^[-*]\s+/.test(line)) {
        flushParagraph();
        const items: ReactNode[] = [];
        while (i < lines.length) {
          const item = lines[i].trim();
          const parsed = ordered ? /^\d+\.\s+(.*)$/.exec(item) : /^[-*]\s+(.*)$/.exec(item);
          if (!parsed) {
            break;
          }
          items.push(<li key={nextKey()}>{renderInline(parsed[1])}</li>);
          i++;
        }
        blocks.push(ordered ? <ol key={nextKey()}>{items}</ol> : <ul key={nextKey()}>{items}</ul>);
        continue;
      }

      paragraph.push(line);
      i++;
    }
    flushParagraph();
    return blocks;
  } catch {
    return <pre className="legal-doc-raw">{md}</pre>;
  }
}

export function LegalPage({ doc }: { doc: string }) {
  const canonicalDoc = canonicalLegalDocSlug(doc);
  const [result, setResult] = useState<{
    doc: string;
    markdown: string | null;
    error: string | null;
  }>({ doc: canonicalDoc, markdown: null, error: null });

  useEffect(() => {
    let cancelled = false;
    fetchLegalDoc(canonicalDoc)
      .then((loaded) => {
        if (!cancelled) {
          setResult({ doc: loaded.doc, markdown: loaded.markdown, error: null });
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setResult({
            doc: canonicalDoc,
            markdown: null,
            error: err instanceof Error ? err.message : 'Document not found.',
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [canonicalDoc]);

  const title = DOC_TITLES[canonicalDoc] ?? 'Legal';
  const markdown = result.doc === canonicalDoc ? result.markdown : null;
  const error = result.doc === canonicalDoc ? result.error : null;

  return (
    <div className="legal-page">
      <header className="legal-page-bar">
        <a className="legal-page-back" href="/">
          &larr; Morpheus Wire
        </a>
        <span className="legal-page-title">{title}</span>
      </header>
      <article className="legal-doc">
        {error ? (
          <p className="legal-doc-error">
            This document could not be found. <a href="/">Return home</a>.
          </p>
        ) : markdown === null ? (
          <p className="legal-doc-loading">Loading&hellip;</p>
        ) : (
          renderMarkdown(markdown)
        )}
      </article>
    </div>
  );
}
