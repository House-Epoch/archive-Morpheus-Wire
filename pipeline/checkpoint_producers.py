"""Typed producer evidence for checkpoint publication.

This is a read-only terminal adapter. It never promotes an artifact's mere
existence to an authored or rendered fact. Unsupported lanes stay closed until
their indexed evidence can be checked in the publication transaction.
"""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path, PurePosixPath
from typing import Any, Mapping


class CheckpointProducerClosed(ValueError):
    """Current producer evidence is insufficient for a gate publication."""


GATE_PRODUCERS = {
    "atom_outline": ("skeleton", "fixed", "outline_stage1_v1"),
    "preproduction_build": ("pre_assets", "inherited", "pre_assets_park_v1"),
    "reference_build": ("references", "dynamic", "reference_packages_v1"),
    "script_generation": ("script", "fixed", "script_stage3_v1"),
    "frame_generation": ("timeline", "dynamic", "observed_frames_v1"),
    "video_generation": ("video", "dynamic", "observed_clips_or_pages_v1"),
}

OUTLINE_PATHS = (
    "creative_output/atom_outline.md", "creative_output/outline_skeleton.md",
    "bible/bible_cast.json", "bible/bible_locations.json",
    "bible/bible_props.json", "bible/bible_summary.json",
)
SCRIPT_PATH = "creative_output/creative_output.md"
HEAD_ROLES = ("store", "graph", "packages", "production")


def _assert_quiescent_store(store_path: Path) -> None:
    """Hash only a complete SQLite head, never an uncheckpointed WAL view."""
    from core.windows_path import path_for_io

    wal = store_path.with_name(store_path.name + "-wal")
    try:
        if path_for_io(wal).is_file() and path_for_io(wal).stat().st_size:
            raise CheckpointProducerClosed("Story Atom Store has an uncheckpointed WAL")
        with sqlite3.connect(store_path.resolve(strict=True).as_uri() + "?mode=ro", uri=True) as db:
            db.execute("pragma query_only=on")
            integrity = db.execute("pragma quick_check").fetchone()
            if integrity != ("ok",):
                raise CheckpointProducerClosed("Story Atom Store integrity check failed")
        if path_for_io(wal).is_file() and path_for_io(wal).stat().st_size:
            raise CheckpointProducerClosed("Story Atom Store changed during head verification")
    except (OSError, sqlite3.DatabaseError) as exc:
        raise CheckpointProducerClosed("Story Atom Store could not be verified") from exc


def _receipt_assets(root: Path, receipt: Mapping[str, Any], paths: tuple[str, ...]) -> dict:
    from core.windows_path import path_for_io

    artifacts = receipt.get("artifacts")
    if not isinstance(artifacts, dict) or set(artifacts) != set(paths):
        raise CheckpointProducerClosed("exact registered review artifact set is unavailable")
    for path in paths:
        row = artifacts[path]
        if not isinstance(row, dict) or not row.get("assetId") or not row.get("bucket") or not row.get("objectPath"):
            raise CheckpointProducerClosed("registered review artifact lacks indexed identity")
        try:
            body = path_for_io(root / path).read_bytes()
        except OSError as exc:
            raise CheckpointProducerClosed("registered review bytes are unavailable") from exc
        try:
            expected_bytes = int(row.get("bytes"))
        except (TypeError, ValueError):
            expected_bytes = -1
        if not body or row.get("sha256") != hashlib.sha256(body).hexdigest() or expected_bytes != len(body):
            raise CheckpointProducerClosed("registered review bytes differ from indexed receipt")
    return dict(artifacts)


def _scope(root: Path) -> list[str]:
    from pipeline.project_runtime_config import project_scopes_from_config, read_onboarding_config

    scopes = list(dict.fromkeys(project_scopes_from_config(read_onboarding_config(root))))
    if not scopes or any(item not in {"film", "short_story", "trailer", "comic"} for item in scopes):
        raise CheckpointProducerClosed("configured production scope is unavailable")
    return scopes


def _current_revision(root: Path, *, expected_authoring_revision: str | None = None) -> str:
    from pipeline.storyatom.adapter import current_authoring_revision
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

    with story_atom_graph_read_scope():
        revision = str(
            current_authoring_revision(
                root,
                expected_authoring_revision=expected_authoring_revision,
            ) or ""
        ).strip()
    if not revision:
        raise CheckpointProducerClosed("current Story Atom package or Store revision is unavailable")
    return revision


