"""Reframe skill: input contract, path selection, camera delta, fallbacks."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import ValidationError

import pipeline.graph.v5.invalidation as invalidation
import pipeline.spatial.camera_wave as camera_wave
import pipeline.spatial.native_provider as native_provider
from pipeline.agent.skills.media_tools import reframe_media
from pipeline.agent.skills.media_tools._schema import MediaRef
from pipeline.agent.skills.media_tools.reframe_media import (
    ReframeMediaInput,
    run_reframe_media,
)
from pipeline.graph.v5.models import (
    ActFrameRef,
    CameraPose,
    NarrativeGraphV5,
    stamp_content_hash,
)
from web.workspace_graph_v5 import load_graph_v5

from tests.test_graph_v5_dirty_convergence import build_direct_graph


def _ref(rel_path: str = "frames/composed/frame_1_gen.png") -> MediaRef:
    return MediaRef(
        project_id="project_1",
        media_id="frame:frame_1",
        kind="image",
        rel_path=rel_path,
    )


def _resolvable_graph() -> SimpleNamespace:
    frame = SimpleNamespace(
        frame_id="frame_1",
        camera=SimpleNamespace(azimuth_degrees=10.0),
        act_frame=SimpleNamespace(
            status="validated",
            camera=CameraPose(eye=(0.0, 0.0, 1.6), target=(4.0, 0.0, 1.6), fov_degrees=50.0),
        ),
    )
    return SimpleNamespace(frames=[frame])


def _reframable_project(tmp_path: Path) -> NarrativeGraphV5:
    """Direct graph-v5 project whose frame_1 carries a stamped camera pose."""
    graph = build_direct_graph()
    frame = graph.frames[0]
    frame.act_frame = ActFrameRef(
        status="validated",
        camera=CameraPose(
            eye=(0.0, 1.6, 0.0),
            target=(4.0, 1.2, 0.0),
            fov_degrees=50.0,
            basis=(0.0, 1.0, 0.0),
        ),
    )
    graph = stamp_content_hash(graph)
    source_dir = tmp_path / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": graph.project.pipeline_engine}), encoding="utf-8"
    )
    graph_path = tmp_path / "graph" / "narrative_graph.v5.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    return graph


def _stub_native_success(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Stub only native3d health/solve/render; everything else runs for real."""
    monkeypatch.setattr(native_provider, "native3d_health", lambda: {"ok": True})
    monkeypatch.setattr(
        reframe_media,
        "_solve_v5_scene",
        lambda project_dir, graph, beat, frame: {
            "env": {"grid": {"width": 8.0, "depth": 8.0}, "structures": []},
            "entities": [],
            "solve": {},
            "render_camera": {},
            "canonical_camera": {"coordinate_system": "morpheus_world_v1"},
            "placements": [],
            "intent_hash": "0" * 64,
            "solve_hash": "0" * 64,
            "validation": {},
        },
    )

    def fake_render(project_dir, *, frame_id, scene, width=1280, height=720):
        out = Path(project_dir) / "frames" / "grounding"
        out.mkdir(parents=True, exist_ok=True)
        artifacts = {}
        for kind in ("clean_pov", "review_pov", "plan"):
            path = out / f"{frame_id}_{kind}.png"
            path.write_bytes(b"png")
            artifacts[kind] = {
                "kind": kind,
                "path": path.relative_to(project_dir).as_posix(),
                "sha256": "1" * 64,
            }
        return {
            "clean_pov_path": artifacts["clean_pov"]["path"],
            "review_pov_path": artifacts["review_pov"]["path"],
            "plan_path": artifacts["plan"]["path"],
            "artifacts": artifacts,
            "renderer": "stub",
        }

    monkeypatch.setattr(native_provider, "render_native_frame_artifacts", fake_render)


# ── input contract ────────────────────────────────────────────────────────


def test_input_requires_a_delta_or_aspect() -> None:
    with pytest.raises(ValidationError, match="camera delta"):
        ReframeMediaInput(media_ref=_ref())


def test_input_rejects_malformed_aspect_and_out_of_range_deltas() -> None:
    with pytest.raises(ValidationError, match="W:H"):
        ReframeMediaInput(media_ref=_ref(), target_aspect="wide")
    with pytest.raises(ValidationError):
        ReframeMediaInput(media_ref=_ref(), pan_degrees=200.0)
    with pytest.raises(ValidationError):
        ReframeMediaInput(media_ref=_ref(), zoom_factor=0.0)
    with pytest.raises(ValidationError):
        ReframeMediaInput(media_ref=_ref(), tilt_degrees=95.0)
    # frozen + extra=forbid
    with pytest.raises(ValidationError):
        ReframeMediaInput(media_ref=_ref(), zoom_factor=2.0, crop="yes")  # type: ignore[call-arg]


