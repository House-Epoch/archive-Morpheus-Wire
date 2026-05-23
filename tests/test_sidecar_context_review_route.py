from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.context_review import (
    ContextReviewRouteDependencies,
    create_context_review_router,
)


def test_context_review_idea_updates_source_files_and_returns_workspace(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    onboarding_path = project_dir / "source_files" / "onboarding_config.json"
    onboarding_path.parent.mkdir(parents=True)
    onboarding_path.write_text(
        json.dumps({"extraDetails": "old", "kept": True}),
        encoding="utf-8",
    )
    changed_calls: list[tuple[Path, str | Path, str]] = []
    sync_calls: list[tuple[Path, str | Path]] = []
    side_effects: list[tuple[str, str | None]] = []

    async def sync_asset(path: Path, rel_path: str | Path) -> None:
        sync_calls.append((path, rel_path))

    async def sync_context_review() -> None:
        side_effects.append(("sync_context", None))

    async def ensure_catchup(project_id: str) -> None:
        side_effects.append(("catchup", project_id))

    async def workspace_snapshot(project_id: str) -> dict[str, Any]:
        side_effects.append(("workspace", project_id))
        return {"projectId": project_id, "workspace": True}

    app = FastAPI()
    app.include_router(
        create_context_review_router(
            ContextReviewRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                load_json=lambda path, default: json.loads(path.read_text(encoding="utf-8"))
                if path.exists()
                else default,
                mark_project_file_change=lambda path, rel_path, *, source: changed_calls.append(
                    (path, rel_path, source)
                ),
                sync_project_asset_if_needed=sync_asset,
                sync_context_review_if_needed=sync_context_review,
                ensure_pipeline_catchup=ensure_catchup,
                workspace_snapshot=workspace_snapshot,
            )
        )
    )

    response = TestClient(app).put(
        "/api/projects/project-a/context-review/idea",
        json={"sourceText": "  A new signal appears.  "},
    )

    assert response.status_code == 200
    assert response.json() == {"projectId": "project-a", "workspace": True}
    assert json.loads(onboarding_path.read_text(encoding="utf-8")) == {
        "extraDetails": "A new signal appears.",
        "kept": True,
    }
    assert (project_dir / "source_files" / "pitch.md").read_text(encoding="utf-8") == (
        "A new signal appears.\n"
    )
    assert changed_calls == [
        (project_dir, Path("source_files/onboarding_config.json"), "ui_context_review"),
        (project_dir, Path("source_files/pitch.md"), "ui_context_review"),
    ]
    assert sync_calls == [
        (project_dir, Path("source_files/onboarding_config.json")),
        (project_dir, Path("source_files/pitch.md")),
    ]
    assert side_effects == [
        ("sync_context", None),
        ("catchup", "project-a"),
        ("workspace", "project-a"),
    ]


def test_context_review_idea_updates_visual_references(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    source_dir = project_dir / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "nova.png").write_bytes(b"image")
    onboarding_path = source_dir / "onboarding_config.json"
    onboarding_path.write_text(json.dumps({"extraDetails": "old"}), encoding="utf-8")
    changed_calls: list[tuple[Path, str | Path, str]] = []
    sync_calls: list[tuple[Path, str | Path]] = []

    async def sync_asset(path: Path, rel_path: str | Path) -> None:
        sync_calls.append((path, rel_path))

    async def noop_sync_context() -> None:
        return None

    async def noop_catchup(_project_id: str) -> None:
        return None

    async def workspace_snapshot(project_id: str) -> dict[str, Any]:
        return {"projectId": project_id}

    app = FastAPI()
    app.include_router(
        create_context_review_router(
            ContextReviewRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                load_json=lambda path, default: json.loads(path.read_text(encoding="utf-8"))
                if path.exists()
                else default,
                mark_project_file_change=lambda path, rel_path, *, source: changed_calls.append(
                    (path, rel_path, source)
                ),
                sync_project_asset_if_needed=sync_asset,
                sync_context_review_if_needed=noop_sync_context,
                ensure_pipeline_catchup=noop_catchup,
                workspace_snapshot=workspace_snapshot,
            )
        )
    )

    response = TestClient(app).put(
        "/api/projects/project-a/context-review/idea",
        json={
            "sourceText": "A new signal appears.",
            "visualReferences": [
                {"path": "source_files/nova.png", "label": "Nova pose", "type": "cast"}
            ],
        },
    )

    assert response.status_code == 200
    onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
    assert onboarding["visualReferences"][0]["label"] == "Nova pose"
    assert onboarding["visualReferences"][0]["type"] == "cast"
    assert "source_files/visual_references.md" in onboarding["sourceFiles"]
    assert "namebox: Nova pose" in (source_dir / "visual_references.md").read_text(encoding="utf-8")
    assert (project_dir, Path("source_files/visual_references.md"), "ui_context_review") in changed_calls
    assert (project_dir, Path("source_files/visual_references.md")) in sync_calls
