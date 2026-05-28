"""read_timeline_state — frame ordering + per-slot media refs.

Wraps the studio's canonical snapshot builder so context readers and the
studio UI see the same timeline. No private API access; uses the public
`build_workspace_snapshot` entry point.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pipeline.agent.context._envelope import ContextSnapshot
from web.workspace_snapshot import build_workspace_snapshot


def read_timeline_state(project_id: str, project_dir: Path) -> ContextSnapshot:
    snapshot = build_workspace_snapshot(project_id, project_dir)
    frames: list[dict[str, Any]] = list(snapshot.get("timelineFrames") or [])
    body = {
        "frame_count": len(frames),
        "frames": frames,
    }
    return ContextSnapshot(
        kind="timeline_state",
        project_id=project_id,
        body=body,
    )
