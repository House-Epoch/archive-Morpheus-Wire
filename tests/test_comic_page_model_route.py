"""A comic page renders on the full model, and is priced as the one it calls.

The frame lane runs on nano-banana-2-**lite** for a good reason: a frame is a
conditioning image on its way to r2v, which is also why it is capped at 1K.
A comic page is the opposite — it is the deliverable, the only output a reader
looks at directly, and nothing downstream consumes it.

`RESOLUTION_SPECS` already knew that (`comic_page` is its own shape). The MODEL
chain did not: `FrameHandler.generate` branched the spec on `reference_mode`
but passed `self.handler_name` to `_run_model_chain`, so every page was drawn
at print proportions and top resolution on the economy tier.

The spend plan repeated the split from the other side: `_STAGE_ROUTE_KEYS`
pointed `pages` at the `frame` route, so the ceiling was derived from the lite
price and the plan's `model` field was hardcoded to lite as well — naming a
model the call never used, which is exactly what plan-vs-actual reconciliation
reads.

Both now resolve through one route name.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.usage_tracking import FALLBACK_PRICING, normalize_pricing_model
from pipeline.ensemble.spend import _price, _stage_route_primary, build_spend_plan
from pipeline.handlers.models import MODEL_ROUTES, RESOLUTION_SPECS


def test_the_page_route_is_its_own_model_and_the_frame_route_is_not() -> None:
    assert MODEL_ROUTES["comic_page"].primary == "openai/gpt-image-2"
    assert MODEL_ROUTES["frame"].primary == "google/nano-banana-2-lite"
    # The nano-banana tiers stay behind it, so an outage still produces an
    # issue rather than none.
    assert MODEL_ROUTES["comic_page"].fallback == [
        "google/nano-banana-2",
        "google/nano-banana-pro",
    ]


def test_the_page_spec_is_the_portrait_that_model_offers() -> None:
    spec = RESOLUTION_SPECS["comic_page"]
    # GPT Image 2's aspect_ratio accepts 1:1, 3:2 and 2:3 and nothing else, so
    # the 3:4 US comic trim this lane used to ask for is not reachable on the
    # model that now draws it. 2:3 is the nearest portrait.
    assert spec.aspect_ratio == "2:3"
    assert spec.aspect_ratio in {"1:1", "3:2", "2:3"}
    # `quality` is GPT Image 2's tier knob and this lane takes the top one;
    # `resolution` stays for the nano-banana fallbacks, which have one.
    assert spec.quality == "high"
    assert spec.resolution == "4K"
    # The frame lane is deliberately different; this is not a global bump.
    assert RESOLUTION_SPECS["frame"].resolution == "1K"


def test_gpt_image_2_keeps_the_quality_tier_and_loses_the_resolution() -> None:
    from pipeline.handlers.base import adapt_input_for_model

    adapted = adapt_input_for_model(
        "openai/gpt-image-2",
        {"prompt": "a page", "aspect_ratio": "2:3", "quality": "high", "resolution": "4K"},
    )

    assert adapted["quality"] == "high"
    assert adapted["aspect_ratio"] == "2:3"
    assert "resolution" not in adapted


def test_the_fallback_models_never_see_the_quality_tier() -> None:
    """A stray input key is a rejected prediction, not an ignored one.

    `quality` belongs to GPT Image 2, and these models are this route's
    fallback — so it reaches them on every page the primary could not draw.
    """
    from pipeline.handlers.base import adapt_input_for_model

    for model in ("google/nano-banana-2", "google/nano-banana-2-lite", "google/nano-banana-pro"):
        adapted = adapt_input_for_model(
            model,
            {"prompt": "a page", "aspect_ratio": "2:3", "quality": "high", "resolution": "4K"},
        )
        assert "quality" not in adapted, model
        assert adapted["resolution"] == "4K", model


def test_the_local_sentinel_path_knows_the_page_shape() -> None:
    """Without an entry the local path silently returns a landscape size."""
    from pipeline.handlers.frame import LOCAL_FRAME_RENDER_SIZES

    spec = RESOLUTION_SPECS["comic_page"]
    width, height = LOCAL_FRAME_RENDER_SIZES[(spec.aspect_ratio, spec.resolution)]

    assert height > width
    # Exactly 2:3, not merely portrait.
    assert width * 3 == height * 2


def test_every_page_size_entry_matches_the_ratio_it_is_keyed_by() -> None:
    from pipeline.handlers.frame import LOCAL_FRAME_RENDER_SIZES

    for (ratio, _resolution), (width, height) in LOCAL_FRAME_RENDER_SIZES.items():
        left, right = (int(part) for part in ratio.split(":"))
        assert width * right == height * left, ratio


def test_one_page_bills_one_image() -> None:
    """Recorded cost is rate_card x multiplier, so the multiplier is the charge.

    `_track_replicate_cost` never reads the prediction's own metrics — whatever
    this returns is what the customer pays.
    """
    from pipeline.handlers.base import _replicate_cost_shape

    multiplier, kind = _replicate_cost_shape(
        "openai/gpt-image-2", {"prompt": "a page", "aspect_ratio": "2:3", "quality": "high"}
    )

    assert (multiplier, kind) == (1.0, "image")


def test_asking_for_more_images_bills_for_more_images() -> None:
    # Without a gpt-image branch this fell through to a flat 1.0 and every
    # image after the first was free in the ledger.
    from pipeline.handlers.base import _replicate_cost_shape

    for count in (1, 2, 4):
        multiplier, _ = _replicate_cost_shape(
            "openai/gpt-image-2", {"prompt": "a page", "number_of_images": count}
        )
        assert multiplier == float(count), count


def test_a_junk_image_count_never_bills_less_than_one() -> None:
    from pipeline.handlers.base import _replicate_cost_shape

    for value in (None, 0, -3, "", "many"):
        multiplier, _ = _replicate_cost_shape(
            "openai/gpt-image-2", {"prompt": "a page", "number_of_images": value}
        )
        assert multiplier == 1.0, value


def test_the_page_charge_is_the_route_price_for_one_image() -> None:
    """The number a comic page actually costs, end to end."""
    from core.usage_tracking import estimate_per_call_cost
    from pipeline.handlers.base import _replicate_cost_shape

    spec = RESOLUTION_SPECS["comic_page"]
    primary = MODEL_ROUTES["comic_page"].primary
    multiplier, _ = _replicate_cost_shape(
        primary,
        {"prompt": "a page", "aspect_ratio": spec.aspect_ratio, "quality": spec.quality},
    )
    charged = estimate_per_call_cost(provider="replicate", model=primary, multiplier=multiplier)

    row = FALLBACK_PRICING[("replicate", primary)]
    assert charged == pytest.approx(row.per_call_usd)
    # And the authorized ceiling covers it with the one retry image lanes carry.
    assert _price("pages") == pytest.approx(charged * 2)


def test_every_routed_model_has_a_rate_card_row() -> None:
    # A route with no price raises SpendAuthorizationError at plan time, which
    # 409s the gate — the failure mode this whole comic thread has been about.
    for route_key in ("frame", "comic_page", "cast_image"):
        primary = MODEL_ROUTES[route_key].primary
        row = FALLBACK_PRICING.get(("replicate", normalize_pricing_model("replicate", primary)))
        assert row is not None and row.per_call_usd > 0, route_key


@pytest.mark.parametrize(
    ("stage", "expected"),
    [
        ("pages", "openai/gpt-image-2"),
        ("frames", "google/nano-banana-2-lite"),
        ("references", "google/nano-banana-2-lite"),
    ],
)
def test_each_image_stage_resolves_its_own_route_model(stage: str, expected: str) -> None:
    assert _stage_route_primary(stage) == expected


def test_a_page_is_priced_dearer_than_a_frame() -> None:
    # Not a magic number: the page ceiling must track the page route's own
    # rate-card row, so a model migration cannot leave a stale ceiling.
    page_row = FALLBACK_PRICING[("replicate", "openai/gpt-image-2")]
    assert _price("pages") == pytest.approx(page_row.per_call_usd * 2)
    assert _price("pages") > _price("frames")


def test_the_plan_names_the_model_the_page_call_actually_runs(tmp_path: Path) -> None:
    # plan-vs-actual reconciliation reads this field. Hardcoding lite here made
    # every comic page reconcile against a model it never called.
    from pipeline.graph.v5.models import NarrativeGraphV5

    fixture = (
        Path(__file__).resolve().parent / "fixtures" / "graph_v5" / "smoke_project_graph.v5.json"
    )
    payload = json.loads(fixture.read_text(encoding="utf-8"))
    payload["project"]["scope"] = "comic"
    payload["pages"] = [
        {
            "page_id": "page_001",
            "scene_id": payload["scenes"][0]["scene_id"],
            "number": 1,
            "beat_ids": [payload["beats"][0]["beat_id"]],
            "frame_ids": [frame["frame_id"] for frame in payload["frames"]],
            "dialogue_map": [],
            "render_status": "pending",
            "media_artifact_id": "",
            "onomatopoeia_cues": [],
        }
    ]
    (tmp_path / "source_files").mkdir(parents=True, exist_ok=True)
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps(
            {
                "storyEngine": "ensemble",
                "projectScope": "comic",
                "projectScopes": ["comic"],
            }
        ),
        encoding="utf-8",
    )
    graph = NarrativeGraphV5.model_validate(payload)

    plan = build_spend_plan(graph, "pages", project_dir=tmp_path, scopes=("comic",))
    assert plan.model == "openai/gpt-image-2"
    assert plan.provider == "replicate"
    assert plan.unit_max_usd == _price("pages")
