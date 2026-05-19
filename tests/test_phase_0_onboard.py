from __future__ import annotations

import json
from pathlib import Path
from typing import NoReturn

import pytest

from pipeline.phases.phase_0_onboard import Phase0Context, run_phase_0


def _scaffold_phase_0_project(tmp_path: Path) -> Path:
    (tmp_path / "project_manifest.json").write_text(
        json.dumps({"phases": {"phase_0": {"status": "complete"}}}),
        encoding="utf-8",
    )
    source_dir = tmp_path / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "story.md").write_text("Story source", encoding="utf-8")
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"sourceFiles": ["source_files/story.md"]}),
        encoding="utf-8",
    )
    for directory in (
        "cast",
        "locations",
        "props",
        "creative_output",
        "assets",
        "frames",
        "audio",
        "video",
        "logs",
        "scripts",
        "reports",
    ):
        (tmp_path / directory).mkdir()
    return tmp_path / "project_manifest.json"


def _context(tmp_path: Path, manifest_path: Path, messages: list[str]) -> Phase0Context:
    def fail(message: str) -> NoReturn:
        raise RuntimeError(message)

    return Phase0Context(
        project_dir=tmp_path,
        manifest_path=manifest_path,
        read_manifest=lambda: json.loads(manifest_path.read_text(encoding="utf-8")),
        fail=fail,
        log_header=messages.append,
        log_ok=messages.append,
        log_warn=messages.append,
        emit_substage=lambda **_: None,
    )


def test_run_phase_0_accepts_declared_source_file(tmp_path: Path) -> None:
    messages: list[str] = []
    manifest_path = _scaffold_phase_0_project(tmp_path)

    manifest = run_phase_0(_context(tmp_path, manifest_path, messages))

    assert manifest["phases"]["phase_0"]["status"] == "complete"
    assert any("story.md found" in message for message in messages)


def test_run_phase_0_fails_without_story_source(tmp_path: Path) -> None:
    messages: list[str] = []
    manifest_path = _scaffold_phase_0_project(tmp_path)
    (tmp_path / "source_files" / "story.md").unlink()

    with pytest.raises(RuntimeError, match="No story source found"):
        run_phase_0(_context(tmp_path, manifest_path, messages))
