"""A comic page renders on the full model, and is priced as the one it calls.

The frame lane runs on nano-banana-2-**lite** for a good reason: a frame is a
conditioning image on its way to r2v, which is also why it is capped at 1K.
A comic page is the opposite — it is the deliverable, the only output a reader
looks at directly, and nothing downstream consumes it.

`RESOLUTION_SPECS` already knew that (`comic_page` is 9:16 / 4K). The MODEL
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


def test_the_page_route_is_the_full_model_and_the_frame_route_is_not() -> None:
    assert MODEL_ROUTES["comic_page"].primary == "google/nano-banana-2"
    assert MODEL_ROUTES["frame"].primary == "google/nano-banana-2-lite"
    # Both keep the same rescue tier, so a capacity failure behaves as before.
    assert MODEL_ROUTES["comic_page"].fallback == ["google/nano-banana-pro"]


def test_the_page_spec_is_print_shaped_and_top_tier() -> None:
    spec = RESOLUTION_SPECS["comic_page"]
    assert (spec.aspect_ratio, spec.resolution) == ("9:16", "4K")
    # The frame lane is deliberately different; this is not a global bump.
    assert RESOLUTION_SPECS["frame"].resolution == "1K"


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
        ("pages", "google/nano-banana-2"),
        ("frames", "google/nano-banana-2-lite"),
        ("references", "google/nano-banana-2-lite"),
    ],
)
def test_each_image_stage_resolves_its_own_route_model(stage: str, expected: str) -> None:
    assert _stage_route_primary(stage) == expected


def test_a_page_is_priced_dearer_than_a_frame() -> None:
    # Not a magic number: the page ceiling must track the page route's own
    # rate-card row, so a model migration cannot leave a stale ceiling.
    page_row = FALLBACK_PRICING[("replicate", "google/nano-banana-2")]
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
        json.dumps({"projectScope": "comic", "projectScopes": ["comic"]}), encoding="utf-8"
    )
    graph = NarrativeGraphV5.model_validate(payload)

    plan = build_spend_plan(graph, "pages", project_dir=tmp_path, scopes=("comic",))
    assert plan.model == "google/nano-banana-2"
    assert plan.provider == "replicate"
    assert plan.unit_max_usd == _price("pages")
