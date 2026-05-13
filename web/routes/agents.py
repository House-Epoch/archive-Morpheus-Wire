from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel


class SpawnAgentRequest(BaseModel):
    agent_id: str
    system_prompt: str
    cwd: str
    model: str | None = None


class SendDirectiveRequest(BaseModel):
    agent_id: str
    message: str


class KillAgentRequest(BaseModel):
    agent_id: str


@dataclass(frozen=True)
class AgentRouteDependencies:
    spawn_agent: Callable[[str, str, str, str], Awaitable[Any]]
    send_directive: Callable[[str, str], Awaitable[None]]
    kill_agent: Callable[[str], Awaitable[None]]
    kill_all: Callable[[], Awaitable[None]]
    get_status: Callable[[str], str]
    default_model: str


def create_agent_router(deps: AgentRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.post("/api/agents/spawn")
    async def api_spawn_agent(req: SpawnAgentRequest) -> dict[str, Any]:
        model = req.model if req.model is not None else deps.default_model
        proc = await deps.spawn_agent(req.agent_id, req.system_prompt, req.cwd, model)
        return {"agent_id": req.agent_id, "pid": proc.pid, "status": "alive"}

    @router.post("/api/agents/directive")
    async def api_send_directive(req: SendDirectiveRequest) -> dict[str, Any]:
        try:
            await deps.send_directive(req.agent_id, req.message)
            return {"agent_id": req.agent_id, "sent": True}
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/api/agents/kill")
    async def api_kill_agent(req: KillAgentRequest) -> dict[str, Any]:
        await deps.kill_agent(req.agent_id)
        return {"agent_id": req.agent_id, "killed": True}

    @router.post("/api/agents/kill-all")
    async def api_kill_all_agents() -> dict[str, bool]:
        await deps.kill_all()
        return {"killed": True}

    @router.get("/api/agents/{agent_id}/status")
    async def api_agent_status(agent_id: str) -> dict[str, str]:
        status = deps.get_status(agent_id)
        return {"agent_id": agent_id, "status": status}

    return router