def test_resolve_mode_requires_a_validated_camera(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="validated"):
        asyncio.run(
            run_reframe_media(
                inp=ReframeMediaInput(media_ref=_ref(), zoom_factor=2.0, mode="resolve"),
                project_dir=tmp_path,
                graph=None,
            )
        )


# ── path A: camera re-solve ───────────────────────────────────────────────


def test_camera_resolve_persists_rotated_pose_and_marks_dirty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Real direct graph-v5 project; only native3d health/solve/render stubbed.
    stored = _reframable_project(tmp_path)
    _stub_native_success(monkeypatch, tmp_path)
    graph = NarrativeGraphV5.model_validate(load_graph_v5(tmp_path))

    result = asyncio.run(
        run_reframe_media(
            inp=ReframeMediaInput(
                media_ref=_ref(), pan_degrees=30.0, zoom_factor=2.0, mode="auto"
            ),
            project_dir=tmp_path,
            graph=graph,
        )
    )

    assert result.path_used == "camera_resolve"
    assert result.marked_dirty is True
    assert result.output_media_ref is None and result.output_rel_path == ""

    saved = load_graph_v5(tmp_path)
    persisted = NarrativeGraphV5.model_validate(saved)
    frame = persisted.frames[0]
    # The persisted graph on disk carries the rotated pose (new target/fov).
    assert frame.act_frame.camera is not None
    assert frame.act_frame.camera.fov_degrees == pytest.approx(25.0)  # 50 / zoom 2
    assert frame.camera.azimuth_degrees == pytest.approx(30.0)  # 0 + pan 30
    assert frame.act_frame.camera.eye == (0.0, 1.6, 0.0)  # eye fixed
    # Pan rotated the view direction in the horizontal (x-z, y-up) plane.
    assert frame.act_frame.camera.target[2] == pytest.approx(2.0, abs=1e-3)
    assert frame.previs_artifact_id.endswith("frame_1_clean_pov.png")
    # The atomic writer restamped the content hash and it still verifies.
    assert stamp_content_hash(persisted).content_hash == saved["content_hash"]
    assert saved["content_hash"] != stored.content_hash
    # The dirty record (plus its clip/page downstream) drives the re-render.
    keys = {(item.kind, item.target_id) for item in persisted.dirty}
    assert ("frame", "frame_1") in keys
    assert ("clip", "clip_beat_1") in keys


def test_camera_resolve_raises_on_wave_failure_in_resolve_mode(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    stored = _reframable_project(tmp_path)
    monkeypatch.setattr(
        native_provider, "native3d_health", lambda: {"ok": False, "error": "no backend"}
    )
    graph = NarrativeGraphV5.model_validate(load_graph_v5(tmp_path))

    with pytest.raises(RuntimeError, match="no backend"):
        asyncio.run(
            run_reframe_media(
                inp=ReframeMediaInput(media_ref=_ref(), zoom_factor=2.0, mode="resolve"),
                project_dir=tmp_path,
                graph=graph,
            )
        )

    # No dirty mark, no persisted mutation: an identical paid re-render must
    # not be triggered for an unchanged frame.
    saved = load_graph_v5(tmp_path)
    assert saved["content_hash"] == stored.content_hash
    assert saved["dirty"] == []
    # The in-memory pose was restored too.
    assert graph.frames[0].act_frame.camera.fov_degrees == pytest.approx(50.0)


def test_camera_resolve_auto_mode_falls_back_to_crop_on_wave_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    stored = _reframable_project(tmp_path)
    monkeypatch.setattr(
        native_provider, "native3d_health", lambda: {"ok": False, "error": "no backend"}
    )
    source = tmp_path / "frames" / "composed" / "frame_1_gen.png"
    source.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (800, 400), "white").save(source)
    graph = NarrativeGraphV5.model_validate(load_graph_v5(tmp_path))

    result = asyncio.run(
        run_reframe_media(
            inp=ReframeMediaInput(media_ref=_ref(), zoom_factor=2.0, mode="auto"),
            project_dir=tmp_path,
            graph=graph,
        )
    )

    # The user still gets a real reframed output, and no dirty mark lands.
    assert result.path_used == "crop"
    assert result.marked_dirty is False
    assert (tmp_path / result.output_rel_path).exists()
    saved = load_graph_v5(tmp_path)
    assert saved["content_hash"] == stored.content_hash
    assert saved["dirty"] == []


