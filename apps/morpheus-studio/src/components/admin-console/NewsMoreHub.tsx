import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { AlertTriangle, Eye, Loader2, Newspaper, RefreshCw, Send, X } from 'lucide-react';
import {
  createNewsMorePost,
  fetchNewsMorePosts,
  listTeams,
} from '../../lib/adminConsoleApi';
import {
  formatNewsPostDate,
  sanitizeEmbeddedHtml,
  type NewsMorePost,
  type NewsMorePostDraft,
} from '../../lib/newsMore';

interface NewsMoreHubProps {
  accessToken: string | null;
}

const emptyDraft: NewsMorePostDraft = {
  title: '',
  eyebrow: 'Update',
  summary: '',
  body_html: '',
  code_block: '',
  code_language: 'html',
  status: 'published',
  featured: false,
  sort_order: 100,
};

function EmbeddedPreview({ draft }: { draft: Pick<NewsMorePostDraft, 'body_html' | 'code_block' | 'code_language'> }) {
  const safeBody = sanitizeEmbeddedHtml(draft.body_html);
  const safeCode = sanitizeEmbeddedHtml(draft.code_block);
  const liveCode = ['html', 'svg'].includes(draft.code_language.toLowerCase());

  return (
    <div className="admin-console-news-preview">
      {safeBody ? (
        <div
          className="admin-console-news-preview-html"
          dangerouslySetInnerHTML={{ __html: safeBody }}
        />
      ) : (
        <p className="admin-console-news-preview-empty">Body HTML preview appears here.</p>
      )}
      {draft.code_block ? (
        liveCode ? (
          <div
            className="admin-console-news-preview-code-live"
            dangerouslySetInnerHTML={{ __html: safeCode }}
          />
        ) : (
          <pre className="admin-console-news-preview-code">
            <code>{draft.code_block}</code>
          </pre>
        )
      ) : null}
    </div>
  );
}

