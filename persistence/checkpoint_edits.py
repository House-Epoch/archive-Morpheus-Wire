"""Stage bytes without publishing authority; final SQL RPC owns all pointers.

Route callers build the complete batch on a cloned tree. A successful stage is
not an accepted edit and must never replace the live local tree or asset index.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote
from uuid import UUID, uuid5

from core.windows_path import path_for_io, path_is_file, path_stat
from persistence.client import SupabaseRequestError


def _valid_logical_path(logical_path: str) -> bool:
    path = PurePosixPath(logical_path)
    return bool(logical_path and path.as_posix() == logical_path
        and not path.is_absolute() and ".." not in path.parts and "\\" not in logical_path
        and not re.search(r'[<>:"|?*\x00-\x1f]', logical_path)
        and not any(p.endswith((".", " ")) or re.fullmatch(
            r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", p) for p in path.parts))


async def stage_reviewed_asset(
    persistence: Any, *, project_id: str, owner_user_id: str, logical_path: str, content: bytes,
    asset_kind: str, bucket: str, content_type: str, mode: str = "human",
    metadata: dict[str, Any] | None = None, asset_id: str | None = None,
) -> dict[str, Any]:
    path = PurePosixPath(logical_path)
    if (not content or mode not in {"human", "compiler"}
        or not re.fullmatch(r"[a-zA-Z0-9_-]+", project_id)
        or not _valid_logical_path(logical_path)
        or logical_path.startswith(("source_files/", "ms/"))
        or bucket not in {persistence.settings.asset_bucket, persistence.settings.export_bucket}):
        raise ValueError("human_edit_staged_identity_invalid")
    digest = hashlib.sha256(content).hexdigest()
    suffix = path.suffix if re.fullmatch(r"\.[a-zA-Z0-9]+", path.suffix) else ""
    object_path = f"{project_id}/.objects/{mode}/{digest}{suffix}"
    try:
        await persistence._request("POST", f"/storage/v1/object/{quote(bucket, safe='')}/{quote(object_path, safe='/')}",
            content=content, headers=persistence._headers({"content-type": content_type,"x-upsert":"false","cache-control":"no-cache"}))
    except SupabaseRequestError as exc:
        if exc.status_code not in {400,409}: raise
        # An exact prior stage may have succeeded before its acknowledgement.
        # The readback below accepts only the original bytes, even on collision.
    observed = await persistence.download_storage_object(bucket,object_path)
    if len(observed)!=len(content) or hashlib.sha256(observed).hexdigest()!=digest:
        raise ValueError("human_edit_staged_bytes_mismatch")
    await persistence._request("POST","/rest/v1/rpc/morpheuswire_record_verified_staged_asset",
        headers=persistence._headers({"content-type":"application/json"}),
        json={"p_project_id":project_id,"p_owner_user_id":owner_user_id,"p_bucket":bucket,
            "p_object_path":object_path,"p_sha256":digest,"p_byte_size":len(content)})
    result = dict(logicalPath=logical_path, bucket=bucket, objectPath=object_path,
        sha256=digest, byteSize=len(content), assetKind=asset_kind,
        fileName=path.name, contentType=content_type, metadata=metadata or {})
    if asset_id is not None: result["assetId"] = asset_id
    return result


async def publish_human_edit(persistence: Any, *, project_id: str, owner_user_id: str,
    command_id: str, expected_approval_revision: int, expected_publication: dict[str, Any],
    expected_source_assets: list[dict[str, Any]], expected_source_context: dict[str, Any],
    changes: list[dict[str, Any]]) -> dict[str, Any]:
    """Exact request retries use the same command UUID and immutable payload."""
    response = await persistence._request("POST", "/rest/v1/rpc/morpheuswire_publish_human_edit",
        headers=persistence._headers({"content-type":"application/json"}),
        json={"p_project_id": project_id, "p_owner_user_id": owner_user_id,
            "p_command_id": command_id, "p_expected_approval_revision": expected_approval_revision,
            "p_expected_publication": expected_publication,
            "p_expected_source_assets": expected_source_assets,
            "p_expected_source_context": expected_source_context, "p_changes": changes})
    return response.json()


async def stage_compiler_publication_assets(
    persistence: Any, *, project_dir: Path, project_id: str, owner_user_id: str,
    command_id: str, operation: str, input_authoring_revision: str,
    output_authoring_revision: str, artifacts: list[dict[str, Any]],
) -> dict[str, Any]:
    """Stage an explicit producer artifact set without changing accepted pointers.

    Each spec has logicalPath, assetKind, bucket, contentType and prior (the
    exact indexed CAS identity, or null). The caller supplies authoritative
    revisions and a stable command UUID. SQL still verifies policy, source,
    fence, staged objects and terminal transition in the final transaction.
    """
    command = UUID(command_id)
    if project_dir.name != project_id:
        raise ValueError("compiler_publication_project_identity_invalid")
    root = path_for_io(project_dir, force=True).resolve(strict=True)
    if not operation or not input_authoring_revision or not output_authoring_revision:
        raise ValueError("compiler_publication_identity_invalid")
    if not artifacts or len(artifacts) > 100:
        raise ValueError("compiler_publication_artifacts_invalid")
    planned = []
    seen = set()
    # Validate and snapshot the entire bounded set before any Storage I/O.
    for spec in artifacts:
        if (not isinstance(spec, dict) or not all(isinstance(spec.get(k), str) and spec[k]
                for k in ("logicalPath", "assetKind", "bucket", "contentType"))
                or "prior" not in spec or (spec.get("metadata") is not None and not isinstance(spec["metadata"], dict))):
            raise ValueError("compiler_publication_artifacts_invalid")
        rel = spec["logicalPath"]
        if (not _valid_logical_path(rel) or rel.startswith(("source_files/", "ms/"))
                or rel in seen):
            raise ValueError("compiler_publication_path_invalid")
        seen.add(rel)
        local = path_for_io(root / rel, force=True).resolve(strict=True)
        if not local.is_relative_to(root) or not path_is_file(local):
            raise ValueError("compiler_publication_path_invalid")
        prior = spec["prior"]
        if prior is not None and (not isinstance(prior, dict) or not prior.get("assetId")):
            raise ValueError("compiler_publication_prior_invalid")
        asset_id = str(UUID(prior["assetId"])) if prior else str(uuid5(command, f"{project_id}/{rel}"))
        if path_stat(local).st_size == 0:
            raise ValueError("compiler_publication_empty_asset")
        content = path_for_io(local).read_bytes()
        if not content:
            raise ValueError("compiler_publication_empty_asset")
        if spec["bucket"] not in {persistence.settings.asset_bucket, persistence.settings.export_bucket}:
            raise ValueError("compiler_publication_bucket_invalid")
        planned.append((spec, content, asset_id))
    receipt = {"operation": operation, "projectId": project_id,
        "ownerUserId": owner_user_id, "inputAuthoringRevision": input_authoring_revision,
        "outputAuthoringRevision": output_authoring_revision, "artifacts": {}}
    changes = []
    for spec, content, asset_id in planned:
        staged = await stage_reviewed_asset(persistence, project_id=project_id,
            owner_user_id=owner_user_id, logical_path=spec["logicalPath"], content=content,
            asset_kind=spec["assetKind"], bucket=spec["bucket"], content_type=spec["contentType"],
            mode="compiler", metadata=spec.get("metadata"), asset_id=asset_id)
        receipt["artifacts"][spec["logicalPath"]] = {"assetId": asset_id,
            "sha256": staged["sha256"], "bytes": staged["byteSize"],
            "bucket": staged["bucket"], "objectPath": staged["objectPath"]}
        changes.append({"logicalPath": spec["logicalPath"], "prior": spec["prior"], "next": staged})
    return {"receipt": receipt, "changes": changes}


async def complete_checkpoint_pointer_publication(
    persistence: Any, *, command_id: str, transition: dict[str, Any],
    publication: dict[str, Any], expected_source_assets: list[dict[str, Any]],
    expected_source_context: dict[str, Any], changes: list[dict[str, Any]],
) -> dict[str, Any]:
    """Publish the staged batch and authentic fenced terminal receipt atomically."""
    response = await persistence._request("POST",
        "/rest/v1/rpc/morpheuswire_complete_checkpoint_pointer_publication",
        headers=persistence._headers({"content-type": "application/json"}),
        json={"p_command_id": command_id, "p_transition": transition,
            "p_publication": publication, "p_expected_source_assets": expected_source_assets,
            "p_expected_source_context": expected_source_context, "p_changes": changes})
    return response.json()
