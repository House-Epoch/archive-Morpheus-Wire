-- Accurate model rate card (2026-07-11).
--
-- Aligns morpheuswire_model_pricing with published provider rates and fixes
-- the token-cost trigger so cached/reasoning tokens are not double-counted.
--
-- Sources:
--   docs.x.ai/developers/pricing + model pages
--   api-docs.deepseek.com/quick_start/pricing
--   Replicate model cards / prior verified seeds
--
-- Client-side FALLBACK_PRICING in core/usage_tracking.py must stay in sync.

-- ---------------------------------------------------------------------------
-- 1. Correct compute trigger math
-- ---------------------------------------------------------------------------
-- Cached tokens are a subset of input when both are present.
-- Reasoning tokens are typically a subset of output/completion tokens.

create or replace function public.compute_screenwire_token_cost()
returns trigger
language plpgsql
as $$
declare
    rate record;
    uncached_tokens    numeric;
    cached_billable    numeric;
    non_reason_tokens  numeric;
    input_cost         numeric(12,6);
    output_cost        numeric(12,6);
    reasoning_cost     numeric(12,6);
    cached_cost        numeric(12,6);
    per_call_cost      numeric(12,6);
    in_rate            numeric := 0;
    out_rate           numeric := 0;
    reason_rate        numeric := 0;
    cached_rate        numeric := 0;
    call_rate          numeric := 0;
begin
    select *
      into rate
      from public.morpheuswire_model_pricing
     where provider = new.provider
       and model = new.model
       and effective_at <= coalesce(new.created_at, timezone('utc', now()))
     order by effective_at desc
     limit 1;

    if found then
        in_rate     := coalesce(rate.input_per_1m_usd, 0);
        out_rate    := coalesce(rate.output_per_1m_usd, 0);
        reason_rate := coalesce(rate.reasoning_per_1m_usd, 0);
        cached_rate := coalesce(rate.cached_input_per_1m_usd, 0);
        call_rate   := coalesce(rate.per_call_usd, 0);
    end if;

    if coalesce(new.input_tokens, 0) > 0 then
        cached_billable := least(coalesce(new.cached_input_tokens, 0), new.input_tokens);
        uncached_tokens := new.input_tokens - cached_billable;
    else
        cached_billable := coalesce(new.cached_input_tokens, 0);
        uncached_tokens := 0;
    end if;

    input_cost  := uncached_tokens * in_rate / 1000000.0;
    cached_cost := cached_billable * cached_rate / 1000000.0;

    if coalesce(new.reasoning_tokens, 0) > 0
       and coalesce(new.reasoning_tokens, 0) <= coalesce(new.output_tokens, 0) then
        non_reason_tokens := new.output_tokens - new.reasoning_tokens;
        output_cost    := non_reason_tokens * out_rate / 1000000.0;
        reasoning_cost := new.reasoning_tokens * reason_rate / 1000000.0;
    else
        output_cost    := coalesce(new.output_tokens, 0) * out_rate / 1000000.0;
        reasoning_cost := coalesce(new.reasoning_tokens, 0) * reason_rate / 1000000.0;
    end if;

    per_call_cost := call_rate;

    if coalesce(new.input_cost_usd, 0) = 0 then
        new.input_cost_usd := input_cost;
    end if;
    if coalesce(new.output_cost_usd, 0) = 0 then
        new.output_cost_usd := output_cost;
    end if;
    if coalesce(new.reasoning_cost_usd, 0) = 0 then
        new.reasoning_cost_usd := reasoning_cost;
    end if;
    if coalesce(new.cached_input_cost_usd, 0) = 0 then
        new.cached_input_cost_usd := cached_cost;
    end if;
    if coalesce(new.per_call_cost_usd, 0) = 0 then
        new.per_call_cost_usd := per_call_cost;
    end if;

    if coalesce(new.estimated_cost_usd, 0) = 0 then
        new.estimated_cost_usd :=
            coalesce(new.input_cost_usd, 0)
            + coalesce(new.output_cost_usd, 0)
            + coalesce(new.reasoning_cost_usd, 0)
            + coalesce(new.cached_input_cost_usd, 0)
            + coalesce(new.per_call_cost_usd, 0);
    end if;

    return new;
end;
$$;

-- Canonical resolve helper (morpheuswire name) if missing.
create or replace function public.resolve_morpheuswire_model_pricing(
    target_provider text,
    target_model    text,
    at_time         timestamptz default timezone('utc', now())
)
returns public.morpheuswire_model_pricing
language sql
stable
as $$
    select *
    from public.morpheuswire_model_pricing
    where provider = target_provider
      and model    = target_model
      and effective_at <= at_time
    order by effective_at desc
    limit 1;
$$;

-- ---------------------------------------------------------------------------
-- 2. Insert current rates (new effective_at — does not rewrite history)
-- ---------------------------------------------------------------------------

