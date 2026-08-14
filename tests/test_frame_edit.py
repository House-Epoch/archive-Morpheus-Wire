"""Asking for a different picture, in words.

Two requests, and telling them apart is the whole job:

* "get new image" — draw the shot again; everything is up for grabs.
* "edit image"    — change this picture and leave the rest of it alone.

Reaching for a redraw when an edit was meant is the expensive mistake and it is
invisible: the new frame satisfies the same description, so nothing flags it,
but the staging, the light and the props have all quietly moved. These tests
pin the distinction and the order the edit prompt addresses its images in.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from pipeline.media.frame_edit import (
    EDIT_IMAGE_PROMPT,
    FrameEditError,
    classify_request,
    mark_for_redraw,
    plan_image_edit,
)
from pipeline.storyatom.graph_handle import open_story_atom_graph
from tests.test_media_workflow import _frame_nodes, _project


def _png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 24), (70, 90, 110)).save(path)
    return path


@pytest.mark.parametrize(
    "said, expected",
    [
        ("get new image", "redraw"),
        ("Morpheus, get new image for this frame", "redraw"),
        ("regenerate this one", "redraw"),
        ("edit image — make the lamp warmer", "edit"),
        ("edit this so the coat is red", "edit"),
        ("this frame looks wrong", ""),
    ],
)
def test_the_two_triggers_are_told_apart(said: str, expected: str) -> None:
    assert classify_request(said) == expected


def test_get_new_image_is_not_read_as_an_edit_for_containing_the_word_image() -> None:
    """Both phrases contain "image"; only the order of checks separates them."""
    assert classify_request("get new image") == "redraw"


def test_the_edit_prompt_names_the_picture_it_must_not_restructure() -> None:
    text = EDIT_IMAGE_PROMPT.format(instruction="make the coat red")
    assert "image 1" in text
    assert "make the coat red" in text
    assert text.rstrip().endswith("without changing.")


def test_the_picture_being_edited_is_sent_first(tmp_path: Path) -> None:
    """Image 1 is the structure being kept, so it cannot be anywhere else."""
    project = _project(tmp_path, _frame_nodes())
    sa = open_story_atom_graph(project)
    picture = sa.pictures()[0]
    frame = _png(project / "frames" / "composed" / f"{picture.cid}.png")
    sa.stamp_image(picture.cid, image_artifact_id=f"frames/composed/{picture.cid}.png")
    sa.save_production()

    plan = plan_image_edit(open_story_atom_graph(project), picture.cid, "make the coat red")
    assert plan.images[0] == frame
    assert plan.target == frame
    assert "make the coat red" in plan.prompt


def test_extra_images_come_after_the_shot_s_own_references(tmp_path: Path) -> None:
    """A recast names the old and new look by position, after the references."""
    project = _project(tmp_path, _frame_nodes())
    sa = open_story_atom_graph(project)
    picture = sa.pictures()[0]
    _png(project / "frames" / "composed" / f"{picture.cid}.png")
    sa.stamp_image(picture.cid, image_artifact_id=f"frames/composed/{picture.cid}.png")
    sa.save_production()
    was, now = _png(tmp_path / "was.png"), _png(tmp_path / "now.png")

    plan = plan_image_edit(
        open_story_atom_graph(project),
        picture.cid,
        "swap the crow for a cat",
        extra_images=[was, now],
    )
    assert plan.images[-2:] == (was, now)


def test_a_shot_with_no_picture_is_told_to_ask_for_one(tmp_path: Path) -> None:
    """You cannot edit what was never drawn, and saying so is the useful answer."""
    project = _project(tmp_path, _frame_nodes())
    sa = open_story_atom_graph(project)
    with pytest.raises(FrameEditError, match="new image"):
        plan_image_edit(sa, sa.pictures()[0].cid, "make the coat red")


def test_an_edit_with_no_instruction_is_refused(tmp_path: Path) -> None:
    project = _project(tmp_path, _frame_nodes())
    sa = open_story_atom_graph(project)
    picture = sa.pictures()[0]
    _png(project / "frames" / "composed" / f"{picture.cid}.png")
    sa.stamp_image(picture.cid, image_artifact_id=f"frames/composed/{picture.cid}.png")
    sa.save_production()

    with pytest.raises(FrameEditError, match="instruction"):
        plan_image_edit(open_story_atom_graph(project), picture.cid, "   ")


def test_a_redraw_stales_the_picture_rather_than_spending_on_the_side(
    tmp_path: Path,
) -> None:
    """A redraw is a real charge, so it goes through the ordinary spend plan.

    And it stales the picture rather than deleting it: production state unions
    a save with what is on disk, so a worker holding a stale copy cannot erase
    an artifact it never saw — which also means a removed row would come
    straight back on the next save.
    """
    project = _project(tmp_path, _frame_nodes())
    sa = open_story_atom_graph(project)
    picture = sa.pictures()[0]
    sa.stamp_image(picture.cid, image_artifact_id="frames/composed/x.png", input_hash="old")
    sa.save_production()

    reopened = open_story_atom_graph(project)
    assert mark_for_redraw(reopened, picture.cid) is True

    after = open_story_atom_graph(project)
    # The record survives — the picture still exists and still has a path.
    assert after.production["artifacts"][picture.cid]["image_artifact_id"]
    # But it no longer claims to be what today's story would produce.
    assert after.unit_is_current(after.pictures()[0]) is False


def test_forgetting_a_picture_that_was_never_drawn_changes_nothing(tmp_path: Path) -> None:
    project = _project(tmp_path, _frame_nodes())
    sa = open_story_atom_graph(project)
    assert mark_for_redraw(sa, sa.pictures()[0].cid) is False
