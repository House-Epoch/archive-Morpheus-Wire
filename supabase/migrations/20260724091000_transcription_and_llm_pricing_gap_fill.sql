-- Pricing gap fill (kept in sync with core/usage_tracking.py FALLBACK_PRICING).
--
-- 1. Transcription models: Phase-6 dialogue clips transcribe via Whisper on
--    every generated clip, but neither model had a pricing row — recorded
--    calls would land at estimated_cost_usd = 0 (usage_pricing_miss).
-- 2. xAI token models present in FALLBACK_PRICING but missing from the DB
--    rate card, so DB-trigger-priced rows and client-estimated rows agree.

insert into public.morpheuswire_model_pricing (
    provider, model,
    input_per_1m_usd, output_per_1m_usd, reasoning_per_1m_usd, cached_input_per_1m_usd,
    per_call_usd, unit, notes, effective_at
)
values
    ('replicate', 'vaibhavs10/incredibly-fast-whisper',
        0, 0, 0, 0, 0.0062, 'call',
        'Whisper large-v3 on Replicate. Billed per run (hardware seconds); flat per-call estimate for short dialogue clips.',
        '2026-07-24'),
    ('openai', 'whisper-1',
        0, 0, 0, 0, 0.002, 'call',
        'OpenAI Whisper, $0.006/min. Flat estimate for the <= ~20s dialogue clips the pipeline transcribes.',
        '2026-07-24'),
    ('xai', 'grok-4-1-fast-reasoning',
        0.20, 0.50, 0.50, 0.05, 0, 'token', 'Grok 4.1 fast (reasoning).', '2026-07-24'),
    ('xai', 'grok-4-1-fast-non-reasoning',
        0.20, 0.50, 0.50, 0.05, 0, 'token', 'Grok 4.1 fast (non-reasoning).', '2026-07-24'),
    ('xai', 'grok-4-fast-reasoning',
        0.20, 0.50, 0.50, 0.05, 0, 'token', 'Grok 4 fast (reasoning).', '2026-07-24'),
    ('xai', 'grok-4',
        3.00, 15.00, 15.00, 0.75, 0, 'token', 'Grok 4 (full).', '2026-07-24'),
    ('xai', 'grok-code-fast-1',
        0.20, 1.50, 1.50, 0.05, 0, 'token', 'Grok code fast.', '2026-07-24');
-- No unique key on (provider, model): the rate card is versioned and
-- resolve_morpheuswire_model_pricing picks the newest effective_at row.
