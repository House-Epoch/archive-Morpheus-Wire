"""Run manifest and per-phase trace artifacts for v1.2 observability."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from storyatom.sandbox.project import SandboxProject
from storyatom.v12.contracts import stable_hash


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def empty_run_manifest(project_id: str, contract: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "1.2",
        "producer_version": "storyatom-v1.2",
        "project_id": project_id,
        "contract_hash": contract.get("contract_hash"),
        "policy_hash": stable_hash(contract.get("creative_policy") or {}),
        "scope_hash": stable_hash(contract.get("scope_contract") or {}),
        "phases": {},
        "created_at": _now(),
        "updated_at": _now(),
        "node_counts": {},
        "validation_summary": {},
    }


def ensure_run_manifest(project: SandboxProject) -> dict[str, Any]:
    if project.exists("graph/run_manifest.json"):
        return project.read_json("graph/run_manifest.json")
    contract = project.read_json("graph/project_contract.json") if project.exists("graph/project_contract.json") else {}
    manifest = empty_run_manifest(project.project_id, contract)
    project.write_json("graph/run_manifest.json", manifest)
    return manifest


def record_phase_trace(
    project: SandboxProject,
    phase: str,
    *,
    input_hash: str | None = None,
    output_hash: str | None = None,
    findings: list[dict[str, Any]] | None = None,
    retries: int = 0,
    timing_ms: int | None = None,
    counts: dict[str, int] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist a phase trace and fold it into the run manifest."""
    manifest = ensure_run_manifest(project)
    row = {
        "schema_version": "1.2",
        "phase": phase,
        "recorded_at": _now(),
        "input_hash": input_hash,
        "output_hash": output_hash,
        "findings": list(findings or []),
        "retries": retries,
        "timing_ms": timing_ms,
        "counts": dict(counts or {}),
        **dict(extra or {}),
    }
    project.write_json(f"agents/traces/{phase}.json", row)
    phases = dict(manifest.get("phases") or {})
    phases[phase] = {
        "trace_path": f"agents/traces/{phase}.json",
        "output_hash": output_hash,
        "retries": retries,
        "timing_ms": timing_ms,
        "counts": dict(counts or {}),
        "finding_count": len(findings or []),
        "recorded_at": row["recorded_at"],
    }
    manifest["phases"] = phases
    if counts:
        node_counts = dict(manifest.get("node_counts") or {})
        node_counts.update(counts)
        manifest["node_counts"] = node_counts
    manifest["updated_at"] = _now()
    project.write_json("graph/run_manifest.json", manifest)
    return row


def finalize_run_manifest(project: SandboxProject, *, validation_summary: dict[str, Any], content_sha256: str | None = None) -> dict[str, Any]:
    manifest = ensure_run_manifest(project)
    manifest["validation_summary"] = dict(validation_summary)
    if content_sha256:
        manifest["content_sha256"] = content_sha256
    manifest["updated_at"] = _now()
    if project.exists("graph/project_contract.json"):
        contract = project.read_json("graph/project_contract.json")
        manifest["contract_hash"] = contract.get("contract_hash")
        manifest["policy_hash"] = stable_hash(contract.get("creative_policy") or {})
        manifest["scope_hash"] = stable_hash(contract.get("scope_contract") or {})
    project.write_json("graph/run_manifest.json", manifest)
    return manifest