def test_camera_resolve_legacy_lineage_still_runs_the_atomic_wave(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Non-v5 duck-typed graphs (legacy lineage) keep the place+camera wave.
    graph = _resolvable_graph()
    wave_calls: list[dict] = []
    dirty_calls: list[dict] = []
    monkeypatch.setattr(
        camera_wave,
        "run_place_and_camera_wave",
        lambda project_dir, g, **kwargs: wave_calls.append(
            {"project_dir": Path(project_dir), "graph": g, **kwargs}
        )
        or {"ok": True, "stamped": 1},
    )
    monkeypatch.setattr(
        invalidation,
        "mark_dirty",
        lambda project_dir, **kwargs: dirty_calls.append(kwargs) or [],
    )

    result = asyncio.run(
        run_reframe_media(
            inp=ReframeMediaInput(
                media_ref=_ref(), pan_degrees=30.0, zoom_factor=2.0, mode="auto"
            ),
            project_dir=tmp_path,
            graph=graph,
        )
    )

    assert result.path_used == "camera_resolve"
    assert result.marked_dirty is True
    frame = graph.frames[0]
    assert frame.act_frame.camera.fov_degrees == pytest.approx(25.0)  # 50 / zoom 2
    assert frame.camera.azimuth_degrees == pytest.approx(40.0)  # 10 + pan 30
    # Pan rotated the view direction while keeping the eye fixed.
    assert frame.act_frame.camera.eye == (0.0, 0.0, 1.6)
    assert frame.act_frame.camera.target != (4.0, 0.0, 1.6)
    assert wave_calls and wave_calls[0]["frame_ids"] == ["frame_1"]
    assert dirty_calls == [
        {
            "kind": "frame",
            "target_id": "frame_1",
            "reason": "reframe",
            "source": "media_tools",
        }
    ]


def test_camera_resolve_wave_failure_never_marks_dirty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    graph = _resolvable_graph()
    dirty_calls: list[dict] = []
    monkeypatch.setattr(
        camera_wave,
        "run_place_and_camera_wave",
        lambda project_dir, g, **kwargs: {"ok": False, "stamped": 0, "errors": ["boom"]},
    )
    monkeypatch.setattr(
        invalidation,
        "mark_dirty",
        lambda project_dir, **kwargs: dirty_calls.append(kwargs) or [],
    )

    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(
            run_reframe_media(
                inp=ReframeMediaInput(media_ref=_ref(), zoom_factor=2.0, mode="resolve"),
                project_dir=tmp_path,
                graph=graph,
            )
        )

    assert dirty_calls == []


# ── path B: mechanical crop / outpaint fallback ───────────────────────────


def test_zoom_crop_fallback_writes_versioned_sibling(tmp_path: Path) -> None:
    source = tmp_path / "frames" / "composed" / "frame_1_gen.png"
    source.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (800, 400), "white").save(source)

    result = asyncio.run(
        run_reframe_media(
            inp=ReframeMediaInput(media_ref=_ref(), zoom_factor=2.0),
            project_dir=tmp_path,
            graph=None,
        )
    )

    assert result.path_used == "crop"
    assert result.output_rel_path != _ref().rel_path
    output = tmp_path / result.output_rel_path
    assert output.exists() and source.exists()  # additive, never overwrite
    with Image.open(output) as image:
        assert (image.width, image.height) == (400, 200)


def test_widening_falls_back_to_outpaint_with_the_preset_prompt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = tmp_path / "frames" / "composed" / "frame_1_gen.png"
    source.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (400, 400), "white").save(source)

    import pipeline.agent.skills.media_tools.edit_media as edit_media
    from pipeline.agent.skills.media_tools._schema import EditMediaResult

    captured: list = []

    async def fake_edit(*, inp, project_dir, sidecar_url=None, http_client=None):
        captured.append(inp)
        return EditMediaResult(
            media_ref=inp.media_ref,
            artifact_id="artifact_1",
            output_rel_path=inp.output_rel_path or "frames/composed/out.png",
            prediction_id="pred_1",
            model="nano-banana",
        )

    monkeypatch.setattr(edit_media, "run_edit_media", fake_edit)

    result = asyncio.run(
        run_reframe_media(
            inp=ReframeMediaInput(media_ref=_ref(), target_aspect="16:9", mode="auto"),
            project_dir=tmp_path,
            graph=None,
        )
    )

    assert result.path_used == "outpaint"
    assert result.prediction_id == "pred_1"
    assert captured and captured[0].size == "landscape_16_9"
    assert captured[0].user_prompt == (
        "Extend the scene naturally beyond the current borders; "
        "do not alter existing content."
    )


def test_zoom_out_video_without_aspect_is_rejected(tmp_path: Path) -> None:
    source = tmp_path / "video" / "clips" / "frame_1.mp4"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"mp4")
    video_ref = MediaRef(
        project_id="project_1",
        media_id="frame:frame_1",
        kind="video",
        rel_path="video/clips/frame_1.mp4",
    )

    with pytest.raises(ValueError, match="image media only"):
        asyncio.run(
            run_reframe_media(
                inp=ReframeMediaInput(media_ref=video_ref, zoom_factor=0.5),
                project_dir=tmp_path,
                graph=None,
            )
        )


def test_missing_source_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        asyncio.run(
            run_reframe_media(
                inp=ReframeMediaInput(media_ref=_ref(), zoom_factor=2.0, mode="crop"),
                project_dir=tmp_path,
                graph=None,
            )
        )
