"""xAI's native video price is flat per second; Replicate's is tiered.

docs.x.ai publishes ONE per-second price per video model — verified 2026-08-04:

    grok-imagine-video-1.5 | $0.080 / sec

with no resolution tier (480p / 720p / 1080p bill the same) and no mode tier
(text-, image- and reference-to-video alike). The Replicate-proxied rows are
different: they seed a 480p base of $0.05/sec and bill 720p at 1.4x.

`_replicate_cost_shape` applied that 1.4x to anything whose model id merely
contained "video", which would over-bill the native SKU by 40% the moment the
handler asked for 720p — its rate-card row already carries the full price.

Two consequences worth stating, because they are easy to assume the other way:

* moving off Replicate RAISES the per-second cost ($0.07/s effective at 720p →
  $0.080/s), it does not lower it;
* asking for 480p on the native API saves nothing.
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


def test_the_native_video_row_carries_the_published_per_second_price() -> None:
    row = lookup_pricing_row("xai", NATIVE_MODEL)
    assert row is not None
    assert row.unit == "second"
    assert row.per_call_usd == pytest.approx(0.08)


def test_the_financial_model_prices_the_native_sku_too() -> None:
    entry = MODEL_COSTS[NATIVE_MODEL]
    assert entry["unit"] == "second"
    assert entry["usd"] == pytest.approx(0.08)


def test_the_native_sku_is_dearer_than_the_replicate_route_it_replaces() -> None:
    # Effective Replicate cost at the 720p the handler currently requests.
    replicate_effective = MODEL_COSTS[REPLICATE_MODEL]["usd"] * 1.4
    assert MODEL_COSTS[NATIVE_MODEL]["usd"] > replicate_effective


# --------------------------------------------------------------------------
# Flat vs tiered
# --------------------------------------------------------------------------


def test_the_native_sku_is_not_resolution_tiered() -> None:
    assert _video_resolution_is_tiered(NATIVE_MODEL) is False


def test_the_replicate_sku_stays_resolution_tiered() -> None:
    assert _video_resolution_is_tiered(REPLICATE_MODEL) is True


@pytest.mark.parametrize("resolution", ["480p", "720p", "1080p"])
def test_native_video_bills_the_same_at_every_resolution(resolution: str) -> None:
    multiplier, kind = _replicate_cost_shape(
        NATIVE_MODEL, {"duration": 6, "resolution": resolution}
    )
    assert kind == "video"
    # Seconds only — never a resolution scale.
    assert multiplier == pytest.approx(6.0)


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


def test_a_missing_duration_falls_back_without_a_resolution_scale() -> None:
    multiplier, _ = _replicate_cost_shape(NATIVE_MODEL, {"resolution": "720p"})
    assert multiplier == pytest.approx(5.0)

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
