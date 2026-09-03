"""Phase 0 must not read declared binary sources as narrative text.

Regression cover for the Interknotted stall: onboarding appends every
operator-supplied visual-reference image to ``onboarding_config.json:sourceFiles``
(``core.visual_references.apply_visual_references_to_onboarding``), and
``web/routes/concept.py`` appends every upload before it checks whether the file
is an image.  Phase 0 then handed every declaration to
``read_source_document_text``.  A ``.png`` declaration blew up with
``UnicodeDecodeError: 'utf-8' codec can't decode byte 0x89 in position 0`` before
phase 1 ran, so the atom-outline job exited 1 and the project stayed at
``generating_assets`` forever.

PR #236 fixed the ``.png`` case by normalizing ``IMAGE_SUFFIXES`` to empty text.
These tests hold that line and extend it: every other binary an upload can
produce (``.heic`` off a phone, ``.avif``, ``.mp4``, ``.zip``) took the identical
route into the decode, and an all-binary declaration should say so plainly
rather than freeze an empty project.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.visual_references import IMAGE_SUFFIXES, apply_visual_references_to_onboarding
from pipeline.source_normalization import (
    NON_TEXT_SOURCE_SUFFIXES,
    is_text_source_document,
    read_source_document_text,
)


# 8-byte PNG signature: the 0x89 first byte is what surfaced in production.
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _write_png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(PNG_BYTES)
    return path


def test_png_is_not_a_text_source_document() -> None:
    assert is_text_source_document("source_files/story.md") is True
    assert is_text_source_document("source_files/notes.pdf") is True
    assert is_text_source_document("source_files/ref.png") is False
    assert is_text_source_document("source_files/REF.PNG") is False
    assert is_text_source_document("source_files/ref.webp") is False


def test_other_binary_uploads_are_also_excluded() -> None:
    """Uploads are appended to sourceFiles before any image check, so the
    denylist has to cover more than the visual-reference image suffixes."""
    for name in ("ref.avif", "ref.heic", "shot.mov", "bundle.zip", "opaque.bin"):
        assert is_text_source_document(f"source_files/{name}") is False, name


def test_extensionless_and_unusual_text_sources_stay_readable() -> None:
    """A denylist, not a text allowlist: an odd suffix is still a valid story doc."""
    assert is_text_source_document("source_files/README") is True
    assert is_text_source_document("source_files/outline.fountain") is True


def test_binary_sources_normalize_to_empty_text(tmp_path: Path) -> None:
    """Binary declarations carry no narrative text; they must not decode."""
    for name in ("hero_ref.png", "hero_ref.heic", "clip.mp4", "bundle.zip"):
        path = _write_png(tmp_path / "source_files" / name)
        assert read_source_document_text(path) == "", name


def test_image_suffixes_are_a_subset_of_the_denylist() -> None:
    """Guards against the two lists drifting apart.

    `read_source_document_text` previously keyed off
    `core.visual_references.IMAGE_SUFFIXES`; the denylist widened it because
    `web/routes/concept.py` appends every upload to sourceFiles before checking
    whether it is an image. Anything IMAGE_SUFFIXES accepts must stay covered.
    """
    assert IMAGE_SUFFIXES <= set(NON_TEXT_SOURCE_SUFFIXES)


def test_read_source_document_text_reports_undecodable_text_file(tmp_path: Path) -> None:
    """A suffix outside the denylist that is not valid UTF-8 still names the file.

    The denylist cannot know every binary format, so the decode fallback must
    also fail with the filename rather than a bare byte offset.
    """
    blob = tmp_path / "source_files" / "story.fountain"
    blob.parent.mkdir(parents=True, exist_ok=True)
    blob.write_bytes(b"\x89\xff\xfe")

    with pytest.raises(ValueError) as excinfo:
        read_source_document_text(blob)

    message = str(excinfo.value)
    assert "story.fountain" in message
    assert "0x89" in message


def _seed_project(tmp_path: Path, *, source_files: list[str]) -> Path:
    project = tmp_path / "project"
    source_dir = project / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "pitch.md").write_text(
        "A lantern keeper counts the ships that never come back.\n", encoding="utf-8"
    )
    _write_png(source_dir / "hero_ref.png")
    (source_dir / "onboarding_config.json").write_text(
        json.dumps(
            {
                "projectName": "Interknotted Regression",
                "projectId": "project_interknotted_regression",
                "creativeFreedom": "strict",
                "projectScope": "film",
                "frameBudget": "auto",
                "mediaStyle": "live_clear",
                "mediaStylePrefix": "cinematic live action",
                "storyEngine": "ensemble",
                "aspectRatio": "16:9",
                "sourceFiles": source_files,
            }
        ),
        encoding="utf-8",
    )
    return project


