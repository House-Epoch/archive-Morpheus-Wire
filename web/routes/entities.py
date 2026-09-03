from __future__ import annotations

import asyncio
import json
import logging
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field

# An operator uploading one photograph usually means it for more than one card:
# the same actor is the same person in every wardrobe state of an age branch.
# Uploading once per state meant re-picking the same file five times, and any
# state they got bored before reaching rendered a generated interpretation of a
# person whose photograph was already on file.
MAX_APPLY_STATE_TARGETS = 64


class UIEntityCreateRequest(BaseModel):
    type: str
    name: str
    description: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class UIEntityUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True)
class EntityRouteDependencies:
    assert_project: Callable[[str], Path]
    workspace_snapshot: Callable[[str], dict[str, Any]]
    project_entity_by_id: Callable[[str, str], dict[str, Any]]
    create_graph_node: Callable[..., dict[str, Any]]
    patch_graph_node: Callable[..., Any]
    delete_graph_node: Callable[..., Any]
    save_entity_upload_as_png: Callable[..., tuple[Path, list[str]]]
    save_entity_state_upload_as_png: Callable[[Path, str, bytes], Path]
    resolve_entity_state_upload: Callable[[Path, str, str, str], tuple[str, str] | None]
    attach_entity_image: Callable[..., Any]
    attach_entity_state_image: Callable[..., Any]
    sync_project_asset_if_needed: Callable[[Path, str | Path], Awaitable[dict[str, Any] | None]]
    sync_story_atom_graph_edit: Callable[[Path], Awaitable[None]]
    delete_stale_project_assets_if_needed: Callable[[Path, list[str]], Awaitable[None]]
    queue_execution_enabled: Callable[[], bool]
    active_queue_jobs: Callable[[str], Awaitable[list[dict[str, Any]] | None]]
    cancel_queue_job: Callable[..., Awaitable[None]]
    ui_pipeline_jobs: dict[str, dict[str, Any]]
    cancel_ui_pipeline_job: Callable[..., Awaitable[None]]
    sync_context_review_if_needed: Callable[[], Awaitable[None]]
    ensure_pipeline_catchup: Callable[[str], Awaitable[None]]
    project_file_url: Callable[[str | Path], str]
    log: Callable[..., None]
    log_exception: Callable[..., None]
    log_event: Callable[..., None]


def _parse_apply_state_tags(raw: str | None) -> list[str]:
    """Parse the multipart ``apply_state_tags`` field into ordered tags.

    Accepts a JSON array (what the Studio modal sends) or a comma-separated
    list, so the endpoint stays usable by hand. Order is preserved and
    duplicates collapse — the caller applies one image per state and a repeated
    tag would otherwise version the previous write aside for no reason.
    """
    text = str(raw or "").strip()
    if not text:
        return []
    values: list[Any]
    if text.startswith("["):
        try:
            parsed = json.loads(text)
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail=f"apply_state_tags is not valid JSON: {exc}"
            ) from exc
        if not isinstance(parsed, list):
            raise HTTPException(
                status_code=400, detail="apply_state_tags must be a JSON array of tags"
            )
        values = parsed
    else:
        values = text.split(",")

    tags: list[str] = []
    for value in values:
        tag = str(value or "").strip()
        # A state tag addresses a graph node, never a path. Reject separators
        # outright rather than relying on the resolver downstream to notice.
        if not tag or "/" in tag or "\\" in tag or ".." in tag:
            continue
        if tag not in tags:
            tags.append(tag)
    if len(tags) > MAX_APPLY_STATE_TARGETS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"apply_state_tags carries {len(tags)} targets; "
                f"the maximum is {MAX_APPLY_STATE_TARGETS}"
            ),
        )
    return tags


