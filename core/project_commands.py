"""Shared, metadata-only project commands and immutable receipt validation.

This module changes no Story Atom source, approval, execution, or financial
facts. Surface adapters supply a verified RecallPrincipal. Repositories must
authorize the owned project in the same transaction as a write; a preflight
owner lookup is not a substitute for that transaction check.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from core.project_recall import RecallError, RecallPrincipal, identifier

WRITE_SCOPE = "morpheus:write"
MAX_METADATA_REVISION = 9_007_199_254_740_991
COMMAND_TYPE = "project.rename"
REQUEST_DOMAIN = "morpheus.project.rename/v1"

_SHA = re.compile(r"[0-9a-f]{64}\Z")
_TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})\Z"
)
RECEIPT_FIELDS = frozenset({
    "schema_version", "command_id", "project_id", "command_type",
    "request_sha256", "expected_metadata_revision",
    "applied_metadata_revision", "name", "committed_at",
})
_RESULT_FIELDS = frozenset({
    "envelope_schema_version", "replayed", "receipt", "current",
    "current_matches_receipt",
})
_CURRENT_FIELDS = frozenset({
    "project_id", "name", "metadata_revision", "updated_at",
})

# Only these bounded messages can leave the domain boundary. Never populate an
# error from an upstream body, exception string, SQL detail, or filesystem path.
_ERRORS: dict[str, tuple[int, str, str]] = {
    "authentication_required": (401, "Authentication is required.", "reauthenticate"),
    "insufficient_scope": (403, "The required scope was not granted.", "reconnect"),
    "invalid_identifier": (400, "The project identifier is invalid.", "correct_request"),
    "invalid_command_id": (400, "A canonical command UUID is required.", "correct_request"),
    "invalid_metadata_revision": (400, "An observed metadata revision is required.", "correct_request"),
    "invalid_project_name": (400, "The project name is invalid.", "correct_request"),
    "project_metadata_command_invalid": (400, "The metadata command is invalid.", "correct_request"),
    "project_not_found": (404, "The owned project was not found.", "refresh"),
    "project_command_identity_conflict": (409, "This command ID was already used with different inputs.", "inspect_command"),
    "project_metadata_conflict": (409, "Project metadata changed. Recall and reconcile the proposal.", "reconcile"),
    "project_creation_not_ready": (409, "Project creation has not reached a confirmed ready state.", "wait_for_creation"),
    "project_mirror_reconciliation_required": (409, "The project compatibility record requires reconciliation.", "reconcile_project"),
    "project_metadata_reconciliation_required": (409, "The project record and its command history require reconciliation.", "reconcile_project"),
    "project_record_service_unavailable": (503, "The shared record service is unavailable.", "retry"),
    "project_metadata_contract_unavailable": (503, "The metadata command contract is unavailable.", "retry"),
    "project_record_response_invalid": (503, "The shared record response could not be verified.", "retry"),
}


def _is_revision(value: Any, *, writable: bool = False) -> bool:
    maximum = MAX_METADATA_REVISION - int(writable)
    return type(value) is int and 0 <= value <= maximum


def _is_uuid(value: Any) -> bool:
    if type(value) is not str or len(value) != 36:
        return False
    try:
        return str(UUID(value)) == value
    except (ValueError, TypeError, AttributeError):
        return False


class ProjectCommandError(ValueError):
    """A bounded public error; mutation uncertainty retains the command ID."""

    def __init__(
        self,
        code: str,
        *,
        current_revision: int | None = None,
        outcome_unknown: bool = False,
        command_id: str | None = None,
    ):
        self.code = code if type(code) is str and code in _ERRORS else "project_record_response_invalid"
        self.status, self.message, self.action = _ERRORS[self.code]
        self.outcome_unknown = outcome_unknown is True
        self.command_id = command_id if _is_uuid(command_id) else None
        self.current_revision = (
            current_revision
            if self.code == "project_metadata_conflict" and _is_revision(current_revision)
            else None
        )
        self.retryable = self.action == "retry"
        if self.retryable and self.command_id is not None:
            self.action = "retry_same_command"
        super().__init__(self.code)

    def with_command(self, command_id: str) -> ProjectCommandError:
        return ProjectCommandError(
            self.code, current_revision=self.current_revision,
            outcome_unknown=self.outcome_unknown, command_id=command_id,
        )

    def as_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "code": self.code, "message": self.message,
            "action": self.action, "retryable": self.retryable,
            "outcome_unknown": self.outcome_unknown,
        }
        if self.command_id is not None:
            result["command_id"] = self.command_id
        if self.current_revision is not None:
            result["current"] = {"metadata_revision": self.current_revision}
        return result


@dataclass(frozen=True)
class RenameProject:
    project_id: str
    command_id: str
    expected_metadata_revision: int
    name: str


class ProjectCommandRepository(Protocol):
    async def rename_owned_project(
        self, *, owner_id: str, command: RenameProject,
    ) -> dict[str, Any]:
        """Authorize and apply/replay exactly one transactional command."""
        ...

    async def get_owned_command(
        self, *, owner_id: str, project_id: str, command_id: str,
    ) -> dict[str, Any] | None:
        """Authorize the current project owner; None means confirmed absence."""
        ...


def canonical_owner_id(value: str) -> str:
    if not _is_uuid(value):
        raise ProjectCommandError("authentication_required")
    return value


def canonical_command_id(value: str) -> str:
    if not _is_uuid(value):
        raise ProjectCommandError("invalid_command_id")
    return value


def project_identifier(value: str) -> str:
    try:
        return identifier(value)
    except (RecallError, TypeError, ValueError):
        raise ProjectCommandError("invalid_identifier") from None


def normalized_name(value: str) -> str:
    if type(value) is not str:
        raise ProjectCommandError("invalid_project_name")
    # Exactly PostgreSQL btrim(text)'s default: ASCII U+0020, not Python's
    # broader Unicode whitespace set. Do not NFC/NFKC-normalize authored text.
    value = value.strip(" ")
    if not 1 <= len(value) <= 256 or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ProjectCommandError("invalid_project_name")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ProjectCommandError("invalid_project_name") from None
    return value


def validate_rename(command: RenameProject) -> RenameProject:
    if not isinstance(command, RenameProject):
        raise ProjectCommandError("project_metadata_command_invalid")
    if not _is_revision(command.expected_metadata_revision, writable=True):
        raise ProjectCommandError("invalid_metadata_revision")
    return RenameProject(
        project_id=project_identifier(command.project_id),
        command_id=canonical_command_id(command.command_id),
        expected_metadata_revision=command.expected_metadata_revision,
        name=normalized_name(command.name),
    )


def request_sha256(owner_id: str, command: RenameProject) -> str:
    owner_id = canonical_owner_id(owner_id)
    command = validate_rename(command)
    fields = (
        REQUEST_DOMAIN, owner_id, command.command_id, command.project_id,
        str(command.expected_metadata_revision), command.name,
    )
    # U+001F is forbidden in every field. SQL uses the identical UTF-8 bytes.
    return hashlib.sha256("\x1f".join(fields).encode("utf-8")).hexdigest()


def _object(value: Any, fields: frozenset[str]) -> dict[str, Any]:
    if type(value) is not dict or set(value) != fields:
        raise ValueError("invalid_object_shape")
    return value


def _timestamp(value: Any) -> str:
    if type(value) is not str or not _TIMESTAMP.fullmatch(value):
        raise ValueError("invalid_timestamp")
    parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("invalid_timestamp")
    return value


def _receipt(
    value: Any, *, owner_id: str, project_id: str, command_id: str,
    expected: RenameProject | None = None,
) -> dict[str, Any]:
    row = _object(value, RECEIPT_FIELDS)
    if type(row["schema_version"]) is not int or row["schema_version"] != 1:
        raise ValueError("invalid_schema_version")
    if row["command_type"] != COMMAND_TYPE:
        raise ValueError("invalid_command_type")
    candidate = validate_rename(RenameProject(
        project_id=row["project_id"], command_id=row["command_id"],
        expected_metadata_revision=row["expected_metadata_revision"],
        name=row["name"],
    ))
    if candidate.name != row["name"]:
        raise ValueError("noncanonical_stored_name")
    if candidate.project_id != project_id or candidate.command_id != command_id:
        raise ValueError("receipt_identity_mismatch")
    if expected is not None and candidate != expected:
        raise ValueError("receipt_request_mismatch")
    applied = row["applied_metadata_revision"]
    if not _is_revision(applied) or applied != candidate.expected_metadata_revision + 1:
        raise ValueError("receipt_revision_mismatch")
    digest = row["request_sha256"]
    if type(digest) is not str or not _SHA.fullmatch(digest) or digest != request_sha256(owner_id, candidate):
        raise ValueError("receipt_hash_mismatch")
    committed_at = _timestamp(row["committed_at"])
    return {
        "schema_version": 1, "command_id": candidate.command_id,
        "project_id": candidate.project_id, "command_type": COMMAND_TYPE,
        "request_sha256": digest,
        "expected_metadata_revision": candidate.expected_metadata_revision,
        "applied_metadata_revision": applied, "name": candidate.name,
        "committed_at": committed_at,
    }


def validate_command_receipt(
    value: Any, *, owner_id: str, project_id: str, command_id: str,
) -> dict[str, Any]:
    owner_id = canonical_owner_id(owner_id)
    project_id = project_identifier(project_id)
    command_id = canonical_command_id(command_id)
    try:
        return _receipt(value, owner_id=owner_id, project_id=project_id, command_id=command_id)
    except (ValueError, TypeError, KeyError, OverflowError):
        raise ProjectCommandError("project_record_response_invalid", command_id=command_id) from None


def validate_rename_result(
    value: Any, *, owner_id: str, command: RenameProject,
) -> dict[str, Any]:
    owner_id = canonical_owner_id(owner_id)
    command = validate_rename(command)
    try:
        row = _object(value, _RESULT_FIELDS)
        if type(row["envelope_schema_version"]) is not int or row["envelope_schema_version"] != 1:
            raise ValueError("invalid_envelope_version")
        if type(row["replayed"]) is not bool or type(row["current_matches_receipt"]) is not bool:
            raise ValueError("invalid_boolean")
        receipt = _receipt(
            row["receipt"], owner_id=owner_id, project_id=command.project_id,
            command_id=command.command_id, expected=command,
        )
        current = _object(row["current"], _CURRENT_FIELDS)
        if current["project_id"] != command.project_id:
            raise ValueError("current_identity_mismatch")
        current_name = normalized_name(current["name"])
        if current_name != current["name"]:
            raise ValueError("noncanonical_current_name")
        revision = current["metadata_revision"]
        if not _is_revision(revision) or revision < receipt["applied_metadata_revision"]:
            raise ValueError("current_revision_mismatch")
        matches = revision == receipt["applied_metadata_revision"]
        if matches and current_name != receipt["name"]:
            raise ValueError("current_name_mismatch")
        if row["current_matches_receipt"] is not matches or (not row["replayed"] and not matches):
            raise ValueError("current_receipt_mismatch")
        updated_at = _timestamp(current["updated_at"])
        return {
            "envelope_schema_version": 1, "replayed": row["replayed"],
            "receipt": receipt,
            "current": {
                "project_id": command.project_id, "name": current_name,
                "metadata_revision": revision, "updated_at": updated_at,
            },
            "current_matches_receipt": matches,
        }
    except (ValueError, TypeError, KeyError, OverflowError):
        # The request may already have committed. Keep its identity for recovery.
        raise ProjectCommandError(
            "project_record_response_invalid", outcome_unknown=True,
            command_id=command.command_id,
        ) from None


def _principal_owner(principal: RecallPrincipal, *, write: bool) -> str:
    try:
        if type(principal.scopes) is not frozenset or any(type(s) is not str for s in principal.scopes):
            raise ProjectCommandError("authentication_required")
        owner_id = canonical_owner_id(principal.require_read())
    except RecallError as exc:
        code = "insufficient_scope" if exc.code == "insufficient_scope" else "authentication_required"
        raise ProjectCommandError(code) from None
    except (TypeError, AttributeError):
        raise ProjectCommandError("authentication_required") from None
    if write and WRITE_SCOPE not in principal.scopes:
        raise ProjectCommandError("insufficient_scope")
    return owner_id


class ProjectCommandService:
    def __init__(self, repository: ProjectCommandRepository):
        self.repository = repository

    async def rename_project(
        self, principal: RecallPrincipal, command: RenameProject,
    ) -> dict[str, Any]:
        owner_id = _principal_owner(principal, write=True)
        command = validate_rename(command)
        try:
            result = await self.repository.rename_owned_project(owner_id=owner_id, command=command)
            return validate_rename_result(result, owner_id=owner_id, command=command)
        except ProjectCommandError as exc:
            raise exc.with_command(command.command_id) from None
        except Exception:
            raise ProjectCommandError(
                "project_record_service_unavailable", outcome_unknown=True,
                command_id=command.command_id,
            ) from None

    async def get_command(
        self, principal: RecallPrincipal, *, project_id: str, command_id: str,
    ) -> dict[str, Any]:
        owner_id = _principal_owner(principal, write=False)
        project_id = project_identifier(project_id)
        command_id = canonical_command_id(command_id)
        try:
            result = await self.repository.get_owned_command(
                owner_id=owner_id, project_id=project_id, command_id=command_id,
            )
            receipt = None if result is None else validate_command_receipt(
                result, owner_id=owner_id, project_id=project_id, command_id=command_id,
            )
            return {"envelope_schema_version": 1, "receipt": receipt}
        except ProjectCommandError as exc:
            raise exc.with_command(command_id) from None
        except Exception:
            raise ProjectCommandError(
                "project_record_service_unavailable", command_id=command_id,
            ) from None


__all__ = [
    "COMMAND_TYPE", "MAX_METADATA_REVISION", "ProjectCommandError",
    "ProjectCommandRepository", "ProjectCommandService", "RECEIPT_FIELDS",
    "REQUEST_DOMAIN", "RenameProject", "WRITE_SCOPE", "canonical_command_id",
    "canonical_owner_id", "normalized_name", "project_identifier",
    "request_sha256", "validate_command_receipt", "validate_rename",
    "validate_rename_result",
]
