from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


FIXTURE_TIMESTAMP = "2026-04-12T20:00:00.000Z"


@dataclass(frozen=True)
class ProjectFixture:
    project_id: str
    project_dir: Path

    @property
    def manifest_path(self) -> Path:
        return self.project_dir / "project_manifest.json"

    @property
    def onboarding_path(self) -> Path:
        return self.project_dir / "source_files" / "onboarding_config.json"

    @property
    def graph_path(self) -> Path:
        return self.project_dir / "graph" / "narrative_graph.json"

    def read_manifest(self) -> dict[str, Any]:
        return json.loads(self.manifest_path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def create_project_fixture(
    root: Path,
    *,
    project_id: str = "fixture_project",
    project_name: str = "Fixture Project",
    status: str = "phase_0_ready",
    phase_statuses: dict[str, str] | None = None,
    onboarding: dict[str, Any] | None = None,
    graph: dict[str, Any] | None = None,
) -> ProjectFixture:
    project_dir = root / project_id
    (project_dir / "source_files").mkdir(parents=True, exist_ok=True)
    (project_dir / "graph").mkdir(parents=True, exist_ok=True)
    (project_dir / "logs" / "pipeline").mkdir(parents=True, exist_ok=True)

    phases = {
        phase: {"status": phase_status}
        for phase, phase_status in (
            phase_statuses
            or {
                "phase_0": "complete",
                "phase_1": "ready",
            }
        ).items()
    }
    write_json(
        project_dir / "project_manifest.json",
        {
            "projectId": project_id,
            "projectName": project_name,
            "status": status,
            "version": 3,
            "createdAt": FIXTURE_TIMESTAMP,
            "updatedAt": FIXTURE_TIMESTAMP,
            "phases": phases,
        },
    )
    write_json(
        project_dir / "source_files" / "onboarding_config.json",
        {
            "projectName": project_name,
            "projectId": project_id,
            "mediaStyle": "live_clear",
            "creativeFreedom": "balanced",
            "aspectRatio": "16:9",
            "frameBudget": 48,
            **(onboarding or {}),
        },
    )
    (project_dir / "source_files" / "pitch.md").write_text(
        "A fixture story used by the Morpheus Wire test harness.\n",
        encoding="utf-8",
    )
    write_json(
        project_dir / "graph" / "narrative_graph.json",
        graph
        or {
            "project": {
                "project_id": project_id,
                "title": project_name,
                "media_style": "live_clear",
                "aspect_ratio": "16:9",
                "source_files": ["source_files/pitch.md"],
            },
            "cast": {},
            "locations": {},
            "props": {},
            "scenes": {},
            "frames": {},
            "dialogue": {},
        },
    )
    return ProjectFixture(project_id=project_id, project_dir=project_dir)
