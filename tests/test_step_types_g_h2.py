"""G-H2: step_type catalog + workspace substeps status."""

from __future__ import annotations

from pathlib import Path

from core.morpheuswire_contracts import (
    STEP_TYPES,
    is_known_step_type,
    normalize_step_type,
    step_type_meta,
    step_types_for_phase,
)
from pipeline.steps import attach_step_type, require_step_type
from web.workspace_phase_status import build_pipeline_substeps, pipeline_runtime_progress


def test_step_type_catalog_nonempty_unique() -> None:
    assert len(STEP_TYPES) >= 10
    assert len(STEP_TYPES) == len(set(STEP_TYPES))
    assert "stage1.outline" in STEP_TYPES
    assert "media.regen_frame" in STEP_TYPES
    assert "spatial.world_build" in STEP_TYPES


def test_is_known_and_normalize() -> None:
    assert is_known_step_type("stage1.outline")
    assert not is_known_step_type("totally.unknown.step")
    # Unknowns still pass through normalize (forward compatible)
    assert normalize_step_type("custom.future") == "custom.future"
    assert normalize_step_type("") == ""
    assert step_type_meta("media.frame_compose")["phase"] == 5


def test_step_types_for_phase() -> None:
    p1 = step_types_for_phase(1)
    assert "stage1.outline" in p1
    # R3: spatial substeps listed on phase 1 after gates
    assert "spatial.world_build" in p1
    assert "spatial.place_frames" in p1
    assert "spatial.camera_frames" in p1
    p5 = step_types_for_phase(5)
    assert "media.frame_compose" in p5
    assert "media.regen_frame" in p5


def test_attach_require_step_type_on_payload() -> None:
    payload = attach_step_type({"phase": 5}, "media.regen_frame", frame_id="f_001")
    assert payload["step_type"] == "media.regen_frame"
    assert payload["frame_id"] == "f_001"
    assert require_step_type(payload) == "media.regen_frame"
    assert require_step_type({}) == ""
    assert require_step_type({"stepType": "stage2.scene_stager"}) == "stage2.scene_stager"


def test_build_pipeline_substeps_shape(tmp_path: Path) -> None:
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "creative_output" / "manifest.md").write_text("///Project\n", encoding="utf-8")
    (tmp_path / "source_files").mkdir()
    (tmp_path / "source_files" / "onboarding_config.json").write_text("{}", encoding="utf-8")
    (tmp_path / "project_manifest.json").write_text("{}", encoding="utf-8")

    substeps = build_pipeline_substeps(tmp_path, {}, completion_state={0: True})
    assert substeps
    assert all("step_type" in s and "status" in s and "phase" in s for s in substeps)
    # camelCase alias for Studio
    assert all("stepType" in s for s in substeps)
    outline = next(s for s in substeps if s["step_type"] == "stage1.outline")
    assert outline["status"] in {"complete", "running", "pending"}


def test_pipeline_runtime_progress_includes_substeps(tmp_path: Path) -> None:
    (tmp_path / "creative_output").mkdir()
    (tmp_path / "project_manifest.json").write_text("{}", encoding="utf-8")
    runtime = pipeline_runtime_progress(tmp_path, {}, 7)
    assert "substeps" in runtime
    assert isinstance(runtime["substeps"], list)
    assert runtime["substeps"]
    # Old fields still present
    assert "activePhase" in runtime
    assert "progress" in runtime
    assert "subProgress" in runtime
