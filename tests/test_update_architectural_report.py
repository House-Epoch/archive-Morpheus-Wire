from __future__ import annotations

from pathlib import Path

from update_architectural_report import refresh_architectural_report


def _write(path: Path, content: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


def test_refresh_architectural_report_logs_runs_and_respects_snapshot_scope(tmp_path: Path) -> None:
    _write(tmp_path / "AGENT_READ_HERE_FIRST" / "README.md", "# Read First\n")
    _write(tmp_path / "module.py", "print('hello')\n")
    _write(tmp_path / ".env", "XAI_API_KEY=super-secret\n")
    _write(tmp_path / "projects" / "demo" / "frames" / "composed" / "f_001.png", b"\x00\x01\x02")

    result = refresh_architectural_report(tmp_path, reason="unit-test")

    report = (tmp_path / "docs" / "Architectural_Report.md").read_text(encoding="utf-8")
    run_log = (
        tmp_path
        / "AGENT_READ_HERE_FIRST"
        / "PROJECT_STATUS"
        / "ARCHITECTURAL_REPORT_RUNS.md"
    ).read_text(encoding="utf-8")

    assert result["snapshot_parts"] >= 1
    assert "## `AGENT_READ_HERE_FIRST/README.md`" in report
    assert "## `.env`" not in report
    assert "projects/demo" not in report
    assert "unit-test" in run_log
    assert "docs/Architectural_Report.md" in run_log
