from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.agents import AgentRouteDependencies, create_agent_router


@dataclass
class FakeProcess:
    pid: int


def _client_for(
    *,
    calls: list[tuple[str, Any]] | None = None,
    directive_missing: bool = False,
    status: str = "alive",
) -> TestClient:
    async def spawn_agent(agent_id: str, system_prompt: str, cwd: str, model: str) -> FakeProcess:
        if calls is not None:
            calls.append(("spawn", (agent_id, system_prompt, cwd, model)))
        return FakeProcess(pid=4242)

    async def send_directive(agent_id: str, message: str) -> None:
        if calls is not None:
            calls.append(("directive", (agent_id, message)))
        if directive_missing:
            raise ValueError(f"Agent '{agent_id}' not found or stdin unavailable")

    async def kill_agent(agent_id: str) -> None:
        if calls is not None:
            calls.append(("kill", agent_id))

    async def kill_all() -> None:
        if calls is not None:
            calls.append(("kill_all", None))

    app = FastAPI()
    app.include_router(
        create_agent_router(
            AgentRouteDependencies(
                spawn_agent=spawn_agent,
                send_directive=send_directive,
                kill_agent=kill_agent,
                kill_all=kill_all,
                get_status=lambda _agent_id: status,
                default_model="default-reasoning",
            )
        )
    )
    return TestClient(app)


def test_agent_management_routes_delegate_to_process_manager() -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(calls=calls)

    spawn_response = client.post(
        "/api/agents/spawn",
        json={"agent_id": "agent-1", "system_prompt": "System", "cwd": "/tmp/project"},
    )
    directive_response = client.post(
        "/api/agents/directive",
        json={"agent_id": "agent-1", "message": "Continue"},
    )
    status_response = client.get("/api/agents/agent-1/status")
    kill_response = client.post("/api/agents/kill", json={"agent_id": "agent-1"})
    kill_all_response = client.post("/api/agents/kill-all")

    assert spawn_response.json() == {"agent_id": "agent-1", "pid": 4242, "status": "alive"}
    assert directive_response.json() == {"agent_id": "agent-1", "sent": True}
    assert status_response.json() == {"agent_id": "agent-1", "status": "alive"}
    assert kill_response.json() == {"agent_id": "agent-1", "killed": True}
    assert kill_all_response.json() == {"killed": True}
    assert calls == [
        ("spawn", ("agent-1", "System", "/tmp/project", "default-reasoning")),
        ("directive", ("agent-1", "Continue")),
        ("kill", "agent-1"),
        ("kill_all", None),
    ]


def test_spawn_agent_route_uses_requested_model() -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(calls=calls)

    response = client.post(
        "/api/agents/spawn",
        json={"agent_id": "agent-1", "system_prompt": "System", "cwd": "/tmp/project", "model": "custom-model"},
    )

    assert response.status_code == 200
    assert calls == [("spawn", ("agent-1", "System", "/tmp/project", "custom-model"))]


def test_send_directive_maps_missing_agent_to_404() -> None:
    client = _client_for(directive_missing=True)

    response = client.post(
        "/api/agents/directive",
        json={"agent_id": "missing-agent", "message": "Continue"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Agent 'missing-agent' not found or stdin unavailable"}
