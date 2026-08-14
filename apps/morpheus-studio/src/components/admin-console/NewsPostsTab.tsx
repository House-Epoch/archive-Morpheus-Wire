import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ArrowLeft,
  Heading1,
  Image as ImageIcon,
  List,
  Monitor,
  Newspaper,
  Smartphone,
  Sparkles,
  Type,
} from 'lucide-react';
import {
  fetchNewsPostsV2,
  createNewsPostV2,
  updateNewsPostV2,
  deleteNewsPostV2,
  type NewsPostV2,
  type NewsPostBlock,
} from '../../lib/adminConsoleApi';
import { NewsPostRenderer } from '../news/NewsPostRenderer';
import type { NewsPost } from '../../lib/newsMore';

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
          <div key={post.id} className="admin-console-card" style={{ display: 'flex', gap: 14, alignItems: 'flex-start' }}>
            {post.cover_image_url ? (
              <img
                src={post.cover_image_url}
                alt=""
                style={{ width: 96, height: 72, objectFit: 'cover', borderRadius: 8, flexShrink: 0 }}
              />
            ) : null}
            <div style={{ display: 'grid', gap: 4, flex: 1 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={{ fontSize: 11, fontWeight: 800, textTransform: 'uppercase', letterSpacing: '0.06em', color: post.status === 'published' ? '#34d399' : '#a4b5c8', background: (post.status === 'published' ? '#34d399' : '#a4b5c8') + '14', padding: '2px 10px', borderRadius: 999 }}>
                  {post.status}
                </span>
                {post.featured && <span style={{ fontSize: 11, fontWeight: 800, color: '#fbbf24', background: 'rgba(251,191,36,0.12)', padding: '2px 10px', borderRadius: 999 }}>Featured</span>}
              </div>
              <h4 style={{ fontSize: 16, fontWeight: 700, color: 'var(--text-primary)' }}>{post.title}</h4>
              <p style={{ color: 'var(--text-secondary)', fontSize: 13 }}>{post.summary || post.blocks.map(b => b.content).join(' ').slice(0, 120) + '…'}</p>
              <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>
                {post.created_by_email} · {post.published_at ? new Date(post.published_at).toLocaleDateString() : new Date(post.created_at).toLocaleDateString()}
              </span>
            </div>
            <button className="admin-console-back" type="button" style={{ minHeight: 32, padding: '0 12px', fontSize: 12 }} onClick={() => setEditing(post)}>
              Edit
            </button>
          </div>
        ))}
        {posts.length === 0 && !loading && (
          <div className="admin-console-card" style={{ textAlign: 'center', color: 'var(--text-muted)' }}>No posts yet.</div>
        )}
      </div>
    </div>
  );
}

