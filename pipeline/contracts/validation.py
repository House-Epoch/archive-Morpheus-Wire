"""Filesystem fulfillment checks for executable stage contracts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal

from pipeline.contracts.models import (
    ArtifactContract,
    ArtifactEvidence,
    ContractIssue,
    StageContractReport,
    StageDefinition,
)


def _matches(project_dir: Path, contract: ArtifactContract) -> list[Path]:
    found: dict[str, Path] = {}
    root = project_dir.resolve()
    for pattern in contract.patterns:
        for path in root.glob(pattern):
            if not path.is_file():
                continue
            try:
                relative = path.resolve().relative_to(root).as_posix()
            except ValueError:
                continue
            found[relative] = path
    return [found[key] for key in sorted(found)]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_stage_io(
    project_dir: str | Path,
    stage: StageDefinition,
    *,
    role: Literal["inputs", "outputs"],
) -> StageContractReport:
    root = Path(project_dir).resolve()
    contracts = stage.inputs if role == "inputs" else stage.outputs
    evidence: list[ArtifactEvidence] = []
    issues: list[ContractIssue] = []
    for contract in contracts:
        paths = _matches(root, contract)
        if contract.required and len(paths) < contract.min_count:
            issues.append(
                ContractIssue(
                    code="artifact_count_below_contract",
                    contract_name=contract.name,
                    message=f"expected at least {contract.min_count}, found {len(paths)}",
                )
            )
        for path in paths:
            relative = path.relative_to(root).as_posix()
            if contract.content_type == "application/json":
                try:
                    json.loads(path.read_text(encoding="utf-8"))
                except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                    issues.append(
                        ContractIssue(
                            code="invalid_json_artifact",
                            contract_name=contract.name,
                            logical_path=relative,
                            message=f"invalid JSON: {type(exc).__name__}",
                        )
                    )
                    continue
            try:
                size = path.stat().st_size
                digest = _sha256(path)
            except OSError as exc:
                issues.append(
                    ContractIssue(
                        code="artifact_unreadable",
                        contract_name=contract.name,
                        logical_path=relative,
                        message=type(exc).__name__,
                    )
                )
                continue
            evidence.append(
                ArtifactEvidence(
                    contract_name=contract.name,
                    logical_path=relative,
                    kind=contract.kind,
                    size_bytes=size,
                    sha256=digest,
                )
            )
    return StageContractReport(
        stage_key=stage.key,
        contract_hash=stage.contract_hash,
        role=role,
        satisfied=not issues,
        artifacts=tuple(evidence),
        issues=tuple(issues),
    )


__all__ = ["validate_stage_io"]
