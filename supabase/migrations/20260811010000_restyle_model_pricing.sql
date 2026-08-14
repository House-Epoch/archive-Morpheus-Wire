-- Media-style restyle rate card (2026-08-11).
--
-- prunaai/p-image-edit is the model behind a media-style change on a project
-- that has already rendered: every still is converted to the new style rather
-- than regenerated. Rate from the model card, "$0.01 per output image" —
-- twice p-image, which generates.
--
-- Note for anyone reconciling revenue against this row: the restyle is billed
-- to the user at 0.05 credits per image ($0.005 at the PAYG rate), i.e. UNDER
-- this cost, by product decision. See core.financials.RESTYLE_CREDITS_PER_IMAGE
-- for the arithmetic. This row is what we pay and must stay honest regardless.
--
-- Client-side FALLBACK_PRICING in core/usage_tracking.py must stay in sync.

insert into public.morpheuswire_model_pricing (
    provider, model,
    input_per_1m_usd, output_per_1m_usd, reasoning_per_1m_usd, cached_input_per_1m_usd,
    per_call_usd, unit, notes, effective_at
)
values
    ('replicate', 'prunaai/p-image-edit', 0, 0, 0, 0, 0.01, 'image',
     'PrunaAI P-Image Edit — media-style restyle of an existing image', '2026-08-11')
on conflict do nothing;
