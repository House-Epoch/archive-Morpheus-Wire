from __future__ import annotations

import pytest

from graph.runtime_state import mark_cast_asset, mark_frame_composed, mark_frame_video
from tests.live_smoke_graph import build_live_smoke_graph


def test_runtime_state_marks_only_canonical_graph_media_paths(tmp_path) -> None:
    graph = build_live_smoke_graph(tmp_path)

    mark_cast_asset(graph, "cast_nova", "cast/composites/cast_nova_ref.png")
    mark_frame_composed(graph, "f_002", "frames/composed/f_002_gen.png")
    mark_frame_video(graph, "f_002", "video/clips/f_002.mp4")

    assert graph.cast["cast_nova"].composite_path == "cast/composites/cast_nova_ref.png"
    assert graph.frames["f_002"].composed_image_path == "frames/composed/f_002_gen.png"
    assert graph.frames["f_002"].video_path == "video/clips/f_002.mp4"


def test_runtime_state_rejects_noncanonical_graph_media_path(tmp_path) -> None:
    graph = build_live_smoke_graph(tmp_path)

    with pytest.raises(ValueError, match="Non-canonical cast media path"):
        mark_cast_asset(graph, "cast_nova", "cast/wrong/cast_nova.png")
