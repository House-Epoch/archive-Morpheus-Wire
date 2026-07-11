"""Compiler interface: plan/execute over work items (thin orchestrator edge)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Optional, Protocol


CompilerStatus = Literal["ok", "degraded", "failed", "cancelled"]


@dataclass
class WorkItemSpec:
    entity_key: str
    input_hash: str
    payload_ref: str = ""
    timeout_s: float = 0.0
    budget_usd: float = 0.0
    dependencies: list[str] = field(default_factory=list)
    stage_key: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class CompilerResult:
    status: CompilerStatus
    entity_key: str = ""
    input_hash: str = ""
    artifact_ids: list[str] = field(default_factory=list)
    error_code: str = ""
    error_message: str = ""
    degraded_mode: str = ""
    diagnostics: dict[str, Any] = field(default_factory=dict)


@dataclass
class CompilerContext:
    project_id: str
    run_id: str
    stage_key: str
    graph_revision: str
    graph_content_hash: str = ""
    heartbeat: Optional[Callable[[], None]] = None
    meta: dict[str, Any] = field(default_factory=dict)

    def pulse(self) -> None:
        if self.heartbeat is not None:
            self.heartbeat()


def compute_input_hash(parts: dict[str, Any]) -> str:
    """Canonical input_hash = sha256 of sorted JSON of declared input versions."""
    blob = json.dumps(parts, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class Compiler(Protocol):
    stage_key: str

    def plan(self, ctx: CompilerContext, graph: Any) -> list[WorkItemSpec]:
        ...

    def execute(self, ctx: CompilerContext, item: WorkItemSpec) -> CompilerResult:
        ...


__all__ = [
    "Compiler",
    "CompilerContext",
    "CompilerResult",
    "CompilerStatus",
    "WorkItemSpec",
    "compute_input_hash",
]
