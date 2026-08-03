"""JSON parse + technical transport boundary for model wire.

Phase schemas are *guidance* for agents and AI review diagnostics — not hard
creative contracts. Only unusable transport (invalid JSON, non-object payload)
blocks after one formatting-repair attempt.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from storyatom.v12 import PRODUCER_VERSION, SCHEMA_VERSION
from storyatom.v12.findings import ContractError, Finding, make_finding


class SchemaRegistry:
    def __init__(self, workspace_root: Path | None = None):
        root = workspace_root or Path(__file__).resolve().parents[2]
        self.schemas_root = root / "schemas"
        self._cache: dict[str, dict[str, Any]] = {}

    def resolve(self, name: str) -> Path:
        candidate = Path(name)
        paths = []
        if candidate.is_absolute():
            paths.append(candidate)
        else:
            paths.extend(
                [
                    self.schemas_root / "v1.2" / candidate,
                    self.schemas_root / "v2.1" / candidate,
                    self.schemas_root / candidate,
                ]
            )
        for path in paths:
            if path.is_file():
                return path.resolve()
        raise FileNotFoundError(f"Unknown Story Atom schema: {name}")

    def load(self, name: str) -> dict[str, Any]:
        path = self.resolve(name)
        key = str(path)
        if key not in self._cache:
            schema = json.loads(path.read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
            self._cache[key] = schema
        return self._cache[key]

    def validate(
        self,
        instance: Any,
        schema_name: str,
        *,
        phase_owner: str,
        path_prefix: str = "$",
        domain: str = "semantic",
        blocking: bool = False,
    ) -> list[Finding]:
        """Schema check for diagnostics. Default: semantic, non-blocking."""
        schema = self.load(schema_name)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        findings: list[Finding] = []
        for error in sorted(validator.iter_errors(instance), key=lambda item: list(item.absolute_path)):
            suffix = "".join(
                f"[{part}]" if isinstance(part, int) else f".{part}"
                for part in error.absolute_path
            )
            base_path = path_prefix + suffix
            exact: list[tuple[str, str]] = []
            if error.validator == "required" and isinstance(error.instance, dict):
                for required in error.validator_value:
                    if required not in error.instance:
                        exact.append((f"{base_path}.{required}", f"Required property {required!r} is missing"))
            elif error.validator in {"additionalProperties", "unevaluatedProperties"} and isinstance(error.instance, dict):
                allowed = set((error.schema.get("properties") or {}).keys())
                for unknown in sorted(set(error.instance) - allowed):
                    exact.append((f"{base_path}.{unknown}", f"Property {unknown!r} is not listed in schema guidance (preserved)"))
            if not exact:
                exact.append((base_path, error.message))
            for path, message in exact:
                findings.append(
                    make_finding(
                        code="SEMANTIC_SCHEMA_GUIDANCE" if domain == "semantic" else "SCHEMA_VALIDATION_FAILED",
                        phase_owner=phase_owner,
                        path=path,
                        message=message,
                        evidence={
                            "validator": error.validator,
                            "validator_value": error.validator_value,
                            "schema": schema_name,
                        },
                        severity="warning" if not blocking else "error",
                        domain=domain,
                        blocking=blocking,
                    )
                )
        return findings

    def check_all(self) -> list[Path]:
        paths = sorted(self.schemas_root.rglob("*.schema.json"))
        for path in paths:
            self.load(str(path))
        return paths


def parse_json_strict(raw: str, *, phase_owner: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError as error:
        finding = make_finding(
            code="PARSE_INVALID_JSON",
            phase_owner=phase_owner,
            path=f"$@line:{error.lineno}:column:{error.colno}",
            message=error.msg,
            evidence={"line": error.lineno, "column": error.colno, "position": error.pos},
            domain="technical",
            blocking=True,
            severity="error",
        )
        raise ContractError("parse", [finding]) from error


def _unwrap_wire(document: Any, *, phase_owner: str) -> tuple[dict[str, Any], str | None, list[Finding]]:
    """Accept preferred wire envelope or a bare JSON object payload."""
    notes: list[Finding] = []
    if not isinstance(document, dict):
        raise ContractError(
            "schema",
            [
                make_finding(
                    code="WIRE_NON_OBJECT",
                    phase_owner=phase_owner,
                    path="$",
                    message="Model output must be a JSON object",
                    evidence={"actual_type": type(document).__name__},
                    domain="technical",
                    blocking=True,
                    severity="error",
                )
            ],
        )
    # Preferred envelope
    if "payload" in document and isinstance(document.get("payload"), dict):
        phase = document.get("phase")
        if phase is not None and phase != phase_owner:
            notes.append(
                make_finding(
                    code="WIRE_PHASE_MISMATCH",
                    phase_owner=phase_owner,
                    path="$.phase",
                    message="Wire phase differs from invoking role (accepted; role wins for stamp)",
                    evidence={"expected": phase_owner, "actual": phase},
                    domain="technical",
                    blocking=False,
                    severity="warning",
                )
            )
        producer = document.get("producer_version")
        return dict(document["payload"]), str(producer) if producer is not None else None, notes
    # Bare object is the payload itself
    if set(document.keys()) <= {"schema_version", "producer_version", "phase", "payload"} and document.get("payload") is not None:
        # Envelope with non-dict payload
        raise ContractError(
            "schema",
            [
                make_finding(
                    code="WIRE_UNUSABLE_PAYLOAD",
                    phase_owner=phase_owner,
                    path="$.payload",
                    message="Wire payload must be a JSON object",
                    evidence={"actual_type": type(document.get("payload")).__name__},
                    domain="technical",
                    blocking=True,
                    severity="error",
                )
            ],
        )
    notes.append(
        make_finding(
            code="WIRE_BARE_OBJECT",
            phase_owner=phase_owner,
            path="$",
            message="Accepted bare JSON object as phase payload (no envelope)",
            evidence={},
            domain="technical",
            blocking=False,
            severity="info",
        )
    )
    return dict(document), None, notes


def parse_and_validate_model_wire(
    raw: str,
    *,
    payload_schema: str,
    phase_owner: str,
    registry: SchemaRegistry,
    hard_schema: bool = False,
) -> dict[str, Any]:
    """Parse model JSON; enforce technical transport only.

    ``hard_schema=True`` restores legacy fail-closed content schema (tests/tools only).
    """
    document = parse_json_strict(raw, phase_owner=phase_owner)
    payload_body, producer, transport_notes = _unwrap_wire(document, phase_owner=phase_owner)

    from storyatom.v12.wire_coerce import coerce_payload

    payload_body = coerce_payload(payload_schema, payload_body)

    # Schema is guidance unless hard_schema is requested.
    guidance = registry.validate(
        payload_body,
        payload_schema,
        phase_owner=phase_owner,
        path_prefix="$.payload",
        domain="technical" if hard_schema else "semantic",
        blocking=hard_schema,
    )
    if hard_schema and guidance:
        raise ContractError("schema", guidance)

    # Technical: duplicate owned IDs only (not creative completeness).
    from storyatom.v12.integrity import validate_raw_owned_ids

    try:
        validate_raw_owned_ids(payload_body, phase_owner=phase_owner)
    except ContractError:
        raise

    payload = dict(payload_body)
    payload["schema_version"] = SCHEMA_VERSION
    payload["producer_version"] = producer or (
        document.get("producer_version") if isinstance(document, dict) else None
    ) or PRODUCER_VERSION
    payload["wire_phase"] = phase_owner
    if guidance or transport_notes:
        # Persist review breadcrumbs without mutating creative fields.
        meta = list(payload.get("_wire_review") or [])
        for f in transport_notes + guidance:
            meta.append(f.to_dict())
        payload["_wire_review"] = meta
    return payload


def model_wire(phase: str, payload: dict[str, Any], *, producer_version: str = PRODUCER_VERSION) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "producer_version": producer_version,
        "phase": phase,
        "payload": payload,
    }
