"""Owner-scoped route bindings and strict SQL-backed workspace mirrors.

Only registered database policy can admit a human edit. Local files are a
replaceable read cache; they never supply publication authority.
"""
from __future__ import annotations

import asyncio
import contextvars
import copy
import hashlib
import json
import logging
import mimetypes
import os
import re
import threading
from functools import wraps
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID
from fastapi import HTTPException

from core.cloud_errors import SupabaseRequestError
from core.logging import log_event
from core.windows_path import path_for_io, path_is_file, path_write_bytes_atomic
from persistence.assets.core import ASSET_SCAFFOLD_KINDS, guess_asset_kind, is_scaffold_hydrate_path
from web.checkpoint_edit_publication import CheckpointEditPublisher, _path, fail
from web.workspace_snapshot import build_workspace_snapshot
from web.workspace_state import invalidate_workspace_snapshot_cache


_forwarded_actor: contextvars.ContextVar[tuple[str, bool]] = contextvars.ContextVar("checkpoint_edit_actor", default=("", False))
_async_locks: dict[str, asyncio.Lock] = {}
_mirror_locks: dict[str, threading.RLock] = {}
_lock_guard = threading.Lock()
_approval_columns = {"skeletonApprovedAt": "skeleton_approved_at", "preAssetsApprovedAt": "pre_assets_approved_at",
    "referencesApprovedAt": "references_approved_at", "scriptApprovedAt": "script_approved_at",
    "timelineApprovedAt": "timeline_approved_at", "videoApprovedAt": "video_approved_at"}


async def checkpoint_actor_middleware(request, call_next):
    # The trusted gateway supplies these headers. Capturing the explicit
    # forwarded actor prevents sidecar's spawn-owner fallback authorizing an
    # otherwise unidentified edit. Shared-view owner forwarding is excluded.
    token = _forwarded_actor.set((str(request.headers.get("x-morpheuswire-user-id") or "").strip(),
        request.headers.get("x-morpheuswire-observer") == "1"))
    try:
        return await call_next(request)
    finally:
        _forwarded_actor.reset(token)


def explicit_sidecar_actor(request_user: dict[str, Any]) -> str:
    actor, observer = _forwarded_actor.get()
    if observer:
        fail("human_edit_observer_forbidden", 403)
    if not actor or actor != str(request_user.get("id") or "").strip():
        fail("human_edit_authenticated_actor_required", 401)
    return actor


def project_refresh_lock(project_dir: Path) -> asyncio.Lock:
    key = str(path_for_io(project_dir, force=True).resolve())
    # Async locks are used only by this process's event loop, including the
    # ordinary scaffold refresh wrapper. No owner is captured globally.
    with _lock_guard:
        return _async_locks.setdefault(key, asyncio.Lock())


@contextmanager
def project_mirror_lock(project_dir: Path):
    key = str(path_for_io(project_dir, force=True).resolve())
    with _lock_guard:
        lock = _mirror_locks.setdefault(key, threading.RLock())
    with lock:
        yield


def serialize_workspace_snapshot(project_dir_for: Callable[[str], Path]):
    def decorate(fn):
        @wraps(fn)
        def read(project_id, *args, **kwargs):
            with project_mirror_lock(project_dir_for(project_id)):
                return fn(project_id, *args, **kwargs)
        return read
    return decorate


