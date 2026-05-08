-- Add the current xAI native image quality SKU to the usage rate card.
-- The standalone xAI image handler defaults to grok-imagine-image-pro for
-- operator compatibility, but this row keeps cost tracking ready when the
-- deployment flips MORPHEUSWIRE_XAI_IMAGE_MODEL to the newer quality model.

insert into public.screenwire_model_pricing (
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
select
    'xai',
    'grok-imagine-image-quality',
    0,
    0,
    0,
    0,
    0.04,
    'image',
    'Quality image generation; replacement-ready SKU for xAI native image handler',
    '2026-05-08'::timestamptz
where not exists (
    select 1
    from public.screenwire_model_pricing
    where provider = 'xai'
      and model = 'grok-imagine-image-quality'
      and effective_at = '2026-05-08'::timestamptz
);
