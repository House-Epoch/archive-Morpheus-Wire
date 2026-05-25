"""Media-tools bridge routes — operation dispatch + status polling.

v1 surface:
  POST /bridge/projects/{project_id}/operations/mass_edit
       body: MassEditBridgeRequest (scope, chunk_size)
       returns 202 {job_id, status_url}

  GET  /bridge/projects/{project_id}/operations/{job_id}
       returns {status, progress, message, result, ...} from pipeline_jobs

Auth and ownership follow the same pattern as the cover bridge:
require_authenticated_user → resolve_authorized_project_dir.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from pipeline.agent.operations.mass_edit.runner import (
    dispatch_mass_edit_job,
    get_mass_edit_job,
)
from pipeline.agent.operations.mass_edit.schema import FrameScope, MassEditInput


class MassEditBridgeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["all_frames"] | FrameScope = "all_frames"
    chunk_size: int = Field(default=8, ge=1, le=8)


def register_media_tools_routes(app: FastAPI) -> None:
    # Imports are local to dodge gateway_app ↔ routes circular-import risk
    # during module load. Resolved at registration time.
    from web.gateway_app import (
        require_authenticated_user,
        resolve_authorized_project_dir,
    )

    @app.post(
        "/bridge/projects/{project_id}/operations/mass_edit",
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def bridge_run_mass_edit(
        project_id: str,
        request: Request,
        body: MassEditBridgeRequest,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        owner_email = str(user.get("email") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")

        project_dir = await resolve_authorized_project_dir(owner_user_id, project_id)

        inp = MassEditInput(
            project_id=project_id,
            scope=body.scope,
            chunk_size=body.chunk_size,
        )
        try:
            job_key = await dispatch_mass_edit_job(
                inp=inp,
                project_dir=project_dir,
                owner_user_id=owner_user_id,
                owner_email=owner_email,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc))

        return {
            "job_id": job_key,
            "status_url": f"/bridge/projects/{project_id}/operations/{job_key}",
        }

    @app.get("/bridge/projects/{project_id}/operations/{job_id}")
    async def bridge_get_operation_status(
        project_id: str,
        job_id: str,
        request: Request,
    ) -> dict[str, Any]:
        user = await require_authenticated_user(request)
        owner_user_id = str(user.get("id") or "")
        if not owner_user_id:
            raise HTTPException(status_code=401, detail="missing user id")

        # Ownership check — raises 404 if the project isn't owned by this user.
        await resolve_authorized_project_dir(owner_user_id, project_id)

        row = await get_mass_edit_job(project_id, job_id)
        if row is None:
            raise HTTPException(status_code=404, detail="job not found")

        return {
            "job_id": job_id,
            "project_id": project_id,
            "status": row.get("status"),
            "progress": row.get("progress"),
            "message": row.get("message"),
            "result": row.get("result") or {},
            "updated_at": row.get("updated_at"),
            "completed_at": row.get("completed_at"),
        }
