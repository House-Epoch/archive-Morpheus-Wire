from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline import legacy_runner
from pipeline.project_runtime_config import (
    compact_identifier_token,
    count_protagonists,
    posture_from_pose_name,
    project_frame_budget,
    project_output_size,
    read_onboarding_config,
    refine_status_kind,
    resolve_regen_image_size,
)


def test_onboarding_config_and_budget_helpers_prefer_source_config(tmp_path: Path) -> None:
    config_dir = tmp_path / "source_files"
    config_dir.mkdir()
    (config_dir / "onboarding_config.json").write_text(json.dumps({"frameBudget": 12}), encoding="utf-8")

    assert read_onboarding_config(tmp_path) == {"frameBudget": 12}
    assert project_frame_budget(tmp_path, {"frameBudget": 30}) == 12
    assert project_output_size(tmp_path, {"frameBudget": 30}) == "short"


def test_budget_helpers_fall_back_to_manifest_and_ignore_invalid_values(tmp_path: Path) -> None:
    assert project_frame_budget(tmp_path, {"frame_budget": 24}) == 24
    assert project_output_size(tmp_path, {"frame_budget": 24}) != "auto"
    assert project_frame_budget(tmp_path, {"frame_budget": "not-a-number"}) is None


def test_count_protagonists_prefers_manifest_then_cast_profiles(tmp_path: Path) -> None:
    assert count_protagonists({"cast": [{"role": "protagonist"}, {"role": "supporting"}]}, tmp_path) == 1
    cast_dir = tmp_path / "cast"
    cast_dir.mkdir()
    (cast_dir / "cast_a.json").write_text(json.dumps({"role": "protagonist"}), encoding="utf-8")
    (cast_dir / "cast_b.json").write_text(json.dumps({"role": "supporting"}), encoding="utf-8")

    assert count_protagonists({}, tmp_path) == 1


def test_prompt_size_resolution_keeps_legacy_warning_behavior(tmp_path: Path) -> None:
    warnings: list[str] = []
    prompt_file = tmp_path / "f_001_image.json"

    assert resolve_regen_image_size({"size": "landscape_16_9"}, prompt_file=prompt_file) == "landscape_16_9"
    assert (
        resolve_regen_image_size({"image_size": "square"}, prompt_file=prompt_file, warn=warnings.append)
        == "square"
    )
    assert warnings == ["  f_001_image.json: using legacy prompt key 'image_size' (square)"]
    with pytest.raises(ValueError, match="conflicting size keys"):
        resolve_regen_image_size({"size": "square", "image_size": "landscape_16_9"}, prompt_file=prompt_file)


def test_small_runtime_normalizers() -> None:
    assert compact_identifier_token("Cast Nova!") == "castnova"
    assert posture_from_pose_name("standing_alert") == "standing"
    assert posture_from_pose_name("floating_pose") is None
    assert refine_status_kind("grok-vision") == "refined"
    assert refine_status_kind("skipped: existing prompt") == "skipped"
    assert refine_status_kind("failed: model") == "failed"
    assert refine_status_kind("manual") == "unknown"


def test_legacy_runner_runtime_config_wrappers_stay_compatible(tmp_path: Path) -> None:
    config_dir = tmp_path / "source_files"
    config_dir.mkdir()
    (config_dir / "onboarding_config.json").write_text(json.dumps({"frameBudget": 10}), encoding="utf-8")

    assert legacy_runner._read_onboarding_config(tmp_path) == {"frameBudget": 10}
    assert legacy_runner._project_frame_budget(tmp_path) == 10
    assert legacy_runner._compact_identifier_token("Cast Nova!") == "castnova"
    assert legacy_runner._posture_from_pose_name("walking_fast") == "walking"
    assert legacy_runner._refine_status_kind("rep-video") == "refined"
