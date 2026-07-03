from __future__ import annotations

from types import SimpleNamespace

from pipeline.node_declaration_checks import (
    graph_node_declaration_gaps,
    heal_graph_node_declarations,
    non_base_cast_state_tags,
)
from pipeline.phase3_simplified_contract import (
    manifest_language_frame_count,
    phase_3_simplified_contract_gaps,
    phase_3_structural_contract_gaps,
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
                cast_visible=[object()],
                cast_ids=["cast_a"],
            )
        },
        beats={"scene_01": object()},
        frame_prompt_nodes={"f_001": object()},
        beat_prompt_nodes={"scene_01": object()},
    )

    assert phase_3_simplified_contract_gaps(tmp_path, graph) == []


def test_phase_3_simplified_contract_blocks_incomplete_node_declarations(tmp_path) -> None:
    graph = SimpleNamespace(
        frames={
            "f_001": SimpleNamespace(
                shot_description="shot",
                background_visual_description="background",
                cast_visible=[object()],
                cast_ids=["cast_a"],
                location_id="loc_a",
            )
        },
        beats={"scene_01": object()},
        frame_prompt_nodes={"f_001": object()},
        beat_prompt_nodes={"scene_01": object()},
        cast={
            "cast_a": SimpleNamespace(
                state_variants={"base": SimpleNamespace(state_tag="base")},
                age_variants={},
            )
        },
        locations={"loc_a": object()},
        sublocations={},
    )

    gaps = phase_3_simplified_contract_gaps(tmp_path, graph)

    assert any("cast member(s) declare only base/no non-base state" in gap for gap in gaps)
    assert any("location(s) declare no sublocations" in gap for gap in gaps)


def _base_only_cast_graph() -> SimpleNamespace:
    return SimpleNamespace(
        frames={
            "f_001": SimpleNamespace(
                shot_description="shot",
                background_visual_description="background",
                cast_visible=[object()],
                cast_ids=["cast_a"],
                location_id="loc_a",
            )
        },
        beats={"scene_01": object()},
        frame_prompt_nodes={"f_001": object()},
        beat_prompt_nodes={"scene_01": object()},
        cast={
            "cast_a": SimpleNamespace(
                state_variants={"base": SimpleNamespace(state_tag="base")},
                age_variants={},
            )
        },
        locations={"loc_a": object()},
        sublocations={},
    )


def test_heal_synthesizes_non_base_state_for_base_only_cast() -> None:
    graph = _base_only_cast_graph()
    cast = graph.cast["cast_a"]
    assert non_base_cast_state_tags(cast) == set()  # the gap exists

    actions = heal_graph_node_declarations(graph)

    assert actions and "cast_a" in actions[0]
    # The mandatory minimum is now met: exactly one synthesized non-base state.
    assert non_base_cast_state_tags(cast) == {"neutral"}
    synthesized = cast.state_variants["neutral"]
    assert synthesized.state_tag == "neutral"
    assert synthesized.derived_from == "base"
    # The cast-non-base gap no longer appears after healing.
    assert not any(
        "declare only base/no non-base state" in gap
        for gap in graph_node_declaration_gaps(graph)
    )


def test_heal_is_idempotent_and_leaves_satisfied_cast_untouched() -> None:
    graph = _base_only_cast_graph()
    heal_graph_node_declarations(graph)
    # Second pass heals nothing (already satisfied) and does not duplicate.
    assert heal_graph_node_declarations(graph) == []
    assert non_base_cast_state_tags(graph.cast["cast_a"]) == {"neutral"}


def test_structural_gaps_exclude_declaration_completeness(tmp_path) -> None:
    # A structurally-valid graph whose ONLY problems are declaration-completeness
    # (cast-only-base, no sublocations) has NO structural gaps — so the contract
    # must not hard-stop — while the combined surface still surfaces them.
    graph = _base_only_cast_graph()

    assert phase_3_structural_contract_gaps(tmp_path, graph) == []
    combined = phase_3_simplified_contract_gaps(tmp_path, graph)
    assert any("declare only base/no non-base state" in gap for gap in combined)


def test_structural_gaps_still_catch_legacy_shape(tmp_path) -> None:
    legacy_graph = SimpleNamespace(
        frames={"f_001": SimpleNamespace(shot_description="", cast_visible=[], cast_ids=[])},
        beats={},
        frame_prompt_nodes={},
        beat_prompt_nodes={},
    )
    structural = phase_3_structural_contract_gaps(tmp_path, legacy_graph)
    assert "graph.beats is empty" in structural
    assert "all frames have empty cast_visible/cast_ids" in structural
