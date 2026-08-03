"""Persisted aggregate phase artifacts — lossless technical boundary only.

Creative fields survive. Full phase schemas are diagnostics for AI review,
not hard reject reasons for normalized/enriched content.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom.v12.findings import ContractError, make_finding
from storyatom.v12.schema_registry import SchemaRegistry

META = {"schema_version", "producer_version", "wire_phase", "migration", "canon_hash", "_wire_review", "_coercion_lineage"}
# Expected top-level containers — extra keys are *preserved*, not rejected.
EXPECTED_CONTAINERS = {
    "world": (),  # flexible world shape
    "story": (),
    "entities": ("cast", "locations", "props"),
    "scenes": ("scenes",),
    "beats": ("by_scene",),
    "frames": ("frames",),
}


def validate_persisted_artifact(value: dict[str, Any], *, kind: str, registry: SchemaRegistry | None = None) -> dict[str, Any]:
    """Technical checks only: object, phase identity, aggregate container types."""
    if kind not in EXPECTED_CONTAINERS:
        raise ValueError(f"Unknown persisted artifact kind {kind!r}")
    if not isinstance(value, dict):
        raise ContractError(
            "schema",
            [
                make_finding(
                    code="ARTIFACT_TOP_LEVEL_TYPE",
                    phase_owner=kind,
                    path="$",
                    message="Persisted artifact must be a JSON object",
                    evidence={"actual_type": type(value).__name__},
                    domain="technical",
                    blocking=True,
                    severity="error",
                )
            ],
        )
    expected_phase = "enrich" if kind == "entities" else kind
    wire_phase = value.get("wire_phase")
    if wire_phase is not None and wire_phase != expected_phase:
        raise ContractError(
            "schema",
            [
                make_finding(
                    code="ARTIFACT_PHASE_MISMATCH",
                    phase_owner=kind,
                    path="$.wire_phase",
                    message="Persisted artifact phase does not match its path",
                    evidence={"expected": expected_phase, "actual": wire_phase},
                    domain="technical",
                    blocking=True,
                    severity="error",
                )
            ],
        )
    # Lossless: keep everything except we return a working copy for mutation safety
    payload = deepcopy(value)
    if kind == "entities":
        for group in EXPECTED_CONTAINERS["entities"]:
            if group not in payload:
                payload[group] = {}
            if not isinstance(payload.get(group), dict):
                raise ContractError(
                    "schema",
                    [
                        make_finding(
                            code="ARTIFACT_AGGREGATE_SHAPE",
                            phase_owner=kind,
                            path=f"$.{group}",
                            message="Entity aggregate group must be an id-keyed object",
                            evidence={"actual": type(payload.get(group)).__name__},
                            domain="technical",
                            blocking=True,
                            severity="error",
                        )
                    ],
                )
    elif kind == "beats":
        if not isinstance(payload.get("by_scene"), dict):
            # Accept raw list under beats for legacy; wrap
            if isinstance(payload.get("beats"), list):
                payload["by_scene"] = {"_unassigned": {"beats": payload["beats"], "parent_scene_id": "_unassigned"}}
            else:
                raise ContractError(
                    "schema",
                    [
                        make_finding(
                            code="ARTIFACT_AGGREGATE_SHAPE",
                            phase_owner=kind,
                            path="$.by_scene",
                            message="Beat aggregate must be keyed by scene",
                            evidence={},
                            domain="technical",
                            blocking=True,
                            severity="error",
                        )
                    ],
                )
        # Preserve all creative fields on each scene document (including normalize annotations).
    elif kind == "frames":
        if not isinstance(payload.get("frames"), list):
            raise ContractError(
                "schema",
                [
                    make_finding(
                        code="ARTIFACT_AGGREGATE_SHAPE",
                        phase_owner=kind,
                        path="$.frames",
                        message="Frame aggregate must contain a list",
                        evidence={},
                        domain="technical",
                        blocking=True,
                        severity="error",
                    )
                ],
            )
    elif kind == "scenes":
        if "scenes" not in payload:
            payload["scenes"] = []
        if not isinstance(payload.get("scenes"), list):
            raise ContractError(
                "schema",
                [
                    make_finding(
                        code="ARTIFACT_AGGREGATE_SHAPE",
                        phase_owner=kind,
                        path="$.scenes",
                        message="Scenes aggregate must be a list",
                        evidence={"actual": type(payload.get("scenes")).__name__},
                        domain="technical",
                        blocking=True,
                        severity="error",
                    )
                ],
            )
    return payload


def migrate_legacy_persisted_artifact(value: dict[str, Any], *, kind: str, registry: SchemaRegistry | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Value-preserving adapter for unversioned aggregates — no content-schema rejection."""
    if kind not in EXPECTED_CONTAINERS:
        raise ValueError(f"Unknown persisted artifact kind {kind!r}")
    payload = validate_persisted_artifact(value if isinstance(value, dict) else {}, kind=kind, registry=registry)
    report = {
        "schema_version": "1.2",
        "producer_version": "storyatom-v1.2",
        "source_format": "unversioned-persisted-aggregate",
        "target_format": "storyatom.project_graph/v1.2",
        "artifact_kind": kind,
        "status": "migrated",
        "findings": [],
    }
    return payload, report
