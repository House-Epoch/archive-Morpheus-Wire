"""Bounded hosted adapter for the project metadata command transaction.

Reuse SupabaseClient's configured pool and key-header rules. Deliberately avoid
its generic _request retry/error wrapper: a mutation's uncertain acknowledgement
must retain its command ID, and upstream bodies must not become public errors.
This adapter performs no automatic retries, filesystem access, or fallback writes.
The caller retains ownership of the supplied SupabaseClient and its lifecycle.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.parse import urlsplit

from core.project_commands import (
    MAX_METADATA_REVISION,
    RECEIPT_FIELDS,
    ProjectCommandError,
    RenameProject,
    canonical_command_id,
    canonical_owner_id,
    project_identifier,
    validate_command_receipt,
    validate_rename,
    validate_rename_result,
)
from persistence.client import SupabaseClient

MAX_RESPONSE_BYTES = 64 * 1024
REQUEST_TIMEOUT_SECONDS = 15.0
TOTAL_TIMEOUT_SECONDS = 20.0
_RPC_PATH = "/rest/v1/rpc/morpheuswire_rename_project"
_JOURNAL_PATH = "/rest/v1/morpheuswire_project_metadata_commands"
_JOURNAL_COLUMNS = (
    "schema_version,owner_user_id,command_id,project_id,command_type,"
    "request_sha256,expected_metadata_revision,applied_metadata_revision,"
    "name,committed_at"
)
_ROW_FIELDS = RECEIPT_FIELDS | {"owner_user_id"}
_POSTGREST_ERROR_FIELDS = frozenset({"code", "message", "details", "hint"})
_SQL_ERRORS = {
    (400, "PT400", "project_metadata_command_invalid"),
    (404, "PT404", "project_not_found"),
    (409, "PT409", "project_command_identity_conflict"),
    (409, "PT409", "project_metadata_conflict"),
    (409, "PT409", "project_creation_not_ready"),
    (409, "PT409", "project_mirror_reconciliation_required"),
    (409, "PT409", "project_metadata_reconciliation_required"),
    (503, "PT503", "project_metadata_contract_unavailable"),
}


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate_json_key")
        value[key] = item
    return value


def _reject_constant(_value: str) -> Any:
    raise ValueError("nonfinite_json_number")


def _reject_float(_value: str) -> Any:
    # This protocol uses exact integer revisions only. Also rejects 1e999,
    # which Python's default float parser would otherwise turn into infinity.
    raise ValueError("noninteger_json_number")


def _json_bytes(content: bytes) -> Any:
    return json.loads(
        content.decode("utf-8"), object_pairs_hook=_unique_object,
        parse_constant=_reject_constant, parse_float=_reject_float,
    )


def _conflict_revision(details: Any) -> int | None:
    # SQL sends only a bounded current revision. Names, paths, and other
    # upstream details are never copied into an error message.
    if type(details) is not str or len(details) > 256:
        return None
    try:
        parsed = _json_bytes(details.encode("utf-8"))
    except (ValueError, TypeError, UnicodeError, RecursionError):
        return None
    if type(parsed) is not dict or set(parsed) != {"metadata_revision"}:
        return None
    revision = parsed["metadata_revision"]
    if type(revision) is not int or not 0 <= revision <= MAX_METADATA_REVISION:
        return None
    return revision


def _http_error(status: int, body: Any, *, mutation: bool) -> ProjectCommandError:
    if type(body) is dict and set(body) <= _POSTGREST_ERROR_FIELDS:
        code, message = body.get("code"), body.get("message")
        if type(code) is str and type(message) is str:
            if (status, code, message) in _SQL_ERRORS:
                revision = _conflict_revision(body.get("details")) if message == "project_metadata_conflict" else None
                return ProjectCommandError(message, current_revision=revision)
            if code in {"PGRST202", "PGRST203", "PGRST204", "42501"}:
                # Missing/incompatible schema or server role is a deployment
                # boundary failure, not a reason to fall back to REST PATCH.
                return ProjectCommandError("project_metadata_contract_unavailable")
            if code in {"40001", "40P01"}:
                # These PostgreSQL transaction errors confirm rollback.
                return ProjectCommandError("project_record_service_unavailable")
    if status in {401, 403, 405}:
        return ProjectCommandError("project_metadata_contract_unavailable")
    return ProjectCommandError("project_record_service_unavailable", outcome_unknown=mutation)


class SupabaseProjectCommandRepository:
    def __init__(self, persistence: SupabaseClient):
        settings = persistence.settings
        origin = settings.url
        key = settings.service_role_key
        if (
            type(origin) is not str or not origin
            or any(ord(c) <= 32 or ord(c) == 127 for c in origin)
            or "\\" in origin
            or type(key) is not str or not 1 <= len(key) <= 8192
            or any(ord(c) < 33 or ord(c) > 126 for c in key)
        ):
            raise ValueError("Project commands require explicit server record-service configuration")
        try:
            parsed = urlsplit(origin)
            port = parsed.port
        except ValueError:
            raise ValueError("Project commands require a canonical HTTPS record-service origin") from None
        if (
            parsed.scheme != "https" or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or parsed.path not in {"", "/"}
            or "%" in parsed.hostname or port not in {None, 443}
        ):
            raise ValueError("Project commands require a canonical HTTPS record-service origin")
        self.persistence = persistence
        self.origin = origin.rstrip("/")

    async def _json(
        self, method: str, path: str, *,
        params: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> Any:
        mutation = method == "POST"
        try:
            async with asyncio.timeout(TOTAL_TIMEOUT_SECONDS):
                client = self.persistence.client
                headers = self.persistence._headers({
                    "Accept": "application/json", "Content-Type": "application/json",
                    "Accept-Encoding": "identity", "Cache-Control": "no-store",
                })
                request = client.build_request(
                    method, self.origin + path, params=params, json=payload,
                    headers=headers, timeout=REQUEST_TIMEOUT_SECONDS,
                )
                # The shared pool may have client-level defaults. Do not send
                # a user's cookie/bearer with the server's configured API key.
                request.headers.pop("cookie", None)
                request.headers.pop("authorization", None)
                if "Authorization" in headers:
                    request.headers["Authorization"] = headers["Authorization"]
                response = await client.send(
                    request, stream=True, auth=None, follow_redirects=False,
                )
                try:
                    status = response.status_code
                    if 300 <= status < 400:
                        raise ProjectCommandError(
                            "project_metadata_contract_unavailable",
                            outcome_unknown=mutation,
                        )
                    encoding = response.headers.get("content-encoding")
                    if encoding is not None and encoding.strip().lower() != "identity":
                        # Accept-Encoding is a request preference, not a
                        # guarantee. Reject compression before any decoder can
                        # allocate an expanded body beyond the response limit.
                        raise ProjectCommandError(
                            "project_record_response_invalid",
                            outcome_unknown=mutation,
                        )
                    parts: list[bytes] = []
                    size = 0
                    async for part in response.aiter_raw(chunk_size=4096):
                        size += len(part)
                        if size > MAX_RESPONSE_BYTES:
                            raise ProjectCommandError(
                                "project_record_response_invalid",
                                outcome_unknown=mutation,
                            )
                        parts.append(part)
                    media_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                    if media_type != "application/json":
                        if status != 200:
                            raise _http_error(status, None, mutation=mutation)
                        raise ProjectCommandError(
                            "project_record_response_invalid", outcome_unknown=mutation,
                        )
                    try:
                        data = _json_bytes(b"".join(parts))
                    except (ValueError, TypeError, UnicodeError, RecursionError):
                        if status != 200:
                            raise _http_error(status, None, mutation=mutation) from None
                        raise ProjectCommandError(
                            "project_record_response_invalid", outcome_unknown=mutation,
                        ) from None
                    if status != 200:
                        raise _http_error(status, data, mutation=mutation)
                    return data
                finally:
                    await response.aclose()
        except ProjectCommandError:
            raise
        except Exception:
            # Suppress httpx/SQL exception text, which may carry URLs, bodies,
            # names, and credentials. No automatic retry or alternate write.
            raise ProjectCommandError(
                "project_record_service_unavailable", outcome_unknown=mutation,
            ) from None

    async def rename_owned_project(
        self, *, owner_id: str, command: RenameProject,
    ) -> dict[str, Any]:
        owner_id = canonical_owner_id(owner_id)
        command = validate_rename(command)
        try:
            value = await self._json("POST", _RPC_PATH, payload={
                "p_project_id": command.project_id,
                "p_owner_user_id": owner_id,
                "p_command_id": command.command_id,
                "p_expected_metadata_revision": command.expected_metadata_revision,
                "p_name": command.name,
            })
            return validate_rename_result(value, owner_id=owner_id, command=command)
        except ProjectCommandError as exc:
            raise exc.with_command(command.command_id) from None

    async def _authorize_project(self, *, owner_id: str, project_id: str) -> None:
        rows = await self._json("GET", "/rest/v1/user_projects", params={
            "select": "id,owner_user_id", "id": f"eq.{project_id}",
            "owner_user_id": f"eq.{owner_id}", "limit": "2",
        })
        if rows == []:
            raise ProjectCommandError("project_not_found")
        if (
            type(rows) is not list or len(rows) != 1
            or type(rows[0]) is not dict
            or set(rows[0]) != {"id", "owner_user_id"}
            or rows[0]["id"] != project_id or rows[0]["owner_user_id"] != owner_id
        ):
            raise ProjectCommandError("project_record_response_invalid")

    async def get_owned_command(
        self, *, owner_id: str, project_id: str, command_id: str,
    ) -> dict[str, Any] | None:
        owner_id = canonical_owner_id(owner_id)
        project_id = project_identifier(project_id)
        command_id = canonical_command_id(command_id)
        try:
            await self._authorize_project(owner_id=owner_id, project_id=project_id)
            rows = await self._json("GET", _JOURNAL_PATH, params={
                "select": _JOURNAL_COLUMNS, "owner_user_id": f"eq.{owner_id}",
                "project_id": f"eq.{project_id}", "command_id": f"eq.{command_id}",
                "limit": "2",
            })
            if type(rows) is not list or len(rows) > 1:
                raise ProjectCommandError("project_record_response_invalid")
            result = None
            if rows:
                row = rows[0]
                if type(row) is not dict or set(row) != _ROW_FIELDS or row["owner_user_id"] != owner_id:
                    raise ProjectCommandError("project_record_response_invalid")
                result = validate_command_receipt(
                    {key: row[key] for key in RECEIPT_FIELDS}, owner_id=owner_id,
                    project_id=project_id, command_id=command_id,
                )
            # Recheck access after retrieval, including confirmed absence.
            await self._authorize_project(owner_id=owner_id, project_id=project_id)
            return result
        except ProjectCommandError as exc:
            raise exc.with_command(command_id) from None


__all__ = ["SupabaseProjectCommandRepository"]
