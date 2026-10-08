"""Authenticated website adapter for the shared project metadata command.

Native website authentication establishes the caller here. ChatGPT uses its
separate OAuth adapter; neither adapter treats a persistence key as a caller.
These commands require no replica, Electron process, source files or provider.
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from fastapi import HTTPException, Request

from core.project_commands import (
    ProjectCommandError, ProjectCommandService, RenameProject,
    canonical_owner_id, validate_rename,
)
from core.project_recall import RecallPrincipal
from persistence.project_commands import SupabaseProjectCommandRepository

_MAX_COMMAND_BODY_BYTES = 8192


def observed_metadata_revision(value: Any) -> int | None:
    """Never invent a baseline when the record service omitted its revision."""
    if type(value) is int and 0 <= value <= 9_007_199_254_740_991:
        return value
    return None


def _invalid_json(_value: str) -> Any:
    raise ValueError("invalid_command_json")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_command_field")
        result[key] = value
    return result


async def _command_body(request: Request) -> dict[str, Any]:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail={"code": "json_content_type_required"})
    try:
        parts: list[bytes] = []
        size = 0
        async with asyncio.timeout(5):
            async for part in request.stream():
                size += len(part)
                if size > _MAX_COMMAND_BODY_BYTES:
                    raise HTTPException(status_code=413, detail={"code": "project_command_body_too_large"})
                parts.append(part)
        body = json.loads(b"".join(parts).decode("utf-8"),
                          object_pairs_hook=_unique_object,
                          parse_constant=_invalid_json, parse_float=_invalid_json)
        if type(body) is not dict:
            raise ValueError("object_required")
        return body
    except HTTPException:
        raise
    except TimeoutError:
        raise HTTPException(status_code=408, detail={"code": "project_command_body_timeout"}) from None
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise HTTPException(status_code=400, detail={"code": "project_command_body_invalid"}) from None


async def _principal(request: Request, deps: Any, *, write: bool) -> RecallPrincipal:
    if not deps.auth_enabled():
        raise ProjectCommandError("authentication_required")
    user = await deps.require_authenticated_user(request)
    owner_id = canonical_owner_id(user.get("id") if isinstance(user, dict) else None)
    scopes = frozenset({"morpheus:read", "morpheus:write"} if write else {"morpheus:read"})
    # This principal lives for the current, already authenticated website
    # request. It is never persisted or returned as an OAuth token/grant.
    return RecallPrincipal(owner_id, scopes, int(time.time()) + 60)


def _service(deps: Any) -> ProjectCommandService:
    try:
        persistence = deps.get_projects_persistence(deps.http_client)
        if persistence is None:
            raise ValueError("missing_record_service")
        return ProjectCommandService(SupabaseProjectCommandRepository(persistence))
    except Exception:
        raise ProjectCommandError("project_metadata_contract_unavailable") from None


async def rename_project(project_id: str, request: Request, *, deps: Any) -> dict[str, Any]:
    command: RenameProject | None = None
    try:
        principal = await _principal(request, deps, write=True)
        body = await _command_body(request)
        if "command_id" not in body or "expected_metadata_revision" not in body:
            raise HTTPException(status_code=428, detail={
                "code": "project_metadata_precondition_required",
                "message": "Refresh project metadata and submit a command ID with the revision you reviewed.",
                "action": "refresh_and_review", "retryable": False,
            })
        if set(body) != {"name", "command_id", "expected_metadata_revision"}:
            raise HTTPException(status_code=400, detail={"code": "project_command_fields_invalid"})
        command = validate_rename(RenameProject(
            project_id=project_id, command_id=body["command_id"],
            expected_metadata_revision=body["expected_metadata_revision"], name=body["name"],
        ))
        return await _service(deps).rename_project(principal, command)
    except ProjectCommandError as exc:
        if command is not None:
            exc = exc.with_command(command.command_id)
        raise HTTPException(status_code=exc.status, detail=exc.as_dict()) from None


async def get_project_command(
    project_id: str, command_id: str, request: Request, *, deps: Any,
) -> dict[str, Any]:
    try:
        principal = await _principal(request, deps, write=False)
        return await _service(deps).get_command(principal, project_id=project_id, command_id=command_id)
    except ProjectCommandError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.as_dict()) from None
