"""PR-01 / PR-03 contract freeze tests (ENGINE_COMPLETENESS_DESIGN)."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest


def test_ensure_frame_cam_previs_skips_under_bypass(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", "1")
    from pipeline.spatial.runtime_defaults import ensure_frame_cam_previs

    called = {"native": False}

    def _boom(*_a: Any, **_k: Any) -> dict[str, Any]:
        called["native"] = True
        return {"ok": False, "written": 0, "errors": ["should not run"]}

    monkeypatch.setattr(
        "pipeline.spatial.grounding_pipeline.run_native_grounding",
        _boom,
        raising=False,
    )
    # Also guard import path used inside ensure_frame_cam_previs
    import pipeline.spatial.grounding_pipeline as gp

    monkeypatch.setattr(gp, "run_native_grounding", _boom, raising=False)

    summary = ensure_frame_cam_previs(tmp_path, graph=MagicMock())
    assert summary["ok"] is True
    assert summary.get("skipped_reason") == "bypass"
    assert called["native"] is False


def test_ensure_frame_cam_previs_blocks_when_required_but_preferred_off(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", "0")
    from pipeline.spatial.runtime_defaults import ensure_frame_cam_previs

    called = {"native": False}

    def _boom(*_a: Any, **_k: Any) -> dict[str, Any]:
        called["native"] = True
        return {"ok": False}

    import pipeline.spatial.grounding_pipeline as gp

    monkeypatch.setattr(gp, "run_native_grounding", _boom, raising=False)

    monkeypatch.setenv("MORPHEUSWIRE_NATIVE3D_REQUIRED", "1")
    summary = ensure_frame_cam_previs(tmp_path, graph=MagicMock())
    assert summary["ok"] is False
    assert summary.get("skipped_reason") == "preferred_off"
    assert "required" in " ".join(summary.get("errors") or [])
    assert called["native"] is False


def test_require_frame_spatial_reference_false_under_bypass(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE", raising=False)
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", "1")
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE", "1")
    from pipeline.spatial.runtime_defaults import require_frame_spatial_reference

    assert require_frame_spatial_reference() is False


def test_require_frame_spatial_reference_true_only_when_full_and_preferred(
    monkeypatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", "1")
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE", "1")
    from pipeline.spatial.runtime_defaults import require_frame_spatial_reference

    assert require_frame_spatial_reference() is True


def test_native_kernel_is_packaged_and_ignores_external_repo_env(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_MAPCOG_REPO", raising=False)
    monkeypatch.delenv("MAPCOG_REPO", raising=False)
    from pipeline.spatial.native_mapcog import mapcog_repo_path

    path = mapcog_repo_path()
    assert path.is_dir()
    assert path.name == "native3d"
    assert (path / "engine.py").is_file()


def test_visual_standards_default_spatial_optional_off(monkeypatch) -> None:
    """Northstar: spatial optional and default-off until Media3D quality improves."""
    for key in (
        "MORPHEUSWIRE_LOCATION_GRID_MODE",
        "MORPHEUSWIRE_LOCATION_PREVIS",
        "MORPHEUSWIRE_PREFERRED_SPATIAL",
        "MORPHEUSWIRE_SPATIAL_BACKEND",
        "MORPHEUSWIRE_NATIVE3D_REQUIRED",
        "MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE",
        "MORPHEUSWIRE_LOCATION_PROMPT_DENSITY",
    ):
        monkeypatch.delenv(key, raising=False)
    from pipeline.spatial.runtime_defaults import ensure_pipeline_visual_standards
    from pipeline.handlers.location_grid import location_previs_enabled
    from pipeline.spatial.preferred_path import preferred_spatial_enabled

    applied = ensure_pipeline_visual_standards()
    assert applied["MORPHEUSWIRE_LOCATION_GRID_MODE"] == "shot_spectrum_3x3"
    assert applied["MORPHEUSWIRE_PREFERRED_SPATIAL"] == "0"
    assert applied["MORPHEUSWIRE_LOCATION_PREVIS"] == "off"
    assert applied["MORPHEUSWIRE_SPATIAL_BACKEND"] == "native3d"
    assert applied["MORPHEUSWIRE_NATIVE3D_REQUIRED"] == "0"
    assert applied["MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE"] == "0"
    assert preferred_spatial_enabled() is False
    assert location_previs_enabled() is False


def test_spatial_contract_fixtures_validate() -> None:
    from pipeline.spatial.contracts_v1 import assert_all_valid, FIXTURE_NAMES, load_fixture

    assert_all_valid()
    for name in FIXTURE_NAMES:
        data = load_fixture(name)
        assert isinstance(data, dict)


def test_phase5_gate_no_raise_under_bypass_with_incomplete_summary(
    tmp_path: Path, monkeypatch
) -> None:
    """Incomplete cam previs must not raise under product safe defaults."""
    from pipeline.phases.phase_5_frames import Phase5FramesContext, run_phase_5_frames

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "bypass")
    monkeypatch.delenv("MORPHEUSWIRE_PREFERRED_SPATIAL", raising=False)
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE", "1")

    class FakeResult:
        returncode = 0

    class FakeTimer:
        def elapsed_str(self) -> str:
            return "0s"

    calls: list[Any] = []

    def _fail(message: str) -> None:
        raise RuntimeError(message)

    # Force incomplete summary even if something tries full path
    monkeypatch.setattr(
        "pipeline.spatial.runtime_defaults.ensure_frame_cam_previs",
        lambda *a, **k: {
            "ok": False,
            "errors": ["forced incomplete"],
            "written": 0,
            "missing_before": 1,
        },
    )

    ctx = Phase5FramesContext(
        project_dir=tmp_path,
        skills_dir=tmp_path / "skills",
        phase_timers={},
        frame_continuity_lookback=0,
        timer_factory=FakeTimer,
        read_manifest=lambda: {"worldGrounding": {"era": "1994"}},
        generate_final_frames=lambda dry_run: calls.append(("generate", dry_run))
        or (1, 0, 0),
        stream_subprocess=lambda *args, **kwargs: FakeResult(),
        run_project_report=lambda base: None,
        list_dir_files=lambda path: None,
        collect_files_in=lambda path: [path / "f_001.png"],
        save_phase_report=lambda *a, **k: None,
        run_quality_gate=lambda *a, **k: True,
        advance_phase=lambda *a, **k: calls.append(("advance", a)),
        fail=_fail,
        emit_substage=lambda **kwargs: None,
        log=lambda *a: None,
        log_header=lambda m: None,
        log_ok=lambda m: calls.append(("ok", m)),
        log_warn=lambda m: calls.append(("warn", m)),
        log_err=lambda m: None,
    )

    # Under bypass, require_frame_spatial_reference is False even if env=1,
    # so incomplete summary warns rather than raises.
    run_phase_5_frames(ctx, dry_run=False)
    assert ("generate", False) in calls
