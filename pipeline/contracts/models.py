"""Strict, executable contracts shared by every Studio pipeline stage."""

from __future__ import annotations

import hashlib
import json
import re
from enum import Enum
from pathlib import PurePosixPath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CheckpointPolicy(str, Enum):
    NONE = "none"
    PER_ITEM = "per_item"
    PER_BATCH = "per_batch"
    STAGE_COMMIT = "stage_commit"


class ArtifactContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=120)
    patterns: tuple[str, ...] = Field(min_length=1)
    kind: str = Field(min_length=1, max_length=80)
    description: str = ""
    required: bool = True
    min_count: int = Field(default=1, ge=0)
    content_type: str | None = None
    canonical: bool = False

    @field_validator("patterns")
    @classmethod
    def _safe_relative_patterns(cls, patterns: tuple[str, ...]) -> tuple[str, ...]:
        normalized: list[str] = []
        for pattern in patterns:
            value = str(pattern).replace("\\", "/").strip().lstrip("./")
            if not value or PurePosixPath(value).is_absolute() or ".." in PurePosixPath(value).parts:
                raise ValueError(f"artifact pattern must be project-relative: {pattern!r}")
            normalized.append(value)
        return tuple(normalized)

    @model_validator(mode="after")
    def _required_count(self) -> "ArtifactContract":
        if self.required and self.min_count < 1:
            raise ValueError("required artifact contracts need min_count >= 1")
        return self


class RetryPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_attempts: int = Field(default=3, ge=1, le=10)
    initial_backoff_seconds: float = Field(default=1.0, ge=0, le=300)
    max_backoff_seconds: float = Field(default=30.0, ge=0, le=900)
    retryable_codes: tuple[str, ...] = (
        "timeout",
        "rate_limited",
        "upstream_5xx",
        "transport_error",
        "lease_lost",
    )


class ConcurrencyPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    max_parallel_items: int = Field(default=1, ge=1, le=128)
    max_parallel_provider_calls: int = Field(default=1, ge=1, le=64)
    item_timeout_seconds: int = Field(default=900, ge=1, le=21600)


class StageDefinition(BaseModel):
    """One authoritative stage definition used for execution and reporting."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    phase_number: int = Field(ge=0, le=7)
    key: str
    version: str = Field(pattern=r"^v\d+$")
    label: str = Field(min_length=1, max_length=120)
    purpose: str = Field(min_length=1)
    dependencies: tuple[str, ...] = ()
    inputs: tuple[ArtifactContract, ...]
    outputs: tuple[ArtifactContract, ...]
    validators: tuple[str, ...] = ()
    compiler: str
    checkpoint_policy: CheckpointPolicy = CheckpointPolicy.STAGE_COMMIT
    retry: RetryPolicy = RetryPolicy()
    concurrency: ConcurrencyPolicy = ConcurrencyPolicy()
    transactional: bool = True
    requires_native_3d: bool = False
    prior_frame_conditioning: bool = False

    @field_validator("key")
    @classmethod
    def _stage_key(cls, value: str) -> str:
        if not re.fullmatch(r"phase_[0-7]_[a-z0-9_]+", value):
            raise ValueError("stage key must match phase_N_name")
        return value

    @model_validator(mode="after")
    def _coherent(self) -> "StageDefinition":
        if not self.key.startswith(f"phase_{self.phase_number}_"):
            raise ValueError("stage key phase prefix does not match phase_number")
        input_names = [item.name for item in self.inputs]
        output_names = [item.name for item in self.outputs]
        if len(input_names) != len(set(input_names)) or len(output_names) != len(set(output_names)):
            raise ValueError("artifact contract names must be unique within their role")
        if not self.outputs:
            raise ValueError("every stage must declare at least one output")
        return self

    @property
    def input_patterns(self) -> tuple[str, ...]:
        return tuple(pattern for contract in self.inputs for pattern in contract.patterns)

    @property
    def output_patterns(self) -> tuple[str, ...]:
        return tuple(pattern for contract in self.outputs for pattern in contract.patterns)

    @property
    def contract_hash(self) -> str:
        payload = self.model_dump(mode="json")
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


class ArtifactEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    contract_name: str
    logical_path: str
    kind: str
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ContractIssue(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    message: str
    contract_name: str | None = None
    logical_path: str | None = None


class StageContractReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    stage_key: str
    contract_hash: str
    role: Literal["inputs", "outputs"]
    satisfied: bool
    artifacts: tuple[ArtifactEvidence, ...] = ()
    issues: tuple[ContractIssue, ...] = ()


class StageExecutionTemplate(BaseModel):
    """Machine-readable guidance for compiler authors and agent tooling."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    stage_key: str
    contract_hash: str
    required_sequence: tuple[str, ...]
    work_item_fields: tuple[str, ...]
    completion_evidence: tuple[str, ...]
    retry_policy: dict[str, Any]
    concurrency_policy: dict[str, Any]


__all__ = [
    "ArtifactContract",
    "ArtifactEvidence",
    "CheckpointPolicy",
    "ConcurrencyPolicy",
    "ContractIssue",
    "RetryPolicy",
    "StageContractReport",
    "StageDefinition",
    "StageExecutionTemplate",
]
