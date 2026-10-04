from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.frame_review import FrameReviewRouteDependencies, create_frame_review_router


def _client_for(
    project_dir: Path,
    *,
    snapshot: dict[str, Any] | None = None,
    side_effects: list[tuple[str, str | None]] | None = None,
    synced_assets: list[str] | None = None,
    dirty: list[tuple[str, str, str | None]] | None = None,
    production_export: Any = None,
    publish_checkpoint_edit: Any = None,
) -> TestClient:
    frame_snapshot = snapshot or {
        "project": {"name": "Demo Project"},
        "storyboardFrames": [
            {
                "id": "f_001",
                "sequence": 1,
                "sceneId": "beat_001",
                "shotType": "Wide",
                "description": "Nova waits.",
                "imageUrl": "/api/project/file/frames/composed/f_001.png",
            }
        ],
    }

    async def refresh_project_scaffold(project_id: str, **kwargs: Any) -> None:
        if side_effects is not None:
            side_effects.append(("refresh", project_id if kwargs.get("force") else None))

    async def continue_workflow_gate(project_id: str, gate: str) -> dict[str, Any]:
        if side_effects is not None:
            side_effects.append(("gate", f"{project_id}:{gate}"))
        return frame_snapshot

    async def sync_project_asset(_project_dir: Path, rel_path: str | Path) -> None:
        if synced_assets is not None:
            synced_assets.append(Path(rel_path).as_posix())

    async def mark_frame_regeneration_dirty(
        reason: str,
        *,
        source: str,
        subject_id: str | None = None,
    ) -> None:
        if dirty is not None:
            dirty.append((reason, source, subject_id))

    async def ensure_pipeline_catchup(project_id: str) -> None:
        if side_effects is not None:
            side_effects.append(("catchup", project_id))

    def frame_upload_path(_project_dir: Path, frame_id: str, filename: str) -> Path:
        return project_dir / "frames" / "uploads" / f"{frame_id}_{filename}"

    app = FastAPI()
    app.include_router(
        create_frame_review_router(
            FrameReviewRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                publish_checkpoint_edit=publish_checkpoint_edit,
                refresh_project_scaffold=refresh_project_scaffold,
                workspace_snapshot=lambda _project_id: frame_snapshot,
                get_assets_persistence=lambda: None,
                should_persist_rel_path=lambda _rel_path: True,
                timeline_image_rel_from_url=lambda url: str(url or "").removeprefix("/api/project/file/"),
                continue_workflow_gate=continue_workflow_gate,
                frame_upload_path=frame_upload_path,
                sync_project_asset_if_needed=sync_project_asset,
                mark_frame_regeneration_dirty=mark_frame_regeneration_dirty,
                ensure_pipeline_catchup=ensure_pipeline_catchup,
                project_file_url=lambda rel_path: f"/api/project/file/{Path(rel_path).as_posix()}",
                log_exception=lambda *args, **kwargs: None,
                production_export=production_export,
            )
        )
    )
    return TestClient(app)


def test_active_director_incomplete_downloads_never_fall_back_to_legacy_snapshot(tmp_path):
    requested = []
    side_effects = []
    async def production_export(project_id, kind, scope):
        requested.append(kind)
        raise ValueError('Complete current accepted media are required')
    client = _client_for(tmp_path/'project-a', production_export=production_export, side_effects=side_effects)
    for endpoint in ('storyboard/images.zip','storyboard/storyboard.pdf','video/export.mp4','video/clips.zip'):
        response = client.get('/api/projects/project-a/'+endpoint)
        assert response.status_code == 409 and 'Complete current accepted' in response.json()['detail']
    assert requested == ['images','storyboard','film','clips']
    assert side_effects == []


