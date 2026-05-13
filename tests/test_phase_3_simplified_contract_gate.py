from __future__ import annotations

from types import SimpleNamespace

from pipeline import legacy_runner as run_pipeline
from pipeline.phase3_simplified_contract import (
    manifest_language_frame_count,
    phase_3_simplified_contract_gaps,
)


def test_phase_3_simplified_contract_detects_legacy_shaped_graph(tmp_path) -> None:
    manifest_dir = tmp_path / "creative_output"
    manifest_dir.mkdir(parents=True)
    (manifest_dir / "manifest.md").write_text(
        "\n".join(
            [
                "///Beats",
                "/:id=scene_01",
                "//:Frames",
                "/:id=frame_001",
                "//:Frames",
                "/:id=frame_002",
            ]
        ),
        encoding="utf-8",
    )
    legacy_graph = SimpleNamespace(
        frames={
            "f_001": SimpleNamespace(
                shot_description="",
                background_visual_description="",
                lighting="",
                emotion="",
                cast_visible=[],
                cast_ids=[],
            )
        },
        beats={},
        frame_prompt_nodes={},
        beat_prompt_nodes={},
    )

    gaps = phase_3_simplified_contract_gaps(tmp_path, legacy_graph)

    assert manifest_language_frame_count(tmp_path) == 2
    assert run_pipeline._phase_3_simplified_contract_gaps(tmp_path, legacy_graph) == gaps
    assert "manifest.md declares 2 //:Frames block(s) but graph has 1 frame(s)" in gaps
    assert "graph.beats is empty" in gaps
    assert "graph.frame_prompt_nodes is empty" in gaps
    assert "all frames have empty cast_visible/cast_ids" in gaps


def test_phase_3_simplified_contract_accepts_populated_graph(tmp_path) -> None:
    manifest_dir = tmp_path / "creative_output"
    manifest_dir.mkdir(parents=True)
    (manifest_dir / "manifest.md").write_text("//:Frames\n/:id=frame_001\n", encoding="utf-8")
    graph = SimpleNamespace(
        frames={
            "f_001": SimpleNamespace(
                shot_description="shot",
                background_visual_description="background",
                lighting="lighting",
                emotion="emotion",
                cast_visible=[object()],
                cast_ids=["cast_a"],
            )
        },
        beats={"scene_01": object()},
        frame_prompt_nodes={"f_001": object()},
        beat_prompt_nodes={"scene_01": object()},
    )

    assert phase_3_simplified_contract_gaps(tmp_path, graph) == []
    assert run_pipeline._phase_3_simplified_contract_gaps(tmp_path, graph) == []