def _version_aside(target: Path) -> str:
    """Move a superseded upload target to a versioned sibling (never delete).

    Mirrors ``EnsembleMediaRuntime._version_aside``. Applying an upload across
    an age branch can land on states that already carry an image, and the
    operator's previous pick is not this feature's to destroy.
    """
    if not target.exists():
        return ""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    sibling = target.with_name(f"{target.stem}_replaced_{stamp}{target.suffix}")
    counter = 1
    while sibling.exists():
        sibling = target.with_name(
            f"{target.stem}_replaced_{stamp}_{counter}{target.suffix}"
        )
        counter += 1
    shutil.move(str(target), str(sibling))
    return sibling.name


async def _apply_upload_to_states(
    deps: EntityRouteDependencies,
    project_dir: Path,
    *,
    entity_type: str,
    entity_id: str,
    raw_bytes: bytes,
    state_tags: list[str],
    already_applied: set[str],
) -> list[dict[str, Any]]:
    """Write one uploaded image onto each additional state, reporting per target.

    A failure on one state does NOT abort the rest: the primary upload has
    already succeeded by the time this runs, and losing four good writes
    because the fifth state was renamed out from under the request would be
    worse than a partial apply the response names precisely.
    """
    results: list[dict[str, Any]] = []
    for tag in state_tags:
        if tag in already_applied or tag in {"", "base", "default"}:
            continue
        already_applied.add(tag)
        entry: dict[str, Any] = {"stateTag": tag, "applied": False}
        try:
            resolved = deps.resolve_entity_state_upload(
                project_dir, entity_type, entity_id, tag
            )
            if resolved is None:
                entry["error"] = "state not found"
                results.append(entry)
                continue
            rel_path, state_label = resolved

            def _write_state() -> Path:
                """Version aside, decode, re-encode and tag — all blocking."""
                replaced = _version_aside(project_dir / rel_path)
                if replaced:
                    # Record the rename the moment it succeeds. If the write
                    # below then raises, this is the only name under which the
                    # operator's previous image still exists — reporting just
                    # the error would leave them unable to find it.
                    entry["replaced"] = replaced
                written = deps.save_entity_state_upload_as_png(
                    project_dir, rel_path, raw_bytes
                )
                deps.attach_entity_state_image(
                    project_dir,
                    entity_type,
                    entity_id,
                    tag,
                    written,
                    modified_by="ui_upload",
                )
                try:
                    from media.image_tagger import tag_image

                    tag_image(written, state_label, project_dir, force=True)
                except Exception as exc:  # noqa: BLE001 - tagging is advisory
                    deps.log(
                        "ImageTagger", f"Inline tag failed for upload {written.name}: {exc}"
                    )
                return written

            # PIL decode/re-encode plus tagging, up to MAX_APPLY_STATE_TARGETS
            # times, would otherwise stall the event loop for the whole fan-out.
            # Still sequential: the versioned filenames and the tag manifest are
            # shared state, and racing them is how two states collide on one.
            target = await asyncio.to_thread(_write_state)
            await deps.sync_project_asset_if_needed(
                project_dir, target.relative_to(project_dir)
            )
            entry.update(
                {
                    "applied": True,
                    "label": state_label,
                    "path": rel_path,
                    "imageUrl": deps.project_file_url(target.relative_to(project_dir)),
                }
            )
        except (ValueError, KeyError) as exc:
            entry["error"] = str(exc) or type(exc).__name__
        except Exception as exc:  # noqa: BLE001 - one bad state must not sink the rest
            entry["error"] = f"{type(exc).__name__}: {exc}"
            deps.log_exception(
                "EntityStateUpload",
                f"apply-to-state failed for {entity_id}:{tag}",
            )
        results.append(entry)
    return results


