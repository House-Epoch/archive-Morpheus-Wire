-- Track whether an xAI token-usage row came from the cheap conversational
-- Morpheus tier or the heavier execute tier.

alter table public.screenwire_token_usage
    add column if not exists tier text
    check (tier in ('conversate', 'execute'));

create index if not exists idx_screenwire_token_usage_tier_created
    on public.screenwire_token_usage (tier, created_at desc)
    where tier is not null;
