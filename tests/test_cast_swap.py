"""Recasting a character without redrawing the film.

"Make the crow a cat." Every shot the crow appears in is now wrong in exactly
one respect, and right in every other: the staging, the light, the location and
everyone else in the frame are still what was asked for. Re-rendering those
shots from their prompts discards all of that and draws new pictures that merely
satisfy the same description again.

So the shot is edited instead, from three images whose **order is the meaning** —
the prompt addresses them by position. The tests here exist mostly to defend
that order and the prompt's exact wording, because both look like presentation
and are actually behaviour.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from pipeline.handlers.models import RESOLUTION_SPECS, MODEL_ROUTES, ImageEditInput
from pipeline.media.adopt import adopt_rendered_pictures
from pipeline.media.cast_swap import (
    PREVIOUS_REL_DIR,
    SWAP_PROMPT,
    SwapTarget,
    previous_reference_index,
    snapshot_cast_references,
    swap_prompt,
    swap_targets,
)
from pipeline.storyatom.graph_handle import open_story_atom_graph
from tests.test_media_workflow import _frame_nodes, _project


def _png(path: Path, colour: tuple[int, int, int] = (40, 60, 90)) -> Path:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 24), colour).save(path)
    return path


# ── the prompt ──────────────────────────────────────────────────────────


def test_the_swap_prompt_is_the_operator_s_words_not_a_tidied_copy() -> None:
    """A generation prompt is an input, not prose.

    It carries a spelling the operator wrote ("orginal") and an unspaced
    "image3". Correcting either is changing what every swap does, silently, and
    the change would look like a typo fix in review.
    """
    assert SWAP_PROMPT.startswith(
        "edit image swap the entity defined with the new entity proffessionally seemlessly "
        "merged with the new lighting and coloring, maintain targets pose and position."
    )
    assert "image3" in SWAP_PROMPT
    assert "image 2" in SWAP_PROMPT
    assert SWAP_PROMPT.endswith("Maintain everything else without changing.")


def test_the_prompt_names_who_is_being_replaced_and_by_whom() -> None:
    text = swap_prompt("the crow", "the cat")
    assert "image 2 the crow" in text
    assert "image3 the cat" in text


# ── the order ───────────────────────────────────────────────────────────


def test_the_three_images_go_in_the_order_the_prompt_means(tmp_path: Path) -> None:
    target = SwapTarget(
        picture_cid="frame_0001",
        state_id="state_x",
        target_image=tmp_path / "frame.png",
        previous_reference=tmp_path / "was.png",
        current_reference=tmp_path / "now.png",
    )
    assert target.ordered_images == (
        tmp_path / "frame.png",
        tmp_path / "was.png",
        tmp_path / "now.png",
    )


def test_the_edit_lane_does_not_re_frame_the_picture_it_edits() -> None:
    """Stating an aspect ratio would crop the very shot being preserved."""
    assert RESOLUTION_SPECS["image_edit"].aspect_ratio is None
    assert MODEL_ROUTES["image_edit"].primary == "google/nano-banana-2-lite"


def test_a_swap_missing_an_image_fails_rather_than_sending_short(tmp_path: Path) -> None:
    """With image 2 absent, "the entity of image 2" addresses image 3.

    The edit would then replace the new look with itself, or the background
    with a character, and report success.
    """
    from pipeline.handlers.image_edit import ImageEditHandler

    handler = ImageEditHandler(replicate_token="test-token")
    output = asyncio.run(
        handler.generate(
            ImageEditInput(
                frame_id="frame_0001",
                prompt=swap_prompt("a", "b"),
                images=[
                    _png(tmp_path / "frame.png"),
                    tmp_path / "missing.png",
                    _png(tmp_path / "now.png"),
                ],
                output_dir=tmp_path,
            )
        )
    )
    assert output.success is False
    assert "missing" in output.error


# ── keeping the previous look ───────────────────────────────────────────


def test_the_previous_look_is_kept_before_the_reference_is_redrawn(tmp_path: Path) -> None:
    """Redrawing overwrites it, and then there is nothing to point at."""
    project = _project(tmp_path, _frame_nodes())
    variant = _png(
        project / "cast" / "variants" / "cast_lira_age_lira_adult_state_lira_road.png",
        (10, 10, 10),
    )

    kept = snapshot_cast_references(project, "cast_lira")
    assert "state_lira_road" in kept

    # The reference is redrawn: same path, different picture.
    _png(variant, (240, 240, 240))

    index = previous_reference_index(project, "cast_lira")
    snapshot = project / index["state_lira_road"]
    assert snapshot.is_file()
    assert snapshot.read_bytes() != variant.read_bytes(), (
        "the snapshot must be the look being replaced, not the new one"
    )
    assert PREVIOUS_REL_DIR.as_posix() in index["state_lira_road"]


def test_a_reference_belonging_to_another_cast_member_is_not_snapshotted(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path, _frame_nodes())
    _png(project / "cast" / "variants" / "cast_lira_age_lira_adult_state_lira_road.png")
    _png(project / "cast" / "variants" / "cast_other_age_other_adult_state_other_x.png")

    kept = snapshot_cast_references(project, "cast_lira")
    assert all("cast_other" not in rel for rel in kept.values())


# ── choosing what to edit ───────────────────────────────────────────────


def test_a_shot_with_no_rendered_picture_is_skipped_not_invented(tmp_path: Path) -> None:
    project = _project(tmp_path, _frame_nodes())
    sa = open_story_atom_graph(project)
    _targets, skipped = swap_targets(sa, "cast_lira")
    assert skipped, "nothing is rendered yet, so every shot must be skipped"
    assert all("no rendered frame" in reason or "no snapshot" in reason for reason in skipped.values())


# ── adopting pictures drawn before the register existed ─────────────────


def test_pictures_on_disk_are_adopted_rather_than_paid_for_again(tmp_path: Path) -> None:
    """34 frames existed, were correct, and the overlay knew of none of them.

    The older runtime named its output after its own frame id, so the cid is
    inside the filename rather than equal to it.
    """
    project = _project(tmp_path, _frame_nodes())
    sa = open_story_atom_graph(project)
    cid = sa.pictures()[0].cid
    _png(project / "frames" / "composed" / f"frame_beat_scene_01_{cid}_gen.png")

    assert sa.image_artifact(cid) == ""
    adopted = adopt_rendered_pictures(sa)
    assert adopted[cid].endswith(f"{cid}_gen.png")
    assert open_story_atom_graph(project).image_artifact(cid) != ""


def test_an_adopted_picture_can_still_be_made_stale_by_an_edit(tmp_path: Path) -> None:
    """Adoption stamps today's inputs, and that is the point.

    Leaving the fingerprint off looks more honest and is a trap:
    `unit_is_current` reads an unstamped artifact as current *whatever happens
    to the story*, so an adopted picture could never be invalidated again. A
    user could change a shot's lighting, watch the graph accept it, and never
    see the frame redraw. Neither choice re-bills at adoption — both read as
    current — so the stamp costs nothing and restores invalidation.
    """
    from pipeline.storyatom.agent_edit import edit_node

    project = _project(tmp_path, _frame_nodes())
    sa = open_story_atom_graph(project)
    picture = sa.pictures()[0]
    _png(project / "frames" / "composed" / f"{picture.cid}.png")

    adopt_rendered_pictures(sa)
    adopted = open_story_atom_graph(project)
    assert adopted.production["artifacts"][picture.cid]["input_hash"]
    assert adopted.unit_is_current(adopted.pictures()[0]) is True, (
        "adoption must not re-bill a picture that already exists"
    )

    edit_node(project, picture.cid, {"light": "the lamp gutters out"}, reason="colder")
    edited = open_story_atom_graph(project)
    assert edited.unit_is_current(edited.pictures()[0]) is False


def test_adoption_does_not_overwrite_a_picture_the_overlay_already_knows(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path, _frame_nodes())
    sa = open_story_atom_graph(project)
    picture = sa.pictures()[0]
    sa.stamp_image(picture.cid, image_artifact_id="frames/composed/real.png", input_hash="keep-me")
    sa.save_production()

    reopened = open_story_atom_graph(project)
    _png(project / "frames" / "composed" / f"{picture.cid}_gen.png")
    assert adopt_rendered_pictures(reopened) == {}
    assert reopened.production["artifacts"][picture.cid]["input_hash"] == "keep-me"


@pytest.mark.parametrize(
    "stem, cid, expected",
    [
        ("frame_scene_0001_0001", "frame_scene_0001_0001", True),
        ("frame_beat_x_frame_scene_0001_0001_gen", "frame_scene_0001_0001", True),
        # The one that must not match: a longer sibling id.
        ("frame_scene_0001_00010_gen", "frame_scene_0001_0001", False),
    ],
)
def test_a_filename_names_a_cid_only_when_delimited(stem: str, cid: str, expected: bool) -> None:
    from pipeline.media.adopt import _names

    assert _names(cid, Path(f"{stem}.png")) is expected
