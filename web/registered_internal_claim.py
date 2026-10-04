"""Validate a paid internal callback against its currently held SQL claim."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from core.registered_claim_context import claim_from_headers, registered_claim_root
from core.registered_claim_context import CLAIM_FIELDS


class RegisteredInternalClaimError(ValueError):
    pass


def assert_registered_internal_route_admitted(path: str) -> None:
    """Close generic internal transport until it has a per-call attempt journal.

    The registered checkpoint claim proves the producer operation and held
    fence in SQL. It does not identify a particular payable media item or a
    recoverable provider attempt. All current /internal/* handlers use that
    generic transport, including its external upload endpoint.
    """
    if path.startswith("/internal/"):
        raise RegisteredInternalClaimError(
            "registered_internal_route_has_no_paid_attempt_authority"
        )


_SECURITY_HEADERS = {header.lower() for _, header in CLAIM_FIELDS.values()} | {
    "x-morpheuswire-internal-secret", "x-morpheuswire-usage-job-id",
    "x-morpheuswire-billing-item-id", "x-morpheuswire-user-id",
    "x-morpheuswire-project-id",
}


def assert_unique_security_headers(raw_headers: list[tuple[bytes, bytes]]) -> None:
    seen = set()
    for raw_name, raw_value in raw_headers:
        try:
            name = raw_name.decode("ascii").lower()
        except UnicodeDecodeError as exc:
            raise RegisteredInternalClaimError("internal security header is malformed") from exc
        if name not in _SECURITY_HEADERS:
            continue
        try:
            value = raw_value.decode("ascii")
        except UnicodeDecodeError as exc:
            raise RegisteredInternalClaimError("internal security header is malformed") from exc
        if name in seen or not value or value != value.strip() or "," in value:
            raise RegisteredInternalClaimError("internal security header is ambiguous")
        seen.add(name)


def _canonical_uuid_header(headers: Mapping[str, str], name: str, *, required: bool) -> str | None:
    from uuid import UUID
    raw = headers.get(name)
    if raw is None:
        if required:
            raise RegisteredInternalClaimError("registered usage attribution is missing")
        return None
    try:
        parsed = str(UUID(raw))
    except ValueError as exc:
        raise RegisteredInternalClaimError("registered usage attribution is malformed") from exc
    if parsed != raw:
        raise RegisteredInternalClaimError("registered usage attribution is noncanonical")
    return parsed


def _output_paths(body: Any):
    if isinstance(body, dict):
        for key, value in body.items():
            if key in {"output_path", "output_paths", "file_path", "input_path",
                       "image_path", "video_path", "previous_video_path",
                       "next_video_path", "reference_images"}:
                if value is None and key not in {"output_path", "output_paths", "file_path"}:
                    continue
                if isinstance(value, str):
                    yield value
                elif isinstance(value, list):
                    if not all(isinstance(entry, str) for entry in value):
                        raise RegisteredInternalClaimError("registered callback path list is malformed")
                    yield from value
                else:
                    raise RegisteredInternalClaimError("registered callback output path is malformed")
            elif isinstance(value, (dict, list)):
                yield from _output_paths(value)
    elif isinstance(body, list):
        for value in body:
            yield from _output_paths(value)


def _legacy_target_paths(body: Any):
    if isinstance(body, dict):
        for key, value in body.items():
            if key in {"output_path", "file_path"} and isinstance(value, str):
                yield value
            elif isinstance(value, (dict, list)):
                yield from _legacy_target_paths(value)
    elif isinstance(body, list):
        for value in body:
            yield from _legacy_target_paths(value)


def _assert_claim_outputs(body: Any, project_dir: Path) -> None:
    root = project_dir.resolve()
    for supplied in _output_paths(body):
        if not supplied or "\x00" in supplied:
            raise RegisteredInternalClaimError("registered callback output path is malformed")
        path = Path(supplied)
        if ".." in path.parts:
            raise RegisteredInternalClaimError("registered callback output escapes the held claim")
        candidate = path if path.is_absolute() else root / path
        resolved = candidate.resolve()
        if not resolved.is_relative_to(root):
            raise RegisteredInternalClaimError("registered callback output escapes the held claim")
        _assert_no_link_components(candidate, root)


def assert_registered_path(path: Path, project_dir: Path) -> None:
    _assert_claim_outputs({"file_path": str(path)}, project_dir)


def _assert_no_link_components(candidate: Path, root: Path) -> None:
    target = candidate if candidate.is_absolute() else root / candidate
    try:
        parts = target.absolute().relative_to(root.absolute()).parts
    except ValueError as exc:
        raise RegisteredInternalClaimError("registered callback path escapes claim") from exc
    cursor = root
    for part in parts:
        cursor = cursor / part
        if cursor.is_symlink() or (hasattr(cursor, "is_junction") and cursor.is_junction()):
            raise RegisteredInternalClaimError("registered callback path has a link")


def assert_claim_tree(projects_root: Path, project_dir: Path) -> None:
    base = projects_root.absolute()
    if base.is_symlink() or (hasattr(base, "is_junction") and base.is_junction()):
        raise RegisteredInternalClaimError("registered project root is linked")
    try:
        parts = project_dir.absolute().relative_to(base).parts
    except ValueError as exc:
        raise RegisteredInternalClaimError("registered claim root is outside projects root") from exc
    if len(parts) != 3 or parts[0] != ".registered_claims":
        raise RegisteredInternalClaimError("registered claim root is malformed")
    cursor = base
    for part in parts:
        cursor = cursor / part
        if cursor.is_symlink() or (hasattr(cursor, "is_junction") and cursor.is_junction()):
            raise RegisteredInternalClaimError("registered claim tree is linked")
    if not project_dir.resolve().is_relative_to(base.resolve()):
        raise RegisteredInternalClaimError("registered claim tree escapes projects root")


async def resolve_registered_internal_claim(
    headers: Mapping[str, str], body: Any, *, persistence: Any, projects_root: Path,
    internal_secret_verified: bool, server_project_dir: Path | None = None,
    require_server_authority: bool = False,
) -> Path | None:
    try:
        claim = claim_from_headers(headers)
    except ValueError as exc:
        raise RegisteredInternalClaimError(str(exc)) from exc
    if claim is None:
        if server_project_dir is None:
            raise RegisteredInternalClaimError("internal project identity is unavailable")
        server_root = server_project_dir.resolve()
        for supplied in _legacy_target_paths(body):
            path = Path(supplied)
            if ".." in path.parts:
                raise RegisteredInternalClaimError("legacy callback target escapes selected project")
            target = (path if path.is_absolute() else server_root / path).resolve()
            if not target.is_relative_to(server_root):
                raise RegisteredInternalClaimError("legacy callback target escapes selected project")
        if persistence is None and require_server_authority:
            raise RegisteredInternalClaimError("internal project classification unavailable")
        if persistence is not None:
            try:
                registered_project = await persistence.rpc(
                    "morpheuswire_registered_internal_project_requires_claim",
                    {"p_project_id": server_project_dir.name})
            except Exception as exc:
                raise RegisteredInternalClaimError("internal project classification unavailable") from exc
            if registered_project is True:
                raise RegisteredInternalClaimError("registered claim envelope is required")
        usage = _canonical_uuid_header(headers, "X-MorpheusWire-Usage-Job-Id", required=False)
        if headers.get("X-MorpheusWire-Billing-Item-Id") is not None and usage is None:
            raise RegisteredInternalClaimError("billing attribution requires a usage job")
        if usage and persistence is None:
            raise RegisteredInternalClaimError("registered usage classification unavailable")
        if usage:
            try:
                claimed_usage = await persistence.rpc(
                    "morpheuswire_registered_internal_usage_requires_claim",
                    {"p_usage_job_id": usage})
            except Exception as exc:
                raise RegisteredInternalClaimError("registered usage classification unavailable") from exc
            if claimed_usage is True:
                raise RegisteredInternalClaimError("registered claim envelope is required")
        # A legacy client may still use the normal published tree. It cannot
        # address a registered cold claim merely by supplying its absolute path.
        for supplied in _output_paths(body):
            if ".registered_claims" in Path(supplied).parts:
                raise RegisteredInternalClaimError("registered claim identity is required")
        return None
    if not internal_secret_verified or persistence is None:
        raise RegisteredInternalClaimError("registered callback authentication is unavailable")
    if server_project_dir is not None and server_project_dir.name != claim["project_id"]:
        raise RegisteredInternalClaimError("registered callback targets a different project")
    usage = _canonical_uuid_header(headers, "X-MorpheusWire-Usage-Job-Id", required=True)
    billing = _canonical_uuid_header(headers, "X-MorpheusWire-Billing-Item-Id", required=False)
    for name, actual in (("X-MorpheusWire-User-Id", claim["owner_id"]),
                         ("X-MorpheusWire-Project-Id", claim["project_id"])):
        forwarded = headers.get(name)
        if forwarded is not None and forwarded != actual:
            raise RegisteredInternalClaimError("registered callback auxiliary identity conflicts")
    try:
        accepted = await persistence.rpc("morpheuswire_validate_registered_internal_claim", {
            "p_job_id": claim["job_id"],
            "p_project_id": claim["project_id"],
            "p_owner_user_id": claim["owner_id"],
            "p_fence_token": claim["fence_token"],
            "p_fence_version": int(claim["fence_version"]),
            "p_input_revision": claim["input_revision"],
            "p_usage_job_id": usage,
            "p_billing_item_id": billing,
        })
    except Exception as exc:
        raise RegisteredInternalClaimError("registered callback authority check unavailable") from exc
    if accepted is not True:
        raise RegisteredInternalClaimError("registered callback claim is stale or unauthorized")
    root = registered_claim_root(projects_root, job_id=claim["job_id"],
        owner_id=claim["owner_id"], fence_token=claim["fence_token"],
        fence_version=int(claim["fence_version"]))
    project_dir = root / claim["project_id"]
    assert_claim_tree(projects_root, project_dir)
    if project_dir.resolve().parent != root.resolve() or not project_dir.is_dir():
        raise RegisteredInternalClaimError("registered claim tree is unavailable")
    _assert_claim_outputs(body, project_dir)
    return project_dir
