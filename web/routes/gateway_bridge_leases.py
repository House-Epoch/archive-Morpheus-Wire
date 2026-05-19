from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from fastapi import FastAPI, Request


@dataclass(frozen=True)
class GatewayBridgeLeaseDependencies:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    resolve_authorized_project_dir: Callable[[str, str], Awaitable[Any]]
    session_id_from_request: Callable[[Request], str]
    implicit_session_id: Callable[[str], str]
    upsert_write_lease: Callable[..., Any]
    write_lease_payload: Callable[[str, str, str], dict[str, Any] | None]
    gateway_log: Callable[..., None]


async def bridge_claim_write_lease(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeLeaseDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    owner_email = str(user.get("email") or "")
    await deps.resolve_authorized_project_dir(owner_user_id, project_id)
    session_id = deps.session_id_from_request(request) or deps.implicit_session_id(owner_user_id)
    lease = deps.upsert_write_lease(
        project_id,
        owner_user_id,
        owner_email,
        session_id,
        force=True,
        claim_if_missing=True,
        renew=True,
    )
    deps.gateway_log(
        logging.INFO,
        "writer_lease_claimed",
        project_id=project_id,
        owner_user_id=owner_user_id,
        owner_email=owner_email,
        session_id=session_id,
    )
    return {
        "lease": deps.write_lease_payload(project_id, owner_user_id, session_id),
        "ok": lease is not None,
    }


def register_gateway_bridge_lease_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayBridgeLeaseDependencies],
) -> None:
    @app.post("/bridge/projects/{project_id}/lease/claim")
    async def bridge_claim_write_lease_route(project_id: str, request: Request) -> dict[str, Any]:
        return await bridge_claim_write_lease(project_id, request, deps=deps_factory())