export function NewsMoreHub({ accessToken }: NewsMoreHubProps) {
  const [teamId, setTeamId] = useState<string | null>(null);
  const [posts, setPosts] = useState<NewsMorePost[]>([]);
  const [draft, setDraft] = useState<NewsMorePostDraft>(emptyDraft);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    if (!accessToken) return;
    let cancelled = false;
    (async () => {
      try {
        const list = await listTeams({ accessToken });
        if (!cancelled && list.length > 0) setTeamId(list[0].id);
      } catch (err) {
        if (!cancelled) setError((err as Error).message);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [accessToken]);

  const loadPosts = useCallback(async () => {
    if (!accessToken || !teamId) return;
    setLoading(true);
    setError(null);
    try {
      const result = await fetchNewsMorePosts(teamId, { accessToken, includeDrafts: true, limit: 80 });
      setPosts(result.posts);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId]);

  useEffect(() => {
    if (teamId) void loadPosts();
  }, [teamId, loadPosts]);

  const publishedCount = useMemo(
    () => posts.filter((post) => post.status === 'published').length,
    [posts],
  );

  const updateDraft = <K extends keyof NewsMorePostDraft>(field: K, value: NewsMorePostDraft[K]) => {
    setDraft((current) => ({ ...current, [field]: value }));
  };

  const submitPost = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!accessToken || !teamId || saving) return;
    setSaving(true);
    setError(null);
    setMessage(null);
    try {
      await createNewsMorePost(teamId, draft, { accessToken });
      setDraft(emptyDraft);
      setMessage(draft.status === 'published' ? 'News & More post published.' : 'Draft saved.');
      await loadPosts();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  };

  if (!accessToken) {
    return (
      <div className="admin-console-usage-empty">
        <Newspaper size={20} />
        <p>Sign in to publish News & More posts.</p>
      </div>
    );
  }

  return (
    <div className="admin-console-usage-hub">
      <div className="admin-console-usage-header">
        <div>
          <p className="admin-console-eyebrow">News & More</p>
          <h3>Publish update posts</h3>
          <p>Posts appear on the News & More page from project selection. HTML and CSS animation blocks render live.</p>
        </div>
        <div className="admin-console-usage-header-controls">
          <button className="admin-console-usage-refresh" type="button" onClick={loadPosts} disabled={loading}>
            <RefreshCw size={14} className={loading ? 'is-spinning' : ''} />
            Refresh
          </button>
        </div>
      </div>

      {error ? (
        <div className="admin-console-usage-error">
          <AlertTriangle size={16} />
          <span>{error}</span>
          <button type="button" onClick={() => setError(null)} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
            <X size={14} />
          </button>
        </div>
      ) : null}
      {message ? <div className="admin-console-usage-empty is-success">{message}</div> : null}

      <section className="admin-console-card admin-console-news-composer">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">Composer</p>
            <h3>Post body, graphics, and live blocks</h3>
          </div>
          <span className="admin-console-badge is-enabled">{publishedCount} published</span>
        </div>

        <form className="admin-console-news-form" onSubmit={submitPost}>
          <div className="admin-console-news-form-grid">
            <label>
              <span>Eyebrow</span>
              <input
                value={draft.eyebrow}
                onChange={(event) => updateDraft('eyebrow', event.target.value)}
                placeholder="Release notes"
              />
            </label>
            <label>
              <span>Status</span>
              <select
                value={draft.status}
                onChange={(event) => updateDraft('status', event.target.value as NewsMorePostDraft['status'])}
              >
                <option value="published">Published</option>
                <option value="draft">Draft</option>
              </select>
            </label>
            <label>
              <span>Sort order</span>
              <input
                type="number"
                value={draft.sort_order}
                onChange={(event) => updateDraft('sort_order', Number(event.target.value) || 100)}
              />
            </label>
          </div>

          <label>
            <span>Title</span>
            <input
              value={draft.title}
              onChange={(event) => updateDraft('title', event.target.value)}
              placeholder="Short update headline"
              required
            />
          </label>

          <label>
            <span>Summary</span>
            <textarea
              value={draft.summary}
              onChange={(event) => updateDraft('summary', event.target.value)}
              placeholder="One compact paragraph for the card."
              rows={3}
            />
          </label>

          <label>
            <span>Body HTML</span>
            <textarea
              value={draft.body_html}
              onChange={(event) => updateDraft('body_html', event.target.value)}
              placeholder="<div class='release-strip'>...</div><style>...</style>"
              rows={7}
            />
          </label>

          <div className="admin-console-news-form-grid">
            <label>
              <span>Code language</span>
              <select
                value={draft.code_language}
                onChange={(event) => updateDraft('code_language', event.target.value)}
              >
                <option value="html">HTML live block</option>
                <option value="svg">SVG live block</option>
                <option value="css">CSS/code sample</option>
                <option value="json">JSON/code sample</option>
                <option value="text">Text/code sample</option>
              </select>
            </label>
            <label className="admin-console-news-checkbox">
              <input
                type="checkbox"
                checked={draft.featured}
                onChange={(event) => updateDraft('featured', event.target.checked)}
              />
              <span>Feature this post</span>
            </label>
          </div>

          <label>
            <span>Embedded code block</span>
            <textarea
              value={draft.code_block}
              onChange={(event) => updateDraft('code_block', event.target.value)}
              placeholder="<div class='animated-meter'>...</div>"
              rows={7}
            />
          </label>

          <div className="admin-console-news-actions">
            <button className="admin-console-usage-refresh" type="submit" disabled={saving || !draft.title.trim()}>
              {saving ? <Loader2 size={14} className="is-spinning" /> : <Send size={14} />}
              {saving ? 'Publishing…' : draft.status === 'published' ? 'Publish post' : 'Save draft'}
            </button>
          </div>
        </form>

        <div className="admin-console-news-preview-wrap">
          <div className="admin-console-section-heading">
            <div>
              <p className="admin-console-eyebrow">Preview</p>
              <h3>{draft.title || 'Untitled post'}</h3>
            </div>
            <Eye size={16} />
          </div>
          <p className="admin-console-news-preview-summary">{draft.summary || 'Summary preview appears here.'}</p>
          <EmbeddedPreview draft={draft} />
        </div>
      </section>

      <section className="admin-console-card">
        <div className="admin-console-section-heading">
          <div>
            <p className="admin-console-eyebrow">Published history</p>
            <h3>{posts.length} post{posts.length === 1 ? '' : 's'}</h3>
          </div>
        </div>
        {posts.length === 0 && !loading ? (
          <div className="admin-console-usage-empty">
            <Newspaper size={20} />
            <p>No News & More posts yet.</p>
          </div>
        ) : (
          <div className="admin-console-permission-table">
            {posts.map((post) => (
              <div className="admin-console-permission-row" key={post.id}>
                <div>
                  <strong>{post.title}</strong>
                  <span>
                    {post.eyebrow} · {post.status || 'draft'} · {formatNewsPostDate(post)}
                    {post.created_by_email ? ` · ${post.created_by_email}` : ''}
                  </span>
                </div>
                <div className={`admin-console-badge ${post.status === 'published' ? 'is-enabled' : 'is-disabled'}`.trim()}>
                  {post.featured ? 'featured' : post.status || 'draft'}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
