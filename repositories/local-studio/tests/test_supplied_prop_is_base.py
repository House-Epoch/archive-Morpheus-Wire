"""An uploaded prop plate is the object itself; frames bind it (WP-11 O9).

Before: a frame's prop binding looked up the mode-grid cell first, so an
uploaded prop only ever reached the renderer as the *parent* of a grid the
model redrew, and users saw their upload ignored. Now, when the prop's base
row was supplied by the operator, the binding resolves to that plate exactly
as an uploaded cast plate is identity truth; generated props keep the mode
cell first.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from pipeline.storyatom.packages.resolver import _prop_artifact_pointer
from pipeline.storyatom.production_state import empty_state, stamp_artifact


def _png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (16, 16), (90, 40, 110)).save(path)
    return path


def _state(project: Path, *, supplied: bool) -> dict:
    state = empty_state()
    _png(project / "props/generated/prop_key.png")
    _png(project / "props/grids/prop_key_modes.png")
    stamp_artifact(
        state,
        "prop_key",
        image_artifact_id="props/generated/prop_key.png",
        status="user_uploaded" if supplied else "complete",
        modified_by="ui_upload" if supplied else "package",
        artifact_content_hash="base",
    )
    stamp_artifact(
        state,
        "mode_key_rusted",
        image_artifact_id="props/grids/prop_key_modes.png",
        status="complete",
        artifact_content_hash="grid",
    )
    return state


def test_an_uploaded_prop_plate_is_what_frames_bind(tmp_path: Path) -> None:
    state = _state(tmp_path, supplied=True)

    pointer = _prop_artifact_pointer(tmp_path, state, {"prop_id": "prop_key", "mode_id": "mode_key_rusted"})

    assert pointer["path"] == "props/generated/prop_key.png"
    assert pointer["exists"] is True
    # The pointer shape feeds the binding digest: no extra keys, so a frame
    # whose path did not move is not marked stale by this rule.
    assert set(pointer) == {"cid", "path", "digest", "exists", "status"}


def test_a_generated_prop_still_binds_its_mode_cell_first(tmp_path: Path) -> None:
    state = _state(tmp_path, supplied=False)

    pointer = _prop_artifact_pointer(tmp_path, state, {"prop_id": "prop_key", "mode_id": "mode_key_rusted"})

    assert pointer["path"] == "props/grids/prop_key_modes.png"


def test_an_uploaded_prop_with_no_mode_binds_the_plate_too(tmp_path: Path) -> None:
    state = _state(tmp_path, supplied=True)

    pointer = _prop_artifact_pointer(tmp_path, state, {"prop_id": "prop_key", "mode_id": ""})

    assert pointer["path"] == "props/generated/prop_key.png"
