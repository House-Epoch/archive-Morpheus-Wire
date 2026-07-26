-- Credit-ratio alignment — reinstate the financial model's credit<->USD ratio
-- (core/financials.py: 1 credit = $0.06 PAYG, markup baked into the credit
-- count, tier discount in the $/credit price) as the single source of truth.
--
-- The original 20260703000000 seed predated the financial-model rebuild and
-- priced packs/bundles at ~$1/credit, while the runtime charged 1 credit per
-- marked-up USD. This migration re-seeds tiers and packs so DB values, the
-- runtime engine, and the admin Financials view all agree.
--
-- Derived values (see core/financials.py):
--   tier_credit_price = 0.06 * (1 + tier_markup) / 1.75
--     payg $0.06 | starter $0.051429 | creator/trial $0.048290 | pro $0.045714
--   included_credits  = monthly_price / tier_credit_price
--   pack credits      = price / 0.06 (PAYG rate; packs are PAYG top-ups)
--   trial bundle      = ~1 week of the Creator bundle (932 * 7/30 = 217)

update public.morpheuswire_subscription_tiers as t
set included_credits = v.included_credits,
    api_markup_rate  = v.api_markup_rate,
    updated_at       = now()
from (values
    ('payg',    0.0,    0.7500),
    ('trial',   217.0,  0.4085),
    ('starter', 486.0,  0.5000),
    ('creator', 932.0,  0.4085),
    ('pro',     1531.0, 0.3333)
) as v(id, included_credits, api_markup_rate)
where t.id = v.id;

update public.morpheuswire_credit_packs as p
set credits = v.credits
from (values
    ('spark',     83.0),
    ('flame',     166.0),
    ('blaze',     416.0),
    ('inferno',   833.0),
    ('supernova', 1666.0)
) as v(id, credits)
where p.id = v.id;
