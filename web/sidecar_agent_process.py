from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Callable
from pathlib import Path

from pipeline.runtime.processes import isolated_process_kwargs, terminate_process_tree


LogFn = Callable[[str, str], None]


def _noop_log(_module: str, _message: str) -> None:
    return None


class AgentProcessManager:
    """Spawn, message, and kill local agent subprocesses."""

    def __init__(self, *, app_dir: Path, default_model: str, log: LogFn | None = None) -> None:
        self.app_dir = app_dir
        self.default_model = default_model
        self.log = log or _noop_log
        self.registry: dict[str, asyncio.subprocess.Process] = {}

    async def spawn_agent(
        self,
        agent_id: str,
        system_prompt: str,
        cwd: str,
        model: str | None = None,
    ) -> asyncio.subprocess.Process:
        env = dict(os.environ)
        existing_pythonpath = env.get("PYTHONPATH", "")
        repo_root = str(self.app_dir)
        env["PYTHONPATH"] = repo_root if not existing_pythonpath else f"{repo_root}{os.pathsep}{existing_pythonpath}"
        cmd = [
            sys.executable,
            "-m",
            "pipeline.agent.runner",
            "--system-prompt",
            system_prompt,
            "--dangerously-skip-permissions",
            "--output-format",
            "stream-json",
            "--model",
            model or self.default_model,
            "--task-hint",
            agent_id,
        ]
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
            env=env,
            **isolated_process_kwargs(),
        )
        self.registry[agent_id] = proc
        self.log("AgentProcessManager", f"Spawned agent '{agent_id}' (pid={proc.pid})")
        return proc

    async def send_directive(self, agent_id: str, message: str) -> None:
        proc = self.registry.get(agent_id)
        if proc is None or proc.stdin is None:
            raise ValueError(f"Agent '{agent_id}' not found or stdin unavailable")
        proc.stdin.write(f"{message}\n".encode())
        await proc.stdin.drain()
        self.log("AgentProcessManager", f"Sent directive to '{agent_id}'")

    async def kill_agent(self, agent_id: str) -> None:
        proc = self.registry.pop(agent_id, None)
        if proc is None:
            return
        await terminate_process_tree(proc, grace_seconds=5)
        self.log("AgentProcessManager", f"Killed agent '{agent_id}'")

    async def kill_all(self) -> None:
        agent_ids = list(self.registry.keys())
        for agent_id in agent_ids:
            await self.kill_agent(agent_id)
        self.log("AgentProcessManager", "All agents killed")

    def get_status(self, agent_id: str) -> str:
        proc = self.registry.get(agent_id)
        if proc is None:
            return "dead"
        return "alive" if proc.returncode is None else "dead"
