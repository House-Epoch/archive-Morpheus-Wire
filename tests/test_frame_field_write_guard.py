"""Regression: dynamic field writes to a FrameNode must tolerate removed fields.

After the per-frame ``background_visual_description`` field was dropped from the
schema, stale persisted data (or any dynamic field path) carrying it would hit
the fallback ``setattr`` and raise::

    ValueError: "FrameNode" object has no field "background_visual_description"

The write paths now skip fields the model no longer declares.
"""

from __future__ import annotations

import importlib.util
from importlib.machinery import SourceFileLoader
from pathlib import Path
from types import ModuleType

from pipeline.graph.api import _record_frame_field_write
from pipeline.graph.schema import FrameNode, Provenance

_SKILL_PATH = (
    Path(__file__).resolve().parent.parent
    / "pipeline"
    / "agent"
    / "skills"
    / "graph_validate_video_direction"
)


def _load_skill() -> ModuleType:
    # The skill ships without a .py extension and runs as a script, so load it
    # explicitly. exec_module avoids the deprecated load_module() path.
    loader = SourceFileLoader("graph_validate_video_direction", str(_SKILL_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def _frame() -> FrameNode:
    return FrameNode(frame_id="f_001", scene_id="scene_01", sequence_index=0)


def test_record_frame_field_write_skips_removed_field() -> None:
    frame = _frame()
    # Must NOT raise — the removed field is skipped.
    _record_frame_field_write(frame, "background_visual_description", "stale value", Provenance())
    assert not hasattr(frame, "background_visual_description")


def test_record_frame_field_write_skips_unknown_field() -> None:
    frame = _frame()
    _record_frame_field_write(frame, "totally_made_up_field", "x", Provenance())
    assert not hasattr(frame, "totally_made_up_field")


def test_record_frame_field_write_still_writes_valid_field() -> None:
    frame = _frame()
    _record_frame_field_write(frame, "shot_description", "a wide establishing shot", Provenance())
    assert frame.shot_description == "a wide establishing shot"


def test_video_direction_required_fields_all_exist_on_framenode() -> None:
    """``graph_validate_video_direction --fix`` setattr()s every
    ``REQUIRED_FRAME_DIRECTION_FIELDS`` entry whose value looks missing. If a
    required field is not a real ``FrameNode`` field, that setattr raises
    ``ValueError`` and fails the Phase 3 worker job — the exact regression that
    ``background_visual_description`` caused after it was dropped from the
    schema. Guard the whole class: every required field must exist on the model.
    """
    skill = _load_skill()
    frame = _frame()
    for field_name in skill.REQUIRED_FRAME_DIRECTION_FIELDS:
        assert hasattr(frame, field_name), (
            f"{field_name!r} is required by graph_validate_video_direction but is "
            f"not a FrameNode field; --fix would crash on setattr(frame, {field_name!r})"
        )
    # The dropped field must not have crept back into the required set.
    assert "background_visual_description" not in skill.REQUIRED_FRAME_DIRECTION_FIELDS
