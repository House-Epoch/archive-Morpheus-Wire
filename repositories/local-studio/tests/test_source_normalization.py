from __future__ import annotations

import pytest

from pipeline.source_normalization import (
    NormalizedSource,
    normalize_source_text,
    persist_normalized_source,
)


def test_normalization_is_unicode_lf_and_fixed_grid() -> None:
    value = "Cafe\u0301\r\n\tHello  \rLast"
    normalized = normalize_source_text(value)
    assert normalized == "Caf\u00e9\n    Hello\nLast"


def test_span_round_trip_uses_stable_line_column_coordinates() -> None:
    source = NormalizedSource.create("story", "First\r\n\tSecond line\nThird")
    span = source.locate("Second line")
    assert span.start.line == 2
    assert span.start.column == 5
    assert span.end.line == 2
    assert source.resolve(span) == "Second line"
    assert source.reference(normalized_path="source_files/story.normalized.txt").normalized_sha256


def test_span_rejects_document_and_hash_drift() -> None:
    first = NormalizedSource.create("story", "One two")
    second = NormalizedSource.create("story", "One three")
    with pytest.raises(ValueError, match="hash mismatch"):
        second.resolve(first.locate("two"))


def test_persisted_source_index_is_content_addressed_and_repeatable(tmp_path) -> None:
    project = tmp_path / "project"
    source = project / "source_files" / "story.md"
    source.parent.mkdir(parents=True)
    source.write_bytes(b"One\r\n\tTwo")

    first = persist_normalized_source(project, source, source.read_text(encoding="utf-8"))
    second = persist_normalized_source(project, source, source.read_text(encoding="utf-8"))

    assert first == second
    normalized = project / first["normalized_path"]
    assert normalized.read_text(encoding="utf-8") == "One\n    Two"
    assert (project / "source_files" / "source_index.json").is_file()


def test_image_sources_normalize_to_empty_text_not_a_decode_error():
    """A declared image source must not be decoded as UTF-8.

    SUPPORTED_SOURCE_SUFFIXES accepts .png/.jpg/.jpeg/.webp as story-atom intake
    (visual reference), and pipeline/ensemble/runner.py calls
    read_source_document_text on every declared source with no image guard. A
    real project died at stage 1 on 2026-07-26 with
    "UnicodeDecodeError: 'utf-8' codec can't decode byte 0x89 in position 0" --
    0x89 being the leading byte of the PNG magic number.
    """
    import tempfile
    from pathlib import Path as _Path

    from pipeline.source_normalization import read_source_document_text

    png_magic = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    with tempfile.TemporaryDirectory() as tmp:
        for name, payload in (
            ("cover.png", png_magic),
            # Both JPEG spellings, and one uppercased, since the guard compares
            # against a lowercased suffix.
            ("still.JPG", b"\xff\xd8\xff\xe0" + b"\x00" * 16),
            ("plate.jpeg", b"\xff\xd8\xff\xe0" + b"\x00" * 16),
            ("art.webp", b"RIFF\x00\x00\x00\x00WEBP"),
        ):
            path = _Path(tmp) / name
            path.write_bytes(payload)
            assert read_source_document_text(path) == "", name

        # Text sources still read normally.
        text_path = _Path(tmp) / "story.txt"
        text_path.write_text("A pitch.", encoding="utf-8")
        assert read_source_document_text(text_path) == "A pitch."
