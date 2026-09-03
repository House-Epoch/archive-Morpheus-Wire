from __future__ import annotations

import json
from pathlib import Path

import pytest

from observability.pipeline_intake import collect_observability
from scripts import generate_test_report as gtr


def test_console_safe_exception_handles_legacy_windows_encoding(monkeypatch) -> None:
    class LegacyStdout:
        encoding = "cp1252"

    monkeypatch.setattr(gtr.sys, "stdout", LegacyStdout())
    rendered = gtr._console_safe_exception(RuntimeError("bad → value"))
    rendered.encode("cp1252")
    assert "bad" in rendered
    assert "\\u2192" in rendered


def test_generate_test_report_no_project_is_tests_only(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(gtr, "_render_html_to_pdf", lambda html_doc, output: False)
    out = tmp_path / "Test_report_session.pdf"
    summary = gtr.generate_test_report(output=out, project_dir=None,
                                       tests=[{"nodeid": "t::b", "outcome": "failed", "duration": 0.2,
                                               "detail": "boom"}])
    assert out.exists()
    assert out.read_bytes().startswith(b"%PDF")
    assert summary["frame_count"] == 0
    assert summary["test_count"] == 1
