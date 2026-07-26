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

Two further corrections, both from live gates that blocked themselves:

* Retries are NOT precharged. The ceiling prices one pass of the primary
  model. The ceiling is soft and post-approval drift re-authorizes against
  real spend, so a retry is funded when it happens instead of held against
  every project that never needs one.
* Per-second lanes price the duration the runtime will actually request, not
  the top of the 1-10s render clamp.
"""
from __future__ import annotations

import math

import pytest

from core.financials import BASE_MARKUP, USD_PER_CREDIT_PAYG
from core.usage_tracking import FALLBACK_PRICING
from pipeline.ensemble.spend import (
    _STAGE_ROUTE_KEYS,
    _WORST_CASE_CLIP_SECONDS,
    SpendAuthorizationError,
    _clip_second_price,
    _clip_seconds,
    _price,
)
from pipeline.handlers.models import MODEL_ROUTES

# The constants this replaced.
_RETIRED_DEFAULTS = {"references": 1.0, "frames": 0.75, "clips": 4.0, "pages": 0.75}


def _credits(usd: float) -> int:
    return math.ceil(usd * (1 + BASE_MARKUP) / USD_PER_CREDIT_PAYG)


@pytest.mark.parametrize("stage", sorted(_STAGE_ROUTE_KEYS))
def test_ceiling_is_derived_from_the_stage_model(stage):
    route = MODEL_ROUTES[_STAGE_ROUTE_KEYS[stage]]
    row = FALLBACK_PRICING[("replicate", route.primary)]
    if row.unit == "second":
        pytest.skip("per-second lanes scale by clip duration, covered separately")
    assert _price(stage) == pytest.approx(row.per_call_usd)


@pytest.mark.parametrize("stage", sorted(_STAGE_ROUTE_KEYS))
def test_ceiling_is_no_longer_the_retired_constant(stage):
    assert _price(stage) < _RETIRED_DEFAULTS[stage]


def test_image_stages_price_off_nano_banana_2_lite():
    """One pass of the $0.039 primary, no retry multiplier."""
    for stage in ("references", "frames", "pages"):
        assert _price(stage) == pytest.approx(0.039)


def test_retries_are_not_precharged():
    """The ceiling is one pass of the primary model, full stop.

    It briefly carried a 2x retry multiplier. That doubled every quote and
    charged every project for a retry most never make; drift re-authorization
    already funds the ones that do.
    """
    for stage in ("references", "frames", "pages"):
        row = FALLBACK_PRICING[("replicate", MODEL_ROUTES[_STAGE_ROUTE_KEYS[stage]].primary)]
        assert _price(stage) == pytest.approx(row.per_call_usd)


def test_the_sixty_four_frame_comic_no_longer_quotes_1400_credits():
    """The exact run that surfaced this."""
    frames = 64
    credits = _credits(frames * _price("frames"))

    assert _credits(frames * 0.75) == 1400
    assert credits < 100


def test_clip_seconds_track_the_beat_not_the_clamp():
    """A 5s beat prices 5s, not the top of the 1-10s render clamp."""

    class _Beat:
        def __init__(self, target):
            self.duration_target = target

    assert _clip_seconds(_Beat(5.0)) == 5.0
    assert _clip_seconds(_Beat(3.25)) == 3.25
    # Clamped at both ends, mirroring pipeline.ensemble.media_plan.
    assert _clip_seconds(_Beat(45.0)) == _WORST_CASE_CLIP_SECONDS
    assert _clip_seconds(_Beat(0.1)) == 1.0
    # No usable target falls back to the full clamp rather than free.
    assert _clip_seconds(_Beat(0)) == _WORST_CASE_CLIP_SECONDS
    assert _clip_seconds(_Beat("nonsense")) == _WORST_CASE_CLIP_SECONDS


def test_the_forty_beat_trailer_no_longer_blocks_its_own_video_gate():
    """Live 2026-07-25: 40 clips, all 5s, quoted 1167 CR against a 641 balance.

    That quote assumed every clip ran the full 10s clamp AND retried once.
    Both assumptions were wrong; the clips are 5s and retries are not
    precharged.
    """
    per_second = _clip_second_price()
    assert per_second is not None, "the clip lane is billed per second"

    clips, seconds = 40, 5.0
    quoted = _credits(clips * seconds * per_second)

    blocked_quote = _credits(clips * _WORST_CASE_CLIP_SECONDS * per_second * 2)
    assert blocked_quote == 1167
    assert quoted == 292
    # The balance that could not approve the old quote covers the real one.
    assert quoted < 641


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
