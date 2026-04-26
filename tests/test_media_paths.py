from pathlib import Path

import media_mirror
from media_paths import (
    cast_composite_candidates,
    cast_variant_path,
    entity_image_candidates,
    frame_id_from_frame_image_path,
    frame_image_candidates,
    frame_video_candidates,
    frame_video_path_for_storage,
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
