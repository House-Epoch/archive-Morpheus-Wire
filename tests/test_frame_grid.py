from pathlib import Path

import pytest
from PIL import Image

from pipeline.frame_grid import FrameGridError, build_beat_grid_packet, slice_beat_grid


def _six_packets(previs: str = "frames/grounding/f_001_camview.png"):
    return [
        (f"f_{i:03d}", {"prompt": f"shot {i}", "reference_images": [previs]})
        for i in range(1, 7)
    ]


def test_grid_packet_requires_and_retains_native_previs() -> None:
    packet = build_beat_grid_packet("beat_1", _six_packets())
    assert packet["grid_columns"] == 3
    assert packet["grid_rows"] == 3
    assert packet["native_previs_references"] == ["frames/grounding/f_001_camview.png"]
    assert "3x3" in packet["prompt"]
    assert "Panels 7-9" in packet["prompt"]


def test_grid_packet_rejects_non_six_frame_beats() -> None:
    with pytest.raises(FrameGridError, match="exactly 6 frame packets"):
        build_beat_grid_packet(
            "beat_1",
            [("f_001", {"prompt": "wide", "reference_images": ["frames/grounding/f_001_camview.png"]})],
        )


def test_slice_grid_writes_authored_frames_and_alternates(tmp_path: Path) -> None:
    grid = tmp_path / "frames" / "grids" / "beat_1_4k_grid.png"
    grid.parent.mkdir(parents=True)
    Image.new("RGB", (300, 300), "white").save(grid)

    outputs = slice_beat_grid(grid, beat_id="beat_1", frame_ids=["f_001", "f_002"], project_dir=tmp_path)

    assert set(outputs) == {"f_001", "f_002"}
    assert all((tmp_path / rel).exists() for rel in outputs.values())
    assert len(list((tmp_path / "frames" / "alternates" / "beat_1").glob("*.png"))) == 7
    assert (tmp_path / "frames" / "grids" / "beat_1.json").exists()
