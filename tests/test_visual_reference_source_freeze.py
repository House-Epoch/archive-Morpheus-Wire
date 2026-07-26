"""Phase 0 must not read visual-reference images as narrative text.

Regression cover for the Interknotted stall: onboarding appends every
operator-supplied visual-reference image to ``onboarding_config.json:sourceFiles``
(``core.visual_references.apply_visual_references_to_onboarding``), and phase 0
then handed every declaration to ``read_source_document_text``.  A ``.png``
declaration blew up with ``UnicodeDecodeError: 'utf-8' codec can't decode byte
0x89 in position 0`` before phase 1 ran, so the atom-outline job exited 1 and the
project stayed at ``generating_assets`` forever.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.visual_references import apply_visual_references_to_onboarding
from pipeline.ensemble.runner import EnsemblePipeline, _declared_text_sources
from pipeline.source_normalization import (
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


def test_read_source_document_text_names_the_binary_file(tmp_path: Path) -> None:
    """The old failure was a bare UnicodeDecodeError with only a byte offset."""
    png = _write_png(tmp_path / "source_files" / "hero_ref.png")

    with pytest.raises(ValueError) as excinfo:
        read_source_document_text(png)

    message = str(excinfo.value)
    assert "hero_ref.png" in message
    assert "binary media" in message
    assert not isinstance(excinfo.value, UnicodeDecodeError)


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


def test_onboarding_declares_images_alongside_story_documents(tmp_path: Path) -> None:
    """Link 1: this is why phase 0 ever saw a PNG. Guards the real coupling."""
    project = tmp_path / "project"
    _write_png(project / "source_files" / "hero_ref.png")
    (project / "source_files" / "story.md").write_text("A story.\n", encoding="utf-8")

    onboarding: dict = {"sourceFiles": ["source_files/story.md"]}
    apply_visual_references_to_onboarding(
        project,
        onboarding,
        [{"path": "source_files/hero_ref.png", "label": "Hero", "type": "cast"}],
    )

    declared = onboarding["sourceFiles"]
    assert "source_files/hero_ref.png" in declared, (
        "visual reference images are expected to ride in sourceFiles -- "
        "if this changes, the phase 0 filter may no longer be needed"
    )
    # ...and the phase 0 narrowing drops exactly the image.
    text_sources = _declared_text_sources(onboarding)
    assert "source_files/hero_ref.png" not in text_sources
    assert "source_files/story.md" in text_sources
    # The generated markdown index is text and stays a readable source.
    assert "source_files/visual_references.md" in text_sources


def test_declared_text_sources_drops_binary_and_blank_entries() -> None:
    config = {
        "sourceFiles": [
            "source_files/story.md",
            "source_files/ref.png",
            "source_files/clip.mp4",
            "   ",
            "source_files\\notes.txt",
        ]
    }
    assert _declared_text_sources(config) == [
        "source_files/story.md",
        "source_files/notes.txt",
    ]


def test_declared_text_sources_tolerates_missing_and_malformed() -> None:
    assert _declared_text_sources({}) == []
    assert _declared_text_sources({"sourceFiles": None}) == []
    assert _declared_text_sources({"sourceFiles": "source_files/story.md"}) == []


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


def test_phase0_freeze_survives_a_declared_visual_reference_image(tmp_path: Path) -> None:
    """The Interknotted stall itself: phase 0 used to die here with 0x89."""
    project = _seed_project(
        tmp_path,
        source_files=["source_files/pitch.md", "source_files/hero_ref.png"],
    )

    EnsemblePipeline(project).phase0_freeze_sources()

    freeze = json.loads(
        (project / "source_files" / "source_freeze.v1.json").read_text(encoding="utf-8")
    )
    frozen_paths = [item["sourcePath"] for item in freeze["sources"]]
    assert frozen_paths == ["source_files/pitch.md"]


def test_resume_matches_the_filtered_freeze_set(tmp_path: Path) -> None:
    """Resume compares the frozen set against the declaration -- they must agree.

    Narrowing only the freeze side would leave ``load_existing`` raising
    "frozen source set differs from onboarding declaration" on every resume of a
    project that has visual references.
    """
    project = _seed_project(
        tmp_path,
        source_files=["source_files/pitch.md", "source_files/hero_ref.png"],
    )
    EnsemblePipeline(project).phase0_freeze_sources()

    resumed = EnsemblePipeline(project)
    resumed.load_existing()

    assert [source.name for source in resumed.sources.values()] == ["pitch.md"]


def test_phase0_freeze_rejects_an_image_only_declaration(tmp_path: Path) -> None:
    project = _seed_project(tmp_path, source_files=["source_files/hero_ref.png"])

    with pytest.raises(ValueError, match="no readable narrative source"):
        EnsemblePipeline(project).phase0_freeze_sources()
