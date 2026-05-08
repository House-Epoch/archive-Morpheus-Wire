from __future__ import annotations

from pathlib import Path

from PIL import Image

import run_pipeline
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph
from workers.supabase_pipeline_worker import JobProgressState


def _write_frame(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (640, 360), (30, 60, 90))
    pixels = image.load()
    for x in range(0, 640, 8):
        for y in range(0, 360, 8):
            pixels[x, y] = ((x * 3) % 255, (y * 5) % 255, (x + y) % 255)
    image.save(path, format="PNG")


def test_selects_previous_same_location_frame_as_ladder_reference(tmp_path: Path, monkeypatch) -> None:
    graph = build_live_smoke_graph(tmp_path)
    monkeypatch.setattr(run_pipeline, "PROJECT_DIR", tmp_path)

    f001_rel = "frames/composed/f_001_gen.png"
    _write_frame(tmp_path / f001_rel)

    selected = run_pipeline._select_frame_ladder_reference(
        graph,
        "f_002",
        {"f_001": f001_rel},
    )

    assert selected == ("f_001", f001_rel)


def test_apply_frame_continuity_ladder_promotes_previous_frame_to_primary_input() -> None:
    prompt_data = {
        "prompt": "Generate one final cinematic frame.",
        "storyboard_image": "frames/storyboards/grid_01/f_002.png",
        "reference_images": [
            "cast/composites/cast_nova_ref.png",
            "frames/composed/f_001_gen.png",
        ],
    }

    updated = run_pipeline._apply_frame_continuity_ladder(
        prompt_data,
        previous_frame_id="f_001",
        previous_rel="frames/composed/f_001_gen.png",
    )

    assert updated["storyboard_image"] == "frames/composed/f_001_gen.png"
    assert updated["reference_images"] == [
        "frames/storyboards/grid_01/f_002.png",
        "cast/composites/cast_nova_ref.png",
    ]
    assert "CONTINUITY LADDER" in updated["prompt"]
    assert "f_001" in updated["prompt"]


def test_existing_frame_image_reuse_requires_graph_owned_current_path(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    out_rel = "frames/composed/f_001_gen.png"
    out_path = tmp_path / out_rel
    _write_frame(out_path)

    graph.frames["f_001"].status = "pending"
    graph.frames["f_001"].composed_image_path = None

    assert run_pipeline._existing_frame_image_reuse_reason(graph, "f_001", out_rel, out_path) is None

    graph.frames["f_001"].status = "image_composed"
    graph.frames["f_001"].composed_image_path = out_rel

    assert run_pipeline._existing_frame_image_reuse_reason(graph, "f_001", out_rel, out_path)


def test_existing_frame_image_reuse_rejects_remake_and_path_mismatch(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    out_rel = "frames/composed/f_001_gen.png"
    out_path = tmp_path / out_rel
    _write_frame(out_path)

    graph.frames["f_001"].status = "image_composed"
    graph.frames["f_001"].composed_image_path = "frames/composed/old_f_001.png"
    assert run_pipeline._existing_frame_image_reuse_reason(graph, "f_001", out_rel, out_path) is None

    graph.frames["f_001"].composed_image_path = out_rel
    graph.frames["f_001"].remake = True
    assert run_pipeline._existing_frame_image_reuse_reason(graph, "f_001", out_rel, out_path) is None


def test_phase5_frame_checkpoint_requests_immediate_sync() -> None:
    state = JobProgressState(target_phase=5)

    state.apply_checkpoint(
        {
            "kind": "frame",
            "id": "f_001",
            "status": "succeeded",
            "path": "frames/composed/f_001_gen.png",
        }
    )

    assert state.sync_requested is True


def test_non_frame_checkpoint_does_not_request_immediate_sync() -> None:
    state = JobProgressState(target_phase=4)

    state.apply_checkpoint(
        {
            "kind": "cast",
            "id": "cast_nova",
            "status": "succeeded",
            "path": "cast/composites/cast_nova_ref.png",
        }
    )

    assert state.sync_requested is False
