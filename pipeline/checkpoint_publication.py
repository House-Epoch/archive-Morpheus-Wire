"""Envelope for the existing owned terminal transition's review evidence.

The worker supplies its authentic publisher receipt and registered semantic
checker result. This module neither runs a checker nor infers one from files.
The SQL terminal wrapper verifies job/fence/source and commits this proof with
the existing job transition. Missing old receipts require reconciliation.
"""
from __future__ import annotations

from typing import Any, Mapping
from uuid import UUID


GATE_BY_PRODUCER = {
    "atom_outline": "skeleton", "preproduction_build": "pre_assets",
    "reference_build": "references", "script_generation": "script",
    "frame_generation": "timeline", "video_generation": "video",
}


def terminal_publication(
    job: Mapping[str, Any], receipt: Mapping[str, Any], checker: Mapping[str, Any],
    *, launch_intent: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    operation = str(job.get("job_key") or "")
    gate = GATE_BY_PRODUCER.get(operation)
    if gate is None or receipt.get("operation") != operation:
        raise ValueError("checkpoint_publication_operation_mismatch")
    owner = str(job.get("owner_user_id") or "")
    project = str(job.get("project_id") or "")
    if not owner or not project or receipt.get("projectId") != project or receipt.get("ownerUserId") != owner:
        raise ValueError("checkpoint_publication_owner_or_project_mismatch")
    if checker.get("passed") is not True or not checker.get("kind") or not checker.get("scope"):
        raise ValueError("checkpoint_publication_semantic_checker_required")
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    input_revision = str(receipt.get("inputAuthoringRevision") or "")
    if operation == "atom_outline":
        if (launch_intent is None or launch_intent.get("id") != payload.get("storyatom_launch_intent_id")
                or launch_intent.get("project_id") != project or launch_intent.get("owner_user_id") != owner):
            raise ValueError("checkpoint_publication_launch_intent_required")
        # A first Outline has no prior graph. Its actual input is the immutable
        # source launch receipt; the output is the new authored graph revision.
        input_revision = str(launch_intent.get("input_revision") or "")
    output_revision = str(receipt.get("outputAuthoringRevision") or "")
    if not input_revision or not output_revision:
        raise ValueError("checkpoint_publication_revisions_required")
    expected_input = str(job.get("expected_authoring_revision") or "")
    transition = payload.get("authoringRevisionTransition") or {}
    if operation != "atom_outline" and expected_input and input_revision != expected_input and transition.get("from") != input_revision:
        raise ValueError("checkpoint_publication_input_revision_mismatch")
    artifacts = receipt.get("artifacts")
    if not isinstance(artifacts, dict) or not artifacts:
        raise ValueError("checkpoint_publication_artifacts_required")
    identities = []
    for path, row in sorted(artifacts.items()):
        if not isinstance(path, str) or not isinstance(row, dict) or not path or path.startswith(("/", "\\")) or ".." in path.split("/"):
            raise ValueError("checkpoint_publication_artifact_invalid")
        sha = str(row.get("sha256") or "")
        if len(sha) != 64 or any(char not in "0123456789abcdef" for char in sha):
            raise ValueError("checkpoint_publication_artifact_invalid")
        size = row.get("bytes", row.get("byteSize"))
        if not isinstance(size, int) or isinstance(size, bool) or size < 1 or not row.get("bucket") or not row.get("objectPath"):
            raise ValueError("checkpoint_publication_artifact_invalid")
        identities.append({"logicalPath": path, "assetId": str(UUID(str(row.get("assetId")))),
                           "sha256": sha, "byteSize": size,
                           "bucket": row["bucket"], "objectPath": row["objectPath"]})
    admission = payload.get("approval_authority") or {}
    consumed = admission.get("command_id")
    if operation != "atom_outline" and not consumed:
        raise ValueError("checkpoint_publication_consumed_approval_required")
    return {
        "p_project_id": project, "p_owner_user_id": str(UUID(owner)),
        "p_job_id": str(UUID(str(job.get("id")))),
        "p_fence_token": str(UUID(str(job.get("project_fence_token")))),
        "p_fence_version": int(job.get("project_fence_version") or 0),
        "p_gate": gate, "p_input_revision": input_revision,
        "p_output_revision": output_revision, "p_artifacts": identities,
        "p_checker": dict(checker), "p_consumed_command_id": str(UUID(str(consumed))) if consumed else None,
    }
