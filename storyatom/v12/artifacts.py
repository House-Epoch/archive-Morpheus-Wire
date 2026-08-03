"""Validation for persisted aggregate phase artifacts (distinct from model payloads)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom.v12.findings import ContractError, Finding
from storyatom.v12.schema_registry import SchemaRegistry


META = {"schema_version", "producer_version", "wire_phase", "migration", "canon_hash"}
ALLOWED = {
    "world": {"world", "cast", "locations", "props", "factions", "assumptions", "has_more"},
    "story": {"logline", "time_span", "narratives", "dialogue_turns", "dialogue", "key_events", "assumptions", "has_more"},
    "entities": {"cast", "locations", "props"},
    "scenes": {"scenes", "assumptions", "has_more", "target_scenes", "passes"},
    "beats": {"by_scene"},
    "frames": {"frames", "coverage_slots", "scene_shot_plans", "rep_states", "prompt_projections"},
}


def _raise(findings: list[Finding]) -> None:
    if findings:
        raise ContractError("schema", findings)


def _extra_findings(payload: dict[str, Any], kind: str) -> list[Finding]:
    return [Finding(severity="error", code="ARTIFACT_UNKNOWN_FIELD", phase_owner=kind, path=f"$.{key}", evidence={"field": key, "artifact_kind": kind}, repair_route=kind, message="Field is not allowed in the persisted aggregate artifact") for key in sorted(set(payload) - ALLOWED[kind])]


def validate_persisted_artifact(value: dict[str, Any], *, kind: str, registry: SchemaRegistry | None = None) -> dict[str, Any]:
    if kind not in ALLOWED:
        raise ValueError(f"Unknown persisted artifact kind {kind!r}")
    registry = registry or SchemaRegistry()
    _raise(registry.validate(value, "persisted-artifact.schema.json", phase_owner=kind))
    expected_phase = "enrich" if kind == "entities" else kind
    if value.get("wire_phase") != expected_phase:
        raise ContractError("schema", [Finding(severity="error", code="ARTIFACT_PHASE_MISMATCH", phase_owner=kind, path="$.wire_phase", evidence={"expected": expected_phase, "actual": value.get("wire_phase")}, repair_route=kind, message="Persisted artifact phase does not match its path")])
    payload = {key: deepcopy(item) for key, item in value.items() if key not in META}
    _raise(_extra_findings(payload, kind))
    if kind in {"world", "story"}:
        _raise(registry.validate(payload, f"{kind}.schema.json", phase_owner=kind))
    elif kind == "entities":
        for group in ("cast", "locations", "props"):
            if not isinstance(payload.get(group), dict):
                raise ContractError("schema", [Finding(severity="error", code="ARTIFACT_AGGREGATE_SHAPE", phase_owner=kind, path=f"$.{group}", evidence={"actual": type(payload.get(group)).__name__}, repair_route=kind, message="Entity aggregate group must be an id-keyed object")])
            for node_id, node in payload[group].items():
                _raise(registry.validate(node, "entity_enrich.schema.json", phase_owner=kind, path_prefix=f"$.{group}.{node_id}"))
    elif kind == "scenes":
        raw = {"scenes": payload.get("scenes"), "has_more": bool(payload.get("has_more", False)), "assumptions": payload.get("assumptions") or []}
        _raise(registry.validate(raw, "scenes.schema.json", phase_owner=kind))
    elif kind == "beats":
        if not isinstance(payload.get("by_scene"), dict):
            raise ContractError("schema", [Finding(severity="error", code="ARTIFACT_AGGREGATE_SHAPE", phase_owner=kind, path="$.by_scene", evidence={}, repair_route=kind, message="Beat aggregate must be keyed by scene")])
        cleaned: dict[str, Any] = {}
        for scene_id, document in payload["by_scene"].items():
            document = {key: deepcopy(item) for key, item in document.items() if key not in META | {"normalize_remarks"}}
            document.setdefault("parent_scene_id", scene_id)
            document.setdefault("has_more", False)
            _raise(registry.validate(document, "beats.schema.json", phase_owner=kind, path_prefix=f"$.by_scene.{scene_id}"))
            cleaned[scene_id] = document
        payload["by_scene"] = cleaned
    elif kind == "frames":
        if not isinstance(payload.get("frames"), list):
            raise ContractError("schema", [Finding(severity="error", code="ARTIFACT_AGGREGATE_SHAPE", phase_owner=kind, path="$.frames", evidence={}, repair_route=kind, message="Frame aggregate must contain a list")])
        for index, frame in enumerate(payload["frames"]):
            _raise(registry.validate(frame, "frames.schema.json", phase_owner=kind, path_prefix=f"$.frames[{index}]"))
    return payload


def migrate_legacy_persisted_artifact(value: dict[str, Any], *, kind: str, registry: SchemaRegistry | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate an unversioned persisted aggregate and record a value-preserving adapter."""
    if kind not in ALLOWED:
        raise ValueError(f"Unknown persisted artifact kind {kind!r}")
    registry = registry or SchemaRegistry()
    payload = deepcopy(value)
    _raise(_extra_findings(payload, kind))
    legacy_root = registry.schemas_root
    if kind in {"world", "story", "scenes"}:
        _raise(registry.validate(payload, str(legacy_root / f"{kind}.schema.json"), phase_owner="migration"))
    elif kind == "entities":
        for group in ("cast", "locations", "props"):
            if not isinstance(payload.get(group), dict):
                raise ContractError("migration", [Finding(severity="error", code="MIGRATION_AMBIGUOUS_LEGACY_FIELD", phase_owner="migration", path=f"$.{group}", evidence={}, repair_route="enrich", message="Legacy entity aggregate group must be id-keyed")])
            for node_id, node in payload[group].items():
                _raise(registry.validate(node, str(legacy_root / "entity_enrich.schema.json"), phase_owner="migration", path_prefix=f"$.{group}.{node_id}"))
    elif kind == "beats":
        if not isinstance(payload.get("by_scene"), dict):
            raise ContractError("migration", [Finding(severity="error", code="MIGRATION_AMBIGUOUS_LEGACY_FIELD", phase_owner="migration", path="$.by_scene", evidence={}, repair_route="beats", message="Legacy beat aggregate must be scene-keyed")])
        for scene_id, document in payload["by_scene"].items():
            _raise(registry.validate(document, str(legacy_root / "beats.schema.json"), phase_owner="migration", path_prefix=f"$.by_scene.{scene_id}"))
    elif kind == "frames":
        if not isinstance(payload.get("frames"), list):
            raise ContractError("migration", [Finding(severity="error", code="MIGRATION_AMBIGUOUS_LEGACY_FIELD", phase_owner="migration", path="$.frames", evidence={}, repair_route="frames", message="Legacy frame aggregate must contain a list")])
        for index, frame in enumerate(payload["frames"]):
            _raise(registry.validate(frame, str(legacy_root / "frames.schema.json"), phase_owner="migration", path_prefix=f"$.frames[{index}]"))
    report = {"schema_version": "1.2", "producer_version": "storyatom-v1.2", "source_format": "unversioned-persisted-aggregate", "target_format": "storyatom.project_graph/v1.2", "artifact_kind": kind, "status": "migrated", "findings": []}
    _raise(registry.validate(report, "migration-report.schema.json", phase_owner="migration"))
    return payload, report