insert into public.morpheuswire_model_pricing (
    provider, model,
    input_per_1m_usd, output_per_1m_usd, reasoning_per_1m_usd, cached_input_per_1m_usd,
    per_call_usd, unit, notes, effective_at
)
values
    -- xAI text
    ('xai', 'grok-latest',                  1.25, 2.50, 2.50, 0.20, 0, 'token',
     'Alias of grok-4.3; docs.x.ai 2026-07-11', '2026-07-11'),
    ('xai', 'grok-4.3',                     1.25, 2.50, 2.50, 0.20, 0, 'token',
     'Grok 4.3 flagship; $1.25/$2.50, cache $0.20', '2026-07-11'),
    ('xai', 'grok-4.5',                     2.00, 6.00, 6.00, 0.50, 0, 'token',
     'Grok 4.5; $2/$6, cache $0.50', '2026-07-11'),
    ('xai', 'grok-4.20-0309-reasoning',     1.25, 2.50, 2.50, 0.20, 0, 'token',
     'Grok 4.20 reasoning — current list price matches 4.3 card', '2026-07-11'),
    ('xai', 'grok-4.20-0309-non-reasoning', 1.25, 2.50, 2.50, 0.20, 0, 'token',
     'Grok 4.20 non-reasoning — current list price', '2026-07-11'),
    ('xai', 'grok-4.20-multi-agent-0309',   1.25, 2.50, 2.50, 0.20, 0, 'token',
     'Grok 4.20 multi-agent — current list price', '2026-07-11'),
    ('xai', 'grok-4.20-reasoning',          1.25, 2.50, 2.50, 0.20, 0, 'token',
     'Alias of grok-4.20-0309-reasoning', '2026-07-11'),
    ('xai', 'grok-build-0.1',               1.00, 2.00, 2.00, 0.25, 0, 'token',
     'Grok Build Code API list price', '2026-07-11'),

    -- DeepSeek
    ('deepseek', 'deepseek-v4-flash',        0.14, 0.28, 0.28, 0.0028, 0, 'token',
     'Official DeepSeek V4 Flash (cache hit $0.0028)', '2026-07-11'),
    ('deepseek', 'deepseek-v4-pro',          0.435, 0.87, 0.87, 0.003625, 0, 'token',
     'Official DeepSeek V4 Pro (cache hit $0.003625)', '2026-07-11'),
    ('deepseek', 'deepseek-chat',             0.14, 0.28, 0.28, 0.0028, 0, 'token',
     'Legacy alias → V4 Flash non-thinking', '2026-07-11'),
    ('deepseek', 'deepseek-reasoner',        0.14, 0.28, 0.28, 0.0028, 0, 'token',
     'Legacy alias → V4 Flash thinking', '2026-07-11'),

    -- xAI Imagine images (pro is alias of quality @ $0.05)
    ('xai', 'grok-imagine-image',            0, 0, 0, 0, 0.02, 'image',
     'Standard image $0.02/img', '2026-07-11'),
    ('xai', 'grok-imagine-image-quality',    0, 0, 0, 0, 0.05, 'image',
     'Quality image $0.05/img (docs.x.ai)', '2026-07-11'),
    ('xai', 'grok-imagine-image-pro',        0, 0, 0, 0, 0.05, 'image',
     'Alias of image-quality @ $0.05/img', '2026-07-11'),
    ('xai', 'grok-imagine-video',            0, 0, 0, 0, 0.05, 'second',
     'Native video 480p base $0.05/s; 720p $0.07/s (1.4x)', '2026-07-11'),
    ('xai', 'grok-imagine-video-1.5',        0, 0, 0, 0, 0.08, 'second',
     'Imagine video 1.5 480p base $0.08/s', '2026-07-11'),

    -- Replicate (keep verified flat rates; video 480p base + handler multipliers)
    ('replicate', 'prunaai/p-image',         0, 0, 0, 0, 0.005, 'image',
     'PrunaAI P-Image', '2026-07-11'),
    ('replicate', 'prunaai/p-image-upscale', 0, 0, 0, 0, 0.005, 'image',
     'Upscale 1-4MP; 5-8MP 2x via handler', '2026-07-11'),
    ('replicate', 'google/nano-banana-2',    0, 0, 0, 0, 0.039, 'image',
     'Nano Banana 2 Replicate flat rate', '2026-07-11'),
    ('replicate', 'google/nano-banana-2-lite', 0, 0, 0, 0, 0.039, 'image',
     'Nano Banana 2 Lite Northstar image-generation route; inherited flat-rate estimate pending vendor rate confirmation', '2026-07-20'),
    ('replicate', 'google/nano-banana-pro',  0, 0, 0, 0, 0.15, 'image',
     '1K/2K base; 4K 2x via handler', '2026-07-11'),
    ('replicate', 'bytedance/seedream-4.5',  0, 0, 0, 0, 0.04, 'image',
     'Seedream 4.5', '2026-07-11'),
    ('replicate', 'xai/grok-imagine-video',  0, 0, 0, 0, 0.05, 'second',
     'Replicate Grok Imagine video $0.05/s', '2026-07-11'),
    ('replicate', 'xai/grok-imagine-r2v',    0, 0, 0, 0, 0.05, 'second',
     'R2V 480p base; 720p 1.4x via handler', '2026-07-11'),
    ('replicate', 'xai/grok-imagine-video-extension', 0, 0, 0, 0, 0.05, 'second',
     'Video extension family rate', '2026-07-11'),
    ('replicate', 'bytedance/seedance-2.0-fast', 0, 0, 0, 0, 0.022, 'second',
     'Seedance 2.0 Fast $0.022/s', '2026-07-11'),
    ('replicate', 'openai/gpt-image-2',      0, 0, 0, 0, 0.25, 'image',
     'GPT Image 2 high-quality landscape estimate', '2026-07-11')
on conflict do nothing;
