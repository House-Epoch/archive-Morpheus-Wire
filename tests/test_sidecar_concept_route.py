from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.concept import ConceptRouteDependencies, create_concept_router


class _FakeProjectsPersistence:
    def __init__(self) -> None:
        self.ensure_calls: list[tuple[Path, bool]] = []

    async def ensure_project(self, project_dir: Path, *, include_graph_snapshot: bool) -> None:
        self.ensure_calls.append((project_dir, include_graph_snapshot))


def _deps(
    project_dir: Path,
    *,
    payload_seen: list[str] | None = None,
    sync_calls: list[tuple[Path, str | Path]] | None = None,
    changed_calls: list[tuple[Path, str | Path, str]] | None = None,
    catchup_calls: list[str] | None = None,
    persistence: _FakeProjectsPersistence | None = None,
    read_source_document_text=lambda path: path.read_text(encoding="utf-8"),
) -> ConceptRouteDependencies:
    def creative_payload(project_id: str) -> dict[str, Any]:
        if payload_seen is not None:
            payload_seen.append(project_id)
        return {"projectId": project_id, "sourceText": "Idea"}

    async def sync_asset(path: Path, rel_path: str | Path) -> None:
        if sync_calls is not None:
            sync_calls.append((path, rel_path))

    async def ensure_catchup(project_id: str) -> None:
        if catchup_calls is not None:
            catchup_calls.append(project_id)

    def mark_change(path: Path, rel_path: str | Path, *, source: str) -> None:
        if changed_calls is not None:
            changed_calls.append((path, rel_path, source))

    return ConceptRouteDependencies(
        assert_project=lambda _project_id: project_dir,
        creative_concept_payload=creative_payload,
        load_json=lambda path, default: json.loads(path.read_text(encoding="utf-8"))
        if path.exists()
        else default,
        mark_project_file_change=mark_change,
        sync_project_asset_if_needed=sync_asset,
        get_projects_persistence=lambda _client: persistence,
        get_http_client=lambda: object(),
        ensure_pipeline_catchup=ensure_catchup,
        log_exception=lambda *_args, **_kwargs: None,
        read_source_document_text=read_source_document_text,
        project_file_url=lambda rel_path: f"/api/projects/project-a/file/{rel_path}",
    )


def _client_for(deps: ConceptRouteDependencies) -> TestClient:
    app = FastAPI()
    app.include_router(create_concept_router(deps))
    return TestClient(app)


def test_concept_route_returns_creative_concept_payload() -> None:
    seen: list[str] = []
    client = _client_for(_deps(Path("/tmp/project-a"), payload_seen=seen))

    response = client.get("/api/projects/demo/concept")

    assert response.status_code == 200
    assert response.json() == {"projectId": "demo", "sourceText": "Idea"}
    assert seen == ["demo"]


