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


def test_the_edit_lane_keeps_the_frames_proportions(tmp_path: Path, monkeypatch) -> None:
    """The first live swap came back portrait for a landscape frame. The edit
    request now asks the model to match the input image's aspect."""
    from pipeline.handlers.image_edit import ImageEditHandler
    from pipeline.handlers.models import ImageEditInput

    frame = tmp_path / "frames/composed/f.png"
    frame.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1376, 768), (40, 60, 90)).save(frame)  # a landscape frame
    plate = tmp_path / "cast/variants/cast_ada_state.png"
    plate.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (768, 1376), (90, 40, 110)).save(plate)  # a portrait plate
    handler = ImageEditHandler(replicate_token="t", xai_key="")
    sent: dict = {}

    async def fake_upload(paths):
        return [f"data:{p.name}" for p in paths]

    async def fake_chain(route, pred_input, **kwargs):
        sent.update(pred_input)
        out = _png(tmp_path / "out.png")
        return {"status": "succeeded", "local_output_path": str(out)}, "google/nano-banana-2-lite"

    monkeypatch.setattr(handler, "upload_many", fake_upload)
    monkeypatch.setattr(handler, "_run_model_chain", fake_chain)
    result = asyncio.run(handler.generate(ImageEditInput(frame_id="f", prompt="edit", images=[frame, plate], output_dir=tmp_path)))

    assert result.success
    assert sent["aspect_ratio"] == "16:9", "the frame's ratio, never the plate's"
    assert sent["image_input"] == ["data:f.png", "data:cast_ada_state.png"]


def test_an_edit_the_reviewer_rejects_is_redone_once_from_the_original(tmp_path: Path) -> None:
    project = _project(tmp_path)
    sa = open_story_atom_graph(project)
    snapshot_cast_references(project, "cast_ada")
    plan = plan_entity_swap(sa, "cast_ada", frame_ids=["frame_0001"])
    handler = _Handler()
    verdicts = iter([{"matched": False, "note": "still the old face"}, {"matched": True, "note": "matches"}])

    report = asyncio.run(run_entity_swap(sa, plan, handler=handler, verify=lambda cid: next(verdicts)))

    assert len(handler.calls) == 2, "one retry, from the original frame"
    original = project / PRE_SWAP_REL_DIR / Path(sa.image_artifact("frame_0001")).name
    assert handler.calls[1]["images"][0] == original
    assert handler.calls[0]["images"][0] != original
    assert "previous attempt kept the wrong face" in handler.calls[1]["prompt"]
    assert not report.failed
    row = get_artifact(open_story_atom_graph(project).production, "frame_0001")
    assert row["swap_attempts"] == 2 and row["swap_verified"] is True


def test_an_edit_that_never_lands_is_kept_but_named_as_unverified(tmp_path: Path) -> None:
    project = _project(tmp_path)
    sa = open_story_atom_graph(project)
    snapshot_cast_references(project, "cast_ada")
    plan = plan_entity_swap(sa, "cast_ada", frame_ids=["frame_0001"])
    handler = _Handler()

    report = asyncio.run(
        run_entity_swap(sa, plan, handler=handler, verify=lambda cid: {"matched": False, "note": "wrong face"})
    )

    assert len(handler.calls) == 2
    assert report.swapped and "wrong face" in report.failed["frame_0001"]
    row = get_artifact(open_story_atom_graph(project).production, "frame_0001")
    assert row["swap_verified"] is False and row["swap_attempts"] == 2


def test_a_verifier_that_cannot_answer_neither_retries_nor_fails(tmp_path: Path) -> None:
    project = _project(tmp_path)
    sa = open_story_atom_graph(project)
    snapshot_cast_references(project, "cast_ada")
    plan = plan_entity_swap(sa, "cast_ada", frame_ids=["frame_0001"])
    handler = _Handler()

    report = asyncio.run(run_entity_swap(sa, plan, handler=handler, verify=lambda cid: {"matched": None, "note": "no key"}))

    assert len(handler.calls) == 1 and not report.failed
    row = get_artifact(open_story_atom_graph(project).production, "frame_0001")
    assert row.get("swap_verified") is None and row["swap_attempts"] == 1


def test_a_frame_the_pod_never_rendered_is_mirrored_before_it_is_called_missing(tmp_path: Path, monkeypatch) -> None:
    # Live 2026-09-04: a runtime pod held the graph but none of the 19 frames
    # showing Jimmy Bowen, so the swap quoted zero edits and the approved turn
    # had nothing to run. The plates and frames live in cloud storage; the
    # planner must mirror them the way the picture reviewer does.
    project = _project(tmp_path)
    sa = open_story_atom_graph(project)
    frame_rel = sa.image_artifact("frame_0001")
    assert frame_rel
    (project / frame_rel).unlink()

    mirrored: dict[str, Path] = {}

    def fake_sync(root: Path, rel: str) -> Path:
        cache = Path(root) / ".cache" / "supabase_mirror" / rel
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(b"mirrored")
        mirrored[rel] = cache
        return cache

    monkeypatch.setattr(
        "pipeline.agent.operations.media_tools.revisions.ensure_media_head_local_sync", fake_sync
    )

    plan = plan_entity_swap(sa, "cast_ada")

    assert "frame_0001" not in plan.skipped
    assert sorted(plan.frame_ids) == ["frame_0001", "frame_0002"]
    edit = next(item for item in plan.edits if item.picture_cid == "frame_0001")
    # The edit targets the canonical head, never the mirror cache, so the
    # stamped artifact id and the post-job tree sync both point at the real
    # frame path.
    assert edit.images[0] == project / frame_rel
    assert (project / frame_rel).read_bytes() == b"mirrored"
    assert mirrored[frame_rel].is_file()


def test_a_frame_the_mirror_does_not_hold_either_is_still_named_missing(tmp_path: Path, monkeypatch) -> None:
    project = _project(tmp_path)
    sa = open_story_atom_graph(project)
    frame_rel = sa.image_artifact("frame_0001")
    (project / frame_rel).unlink()

    def no_copy(_root: Path, rel: str) -> Path:
        raise FileNotFoundError(rel)

    monkeypatch.setattr(
        "pipeline.agent.operations.media_tools.revisions.ensure_media_head_local_sync", no_copy
    )

    plan = plan_entity_swap(sa, "cast_ada")

    assert plan.skipped["frame_0001"] == f"frame image missing on disk: {frame_rel}"
    assert plan.frame_ids == ["frame_0002"]
