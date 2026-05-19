from pathlib import Path

from media.image_tagger import _is_never_tag_path


def test_group_reference_sheets_are_not_tagged(tmp_path: Path) -> None:
    group_ref = tmp_path / "cast" / "composites" / "group_refs" / "f_001_group_abc.png"

    assert _is_never_tag_path(tmp_path, group_ref)


def test_cast_composites_remain_taggable(tmp_path: Path) -> None:
    cast_ref = tmp_path / "cast" / "composites" / "cast_mei_ref.png"

    assert not _is_never_tag_path(tmp_path, cast_ref)
