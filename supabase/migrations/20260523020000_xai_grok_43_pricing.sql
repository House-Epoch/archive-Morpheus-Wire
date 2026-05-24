-- Refresh xAI text rate card for Grok 4.3.
-- Source: docs.x.ai Grok 4.3 model page and May 15, 2026 model-retirement
-- guide. `grok-latest` resolves to `grok-4.3`; older text slugs may still
-- redirect there, but new runtime usage records are normalized to grok-latest.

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
values
    (
        'xai',
        'grok-4.3',
        1.25,
        2.50,
        2.50,
        0.20,
        0,
        'token',
        'Grok 4.3 flagship text model',
        '2026-05-15'
    ),
    (
        'xai',
        'grok-latest',
        1.25,
        2.50,
        2.50,
        0.20,
        0,
        'token',
        'Alias of grok-4.3 used by Morpheus text agents',
        '2026-05-15'
    )
on conflict do nothing;
