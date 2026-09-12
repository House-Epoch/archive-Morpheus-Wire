"""Project display facts derived from durable jobs, never execution authority."""
from __future__ import annotations

from typing import Any


def project_runtime_projection(project: dict[str, Any], jobs: list[dict[str, Any]]) -> tuple[dict[str, Any], list[str]]:
    result = dict(project)
    metadata = dict(result.get("metadata") or {})
    # Uploaded/derived file inventory was historically called sourceFiles.
    # Only the Story Atom source index grants canonical source authority.
    if "sourceFiles" in metadata:
        metadata["inputFileInventory"] = metadata.pop("sourceFiles")
    metadata["inputFileInventoryAuthority"] = "historical_inventory_only"
    result["metadata"] = metadata
    result["artifactStatus"] = project.get("status")
    active = [job for job in jobs if job.get("status") in {"queued", "running", "cancel_requested"}]
    authoring = [job for job in active if job.get("job_key") == "atom_outline"]
    anomalies = []
    if authoring:
        result["status"] = "authoring"
        if project.get("status") in {"ready", "complete"}:
            anomalies.append("ready_with_active_authoring")
        if any("reference" in str(job.get("message") or "").lower() for job in authoring):
            anomalies.append("authoring_with_reference_progress")
    elif any(job.get("job_key") == "atom_outline" and job.get("status") in {"error", "failed", "cancelled"} for job in jobs):
        result["status"] = "needs_repair"
    for job in active:
        payload = job.get("payload") or {}
        if str(payload.get("dispatch_revision") or "").lower() in {"", "dev"} and payload.get("worker_build_revision") not in {None, "", "dev"}:
            anomalies.append("deployed_job_missing_dispatch_revision")
    return result, sorted(set(anomalies))


def outline_watchdog_seconds() -> float:
    """One provider lane, adapter persistence grace, then worker save margin."""
    import os
    from pipeline.storyatom.adapter import DEFAULT_SOL_REQUEST_TIMEOUT_SECONDS, DEFAULT_TIMEOUT_SECONDS
    provider = float(os.getenv("OPENAI_REQUEST_TIMEOUT_SECONDS") or DEFAULT_SOL_REQUEST_TIMEOUT_SECONDS)
    minimum = max(provider + 120, DEFAULT_TIMEOUT_SECONDS) + 120
    return max(minimum, float(os.getenv("MORPHEUSWIRE_WORKER_OUTLINE_WATCHDOG_SECONDS") or minimum))
