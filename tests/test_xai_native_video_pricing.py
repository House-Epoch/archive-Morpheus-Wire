"""Every Grok video SKU tiers by resolution, on either API.

CORRECTION 2026-08-05. This file previously asserted the opposite — that
docs.x.ai publishes one flat per-second price per native model and that only
the Replicate proxy tiers. That was wrong, and it was wrong in the direction
that under-bills: docs.x.ai/developers/pricing and the per-model pages both
carry a tier table, and the widely-quoted "$0.080 / sec" is the 480p rate.

    grok-imagine-video-1.5   480p $0.08   720p $0.14   1080p $0.25
    grok-imagine-video       480p $0.05   720p $0.07
    xai/grok-imagine-r2v     480p $0.05   720p $0.07     (Replicate)

So every rate-card row is a 480p BASE and the handler scales it. Recording a
720p native clip unscaled under-bills it by 75%.

Two consequences, both the reverse of what this file used to claim:

* asking for 480p is a real saving — 43% against 720p, not a no-op;
* moving off Replicate raises cost at matched resolution ($0.08 vs $0.05 at
  480p), which is a pricing difference rather than a tiering one.

Media input is billed separately and is not in any rate-card row: 1.5 charges
$0.01 per input image, so a 7-slot reference pack adds ~$0.07 to a clip whose
480p seconds cost $0.40.
"""
from __future__ import annotations

import pytest

from core.financials import MODEL_COSTS
from core.usage_tracking import lookup_pricing_row
from pipeline.handlers.base import _replicate_cost_shape, _video_resolution_is_tiered


NATIVE_MODEL = "grok-imagine-video-1.5"
REPLICATE_MODEL = "xai/grok-imagine-r2v"


# --------------------------------------------------------------------------
# The published price
# --------------------------------------------------------------------------


def test_the_native_video_row_carries_the_published_480p_base_price() -> None:
    row = lookup_pricing_row("xai", NATIVE_MODEL)
    assert row is not None
    assert row.unit == "second"
    # The 480p rate. Not a flat all-resolution price — see the tier test below.
    assert row.per_call_usd == pytest.approx(0.08)


def test_the_financial_model_prices_the_native_sku_too() -> None:
    entry = MODEL_COSTS[NATIVE_MODEL]
    assert entry["unit"] == "second"
    assert entry["usd"] == pytest.approx(0.08)


def test_the_native_sku_is_dearer_than_the_replicate_route_at_matched_resolution() -> None:
    # Both rows are 480p bases, so this compares like with like: $0.08 vs
    # $0.05. Moving to the native API raises per-second cost.
    assert MODEL_COSTS[NATIVE_MODEL]["usd"] > MODEL_COSTS[REPLICATE_MODEL]["usd"]


# --------------------------------------------------------------------------
# Resolution tiers — the model's, on both APIs
# --------------------------------------------------------------------------


def test_both_skus_are_resolution_tiered() -> None:
    assert _video_resolution_is_tiered(NATIVE_MODEL) is True
    assert _video_resolution_is_tiered(REPLICATE_MODEL) is True


@pytest.mark.parametrize(
    ("resolution", "expected_per_second"),
    [("480p", 0.08), ("720p", 0.14), ("1080p", 0.25)],
)
def test_native_video_scales_to_each_published_tier(
    resolution: str, expected_per_second: float
) -> None:
    """The multiplier x the 480p base must land on the published price."""
    base = lookup_pricing_row("xai", NATIVE_MODEL).per_call_usd
    multiplier, kind = _replicate_cost_shape(
        NATIVE_MODEL, {"duration": 1, "resolution": resolution}
    )
    assert kind == "video"
    assert multiplier * base == pytest.approx(expected_per_second, abs=1e-9)


def test_480p_is_a_real_saving_not_a_no_op() -> None:
    """The reverse of what this file used to assert.

    A 5s clip at 480p bills $0.40; the same clip at 720p bills $0.70.
    """
    base = lookup_pricing_row("xai", NATIVE_MODEL).per_call_usd
    at_480, _ = _replicate_cost_shape(NATIVE_MODEL, {"duration": 5, "resolution": "480p"})
    at_720, _ = _replicate_cost_shape(NATIVE_MODEL, {"duration": 5, "resolution": "720p"})
    assert at_480 * base == pytest.approx(0.40)
    assert at_720 * base == pytest.approx(0.70)
    assert at_480 < at_720


def test_an_unpriced_resolution_records_at_base_rather_than_a_guess() -> None:
    multiplier, _ = _replicate_cost_shape(
        NATIVE_MODEL, {"duration": 4, "resolution": "4k"}
    )
    assert multiplier == pytest.approx(4.0)