type PreviewWidth = 'desktop' | 'mobile';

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
  const [coverImageUrl, setCoverImageUrl] = useState(post?.cover_image_url || '');
  const [status, setStatus] = useState(post?.status || 'draft');
  const [featured, setFeatured] = useState(post?.featured || false);
  const [blocks, setBlocks] = useState<NewsPostBlock[]>(
    post?.blocks?.length ? post.blocks : [{ type: 'paragraph', content: '', attrs: {} }],
  );
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [previewWidth, setPreviewWidth] = useState<PreviewWidth>('desktop');

  const addBlock = (type: NewsPostBlock['type']) => {
    const defaults: Partial<NewsPostBlock> = type === 'embed' ? { attrs: { kind: 'image' } } : { attrs: {} };
    setBlocks([...blocks, { type, content: '', ...defaults } as NewsPostBlock]);
  };

  const updateBlock = (index: number, patch: Partial<NewsPostBlock>) => {
    const next = [...blocks];
    next[index] = { ...next[index], ...patch };
    setBlocks(next);
  };

  const updateBlockAttr = (index: number, key: string, value: unknown) => {
    const next = [...blocks];
    next[index] = { ...next[index], attrs: { ...(next[index].attrs || {}), [key]: value } };
    setBlocks(next);
  };

  const removeBlock = (index: number) => {
    setBlocks(blocks.filter((_, i) => i !== index));
  };

  const moveBlock = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= blocks.length) return;
    const next = [...blocks];
    [next[index], next[target]] = [next[target], next[index]];
    setBlocks(next);
  };

  const handleSave = async () => {
    setSaving(true);
    setSaveError(null);
    try {
      const payload = {
        title,
        slug: slug || title.toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, 80),
        eyebrow,
        summary,
        blocks,
        cover_image_url: coverImageUrl || null,
        status,
        featured,
      };
      if (post) {
        await updateNewsPostV2(teamId, post.id, payload, { accessToken });
      } else {
        await createNewsPostV2(teamId, payload, { accessToken });
      }
      onSave();
    } catch (err) {
      // A silent failure left the editor open with no feedback — the admin
      // clicked Save repeatedly and eventually lost the draft.
      setSaveError(err instanceof Error ? err.message : 'Could not save the post.');
    } finally {
      setSaving(false);
    }
  };

  const previewPost: NewsPost = useMemo(
    () => ({
      id: post?.id || 'preview',
      title,
      slug: slug || 'preview',
      eyebrow,
      summary,
      blocks,
      cover_image_url: coverImageUrl || null,
      status,
      featured,
      sort_order: post?.sort_order ?? 100,
      published_at: post?.published_at ?? null,
      created_at: post?.created_at ?? null,
      updated_at: post?.updated_at ?? null,
    }),
    [post, title, slug, eyebrow, summary, blocks, coverImageUrl, status, featured],
  );

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div className="admin-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <button className="admin-console-back" type="button" onClick={onCancel}>
          <ArrowLeft size={14} />
          Back to posts
        </button>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          {saveError && (
            <span role="alert" style={{ fontSize: 12, color: '#f87171' }}>
              {saveError}
            </span>
          )}
          {onDelete && (
            <button className="admin-console-back" type="button" style={{ borderColor: 'rgba(248,113,113,0.3)', color: '#f87171' }} onClick={onDelete}>
              Delete
            </button>
          )}
          <button className="admin-console-back" type="button" onClick={handleSave} disabled={saving}>
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(0, 1fr)', gap: 18, alignItems: 'start' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18, minWidth: 0 }}>
          <div className="admin-console-card">
            <p className="admin-console-eyebrow">Post metadata</p>
            <div style={{ display: 'grid', gap: 12, marginTop: 8 }}>
              <label style={labelStyle}>
                Title
                <input type="text" value={title} onChange={(e) => setTitle(e.target.value)} style={inputStyle} />
              </label>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                <label style={labelStyle}>
                  Slug
                  <input type="text" value={slug} onChange={(e) => setSlug(e.target.value)} style={inputStyle} placeholder="auto-from-title" />
                </label>
                <label style={labelStyle}>
                  Eyebrow
                  <input type="text" value={eyebrow} onChange={(e) => setEyebrow(e.target.value)} style={inputStyle} />
                </label>
              </div>
              <label style={labelStyle}>
                Summary
                <textarea value={summary} onChange={(e) => setSummary(e.target.value)} rows={2} style={inputStyle} />
              </label>
              <label style={labelStyle}>
                Cover image URL
                <input
                  type="url"
                  value={coverImageUrl}
                  onChange={(e) => setCoverImageUrl(e.target.value)}
                  style={inputStyle}
                  placeholder="https://…"
                />
              </label>
              <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
                <select
                  value={status}
                  onChange={(e) => setStatus(e.target.value as 'draft' | 'published' | 'scheduled' | 'archived')}
                  style={inputStyle}
                >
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

          <div className="admin-console-card">
            <p className="admin-console-eyebrow">Content blocks</p>
            <div style={{ display: 'flex', gap: 6, margin: '10px 0', flexWrap: 'wrap' }}>
              <ToolbarButton icon={<Type size={14} />} label="Paragraph" onClick={() => addBlock('paragraph')} />
              <ToolbarButton icon={<Heading1 size={14} />} label="Heading" onClick={() => addBlock('heading')} />
              <ToolbarButton icon={<List size={14} />} label="Bullet" onClick={() => addBlock('bullet')} />
              <ToolbarButton icon={<ImageIcon size={14} />} label="Embed" onClick={() => addBlock('embed')} />
            </div>
            <div style={{ display: 'grid', gap: 10 }}>
              {blocks.map((block, i) => (
                <BlockRow
                  key={i}
                  block={block}
                  index={i}
                  total={blocks.length}
                  onChange={(patch) => updateBlock(i, patch)}
                  onChangeAttr={(key, value) => updateBlockAttr(i, key, value)}
                  onRemove={() => removeBlock(i)}
                  onMove={(delta) => moveBlock(i, delta)}
                />
              ))}
              {blocks.length === 0 ? (
                <p style={{ color: 'var(--text-muted)', fontSize: 13 }}>Add a block above to get started.</p>
              ) : null}
            </div>
          </div>
        </div>

        <div style={{ position: 'sticky', top: 16, display: 'flex', flexDirection: 'column', gap: 12, minWidth: 0 }}>
          <div className="admin-console-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <Sparkles size={14} />
              <strong style={{ fontSize: 13 }}>Live preview</strong>
            </div>
            <div style={{ display: 'inline-flex', borderRadius: 999, border: '1px solid var(--border-subtle, rgba(215, 234, 255, 0.08))', padding: 2 }}>
              <ViewportToggle
                active={previewWidth === 'desktop'}
                onClick={() => setPreviewWidth('desktop')}
                icon={<Monitor size={14} />}
                label="Desktop"
              />
              <ViewportToggle
                active={previewWidth === 'mobile'}
                onClick={() => setPreviewWidth('mobile')}
                icon={<Smartphone size={14} />}
                label="Mobile"
              />
            </div>
          </div>

          <div
            className="admin-console-card"
            style={{
              padding: 0,
              overflow: 'hidden',
              background: '#0b0e14',
            }}
          >
            <div
              style={{
                margin: '0 auto',
                width: previewWidth === 'mobile' ? 380 : '100%',
                maxWidth: '100%',
                background: '#f7f9fc',
                padding: 24,
                minHeight: 600,
                transition: 'width 200ms ease',
              }}
            >
              <NewsPostRenderer post={previewPost} variant="full" />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function BlockRow({
  block,
  index,
  total,
  onChange,
  onChangeAttr,
  onRemove,
  onMove,
}: {
  block: NewsPostBlock;
  index: number;
  total: number;
  onChange(patch: Partial<NewsPostBlock>): void;
  onChangeAttr(key: string, value: unknown): void;
  onRemove(): void;
  onMove(delta: -1 | 1): void;
}) {
  const embedKind = String(block.attrs?.kind || 'image');
  return (
    <div style={{ display: 'grid', gap: 6, padding: 10, border: '1px solid var(--border-subtle)', borderRadius: 10, background: 'rgba(15,23,35,0.5)' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <span style={{ fontSize: 11, fontWeight: 700, color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
          {block.type}
          {block.type === 'embed' ? ` · ${embedKind}` : ''}
        </span>
        <div style={{ display: 'flex', gap: 4 }}>
          <button className="admin-console-back" type="button" style={tinyBtn} disabled={index === 0} onClick={() => onMove(-1)}>↑</button>
          <button className="admin-console-back" type="button" style={tinyBtn} disabled={index === total - 1} onClick={() => onMove(1)}>↓</button>
          <button className="admin-console-back" type="button" style={tinyBtn} onClick={onRemove}>✕</button>
        </div>
      </div>

      {block.type === 'heading' ? (
        <div style={{ display: 'grid', gridTemplateColumns: '80px 1fr', gap: 6 }}>
          <select
            value={Number(block.attrs?.level) || 2}
            onChange={(e) => onChangeAttr('level', Number(e.target.value))}
            style={inputStyle}
          >
            <option value={2}>H2</option>
            <option value={3}>H3</option>
            <option value={4}>H4</option>
          </select>
          <input
            type="text"
            value={block.content}
            onChange={(e) => onChange({ content: e.target.value })}
            placeholder="Heading text"
            style={inputStyle}
          />
        </div>
      ) : block.type === 'embed' ? (
        <div style={{ display: 'grid', gap: 6 }}>
          <select
            value={embedKind}
            onChange={(e) => onChangeAttr('kind', e.target.value)}
            style={inputStyle}
          >
            <option value="image">Image</option>
            <option value="video">Video</option>
            <option value="code">Code</option>
            <option value="html">HTML</option>
          </select>
          {embedKind === 'image' || embedKind === 'video' ? (
            <input
              type="url"
              value={String(block.attrs?.src || '')}
              onChange={(e) => onChangeAttr('src', e.target.value)}
              placeholder={`${embedKind} URL`}
              style={inputStyle}
            />
          ) : null}
          {embedKind === 'code' ? (
            <input
              type="text"
              value={String(block.attrs?.language || '')}
              onChange={(e) => onChangeAttr('language', e.target.value)}
              placeholder="language (e.g. javascript, python)"
              style={inputStyle}
            />
          ) : null}
          <textarea
            value={block.content}
            onChange={(e) => onChange({ content: e.target.value })}
            rows={embedKind === 'html' || embedKind === 'code' ? 5 : 2}
            placeholder={
              embedKind === 'image'
                ? 'Caption or alt text'
                : embedKind === 'video'
                ? 'Caption (optional)'
                : embedKind === 'code'
                ? 'Code…'
                : 'HTML…'
            }
            style={{ ...inputStyle, fontFamily: embedKind === 'code' || embedKind === 'html' ? 'ui-monospace, SFMono-Regular, Menlo, monospace' : undefined }}
          />
        </div>
      ) : (
        <textarea
          value={block.content}
          onChange={(e) => onChange({ content: e.target.value })}
          rows={block.type === 'paragraph' ? 3 : 2}
          placeholder={block.type === 'bullet' ? 'Bullet item…' : 'Body text…'}
          style={inputStyle}
        />
      )}
    </div>
  );
}

function ToolbarButton({ icon, label, onClick }: { icon: React.ReactNode; label: string; onClick(): void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '6px 12px', borderRadius: 8, border: '1px solid var(--border-subtle)', background: 'rgba(255,255,255,0.04)', color: 'var(--text-primary)', fontSize: 12, fontWeight: 700, cursor: 'pointer' }}
    >
      {icon}
      {label}
    </button>
  );
}

function ViewportToggle({
  active,
  onClick,
  icon,
  label,
}: {
  active: boolean;
  onClick(): void;
  icon: React.ReactNode;
  label: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 4,
        padding: '4px 10px',
        borderRadius: 999,
        border: 'none',
        background: active ? '#0f172a' : 'transparent',
        color: active ? '#fff' : 'var(--text-secondary, #a4b5c8)',
        fontSize: 12,
        fontWeight: 700,
        cursor: 'pointer',
      }}
    >
      {icon}
      {label}
    </button>
  );
}

const inputStyle: React.CSSProperties = {
  padding: '10px 14px',
  borderRadius: 10,
  border: '1px solid var(--border-subtle)',
  fontSize: 13,
  outline: 'none',
  background: 'rgba(6, 11, 18, 0.7)',
  color: 'var(--text-primary)',
};

const labelStyle: React.CSSProperties = { display: 'grid', gap: 4, fontSize: 13, fontWeight: 600 };

const tinyBtn: React.CSSProperties = { minHeight: 28, padding: '0 8px', fontSize: 11 };
