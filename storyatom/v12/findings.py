"""Stable, serializable validation findings and fail-closed errors."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable


SEVERITIES = ("info", "warning", "error")


@dataclass(frozen=True)
class Finding:
    severity: str
    code: str
    phase_owner: str
    path: str
    evidence: Any
    repair_route: str
    affected_ids: tuple[str, ...] = field(default_factory=tuple)
    allowed_patch_fields: tuple[str, ...] = field(default_factory=tuple)
    message: str = ""

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError(f"Invalid finding severity: {self.severity}")
        if not self.code or not self.phase_owner or not self.path or not self.repair_route:
            raise ValueError("Finding code, phase_owner, path, and repair_route are required")

    @property
    def id(self) -> str:
        body = json.dumps(
            {
                "severity": self.severity,
                "code": self.code,
                "phase_owner": self.phase_owner,
                "path": self.path,
                "affected_ids": self.affected_ids,
                "evidence": self.evidence,
            },
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )
        return "finding_" + hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]

    @property
    def is_hard(self) -> bool:
        return self.severity == "error"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "severity": self.severity,
            "code": self.code,
            "phase_owner": self.phase_owner,
            "path": self.path,
            "affected_ids": list(self.affected_ids),
            "evidence": self.evidence,
            "repair_route": self.repair_route,
            "allowed_patch_fields": list(self.allowed_patch_fields),
            "message": self.message,
        }


def hard_findings(findings: Iterable[Finding]) -> list[Finding]:
    return [finding for finding in findings if finding.is_hard]


class ContractError(RuntimeError):
    """A typed parse/schema/reference/semantic contract failure."""

    def __init__(self, category: str, findings: Iterable[Finding]):
        self.category = category
        self.findings = tuple(findings)
        summary = "; ".join(
            f"{finding.code} at {finding.path}: {finding.message or finding.evidence}"
            for finding in self.findings[:5]
        )
        super().__init__(f"{category} contract failure: {summary}")


class PackageRejected(ContractError):
    def __init__(self, findings: Iterable[Finding]):
        super().__init__("package", findings)
