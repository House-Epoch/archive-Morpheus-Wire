"""Story Atom vendor tree availability without a .git pointer (Docker images)."""

from __future__ import annotations

from pathlib import Path

from core.vendor_pins import (
    STORY_SUBMODULE,
    story_vendor_status,
    submodule_initialized,
)
from pipeline.storyatom.adapter import StoryAtomUnavailableError, SubprocessStoryAtomEngine


def test_submodule_initialized_accepts_package_tree_without_git(tmp_path: Path) -> None:
    vendor = tmp_path / STORY_SUBMODULE
    (vendor / "storyatom").mkdir(parents=True)
    (vendor / "storyatom" / "__init__.py").write_text("# package\n", encoding="utf-8")
    assert submodule_initialized(vendor) is True


def test_submodule_initialized_rejects_empty_dir(tmp_path: Path) -> None:
    vendor = tmp_path / STORY_SUBMODULE
    vendor.mkdir()
    assert submodule_initialized(vendor) is False


def test_story_vendor_status_reports_package_without_git(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_VENDORS_ROOT", str(tmp_path))
    vendor = tmp_path / STORY_SUBMODULE
    (vendor / "storyatom").mkdir(parents=True)
    (vendor / "storyatom" / "__init__.py").write_text("# package\n", encoding="utf-8")
    (vendor / "agent_prompts").mkdir()
    status = story_vendor_status(tmp_path)
    assert status["initialized"] is True
    assert status["packagePresent"] is True
    assert status["promptLibraryPresent"] is True
    assert status["head"] == ""


def test_storyatom_engine_vendor_dir_without_git(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_VENDORS_ROOT", str(tmp_path))
    vendor = tmp_path / STORY_SUBMODULE
    (vendor / "storyatom").mkdir(parents=True)
    (vendor / "storyatom" / "__init__.py").write_text("# package\n", encoding="utf-8")
    resolved = SubprocessStoryAtomEngine().vendor_dir()
    assert resolved == vendor.resolve()


def test_storyatom_engine_unavailable_when_package_missing(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_VENDORS_ROOT", str(tmp_path))
    (tmp_path / STORY_SUBMODULE).mkdir()
    engine = SubprocessStoryAtomEngine()
    try:
        engine.vendor_dir()
        assert False, "expected StoryAtomUnavailableError"
    except StoryAtomUnavailableError as exc:
        assert "not initialized" in str(exc)
