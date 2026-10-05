"""Fenced worker bridge from a finished producer to registered checkpoint publication.

The compiler stages immutable bytes. Only the final SQL wrapper may advance
reviewed asset pointers, record a producer fact, and complete the held job.
"""
from __future__ import annotations

import asyncio
import os
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Awaitable, Callable, Mapping
from uuid import UUID, uuid5

from pipeline.checkpoint_producers import (
    CheckpointProducerClosed, GATE_PRODUCERS, HEAD_ROLES, OUTLINE_PATHS,
    SCRIPT_PATH, director_evidence, outline_evidence, pre_assets_evidence,
    reference_evidence, script_evidence,
)
from persistence.checkpoint_edits import (
    complete_checkpoint_pointer_publication, stage_compiler_publication_assets,
)


def registered_checkpoint_job(job: Mapping[str, Any]) -> bool:
    return (job.get("job_key") in GATE_PRODUCERS
            and isinstance(job.get("payload"), dict)
            and job["payload"].get("checkpoint_publication_contract") == "v1")


def registered_claim_root(projects_root: Path, job: Mapping[str, Any], owner: str) -> Path:
    """Give every fenced claim a cold tree, independent of local mtime caches."""
    if not registered_checkpoint_job(job):
        raise CheckpointProducerClosed("claim has no registered publication contract")
    try:
        job_id = str(UUID(str(job["id"])))
        fence = str(UUID(str(job["project_fence_token"])))
        owner_id = str(UUID(owner))
        version = int(job["project_fence_version"])
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise CheckpointProducerClosed("registered claim identity is incomplete") from exc
    if version < 1:
        raise CheckpointProducerClosed("registered claim fence is invalid")
    from core.registered_claim_context import registered_claim_root as claim_root
    return claim_root(projects_root, job_id=job_id, owner_id=owner_id,
                      fence_token=fence, fence_version=version)


def checkpoint_store_after_child(project_dir: Path) -> None:
    """Replace a closed child Store with a consistent SQLite backup.

    A live writer or WAL appearing during replacement closes publication; the
    caller must never hash a raw Store that omits uncheckpointed pages.
    """
    from pipeline.storyatom.v15_graph import find_sandbox_dir
    sandbox = find_sandbox_dir(project_dir)
    if sandbox is None:
        raise CheckpointProducerClosed("Story Atom sandbox is unavailable")
    store = sandbox / "store.db"
    if not store.is_file():
        raise CheckpointProducerClosed("Story Atom Store is unavailable")
    wal = store.with_name(store.name + "-wal")
    if not wal.is_file() or wal.stat().st_size == 0:
        # A no-output park must retain the approved Store's exact bytes.
        with sqlite3.connect(store.resolve(strict=True).as_uri() + "?mode=ro", uri=True) as source:
            if source.execute("pragma quick_check").fetchone() != ("ok",):
                raise CheckpointProducerClosed("Story Atom Store integrity check failed")
        return
    fd, target_name = tempfile.mkstemp(prefix="store-checkpoint-", suffix=".db", dir=store.parent)
    os.close(fd)
    target = Path(target_name)
    try:
        with sqlite3.connect(store) as source:
            checkpoint = source.execute("pragma wal_checkpoint(truncate)").fetchone()
            if not checkpoint or checkpoint[0] != 0:
                raise CheckpointProducerClosed("Story Atom Store has a live WAL writer")
            with sqlite3.connect(target) as backup:
                source.backup(backup)
                if backup.execute("pragma quick_check").fetchone() != ("ok",):
                    raise CheckpointProducerClosed("Story Atom backup integrity check failed")
        if wal.is_file() and wal.stat().st_size:
            # A backup includes committed WAL pages, but replacing a database
            # under an active writer would discard new pages after the backup.
            raise CheckpointProducerClosed("Story Atom Store still has an active WAL")
        os.replace(target, store)
    except (OSError, sqlite3.DatabaseError) as exc:
        raise CheckpointProducerClosed("Story Atom Store checkpoint failed") from exc
    finally:
        target.unlink(missing_ok=True)


