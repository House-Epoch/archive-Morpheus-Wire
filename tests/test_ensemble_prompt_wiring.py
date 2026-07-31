from __future__ import annotations

import pytest

from pipeline.ensemble.contracts import AgentQualityReport
from pipeline.ensemble.prompt_stack import (
    ROLE_CONTRACTS,
    ROLE_SEMANTICS,
    assemble_prompt_stack,
    read_prompt_module,
)


@pytest.mark.parametrize("role", tuple(ROLE_CONTRACTS))
@pytest.mark.parametrize("scope", ("film", "comic", "trailer"))
def test_each_named_role_assembles_its_own_scope_and_directive(role: str, scope: str) -> None:
    stack = assemble_prompt_stack(
        role,
        scope=scope,
        creativity="strict",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )
    role_path, directive_path, contract_name = ROLE_CONTRACTS[role]
    semantic_path = ROLE_SEMANTICS[role]

    assert role_path in stack.source_paths
    assert stack.role_path == role_path
    assert stack.directive_path == directive_path
    assert semantic_path in stack.source_paths
    assert stack.contract_name == contract_name
    assert stack.directive == read_prompt_module(directive_path)
    assert read_prompt_module(role_path) in stack.system_prompt
    assert read_prompt_module(directive_path) not in stack.system_prompt
    assert stack.context_preamble.startswith("MODULE F")
    assert "MODULE D" in stack.system_prompt
    assert "MODULE H - ROLE QUALITY CONTRACT" in stack.system_prompt
    assert "coverage" in stack.schema["required"]
    assert "logic_checks" in stack.schema["required"]
    assert scope in stack.system_prompt.lower()


def test_each_role_semantics_module_names_its_contract_fields() -> None:
    expected_fields = {
        "world": ("world", "locations", "assumptions", "missing_dependencies"),
        "story": ("synopsis", "key_events", "narratives", "assumptions", "missing_dependencies"),
        "scene": ("scenes", "events", "dialogue", "narrative"),
        "cast": ("cast", "genotype", "phenotype", "states"),
        "prop": ("props", "appearance", "function", "states"),
        "spatial": ("locations_3d", "build_source", "prop_placements", "camera_anchors"),
        "beat": ("scene_id", "beats", "initial_action", "resolving_action", "world_graph", "act.lines"),
        "frame_validator": ("valid", "errors", "warnings"),
        "trailer_cut": ("source_project", "slots", "withheld", "dialogue_ids"),
        "page_batch": ("scene_id", "pages", "dialogue_map", "onomatopoeia_cues"),
    }

    for role, fields in expected_fields.items():
        text = read_prompt_module(ROLE_SEMANTICS[role])
        for field in fields:
            assert field in text, f"{role} semantic module omits {field}"


def test_prompt_stack_matches_mindmap_assembly_order() -> None:
    stack = assemble_prompt_stack(
        "story",
        scope="film",
        creativity="strict",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )

    positions = [
        stack.system_prompt.index("FILM COVERAGE POLICY"),
        stack.system_prompt.index("MODULE ROLE - STORY"),
        stack.system_prompt.index("FIDELITY MODE: STRICT"),
        stack.system_prompt.index("OPERATING RULES - NON-NEGOTIABLE"),
        stack.system_prompt.index("MODULE D1"),
        stack.system_prompt.index("MODULE H - ROLE QUALITY CONTRACT"),
        stack.system_prompt.index("MODULE D — RESPONSE CONTRACT"),
        stack.system_prompt.index("STYLE TOKEN"),
    ]
    assert positions == sorted(positions)
    assert stack.source_paths[:7] == (
        "shared/A_scope/film.md",
        "roles/story.md",
        "shared/B_fidelity/strict.md",
        "shared/C_rationality.md",
        "shared/D_schema_semantics/story.md",
        "shared/H_role_quality.md",
        "shared/E_style.md",
    )


def test_role_module_changes_invalidate_prompt_stack_hash() -> None:
    first = assemble_prompt_stack(
        "scene",
        scope="film",
        creativity="balanced",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )
    assert first.role_path == "roles/scene.md"
    assert first.role_path in first.source_hashes
    assert first.directive_path in first.source_hashes


def test_spatial_stack_ends_with_executable_build_syntax_reference() -> None:
    stack = assemble_prompt_stack(
        "spatial",
        scope="film",
        creativity="strict",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )

    assert stack.source_paths[-2:] == (
        "spatial3d/BUILD_AGENT.prompt.txt",
        "spatial3d/BUILD.prompt.txt",
    )
    assert stack.system_prompt.rstrip().endswith(
        read_prompt_module("spatial3d/BUILD.prompt.txt")
    )


def test_spatial_directive_defines_ordered_graph_and_story_inputs() -> None:
    directive = read_prompt_module("phase2/spatial_build.md")
    build_role = read_prompt_module("spatial3d/BUILD_AGENT.prompt.txt")
    for text in (directive, build_role):
        assert "world_location_props_graph.json" in text
        assert "story.json" in text
    assert "prop_placements.prop_id" in build_role


def test_quality_disclosures_reject_blank_entries() -> None:
    with pytest.raises(ValueError, match="quality disclosure entries"):
        AgentQualityReport(coverage=["   "], logic_checks=["references checked"])


def test_scope_prompt_policies_distinguish_complete_film_selective_trailer_and_comic_images() -> None:
    film = assemble_prompt_stack(
        "story",
        scope="film",
        creativity="balanced",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )
    trailer = assemble_prompt_stack(
        "trailer_cut",
        scope="trailer",
        creativity="balanced",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )
    comic = assemble_prompt_stack(
        "page_batch",
        scope="comic",
        creativity="balanced",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )

    assert "complete-production scope" in film.system_prompt
    assert "TRAILER COVERAGE POLICY" in trailer.system_prompt
    assert "selective by design" in trailer.system_prompt
    assert "image-first" in comic.system_prompt
    assert "video clips" in comic.system_prompt


def test_short_story_uses_film_ensemble_policy_after_story_atom_authoring() -> None:
    short_story = assemble_prompt_stack(
        "story",
        scope="short_story",
        creativity="balanced",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )

    assert "shared/A_scope/film.md" in short_story.source_paths
    assert "FILM COVERAGE POLICY" in short_story.system_prompt