def _canonical_heads(root: Path, receipt: Mapping[str, Any], *, roles: tuple[str, ...],
                     package_path: Path | None = None) -> list[dict[str, Any]]:
    """Bind named canonical files to the compiler's indexed immutable identities.

    The service adapter hashes bytes here; SQL must independently compare the
    same identities to the post-stage asset index and verified staging rows.
    """
    from core.windows_path import path_for_io
    from pipeline.storyatom.v15_graph import find_sandbox_dir

    sandbox = find_sandbox_dir(root)
    if sandbox is None:
        raise CheckpointProducerClosed("Story Atom canonical sandbox is unavailable")
    files = {"store": sandbox / "store.db", "graph": sandbox / "graph" / "project_graph.json",
             "production": root / "graph" / "production_state.json"}
    if package_path is not None:
        files["packages"] = package_path
    indexed = receipt.get("canonicalHeads")
    if not isinstance(indexed, dict) or set(indexed) != set(roles):
        raise CheckpointProducerClosed("exact canonical head receipt set is unavailable")
    heads = []
    for role in roles:
        target = files.get(role)
        if target is None:
            raise CheckpointProducerClosed(f"canonical {role} head path is unavailable")
        try:
            relative = target.relative_to(root).as_posix()
            if role == "store":
                _assert_quiescent_store(target)
            body = path_for_io(target).read_bytes()
            if role == "store":
                _assert_quiescent_store(target)
        except CheckpointProducerClosed:
            raise
        except (OSError, ValueError) as exc:
            raise CheckpointProducerClosed(f"canonical {role} bytes are unavailable") from exc
        row = indexed[role]
        try:
            expected_bytes = int(row.get("byteSize"))
        except (TypeError, ValueError):
            expected_bytes = -1
        if (not body or not isinstance(row, dict) or row.get("logicalPath") != relative
                or not row.get("assetId") or not row.get("bucket") or not row.get("objectPath")
                or row.get("sha256") != hashlib.sha256(body).hexdigest()
                or expected_bytes != len(body)):
            raise CheckpointProducerClosed(f"canonical {role} head differs from indexed bytes")
        heads.append({"role": role, **row})
    return heads


def _review_assets(root: Path, receipt: Mapping[str, Any], review_paths: tuple[str, ...],
                   heads: list[dict[str, Any]]) -> dict:
    """Require the staged batch to contain the review set and every head."""
    expected = tuple(review_paths) + tuple(row["logicalPath"] for row in heads)
    if len(expected) != len(set(expected)):
        raise CheckpointProducerClosed("review and canonical head paths overlap")
    assets = _receipt_assets(root, receipt, expected)
    for head in heads:
        indexed = assets[head["logicalPath"]]
        for key, index_key in (
            ("assetId", "assetId"), ("sha256", "sha256"), ("bytes", "byteSize"),
            ("bucket", "bucket"), ("objectPath", "objectPath")
        ):
            val1 = indexed.get(key)
            val2 = head.get(index_key)
            if key == "bytes":
                try:
                    val1 = int(val1)
                    val2 = int(val2)
                except (TypeError, ValueError):
                    pass
            if val1 != val2:
                raise CheckpointProducerClosed("staged canonical head differs from indexed identity")
    return assets


def _base(job: Mapping[str, Any], operation: str, input_revision: str, output_revision: str,
          scopes: list[str], artifacts: dict, facts: list[str], heads: list[dict]) -> dict[str, Any]:
    gate, mode, kind = GATE_PRODUCERS[operation]
    owner = str(job.get("owner_user_id") or "")
    project = str(job.get("project_id") or "")
    job_id = str(job.get("id") or "")
    fence = str(job.get("project_fence_token") or "")
    version = job.get("project_fence_version")
    if not all((owner, project, job_id, fence, input_revision, output_revision)) or type(version) is not int or version < 1:
        raise CheckpointProducerClosed("claimed producer identity or revision is unavailable")
    checker = {
        "format": "morpheuswire.registered_checkpoint_checker/v1",
        "passed": True, "kind": kind, "scope": gate, "operation": operation,
        "project_id": project, "owner_user_id": owner, "job_id": job_id,
        "fence_token": fence, "fence_version": version,
        "input_revision": input_revision, "output_revision": output_revision,
        "scopes": scopes, "required_facts": facts, "verified_facts": facts,
        "path_mode": mode, "canonical_heads": heads,
    }
    return {"operation": operation, "projectId": project, "ownerUserId": owner,
            "inputAuthoringRevision": input_revision,
            "outputAuthoringRevision": output_revision,
            "artifacts": artifacts, "checker": checker}