def _head_paths(project_dir: Path, operation: str) -> dict[str, str]:
    from pipeline.storyatom.v15_graph import find_sandbox_dir
    sandbox = find_sandbox_dir(project_dir)
    if sandbox is None:
        raise CheckpointProducerClosed("Story Atom sandbox is unavailable")
    paths = {"store": sandbox / "store.db", "graph": sandbox / "graph" / "project_graph.json"}
    if operation in {"reference_build", "frame_generation", "video_generation"}:
        from pipeline.storyatom.packages import PackageRegistry
        from pipeline.storyatom.adapter import current_authoring_revision
        revision = str(current_authoring_revision(project_dir) or "")
        registry = PackageRegistry.load(project_dir, current_authoring_revision=revision,
                                        require_current=True, allow_legacy=False)
        paths.update(packages=registry.manifest.path,
                     production=project_dir / "graph" / "production_state.json")
    return {role: path.relative_to(project_dir).as_posix() for role, path in paths.items()}


def _reference_paths(project_dir: Path) -> tuple[str, ...]:
    """Use the same current package planner that the final checker re-evaluates."""
    from media.paths import is_prop_state_grid_path
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.storyatom.packages import PackageRegistry, plan_packages
    from pipeline.storyatom.packages.planner import (
        recoverable_sublocation_placeholder, sublocation_placeholder_entity_id,
    )
    from pipeline.storyatom.production_state import get_artifact
    from pipeline.storyatom.recovery import reference_package_status
    from pipeline.storyatom.adapter import current_authoring_revision
    graph = open_story_atom_graph(project_dir)
    if not graph.ready:
        raise CheckpointProducerClosed("reference graph is unavailable")
    revision = str(current_authoring_revision(project_dir) or "")
    registry = PackageRegistry.load(project_dir, current_authoring_revision=revision,
                                    require_current=True, allow_legacy=False)
    status = reference_package_status(graph)
    if status is None or status.source != "storyatom.packages" or not status.ready:
        raise CheckpointProducerClosed("current reference set is incomplete")
    kinds = {"cast_base", "cast_variant", "prop_base", "prop_variant", "location_base", "location_variant"}
    planned = {item.identity: item for item in plan_packages(project_dir, registry, kinds=kinds,
                                                               state=graph.production)}
    paths = []
    seen_paths: dict[str, Any] = {}
    for identity in status.expected_ids:
        item = planned.get(identity)
        if item is None:
            raise CheckpointProducerClosed("reference planner identity is unavailable")
        alias = sublocation_placeholder_entity_id(item) if recoverable_sublocation_placeholder(item) else identity
        row = get_artifact(graph.production, alias)
        path = str(row.get("image_artifact_id") or row.get("video_artifact_id") or "")
        if not path:
            raise CheckpointProducerClosed("reference artifact is unavailable")
        posix_path = path.replace("\\", "/")
        paths.append(posix_path)
        if posix_path in seen_paths:
            prior_item = seen_paths[posix_path]
            prop_id = str(item.package.get("prop_id") or "")
            prior_prop_id = str(prior_item.package.get("prop_id") or "")
            if not (item.kind == "prop_variant" and prior_item.kind == "prop_variant"
                    and prop_id and prop_id == prior_prop_id
                    and is_prop_state_grid_path(posix_path, prop_id)):
                raise CheckpointProducerClosed("reference package artifact path was reused")
        else:
            seen_paths[posix_path] = item
    if not paths:
        raise CheckpointProducerClosed("reference set is empty")
    return tuple(dict.fromkeys(paths))


def _materialize_review(project_dir: Path, operation: str) -> tuple[tuple[str, ...], dict | None]:
    from pipeline.storyatom.outline_artifacts import (
        materialize_atom_outline_artifacts, materialize_creative_output,
    )
    from pipeline.storyatom.v15_graph import find_sandbox_dir, load_project_graph
    if operation not in {"atom_outline", "script_generation"}:
        return (), None
    sandbox = find_sandbox_dir(project_dir)
    graph = load_project_graph(sandbox) if sandbox is not None else None
    if not isinstance(graph, dict) or not graph.get("nodes"):
        raise CheckpointProducerClosed("authored Story Atom graph is unavailable")
    if operation == "atom_outline":
        materialize_atom_outline_artifacts(project_dir, graph)
        return OUTLINE_PATHS, None
    projection = materialize_creative_output(project_dir, graph)
    return (SCRIPT_PATH,), projection


