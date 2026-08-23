"""Worst-case spend ceilings must be derived from the rate card.

They used to be flat constants -- references 1.00, frames 0.75, clips 4.00,
pages 0.75 -- authored alongside the spend controls and never revisited. They
were never derived: when 0.75 was written the frame route was already
nano-banana-2 ($0.039) falling back to nano-banana-pro ($0.15), so the ceiling
was 19x the model normally used.

Live effect once every lane moved to nano-banana-2-lite: a 64-frame comic
quoted 64 x $0.75 = $48 = 1372 credits for work that costs $2.176 at the
current rate card. The inflated ceiling also sets the preflight hold, so
where settlement had no recorded cost to settle against, the inflated hold is
what stuck.

Retry headroom is asymmetric on purpose. Image lanes carry one retry: a unit
is cents and a re-render is ordinary, so pre-funding one keeps a normal run
from tripping drift re-authorization mid-stage. Video does not: a clip is ~13x
an image, and charging every project for a retry most never make is what
quoted a 40-beat trailer at 1167 credits against a 641 balance and blocked its
own video gate.

Per-second lanes also price the duration the runtime will actually request
rather than the top of the 1-10s render clamp.
"""
from __future__ import annotations

import math

import pytest

from core.financials import BASE_MARKUP, USD_PER_CREDIT_PAYG
from core.usage_tracking import FALLBACK_PRICING
from pipeline.ensemble.spend import (
    _IMAGE_RETRY_HEADROOM,
    _STAGE_ROUTE_KEYS,
    _WORST_CASE_CLIP_SECONDS,
    SpendAuthorizationError,
    _clip_second_price,
    _clip_seconds,
    _item_price,
    _model_provider,
    _price,
    _route_models,
)
from pipeline.handlers.models import MODEL_ROUTES

# The constants this replaced.
_RETIRED_DEFAULTS = {"references": 1.0, "frames": 0.75, "clips": 4.0, "pages": 0.75}


def _credits(usd: float) -> int:
    return math.ceil(usd * (1 + BASE_MARKUP) / USD_PER_CREDIT_PAYG)


def _row(stage: str):
    """The rate-card row a stage's primary model is actually billed from.

    Keyed by (provider, model), not model alone: the same Grok Imagine video
    capability exists as a $0.05/sec ``replicate`` row and a $0.08/sec native
    ``xai`` row, so a test that assumed "replicate" would assert against a
    price the call does not pay -- or, once the clip route moved to the native
    model, against no row at all.
    """
    route = MODEL_ROUTES[_STAGE_ROUTE_KEYS[stage]]
    return FALLBACK_PRICING[(_model_provider(route.primary), route.primary)]


@pytest.mark.parametrize("stage", sorted(_STAGE_ROUTE_KEYS))
def test_ceiling_is_derived_from_the_stage_model(stage):
    row = _row(stage)
    if row.unit == "second":
        pytest.skip("per-second lanes scale by clip duration, covered separately")
    assert _price(stage) == pytest.approx(row.per_call_usd * _IMAGE_RETRY_HEADROOM)


# Parametrized over the retired constants rather than every routed stage:
# `restyle` postdates them and never had one to beat.
@pytest.mark.parametrize("stage", sorted(_RETIRED_DEFAULTS))
def test_ceiling_is_no_longer_the_retired_constant(stage):
    assert _price(stage) < _RETIRED_DEFAULTS[stage]


def test_conditioning_image_stages_price_off_nano_banana_2_lite():
    """$0.034 primary x one retry = $0.068/unit.

    References and frames are inputs to something else -- a frame exists to be
    fed to r2v, which is also why it is capped at 1K -- so they run the lite
    tier and are priced for it.
    """
    for stage in ("references", "frames"):
        assert _price(stage) == pytest.approx(0.068)