def outline_evidence(job: Mapping[str, Any], project_dir: Path,
                     receipt: Mapping[str, Any], launch_intent: Mapping[str, Any]) -> dict[str, Any]:
    """Use the real Stage-1 gate and the existing six-artifact receipt."""
    from workers.supabase_pipeline_worker import _phase1_skeleton_success_contract_issues

    root = Path(project_dir)
    if (receipt.get("operation") != "atom_outline"
            or receipt.get("projectId") != job.get("project_id")
            or receipt.get("ownerUserId") != job.get("owner_user_id")
            or str(launch_intent.get("id") or "") != str((job.get("payload") or {}).get("storyatom_launch_intent_id") or "")):
        raise CheckpointProducerClosed("outline receipt or launch intent differs from producer")
    output = _current_revision(
        root,
        expected_authoring_revision=str(receipt.get("outputAuthoringRevision") or "").strip() or None,
    )
    if receipt.get("outputAuthoringRevision") != output or _phase1_skeleton_success_contract_issues(root):
        raise CheckpointProducerClosed("current Stage-1 authored outline is incomplete")
    heads = _canonical_heads(root, receipt, roles=("store", "graph"))
    assets = _review_assets(root, receipt, OUTLINE_PATHS, heads)
    if assets[OUTLINE_PATHS[0]]["sha256"] != assets[OUTLINE_PATHS[1]]["sha256"]:
        raise CheckpointProducerClosed("outline review copies differ")
    return _base(job, "atom_outline", str(launch_intent.get("input_revision") or ""),
                 output, _scope(root), assets, ["outline_authored"], heads)


def pre_assets_evidence(job: Mapping[str, Any], project_dir: Path,
                        predecessor: Mapping[str, Any]) -> dict[str, Any]:
    """A no-output park inherits exactly the approved skeleton review bytes."""
    root = Path(project_dir)
    expected = str(job.get("expected_authoring_revision") or predecessor.get("output_revision") or "").strip()
    current = _current_revision(root, expected_authoring_revision=expected or None)
    if (predecessor.get("gate") != "skeleton" or predecessor.get("project_id") != job.get("project_id")
            or predecessor.get("owner_user_id") != job.get("owner_user_id")
            or predecessor.get("output_revision") != current
            or job.get("expected_authoring_revision") != current):
        raise CheckpointProducerClosed("pre-assets park differs from approved skeleton revision")
    rows = predecessor.get("review_assets")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise CheckpointProducerClosed("approved skeleton review identities are unavailable")
    assets = {row["logicalPath"]: {"assetId": row["assetId"], "sha256": row["sha256"],
              "bytes": int(row["byteSize"]) if str(row.get("byteSize", "")).isdigit() else row.get("byteSize"),
              "bucket": row["bucket"], "objectPath": row["objectPath"]}
              for row in rows}
    predecessor_checker = predecessor.get("checker")
    if not isinstance(predecessor_checker, dict):
        raise CheckpointProducerClosed("approved skeleton canonical heads are unavailable")
    heads = _canonical_heads(root, {"canonicalHeads": {
        row["role"]: {key: value for key, value in row.items() if key != "role"}
        for row in predecessor_checker.get("canonical_heads", []) if isinstance(row, dict) and row.get("role")
    }}, roles=("store", "graph"))
    if set(assets) != set(OUTLINE_PATHS) | {row["logicalPath"] for row in heads}:
        raise CheckpointProducerClosed("approved skeleton review identities are incomplete")
    _review_assets(root, {"artifacts": assets}, OUTLINE_PATHS, heads)
    result = _base(job, "preproduction_build", current, current, _scope(root), assets, [], heads)
    result["checker"]["predecessor_publication_id"] = str(predecessor.get("id") or "")
    if not result["checker"]["predecessor_publication_id"]:
        raise CheckpointProducerClosed("approved skeleton publication identity is unavailable")
    return result


