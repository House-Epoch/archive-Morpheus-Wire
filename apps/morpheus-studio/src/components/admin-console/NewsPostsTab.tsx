import { useCallback, useEffect, useState } from 'react';
import { ArrowLeft, Bold, Italic, List, Newspaper, Type } from 'lucide-react';
import {
  fetchNewsPostsV2,
  createNewsPostV2,
  updateNewsPostV2,
  deleteNewsPostV2,
  type NewsPostV2,
  type NewsPostBlock,
} from '../../lib/adminConsoleApi';

export function NewsPostsTab({ teamId, accessToken }: { teamId: string; accessToken: string }) {
  const [posts, setPosts] = useState<NewsPostV2[]>([]);
  const [loading, setLoading] = useState(false);
  const [editing, setEditing] = useState<NewsPostV2 | null>(null);
  const [isNew, setIsNew] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchNewsPostsV2(teamId, { accessToken, includeDrafts: true, limit: 50 });
      setPosts(data.posts);
    } catch {
      // ignore
    } finally {
      setLoading(false);
    }
  }, [accessToken, teamId]);

  useEffect(() => {
    load();
  }, [load]);

  if (editing || isNew) {
    return (
      <PostEditor
        post={editing}
        teamId={teamId}
        accessToken={accessToken}
        onSave={() => { load(); setEditing(null); setIsNew(false); }}
        onCancel={() => { setEditing(null); setIsNew(false); }}
        onDelete={editing ? async () => {
          await deleteNewsPostV2(teamId, editing.id, { accessToken });
          load();
          setEditing(null);
        } : undefined}
      />
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="admin-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <p className="admin-console-eyebrow">News & Posts</p>
          <h3>Published content</h3>
        </div>
        <button className="admin-console-back" type="button" onClick={() => setIsNew(true)}>
          <Newspaper size={14} />
          New post
        </button>
      </div>

      <div style={{ display: 'grid', gap: 14 }}>
        {posts.map((post) => (
          <div key={post.id} className="admin-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 14 }}>
            <div style={{ display: 'grid', gap: 4 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontSize: 11, fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.06em', color: post.status === 'published' ? '#059669' : '#64748b', background: (post.status === 'published' ? '#059669' : '#64748b') + '14', padding: '2px 10px', borderRadius: 999 }}>
                  {post.status}
                </span>
                {post.featured && <span style={{ fontSize: 11, fontWeight: 800, color: '#d97706', background: 'rgba(217,119,6,0.12)', padding: '2px 10px', borderRadius: 999 }}>Featured</span>}
              </div>
              <h4 style={{ fontSize: 16, fontWeight: 700, color: '#0f172a' }}>{post.title}</h4>
              <p style={{ color: '#5f6b7a', fontSize: 13 }}>{post.summary || post.blocks.map(b => b.content).join(' ').slice(0, 120) + '…'}</p>
              <span style={{ color: '#94a3b8', fontSize: 11 }}>
                {post.created_by_email} · {post.published_at ? new Date(post.published_at).toLocaleDateString() : new Date(post.created_at).toLocaleDateString()}
              </span>
            </div>
            <button className="admin-console-back" type="button" style={{ minHeight: 32, padding: '0 12px', fontSize: 12 }} onClick={() => setEditing(post)}>
              Edit
            </button>
          </div>
        ))}
        {posts.length === 0 && !loading && (
          <div className="admin-console-card" style={{ textAlign: 'center', color: '#94a3b8' }}>No posts yet.</div>
        )}
      </div>
    </div>
  );
}

function PostEditor({
  post,
  teamId,
  accessToken,
  onSave,
  onCancel,
  onDelete,
}: {
  post: NewsPostV2 | null;
  teamId: string;
  accessToken: string;
  onSave(): void;
  onCancel(): void;
  onDelete?(): void;
}) {
  const [title, setTitle] = useState(post?.title || '');
  const [slug, setSlug] = useState(post?.slug || '');
  const [eyebrow, setEyebrow] = useState(post?.eyebrow || 'Update');
  const [summary, setSummary] = useState(post?.summary || '');
  const [status, setStatus] = useState(post?.status || 'draft');
  const [featured, setFeatured] = useState(post?.featured || false);
  const [blocks, setBlocks] = useState<NewsPostBlock[]>(post?.blocks || [{ type: 'paragraph', content: '', attrs: {} }]);
  const [saving, setSaving] = useState(false);

  const addBlock = (type: NewsPostBlock['type']) => {
    setBlocks([...blocks, { type, content: '', attrs: {} }]);
  };

  const updateBlock = (index: number, patch: Partial<NewsPostBlock>) => {
    const next = [...blocks];
    next[index] = { ...next[index], ...patch };
    setBlocks(next);
  };

  const removeBlock = (index: number) => {
    setBlocks(blocks.filter((_, i) => i !== index));
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const payload = { title, slug: slug || title.toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, 80), eyebrow, summary, blocks, status, featured };
      if (post) {
        await updateNewsPostV2(teamId, post.id, payload, { accessToken });
      } else {
        await createNewsPostV2(teamId, payload, { accessToken });
      }
      onSave();
    } catch {
      // ignore
    } finally {
      setSaving(false);
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="admin-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <button className="admin-console-back" type="button" onClick={onCancel}>
          <ArrowLeft size={14} />
          Back to posts
        </button>
        <div style={{ display: 'flex', gap: 8 }}>
          {onDelete && (
            <button className="admin-console-back" type="button" style={{ borderColor: 'rgba(220,38,38,0.3)', color: '#dc2626' }} onClick={onDelete}>
              Delete
            </button>
          )}
          <button className="admin-console-back" type="button" onClick={handleSave} disabled={saving}>
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      </div>

      <div className="admin-console-card">
        <p className="admin-console-eyebrow">Post metadata</p>
        <div style={{ display: 'grid', gap: 12, marginTop: 8 }}>
          <label style={{ display: 'grid', gap: 4, fontSize: 13, fontWeight: 600 }}>
            Title
            <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} style={inputStyle} />
          </label>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <label style={{ display: 'grid', gap: 4, fontSize: 13, fontWeight: 600 }}>
              Slug
              <input type="text" value={slug} onChange={(e) => setSlug(e.target.value)} style={inputStyle} />
            </label>
            <label style={{ display: 'grid', gap: 4, fontSize: 13, fontWeight: 600 }}>
              Eyebrow
              <input type="text" value={eyebrow} onChange={(e) => setEyebrow(e.target.value)} style={inputStyle} />
            </label>
          </div>
          <label style={{ display: 'grid', gap: 4, fontSize: 13, fontWeight: 600 }}>
            Summary
            <textarea value={summary} onChange={(e) => setSummary(e.target.value)} rows={2} style={inputStyle} />
          </label>
          <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
            <select value={status} onChange={(e) => setStatus(e.target.value as 'draft' | 'published' | 'scheduled' | 'archived')} style={inputStyle}>
              <option value="draft">Draft</option>
              <option value="published">Published</option>
              <option value="scheduled">Scheduled</option>
              <option value="archived">Archived</option>
            </select>
            <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, fontWeight: 600 }}>
              <input type="checkbox" checked={featured} onChange={(e) => setFeatured(e.target.checked)} />
              Featured
            </label>
          </div>
        </div>
      </div>

      {/* Block editor */}
      <div className="admin-console-card">
        <p className="admin-console-eyebrow">Content editor</p>
        <div style={{ display: 'flex', gap: 6, margin: '10px 0', flexWrap: 'wrap' }}>
          <ToolbarButton icon={<Bold size={14} />} label="Bold" onClick={() => { /* Applied via textarea formatting hints */ }} />
          <ToolbarButton icon={<Italic size={14} />} label="Italic" onClick={() => {}} />
          <ToolbarButton icon={<Type size={14} />} label="Title" onClick={() => addBlock('heading')} />
          <ToolbarButton icon={<List size={14} />} label="Bullets" onClick={() => addBlock('bullet')} />
        </div>
        <div style={{ display: 'grid', gap: 10 }}>
          {blocks.map((block, i) => (
            <div key={i} style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
              <span style={{ fontSize: 11, fontWeight: 700, color: '#94a3b8', textTransform: 'uppercase', paddingTop: 8, minWidth: 60 }}>{block.type}</span>
              <textarea
                value={block.content}
                onChange={(e) => updateBlock(i, { content: e.target.value })}
                rows={block.type === 'paragraph' ? 3 : 2}
                style={{ ...inputStyle, flex: 1, fontFamily: 'system-ui, -apple-system, sans-serif' }}
                placeholder={block.type === 'heading' ? 'Heading text…' : block.type === 'bullet' ? '• Bullet item…' : 'Body text…'}
              />
              <button className="admin-console-back" type="button" style={{ minHeight: 32, padding: '0 8px', fontSize: 11 }} onClick={() => removeBlock(i)}>
                ✕
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Live preview */}
      <div className="admin-console-card" style={{ background: '#f7f9fc' }}>
        <p className="admin-console-eyebrow">Live preview</p>
        <div style={{ marginTop: 8 }}>
          <h1 style={{ fontSize: 24, fontWeight: 800, marginBottom: 8 }}>{title || 'Untitled'}</h1>
          <p style={{ color: '#94a3b8', fontSize: 12, marginBottom: 16 }}>{eyebrow}</p>
          {blocks.map((block, i) => {
            if (block.type === 'heading') return <h2 key={i} style={{ fontSize: 20, fontWeight: 700, margin: '12px 0 6px' }}>{block.content}</h2>;
            if (block.type === 'bullet') return <li key={i} style={{ marginLeft: 18, color: '#1f2937', fontSize: 14 }}>{block.content}</li>;
            return <p key={i} style={{ color: '#1f2937', fontSize: 14, lineHeight: 1.6, margin: '6px 0' }}>{block.content}</p>;
          })}
        </div>
      </div>
    </div>
  );
}

function ToolbarButton({ icon, label, onClick }: { icon: React.ReactNode; label: string; onClick(): void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '6px 12px', borderRadius: 8, border: '1px solid rgba(15,23,42,0.1)', background: '#fff', fontSize: 12, fontWeight: 700, cursor: 'pointer' }}
    >
      {icon}
      {label}
    </button>
  );
}

const inputStyle: React.CSSProperties = {
  padding: '10px 14px',
  borderRadius: 10,
  border: '1px solid rgba(15, 23, 42, 0.1)',
  fontSize: 13,
  outline: 'none',
  background: '#fff',
};
