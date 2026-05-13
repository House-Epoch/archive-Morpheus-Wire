from __future__ import annotations

import importlib.util
from importlib.machinery import SourceFileLoader
from pathlib import Path


def _load_validator():
    script_path = Path(__file__).resolve().parents[1] / "pipeline" / "agent" / "skills" / "graph_validate_video_direction"
    loader = SourceFileLoader("graph_validate_video_direction_skill", str(script_path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_high_tension_pose_repetition_ignores_tiny_scenes() -> None:
    validator = _load_validator()

    assert not validator._is_repeated_high_tension_pose_error(
        high_tension=True,
        total_frames=1,
        dominant_pose="cast_mei|standing|three_quarter_left",
        dominant_pose_count=1,
    )
    assert not validator._is_repeated_high_tension_pose_error(
        high_tension=True,
        total_frames=2,
        dominant_pose="cast_mei|standing|three_quarter_left",
        dominant_pose_count=2,
    )


def test_high_tension_pose_repetition_flags_real_reuse() -> None:
    validator = _load_validator()

    assert validator._is_repeated_high_tension_pose_error(
        high_tension=True,
        total_frames=5,
        dominant_pose="cast_mei|standing|three_quarter_left",
        dominant_pose_count=3,
    )
