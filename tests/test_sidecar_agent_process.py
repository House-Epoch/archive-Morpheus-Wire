from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

import pytest

from web.sidecar_agent_process import AgentProcessManager


class FakeStdin:
    def __init__(self) -> None:
        self.writes: list[bytes] = []

    def write(self, payload: bytes) -> None:
        self.writes.append(payload)

    async def drain(self) -> None:
        return None


class FakeProcess:
    def __init__(self, *, pid: int = 4242, returncode: int | None = None) -> None:
        self.pid = pid
        self.returncode = returncode
        self.stdin = FakeStdin()
        self.terminated = False
        self.killed = False

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = 0

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9

    async def wait(self) -> int | None:
        return self.returncode


@pytest.mark.asyncio
async def test_agent_process_manager_spawns_with_repo_pythonpath(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}
    fake_process = FakeProcess()

    async def fake_create_subprocess_exec(*cmd: str, **kwargs: Any) -> FakeProcess:
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return fake_process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)
    monkeypatch.setenv("PYTHONPATH", "existing")
    manager = AgentProcessManager(app_dir=tmp_path, default_model="default-model")

    proc = await manager.spawn_agent("agent-1", "System", "/tmp/project", model="custom-model")

    assert proc is fake_process
    assert manager.registry["agent-1"] is fake_process
    assert "--model" in captured["cmd"]
    assert captured["cmd"][captured["cmd"].index("--model") + 1] == "custom-model"
    assert captured["kwargs"]["cwd"] == "/tmp/project"
    assert captured["kwargs"]["env"]["PYTHONPATH"] == f"{tmp_path}{os.pathsep}existing"


@pytest.mark.asyncio
async def test_agent_process_manager_directive_status_and_kill(tmp_path: Path) -> None:
    logs: list[tuple[str, str]] = []
    manager = AgentProcessManager(
        app_dir=tmp_path,
        default_model="default-model",
        log=lambda module, message: logs.append((module, message)),
    )
    fake_process = FakeProcess()
    manager.registry["agent-1"] = fake_process  # type: ignore[assignment]

    await manager.send_directive("agent-1", "Continue")
    assert fake_process.stdin.writes == [b"Continue\n"]
    assert manager.get_status("agent-1") == "alive"

    await manager.kill_agent("agent-1")
    assert fake_process.terminated is True
    assert manager.get_status("agent-1") == "dead"
    assert ("AgentProcessManager", "Killed agent 'agent-1'") in logs


@pytest.mark.asyncio
async def test_agent_process_manager_missing_directive_raises(tmp_path: Path) -> None:
    manager = AgentProcessManager(app_dir=tmp_path, default_model="default-model")

    with pytest.raises(ValueError, match="Agent 'missing' not found"):
        await manager.send_directive("missing", "Continue")
