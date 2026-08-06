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
        self.listing_updates: list[tuple[str, dict[str, Any]]] = []

    async def ensure_project(self, project_dir: Path, *, include_graph_snapshot: bool) -> None:
        self.ensure_calls.append((project_dir, include_graph_snapshot))

    async def update_user_project_listing_fields(
        self, project_id: str, fields: dict[str, Any]
    ) -> None:
        self.listing_updates.append((project_id, fields))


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


def test_concept_update_accepts_comic_scope(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    client = _client_for(_deps(project_dir))

    response = client.post(
        "/api/projects/project-a/concept",
        json={"projectScope": "comic"},
    )

    assert response.status_code == 200
    onboarding = json.loads(
        (project_dir / "source_files" / "onboarding_config.json").read_text(encoding="utf-8")
    )
    assert onboarding["projectScope"] == "comic"
    assert onboarding["projectScopes"] == ["comic"]


def test_concept_update_persists_the_scope_to_the_durable_project_row(tmp_path: Path) -> None:
    """The chosen scope must reach `user_projects.concept`, not just disk.

    That column is the onboarding config every row-served summary reads, and it
    was written once at creation -- where the Studio deliberately sends no
    scope, because this route is the authority. So a comic stayed "film" on the
    row forever: film status copy on the dashboard, the film tab strip and video
    timeline whenever the workspace opened off a row summary, and a wizard
    re-entry that pre-selected Film and wrote it back over the user's choice.
    """
    project_dir = tmp_path / "project-a"
    persistence = _FakeProjectsPersistence()
    client = _client_for(_deps(project_dir, persistence=persistence))

    response = client.post(
        "/api/projects/project-a/concept",
        json={"projectScope": "comic"},
    )

    assert response.status_code == 200
    assert [project_id for project_id, _fields in persistence.listing_updates] == ["project-a"]
    concept = persistence.listing_updates[0][1]["concept"]
    assert concept["projectScope"] == "comic"
    assert concept["projectScopes"] == ["comic"]


def test_concept_update_accepts_short_story_scope(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    client = _client_for(_deps(project_dir))

    response = client.post(
        "/api/projects/project-a/concept",
        json={"projectScope": "short_story"},
    )

    assert response.status_code == 200
    onboarding = json.loads(
        (project_dir / "source_files" / "onboarding_config.json").read_text(encoding="utf-8")
    )
    assert onboarding["projectScope"] == "short_story"
    assert onboarding["projectScopes"] == ["short_story"]


def test_concept_update_writes_multi_scope_list_with_primary_mirror(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    client = _client_for(_deps(project_dir))

    response = client.post(
        "/api/projects/project-a/concept",
        json={"projectScopes": ["comic", "film", "musical"]},
    )

    assert response.status_code == 200
    onboarding = json.loads(
        (project_dir / "source_files" / "onboarding_config.json").read_text(encoding="utf-8")
    )
    # Unknown entries coerce away; the primary scope mirrors the first survivor.
    assert onboarding["projectScopes"] == ["comic", "film"]
    assert onboarding["projectScope"] == "comic"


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
    assert onboarding["pipelineEngine"] == "ensemble_v0_2_1"
    assert onboarding["storyEngine"] == "storyatom"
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
    assert sync_calls[0:2] == [
        (project_dir, Path("source_files/onboarding_config.json")),
        (project_dir, Path("source_files/pitch.md")),
    ]
    assert (project_dir, "source_files/source_index.json") in sync_calls
    assert any(str(rel).startswith("source_files/.normalized/pitch_") for _root, rel in sync_calls)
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
    payload = response.json()
    assert {key: payload[key] for key in ("text", "path", "isImage", "imageUrl")} == {
        "text": "extracted:pitch.txt",
        "path": "source_files/pitch.txt",
        "isImage": False,
        "imageUrl": None,
    }
    assert payload["normalizedSource"]["sourcePath"] == "source_files/pitch.txt"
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
    assert sync_calls[0:2] == [
        (project_dir, Path("source_files/pitch.txt")),
        (project_dir, Path("source_files/onboarding_config.json")),
    ]
    assert (project_dir, "source_files/source_index.json") in sync_calls
    assert any(str(rel).startswith("source_files/.normalized/pitch_") for _root, rel in sync_calls)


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
