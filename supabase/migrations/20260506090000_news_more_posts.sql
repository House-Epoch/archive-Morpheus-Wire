-- News & More publishing surface.
--
-- Admin Console operators can publish rich update posts with embedded
-- HTML/CSS blocks. Public/studio readers only see published posts.

create table if not exists public.news_more_posts (
  id uuid primary key default gen_random_uuid(),
  title text not null,
  eyebrow text not null default 'Update',
  summary text not null default '',
  body_html text not null default '',
  code_block text not null default '',
  code_language text not null default 'html',
  status text not null default 'published'
    check (status in ('draft', 'published')),
  featured boolean not null default false,
  sort_order integer not null default 100,
  published_at timestamptz,
  created_by_user_id uuid,
  created_by_email citext,
  created_at timestamptz not null default timezone('utc', now()),
  updated_at timestamptz not null default timezone('utc', now())
);

create index if not exists news_more_posts_status_sort_idx
  on public.news_more_posts (status, featured desc, sort_order asc, published_at desc, created_at desc);

drop trigger if exists news_more_posts_touch_updated_at on public.news_more_posts;
create trigger news_more_posts_touch_updated_at
before update on public.news_more_posts
for each row execute procedure public.touch_updated_at();

alter table public.news_more_posts enable row level security;

drop policy if exists "approved users can read published news more posts" on public.news_more_posts;
create policy "approved users can read published news more posts"
on public.news_more_posts
for select
to authenticated
using (
  status = 'published'
  and public.current_app_role() in ('super_admin', 'admin', 'promoter', 'premium', 'basic', 'member', 'beta_user', 'trial')
);

drop policy if exists "admins can read all news more posts" on public.news_more_posts;
create policy "admins can read all news more posts"
on public.news_more_posts
for select
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "admins can insert news more posts" on public.news_more_posts;
create policy "admins can insert news more posts"
on public.news_more_posts
for insert
to authenticated
with check (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "admins can update news more posts" on public.news_more_posts;
create policy "admins can update news more posts"
on public.news_more_posts
for update
to authenticated
using (public.current_app_role() in ('super_admin', 'admin'))
with check (public.current_app_role() in ('super_admin', 'admin'));

drop policy if exists "service role manages news more posts" on public.news_more_posts;
create policy "service role manages news more posts"
on public.news_more_posts
for all
to service_role
using (true)
with check (true);
