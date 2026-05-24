"""ContextSnapshot envelope — typed immutable container for a single read.

Snapshots are by-value copies of project state at a moment in time. They
are passed into operations and evaluators; they never hold live references
back to mutable persistence state.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SnapshotKind = Literal[
    "manifest",
    "timeline_state",
    "creative_brief",
    "media_metadata",
    "edit_history",
]


class ContextSnapshot(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: SnapshotKind
    project_id: str
    scope: str = Field(default="", description="Sub-scope key (e.g. frame_id, brief_id); empty for whole-project snapshots")
    body: dict[str, Any]
    snapshot_ts: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
