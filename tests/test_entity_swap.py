"""Swapping an entity edits every frame that shows it; it never redraws (WP-11 O6/O8).

Two paths, both by image position. With a snapshot of the previous plate the
frame is edited from three images and the operator's swap prompt. Without one
(a fresh upload replacing someone the pipeline never drew that way) the frame
is edited from two images with the ``replace_entity`` preset and a description
of the figure taken from the frame's own blocking. Either way the picture that
was replaced is kept, and the edited frame is stamped with the new bytes' hash
so the clip on it goes stale.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from PIL import Image

from pipeline.handlers.models import ImageEditOutput
from pipeline.media.cast_swap import PRE_SWAP_REL_DIR, SWAP_PROMPT, snapshot_cast_references
from pipeline.media.entity_swap import (
    EntitySwapError,
    plan_entity_swap,
    prior_description,
    read_swap_spec,
    run_entity_swap,
    run_entity_swap_lane,
    write_swap_spec,
)
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.production_state import get_artifact
from tests.support.storyatom_project import make_project


def _png(path: Path, colour: tuple[int, int, int] = (40, 60, 90)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 24), colour).save(path)
    return path


class _Handler:
    """A provider double: writes a new picture where the real edit lane would."""

    def __init__(self, *, fail_for: set[str] | None = None) -> None:
        self.calls: list[dict] = []
        self.fail_for = fail_for or set()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def generate(self, inp):
        self.calls.append({"frame_id": inp.frame_id, "prompt": inp.prompt, "images": [Path(p) for p in inp.images]})
        if inp.frame_id in self.fail_for:
            return ImageEditOutput(success=False, frame_id=inp.frame_id, error="provider refused")
        out = _png(inp.output_dir / "frames" / "edits" / f"{inp.frame_id}.png", (200, 30, 30))
        return ImageEditOutput(success=True, frame_id=inp.frame_id, image_path=out)


def _project(tmp_path: Path) -> Path:
    return make_project(tmp_path, frames=2, rendered={"frame_0001", "frame_0002", "cast_ada"})


def test_a_recast_with_a_kept_previous_plate_is_a_three_image_swap(tmp_path: Path) -> None:
    project = _project(tmp_path)
    sa = open_story_atom_graph(project)
    kept = snapshot_cast_references(project, "cast_ada")
    assert kept, "the fixture renders a cast plate to snapshot"

    plan = plan_entity_swap(sa, "cast_ada")

    assert plan.frame_ids == ["frame_0001", "frame_0002"]
    assert {edit.mode for edit in plan.edits} == {"swap"}
    first = plan.edits[0]
    assert first.prompt == SWAP_PROMPT.format(previous_name=plan.entity_name, current_name=plan.entity_name)
    assert [p.name for p in first.images][1:] == [Path(first.previous_rel).name, Path(first.current_rel).name]
    assert first.previous_rel.startswith("cast/previous/")


def test_a_fresh_reference_with_no_previous_plate_is_a_targeted_replace(tmp_path: Path) -> None:
    project = _project(tmp_path)
    sa = open_story_atom_graph(project)
    new_plate = _png(project / "uploads" / "ada_new.png", (10, 200, 10))

    plan = plan_entity_swap(sa, "cast_ada", new_reference_rel="uploads/ada_new.png", frame_ids=["frame_0002"])

    assert plan.frame_ids == ["frame_0002"]
    edit = plan.edits[0]
    assert edit.mode == "replace"
    assert edit.images[1] == new_plate and len(edit.images) == 2
    assert plan.entity_name in edit.prompt
    assert "image1" in edit.prompt


def test_the_prior_description_names_where_the_figure_stands(tmp_path: Path) -> None:
    project = _project(tmp_path)
    sa = open_story_atom_graph(project)
    picture = next(p for p in sa.pictures() if p.cid == "frame_0001")
    picture.fields["position"] = {
        "mark": [
            {"subject": "cast_ada", "placement": "at the bench, frame left", "facing": "side", "looking": "at the door"},
            {"subject": "cast_bob", "placement": "by the door"},
        ]
    }

    text = prior_description(sa, picture, "cast_ada", "Ada")

    assert text == "Ada, at the bench, frame left, facing side, looking at the door"
    assert "cast_bob" not in text and "by the door" not in text


def test_a_missing_new_reference_or_unknown_entity_is_refused(tmp_path: Path) -> None:
    import pytest

    project = _project(tmp_path)
    sa = open_story_atom_graph(project)
    with pytest.raises(EntitySwapError):
        plan_entity_swap(sa, "cast_ada", new_reference_rel="uploads/nope.png")
    with pytest.raises(EntitySwapError):
        plan_entity_swap(sa, "cast_nobody")


def test_running_a_swap_keeps_the_old_picture_and_restamps_the_frame(tmp_path: Path) -> None:
    project = _project(tmp_path)
    sa = open_story_atom_graph(project)
    snapshot_cast_references(project, "cast_ada")
    before_hash = get_artifact(sa.production, "frame_0001").get("artifact_content_hash")
    plan = plan_entity_swap(sa, "cast_ada", frame_ids=["frame_0001"])
    handler = _Handler()

    report = asyncio.run(run_entity_swap(sa, plan, handler=handler))

    assert report.swapped == [sa.image_artifact("frame_0001")]
    assert not report.failed
    assert (project / PRE_SWAP_REL_DIR / Path(sa.image_artifact("frame_0001")).name).is_file()
    assert handler.calls[0]["images"] == list(plan.edits[0].images)
    row = get_artifact(open_story_atom_graph(project).production, "frame_0001")
    assert row.get("artifact_content_hash") and row.get("artifact_content_hash") != before_hash
    assert row.get("swap_mode") == "swap" and row.get("swap_entity") == "cast_ada"
    assert row.get("prompt") == plan.edits[0].prompt


def test_one_failed_shot_is_named_and_does_not_stop_the_others(tmp_path: Path) -> None:
    project = _project(tmp_path)
    sa = open_story_atom_graph(project)
    snapshot_cast_references(project, "cast_ada")
    plan = plan_entity_swap(sa, "cast_ada")

    report = asyncio.run(run_entity_swap(sa, plan, handler=_Handler(fail_for={"frame_0001"})))

    assert list(report.failed) == ["frame_0001"] and "provider refused" in report.failed["frame_0001"]
    assert report.swapped == [sa.image_artifact("frame_0002")]


def test_the_lane_reads_the_approved_request_and_prices_as_frames(tmp_path: Path) -> None:
    project = _project(tmp_path)
    _png(project / "uploads" / "ada_new.png")
    write_swap_spec(project, "cast_ada", new_reference_rel="uploads/ada_new.png", frame_ids=["frame_0002"], actor="user-1")
    assert read_swap_spec(project, "cast_ada")["frame_ids"] == ["frame_0002"]

    report = asyncio.run(
        run_entity_swap_lane(project, entity_id="cast_ada", handler=_Handler(), require_spend=False)
    )

    assert report.kind == "entity_swap" and report.stage == "frames"
    assert report.planned == ["frame_0002"]
    assert report.rendered == [open_story_atom_graph(project).image_artifact("frame_0002")]
    assert report.plan_hash
    assert not report.failed


def test_a_swap_with_nothing_to_edit_reports_it_and_spends_nothing(tmp_path: Path) -> None:
    project = make_project(tmp_path, frames=1, rendered={"cast_ada"})

    report = asyncio.run(
        run_entity_swap_lane(project, entity_id="cast_ada", handler=_Handler(), require_spend=False)
    )

    assert report.planned == [] and report.rendered == []
    assert report.plan_hash == ""
    assert any("nothing to swap" in note for note in report.notes)
    assert json.loads(json.dumps(report.to_dict()))["stage"] == "frames"
