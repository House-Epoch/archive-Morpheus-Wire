import { useEffect, useState } from 'react';
import { ArrowRight, Newspaper } from 'lucide-react';
import { fetchPublishedNewsPosts, formatNewsPostDate, type NewsPost } from '../lib/newsMore';

const STRIP_LIMIT = 3;

export function HomeNewsStrip() {
  const [posts, setPosts] = useState<NewsPost[]>([]);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    fetchPublishedNewsPosts(controller.signal)
      .then((nextPosts) => {
        if (!active) return;
        const recent = [...nextPosts]
          .sort((a, b) => publishedTime(b) - publishedTime(a))
          .slice(0, STRIP_LIMIT);
        setPosts(recent);
      })
      .catch(() => {
        if (active) setPosts([]);
      })
      .finally(() => {
        if (active) setLoaded(true);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, []);

  if (!loaded || posts.length === 0) return null;

  const openNewsMore = () => {
    if (typeof window === 'undefined') return;
    window.dispatchEvent(new CustomEvent('morpheus:open-news-more'));
  };

  return (
    <section className="home-news-strip glass-panel" aria-label="News & More">
      <div className="home-news-strip-head">
        <div className="home-news-strip-title">
          <Newspaper size={14} />
          <span className="section-kicker">News & More</span>
        </div>
        <button type="button" className="home-news-strip-link" onClick={openNewsMore}>
          See all
          <ArrowRight size={14} />
        </button>
      </div>

      <div className="home-news-strip-grid">
        {posts.map((post) => (
          <button
            key={post.id}
            type="button"
            className="home-news-strip-card"
            onClick={openNewsMore}
          >
            {post.cover_image_url ? (
              <div className="home-news-strip-card-cover">
                <img src={post.cover_image_url} alt="" loading="lazy" />
              </div>
            ) : (
              <div className="home-news-strip-card-cover home-news-strip-card-cover-empty" aria-hidden="true" />
            )}
            <div className="home-news-strip-card-body">
              <div className="home-news-strip-card-meta">
                <span>{post.eyebrow}</span>
                <em>{formatNewsPostDate(post)}</em>
              </div>
              <h4>{post.title}</h4>
              {post.summary ? <p>{post.summary}</p> : null}
            </div>
          </button>
        ))}
      </div>
    </section>
  );
}

function publishedTime(post: NewsPost): number {
  const raw = post.published_at || post.created_at;
  if (!raw) return 0;
  const t = new Date(raw).getTime();
  return Number.isFinite(t) ? t : 0;
}
