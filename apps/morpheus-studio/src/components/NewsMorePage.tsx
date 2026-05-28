import { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, ExternalLink, Mail, Sparkles } from 'lucide-react';
import {
  fetchPublishedNewsPosts,
  formatNewsPostDate,
  type NewsPost,
} from '../lib/newsMore';
import { formatRoleLabel } from '../lib/permissions';
import type { AuthViewerState } from '../types/auth';
import { NewsPostRenderer } from './news/NewsPostRenderer';

interface NewsMorePageProps {
  viewer: AuthViewerState;
  supportEmail: string;
  onBack(): void;
  onOpenLanding(): void;
}

const FALLBACK_POSTS: NewsPost[] = [
  {
    id: 'pipeline-notes',
    title: 'Pipeline notes are moving into cleaner manifest checkpoints.',
    slug: 'pipeline-notes',
    eyebrow: 'Pipeline',
    summary:
      'Recent work centers on parser-tolerant graph creation, smoother recovery, and fewer interrupted gates between script and media.',
    blocks: [
      {
        type: 'paragraph',
        content:
          'Graph checks stay visible while output keeps moving — fewer interrupted gates between script and media.',
      },
    ],
    cover_image_url: null,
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
    slug: 'reference-images',
    eyebrow: 'Creative tools',
    summary:
      'Uploaded references, generated references, covers, and frame outputs are being tuned to stay easier to audit.',
    blocks: [],
    cover_image_url: null,
    status: 'published',
    featured: false,
    sort_order: 20,
    published_at: null,
    created_at: null,
    updated_at: null,
  },
];

export function NewsMorePage({ viewer, supportEmail, onBack, onOpenLanding }: NewsMorePageProps) {
  const [posts, setPosts] = useState<NewsPost[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    fetchPublishedNewsPosts(controller.signal)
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
  const rest = featured ? renderedPosts.filter((post) => post.id !== featured.id) : renderedPosts;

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
            {featured.cover_image_url ? (
              <div className="news-more-featured-cover">
                <img src={featured.cover_image_url} alt="" loading="lazy" />
              </div>
            ) : null}
            <div className="news-more-featured-copy">
              <span className="news-more-kicker">{featured.eyebrow}</span>
              <h2>{featured.title}</h2>
              {featured.summary ? <p>{featured.summary}</p> : null}
              <span className="news-more-date">{formatNewsPostDate(featured)}</span>
            </div>
            <div className="news-more-featured-body">
              <NewsPostRenderer post={featured} variant="full" />
            </div>
          </article>
        ) : null}

        <div className="news-more-grid">
          {rest.map((post) => (
            <article className="news-more-post-card" key={post.id}>
              {post.cover_image_url ? (
                <div className="news-more-post-card-cover">
                  <img src={post.cover_image_url} alt="" loading="lazy" />
                </div>
              ) : null}
              <div className="news-more-post-card-head">
                <span>{post.eyebrow}</span>
                <em>{formatNewsPostDate(post)}</em>
              </div>
              <h3>{post.title}</h3>
              {post.summary ? <p>{post.summary}</p> : null}
            </article>
          ))}
        </div>

        {loading ? <p className="news-more-loading">Loading latest posts…</p> : null}
      </section>
    </main>
  );
}