async def _cancel_downstream_jobs_for_reference_upload(
    deps: EntityRouteDependencies,
    project_id: str,
    request: Request,
) -> list[str]:
    reason = "Reference image uploaded; downstream generation will restart with the latest source."
    cancelled: list[str] = []
    if deps.queue_execution_enabled():
        try:
            active_jobs = await deps.active_queue_jobs(project_id) or []
        except Exception as exc:  # noqa: BLE001 - queue cleanup is advisory
            deps.log_exception(
                "Queue",
                "reference_upload_active_jobs_lookup_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
            )
            return cancelled
        for job in active_jobs:
            target_phase = int(job.get("target_phase") or 0)
            status = str(job.get("status") or "").strip().lower()
            if target_phase < 4 or status not in {"queued", "running"}:
                continue
            try:
                await deps.cancel_queue_job(
                    job,
                    reason=reason,
                    request=request,
                    invalidate=False,
                )
                cancelled.append(str(job.get("job_key") or ""))
            except Exception as exc:  # noqa: BLE001 - queue cleanup is advisory
                deps.log_exception(
                    "Queue",
                    "reference_upload_downstream_cancel_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    job_key=str(job.get("job_key") or ""),
                    target_phase=target_phase,
                )
        return cancelled

    for job in list(deps.ui_pipeline_jobs.values()):
        target_phase = int(job.get("targetPhase") or 0)
        status = str(job.get("status") or "").strip().lower()
        if target_phase < 4 or status not in {"queued", "running"}:
            continue
        try:
            await deps.cancel_ui_pipeline_job(job, reason=reason, invalidate=False)
            cancelled.append(str(job.get("id") or ""))
        except Exception as exc:  # noqa: BLE001 - local job cleanup is advisory
            deps.log_exception(
                "UIJob",
                "reference_upload_downstream_cancel_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
                job_id=str(job.get("id") or ""),
                target_phase=target_phase,
            )
    return cancelled


def _entity_id_from_created(created: dict[str, Any]) -> str:
    return str(
        created.get("cast_id")
        or created.get("location_id")
        or created.get("prop_id")
        or ""
    )


