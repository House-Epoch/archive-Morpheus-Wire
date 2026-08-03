"""Draft 2020-12 schema registry and raw model-wire validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError

from storyatom.v12 import PRODUCER_VERSION, SCHEMA_VERSION
from storyatom.v12.findings import ContractError, Finding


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
                    self.schemas_root / "v2.1" / candidate,  # interim alias directory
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
    ) -> list[Finding]:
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
                    exact.append((f"{base_path}.{unknown}", f"Property {unknown!r} is not allowed"))
            if not exact:
                exact.append((base_path, error.message))
            for path, message in exact:
                findings.append(
                    Finding(
                        severity="error",
                        code="SCHEMA_VALIDATION_FAILED",
                        phase_owner=phase_owner,
                        path=path,
                        evidence={
                            "validator": error.validator,
                            "validator_value": error.validator_value,
                            "instance": error.instance,
                            "schema": schema_name,
                        },
                        repair_route=phase_owner,
                        message=message,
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
        finding = Finding(
            severity="error",
            code="PARSE_INVALID_JSON",
            phase_owner=phase_owner,
            path=f"$@line:{error.lineno}:column:{error.colno}",
            evidence={"line": error.lineno, "column": error.colno, "position": error.pos},
            repair_route=phase_owner,
            message=error.msg,
        )
        raise ContractError("parse", [finding]) from error


def parse_and_validate_model_wire(
    raw: str,
    *,
    payload_schema: str,
    phase_owner: str,
    registry: SchemaRegistry,
) -> dict[str, Any]:
    """Validate the untouched model response before returning its payload."""
    document = parse_json_strict(raw, phase_owner=phase_owner)
    envelope_findings = registry.validate(
        document,
        "model-wire.schema.json",
        phase_owner=phase_owner,
    )
    if envelope_findings:
        raise ContractError("schema", envelope_findings)
    if document["phase"] != phase_owner:
        finding = Finding(
            severity="error",
            code="WIRE_PHASE_MISMATCH",
            phase_owner=phase_owner,
            path="$.phase",
            evidence={"expected": phase_owner, "actual": document["phase"]},
            repair_route=phase_owner,
            message="Model wire phase does not match the invoking phase",
        )
        raise ContractError("schema", [finding])
    # Map mmap/agent field names → canonical schema keys before validate.
    # Does not invent narrative content; renames and light extraction only.
    from storyatom.v12.wire_coerce import coerce_payload

    payload_body = coerce_payload(payload_schema, document["payload"])
    # No silent nested defaults: if the model omits required turn fields
    # (e.g. dialogue_turns[].schema_version), validation fails so prompts/examples
    # can be fixed rather than inventing legal-looking content.
    payload_findings = registry.validate(
        payload_body,
        payload_schema,
        phase_owner=phase_owner,
        path_prefix="$.payload",
    )
    if payload_findings:
        raise ContractError("schema", payload_findings)
    from storyatom.v12.integrity import validate_raw_owned_ids

    validate_raw_owned_ids(payload_body, phase_owner=phase_owner)
    payload = dict(payload_body)
    payload["schema_version"] = SCHEMA_VERSION
    payload["producer_version"] = document["producer_version"]
    payload["wire_phase"] = phase_owner
    return payload


def model_wire(phase: str, payload: dict[str, Any], *, producer_version: str = PRODUCER_VERSION) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "producer_version": producer_version,
        "phase": phase,
        "payload": payload,
    }