def script_evidence(job: Mapping[str, Any], project_dir: Path,
                    receipt: Mapping[str, Any]) -> dict[str, Any]:
    """Recheck authored Stage 3 and exact current Creative Output bytes."""
    from pipeline.storyatom.adapter import map_scope
    from pipeline.storyatom.authoring_checkpoint import stage3_authorship_complete
    from pipeline.storyatom.v15_graph import find_sandbox_dir

    root = Path(project_dir)
    scopes = _scope(root)
    expected = str(job.get("expected_authoring_revision") or receipt.get("outputAuthoringRevision") or "").strip()
    current = _current_revision(root, expected_authoring_revision=expected or None)
    if (receipt.get("operation") != "script_generation"
            or receipt.get("projectId") != job.get("project_id")
            or receipt.get("ownerUserId") != job.get("owner_user_id")
            or receipt.get("outputAuthoringRevision") != current
            or receipt.get("inputAuthoringRevision") != job.get("expected_authoring_revision")):
        raise CheckpointProducerClosed("script receipt differs from current producer revision")
    sandbox = find_sandbox_dir(root)
    if sandbox is None or any(not stage3_authorship_complete(sandbox, map_scope(scope)) for scope in scopes):
        raise CheckpointProducerClosed("current Stage-3 authorship is incomplete")
    projection = receipt.get("projection")
    if not isinstance(projection, dict):
        raise CheckpointProducerClosed("script receipt has no authored scope output")
    counts = {"film": ("beatCount",), "short_story": ("beatCount",),
              "trailer": ("cutCount",), "comic": ("pageCount", "panelCount")}
    for scope in scopes:
        if not any(type(projection.get(key)) is int and projection[key] > 0 for key in counts[scope]):
            raise CheckpointProducerClosed(f"script receipt lacks authored {scope} output")
    heads = _canonical_heads(root, receipt, roles=("store", "graph"))
    assets = _review_assets(root, receipt, (SCRIPT_PATH,), heads)
    return _base(job, "script_generation", str(receipt["inputAuthoringRevision"]),
                 current, scopes, assets, ["script_authored"], heads)


