from pathlib import Path

import media_mirror
from media_paths import (
    cast_composite_candidates,
    cast_variant_path,
    entity_descriptor_from_relative_path,
    entity_image_candidates,
    frame_id_from_frame_image_path,
    frame_image_candidates,
    frame_video_candidates,
    frame_video_path_for_storage,
    graph_collection_for_asset_kind,
    reference_category_for_path,
    relative_media_path_candidates,
    storage_kind_for_relative_path,
    validate_graph_media_path,
)


def test_cast_variant_paths_are_canonical_media() -> None:
    assert cast_variant_path("cast_nova", "Wet / exhausted") == "cast/variants/cast_nova_wet_exhausted.png"
    assert storage_kind_for_relative_path("cast/variants/cast_nova_wet.png") == "cast"


def test_cast_signed_url_candidates_include_variants() -> None:
    candidates = relative_media_path_candidates("cast", "cast_nova_wet.png")

    assert "cast/composites/cast_nova_wet.png" in candidates
    assert "cast/composites/cast_nova_wet_ref.png" in candidates
    assert "cast/variants/cast_nova_wet.png" in candidates


def test_local_media_path_resolves_existing_cast_variant(tmp_path: Path) -> None:
    project_dir = tmp_path / "project"
    variant = project_dir / "cast" / "variants" / "cast_nova_wet.png"
    variant.parent.mkdir(parents=True)
    variant.write_bytes(b"png")

    assert media_mirror.local_media_path(project_dir, "cast", "cast_nova_wet.png") == variant.resolve()


def test_web_scaffold_includes_phase_one_outline_artifacts() -> None:
    assert media_mirror._is_scaffold_rel_path("bible/bible_summary.json")
    assert media_mirror._is_scaffold_rel_path("bible/bible_cast.json")
    assert media_mirror._is_scaffold_rel_path("scene_packs/manifest.json")
    assert media_mirror._is_scaffold_rel_path("scene_packs/scene_01/scene_contract.json")


def test_validate_graph_media_path_accepts_canonical_and_absolute_paths(tmp_path: Path) -> None:
    rel = "frames/composed/f_001_gen.png"
    absolute = tmp_path / rel

    assert validate_graph_media_path("frame_image", "f_001", rel) == rel
    assert validate_graph_media_path("frame_image", "f_001", absolute) == rel


def test_validate_graph_media_path_rejects_wrong_layout() -> None:
    try:
        validate_graph_media_path("cast", "cast_nova", "cast/wrong/cast_nova.png")
    except ValueError as exc:
        assert "Non-canonical cast media path" in str(exc)
    else:
        raise AssertionError("expected wrong cast path to be rejected")


def test_canonical_candidate_helpers_carry_legacy_fallbacks() -> None:
    assert cast_composite_candidates("cast_nova") == [
        "cast/composites/cast_nova_ref.png",
        "cast/composites/cast_nova_ref.jpg",
        "cast/composites/cast_nova.png",
        "cast/composites/cast_nova.jpg",
    ]
    assert frame_image_candidates("f_001") == [
        "frames/composed/f_001_gen.png",
        "frames/composed/f_001.png",
        "frames/composed/f_001_gen.*",
        "frames/composed/f_001.*",
    ]
    assert frame_video_candidates("f_001") == [
        "video/clips/f_001.mp4",
        "video/clips/f_001.mov",
        "video/clips/f_001.webm",
        "video/clips/f_001.*",
    ]


def test_entity_candidates_and_frame_id_parsing_are_registry_backed() -> None:
    assert entity_image_candidates("location", "loc_roof") == [
        "locations/primary/loc_roof.png",
        "locations/primary/loc_roof.*",
    ]
    assert frame_id_from_frame_image_path("frames/composed/f_001_gen.png") == "f_001"
    assert frame_id_from_frame_image_path("frames/composed/f_001.png") == "f_001"
    assert frame_video_path_for_storage("f_001", "remote/video/clips/f_001.webm") == "video/clips/f_001.webm"


def test_reference_category_classifies_cast_variants() -> None:
    assert reference_category_for_path("/tmp/project/cast/variants/cast_nova_wet.png") == "cast"
    assert reference_category_for_path("/tmp/project/frames/composed/f_001_gen.png") == "previous"


def test_entity_descriptor_returns_canonical_asset_kind_and_id() -> None:
    """Single source of truth for graph-write parsing. Used by both
    `_overlay_asset_index_onto_local_graph` (server.py) and
    `_patch_*_storage_path` (supabase_persistence.py) — drift between
    those two regex sets was the original cause of the Phase 3
    references-loop, so this test pins the contract."""
    assert entity_descriptor_from_relative_path("cast/composites/cast_julie_ref.png") == ("cast_asset", "cast_julie")
    # Cast composites without the `_ref` decoration still resolve.
    assert entity_descriptor_from_relative_path("cast/composites/cast_julie.png") == ("cast_asset", "cast_julie")
    assert entity_descriptor_from_relative_path("locations/primary/loc_field.png") == ("location_asset", "loc_field")
    assert entity_descriptor_from_relative_path("props/generated/prop_football.png") == ("prop_asset", "prop_football")
    assert entity_descriptor_from_relative_path("frames/composed/f_001_gen.png") == ("frame_image", "f_001")
    # Frame images without the `_gen` decoration still resolve.
    assert entity_descriptor_from_relative_path("frames/composed/f_001.png") == ("frame_image", "f_001")
    assert entity_descriptor_from_relative_path("video/clips/f_001.mp4") == ("video_clip", "f_001")
    # Mirrorable suffix gate keeps non-media paths out.
    assert entity_descriptor_from_relative_path("cast/composites/cast_julie.json") is None
    # Non-asset paths resolve to None.
    assert entity_descriptor_from_relative_path("source_files/pitch.md") is None
    assert entity_descriptor_from_relative_path("graph/narrative_graph.json") is None
    assert entity_descriptor_from_relative_path("video/export/project_final.mp4") is None
    # Empty / malformed input.
    assert entity_descriptor_from_relative_path("") is None
    assert entity_descriptor_from_relative_path("   ") is None


def test_graph_collection_for_asset_kind_covers_indexed_kinds() -> None:
    assert graph_collection_for_asset_kind("cast_asset") == "cast"
    assert graph_collection_for_asset_kind("location_asset") == "locations"
    assert graph_collection_for_asset_kind("prop_asset") == "props"
    assert graph_collection_for_asset_kind("frame_image") == "frames"
    # Video clip patches the SAME frame node — the caller switches to
    # `video_storage_*` fields based on the asset_kind, not a separate
    # graph collection.
    assert graph_collection_for_asset_kind("video_clip") == "frames"
    # Asset kinds without graph nodes return None (covers, exports, etc.)
    assert graph_collection_for_asset_kind("video_export") is None
    assert graph_collection_for_asset_kind("report_artifact") is None
    assert graph_collection_for_asset_kind("") is None