def test_a_comic_page_prices_off_the_model_that_draws_it():
    """$0.25 primary x one retry = $0.50/unit.

    A page is the deliverable, not a conditioning image: it renders through the
    `comic_page` route on GPT Image 2 at 2:3, top quality tier. Pricing it off
    the frame route quoted the lite rate for a call that never runs lite, and
    made plan-vs-actual reconciliation name the wrong model.

    Derived from the route's own rate-card row rather than restated, so a model
    migration cannot leave a stale ceiling behind — which is the whole point of
    this file.
    """
    page_row = FALLBACK_PRICING[("replicate", MODEL_ROUTES["comic_page"].primary)]
    assert _price("pages") == pytest.approx(page_row.per_call_usd * _IMAGE_RETRY_HEADROOM)
    assert _price("pages") > _price("frames")


def test_the_sixty_four_frame_comic_holds_one_retry_per_frame():
    """The comic frame pass reserves one full retry, deliberately.

    Twice the $2.176 the run actually costs: one re-render per frame is
    ordinary, and funding it up front keeps a normal run from tripping drift
    re-authorization partway through the stage.
    """
    frames = 64
    quote_usd = frames * _price("frames")
    assert quote_usd == pytest.approx(4.352)

    measured_actual = 2.176
    assert quote_usd == pytest.approx(measured_actual * 2)

    # Still a fraction of the retired flat constant that started this.
    assert _credits(frames * 0.75) == 1372
    assert _credits(quote_usd) < 200


def test_clip_seconds_track_the_beat_not_the_clamp():
    """A 5s beat prices 5s, not the top of the 1-10s render clamp."""

    class _Beat:
        def __init__(self, target):
            self.duration_target = target

    assert _clip_seconds(_Beat(5.0)) == 5.0
    assert _clip_seconds(_Beat(3.25)) == 3.25
    # Unknown duration still falls back to one provider window. A known
    # 14s or 45s clip is priced at those seconds: Grok's 10s ceiling is a
    # transport window, not a billing cap.
    assert _clip_seconds(_Beat(45.0)) == 45.0
    assert _clip_seconds(_Beat(14.0)) == 14.0
    assert _clip_seconds(_Beat(0.1)) == 1.0
    # No usable target falls back to the full clamp rather than free.
    assert _clip_seconds(_Beat(0)) == _WORST_CASE_CLIP_SECONDS
    assert _clip_seconds(_Beat("nonsense")) == _WORST_CASE_CLIP_SECONDS


def test_clips_do_not_precharge_a_retry():
    """Unlike image lanes, the clip ceiling is one pass at the requested length."""
    per_second = _clip_second_price()
    row = _row("clips")
    assert per_second == pytest.approx(row.per_call_usd)
    assert per_second == pytest.approx(_price("clips") / _WORST_CASE_CLIP_SECONDS)


def test_the_clip_lane_prices_off_the_api_it_actually_calls():
    """Native xAI video, not Replicate's proxy of the same model.

    Both rows exist and they are different prices for the same capability
    ($0.05/sec via Replicate, $0.080/sec direct), so the provider half of the
    key is load-bearing. Reading the clip route under a hardcoded "replicate"
    finds NO row once the route is a bare xAI model id -- and no row makes
    `_price("clips")` raise SpendAuthorizationError, which 409s every video
    gate in the product rather than merely mispricing one.
    """
    assert _model_provider(MODEL_ROUTES["video_clip"].primary) == "xai"
    assert _clip_second_price() == pytest.approx(0.08)
    # The Replicate row it used to price from is still there, still cheaper,
    # and still what the fallback would cost -- which is why the provider,
    # not the model name, has to select between them.
    assert FALLBACK_PRICING[("replicate", "xai/grok-imagine-r2v")].per_call_usd == 0.05
    assert _model_provider("xai/grok-imagine-r2v") == "replicate"


