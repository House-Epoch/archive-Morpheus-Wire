from __future__ import annotations

import os
from pathlib import Path

import launch


def test_main_treats_placeholder_project_id_as_interactive_pick(monkeypatch, tmp_path: Path) -> None:
    projects_dir = tmp_path / "projects"
    (projects_dir / "demo").mkdir(parents=True)

    choose_called = {"value": False}

    monkeypatch.setattr(launch, "PROJECTS_DIR", projects_dir)
    monkeypatch.setattr(launch, "collect_resume_candidates", lambda: [])
    monkeypatch.setattr(launch, "preflight_warnings", lambda: None)
    monkeypatch.setattr(
        launch,
        "log_path_for_project",
        lambda project_id: tmp_path / f"{project_id}.log",
    )
    monkeypatch.setattr(
        launch,
        "run_pipeline_process",
        lambda project_id, *, resume, live: 0,
    )

    def _choose_mode(_candidates):
        choose_called["value"] = True
        return "resume", "demo"

    monkeypatch.setattr(launch, "choose_mode", _choose_mode)

    class _FakeStdin:
        @staticmethod
        def isatty() -> bool:
            return True

    monkeypatch.setattr(launch.sys, "stdin", _FakeStdin())

    result = launch.main(["--project", "YOUR_PROJECT_ID", "--no-live"])

    assert result == 0
    assert choose_called["value"] is True


def test_main_uses_new_mode_when_cli_new_project_args_are_present(monkeypatch, tmp_path: Path) -> None:
    projects_dir = tmp_path / "projects"
    created_dir = projects_dir / "story_123"
    source_path = tmp_path / "seed.md"
    source_path.write_text("seed\n", encoding="utf-8")

    monkeypatch.setattr(launch, "PROJECTS_DIR", projects_dir)
    monkeypatch.setattr(launch, "collect_resume_candidates", lambda: [])
    monkeypatch.setattr(launch, "preflight_warnings", lambda: None)
    monkeypatch.setattr(
        launch,
        "log_path_for_project",
        lambda project_id: tmp_path / f"{project_id}.log",
    )
    monkeypatch.setattr(
        launch,
        "run_pipeline_process",
        lambda project_id, *, resume, live: 0,
    )
    monkeypatch.setattr(launch, "choose_mode", lambda _candidates: (_ for _ in ()).throw(AssertionError("choose_mode should not run")))
    monkeypatch.setattr(launch, "build_project_id", lambda _name: "story_123")

    def _create_project(**_kwargs):
        (created_dir / "source_files").mkdir(parents=True, exist_ok=True)
        (created_dir / "source_files" / "onboarding_config.json").write_text(
            '{"sourceFiles":[]}\n',
            encoding="utf-8",
        )
        return created_dir

    monkeypatch.setattr(launch.project_creator, "create_project", _create_project)

    result = launch.main(
        [
            "--name",
            "Story",
            "--source",
            str(source_path),
            "--frame-budget",
            "20",
            "--creative-freedom",
            "balanced",
            "--media-style",
            "live_clear",
            "--yes",
            "--no-live",
        ]
    )

    assert result == 0
    assert created_dir.exists()


def test_discover_ffmpeg_bin_dir_finds_winget_install(monkeypatch, tmp_path: Path) -> None:
    winget_bin = (
        tmp_path
        / "Microsoft"
        / "WinGet"
        / "Packages"
        / "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe"
        / "ffmpeg-8.1-full_build"
        / "bin"
    )
    winget_bin.mkdir(parents=True)
    (winget_bin / "ffmpeg.exe").write_text("", encoding="utf-8")
    (winget_bin / "ffprobe.exe").write_text("", encoding="utf-8")

    monkeypatch.setattr(launch.os, "name", "nt")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("ProgramFiles", "")
    monkeypatch.setenv("ProgramFiles(x86)", "")
    monkeypatch.setattr(launch.shutil, "which", lambda _name: None)

    discovered = launch.discover_ffmpeg_bin_dir()
    runtime_env = launch.build_runtime_env()

    assert discovered == winget_bin
    assert runtime_env["SCREENWIRE_FFMPEG_BIN"] == str(winget_bin)
    assert runtime_env["PATH"].split(os.pathsep)[0] == str(winget_bin)
