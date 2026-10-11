from pathlib import Path

import pytest

from pipeline.directing.event_location import (
    MissingLocationReference, describe_references, event_location_id, event_location_ids,
    reference_plan, reference_timeline,
)
from pipeline.directing.story_context import StoryContext


def _context(root: Path, *, with_images: bool = True) -> StoryContext:
    if with_images:
        (root / "locations" / "variants").mkdir(parents=True)
        (root / "cast" / "composites").mkdir(parents=True)
        for rel in ("locations/loc_market_grid.png", "locations/variants/loc_market_north_eye.png",
                    "locations/loc_alley_grid.png", "locations/variants/loc_alley_north_eye.png",
                    "cast/composites/cast_runner_ref.png"):
            (root / rel).write_bytes(b"png")
    return StoryContext(
        project_id="p", name="n", scope="trailer", media_style="live_clear", aspect_ratio="16:9",
        cast={"cast_runner": {"name": "The Runner", "reference_image": "cast/composites/cast_runner_ref.png"}},
        locations={"loc_market": {"name": "the market", "reference_image": "locations/variants/loc_market_north_eye.png"},
                   "loc_alley": {"name": "the alley", "reference_image": "locations/variants/loc_alley_north_eye.png"}},
        events=[
            {"cid": "chr_0001", "line": "cast_runner grabs the core at subloc_market_stall", "location_id": None,
             "participants": ["cast_runner", "subloc_market_stall"], "cast_ids": ["cast_runner"]},
            {"cid": "chr_0002", "line": "cast_runner hides", "location_id": None, "participants": ["cast_runner"],
             "cast_ids": ["cast_runner"]},
            {"cid": "chr_0003", "line": "cast_runner bursts out of loc_market into loc_alley", "location_id": "loc_market",
             "participants": ["cast_runner", "loc_market", "loc_alley"], "cast_ids": ["cast_runner"]},
        ],
    )


def test_every_moment_resolves_to_a_story_location(tmp_path: Path) -> None:
    ctx = _context(tmp_path, with_images=False)
    assert event_location_id(ctx, ctx.events[0]) == "loc_market"  # a sublocation's parent
    assert event_location_id(ctx, ctx.events[1]) == "loc_market"  # the nearest earlier moment
    assert event_location_ids(ctx, ctx.events[2]) == ["loc_market", "loc_alley"]


def test_a_still_opens_in_one_place_and_a_clip_carries_every_place(tmp_path: Path) -> None:
    ctx = _context(tmp_path)
    still = reference_plan(tmp_path, ctx, ctx.events[2], opening_only=True)
    assert [r.path.name for r in still] == ["loc_market_north_eye.png", "cast_runner_ref.png"]

    frame = tmp_path / "frame_0003.png"
    frame.write_bytes(b"png")
    clip = reference_plan(tmp_path, ctx, ctx.events[2], frame=frame, full_locations=True)
    assert [r.path.name for r in clip] == ["frame_0003.png", "loc_market_grid.png", "loc_market_north_eye.png",
                                           "loc_alley_grid.png", "loc_alley_north_eye.png", "cast_runner_ref.png"]
    text = describe_references(clip)
    assert "image 2 = loc_market_grid.png: the market (location)" in text
    timeline = reference_timeline(clip, 4)
    assert "0.0s–2.0s: the market (loc_market_grid.png, loc_market_north_eye.png)" in timeline
    assert "2.0s–4.0s: the alley" in timeline
    assert "throughout: The Runner (cast_runner_ref.png)" in timeline


def test_no_render_goes_out_without_a_location_image(tmp_path: Path) -> None:
    ctx = _context(tmp_path, with_images=False)
    with pytest.raises(MissingLocationReference, match="the market has no reference image"):
        reference_plan(tmp_path, ctx, ctx.events[0])
