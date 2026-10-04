from __future__ import annotations

from scripts.project_io_lint import REPO, has_call, scan, scan_source


def test_scoped_project_io_bindings_are_safe_and_registered() -> None:
    assert scan(REPO) == []


def test_project_io_lint_rejects_new_raw_path_reads() -> None:
    findings = scan_source(
        "def save_conversation_history(path):\n    path.write_text('unsafe')\n",
        ("save_conversation_history",),
    )
    assert findings == [(2, "save_conversation_history uses raw write_text()")]


def test_project_io_lint_rejects_missing_binding() -> None:
    assert scan_source("def another():\n    return None\n", ("materialize_creative_output",)) == [
        (0, "registered project IO binding is missing: materialize_creative_output")
    ]


def test_project_io_lint_detects_removed_terminal_bind_call() -> None:
    source = "async def _run_claimed_job_body():\n    return None\n"
    assert not has_call(source, "_run_claimed_job_body", "_publish_script_creative_output")