def reference_evidence(job: Mapping[str, Any], project_dir: Path,
                       receipt: Mapping[str, Any]) -> dict[str, Any]:
    """Derive the entire rendered reference set from current package authority.

    Deferred variants are excluded only when the canonical planner marks them
    deferred. Named-room placeholders bind to their exact rendered sublocation
    artifact, as in the existing recovery gate. The receipt cannot choose the
    expected set or supply a substitute artifact path.
    """
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.storyatom.packages import PackageRegistry, plan_packages
    from pipeline.storyatom.packages.planner import (
        recoverable_sublocation_placeholder, sublocation_placeholder_entity_id,
    )
    from pipeline.storyatom.production_state import get_artifact
    from pipeline.storyatom.recovery import reference_package_status

    root = Path(project_dir)
    expected = str(job.get("expected_authoring_revision") or receipt.get("outputAuthoringRevision") or "").strip()
    current = _current_revision(root, expected_authoring_revision=expected or None)
    scopes = _scope(root)
    if len(scopes) != 1:
        raise CheckpointProducerClosed("mixed reference scopes need an exact package head per scope")
    if (receipt.get("operation") != "reference_build"
            or receipt.get("projectId") != job.get("project_id")
            or receipt.get("ownerUserId") != job.get("owner_user_id")
            or receipt.get("inputAuthoringRevision") != job.get("expected_authoring_revision")
            or receipt.get("outputAuthoringRevision") != current):
        raise CheckpointProducerClosed("reference receipt differs from current producer revision")
    graph = open_story_atom_graph(root)
    if not graph.ready:
        raise CheckpointProducerClosed("current reference graph is unavailable")
    try:
        registry = PackageRegistry.load(root, current_authoring_revision=current,
                                        require_current=True, allow_legacy=False)
        status = reference_package_status(graph)
    except Exception as exc:
        raise CheckpointProducerClosed("current reference package authority is unavailable") from exc
    if status is None or status.source != "storyatom.packages" or not status.ready:
        raise CheckpointProducerClosed("current reference package set is incomplete")
    expected = tuple(status.expected_ids)
    deferred = tuple(status.details.get("deferredIds") or ())
    if (len(expected) != len(set(expected)) or set(expected) != set(status.complete_ids)
            or set(expected) & set(deferred) or len(deferred) != len(set(deferred))):
        raise CheckpointProducerClosed("reference package completion has duplicate or deferred identity")
    kinds = {"cast_base", "cast_variant", "prop_base", "prop_variant", "location_base", "location_variant"}
    records = registry.of_kind(*kinds)
    if set(expected) | set(deferred) != {record.identity for record in records}:
        raise CheckpointProducerClosed("reference package status differs from authored manifest")
    planned = plan_packages(root, registry, kinds=kinds, state=graph.production)
    by_id = {item.identity: item for item in planned}
    if len(by_id) != len(planned) or set(by_id) != {record.identity for record in records}:
        raise CheckpointProducerClosed("reference package planner differs from authored manifest")
    from media.paths import is_prop_state_grid_path
    paths: list[str] = []
    package_aliases = []
    seen_paths: dict[str, Any] = {}
    for identity in expected:
        item = by_id[identity]
        alias = sublocation_placeholder_entity_id(item) if recoverable_sublocation_placeholder(item) else identity
        row = get_artifact(graph.production, alias)
        pointer = str(row.get("image_artifact_id") or row.get("video_artifact_id") or "").strip()
        rel = PurePosixPath(pointer.replace("\\", "/"))
        if (not pointer or rel.is_absolute() or ".." in rel.parts or ":" in rel.parts[0]
                or alias in deferred):
            raise CheckpointProducerClosed("reference package has no exact rendered project path")
        posix_path = rel.as_posix()
        paths.append(posix_path)
        package_aliases.append({"packageId": identity, "artifactId": alias,
                                "logicalPath": posix_path})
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
    unique_paths = tuple(dict.fromkeys(paths))
    heads = _canonical_heads(root, receipt, roles=HEAD_ROLES,
                             package_path=registry.manifest.path)
    assets = _review_assets(root, receipt, unique_paths, heads)
    result = _base(job, "reference_build", str(receipt["inputAuthoringRevision"]),
                   current, scopes, assets, ["references_complete"], heads)
    result["checker"]["artifact_paths"] = sorted(unique_paths)
    result["checker"]["package_expected_ids"] = list(expected)
    result["checker"]["package_deferred_ids"] = list(deferred)
    result["checker"]["package_artifact_aliases"] = package_aliases
    return result


