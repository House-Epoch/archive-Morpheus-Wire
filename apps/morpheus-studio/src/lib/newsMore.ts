export interface NewsPostBlock {
  type: 'paragraph' | 'heading' | 'bullet' | 'embed';
  content: string;
  attrs?: Record<string, unknown>;
}

export interface NewsPost {
  id: string;
  title: string;
  slug: string;
  eyebrow: string;
  summary: string;
  blocks: NewsPostBlock[];
  cover_image_url: string | null;
  status?: 'draft' | 'published' | 'scheduled' | 'archived' | string;
  featured: boolean;
  sort_order: number;
  published_at: string | null;
  created_by_email?: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export async function fetchPublishedNewsPosts(signal?: AbortSignal): Promise<NewsPost[]> {
  const response = await fetch('/api/news-more/posts?limit=40', { signal });
  if (!response.ok) {
    throw new Error(`News & More API ${response.status}`);
  }
  const payload = (await response.json()) as { posts?: NewsPost[] };
  return Array.isArray(payload.posts) ? payload.posts.map(normalizePost) : [];
}

function normalizePost(raw: NewsPost): NewsPost {
  return {
    ...raw,
    blocks: Array.isArray(raw.blocks) ? raw.blocks : [],
    cover_image_url: raw.cover_image_url ?? null,
    featured: Boolean(raw.featured),
    sort_order: (() => {
      const n = Number(raw.sort_order);
      return Number.isFinite(n) ? n : 100;
    })(),
  };
}

export function sanitizeEmbeddedHtml(html: string): string {
  const source = String(html || '');
  if (!source.trim()) return '';

  if (typeof window === 'undefined' || typeof DOMParser === 'undefined') {
    return source
      .replace(/<\s*script\b[^>]*>.*?<\s*\/\s*script\s*>/gis, '')
      .replace(/<\s*iframe\b[^>]*>.*?<\s*\/\s*iframe\s*>/gis, '')
      .replace(/\s+on[a-z]+\s*=\s*(['"]).*?\1/gis, '')
      .replace(/\s+on[a-z]+\s*=\s*[^\s>]+/gis, '')
      .replace(/javascript\s*:/gi, '');
  }

  const parser = new DOMParser();
  const doc = parser.parseFromString(`<div>${source}</div>`, 'text/html');
  doc.querySelectorAll('script, iframe').forEach((node) => node.remove());
  doc.querySelectorAll('*').forEach((node) => {
    [...node.attributes].forEach((attribute) => {
      const name = attribute.name.toLowerCase();
      const value = attribute.value.toLowerCase();
      if (name.startsWith('on') || value.includes('javascript:')) {
        node.removeAttribute(attribute.name);
      }
    });
  });
  return doc.body.firstElementChild?.innerHTML ?? '';
}

export function formatNewsPostDate(post: Pick<NewsPost, 'published_at' | 'created_at'>): string {
  const raw = post.published_at || post.created_at;
  if (!raw) return 'Draft';
  const date = new Date(raw);
  if (!Number.isFinite(date.getTime())) return 'Draft';
  return new Intl.DateTimeFormat('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  }).format(date);
}
