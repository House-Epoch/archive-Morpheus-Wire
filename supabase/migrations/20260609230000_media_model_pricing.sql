-- Media model rate-card gap fill.
--
-- Live morpheuswire_token_usage audit (2026-06-09) found media generations
-- recording estimated_cost_usd = 0 because these models exist in neither the
-- DB rate card nor core.usage_tracking.FALLBACK_PRICING (kept in sync with
-- this file):
--   replicate/xai/grok-imagine-r2v   111 rows @ $0 in the last 30 days (video clips)
--   replicate/openai/gpt-image-2      37 rows @ $0 in the last 30 days (location grids)
-- The transition/extension models are seeded pre-emptively so their first
-- recorded calls are priced.
--
-- Per-second models store the 480p base rate; pipeline/handlers/base.py
-- _replicate_cost_shape scales the per-call multiplier by duration seconds
-- and applies 1.4x for 720p (Grok Imagine bills $0.05/sec @480p, $0.07/sec
-- @720p — the video clip handler runs 720p).

insert into public.morpheuswire_model_pricing (
    provider,
    model,
    input_per_1m_usd,
    output_per_1m_usd,
    reasoning_per_1m_usd,
    cached_input_per_1m_usd,
    per_call_usd,
    unit,
    notes,
    effective_at
)
values
    (
        'replicate',
        'xai/grok-imagine-r2v',
        0, 0, 0, 0,
        0.05,
        'second',
        'Grok Imagine R2V image-to-video. $0.05/sec at 480p base; handlers scale 1.4x for 720p ($0.07/sec). Video clip handler runs 720p.',
        '2026-06-09'
    ),
    (
        'replicate',
        'openai/gpt-image-2',
        0, 0, 0, 0,
        0.25,
        'image',
        'GPT Image 2 billed through Replicate (no OpenAI key injected). Estimate for quality=high landscape grid used by the location_grid handler.',
        '2026-06-09'
    ),
    (
        'replicate',
        'xai/grok-imagine-video-extension',
        0, 0, 0, 0,
        0.05,
        'second',
        'Grok Imagine video extension. Family-rate estimate: $0.05/sec at 480p base, duration multiplier applied by handlers.',
        '2026-06-09'
    ),
    (
        'replicate',
        'bytedance/seedance-2.0-fast',
        0, 0, 0, 0,
        0.022,
        'second',
        'Seedance 2.0 Fast video transitions. $0.022/sec official API rate (fal.ai) used as the Replicate billing estimate.',
        '2026-06-09'
    )
on conflict do nothing;