async def director_evidence(persistence: Any, *, job: Mapping[str, Any], project_dir: Path,
                            binding: Mapping[str, Any], value: Mapping[str, Any],
                            staged_receipt: Mapping[str, Any]) -> dict[str, Any]:
    """Bind the real current Director verifier to complete indexed media rows.

    Paid `ms/` assets remain their existing immutable CloudArtifacts identities;
    the compiler stages only canonical heads and any native comic page files.
    """
    from pipeline.media.export import _comic_pages
    from pipeline.production.output import ProductionOutput
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.storyatom.live_terminal_bind import verify_current_director_terminal
    from pipeline.storyatom.packages import PackageRegistry

    root = Path(project_dir)
    expected = str(job.get("expected_authoring_revision") or staged_receipt.get("outputAuthoringRevision") or "").strip()
    current = _current_revision(root, expected_authoring_revision=expected or None)
    operation = "frame_generation" if binding.get("operation") == "frames" else "video_generation"
    if binding.get("operation") not in {"frames", "clips"} or job.get("job_key") != operation:
        raise CheckpointProducerClosed("claimed Director operation differs from producer")
    if (staged_receipt.get("operation") != operation
            or staged_receipt.get("projectId") != job.get("project_id")
            or staged_receipt.get("ownerUserId") != job.get("owner_user_id")
            or staged_receipt.get("inputAuthoringRevision") != job.get("expected_authoring_revision")
            or staged_receipt.get("outputAuthoringRevision") != current):
        raise CheckpointProducerClosed("Director staged heads differ from producer revision")
    evidence = await verify_current_director_terminal(persistence, project_dir=root,
        project_id=str(job["project_id"]), owner_user_id=str(job["owner_user_id"]),
        job=dict(job), binding=dict(binding), value=dict(value), expected_authoring_revision=current)
    if operation == "video_generation" and "comic" in evidence.scopes:
        raise CheckpointProducerClosed("mixed video needs the current comic package head and page index")
    service = ProductionOutput(persistence)
    projection = await service.current(project_id=str(job["project_id"]),
        user_id=str(job["owner_user_id"]), authoring_revision=current, previews=False)
    if not projection or projection.get("run_id") != evidence.run_id:
        raise CheckpointProducerClosed("Director projection differs from verified run")
    await service.require_current(project_id=str(job["project_id"]),
                                  user_id=str(job["owner_user_id"]), projection=projection)
    lane = "frames" if binding["operation"] == "frames" else "clips"
    media = projection.get(lane)
    if not isinstance(media, list) or len(media) != evidence.generated_count:
        raise CheckpointProducerClosed("Director projection has incomplete generated media")
    cloud_assets: dict[str, dict] = {}
    for row in media:
        ref = row.get("artifact") if isinstance(row, dict) else None
        if not isinstance(ref, dict) or not ref.get("artifact_id"):
            raise CheckpointProducerClosed("Director generated item lacks an immutable artifact")
        artifact = await service.cloud.describe(project_id=str(job["project_id"]),
            user_id=str(job["owner_user_id"]), artifact_id=ref["artifact_id"])
        if artifact.reference() != ref or artifact.role != ("frame" if lane == "frames" else "clip"):
            raise CheckpointProducerClosed("Director generated artifact differs from cloud index")
        path = f"ms/{service.cloud.namespace}/{artifact.role}/{artifact.artifact_id}"
        if path in cloud_assets:
            raise CheckpointProducerClosed("Director generated artifact identity was reused")
        cloud_assets[path] = {"assetId": artifact.artifact_id, "sha256": artifact.sha256,
            "bytes": artifact.byte_size, "bucket": artifact.bucket, "objectPath": artifact.object_key}
    comic_paths: tuple[str, ...] = ()
    if "pages_rendered" in evidence.required_facts:
        graph = open_story_atom_graph(root)
        if not graph.ready:
            raise CheckpointProducerClosed("current comic graph is unavailable")
        pages = _comic_pages(graph, expected_authoring_revision=current)
        comic_paths = tuple(page.media_artifact_id for page in pages)
        if (not comic_paths or len(comic_paths) != evidence.comic_page_count
                or len(set(comic_paths)) != len(comic_paths)):
            raise CheckpointProducerClosed("current comic page set differs from terminal proof")
    registry = PackageRegistry.load(root, current_authoring_revision=current,
                                    require_current=True, allow_legacy=False)
    heads = _canonical_heads(root, staged_receipt, roles=HEAD_ROLES,
                             package_path=registry.manifest.path)
    staged_assets = _review_assets(root, staged_receipt, comic_paths, heads)
    if set(staged_assets) & set(cloud_assets):
        raise CheckpointProducerClosed("Director media overlaps staged canonical bytes")
    all_assets = {**staged_assets, **cloud_assets}
    result = _base(job, operation, current, current, list(evidence.scopes), all_assets,
                   list(evidence.required_facts), heads)
    checker = result["checker"]
    checker.update(run_id=evidence.run_id, authoring_revision=current,
        verified_prerequisites=list(evidence.verified_prerequisites),
        observed_generated={"total": evidence.generated_count,
                            "accepted": evidence.observed_accepted_count},
        assembly_reference=evidence.assembly_reference,
        comic_page_count=evidence.comic_page_count,
        comic_page_paths=list(comic_paths),
        artifact_paths=sorted([*cloud_assets, *comic_paths]),
        projection_fingerprint=projection.get("fingerprint"))
    if not checker["artifact_paths"] or (operation == "video_generation"
        and evidence.assembly_reference is None):
        raise CheckpointProducerClosed("Director terminal has no complete publication set")
    return result


def unsupported_evidence(operation: str) -> None:
    """Keep variable media/reference gates shut until their SQL index binder lands."""
    if operation not in GATE_PRODUCERS:
        raise CheckpointProducerClosed("unknown checkpoint producer")
    raise CheckpointProducerClosed(
        f"{operation} has no independently indexed complete publication set yet"
    )
