"""Regression: dynamic field writes to a FrameNode must tolerate removed fields.

After the per-frame ``background_visual_description`` field was dropped from the
schema, stale persisted data (or any dynamic field path) carrying it would hit
the fallback ``setattr`` and raise::

    ValueError: "FrameNode" object has no field "background_visual_description"

The write paths now skip fields the model no longer declares.
"""

from __future__ import annotations

from pipeline.graph.api import _record_frame_field_write
from pipeline.graph.schema import FrameNode, Provenance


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
