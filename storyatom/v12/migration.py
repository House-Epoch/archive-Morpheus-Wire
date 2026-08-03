"""Explicit, validated legacy-to-v1.2 migration boundaries."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom.v12 import PRODUCER_VERSION, SCHEMA_VERSION
from storyatom.v12.contracts import stable_hash
from storyatom.v12.findings import ContractError, Finding
from storyatom.v12.schema_registry import SchemaRegistry


LEGACY_FINAL_FORMATS = {"storyatom.story_atom/v1", "storyatom.project_graph/v1"}
SCHEMA_BY_KIND = {"world": "world.schema.json", "story": "story.schema.json", "entities": "entity_enrich.schema.json", "scenes": "scenes.schema.json", "beats": "beats.schema.json", "frames": "frames.schema.json"}


def _error(code: str, path: str, message: str, evidence: dict[str, Any]) -> ContractError:
    return ContractError("migration", [Finding(severity="error", code=code, phase_owner="migration", path=path, evidence=evidence, repair_route="migration", message=message)])


def migrate_legacy_wire(data: dict[str, Any], *, artifact_kind: str, registry: SchemaRegistry | None = None) -> dict[str, Any]:
    if artifact_kind not in SCHEMA_BY_KIND:
        raise _error("MIGRATION_UNKNOWN_ARTIFACT", "$", "No deterministic migration is registered for this artifact kind", {"artifact_kind": artifact_kind})
    registry = registry or SchemaRegistry()
    payload = deepcopy(data)
    # A version stamp is a claim, not proof: validate even already-v2 data.
    for metadata in ("schema_version", "producer_version", "wire_phase", "migration"):
        payload.pop(metadata, None)
    legacy_findings = registry.validate(payload, str(registry.schemas_root / SCHEMA_BY_KIND[artifact_kind]), phase_owner="migration")
    if legacy_findings:
        raise ContractError("migration", legacy_findings)
    target_findings = registry.validate(payload, SCHEMA_BY_KIND[artifact_kind], phase_owner="migration")
    if target_findings:
        raise ContractError("migration", [Finding(severity=item.severity, code="MIGRATION_AMBIGUOUS_LEGACY_FIELD", phase_owner="migration", path=item.path, evidence=item.evidence, repair_route=artifact_kind, message=f"Legacy value cannot be deterministically promoted: {item.message}") for item in target_findings])
    migrated = deepcopy(payload)
    migrated.update({"schema_version": SCHEMA_VERSION, "producer_version": f"{PRODUCER_VERSION}:migration", "migration": {"from": data.get("format") or data.get("schema_version") or "unversioned-legacy-wire", "artifact_kind": artifact_kind, "strategy": "validated-value-preserving"}})
    return migrated


def migrate_legacy_final_graph(graph: dict[str, Any], *, project_contract: dict[str, Any] | None, registry: SchemaRegistry | None = None) -> dict[str, Any]:
    registry = registry or SchemaRegistry()
    # Interim dual-name stamps (app 1.2 / graph 2.1) are rewritten to the single
    # canon version 1.2 for all contracts and formats.
    if graph.get("format") in {"storyatom.project_graph/v1.2", "storyatom.project_graph/v2.1"} or graph.get("schema_version") in {SCHEMA_VERSION, "2.1"}:
        current = deepcopy(graph)
        current["format"] = "storyatom.project_graph/v1.2"
        current["schema_version"] = SCHEMA_VERSION

        def _restamp(value: Any) -> Any:
            if isinstance(value, dict):
                out = {key: _restamp(child) for key, child in value.items()}
                if out.get("schema_version") in {"2.1", SCHEMA_VERSION}:
                    out["schema_version"] = SCHEMA_VERSION
                return out
            if isinstance(value, list):
                return [_restamp(child) for child in value]
            return value

        current = _restamp(current)
        findings = registry.validate(current, "project-graph.schema.json", phase_owner="migration")
        if findings:
            raise ContractError("migration", findings)
        return current
    current = graph.get("format")
    if current not in LEGACY_FINAL_FORMATS:
        raise _error("MIGRATION_UNSUPPORTED_VERSION", "$.format", "Final graph version is not supported", {"format": current})
    legacy_findings = registry.validate(graph, str(registry.schemas_root / "story_atom.schema.json"), phase_owner="migration")
    if legacy_findings:
        raise ContractError("migration", legacy_findings)
    if not project_contract:
        raise _error("MIGRATION_PROJECT_CONTRACT_REQUIRED", "$.project_contract", "Legacy final graphs lack policy/scope authority; supply an explicit compiled project contract", {"format": current})
    compatibility = deepcopy(graph)
    compatibility["format"] = "storyatom.compatibility_projection/v1"
    frames = [frame for scene in (graph.get("scenes") or []) for beat in (scene.get("beats") or []) for frame in (beat.get("frames") or [])]
    from storyatom.v12.canon import canonical_fact, freeze_canon, make_evidence

    evidence = make_evidence("legacy_final_graph", "artifact", {"format": current}, "Validated legacy final graph migrated to v1.2")
    facts = {
        "world": canonical_fact(graph.get("world") or {}, evidence_ids=[evidence["id"]], inference_kind="explicit", confidence=1),
        "story": canonical_fact(graph.get("story") or {}, evidence_ids=[evidence["id"]], inference_kind="explicit", confidence=1),
    }
    frozen = freeze_canon("extraction", facts, [evidence], [])
    result: dict[str, Any] = {
        "format": "storyatom.project_graph/v1.2", "schema_version": SCHEMA_VERSION, "producer_version": f"{PRODUCER_VERSION}:migration", "project_id": project_contract["project_id"],
        "source_manifest": (graph.get("meta") or {}).get("intake") or {}, "project_contract": deepcopy(project_contract), "creative_policy": deepcopy(project_contract["creative_policy"]), "scope_contract": deepcopy(project_contract["scope_contract"]), "scope_plan": deepcopy(project_contract["scope_plan"]), "budget_ledger": deepcopy(project_contract["budget_ledger"]),
        "evidence_graph": {"schema_version": "1.2", "sources": [], "evidence": [evidence]},
        "canon_graph": {"schema_version": "1.2", **frozen, "creative_deltas": [], "world": deepcopy(graph.get("world") or {}), "story": deepcopy(graph.get("story") or {}), "scenes": deepcopy(graph.get("scenes") or [])},
        "cinematic_graph": {"schema_version": "1.2", "scene_shot_plans": [], "coverage_slots": [], "coverage_obligations": [], "coverage_waivers": [], "state_checkpoints": [], "frames": frames, "rep_states": [], "prompt_projections": []},
        "validation_findings": [], "package_acceptance": {"schema_version": "1.2", "producer_version": f"{PRODUCER_VERSION}:migration", "hard_error_count": 0, "soft_finding_count": 0, "package_allowed": True, "finding_ids": []},
        "build_manifest": {"schema_version": "1.2", "contract_hash": project_contract["contract_hash"], "artifact_hashes": {}, "counts": deepcopy(graph.get("stats") or {})},
        "compatibility_projection": compatibility,
    }
    result["build_manifest"]["content_sha256"] = stable_hash({k: v for k, v in result.items() if k != "build_manifest"})
    findings = registry.validate(result, "project-graph.schema.json", phase_owner="migration")
    if findings:
        raise ContractError("migration", findings)
    return result
