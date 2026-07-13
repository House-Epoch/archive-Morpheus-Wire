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