def test_the_forty_beat_trailer_no_longer_blocks_its_own_video_gate():
    """Live 2026-07-25: 40 clips, all 5s, quoted 1167 CR against a 641 balance.

    That quote assumed every clip ran the full 10s clamp AND retried once.
    Both were wrong: the clips are 5s, and a clip retry is funded by drift
    re-authorization when it happens rather than held against every project.
    """
    per_second = _clip_second_price()
    assert per_second is not None, "the clip lane is billed per second"

    clips, seconds, balance = 40, 5.0, 641

    # The incident itself, reconstructed at the rate it happened at: the clip
    # lane was Replicate's $0.05/sec then. Pinned to that row rather than to
    # whatever the lane costs today, because the arithmetic being reproduced
    # is a past event -- deriving it from the live rate would silently restate
    # history every time the route moves.
    historical_per_second = FALLBACK_PRICING[("replicate", "xai/grok-imagine-r2v")].per_call_usd
    blocked_quote = _credits(clips * _WORST_CASE_CLIP_SECONDS * historical_per_second * 2)
    assert blocked_quote == 1143
    assert blocked_quote > balance, "this is the quote that blocked the gate"

    # And the fix holds at the rate the lane bills today. Native xAI video is
    # dearer per second than the Replicate proxy was ($0.080 vs $0.050), so
    # this is the assertion that would catch a model migration re-blocking the
    # gate -- the clips still have to fit the balance that could not approve
    # the old quote.
    quoted = _credits(clips * seconds * per_second)
    assert quoted < balance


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


# ── Per-item reservation ceiling ───────────────────────────────────
#
# A quote and a reservation are different numbers with opposite failure modes.
# Over-quoting scares a user off a $2.50 job; under-reserving kills a running
# job after the provider has already been paid, because
# settle_media_item_charge refuses cost_exceeds_reservation outright.


@pytest.mark.parametrize("stage", sorted(_STAGE_ROUTE_KEYS))
def test_the_reservation_covers_every_model_the_route_can_reach(stage):
    """No model in the chain may cost more than one item is allowed to settle.

    This is the invariant. Whichever model the route ends up on, the artifact
    it produced has to be payable.
    """
    ceiling = _item_price(stage)
    for model in _route_models(stage):
        row = FALLBACK_PRICING[(_model_provider(model), model)]
        cost = row.per_call_usd * (
            _WORST_CASE_CLIP_SECONDS if row.unit == "second" else 1
        )
        assert cost <= ceiling, f"{stage} cannot settle a {model} render"


def test_a_safety_filter_fallback_no_longer_kills_the_reference_stage():
    """Live Strangers in the Night, 2026-08-23.

    Four cast references rendered on nano-banana-2-lite at $0.034 and settled
    against the $0.068 primary ceiling. The fifth was Sinatra: the lite tier
    refused a real public figure, `cast_image` fell back to nano-banana-pro
    exactly as designed, the render cost $0.150 -- and settlement refused it,
    erroring the whole stage with the image already generated and paid for.
    """
    lite = FALLBACK_PRICING[("replicate", "google/nano-banana-2-lite")].per_call_usd
    pro = FALLBACK_PRICING[("replicate", "google/nano-banana-pro")].per_call_usd
    assert (lite, pro) == (0.034, 0.15)

    # The quote the user consents to is unchanged: still the lite tier plus a
    # retry, because that is what a normal run costs.
    assert _price("references") == pytest.approx(0.068)
    assert _credits(pro) > _credits(_price("references")), "the incident"

    # The reservation now covers the fallback the route is allowed to take.
    assert _credits(pro) <= _credits(_item_price("references"))


def test_over_reserving_costs_the_user_nothing():
    """Settlement refunds the reservation down to the actual cost.

    Which is why the reservation can afford to assume the dearest model while
    the quote assumes the likely one.
    """
    reserved = _credits(_item_price("references"))
    actual = _credits(FALLBACK_PRICING[("replicate", "google/nano-banana-2-lite")].per_call_usd)
    assert actual == 1
    assert reserved > actual, "the difference is refunded at settle, not kept"


def test_the_quote_is_not_raised_to_meet_the_reservation():
    """The fix must not re-inflate the number the user reads.

    Pricing the quote off the fallback is the 22x over-quote this whole file
    exists to prevent.
    """
    for stage in ("references", "frames"):
        assert _price(stage) == pytest.approx(0.068)
        assert _item_price(stage) > _price(stage)


def test_an_operator_ceiling_still_wins(monkeypatch):
    """An explicit override is a deliberate statement, including for holds."""
    monkeypatch.setenv("MORPHEUSWIRE_FRAMES_WORST_CASE_USD", "0.5")
    assert _item_price("frames") == 0.5
