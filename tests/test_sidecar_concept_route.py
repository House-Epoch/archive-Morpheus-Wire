from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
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


def test_media_style_active_owner_rejects_before_mutation(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    config = project_dir / "source_files/onboarding_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(
        json.dumps({"mediaStyle": "live_clear"}), encoding="utf-8"
    )
    before = config.read_bytes()

    async def active(_project_id: str) -> list[dict[str, Any]]:
        return [{"job_key": "video_generation", "status": "running"}]

    async def unexpected_spawn(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise AssertionError("active ownership must reject before enqueue")

    deps = replace(
        _deps(project_dir),
        active_project_jobs=active,
        spawn_pipeline_job=unexpected_spawn,
    )
    response = _client_for(deps).post(
        "/api/projects/project-a/media-style",
        json={"mediaStyle": "new_digital_anime"},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "project_job_active"
    assert config.read_bytes() == before


def test_media_style_enqueues_durable_target_without_mutating_request_thread(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "project-a"
    config = project_dir / "source_files/onboarding_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(
        json.dumps({"mediaStyle": "live_clear"}), encoding="utf-8"
    )
    still = project_dir / "frames/composed/frame_1.png"
    still.parent.mkdir(parents=True)
    still.write_bytes(b"old-style")
    captured: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    async def active(_project_id: str) -> list[dict[str, Any]]:
        return []

    async def spawn(*args: Any, **kwargs: Any) -> dict[str, Any]:
        captured.append((args, kwargs))
        return {"id": "media_restyle", "status": "queued"}

    deps = replace(
        _deps(project_dir),
        active_project_jobs=active,
        spawn_pipeline_job=spawn,
    )
    response = _client_for(deps).post(
        "/api/projects/project-a/media-style",
        json={"mediaStyle": "new_digital_anime"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["mutationPending"] is True
    assert payload["targetMediaStyle"] == "new_digital_anime"
    assert payload["job"] == {"id": "media_restyle", "status": "queued"}
    assert captured[0][0][0] == "media_restyle"
    assert captured[0][1]["target_media_style"] == "new_digital_anime"
    assert "prelaunch" not in captured[0][1]
    # Only the claimed queue worker may archive/write/stale this project.
    assert json.loads(config.read_text(encoding="utf-8"))["mediaStyle"] == "live_clear"


def test_media_style_conflicting_active_target_is_typed(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    config = project_dir / "source_files/onboarding_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"mediaStyle": "live_clear"}), encoding="utf-8")

    async def active(_project_id: str) -> list[dict[str, Any]]:
        return [
            {
                "job_key": "media_restyle",
                "status": "running",
                "payload": {"target_media_style": "claymation"},
            }
        ]

    async def unexpected_spawn(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise AssertionError("conflicting target must not reach spawn")

    deps = replace(
        _deps(project_dir),
        active_project_jobs=active,
        spawn_pipeline_job=unexpected_spawn,
    )
    response = _client_for(deps).post(
        "/api/projects/project-a/media-style",
        json={"mediaStyle": "new_digital_anime"},
    )

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["error"] == "media_style_target_conflict"
    assert detail["activeTargetMediaStyle"] == "claymation"
    assert detail["requestedTargetMediaStyle"] == "new_digital_anime"


def test_media_style_current_target_returns_without_queue_dependencies(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "project-a"
    config = project_dir / "source_files/onboarding_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"mediaStyle": "live_clear"}), encoding="utf-8")

    response = _client_for(_deps(project_dir)).post(
        "/api/projects/project-a/media-style",
        json={"mediaStyle": "live_clear"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "mediaStyle": "live_clear",
        "mediaStylePrefix": response.json()["mediaStylePrefix"],
        "mode": "noop",
        "imageCount": 0,
        "restyleCredits": 0,
        "clipCount": 0,
        "branchAvailable": False,
        "currentMediaStyle": "live_clear",
        "creditsPerImage": response.json()["creditsPerImage"],
        "totalCredits": 0,
        "clipCredits": 0,
        "jobCeilingUsd": 0.0,
        "requiredHoldCredits": 0,
        "affordabilityKnown": True,
        "needsRestyleJob": False,
        "mutationPending": False,
        "targetMediaStyle": "live_clear",
        "unchanged": True,
    }


def test_media_style_quote_includes_dependent_clip_credits(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from core.economy import (
        job_preflight_cost_for_phases,
        required_hold_credits_for_job,
    )
    from core.financials import job_credits_billed

    project_dir = tmp_path / "project-a"
    config = project_dir / "source_files/onboarding_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({"mediaStyle": "live_clear"}), encoding="utf-8")
    still = project_dir / "frames/composed/frame_1.png"
    clip = project_dir / "video/clips/clip_1.mp4"
    still.parent.mkdir(parents=True)
    clip.parent.mkdir(parents=True)
    still.write_bytes(b"still")
    clip.write_bytes(b"clip")
    monkeypatch.setattr(
        "pipeline.storyatom.adapter.current_authoring_revision",
        lambda _project_dir: "rev-a",
    )
    monkeypatch.setattr(
        "web.sidecar_queue_jobs.build_media_restyle_spend_plans",
        lambda *_args, **_kwargs: (
            SimpleNamespace(stage="restyle", estimated_max_usd=0.2),
            SimpleNamespace(stage="clips", estimated_max_usd=2.5),
        ),
    )

    response = _client_for(_deps(project_dir)).get(
        "/api/projects/project-a/media-style/quote",
        params={"style": "new_digital_anime"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["affordabilityKnown"] is True
    assert payload["clipCredits"] == job_credits_billed(2.5)
    assert payload["totalCredits"] == payload["restyleCredits"] + payload["clipCredits"]
    phase_estimate, min_hold = job_preflight_cost_for_phases("media_restyle", [6])
    expected_ceiling = max(phase_estimate, 2.7)
    assert payload["jobCeilingUsd"] == pytest.approx(expected_ceiling)
    assert payload["requiredHoldCredits"] == required_hold_credits_for_job(
        expected_ceiling,
        min_hold_credits=min_hold,
    )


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
            "expandPrompt": True,
        },
    )

    assert response.status_code == 200
    assert response.json() == {"projectId": "project-a", "sourceText": "Idea"}
    onboarding = json.loads(onboarding_path.read_text(encoding="utf-8"))
    assert onboarding["extraDetails"] == "A subway signal wakes up."
    assert onboarding["genre"] == ["sci-fi", "thriller"]
    assert onboarding["mood"] == ["tense", "luminous"]
    assert onboarding["frameBudget"] == 12
    assert onboarding["expandPrompt"] is True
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


@pytest.mark.parametrize(
    ("filename", "sentinel_rel"),
    [
        ("../graph/security-sentinel.json", "project-a/graph/security-sentinel.json"),
        ("../../outside.txt", "outside.txt"),
        (r"..\graph\security-sentinel.json", "project-a/graph/security-sentinel.json"),
    ],
)
def test_concept_upload_rejects_filename_traversal_without_overwriting_sentinel(
    tmp_path: Path,
    filename: str,
    sentinel_rel: str,
) -> None:
    project_dir = tmp_path / "project-a"
    (project_dir / "source_files").mkdir(parents=True)
    sentinel = tmp_path / sentinel_rel
    sentinel.parent.mkdir(parents=True, exist_ok=True)
    sentinel.write_bytes(b"unchanged")
    changed_calls: list[tuple[Path, str | Path, str]] = []
    sync_calls: list[tuple[Path, str | Path]] = []
    client = _client_for(
        _deps(project_dir, changed_calls=changed_calls, sync_calls=sync_calls)
    )

    response = client.post(
        "/api/projects/project-a/concept/upload",
        files={"file": (filename, b"overwritten", "text/plain")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "invalid_concept_upload_filename"
    assert sentinel.read_bytes() == b"unchanged"
    assert changed_calls == []
    assert sync_calls == []


def test_concept_upload_rejects_symlink_target_outside_source_directory(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    source_dir = project_dir / "source_files"
    source_dir.mkdir(parents=True)
    sentinel = tmp_path / "outside.txt"
    sentinel.write_bytes(b"unchanged")
    link = source_dir / "linked.txt"
    try:
        link.symlink_to(sentinel)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable: {exc}")

    response = _client_for(_deps(project_dir)).post(
        "/api/projects/project-a/concept/upload",
        files={"file": ("linked.txt", b"overwritten", "text/plain")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "invalid_concept_upload_path"
    assert sentinel.read_bytes() == b"unchanged"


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


def test_uploaded_manuscript_and_pitch_have_distinct_authority(tmp_path: Path) -> None:
    from pipeline.storyatom.adapter import select_intake_files

    project = tmp_path / "project-a"
    client = _client_for(_deps(project))
    uploaded = client.post("/api/projects/project-a/concept/upload",
                           files={"file": ("story.md", b"The complete manuscript.", "text/markdown")})
    assert uploaded.status_code == 200
    response = client.post("/api/projects/project-a/concept",
                           json={"sourceText": "Faithful adaptation.\n\nThe complete manuscript."})
    assert response.status_code == 200
    index = json.loads((project / "source_files/source_index.json").read_text(encoding="utf-8"))
    records = {row["sourcePath"]: row for row in index["documents"].values()}
    assert records["source_files/story.md"]["authority"] == "canonical"
    assert records["source_files/pitch.md"]["authority"] == "derived"
    assert [path.name for path in select_intake_files(project)] == ["story.md"]
