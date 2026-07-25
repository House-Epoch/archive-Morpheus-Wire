-- Pricing gap fill (kept in sync with core/usage_tracking.py FALLBACK_PRICING).
--
-- google/nano-banana-2-lite is the primary image lane (cast / frame / grid /
-- project cover) and is by far the highest-volume model on the platform, but
-- it had no row in the DB rate card. core/usage_tracking.FALLBACK_PRICING and
-- core/financials.py both price it at $0.039/image, so client-estimated rows
-- were correct while the admin console rate card (GET
-- /api/team/{team_id}/pricing reads this table) showed the platform's busiest
-- model as unpriced, and any DB-side pricing resolution fell through to 0.

insert into public.morpheuswire_model_pricing (
    provider, model,
    input_per_1m_usd, output_per_1m_usd, reasoning_per_1m_usd, cached_input_per_1m_usd,
    per_call_usd, unit, notes, effective_at
)
values
    ('replicate', 'google/nano-banana-2-lite',
        0, 0, 0, 0, 0.039, 'image',
        'Nano Banana 2 Lite Replicate flat rate. Primary image lane (cast/frame/grid/cover, 1K).',
        '2026-07-25');
-- No unique key on (provider, model): the rate card is versioned and
-- resolve_morpheuswire_model_pricing picks the newest effective_at row.
