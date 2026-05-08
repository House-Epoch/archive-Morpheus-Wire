import DOMPurify from 'dompurify';

export interface NewsMorePost {
  id: string;
  title: string;
  eyebrow: string;
  summary: string;
  body_html: string;
  code_block: string;
  code_language: string;
  status?: 'draft' | 'published' | string;
  featured: boolean;
  sort_order: number;
  published_at: string | null;
  created_by_email?: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface NewsMorePostDraft {
  title: string;
  eyebrow: string;
  summary: string;
  body_html: string;
  code_block: string;
  code_language: string;
  status: 'draft' | 'published';
  featured: boolean;
  sort_order: number;
}

export async function fetchPublishedNewsMorePosts(signal?: AbortSignal): Promise<NewsMorePost[]> {
  const response = await fetch('/api/news-more/posts?limit=40', { signal });
  if (!response.ok) {
    throw new Error(`News & More API ${response.status}`);
  }
  const payload = (await response.json()) as { posts?: NewsMorePost[] };
  return Array.isArray(payload.posts) ? payload.posts : [];
}

export function sanitizeEmbeddedHtml(html: string): string {
  const source = String(html || '');
  if (!source.trim()) return '';
  return DOMPurify.sanitize(source, {
    ALLOWED_TAGS: [
      'p', 'br', 'b', 'i', 'em', 'strong', 'a', 'ul', 'ol', 'li',
      'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'code', 'pre',
      'span', 'div', 'img', 'table', 'thead', 'tbody', 'tr', 'th', 'td',
      'hr', 'sup', 'sub', 'mark', 'small', 'del', 'ins', 'abbr', 'details',
      'summary', 'figure', 'figcaption',
    ],
    ALLOWED_ATTR: ['href', 'src', 'alt', 'title', 'class', 'id', 'target', 'rel', 'width', 'height'],
    ALLOW_DATA_ATTR: false,
  });
}

export function formatNewsPostDate(post: NewsMorePost): string {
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
