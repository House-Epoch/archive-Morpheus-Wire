"""
Graph-level exceptions
======================

Centralized, dependency-light exception types raised from the graph layer.
Intentionally pure-stdlib: do not import pydantic, persistence.runtime, or
core.logging here — this module is imported by ``graph.store`` and
``graph.api`` at module load time, so any upstream dependency introduces a
circular-import hazard on a cold boot.

@AI_STATUS:COMPLETE
@AI_REASONING: Graph schema drift is handled at the graph-v5 persistence
boundary (see docs/Architecture/GRAPH_V5_ENSEMBLE_PIPELINE.md). A dedicated
exception type lets calling code match on
``GraphSchemaDriftError`` instead of bare ``pydantic.ValidationError``, which
is the correct pivot point for structured event emission.
"""

from __future__ import annotations


class GraphSchemaDriftError(Exception):
    """Raised when a graph model fails pydantic validation on load/save.

    Carries structured diagnostics so callers (and the worker classifier)
    can route the failure into ``morpheuswire_pipeline_events.details``
    without re-parsing a raw stack trace.
    """

    def __init__(
        self,
        message: str,
        *,
        schema_class: str | None = None,
        field_path: str | None = None,
        error_msg: str | None = None,
    ) -> None:
        super().__init__(message)
        self.schema_class = schema_class
        self.field_path = field_path
        self.error_msg = error_msg

    def to_dict(self) -> dict[str, str | None]:
        """Return the structured payload used in pipeline_events details."""
        return {
            "schema_class": self.schema_class,
            "field_path": self.field_path,
            "error_msg": self.error_msg,
        }


class GraphValidationError(Exception):
    """Raised when narrative-graph continuity checks fail in strict mode.

    Carries the raw issue list so callers (pipeline workers, CLI)
    can route the failure into ``morpheuswire_pipeline_events.details``
    without re-parsing stderr.
    """

    def __init__(self, message: str, *, issues: list[dict] | None = None) -> None:
        super().__init__(message)
        self.issues = issues or []

    def to_dict(self) -> dict[str, object]:
        return {
            "message": str(self),
            "issue_count": len(self.issues),
            "issues": self.issues,
        }


__all__ = ["GraphSchemaDriftError", "GraphValidationError"]
