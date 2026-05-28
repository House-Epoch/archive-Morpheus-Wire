-- News Posts v2 — cover image.
--
-- Adds an optional cover_image_url column used by the editor preview and
-- the public News & More page hero/card thumbnails.

alter table public.news_posts
  add column if not exists cover_image_url text;
