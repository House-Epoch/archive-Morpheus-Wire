from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request


@dataclass(frozen=True)
class GatewayBridgeStateDependencies:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    fetch_user_projects_rows: Callable[[str], Awaitable[list[dict[str, Any]]]]
    runtime_is_running: Callable[[str], bool]
    runtime_stop_project: Callable[[str], Awaitable[None]]
    gateway_log: Callable[..., None]


def _sorted_project_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        rows,
        key=lambda item: (
            str(item.get("last_opened_at") or ""),
            str(item.get("updated_at") or ""),
        ),
        reverse=True,
    )


async def bridge_backend_state(
    request: Request,
    *,
    deps: GatewayBridgeStateDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    try:
        rows = await deps.fetch_user_projects_rows(owner_user_id)
    except HTTPException as exc:
        deps.gateway_log(
            logging.WARNING,
            "bridge_backend_state_cloud_lookup_failed",
            owner_user_id=owner_user_id,
            status_code=exc.status_code,
            error=str(exc.detail),
        )
        raise

    current_project_id: str | None = None
    for row in _sorted_project_rows(rows):
        candidate = str(row.get("id") or "")
        if candidate and deps.runtime_is_running(candidate):
            current_project_id = candidate
            break

    running = current_project_id is not None
    most_recent_project_id: str | None = current_project_id
    if most_recent_project_id is None:
        for row in _sorted_project_rows(rows):
            candidate = str(row.get("id") or "")
            if candidate:
                most_recent_project_id = candidate
                break

    api_base_url = f"/runtime/{most_recent_project_id}" if most_recent_project_id else ""
    return {
        "currentProjectId": current_project_id,
        "apiBaseUrl": api_base_url,
        "running": running,
        "runtimeAvailable": most_recent_project_id is not None,
    }


async def bridge_return_to_projects(
    request: Request,
    *,
    deps: GatewayBridgeStateDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    try:
        rows = await deps.fetch_user_projects_rows(owner_user_id)
    except HTTPException as exc:
        deps.gateway_log(
            logging.WARNING,
            "bridge_return_cloud_lookup_failed",
            owner_user_id=owner_user_id,
            status_code=exc.status_code,
            error=str(exc.detail),
        )
        raise

    for row in _sorted_project_rows(rows):
        candidate = str(row.get("id") or "")
        if candidate and deps.runtime_is_running(candidate):
            await deps.runtime_stop_project(candidate)
            break

    return {
        "currentProjectId": None,
        "apiBaseUrl": "",
        "running": False,
    }


def register_gateway_bridge_state_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayBridgeStateDependencies],
) -> None:
    @app.get("/bridge/backend-state")
    async def bridge_backend_state_route(request: Request) -> dict[str, Any]:
        return await bridge_backend_state(request, deps=deps_factory())

    @app.post("/bridge/return-to-projects")
    async def bridge_return_to_projects_route(request: Request) -> dict[str, Any]:
        return await bridge_return_to_projects(request, deps=deps_factory())
