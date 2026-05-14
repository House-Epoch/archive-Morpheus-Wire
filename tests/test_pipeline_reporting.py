from __future__ import annotations

import json
import subprocess
from pathlib import Path

from pipeline import reporting


class _Timer:
    def elapsed(self) -> float:
        return 12.345

    def elapsed_str(self) -> str:
        return "12s"


def test_save_phase_report_writes_summary(tmp_path: Path) -> None:
    created = tmp_path / "artifact.txt"
    created.write_text("artifact", encoding="utf-8")
    result = subprocess.CompletedProcess(
        ["agent"],
        2,
        stdout="\n".join(f"out-{idx}" for idx in range(25)),
        stderr="err-1\nerr-2",
    )
    logs: list[str] = []

    reporting.save_phase_report(
        3,
        _Timer(),
        "agent_id",
        result,
        [created, tmp_path / "missing.txt"],
        logs_dir=tmp_path / "logs",
        phase_names={3: "Graph"},
        log_fn=logs.append,
    )

    report = json.loads((tmp_path / "logs" / "phase_3_report.json").read_text(encoding="utf-8"))
    assert report["phase"] == 3
    assert report["name"] == "Graph"
    assert report["exit_code"] == 2
    assert report["files_created"] == [{"path": str(created), "size_bytes": 8}]
    assert report["stdout_first_20"][0] == "out-0"
    assert report["stdout_last_20"][-1] == "out-24"
    assert logs == [f"Phase report saved: {tmp_path / 'logs' / 'phase_3_report.json'}"]


def test_expand_includes_keeps_missing_marker_and_warns(tmp_path: Path) -> None:
    include = tmp_path / "part.md"
    include.write_text("included text", encoding="utf-8")
    warnings: list[str] = []

    expanded = reporting.expand_includes(
        "a {{include:part.md}} b {{include:missing.md}}",
        tmp_path,
        warn_fn=warnings.append,
    )

    assert expanded == "a included text b {{include:missing.md}}"
    assert warnings == [f"Include file not found: {tmp_path / 'missing.md'}"]


def test_deploy_project_reporting_assets_uses_app_template_fallback(tmp_path: Path) -> None:
    projects_dir = tmp_path / "data" / "projects"
    app_dir = tmp_path / "app"
    template = app_dir / "pipeline" / "project_template" / "scripts" / "concatenate_project_snapshot.py"
    template.parent.mkdir(parents=True)
    template.write_text("print('snapshot')\n", encoding="utf-8")
    project_dir = tmp_path / "project"
    logs: list[str] = []
    warnings: list[str] = []

    deployed = reporting.deploy_project_reporting_assets(
        project_dir,
        projects_dir=projects_dir,
        app_dir=app_dir,
        log_fn=logs.append,
        warn_fn=warnings.append,
    )

    assert deployed == project_dir / "scripts" / "concatenate_project_snapshot.py"
    assert deployed.read_text(encoding="utf-8") == "print('snapshot')\n"
    assert (project_dir / "reports" / "archive").is_dir()
    assert warnings == []
    assert logs == [f"Deployed project report script \u2192 {deployed.relative_to(project_dir)}"]


def test_list_dir_files_prints_relative_paths(tmp_path: Path, capsys) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "a.txt").write_text("abc", encoding="utf-8")

    count = reporting.list_dir_files(tmp_path, indent="--")

    assert count == 1
    assert "--nested/a.txt  (3B)" in capsys.readouterr().out
