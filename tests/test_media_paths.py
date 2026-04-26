from pathlib import Path

import media_mirror
from media_paths import (
    cast_variant_path,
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