def test_a_video_input_image_is_billed_on_top_of_the_seconds() -> None:
    """docs.x.ai: grok-imagine-video-1.5 media input is "$0.01 / img".

    A reference-to-video call ships up to 7, so this is ~$0.07 against $0.40
    of 480p seconds — too large to leave out of a per-job cost row.
    """
    from pipeline.handlers.base import video_input_image_usd

    assert video_input_image_usd(NATIVE_MODEL) == pytest.approx(0.01)
    # The Replicate proxy bills its own way; no native per-image row applies.
    assert video_input_image_usd(REPLICATE_MODEL) == pytest.approx(0.0)


def test_replicate_video_still_scales_720p() -> None:
    base, _ = _replicate_cost_shape(REPLICATE_MODEL, {"duration": 6, "resolution": "480p"})
    tiered, _ = _replicate_cost_shape(REPLICATE_MODEL, {"duration": 6, "resolution": "720p"})
    assert base == pytest.approx(6.0)
    assert tiered == pytest.approx(6.0 * 1.4)


def test_duration_still_drives_the_native_multiplier() -> None:
    for seconds in (1, 5, 10, 15):
        multiplier, _ = _replicate_cost_shape(
            NATIVE_MODEL, {"duration": seconds, "resolution": "480p"}
        )
        assert multiplier == pytest.approx(float(seconds))


def test_seconds_and_tier_compound() -> None:
    multiplier, _ = _replicate_cost_shape(
        NATIVE_MODEL, {"duration": 8, "resolution": "1080p"}
    )
    assert multiplier == pytest.approx(8 * 3.125)


def test_a_missing_duration_falls_back_to_five_seconds_and_still_tiers() -> None:
    # The 5s fallback is for the QUANTITY only; the resolution tier is a
    # separate factor and still applies. 5 x 1.75 at 720p.
    multiplier, _ = _replicate_cost_shape(NATIVE_MODEL, {"resolution": "720p"})
    assert multiplier == pytest.approx(8.75)
    at_base, _ = _replicate_cost_shape(NATIVE_MODEL, {"resolution": "480p"})
    assert at_base == pytest.approx(5.0)

# ---------------------------------------------------------------------------
# Billable quantity: what the provider delivered, not what we asked for
# ---------------------------------------------------------------------------


def test_the_delivered_duration_wins_over_the_requested_one() -> None:
    # xAI's own docs show a 10s request answered with "duration": 8. A
    # per-second SKU bills the footage returned; pricing the request records
    # the job dearer than it was charged.
    multiplier, _ = _replicate_cost_shape(
        NATIVE_MODEL, {"duration": 10, "resolution": "480p"}, {"video": {"duration": 8}}
    )
    assert multiplier == pytest.approx(8.0)


def test_a_replicate_prediction_output_duration_is_honoured_too() -> None:
    multiplier, _ = _replicate_cost_shape(
        REPLICATE_MODEL,
        {"duration": 10, "resolution": "480p"},
        {"status": "succeeded", "output": {"duration": 6}},
    )
    assert multiplier == pytest.approx(6.0)


def test_wall_clock_generation_time_is_never_billed_as_footage() -> None:
    # Replicate's metrics.predict_time is how long the render took. Billing a
    # 90-second render as 90 seconds of video would be catastrophic, so only
    # unambiguous video-duration fields are read.
    multiplier, _ = _replicate_cost_shape(
        REPLICATE_MODEL,
        {"duration": 5, "resolution": "480p"},
        {"status": "succeeded", "metrics": {"predict_time": 90.0}},
    )
    assert multiplier == pytest.approx(5.0)


def test_a_response_without_a_duration_falls_back_to_the_request() -> None:
    multiplier, _ = _replicate_cost_shape(
        NATIVE_MODEL, {"duration": 7, "resolution": "480p"}, {"status": "done"}
    )
    assert multiplier == pytest.approx(7.0)


def test_a_nonsense_delivered_duration_is_ignored() -> None:
    for bad in ({"video": {"duration": 0}}, {"video": {"duration": -3}}, {"video": {"duration": "n/a"}}):
        multiplier, _ = _replicate_cost_shape(
            NATIVE_MODEL, {"duration": 4, "resolution": "480p"}, bad
        )
        assert multiplier == pytest.approx(4.0)


def test_the_delivered_duration_still_takes_the_replicate_720p_tier() -> None:
    # Quantity comes from the response; the SKU's resolution tier still applies.
    multiplier, _ = _replicate_cost_shape(
        REPLICATE_MODEL, {"duration": 10, "resolution": "720p"}, {"video": {"duration": 8}}
    )
    assert multiplier == pytest.approx(8.0 * 1.4)
