import { useMemo } from 'react';
import { sanitizeEmbeddedHtml } from '../../lib/newsMore';
import type { NewsPost, NewsPostBlock } from '../../lib/newsMore';

interface NewsPostRendererProps {
  post: NewsPost;
  variant?: 'full' | 'card';
  className?: string;
}

export function NewsPostRenderer({ post, variant = 'full', className }: NewsPostRendererProps) {
  const grouped = useMemo(() => groupBlocks(post.blocks || []), [post.blocks]);

  return (
    <article className={['news-post', `news-post-${variant}`, className].filter(Boolean).join(' ')}>
      {post.cover_image_url ? (
        <div className="news-post-cover">
          <img src={post.cover_image_url} alt="" loading="lazy" />
        </div>
      ) : null}

      <header className="news-post-header">
        {post.eyebrow ? <span className="news-post-eyebrow">{post.eyebrow}</span> : null}
        <h2 className="news-post-title">{post.title || 'Untitled'}</h2>
        {post.summary ? <p className="news-post-summary">{post.summary}</p> : null}
      </header>

      <div className="news-post-body">
        {grouped.map((group, idx) => renderGroup(group, idx))}
      </div>
    </article>
  );
}

type RenderGroup =
  | { kind: 'block'; block: NewsPostBlock }
  | { kind: 'bullets'; items: NewsPostBlock[] };

function groupBlocks(blocks: NewsPostBlock[]): RenderGroup[] {
  const out: RenderGroup[] = [];
  let bucket: NewsPostBlock[] | null = null;
  for (const block of blocks) {
    if (block.type === 'bullet') {
      if (!bucket) {
        bucket = [];
        out.push({ kind: 'bullets', items: bucket });
      }
      bucket.push(block);
      continue;
    }
    bucket = null;
    out.push({ kind: 'block', block });
  }
  return out;
}

function renderGroup(group: RenderGroup, idx: number) {
  if (group.kind === 'bullets') {
    return (
      <ul key={`g-${idx}`} className="news-post-bullets">
        {group.items.map((item, i) => (
          <li key={i}>{item.content}</li>
        ))}
      </ul>
    );
  }
  return renderBlock(group.block, idx);
}

function renderBlock(block: NewsPostBlock, idx: number) {
  switch (block.type) {
    case 'heading': {
      const level = clampHeadingLevel(block.attrs?.level);
      const className = `news-post-heading news-post-heading-${level}`;
      if (level === 3) {
        return <h3 key={idx} className={className}>{block.content}</h3>;
      }
      if (level === 4) {
        return <h4 key={idx} className={className}>{block.content}</h4>;
      }
      return <h2 key={idx} className={className}>{block.content}</h2>;
    }
    case 'embed':
      return <EmbedBlock key={idx} block={block} />;
    case 'paragraph':
    default:
      return (
        <p key={idx} className="news-post-paragraph">
          {block.content}
        </p>
      );
  }
}

function EmbedBlock({ block }: { block: NewsPostBlock }) {
  const kind = String(block.attrs?.kind || '').toLowerCase();
  const src = typeof block.attrs?.src === 'string' ? block.attrs.src : '';

  if (kind === 'image' && src) {
    const alt = typeof block.attrs?.alt === 'string' ? block.attrs.alt : block.content || '';
    return (
      <figure className="news-post-embed news-post-embed-image">
        <img src={src} alt={alt} loading="lazy" />
        {block.content ? <figcaption>{block.content}</figcaption> : null}
      </figure>
    );
  }

  if (kind === 'video' && src) {
    return (
      <div className="news-post-embed news-post-embed-video">
        <video src={src} controls preload="metadata" />
      </div>
    );
  }

  if (kind === 'code') {
    const language = typeof block.attrs?.language === 'string' ? block.attrs.language : 'text';
    return (
      <pre className={`news-post-embed news-post-embed-code language-${language}`}>
        <code>{block.content}</code>
      </pre>
    );
  }

  // Fallback: sanitize HTML.
  const safe = sanitizeEmbeddedHtml(block.content);
  if (!safe.trim()) return null;
  return (
    <div
      className="news-post-embed news-post-embed-html"
      dangerouslySetInnerHTML={{ __html: safe }}
    />
  );
}

function clampHeadingLevel(value: unknown): 2 | 3 | 4 {
  const n = Number(value);
  if (n === 3) return 3;
  if (n === 4) return 4;
  return 2;
}
