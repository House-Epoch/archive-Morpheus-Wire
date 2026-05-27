-- News Posts v2 — structured block editor.
--
-- Replaces body_html/code_block with a JSON blocks array for the
-- Admin Console block editor (paragraph, heading, bullet, embed).
-- Keeps news_more_posts for backward compatibility.

create table if not exists public.news_posts (
  id uuid primary key default gen_random_uuid(),
  title text not null,
  slug text not null default '',
  eyebrow text not null default 'Update',
  summary text not null default '',
  blocks jsonb not null default '[]'::jsonb,
  status text not null default 'draft'
    check (status in ('draft', 'published', 'scheduled', 'archived')),
  featured boolean not null default false,
  sort_order integer not null default 100,
  published_at timestamptz,
  created_by_user_id uuid,
  created_by_email citext,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index if not exists news_posts_status_sort_idx
  on public.news_posts (status, featured desc, sort_order asc, published_at desc, created_at desc);

create unique index if not exists news_posts_slug_idx
  on public.news_posts (slug) where slug <> '';

drop trigger if exists news_posts_touch_updated_at on public.news_posts;
create trigger news_posts_touch_updated_at
before update on public.news_posts
for each row execute procedure public.touch_updated_at();

alter table public.news_posts enable row level security;

drop policy if exists "approved users can read published news posts" on public.news_posts;
create policy "approved users can read published news posts"
on public.news_posts
for select
to authenticated
using (
  status = 'published'
  and public.current_app_role() in ('super_admin', 'admin', 'promoter', 'premium', 'basic', 'member', 'beta_user', 'trial')
);

drop policy if exists "admins can read all news posts" on public.news_posts;
create policy "admins can read all news posts"
on public.news_posts
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "admins can insert news posts" on public.news_posts;
create policy "admins can insert news posts"
on public.news_posts
for insert
to authenticated
with check (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "admins can update news posts" on public.news_posts;
create policy "admins can update news posts"
on public.news_posts
for update
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'))
with check (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "service role manages news posts" on public.news_posts;
create policy "service role manages news posts"
on public.news_posts
for all
to service_role
using (true)
with check (true);