@dataclass(frozen=True)
class RegisteredEditPolicies:
    rows: tuple[dict[str, str], ...]
    patterns: tuple[re.Pattern, ...]

    @classmethod
    async def load(cls, persistence):
        try:
            rows = await persistence.select_rows("morpheuswire_human_edit_policy", filters={"order": "path_pattern.asc"})
        except SupabaseRequestError as exc:
            if exc.status_code == 404 and exc.postgrest_code == "PGRST205":
                raise HTTPException(503, detail={
                    "code": "checkpoint_schema_not_ready", "retryable": False,
                    "phase": "checkpoint_registry_read", "action": "wait_for_service_repair",
                    "message": "This step is temporarily unavailable.",
                }) from exc
            raise
        allowed_buckets = {persistence.settings.asset_bucket, persistence.settings.export_bucket}
        normalized, patterns = [], []
        for row in rows:
            pattern = row.get("path_pattern")
            kind, bucket, gate = row.get("asset_kind"), row.get("storage_bucket"), row.get("gate")
            if (not isinstance(pattern, str) or not pattern.startswith("^") or not pattern.endswith("$")
                or not isinstance(kind, str) or not re.fullmatch(r"[a-z][a-z0-9_]+", kind)
                or bucket not in allowed_buckets or gate not in {"skeleton", "pre_assets", "references", "script", "timeline", "video"}
                # SQL ARE/Python extensions differ. Reviewed registrations use
                # ordinary anchored patterns; unknown dialects fail closed.
                or "(?" in pattern or "[[:" in pattern):
                fail("human_edit_registered_policy_invalid")
            try:
                compiled = re.compile(pattern)
            except re.error:
                fail("human_edit_registered_policy_invalid")
            normalized.append(dict(path_pattern=pattern, asset_kind=kind, storage_bucket=bucket, gate=gate))
            patterns.append(compiled)
        return cls(tuple(normalized), tuple(patterns))

    def for_path(self, logical_path: str) -> dict[str, str] | None:
        matches = [row for row, pattern in zip(self.rows, self.patterns) if pattern.fullmatch(logical_path)]
        if len(matches) > 1:
            fail("human_edit_registered_policy_ambiguous")
        if not matches:
            return None
        row = matches[0]
        return dict(asset_kind=row["asset_kind"], bucket=row["storage_bucket"],
            content_type=mimetypes.guess_type(logical_path)[0] or "application/octet-stream")