def test_frame_review_storyboard_compatibility_routes_return_frame_records(tmp_path: Path) -> None:
    side_effects: list[tuple[str, str | None]] = []
    client = _client_for(tmp_path / "project-a", side_effects=side_effects)

    get_response = client.get("/api/projects/project-a/storyboard")
    generate_response = client.post("/api/projects/project-a/storyboard/generate")
    approve_response = client.post("/api/projects/project-a/storyboard/approve")

    assert get_response.status_code == 200
    assert get_response.json()[0]["id"] == "f_001"
    assert generate_response.status_code == 200
    assert generate_response.json()[0]["id"] == "f_001"
    assert approve_response.status_code == 200
    assert approve_response.json()[0]["id"] == "f_001"
    assert side_effects == [("catchup", "project-a"), ("gate", "project-a:references")]


def test_frame_review_upload_publishes_command_without_live_write(tmp_path: Path) -> None:
    from tests.test_sidecar_timeline_route import _edit_headers
    project_dir = tmp_path / "project-a"
    synced_assets, dirty, side_effects, published = [], [], [], []
    async def publish(**kwargs):
        published.append(kwargs)
        return {"value": {"imageUrl": "/api/project/file/current.png"}}
    response = _client_for(project_dir, synced_assets=synced_assets, dirty=dirty,
        side_effects=side_effects, publish_checkpoint_edit=publish).post(
        "/api/projects/project-a/storyboard/f_001/upload", headers=_edit_headers(),
        files={"image": ("upload.png", b"png-bytes", "image/png")})
    assert response.status_code == 200 and response.json() == {"imageUrl": "/api/project/file/current.png"}
    assert published[0]["operation"] == "upload" and published[0]["content"] == b"png-bytes"
    assert published[0]["payload"] == {"frameId": "f_001", "filename": "upload.png"}
    assert synced_assets == dirty == side_effects == [] and not project_dir.exists()


def test_frame_review_downloads_frame_images_zip(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    image_path = project_dir / "frames" / "composed" / "f_001.png"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"png-bytes")
    side_effects: list[tuple[str, str | None]] = []

    response = _client_for(project_dir, side_effects=side_effects).get(
        "/api/projects/project-a/storyboard/images.zip"
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.read("frames/001_f_001.png") == b"png-bytes"
        index = json.loads(archive.read("frame_index.json").decode("utf-8"))
    assert index["projectId"] == "project-a"
    assert index["imageCount"] == 1
    assert index["missingCount"] == 0
    assert side_effects == [("refresh", None)]


def _frames_snapshot(frames: list[dict[str, Any]]) -> dict[str, Any]:
    return {"project": {"name": "Demo Project"}, "storyboardFrames": frames}


def _write_png(path: Path, size: tuple[int, int] = (64, 36)) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (40, 80, 160)).save(path, format="PNG")


