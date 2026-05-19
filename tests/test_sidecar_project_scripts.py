from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from web.sidecar_project_scripts import run_project_script


class FakeProcess:
    def __init__(self, *, returncode: int = 0, stdout: bytes = b"", stderr: bytes = b"") -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr

    async def communicate(self) -> tuple[bytes, bytes]:
        return self.stdout, self.stderr


@pytest.mark.asyncio
async def test_run_project_script_sets_pythonpath_and_clears_job_process(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("PYTHONPATH", raising=False)
    proc = FakeProcess(stdout=b"ok")
    calls: list[dict[str, Any]] = []
    logs: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    events: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    async def create_subprocess_exec(*cmd: str, **kwargs: Any) -> FakeProcess:
        calls.append({"cmd": cmd, "kwargs": kwargs})
        return proc

    job: dict[str, Any] = {}
    await run_project_script(
        "tools/script.py",
        "--project-dir",
        str(tmp_path / "project_1"),
        label="script_label",
        app_dir=tmp_path,
        current_project_id=lambda: "project_1",
        current_request_id=lambda: "request_1",
        tail_text=lambda value: str(value),
        log=lambda *args, **kwargs: logs.append((args, kwargs)),
        log_event=lambda *args, **kwargs: events.append((args, kwargs)),
        job=job,
        executable="/usr/bin/python",
        create_subprocess_exec=create_subprocess_exec,
    )

    assert calls[0]["cmd"][:2] == ("/usr/bin/python", "tools/script.py")
    assert calls[0]["kwargs"]["cwd"] == str(tmp_path)
    assert calls[0]["kwargs"]["env"]["PYTHONPATH"] == str(tmp_path)
    assert job["process"] is None
    assert logs[0][0] == ("ProjectScript", "Running project script")
    assert logs[1][0] == ("script_label", "ok")
    assert events == []


@pytest.mark.asyncio
async def test_run_project_script_logs_failure_and_raises(tmp_path: Path) -> None:
    proc = FakeProcess(returncode=7, stdout=b"stdout-data", stderr=b"stderr-data")
    events: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    async def create_subprocess_exec(*_cmd: str, **_kwargs: Any) -> FakeProcess:
        return proc

    with pytest.raises(RuntimeError, match="script_label failed with exit 7"):
        await run_project_script(
            "tools/script.py",
            label="script_label",
            app_dir=tmp_path,
            current_project_id=lambda: "project_1",
            current_request_id=lambda: "request_1",
            tail_text=lambda value: f"tail:{value!r}",
            log=lambda *args, **kwargs: None,
            log_event=lambda *args, **kwargs: events.append((args, kwargs)),
            executable="/usr/bin/python",
            create_subprocess_exec=create_subprocess_exec,
        )

    assert events[0][0][2] == "project_script_failed"
    assert events[0][1]["project_id"] == "project_1"
    assert events[0][1]["request_id"] == "request_1"
    assert events[0][1]["return_code"] == 7
    assert events[0][1]["stdout_tail"] == "tail:b'stdout-data'"
    assert events[0][1]["stderr_tail"] == "tail:b'stderr-data'"
