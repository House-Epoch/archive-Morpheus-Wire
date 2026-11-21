"""Story Atom vendor tree availability without a .git pointer (Docker images)."""

from __future__ import annotations

from pathlib import Path

from core.vendor_pins import (
    STORY_SUBMODULE,
    story_vendor_status,
    submodule_initialized,
)
from pipeline.storyatom.adapter import StoryAtomUnavailableError, SubprocessStoryAtomEngine


def _vendor_package(tmp_path: Path) -> Path:
    vendor = tmp_path / STORY_SUBMODULE
    (vendor / "storyatom").mkdir(parents=True)
    (vendor / "storyatom" / "__init__.py").write_text("# package\n", encoding="utf-8")
    return vendor


_P2_PROMPT_RELPATHS = (
    "agent_prompts/agents/cast_agent/1_role.md",
    "agent_prompts/agents/cast_agent/2_emit.md",
    "agent_prompts/agents/cast_agent/3_thinking.md",
    "agent_prompts/shared_context/scope/comic.md",
    "agent_prompts/shared_context/scope/short_film.md",
    "agent_prompts/shared_context/scope/feature_length.md",
    "agent_prompts/shared_context/scope/trailer.md",
    "agent_prompts/shared_context/creative_freedom/strict.md",
    "agent_prompts/shared_context/creative_freedom/balanced.md",
    "agent_prompts/shared_context/creative_freedom/creative.md",
)


def _p2_prompt_tree(vendor: Path, *, omit: str | None = None) -> None:
    for rel in _P2_PROMPT_RELPATHS:
        if omit is not None and rel.endswith(omit):
            continue
        path = vendor / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# p2\n", encoding="utf-8")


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
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ATOM_DIR", str(tmp_path / STORY_SUBMODULE))
    vendor = _vendor_package(tmp_path)
    _p2_prompt_tree(vendor)
    status = story_vendor_status(tmp_path)
    assert status["initialized"] is True
    assert status["packagePresent"] is True
    assert status["promptLibraryPresent"] is True
    assert status["head"] == ""


def test_prompt_library_absent_when_agent_prompts_empty(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ATOM_DIR", str(tmp_path / STORY_SUBMODULE))
    vendor = _vendor_package(tmp_path)
    (vendor / "agent_prompts").mkdir()
    status = story_vendor_status(tmp_path)
    assert status["packagePresent"] is True
    assert status["promptLibraryPresent"] is False


def test_prompt_library_absent_on_old_roles_only_tree(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ATOM_DIR", str(tmp_path / STORY_SUBMODULE))
    vendor = _vendor_package(tmp_path)
    (vendor / "agent_prompts" / "roles").mkdir(parents=True)
    (vendor / "agent_prompts" / "roles" / "cast_agent.md").write_text("# old\n", encoding="utf-8")
    (vendor / "agent_prompts" / "scope").mkdir()
    (vendor / "agent_prompts" / "creative").mkdir()
    status = story_vendor_status(tmp_path)
    assert status["packagePresent"] is True
    assert status["promptLibraryPresent"] is False


def test_prompt_library_absent_on_dlgx_only_tree(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ATOM_DIR", str(tmp_path / STORY_SUBMODULE))
    vendor = _vendor_package(tmp_path)
    agents = vendor / "agent_prompts" / "agents" / "dlgx_agent"
    shared = vendor / "agent_prompts" / "shared_context"
    agents.mkdir(parents=True)
    shared.mkdir(parents=True)
    (agents / "1_role.md").write_text("# role\n", encoding="utf-8")
    status = story_vendor_status(tmp_path)
    assert status["promptLibraryPresent"] is False


def test_prompt_library_absent_when_shared_context_empty(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ATOM_DIR", str(tmp_path / STORY_SUBMODULE))
    vendor = _vendor_package(tmp_path)
    agents = vendor / "agent_prompts" / "agents" / "cast_agent"
    shared = vendor / "agent_prompts" / "shared_context"
    agents.mkdir(parents=True)
    shared.mkdir(parents=True)
    (agents / "1_role.md").write_text("# role\n", encoding="utf-8")
    (agents / "2_emit.md").write_text("# emit\n", encoding="utf-8")
    (agents / "3_thinking.md").write_text("# thinking\n", encoding="utf-8")
    status = story_vendor_status(tmp_path)
    assert status["promptLibraryPresent"] is False


def test_prompt_library_absent_when_trailer_missing(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ATOM_DIR", str(tmp_path / STORY_SUBMODULE))
    vendor = _vendor_package(tmp_path)
    _p2_prompt_tree(vendor, omit="trailer.md")
    status = story_vendor_status(tmp_path)
    assert status["promptLibraryPresent"] is False


def test_prompt_library_absent_when_2_emit_missing(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ATOM_DIR", str(tmp_path / STORY_SUBMODULE))
    vendor = _vendor_package(tmp_path)
    _p2_prompt_tree(vendor, omit="2_emit.md")
    status = story_vendor_status(tmp_path)
    assert status["promptLibraryPresent"] is False


def test_prompt_library_absent_when_3_thinking_missing(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ATOM_DIR", str(tmp_path / STORY_SUBMODULE))
    vendor = _vendor_package(tmp_path)
    _p2_prompt_tree(vendor, omit="3_thinking.md")
    status = story_vendor_status(tmp_path)
    assert status["promptLibraryPresent"] is False


def test_prompt_library_present_on_full_p2_tree(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ATOM_DIR", str(tmp_path / STORY_SUBMODULE))
    vendor = _vendor_package(tmp_path)
    _p2_prompt_tree(vendor)
    status = story_vendor_status(tmp_path)
    assert status["packagePresent"] is True
    assert status["promptLibraryPresent"] is True


def test_storyatom_engine_vendor_dir_without_git(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ATOM_DIR", str(tmp_path / STORY_SUBMODULE))
    vendor = tmp_path / STORY_SUBMODULE
    (vendor / "storyatom").mkdir(parents=True)
    (vendor / "storyatom" / "__init__.py").write_text("# package\n", encoding="utf-8")
    resolved = SubprocessStoryAtomEngine().vendor_dir()
    assert resolved == vendor.resolve()


def test_storyatom_engine_unavailable_when_package_missing(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_STORY_ATOM_DIR", str(tmp_path / STORY_SUBMODULE))
    (tmp_path / STORY_SUBMODULE).mkdir()
    engine = SubprocessStoryAtomEngine()
    try:
        engine.vendor_dir()
        assert False, "expected StoryAtomUnavailableError"
    except StoryAtomUnavailableError as exc:
        assert "Story Atom engine is not at" in str(exc)
