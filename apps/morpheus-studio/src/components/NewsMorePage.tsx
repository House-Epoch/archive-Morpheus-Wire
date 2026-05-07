/* eslint-disable react-hooks/set-state-in-effect */
import { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, ExternalLink, Mail, Sparkles } from 'lucide-react';
import {
  fetchPublishedNewsMorePosts,
  formatNewsPostDate,
  sanitizeEmbeddedHtml,
  type NewsMorePost,
} from '../lib/newsMore';
import { formatRoleLabel } from '../lib/permissions';
import type { AuthViewerState } from '../types/auth';

interface NewsMorePageProps {
  viewer: AuthViewerState;
  supportEmail: string;
  onBack(): void;
  onOpenLanding(): void;
}

const FALLBACK_POSTS: NewsMorePost[] = [
  {
    id: 'pipeline-notes',
    title: 'Pipeline notes are moving into cleaner manifest checkpoints.',
    eyebrow: 'Pipeline',
    summary:
      'Recent work centers on parser-tolerant graph creation, smoother recovery, and fewer interrupted gates between script and media.',
    body_html:
      '<div class="news-mini-orbit"><span></span><span></span><span></span><strong>Graph checks stay visible while output keeps moving.</strong></div>',
    code_block: '',
    code_language: 'html',
    status: 'published',
    featured: true,
    sort_order: 10,
    published_at: null,
    created_at: null,
    updated_at: null,
  },
  {
    id: 'reference-images',
    title: 'Reference image handling is being tightened across cast, locations, and props.',
    eyebrow: 'Creative tools',
    summary:
      'Uploaded references, generated references, covers, and frame outputs are being tuned to stay easier to audit.',
    body_html: '',
    code_block: '',
    code_language: 'html',
    status: 'published',
    featured: false,
    sort_order: 20,
    published_at: null,
    created_at: null,
    updated_at: null,
  },
];

interface DigestItem {
  label: string;
  text: string;
}

function plainTextFromHtml(html: string): string {
  const source = String(html || '');
  if (!source.trim()) return '';
  if (typeof DOMParser !== 'undefined') {
    const doc = new DOMParser().parseFromString(source, 'text/html');
    return (doc.body.textContent || '').replace(/\s+/g, ' ').trim();
  }
  return source.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
}

function classifyDigestItem(text: string): string {
  const lower = text.toLowerCase();
  if (lower.includes('news') || lower.includes('page') || lower.includes('surface')) return 'Surface';
  if (lower.includes('setup') || lower.includes('review') || lower.includes('screen') || lower.includes('ui')) return 'Interface';
  if (lower.includes('script') || lower.includes('dialogue') || lower.includes('shot')) return 'Script';
  if (lower.includes('pipeline') || lower.includes('stage') || lower.includes('parser') || lower.includes('graph')) return 'Pipeline';
  if (lower.includes('prompt') || lower.includes('cast') || lower.includes('reference')) return 'References';
  if (lower.includes('cover') || lower.includes('media') || lower.includes('image')) return 'Media';
  if (lower.includes('console') || lower.includes('report') || lower.includes('migration')) return 'Team console';
  return 'Update';
}

function compactDigestText(text: string): string {
  const clean = text.replace(/\s+/g, ' ').trim();
  if (clean.length <= 168) return clean;
  return `${clean.slice(0, 165).trim()}...`;
}

function extractDigestItems(html: string): DigestItem[] {
  const source = String(html || '').trim();
  if (!source) return [];

  const items: string[] = [];
  if (typeof DOMParser !== 'undefined') {
    const doc = new DOMParser().parseFromString(source, 'text/html');
    doc.querySelectorAll('li').forEach((node) => {
      const text = (node.textContent || '').replace(/\s+/g, ' ').trim();
      if (text) items.push(text);
    });
  } else {
    const matches = source.matchAll(/<li[^>]*>(.*?)<\/li>/gis);
    for (const match of matches) {
      const text = plainTextFromHtml(match[1]);
      if (text) items.push(text);
    }
  }

  return items.slice(0, 8).map((text) => ({
    label: classifyDigestItem(text),
    text: compactDigestText(text),
  }));
}

