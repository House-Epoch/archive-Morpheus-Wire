from __future__ import annotations

import sys
from pathlib import Path

from build_architecture_reports import build_reports
from llm.project_tools import _expand_shell_command_paths
import run_pipeline


def test_stream_subprocess_runs_simple_python_command() -> None:
    result = run_pipeline._stream_subprocess(
        [sys.executable, "-c", "print('ok')"],
        label="test",
        echo_stdout=False,
        echo_stderr=False,
    )

    assert result.returncode == 0
    assert "ok" in result.stdout


def test_expand_shell_command_paths_resolves_bash_style_vars(tmp_path: Path) -> None:
    project_root = tmp_path / "project"
    skills_dir = tmp_path / "skills"
    project_root.mkdir()
    skills_dir.mkdir()

    command = "python3 $SKILLS_DIR/sw_read_manifest --project-dir $PROJECT_DIR"
    expanded = _expand_shell_command_paths(
        command,
        project_root=project_root,
        skills_dir=skills_dir,
    )

    assert str((skills_dir / "sw_read_manifest").resolve()) in expanded
    assert str(project_root.resolve()) in expanded
    assert "$SKILLS_DIR" not in expanded
    assert "$PROJECT_DIR" not in expanded


def test_architecture_reports_exclude_generated_architectural_report(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "Architectural_Report.md").write_text("generated", encoding="utf-8")
    (tmp_path / "module.py").write_text("print('hello')\n", encoding="utf-8")

    output_dir = tmp_path / "docs" / "Architecture"
    archive_dir = output_dir / "0_archived"
    result = build_reports(
        tmp_path,
        output_dir,
        archive_dir,
        snapshot_max_bytes=4096,
    )

    assert result["snapshot_parts"] >= 1
    snapshot_text = (output_dir / "10_repo_snapshot_part_001.md").read_text(encoding="utf-8")
    assert "Architectural_Report.md" not in snapshot_text
