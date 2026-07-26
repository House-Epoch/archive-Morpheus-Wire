"""Worst-case spend ceilings must be derived from the rate card.

They used to be flat constants -- references 1.00, frames 0.75, clips 4.00,
pages 0.75 -- authored alongside the spend controls and never revisited. They
were never derived: when 0.75 was written the frame route was already
nano-banana-2 ($0.039) falling back to nano-banana-pro ($0.15), so the ceiling
was 19x the model normally used.

Live effect once every lane moved to nano-banana-2-lite: a 64-frame comic
quoted 64 x $0.75 = $48 = 1400 credits for work that actually cost $2.496 and
settled at 64 credits. The inflated ceiling also sets the preflight hold, so
where settlement had no recorded cost to settle against, the inflated hold is
what stuck.
"""
from __future__ import annotations

import math

import pytest

from core.financials import BASE_MARKUP, USD_PER_CREDIT_PAYG
from core.usage_tracking import FALLBACK_PRICING
from pipeline.ensemble.spend import (
    _STAGE_ROUTE_KEYS,
    _WORST_CASE_RETRY_HEADROOM,
    SpendAuthorizationError,
    _price,
)
from pipeline.handlers.models import MODEL_ROUTES

# The constants this replaced.
_RETIRED_DEFAULTS = {"references": 1.0, "frames": 0.75, "clips": 4.0, "pages": 0.75}


@pytest.mark.parametrize("stage", sorted(_STAGE_ROUTE_KEYS))
def test_ceiling_is_derived_from_the_stage_model(stage):
    route = MODEL_ROUTES[_STAGE_ROUTE_KEYS[stage]]
    row = FALLBACK_PRICING[("replicate", route.primary)]
    expected = row.per_call_usd * _WORST_CASE_RETRY_HEADROOM
    if row.unit == "second":
        pytest.skip("per-second lanes scale by clip duration, covered separately")
    assert _price(stage) == pytest.approx(expected)


@pytest.mark.parametrize("stage", sorted(_STAGE_ROUTE_KEYS))
def test_ceiling_is_no_longer_the_retired_constant(stage):
    assert _price(stage) < _RETIRED_DEFAULTS[stage]


def test_image_stages_price_off_nano_banana_2_lite():
    """$0.039 primary x 2 retry headroom = $0.078/unit."""
    for stage in ("references", "frames", "pages"):
        assert _price(stage) == pytest.approx(0.078)


def test_the_sixty_four_frame_comic_no_longer_quotes_1400_credits():
    """The exact run that surfaced this."""
    frames = 64
    quote_usd = frames * _price("frames")
    credits = math.ceil(quote_usd * (1 + BASE_MARKUP) / USD_PER_CREDIT_PAYG)

    old_credits = math.ceil(frames * 0.75 * (1 + BASE_MARKUP) / USD_PER_CREDIT_PAYG)
    assert old_credits == 1400

    assert credits < 200
    # And the ceiling still sits above the measured actual (64 credits for
    # $2.496) -- it authorizes spend, it is not a quote.
    assert credits > 64


def test_ceiling_stays_above_a_normal_run():
    """Headroom must cover one retry per unit, or ordinary runs trip drift."""
    unit = _price("frames")
    normal_unit_cost = FALLBACK_PRICING[("replicate", "google/nano-banana-2-lite")].per_call_usd
    assert unit >= normal_unit_cost * 2


def test_env_override_still_wins(monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_FRAMES_WORST_CASE_USD", "0.5")
    assert _price("frames") == 0.5


def test_non_numeric_override_is_rejected(monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_FRAMES_WORST_CASE_USD", "free")
    with pytest.raises(SpendAuthorizationError, match="numeric"):
        _price("frames")


def test_zero_override_is_rejected(monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_FRAMES_WORST_CASE_USD", "0")
    with pytest.raises(SpendAuthorizationError, match="greater than zero"):
        _price("frames")