def test_frame_review_images_zip_pairs_every_image_with_its_prompt_text(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    (project_dir / "frames" / "composed").mkdir(parents=True)
    (project_dir / "frames" / "composed" / "f_001.png").write_bytes(b"png-bytes")
    snapshot = _frames_snapshot(
        [
            {
                "id": "f_001",
                "sequence": 1,
                "sceneId": "sc_1",
                "beatId": "bt_1",
                "shotType": "Frame",
                "description": "Nova waits.",
                "prompt": "Nova waits in the airlock, hard key light from the hatch.",
                "imageUrl": "/api/project/file/frames/composed/f_001.png",
            },
            {
                # No image rendered yet, and no `prompt` -- the shot description
                # is the prompt the Frames tab shows, so it is what ships.
                "id": "f_002",
                "sequence": 2,
                "sceneId": "sc_1",
                "shotType": "Frame",
                "description": "The corridor lights fail.",
                "shotDescription": "Corridor lights fail one bank at a time.",
                "imageUrl": "",
            },
        ]
    )

    response = _client_for(project_dir, snapshot=snapshot).get(
        "/api/projects/project-a/storyboard/images.zip"
    )

    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = set(archive.namelist())
        first_prompt = archive.read("frames/001_f_001.txt").decode("utf-8")
        # A frame whose render is missing still ships its prompt: the prompt is
        # authored data, and losing it with the image would be a silent loss.
        second_prompt = archive.read("frames/002_f_002.txt").decode("utf-8")
        index = json.loads(archive.read("frame_index.json").decode("utf-8"))

    assert "frames/001_f_001.png" in names
    assert "frames/002_f_002.png" not in names
    assert "Nova waits in the airlock, hard key light from the hatch." in first_prompt
    assert "Frame ID: f_001" in first_prompt
    assert "Image: frames/001_f_001.png" in first_prompt
    assert "Corridor lights fail one bank at a time." in second_prompt
    assert index["imageCount"] == 1
    assert index["missingCount"] == 1
    assert [row["promptPath"] for row in index["frames"]] == [
        "frames/001_f_001.txt",
        "frames/002_f_002.txt",
    ]


def test_frame_review_images_zip_records_frames_with_no_prompt_at_all(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    (project_dir / "frames" / "composed").mkdir(parents=True)
    (project_dir / "frames" / "composed" / "f_001.png").write_bytes(b"png-bytes")
    snapshot = _frames_snapshot(
        [
            {
                "id": "f_001",
                "sequence": 1,
                "shotType": "Frame",
                "imageUrl": "/api/project/file/frames/composed/f_001.png",
            }
        ]
    )

    response = _client_for(project_dir, snapshot=snapshot).get(
        "/api/projects/project-a/storyboard/images.zip"
    )

    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert "(no prompt recorded for this frame)" in archive.read(
            "frames/001_f_001.txt"
        ).decode("utf-8")


def test_frame_review_downloads_paged_storyboard_pdf(tmp_path: Path) -> None:
    from pypdf import PdfReader

    project_dir = tmp_path / "project-a"
    frames = []
    for index in range(1, 8):
        _write_png(project_dir / "frames" / "composed" / f"f_{index:03d}.png")
        frames.append(
            {
                "id": f"f_{index:03d}",
                "sequence": index,
                "sceneId": "sc_1",
                "shotType": "Frame",
                "description": f"Beat {index}.",
                "prompt": f"Prompt {index}.",
                "imageUrl": f"/api/project/file/frames/composed/f_{index:03d}.png",
            }
        )
    side_effects: list[tuple[str, str | None]] = []

    response = _client_for(
        project_dir, snapshot=_frames_snapshot(frames), side_effects=side_effects
    ).get("/api/projects/project-a/storyboard/storyboard.pdf")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "Demo_Project_storyboard.pdf" in response.headers["content-disposition"]
    # Six frames per sheet: seven frames spill onto a second sheet.
    assert len(PdfReader(io.BytesIO(response.content)).pages) == 2
    assert side_effects == [("refresh", None)]


def test_frame_review_storyboard_pdf_skips_frames_with_no_rendered_image(tmp_path: Path) -> None:
    from pypdf import PdfReader

    project_dir = tmp_path / "project-a"
    _write_png(project_dir / "frames" / "composed" / "f_001.png")
    snapshot = _frames_snapshot(
        [
            {
                "id": "f_001",
                "sequence": 1,
                "shotType": "Frame",
                "description": "Rendered.",
                "imageUrl": "/api/project/file/frames/composed/f_001.png",
            },
            {"id": "f_002", "sequence": 2, "shotType": "Frame", "imageUrl": ""},
        ]
    )

    response = _client_for(project_dir, snapshot=snapshot).get(
        "/api/projects/project-a/storyboard/storyboard.pdf"
    )

    assert response.status_code == 200
    assert len(PdfReader(io.BytesIO(response.content)).pages) == 1


def test_frame_review_storyboard_pdf_skips_a_corrupt_image_and_keeps_the_rest(
    tmp_path: Path,
) -> None:
    from pypdf import PdfReader

    project_dir = tmp_path / "project-a"
    _write_png(project_dir / "frames" / "composed" / "f_001.png")
    # Nonempty but undecodable: the asset read succeeds, so only a decode check
    # catches it. Before that check this 422'd the whole board.
    (project_dir / "frames" / "composed" / "f_002.png").write_bytes(b"not-a-png-at-all")
    snapshot = _frames_snapshot(
        [
            {
                "id": "f_001",
                "sequence": 1,
                "shotType": "Frame",
                "description": "Rendered.",
                "imageUrl": "/api/project/file/frames/composed/f_001.png",
            },
            {
                "id": "f_002",
                "sequence": 2,
                "shotType": "Frame",
                "description": "Corrupt.",
                "imageUrl": "/api/project/file/frames/composed/f_002.png",
            },
        ]
    )

    response = _client_for(project_dir, snapshot=snapshot).get(
        "/api/projects/project-a/storyboard/storyboard.pdf"
    )

    assert response.status_code == 200
    assert len(PdfReader(io.BytesIO(response.content)).pages) == 1


def test_frame_review_storyboard_pdf_404s_when_nothing_is_rendered(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    snapshot = _frames_snapshot(
        [{"id": "f_001", "sequence": 1, "shotType": "Frame", "imageUrl": ""}]
    )

    response = _client_for(project_dir, snapshot=snapshot).get(
        "/api/projects/project-a/storyboard/storyboard.pdf"
    )

    assert response.status_code == 404


def test_frame_review_downloads_video_clips_zip(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    clip_path = project_dir / "video" / "clips" / "f_001.mp4"
    clip_path.parent.mkdir(parents=True)
    clip_path.write_bytes(b"mp4-bytes")
    side_effects: list[tuple[str, str | None]] = []
    snapshot = {
        "project": {"name": "Demo Project"},
        "storyboardFrames": [],
        "timelineFrames": [
            {
                "id": "f_001",
                "sequence": 1,
                "duration": 4,
                "videoUrl": "/api/project/file/video/clips/f_001.mp4",
            }
        ],
    }

    response = _client_for(project_dir, snapshot=snapshot, side_effects=side_effects).get(
        "/api/projects/project-a/video/clips.zip"
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.read("clips/001_f_001.mp4") == b"mp4-bytes"
        index = json.loads(archive.read("clip_index.json").decode("utf-8"))
    assert index["projectId"] == "project-a"
    assert index["clipCount"] == 1
    assert index["missingCount"] == 0
    assert side_effects == [("refresh", None)]


def test_frame_review_downloads_final_film(tmp_path: Path, monkeypatch) -> None:
    project_dir = tmp_path / "project-a"
    project_dir.mkdir()
    side_effects: list[tuple[str, str | None]] = []

    async def _write_export(_project_dir, dest_dir, *, scope, **_kwargs):
        assembled = Path(dest_dir) / f"{scope}.mp4"
        assembled.write_bytes(b"assembled-mp4")
        return assembled

    monkeypatch.setattr(
        "pipeline.media.export.write_ephemeral_video_export",
        _write_export,
    )
    snapshot = {
        "project": {"name": "Demo Project"},
        "storyboardFrames": [],
        "timelineFrames": [],
    }

    response = _client_for(project_dir, snapshot=snapshot, side_effects=side_effects).get(
        "/api/projects/project-a/video/export.mp4"
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    assert "attachment" in response.headers.get("content-disposition", "")
    assert response.content == b"assembled-mp4"
    assert side_effects == [("refresh", None)]


def test_frame_review_final_film_conflicts_when_required_clip_is_missing(tmp_path: Path, monkeypatch) -> None:
    from pipeline.ensemble.export_runtime import ExportRuntimeError

    project_dir = tmp_path / "project-a"
    project_dir.mkdir()
    destinations = []

    async def incomplete(_project_dir, dest_dir, **_kwargs):
        destinations.append(Path(dest_dir))
        raise ExportRuntimeError("missing complete clips: clip_006")

    monkeypatch.setattr("pipeline.media.export.write_ephemeral_video_export", incomplete)
    response = _client_for(project_dir, snapshot={}, side_effects=[]).get(
        "/api/projects/project-a/video/export.mp4"
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "missing complete clips: clip_006"
    assert destinations and all(not path.exists() for path in destinations)