async def _prior(persistence: Any, project_id: str, path: str) -> dict | None:
    row = await persistence.get_asset_by_rel_path(project_id, path)
    if row is None:
        return None
    if row.get("project_id") != project_id or row.get("logical_path") != path:
        raise CheckpointProducerClosed("prior asset index differs from claimed project")
    return {"logicalPath": path, "assetId": row["id"], "bucket": row["storage_bucket"],
            "objectPath": row["storage_object_path"], "sha256": row["checksum_sha256"],
            "byteSize": row["byte_size"]}


async def _accepted_vector_current(persistence: Any, *, project_id: str, owner: str,
                                   publication_id: str, source: dict,
                                   artifacts: Mapping[str, dict]) -> bool:
    """Refresh exact SQL authority after CAS; never project the old clone.

    A newer writer may take the released fence immediately. A readback that
    observes changed source, invalidated publication, or any changed pointer
    tells the caller this worker no longer owns the current projection.
    """
    current = await persistence.rpc("morpheuswire_human_edit_snapshot",
        {"p_project_id": project_id, "p_owner_user_id": owner})
    if (not isinstance(current, dict)
            or current.get("sourceAssets") != source["sourceAssets"]
            or current.get("sourceContext") != source["sourceContext"]
            or not any(row.get("publicationId") == publication_id
                       for row in current.get("publications", []) if isinstance(row, dict))):
        return False
    for path, expected in artifacts.items():
        actual = await persistence.get_asset_by_rel_path(project_id, path)
        if (not isinstance(actual, dict)
                or str(actual.get("id")) != str(expected["assetId"])
                or actual.get("checksum_sha256") != expected["sha256"]
                or actual.get("byte_size") != expected["bytes"]
                or actual.get("storage_bucket") != expected["bucket"]
                or actual.get("storage_object_path") != expected["objectPath"]):
            return False
    return True