def test_concept_update_writes_onboarding_pitch_and_runs_followups(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    onboarding_path = project_dir / "source_files" / "onboarding_config.json"
    onboarding_path.parent.mkdir(parents=True)
    onboarding_path.write_text(
        json.dumps({"initialDescription": "old", "extraDetails": "old"}),
        encoding="utf-8",
    )
    sync_calls: list[tuple[Path, str | Path]] = []
    changed_calls: list[tuple[Path, str | Path, str]] = []
    catchup_calls: list[str] = []
    payload_seen: list[str] = []
    persistence = _FakeProjectsPersistence()
    client = _client_for(
        _deps(
            project_dir,
            payload_seen=payload_seen,
            sync_calls=sync_calls,
            changed_calls=changed_calls,
            catchup_calls=catchup_calls,
            persistence=persistence,
        )
    )

    response = client.post(
        "/api/projects/project-a/concept",
        json={
            "sourceText": "A subway signal wakes up.",
            "genre": "sci-fi, thriller",
            "tone": "tense, luminous",
            "frameCount": 12,
        },
    )

    assert response.status_code == 200
    assert response.json() == {"projectId": "project-a", "sourceText": "Idea"}
    onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
    assert onboarding["extraDetails"] == "A subway signal wakes up."
    assert onboarding["genre"] == ["sci-fi", "thriller"]
    assert onboarding["mood"] == ["tense", "luminous"]
    assert onboarding["frameBudget"] == 12
    assert onboarding["mediaStyle"] == "live_clear"
    assert onboarding["mediaStylePrefix"]
    assert "conceptSubmittedAt" in onboarding
    assert "initialDescription" not in onboarding
    assert (project_dir / "source_files" / "pitch.md").read_text(encoding="utf-8") == (
        "A subway signal wakes up.\n"
    )
    assert changed_calls == [
        (project_dir, Path("source_files/onboarding_config.json"), "ui_concept_update"),
        (project_dir, Path("source_files/pitch.md"), "ui_concept_update"),
    ]
    assert sync_calls == [
        (project_dir, Path("source_files/onboarding_config.json")),
        (project_dir, Path("source_files/pitch.md")),
    ]
    assert persistence.ensure_calls == [(project_dir, True)]
    assert catchup_calls == ["project-a"]
    assert payload_seen == ["project-a"]


def test_concept_upload_writes_source_file_and_updates_onboarding(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    onboarding_path = project_dir / "source_files" / "onboarding_config.json"
    onboarding_path.parent.mkdir(parents=True)
    onboarding_path.write_text(
        json.dumps({"sourceFiles": ["source_files/existing.txt"]}),
        encoding="utf-8",
    )
    sync_calls: list[tuple[Path, str | Path]] = []
    changed_calls: list[tuple[Path, str | Path, str]] = []
    client = _client_for(
        _deps(
            project_dir,
            sync_calls=sync_calls,
            changed_calls=changed_calls,
            read_source_document_text=lambda path: f"extracted:{path.name}",
        )
    )

    response = client.post(
        "/api/projects/project-a/concept/upload",
        files={"file": ("pitch.txt", b"uploaded text", "text/plain")},
    )

    assert response.status_code == 200
    assert response.json() == {
        "text": "extracted:pitch.txt",
        "path": "source_files/pitch.txt",
        "isImage": False,
        "imageUrl": None,
    }
    assert (project_dir / "source_files" / "pitch.txt").read_bytes() == b"uploaded text"
    onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
    assert onboarding["sourceFiles"] == [
        "source_files/existing.txt",
        "source_files/pitch.txt",
    ]
    assert changed_calls == [
        (project_dir, Path("source_files/pitch.txt"), "ui_concept_upload"),
        (project_dir, Path("source_files/onboarding_config.json"), "ui_concept_upload"),
    ]
    assert sync_calls == [
        (project_dir, Path("source_files/pitch.txt")),
        (project_dir, Path("source_files/onboarding_config.json")),
    ]


def test_concept_update_stores_project_type_and_defaults_frame_budget(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    onboarding_path = project_dir / "source_files" / "onboarding_config.json"
    onboarding_path.parent.mkdir(parents=True)
    onboarding_path.write_text(json.dumps({}), encoding="utf-8")
    client = _client_for(_deps(project_dir))

    response = client.post(
        "/api/projects/project-a/concept",
        json={
            "sourceText": "A film about light.",
            "projectType": "film",
            "mediaStyle": "live_clear",
            "creativityLevel": "balanced",
        },
    )
    assert response.status_code == 200
    onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
    assert onboarding["projectType"] == "film"
    assert onboarding["pipeline"] == "story_upload"
    assert onboarding["frameBudget"] == "auto"

    # Disabled types are coerced to film until those features ship.
    response2 = client.post(
        "/api/projects/project-a/concept",
        json={
            "sourceText": "Would be a music video.",
            "projectType": "music_video",
        },
    )
    assert response2.status_code == 200
    onboarding2 = json.loads(onboarding_path.read_text(encoding="utf-8"))
    assert onboarding2["projectType"] == "film"
    assert onboarding2["pipeline"] == "story_upload"


def test_concept_update_persists_visual_references_manifest(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    source_dir = project_dir / "source_files"
    source_dir.mkdir(parents=True)
    (source_dir / "street.webp").write_bytes(b"image")
    onboarding_path = source_dir / "onboarding_config.json"
    onboarding_path.write_text(json.dumps({"sourceFiles": []}), encoding="utf-8")
    sync_calls: list[tuple[Path, str | Path]] = []
    changed_calls: list[tuple[Path, str | Path, str]] = []
    client = _client_for(
        _deps(
            project_dir,
            sync_calls=sync_calls,
            changed_calls=changed_calls,
        )
    )

    response = client.post(
        "/api/projects/project-a/concept",
        json={
            "sourceText": "",
            "frameCount": "auto",
            "visualReferences": [
                {
                    "path": "source_files/street.webp",
                    "label": "rain street",
                    "type": "aethetic",
                }
            ],
        },
    )

    assert response.status_code == 200
    onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
    assert onboarding["visualReferences"] == [
        {
            "id": "visual_ref_001",
            "path": "source_files/street.webp",
            "filename": "street.webp",
            "label": "rain street",
            "name": "rain street",
            "type": "aesthetic",
            "source": "onboarding",
        }
    ]
    assert "source_files/visual_references.md" in onboarding["sourceFiles"]
    manifest_text = (source_dir / "visual_references.md").read_text(encoding="utf-8")
    assert "namebox: rain street" in manifest_text
    assert "type_hint: aesthetic" in manifest_text
    assert (project_dir, Path("source_files/visual_references.md"), "ui_concept_update") in changed_calls
    assert (project_dir, Path("source_files/visual_references.md")) in sync_calls
