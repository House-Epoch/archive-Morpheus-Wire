"""read_creative_brief — project's creative concept snapshot.

Surfaces the studio's `creativeConcept` slice of the workspace snapshot
(title, logline, synopsis, tone, genre, sourceText, sourceDocuments,
visualReferences). Same canonical source the UI reads, so evaluator
reasoning is grounded in the same brief the user sees.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.agent.context._envelope import ContextSnapshot
from web.workspace_snapshot import build_workspace_snapshot


def read_creative_brief(project_id: str, project_dir: Path) -> ContextSnapshot:
    snapshot = build_workspace_snapshot(project_id, project_dir)
    concept: dict[str, Any] = dict(snapshot.get("creativeConcept") or {})
    return ContextSnapshot(
        kind="creative_brief",
        project_id=project_id,
        body=concept,
    )