async def publish_registered_checkpoint(
    persistence: Any, *, job: dict[str, Any], project_dir: Path,
    target_phase: int, payload: dict[str, Any], result: dict[str, Any] | None,
    heartbeat: Callable[[], Awaitable[bool]], binding: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Stage the complete checked producer set, then make one atomic SQL commit."""
    from pipeline.storyatom.adapter import current_authoring_revision
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.media.export import _comic_pages
    from pipeline.storyatom.live_terminal_bind import verify_current_director_terminal

    if not registered_checkpoint_job(job):
        raise CheckpointProducerClosed("job has no registered publication contract")
    operation = str(job["job_key"])
    project_id = str(job.get("project_id") or "")
    owner = str(job.get("owner_user_id") or "")
    fence = str(job.get("project_fence_token") or "")
    version = job.get("project_fence_version")
    if project_dir.name != project_id or not owner or not fence or type(version) is not int:
        raise CheckpointProducerClosed("claimed publication identity is incomplete")
    if not await heartbeat():
        raise CheckpointProducerClosed("project fence expired before publication")
    review_paths, projection = _materialize_review(project_dir, operation)
    checkpoint_store_after_child(project_dir)
    expected_authoring_revision = str(job.get("expected_authoring_revision") or "").strip() or None
    output_revision = str(
        current_authoring_revision(
            project_dir,
            expected_authoring_revision=expected_authoring_revision,
        ) or ""
    )
    source = await persistence.rpc("morpheuswire_human_edit_snapshot",
                                   {"p_project_id": project_id, "p_owner_user_id": owner})
    if not isinstance(source, dict) or not isinstance(source.get("sourceAssets"), list) or not isinstance(source.get("sourceContext"), dict):
        raise CheckpointProducerClosed("current approval source snapshot is unavailable")
    input_revision = (str(source["sourceContext"].get("launch_input_revision") or "")
                      if operation == "atom_outline" else str(job.get("expected_authoring_revision") or ""))
    if not input_revision or not output_revision:
        raise CheckpointProducerClosed("producer input or output revision is unavailable")
    predecessor = None
    if operation == "preproduction_build":
        rows = await persistence.select_rows("morpheuswire_checkpoint_publications",
            columns="id,project_id,owner_user_id,gate,output_revision,review_assets,checker",
            filters={"project_id": f"eq.{project_id}", "gate": "eq.skeleton", "order": "published_at.desc", "limit": "1"})
        predecessor = rows[0] if isinstance(rows, list) and len(rows) == 1 else None
        if predecessor is None:
            raise CheckpointProducerClosed("approved skeleton predecessor is unavailable")
        review_paths = OUTLINE_PATHS
    elif operation == "reference_build":
        review_paths = _reference_paths(project_dir)
    elif operation in {"frame_generation", "video_generation"}:
        if not binding or result is None:
            raise CheckpointProducerClosed("Director terminal proof is unavailable")
        current = await verify_current_director_terminal(persistence, project_dir=project_dir,
            project_id=project_id, owner_user_id=owner, job=job, binding=binding,
            value=result, expected_authoring_revision=output_revision)
        if operation == "video_generation" and "comic" in current.scopes:
            raise CheckpointProducerClosed("mixed video has no current comic package binding")
        if "pages_rendered" in current.required_facts:
            graph = open_story_atom_graph(project_dir)
            if not graph.ready:
                raise CheckpointProducerClosed("comic page graph is unavailable")
            review_paths = tuple(page.media_artifact_id for page in
                                 _comic_pages(graph, expected_authoring_revision=output_revision))
    heads = _head_paths(project_dir, operation)
    local_paths = tuple(dict.fromkeys((*review_paths, *heads.values())))
    if len(local_paths) > 100:
        raise CheckpointProducerClosed("registered publication exceeds the bounded stage capacity")
    command = str(uuid5(UUID(str(job["id"])), f"checkpoint-publication/v1/{version}"))
    bucket = str(persistence.settings.asset_bucket or "")
    if not bucket:
        raise CheckpointProducerClosed("registered publication bucket is unavailable")
    specs = []
    for path in local_paths:
        suffix = Path(path).suffix.lower()
        specs.append({"logicalPath": path, "assetKind": "review",
                      "bucket": bucket, "contentType": {".json": "application/json", ".md": "text/markdown",
                      ".db": "application/vnd.sqlite3", ".png": "image/png", ".jpg": "image/jpeg",
                      ".jpeg": "image/jpeg"}.get(suffix, "application/octet-stream"),
                      "prior": await _prior(persistence, project_id, path)})
    if not await heartbeat():
        raise CheckpointProducerClosed("project fence expired before immutable staging")
    lease_lost = asyncio.Event()
    async def keep_lease() -> None:
        try:
            while True:
                await asyncio.sleep(12)
                if not await heartbeat():
                    lease_lost.set()
                    return
        except asyncio.CancelledError:
            raise
        except Exception:
            lease_lost.set()
    lease_task = asyncio.create_task(keep_lease(), name=f"checkpoint-stage-lease:{project_id}")
    try:
        staged = await stage_compiler_publication_assets(persistence, project_dir=project_dir,
            project_id=project_id, owner_user_id=owner, command_id=command, operation=operation,
            input_authoring_revision=input_revision, output_authoring_revision=output_revision,
            artifacts=specs)
    finally:
        lease_task.cancel()
        try:
            await lease_task
        except asyncio.CancelledError:
            pass
    if lease_lost.is_set():
        raise CheckpointProducerClosed("project fence expired during immutable staging")
    receipt = dict(staged["receipt"])
    receipt["canonicalHeads"] = {role: {"logicalPath": path,
        "assetId": receipt["artifacts"][path]["assetId"],
        "sha256": receipt["artifacts"][path]["sha256"],
        "byteSize": receipt["artifacts"][path]["bytes"],
        "bucket": receipt["artifacts"][path]["bucket"],
        "objectPath": receipt["artifacts"][path]["objectPath"]}
        for role, path in heads.items()}
    if operation == "atom_outline":
        launch = {"id": source["sourceContext"].get("launch_intent_id"),
                  "input_revision": input_revision}
        evidence = outline_evidence(job, project_dir, receipt, launch)
    elif operation == "preproduction_build":
        evidence = pre_assets_evidence(job, project_dir, predecessor)
        if receipt["artifacts"] != evidence["artifacts"]:
            raise CheckpointProducerClosed("no-output park changed approved review identities")
    elif operation == "script_generation":
        receipt["projection"] = projection
        evidence = script_evidence(job, project_dir, receipt)
    elif operation == "reference_build":
        evidence = reference_evidence(job, project_dir, receipt)
    else:
        evidence = await director_evidence(persistence, job=job, project_dir=project_dir,
            binding=binding, value=result, staged_receipt=receipt)
    if (
        str(
            current_authoring_revision(
                project_dir,
                expected_authoring_revision=output_revision,
            ) or ""
        ) != output_revision
        or not await heartbeat()
    ):
        raise CheckpointProducerClosed("producer changed or claim expired during staging")
    approval = (job.get("payload") or {}).get("approval_authority") or {}
    consumed_id = approval.get("command_id") if operation != "atom_outline" else None
    publication = {"p_project_id": project_id, "p_owner_user_id": owner,
        "p_job_id": str(job["id"]), "p_fence_token": fence, "p_fence_version": version,
        "p_gate": GATE_PRODUCERS[operation][0], "p_input_revision": input_revision,
        "p_output_revision": output_revision, "p_artifacts": [
            {"logicalPath": path, "assetId": row["assetId"], "bucket": row["bucket"],
             "objectPath": row["objectPath"], "sha256": row["sha256"], "byteSize": row["bytes"]}
            for path, row in sorted(evidence["artifacts"].items())],
        "p_checker": evidence["checker"], "p_consumed_command_id": consumed_id}
    transition = {"p_project_id": project_id, "p_job_key": operation,
        "p_worker_name": str(job.get("worker_name") or job.get("claimed_by") or ""),
        "p_lease_token": fence, "p_fence_version": version,
        "p_status": "complete", "p_progress": 100, "p_message": "Pipeline job completed",
        "p_active_phase": target_phase, "p_target_phase": target_phase,
        "p_cancel_requested": False, "p_payload": payload,
        "p_result": result or {}, "p_attempt_count": job.get("attempt_count"),
        "p_next_eligible_at": None, "p_set_next_eligible_at": False,
        "p_expected_authoring_revision": output_revision,
        "p_retry_scope_revision": job.get("retry_scope_revision")}
    arguments = dict(command_id=command, transition=transition, publication=publication,
        expected_source_assets=source["sourceAssets"],
        expected_source_context=source["sourceContext"], changes=staged["changes"])
    try:
        proof = await complete_checkpoint_pointer_publication(persistence, **arguments)
    except Exception:
        # A lost acknowledgment is indistinguishable from a failed transport.
        # The exact immutable request is replayed once; SQL returns its saved
        # result and rejects any command identity conflict.
        proof = await complete_checkpoint_pointer_publication(persistence, **arguments)
    if not isinstance(proof, dict) or not proof.get("publicationId") or proof.get("gate") != publication["p_gate"]:
        raise CheckpointProducerClosed("registered terminal publication was not acknowledged")
    if proof.get("pointersCurrent") is True:
        try:
            current = await _accepted_vector_current(persistence, project_id=project_id,
                owner=owner, publication_id=str(proof["publicationId"]),
                source=source, artifacts=evidence["artifacts"])
        except Exception:
            # The terminal transaction already committed. A read outage must
            # not manufacture a second error transition against its old fence.
            current = False
        if not current:
            proof = {**proof, "pointersCurrent": False, "currentReadbackDrift": True}
    return proof