def create_entity_router(deps: EntityRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{project_id}/entities")
    async def get_project_entities(project_id: str) -> Any:
        return deps.workspace_snapshot(project_id)["entities"]

    @router.get("/api/projects/{project_id}/entities/{entity_id}")
    async def get_project_entity(project_id: str, entity_id: str) -> dict[str, Any]:
        deps.assert_project(project_id)
        return deps.project_entity_by_id(project_id, entity_id)

    @router.post("/api/projects/{project_id}/entities")
    async def create_project_entity(
        project_id: str,
        req: UIEntityCreateRequest,
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        try:
            created = deps.create_graph_node(
                project_dir,
                req.type,
                {
                    "name": req.name,
                    "description": req.description,
                    "metadata": req.metadata,
                },
                modified_by="ui_create",
            )
            await deps.sync_story_atom_graph_edit(project_dir)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        entity_id = _entity_id_from_created(created)
        await deps.sync_context_review_if_needed()
        await deps.ensure_pipeline_catchup(project_id)
        return deps.project_entity_by_id(project_id, entity_id)

    @router.put("/api/projects/{project_id}/entities/{entity_id}")
    async def update_project_entity(
        project_id: str,
        entity_id: str,
        req: UIEntityUpdateRequest,
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        entity = deps.project_entity_by_id(project_id, entity_id)
        node_type = entity["type"]
        metadata = req.metadata if isinstance(req.metadata, dict) else {}
        updates: dict[str, Any] = {}
        if req.name is not None:
            if node_type == "cast":
                updates["name"] = req.name
                updates["display_name"] = req.name
                updates["source_name"] = req.name
            else:
                updates["name"] = req.name
        if req.description is not None:
            if node_type == "cast":
                updates["personality"] = req.description
            elif node_type == "location":
                updates["description"] = req.description
            else:
                updates["description"] = req.description

        if metadata:
            if node_type == "cast":
                identity_updates = {}
                raw_identity = metadata.get("identity") if isinstance(metadata.get("identity"), dict) else {}
                for field in (
                    "age_descriptor",
                    "gender",
                    "ethnicity",
                    "head",
                    "eyes",
                    "hair",
                    "face",
                    "skin",
                    "build",
                    "stature",
                    "upperbody",
                    "lowerbody",
                ):
                    if field in raw_identity:
                        identity_updates[field] = raw_identity.get(field)
                    elif field in metadata:
                        identity_updates[field] = metadata.get(field)
                if "appearance" in metadata and not any(
                    field in identity_updates
                    for field in ("head", "eyes", "hair", "face", "build", "stature", "upperbody", "lowerbody")
                ):
                    identity_updates["head"] = metadata.get("appearance")
                if identity_updates:
                    updates["identity"] = identity_updates
                if "story_summary" in metadata:
                    updates["story_summary"] = metadata.get("story_summary")
            elif node_type == "location":
                for field in (
                    "size",
                    "structures",
                    "appearance",
                    "views",
                    "northfacing",
                    "southfacing",
                    "eastfacing",
                    "westfacing",
                ):
                    if field in metadata:
                        updates[field] = metadata.get(field)
                if "story_summary" in metadata:
                    updates["story_summary"] = metadata.get("story_summary")
            elif node_type == "prop":
                for field in ("appearance", "use"):
                    if field in metadata:
                        updates[field] = metadata.get(field)
                if "story_summary" in metadata:
                    updates["story_summary"] = metadata.get("story_summary")

        try:
            deps.patch_graph_node(project_dir, node_type, entity_id, updates, modified_by="ui_entity_update")
            await deps.sync_story_atom_graph_edit(project_dir)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"{node_type}:{entity_id} not found") from exc
        await deps.sync_context_review_if_needed()
        await deps.ensure_pipeline_catchup(project_id)
        return deps.project_entity_by_id(project_id, entity_id)

    @router.delete("/api/projects/{project_id}/entities/{entity_id}")
    async def delete_project_entity(project_id: str, entity_id: str) -> dict[str, bool]:
        project_dir = deps.assert_project(project_id)
        entity = deps.project_entity_by_id(project_id, entity_id)
        try:
            deps.delete_graph_node(project_dir, entity["type"], entity_id, modified_by="ui_delete")
            await deps.sync_story_atom_graph_edit(project_dir)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"{entity['type']}:{entity_id} not found") from exc
        await deps.sync_context_review_if_needed()
        await deps.ensure_pipeline_catchup(project_id)
        return {"ok": True}

    @router.delete("/api/projects/{project_id}/entities/{entity_id}/reference")
    async def clear_project_entity_reference(
        project_id: str,
        entity_id: str,
        state_tag: str | None = Query(None),
    ) -> dict[str, Any]:
        """Unoccupy a base or state plate. The story node stays."""
        from web.workspace_graph import clear_entity_reference

        project_dir = deps.assert_project(project_id)
        entity = deps.project_entity_by_id(project_id, entity_id)
        entity_type = str(entity.get("type") or "cast")
        target_id = entity_id
        target_state = str(state_tag or "").strip() or None
        if entity_type == "cast_age" and not target_state:
            metadata = entity.get("metadata") if isinstance(entity.get("metadata"), dict) else {}
            parent_id = str(
                entity.get("parentId") or metadata.get("parent_cast_id") or ""
            ).strip()
            sibling_ages = [
                item
                for item in (deps.workspace_snapshot(project_id).get("entities") or [])
                if isinstance(item, dict)
                and str(item.get("type") or "") == "cast_age"
                and str(
                    item.get("parentId")
                    or (item.get("metadata") or {}).get("parent_cast_id")
                    or ""
                ).strip()
                == parent_id
            ]
            if parent_id and len(sibling_ages) <= 1:
                target_id = parent_id
                entity_type = "cast"
        elif entity_type == "cast_variant":
            metadata = entity.get("metadata") if isinstance(entity.get("metadata"), dict) else {}
            parent_id = str(
                entity.get("parentId") or metadata.get("parent_cast_id") or ""
            ).strip()
            variant_tag = str(entity.get("tag") or "").strip()
            if not parent_id:
                raise HTTPException(status_code=400, detail="Cast state card is missing its parent")
            target_id = parent_id
            entity_type = "cast"
            target_state = target_state or variant_tag
        try:
            result = clear_entity_reference(
                project_dir, entity_type, target_id, target_state
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        await deps.sync_context_review_if_needed()
        await deps.ensure_pipeline_catchup(project_id)
        return result

    @router.post("/api/projects/{project_id}/entities/{entity_id}/upload")
    async def upload_entity_image(
        project_id: str,
        entity_id: str,
        request: Request,
        image: UploadFile = File(...),
        label: str | None = Form(None),
        state_tag: str | None = Form(None),
        # Additional states this one image should occupy — the Studio
        # apply-to-states popup sends the branch the operator ticked.
        apply_state_tags: str | None = Form(None),
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        entity = deps.project_entity_by_id(project_id, entity_id)

        entity_type = str(entity["type"])
        original_age_id = ""
        age_parent_id = ""
        if entity_type == "cast_age":
            # One age lane is the base plate. A drop on Adult must occupy the
            # parent composite, not invent props/generated/age_….png while
            # generate draws a second person.
            metadata = entity.get("metadata") if isinstance(entity.get("metadata"), dict) else {}
            parent_id = str(
                entity.get("parentId") or metadata.get("parent_cast_id") or ""
            ).strip()
            age_parent_id = parent_id
            sibling_ages = [
                item
                for item in (deps.workspace_snapshot(project_id).get("entities") or [])
                if isinstance(item, dict)
                and str(item.get("type") or "") == "cast_age"
                and str(
                    item.get("parentId")
                    or (item.get("metadata") or {}).get("parent_cast_id")
                    or ""
                ).strip()
                == parent_id
            ]
            if parent_id and len(sibling_ages) <= 1:
                original_age_id = entity_id
                entity_id = parent_id
                entity_type = "cast"
                entity = deps.project_entity_by_id(project_id, parent_id)
        target_state_tag = str(state_tag or "").strip()
        # A drop on a top-level cast_variant row is a per-state upload against
        # its parent cast member (row id shape: "{cast_id}:{tag}").
        if entity_type == "cast_variant":
            metadata = entity.get("metadata") if isinstance(entity.get("metadata"), dict) else {}
            parent_id = str(
                entity.get("parentId") or metadata.get("parent_cast_id") or ""
            ).strip()
            variant_tag = str(entity.get("tag") or "").strip()
            if not parent_id or not variant_tag:
                raise HTTPException(
                    status_code=400,
                    detail=f"Cast state card '{entity_id}' is missing its parent cast reference",
                )
            entity_id = parent_id
            entity_type = "cast"
            target_state_tag = target_state_tag or variant_tag
            entity = deps.project_entity_by_id(project_id, parent_id)

        raw_bytes = await image.read()
        fan_out_tags = _parse_apply_state_tags(apply_state_tags)
        fan_out_entity_type = entity_type
        fan_out_entity_id = entity_id
        if entity_type == "cast_age" and fan_out_tags:
            metadata = entity.get("metadata") if isinstance(entity.get("metadata"), dict) else {}
            parent_id = str(
                entity.get("parentId") or metadata.get("parent_cast_id") or ""
            ).strip()
            if not parent_id:
                raise HTTPException(
                    status_code=400,
                    detail=f"Age plate '{entity_id}' is missing its parent cast reference",
                )
            fan_out_entity_type = "cast"
            fan_out_entity_id = parent_id
        elif fan_out_tags and entity_type not in {"cast", "prop"}:
            raise HTTPException(
                status_code=400,
                detail=f"apply_state_tags is only supported for cast and prop entities, not '{entity_type}'",
            )
        is_state_upload = target_state_tag not in {"", "base", "default"}
        if is_state_upload:
            resolved = deps.resolve_entity_state_upload(
                project_dir, entity_type, entity_id, target_state_tag
            )
            if resolved is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"State '{target_state_tag}' not found for {entity_type} '{entity_id}'",
                )
            rel_path, state_label = resolved
            target = deps.save_entity_state_upload_as_png(project_dir, rel_path, raw_bytes)
            stale_rel_paths: list[str] = []
            try:
                deps.attach_entity_state_image(
                    project_dir,
                    entity_type,
                    entity_id,
                    target_state_tag,
                    target,
                    modified_by="ui_upload",
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except KeyError as exc:
                raise HTTPException(
                    status_code=404,
                    detail=f"State '{target_state_tag}' not found for {entity_type} '{entity_id}'",
                ) from exc
            card_label = (str(label or "").strip() or state_label).strip() or state_label
        else:
            target, stale_rel_paths = deps.save_entity_upload_as_png(
                project_dir,
                entity_id,
                entity_type,
                raw_bytes,
                **({"cast_id": age_parent_id} if age_parent_id else {}),
            )
            deps.attach_entity_image(
                project_dir,
                entity_type,
                entity_id,
                target,
                modified_by="ui_upload",
            )
            card_label = (str(label or "").strip() or entity.get("name") or entity_id).strip() or entity_id

        try:
            from media.image_tagger import tag_image

            tag_image(target, card_label, project_dir, force=True)
        except Exception as exc:  # noqa: BLE001 - image tagger failure is advisory
            deps.log("ImageTagger", f"Inline tag failed for upload {target.name}: {exc}")

        asset_row = await deps.sync_project_asset_if_needed(project_dir, target.relative_to(project_dir))
        await deps.delete_stale_project_assets_if_needed(project_dir, stale_rel_paths)
        if not is_state_upload:
            deps.attach_entity_image(
                project_dir,
                entity_type,
                entity_id,
                target,
                modified_by="ui_upload",
                storage_object_path=str((asset_row or {}).get("storage_object_path") or "") or None,
                storage_bucket=str((asset_row or {}).get("storage_bucket") or "") or None,
            )
            if original_age_id:
                try:
                    deps.attach_entity_image(
                        project_dir,
                        "cast_age",
                        original_age_id,
                        target,
                        modified_by="ui_upload",
                        storage_object_path=str((asset_row or {}).get("storage_object_path") or "") or None,
                        storage_bucket=str((asset_row or {}).get("storage_bucket") or "") or None,
                    )
                except KeyError:
                    pass
        # Fan the same bytes out to the other states the operator ticked. This
        # runs after the primary write so a rejected fan-out target can never
        # cost them the upload they actually dropped.
        applied_states = await _apply_upload_to_states(
            deps,
            project_dir,
            entity_type=fan_out_entity_type,
            entity_id=fan_out_entity_id,
            raw_bytes=raw_bytes,
            state_tags=fan_out_tags,
            already_applied={target_state_tag} if is_state_upload else set(),
        )

        cancelled_jobs = await _cancel_downstream_jobs_for_reference_upload(deps, project_id, request)
        if cancelled_jobs:
            deps.log_event(
                logging.getLogger("Queue"),
                logging.INFO,
                "reference_upload_cancelled_downstream_jobs",
                project_id=project_id,
                entity_type=str(entity.get("type") or ""),
                entity_id=entity_id,
                job_keys=cancelled_jobs,
            )
        await deps.sync_context_review_if_needed()
        await deps.ensure_pipeline_catchup(project_id)
        response: dict[str, Any] = {
            "imageUrl": deps.project_file_url(target.relative_to(project_dir)),
            "cancelledJobs": cancelled_jobs,
        }
        if fan_out_tags:
            # Name every target and its outcome. A partial apply that reported
            # only a count would read as success while a state the operator
            # ticked quietly kept its generated plate.
            response["appliedStates"] = applied_states
            response["appliedStateCount"] = sum(
                1 for item in applied_states if item.get("applied")
            )
            failures = [item for item in applied_states if not item.get("applied")]
            if failures:
                response["failedStates"] = failures
        return response

    return router
