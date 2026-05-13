from __future__ import annotations

import re
import sys
from pathlib import Path

# Import run_pipeline so we can test its internal manifest helpers
sys.path.insert(0, str(Path(__file__).parent.parent))
from pipeline import legacy_runner as rp  # noqa: E402


def test_tolerant_marker_line_converts_beats_drift() -> None:
    """LLM sometimes emits /:beats instead of ///Beats after the first beat."""
    cases = [
        ("/:beats", "///Beats"),
        ("/:beat", "///Beats"),
        ("/:Beats", "///Beats"),
        ("/:Beat", "///Beats"),
        ("///:beats", "///Beats"),
        ("///:Beats", "///Beats"),
        ("///:beat", "///Beats"),
        # These should remain unchanged
        ("///Beats", "///Beats"),
        ("///beats", "///beats"),
        ("/:id=scene_01", "/:id=scene_01"),
        ("/:title=test", "/:title=test"),
        ("///Cast", "///Cast"),
        ("//:Frames", "//:Frames"),
    ]
    for raw, expected in cases:
        result = rp._manifest_tolerant_marker_line(raw)
        assert result == expected, f"Expected {expected!r} for {raw!r}, got {result!r}"


def test_extract_beat_blocks_finds_drift_markers() -> None:
    """Beat extraction must tolerate /:beats drift."""
    skeleton = (
        "///Project\n"
        "/:title=Test\n"
        "///Beats\n"
        "/:id=scene_01\n"
        "/:title=First\n"
        "/:beats\n"
        "/:id=scene_02\n"
        "/:title=Second\n"
        "/:Beats\n"
        "/:id=scene_03\n"
        "/:title=Third\n"
    )
    beats = rp._manifest_extract_beat_blocks(skeleton)
    assert len(beats) == 3, f"Expected 3 beats, got {len(beats)}"
    ids = [b["id"] for b in beats]
    assert ids == ["scene_01", "scene_02", "scene_03"]