function EmbeddedPostBlock({ post, featured = false }: { post: NewsMorePost; featured?: boolean }) {
  const safeBody = sanitizeEmbeddedHtml(post.body_html);
  const safeCode = sanitizeEmbeddedHtml(post.code_block);
  const isLiveCode = ['html', 'svg'].includes((post.code_language || '').toLowerCase());
  const digestItems = extractDigestItems(safeBody);
  const showBodyArtifact = safeBody && digestItems.length === 0;

  return (
    <>
      {digestItems.length > 0 ? (
        <div className={`news-more-change-list ${featured ? 'is-featured' : ''}`}>
          {digestItems.map((item, index) => (
            <div className="news-more-change-item" key={`${item.label}-${index}`}>
              <span>{item.label}</span>
              <p>{item.text}</p>
            </div>
          ))}
        </div>
      ) : null}
      {showBodyArtifact ? (
        <div
          className="news-more-post-html"
          dangerouslySetInnerHTML={{ __html: safeBody }}
        />
      ) : null}
      {post.code_block ? (
        isLiveCode ? (
          <div
            className="news-more-post-code-live"
            dangerouslySetInnerHTML={{ __html: safeCode }}
          />
        ) : (
          <details className="news-more-tech-note">
            <summary>Technical note</summary>
            <pre className="news-more-post-code">
              <code>{post.code_block}</code>
            </pre>
          </details>
        )
      ) : null}
    </>
  );
}

export function NewsMorePage({ viewer, supportEmail, onBack, onOpenLanding }: NewsMorePageProps) {
  const [posts, setPosts] = useState<NewsMorePost[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    fetchPublishedNewsMorePosts(controller.signal)
      .then((nextPosts) => {
        if (active) setPosts(nextPosts);
      })
      .catch(() => {
        if (active) setPosts([]);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, []);

  const renderedPosts = useMemo(
    () => (posts.length > 0 ? posts : FALLBACK_POSTS),
    [posts],
  );
  const featured = renderedPosts.find((post) => post.featured) ?? renderedPosts[0] ?? null;

  return (
    <main className="news-more-shell">
      <section className="news-more-hero">
        <img src="/timeline-02.jpg" alt="" aria-hidden="true" />
        <div className="news-more-hero-shade" />
        <nav className="news-more-nav" aria-label="News and More navigation">
          <button type="button" className="news-more-nav-btn" onClick={onBack}>
            <ArrowLeft size={16} />
            Project selection
          </button>
          <button type="button" className="news-more-nav-btn" onClick={onOpenLanding}>
            <ExternalLink size={16} />
            Landing
          </button>
        </nav>
        <div className="news-more-hero-copy">
          <span className="news-more-kicker">News & More</span>
          <h1>What changed, what to look for.</h1>
          <p>
            Short release notes for features touched, behavior changes, and practical updates
            that affect your next project pass.
          </p>
          <div className="news-more-hero-actions">
            <span className="news-more-role">
              <Sparkles size={14} />
              {formatRoleLabel(viewer.role)}
            </span>
            <a className="news-more-support" href={`mailto:${supportEmail}`}>
              <Mail size={14} />
              Contact support
            </a>
          </div>
        </div>
      </section>

      <section className="news-more-content">
        {featured ? (
          <article className="news-more-featured">
            <div>
              <span className="news-more-kicker">{featured.eyebrow}</span>
              <h2>{featured.title}</h2>
              <p>{featured.summary}</p>
              <span className="news-more-date">{formatNewsPostDate(featured)}</span>
            </div>
            <EmbeddedPostBlock post={featured} featured />
          </article>
        ) : null}

        <div className="news-more-grid">
          {renderedPosts.map((post) => (
            <article className="news-more-post-card" key={post.id}>
              <div className="news-more-post-card-head">
                <span>{post.eyebrow}</span>
                <em>{formatNewsPostDate(post)}</em>
              </div>
              <h3>{post.title}</h3>
              <p>{post.summary}</p>
              <EmbeddedPostBlock post={post} />
            </article>
          ))}
        </div>

        {loading ? <p className="news-more-loading">Loading latest posts…</p> : null}
      </section>
    </main>
  );
}