def _index(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    result = {}
    for row in rows:
        logical_path = row.get("logical_path")
        if not isinstance(logical_path, str) or logical_path in result:
            fail("human_edit_index_identity_invalid")
        result[logical_path] = row
    return result


def _identity(rows: list[dict[str, Any]]) -> dict[str, tuple]:
    return {path: tuple(row.get(k) for k in ("id", "asset_kind", "storage_bucket", "storage_object_path", "checksum_sha256", "byte_size", "metadata"))
        for path, row in _index(rows).items()}


def _contained(project_dir: Path, logical_path: str) -> Path:
    target = _path(project_dir, logical_path)
    # A preexisting directory symlink/junction must not redirect an accepted
    # cache write or obsolete-file removal outside this exact project cache.
    root = path_for_io(project_dir, force=True).resolve()
    resolved = path_for_io(target, force=True).resolve()
    if not resolved.is_relative_to(root):
        fail("human_edit_cache_path_escape")
    return target


def _sql_coordination_path(rel: str) -> bool:
    # Scope, graph aliases and packaged handoff/revision text are SQL mirrors.
    # Ingestion files and purchased media/scratch remain outside this cleanup.
    namespace = rel == "source_files/onboarding_config.json" or rel.startswith(("graph/", "creative_output/", "story_atom/"))
    return (namespace and Path(rel).suffix.lower() in {".json", ".txt", ".md"}
        and guess_asset_kind(rel) in ASSET_SCAFFOLD_KINDS and is_scaffold_hydrate_path(rel))


def _local_sql_owned_paths(project_dir: Path, policies: RegisteredEditPolicies) -> set[str]:
    root = path_for_io(project_dir, force=True)
    found, count = set(), 0
    for directory, folders, filenames in os.walk(root, followlinks=False):
        parent = Path(directory)
        folders[:] = [name for name in folders if name not in {".git", "node_modules", "__pycache__"}
            and not (parent / name).is_symlink()
            and not getattr(parent / name, "is_junction", lambda: False)()]
        for name in filenames:
            count += 1
            if count > 50_000:
                fail("human_edit_cache_scan_bound_exceeded")
            rel = (parent / name).relative_to(root).as_posix()
            if policies.for_path(rel) or _sql_coordination_path(rel):
                _contained(project_dir, rel)
                found.add(rel)
    return found


async def accepted_native_projection(persistence, project_id: str, actor_user_id: str,
                                     project_dir: Path, snapshot: dict[str, Any]) -> dict[str, Any]:
    from pipeline.production.runs import production_director_enabled
    if not production_director_enabled():
        return snapshot
    from pipeline.production.output import apply_production_projection
    from pipeline.storyatom.consumption import resolve_presentation_revision
    from web.production_output import project_production_output
    revision, _source, _available = await asyncio.to_thread(resolve_presentation_revision, project_dir)
    # Use the existing accepted-output reader with the exact authored revision
    # from the strictly verified local mirror; no inferred producer authority.
    projection = await project_production_output(persistence, project_id=project_id,
        user_id=actor_user_id, authoring_revision=revision)
    if projection is not None and not revision:
        fail("human_edit_native_authoring_revision_unavailable")
    return apply_production_projection(snapshot, projection)


def reviewed_dispatch_intent(project_dir: Path, review: dict[str, Any]) -> dict[str, Any]:
    """Preserve root368d5233's observed Script successor intent exactly.

    Called only after verified indexed onboarding/scope bytes replace the
    mirror. This selects requested successors; it does not mint admission.
    """
    from pipeline.project_runtime_config import read_project_scopes
    from pipeline.production.runs import production_director_enabled
    result = copy.deepcopy(review)
    script = (result.get("gates") or {}).get("script")
    if isinstance(script, dict) and isinstance(script.get("evidence"), dict):
        scopes = read_project_scopes(project_dir)
        if production_director_enabled() and scopes != ["comic"]:
            dispatch = ["production_prepare", "frame_generation"]
        elif set(scopes) & {"film", "short_story", "trailer", "music_video"}:
            dispatch = ["frame_generation"]
        else:
            dispatch = []
        script["evidence"]["dispatch_jobs"] = dispatch
    return result


@dataclass(frozen=True)
class CheckpointEditRuntime:
    get_persistence: Callable[[], Any]
    snapshot_factory: Callable[[str, Path], dict[str, Any]] = build_workspace_snapshot
    snapshot_transform: Callable[..., Awaitable[dict[str, Any]]] = accepted_native_projection

    async def refresh_registered_cache_locked(self, *, project_id: str, actor_user_id: str, project_dir: Path) -> bool:
        """Ordinary read refresh under the caller's shared project lock.

        Once reviewed policy is installed, avoid the legacy merge/overlay
        writer entirely. This read method does not admit any human command.
        """
        persistence = self.get_persistence()
        if persistence is None:
            return False
        try:
            policies = await RegisteredEditPolicies.load(persistence)
        except HTTPException as exc:
            if isinstance(exc.detail, dict) and exc.detail.get("code") == "checkpoint_schema_not_ready":
                exc.detail = {**exc.detail, "projectId": project_id}
                log_event(logging.getLogger(__name__), logging.ERROR, "checkpoint_schema_not_ready",
                    project_id=project_id, phase="checkpoint_registry_read",
                    required_object="morpheuswire_human_edit_policy", postgrest_code="PGRST205",
                    provider_submission="not_performed_by_registry_read",
                    payment_action="not_performed_by_registry_read", outcome_scope="registry_read_only",
                    persistence_state="registry_read_failed",
                    build_revision=os.getenv("RAILWAY_GIT_COMMIT_SHA") or None)
            raise
        if not policies.rows:
            return False
        await self._owner(persistence, project_id, actor_user_id)
        rows = await persistence.list_project_assets(project_id)
        await self._refresh(persistence, project_id, actor_user_id, project_dir, policies, set(_index(rows)))
        return True

    async def _owner(self, persistence, project_id: str, actor_user_id: str) -> dict[str, Any]:
        try:
            UUID(actor_user_id)
        except (ValueError, TypeError, AttributeError):
            fail("human_edit_authenticated_actor_required", 401)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", project_id):
            fail("human_edit_project_identity_invalid", 400)
        rows = await persistence.select_rows("user_projects", filters={"id": f"eq.{project_id}"})
        if len(rows) != 1 or rows[0].get("owner_user_id") != actor_user_id:
            fail("approval_owner_or_project_mismatch", 403)
        return rows[0]

    async def _authority(self, persistence, project_id, actor_user_id):
        publisher = CheckpointEditPublisher(persistence, actor_user_id, lambda _: None, None)
        return await publisher.authority(project_id)

    async def _review(self, persistence, project_id, actor_user_id):
        response = await persistence._request("POST", "/rest/v1/rpc/morpheuswire_checkpoint_review",
            headers=persistence._headers({"content-type": "application/json"}),
            json={"p_project_id": project_id, "p_actor_user_id": actor_user_id})
        review = response.json()
        if not isinstance(review, dict) or not isinstance(review.get("gates"), dict) or not isinstance(review.get("approvals"), dict):
            fail("human_edit_approval_projection_invalid")
        return review

    async def _refresh(self, persistence, project_id: str, actor_user_id: str, project_dir: Path,
                       policies: RegisteredEditPolicies, prior_paths: set[str]) -> dict[str, Any]:
        for _attempt in range(3):
            project = await self._owner(persistence, project_id, actor_user_id)
            authority = await self._authority(persistence, project_id, actor_user_id)
            review = await self._review(persistence, project_id, actor_user_id)
            if review.get("approvalRevision") != authority.get("approvalRevision") or project.get("approval_revision") != authority.get("approvalRevision"):
                continue
            rows = await persistence.list_project_assets(project_id)
            indexed = _index(rows)
            downloaded = {}
            for rel, row in indexed.items():
                policy = policies.for_path(rel)
                scaffold = row.get("asset_kind") in ASSET_SCAFFOLD_KINDS and is_scaffold_hydrate_path(rel)
                if not policy and not scaffold:
                    continue
                _contained(project_dir, rel)
                if policy and (row.get("asset_kind") != policy["asset_kind"] or row.get("storage_bucket") != policy["bucket"]):
                    fail("human_edit_index_policy_mismatch")
                if (not isinstance(row.get("checksum_sha256"), str) or not re.fullmatch(r"[a-f0-9]{64}", row["checksum_sha256"])
                    or type(row.get("byte_size")) is not int or row["byte_size"] < 0
                    or row.get("storage_bucket") not in {persistence.settings.asset_bucket, persistence.settings.export_bucket}
                    or not row.get("storage_object_path")):
                    fail("human_edit_index_identity_invalid")
                data = await persistence.download_storage_object(row["storage_bucket"], row["storage_object_path"])
                if len(data) != row["byte_size"] or hashlib.sha256(data).hexdigest() != row["checksum_sha256"]:
                    fail("human_edit_indexed_bytes_mismatch")
                downloaded[rel] = data
            # Re-read complete index and exact authority before any replacement.
            checked_rows = await persistence.list_project_assets(project_id)
            checked_authority = await self._authority(persistence, project_id, actor_user_id)
            checked_review = await self._review(persistence, project_id, actor_user_id)
            checked_project = await self._owner(persistence, project_id, actor_user_id)
            checked_policies = await RegisteredEditPolicies.load(persistence)
            if (_identity(rows) != _identity(checked_rows) or authority != checked_authority
                or project != checked_project or review != checked_review or policies.rows != checked_policies.rows):
                policies = checked_policies
                continue
            # A replica may have missed an earlier deletion entirely. Every
            # registered live cache path is SQL-owned, so also discard stale
            # protected files absent from the current complete index.
            obsolete = {rel for rel in (prior_paths | _local_sql_owned_paths(project_dir, policies)) - set(indexed)
                if policies.for_path(rel) or _sql_coordination_path(rel)}
            approvals = {key: checked_project[column] for key, column in _approval_columns.items() if checked_project.get(column)}

            def replace_cache():
                with project_mirror_lock(project_dir):
                    for rel, data in downloaded.items():
                        path_write_bytes_atomic(_contained(project_dir, rel), data)
                    for rel in obsolete:
                        target = _contained(project_dir, rel)
                        if path_is_file(target):
                            path_for_io(target).unlink()
                    # Canonical project-row approvals are a cache projection.
                    # They override an older indexed UI ledger after SQL has
                    # withdrawn approval; this never writes the SQL index.
                    state_path = _contained(project_dir, "logs/ui_workspace_state.json")
                    state = json.loads(path_for_io(state_path).read_text(encoding="utf-8")) if path_is_file(state_path) else {}
                    if not isinstance(state, dict):
                        fail("human_edit_workspace_projection_invalid")
                    state["approvals"] = approvals
                    state["approvalRevision"] = authority["approvalRevision"]
                    path_write_bytes_atomic(state_path, (json.dumps(state, indent=2, ensure_ascii=False) + "\n").encode())
                    invalidate_workspace_snapshot_cache(project_dir)
                    snapshot = self.snapshot_factory(project_id, project_dir)
                    snapshot.setdefault("workflow", {})["approvals"] = copy.deepcopy(approvals)
                    snapshot["workflow"]["approvalRevision"] = authority["approvalRevision"]
                    snapshot["approvalAuthority"] = reviewed_dispatch_intent(project_dir, review)
                    return snapshot

            snapshot = await asyncio.to_thread(replace_cache)
            snapshot = await self.snapshot_transform(persistence, project_id, actor_user_id, project_dir, snapshot)
            # If another SQL writer advanced while the local mirror changed,
            # never expose its new authority beside the older projection.
            final_rows = await persistence.list_project_assets(project_id)
            final_authority = await self._authority(persistence, project_id, actor_user_id)
            final_review = await self._review(persistence, project_id, actor_user_id)
            final_project = await self._owner(persistence, project_id, actor_user_id)
            if (_identity(checked_rows) == _identity(final_rows) and checked_authority == final_authority
                and checked_project == final_project and checked_review == final_review):
                return {"workspace": snapshot, "authority": {**authority, "ownerUserId": actor_user_id,
                    "humanEditPolicies": list(policies.rows)}}
            prior_paths.update(indexed)
        fail("human_edit_refresh_authority_changed")

    async def paired_workspace(self, *, project_id: str, actor_user_id: str, project_dir: Path) -> dict[str, Any]:
        persistence = self.get_persistence()
        if persistence is None:
            fail("human_edit_publication_unavailable")
        async with project_refresh_lock(project_dir):
            await self._owner(persistence, project_id, actor_user_id)
            policies = await RegisteredEditPolicies.load(persistence)
            rows = await persistence.list_project_assets(project_id)
            return await self._refresh(persistence, project_id, actor_user_id, project_dir, policies, set(_index(rows)))

    async def publish(self, *, project_id: str, actor_user_id: str, project_dir: Path, **kwargs) -> dict[str, Any]:
        persistence = self.get_persistence()
        if persistence is None:
            fail("human_edit_publication_unavailable")
        async with project_refresh_lock(project_dir):
            await self._owner(persistence, project_id, actor_user_id)
            policies = await RegisteredEditPolicies.load(persistence)
            rows = await persistence.list_project_assets(project_id)
            prior_paths = set(_index(rows))
            # Include this immutable command's former paths on exact replay.
            # This is existing SQL evidence, not a second cache authority log.
            commands = await persistence.select_rows("morpheuswire_checkpoint_commands", filters={
                "project_id": f"eq.{project_id}", "command_id": f"eq.{kwargs.get('command_id', '')}"})
            for command in commands:
                if command.get("action") == "human_edit" and command.get("actor_user_id") == actor_user_id:
                    prior_paths.update(x["logicalPath"] for x in (command.get("evidence") or {}).get("changes", []) if x.get("logicalPath"))
            async def refresh(pid):
                pair = await self._refresh(persistence, pid, actor_user_id, project_dir, policies, prior_paths)
                return pair["workspace"]
            publisher = CheckpointEditPublisher(persistence, actor_user_id, policies.for_path, refresh)
            return await publisher.publish(project_id=project_id, **kwargs)
