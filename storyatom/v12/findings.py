"""Stable, serializable findings with technical-vs-semantic authority split.

Only *blocking technical* findings fail the pipeline or reject publication.
Semantic findings are AI-review metadata and never fail-close by themselves.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable

SEVERITIES = ("info", "warning", "error")
DOMAINS = ("technical", "semantic")

# Codes that are always technical (graph transport / integrity).
TECHNICAL_CODES = frozenset(
    {
        "PARSE_INVALID_JSON",
        "WIRE_NON_OBJECT",
        "WIRE_PHASE_MISMATCH",
        "WIRE_UNUSABLE_PAYLOAD",
        "ARTIFACT_TOP_LEVEL_TYPE",
        "ARTIFACT_PHASE_MISMATCH",
        "ARTIFACT_AGGREGATE_SHAPE",
        "PACKAGE_REQUIRED_ARTIFACT_MISSING",
        "GRAPH_DUPLICATE_ID",
        "GRAPH_DANGLING_REFERENCE",
        "GRAPH_WRONG_REFERENCE_OWNER",
        "GRAPH_UNCLASSIFIED_REFERENCE",
        "ORPHAN_FRAME",
        "STALE_CANON_DESCENDANT",
        "STALE_ARTIFACT_HASH",
        "V12_CINEMATIC_ARTIFACT_MISSING",
        "COVERAGE_SLOT_FRAME_COUNT",
        "FRAME_COVERAGE_DANGLING",
        "MISSING_SCHEDULED_FRAME_OUTPUT",
        "PROVIDER_FAILURE",
        "PERSISTENCE_FAILURE",
        "REVIEW_LOOP_EXCEEDED",
        "BROKEN_ANCESTRY",
        "PROMPT_FRAME_HASH_MISMATCH",
        "PROMPT_PROJECTION_MISSING",
        "PROMPT_PROJECTION_COUNT",
        "PROMPT_LINEAGE_INCOMPLETE",
        "REP_STATE_MISSING",
        "REP_EXIT_INVALID",
        "COVERAGE_CHECKPOINT_DANGLING",
        "COVERAGE_CHECKPOINT_BINDING_INVALID",
        "MIGRATION_AMBIGUOUS_LEGACY_FIELD",
    }
)

# Codes that are always semantic (AI review; never block package alone).
SEMANTIC_CODES = frozenset(
    {
        "EVENT_COVERAGE_MISSING",
        "COVERAGE_OBLIGATION_UNRESOLVED",
        "EVENT_CHECKPOINTS_INCOMPLETE",
        "STATE_REPLAY_ILLEGAL",
        "STATE_REPLAY_MISMATCH",
        "FRAME_DIALOGUE_SLOT_DRIFT",
        "FRAME_DIALOGUE_PARTICIPANT_DRIFT",
        "FRAME_DIALOGUE_PARTICIPANT_WITHOUT_TURN",
        "FRAME_CAST_CHECKPOINT_DRIFT",
        "FRAME_PROP_CHECKPOINT_DRIFT",
        "FRAME_CAST_STATE_UNRESOLVED",
        "FRAME_PROP_STATE_UNRESOLVED",
        "FRAME_CAMERA_SECTOR_UNRESOLVED",
        "DIALOGUE_CANON_INVALID",
        "DIALOGUE_SEMANTIC_INVALID",
        "DIALOGUE_SOURCE_EXACTNESS",
        "SCOPE_UNDER_MINIMUM",
        "SCOPE_OVER_MAXIMUM",
        "SCOPE_DEVIATION",
        "SHOT_REPETITION",
        "LENS_DISCONTINUITY",
        "CINEMATIC_DISAGREEMENT",
        "CREATIVE_FIELD_EXTRA",
        "SEMANTIC_SCHEMA_GUIDANCE",
        "AI_REVIEW_WARNING",
        "COVERAGE_TRANSITION_CHECKPOINT_MISMATCH",
        "SCHEMA_VALIDATION_FAILED",
        "SEMANTIC_SCHEMA_GUIDANCE",
    }
)


# Transport codes that always block when severity=error.
BLOCKING_TECHNICAL_CODES = frozenset(
    {
        "PARSE_INVALID_JSON",
        "WIRE_NON_OBJECT",
        "WIRE_UNUSABLE_PAYLOAD",
        "ARTIFACT_TOP_LEVEL_TYPE",
        "ARTIFACT_PHASE_MISMATCH",
        "ARTIFACT_AGGREGATE_SHAPE",
        "PACKAGE_REQUIRED_ARTIFACT_MISSING",
        "GRAPH_DUPLICATE_ID",
        "GRAPH_DANGLING_REFERENCE",
        "GRAPH_WRONG_REFERENCE_OWNER",
        "ORPHAN_FRAME",
        "STALE_CANON_DESCENDANT",
        "STALE_ARTIFACT_HASH",
        "V12_CINEMATIC_ARTIFACT_MISSING",
        "COVERAGE_SLOT_FRAME_COUNT",
        "FRAME_COVERAGE_DANGLING",
        "MISSING_SCHEDULED_FRAME_OUTPUT",
        "PROVIDER_FAILURE",
        "PERSISTENCE_FAILURE",
        "REVIEW_LOOP_EXCEEDED",
        "BROKEN_ANCESTRY",
        "PROMPT_FRAME_HASH_MISMATCH",
        "PROMPT_PROJECTION_MISSING",
        "PROMPT_PROJECTION_COUNT",
        "PROMPT_LINEAGE_INCOMPLETE",
        "REP_STATE_MISSING",
        "REP_EXIT_INVALID",
        "COVERAGE_CHECKPOINT_DANGLING",
        "COVERAGE_CHECKPOINT_BINDING_INVALID",
        "MIGRATION_AMBIGUOUS_LEGACY_FIELD",
    }
)


def classify_code(code: str, *, default_domain: str = "semantic") -> tuple[str, bool]:
    """Return (domain, blocking) for a finding code."""
    if code in SEMANTIC_CODES:
        return "semantic", False
    if code in BLOCKING_TECHNICAL_CODES:
        return "technical", True
    if code in TECHNICAL_CODES:
        return "technical", False
    return default_domain, False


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
    domain: str = "semantic"
    blocking: bool = False

    def __post_init__(self) -> None:
        if self.severity not in SEVERITIES:
            raise ValueError(f"Invalid finding severity: {self.severity}")
        if self.domain not in DOMAINS:
            raise ValueError(f"Invalid finding domain: {self.domain}")
        if not self.code or not self.phase_owner or not self.path or not self.repair_route:
            raise ValueError("Finding code, phase_owner, path, and repair_route are required")
        # Semantic codes never block publication/pipeline by themselves.
        if self.code in SEMANTIC_CODES:
            object.__setattr__(self, "domain", "semantic")
            object.__setattr__(self, "blocking", False)
        elif self.code in TECHNICAL_CODES and self.domain == "semantic" and not self.blocking:
            # Technical codes default to technical domain; blocking is caller-controlled
            # except well-known hard transport codes force blocking when severity=error.
            object.__setattr__(self, "domain", "technical")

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
                "domain": self.domain,
                "blocking": self.blocking,
            },
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )
        return "finding_" + hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]

    @property
    def is_hard(self) -> bool:
        """Hard == blocking technical error that may fail pipeline/publication.

        Semantic codes never hard-fail. Known technical integrity codes hard-fail
        on severity=error even if the caller omitted ``blocking=True``.
        """
        if self.code in SEMANTIC_CODES or self.domain == "semantic":
            return False
        if self.severity != "error":
            return False
        if self.code in BLOCKING_TECHNICAL_CODES:
            return True
        return bool(self.blocking and self.domain == "technical")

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
            "domain": self.domain,
            "blocking": self.blocking,
        }


def make_finding(
    *,
    code: str,
    phase_owner: str,
    path: str,
    message: str = "",
    evidence: Any = None,
    severity: str | None = None,
    domain: str | None = None,
    blocking: bool | None = None,
    repair_route: str | None = None,
    affected_ids: tuple[str, ...] | Iterable[str] = (),
    allowed_patch_fields: tuple[str, ...] | Iterable[str] = (),
) -> Finding:
    d, b = classify_code(code, default_domain=domain or "semantic")
    if domain is not None:
        d = domain
    if blocking is not None:
        b = blocking
    if d == "semantic":
        b = False
    sev = severity or ("error" if b else "warning")
    return Finding(
        severity=sev,
        code=code,
        phase_owner=phase_owner,
        path=path,
        evidence=evidence if evidence is not None else {},
        repair_route=repair_route or phase_owner,
        affected_ids=tuple(affected_ids),
        allowed_patch_fields=tuple(allowed_patch_fields),
        message=message,
        domain=d,
        blocking=b,
    )


def hard_findings(findings: Iterable[Finding]) -> list[Finding]:
    """Only blocking technical findings may fail the pipeline or publication."""
    return [f for f in findings if f.is_hard]


def semantic_findings(findings: Iterable[Finding]) -> list[Finding]:
    return [f for f in findings if f.domain == "semantic"]


def technical_findings(findings: Iterable[Finding]) -> list[Finding]:
    return [f for f in findings if f.domain == "technical"]


class ContractError(RuntimeError):
    """A typed parse/schema/reference/technical contract failure."""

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
