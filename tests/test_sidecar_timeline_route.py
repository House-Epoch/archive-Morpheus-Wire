from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.timeline import TimelineRouteDependencies, create_timeline_router


def _client_for(
    project_dir: Path,
    *,
    snapshot: dict[str, Any] | None = None,
    overrides: dict[str, Any] | None = None,
    calls: list[tuple[str, Any]] | None = None,
) -> TestClient:
    timeline_snapshot = snapshot or {
        "timelineFrames": [
            {
                "id": "f_001",
                "prompt": "Base prompt",
                "duration": 5,
                "dialogueId": "dlg_1",
                "imageUrl": "/api/project/file/frames/composed/f_001.png",
            },
            {"id": "f_002", "prompt": "Second", "duration": 5, "dialogueId": "dlg_1"},
        ],
        "dialogueBlocks": [
            {"id": "dlg_1", "linkedFrameIds": ["f_001", "f_002"]},
            {"id": "dlg_2", "linkedFrameIds": ["f_003"]},
        ],
    }
    override_state = overrides if overrides is not None else {"expandedFrames": []}

    def record(name: str, payload: Any = None) -> None:
        if calls is not None:
            calls.append((name, payload))

    def workspace_snapshot(_project_id: str) -> dict[str, Any]:
        frames = list(timeline_snapshot["timelineFrames"])
        for item in override_state.get("expandedFrames") or []:
            if not any(frame.get("id") == item.get("id") for frame in frames):
                frames.append(
                    {
                        "id": item["id"],
                        "prompt": item.get("prompt", ""),
                        "duration": item.get("duration", 5),
                        "dialogueId": item.get("dialogueId"),
                        "imageUrl": f"/api/project/file/{item.get('imageRel') or ''}",
                    }
                )
        return {**timeline_snapshot, "timelineFrames": frames}

    async def continue_workflow_gate(project_id: str, gate: str) -> dict[str, Any]:
        record("gate", (project_id, gate))
        return workspace_snapshot(project_id)

    def save_timeline_overrides(state: dict[str, Any]) -> None:
        copied = json.loads(json.dumps(state))
        override_state.clear()
        override_state.update(copied)
        record("save", copied)

    def set_timeline_frame_prompt(frame_id: str, prompt: str, state: dict[str, Any]) -> None:
        state.setdefault("framePrompts", {})[frame_id] = prompt
        record("set_prompt", (frame_id, prompt))

    def set_timeline_frame_dialogue(frame_id: str, dialogue_id: str | None, state: dict[str, Any]) -> None:
        state.setdefault("frameDialogue", {})[frame_id] = dialogue_id
        record("set_dialogue", (frame_id, dialogue_id))

    def redistribute_dialogue_frames(project_id: str, dialogue_id: str, state: dict[str, Any], **kwargs: Any) -> None:
        record("redistribute", (project_id, dialogue_id, kwargs))

    def set_timeline_frame_duration(frame_id: str, duration: float, state: dict[str, Any]) -> None:
        state.setdefault("frameDurations", {})[frame_id] = duration
        record("set_duration", (frame_id, duration))

    def set_timeline_frame_trim(frame_id: str, state: dict[str, Any], **kwargs: Any) -> None:
        state.setdefault("frameTrims", {})[frame_id] = kwargs
        record("set_trim", (frame_id, kwargs))

    def set_timeline_dialogue_override(dialogue_id: str, field: str, value: Any, state: dict[str, Any]) -> None:
        state.setdefault("dialogueOverrides", {}).setdefault(dialogue_id, {})[field] = value
        record("set_dialogue_override", (dialogue_id, field, value))

    def set_timeline_frame_image(frame_id: str, image_rel: str, state: dict[str, Any]) -> None:
        state.setdefault("frameImages", {})[frame_id] = image_rel
        record("set_image", (frame_id, image_rel))

    async def generate_frame(request: Any) -> dict[str, Any]:
        record("generate_frame", request)
        return {"generated": True}

    async def edit_image(request: Any) -> dict[str, Any]:
        record("edit_image", request)
        return {"edited": True}

    async def mark_timeline_video_dirty(reason: str, **kwargs: Any) -> None:
        record("dirty", (reason, kwargs))

    async def sync_project_asset(_project_dir: Path, rel_path: str | Path) -> None:
        record("sync_asset", Path(rel_path).as_posix())

    async def ensure_pipeline_catchup(project_id: str) -> None:
        record("catchup", project_id)

    def frame_upload_path(_project_dir: Path, frame_id: str, filename: str) -> Path:
        return project_dir / "frames" / "uploads" / f"{frame_id}_{filename}"

    app = FastAPI()
    app.include_router(
        create_timeline_router(
            TimelineRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                workspace_snapshot=workspace_snapshot,
                continue_workflow_gate=continue_workflow_gate,
                timeline_overrides=lambda: override_state,
                save_timeline_overrides=save_timeline_overrides,
                set_timeline_frame_prompt=set_timeline_frame_prompt,
                set_timeline_frame_dialogue=set_timeline_frame_dialogue,
                redistribute_dialogue_frames=redistribute_dialogue_frames,
                set_timeline_frame_duration=set_timeline_frame_duration,
                set_timeline_frame_trim=set_timeline_frame_trim,
                timeline_prompt_path=lambda frame_id, kind: project_dir / "prompts" / f"{frame_id}_{kind}.json",
                load_json=lambda path, default: json.loads(path.read_text(encoding="utf-8")) if path.exists() else default,
                frame_image_path=lambda frame_id: f"frames/composed/{frame_id}.png",
                generate_frame_request=lambda **kwargs: kwargs,
                generate_frame=generate_frame,
                mark_timeline_video_dirty=mark_timeline_video_dirty,
                timeline_image_rel_from_url=lambda url: str(url or "").removeprefix("/api/project/file/") or None,
                set_timeline_dialogue_override=set_timeline_dialogue_override,
                edit_image_request=lambda **kwargs: kwargs,
                edit_image=edit_image,
                set_timeline_frame_image=set_timeline_frame_image,
                frame_upload_path=frame_upload_path,
                sync_project_asset_if_needed=sync_project_asset,
                project_file_url=lambda rel_path: f"/api/project/file/{Path(rel_path).as_posix()}",
                ensure_pipeline_catchup=ensure_pipeline_catchup,
            )
        )
    )
    return TestClient(app)


def test_timeline_read_generate_and_approve_routes(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    client = _client_for(tmp_path / "project-a", calls=calls)

    assert client.get("/api/projects/project-a/timeline").json()[0]["id"] == "f_001"
    assert client.get("/api/projects/project-a/timeline/dialogue").json()[0]["id"] == "dlg_1"
    assert client.post("/api/projects/project-a/timeline/generate").json()[0]["id"] == "f_001"
    assert client.post("/api/projects/project-a/timeline/approve").json()[0]["id"] == "f_001"
    assert calls == [("gate", ("project-a", "references")), ("gate", ("project-a", "timeline"))]


def test_select_beat_hero_requires_ready_member_and_persists_selection(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []
    frames = [
        {"id": f"f_{index:03d}", "status": "complete", "imageUrl": f"/frames/f_{index:03d}.png"}
        for index in range(1, 7)
    ]
    snapshot = {
        "timelineFrames": frames,
        "dialogueBlocks": [],
        "beatFrameSets": [
            {
                "beatId": "beat_1",
                "frameIds": [frame["id"] for frame in frames],
                "selectedFrameId": "f_001",
            }
        ],
    }
    overrides = {"expandedFrames": [], "heroFrameByBeat": {"beat_1": "f_001"}}
    client = _client_for(tmp_path / "project-a", snapshot=snapshot, overrides=overrides, calls=calls)

    response = client.put(
        "/api/projects/project-a/timeline/beats/beat_1/hero-frame",
        json={"frameId": "f_004"},
    )

    assert response.status_code == 200
    assert overrides["heroFrameByBeat"] == {"beat_1": "f_004"}
    assert any(name == "dirty" for name, _payload in calls)


def test_timeline_frame_update_saves_overrides_and_returns_frame(tmp_path: Path) -> None:
    calls: list[tuple[str, Any]] = []

    response = _client_for(tmp_path / "project-a", calls=calls).put(
        "/api/projects/project-a/timeline/f_001",
        json={
            "prompt": "New prompt",
            "dialogueId": "dlg_2",
            "duration": 7,
            "trimStart": 0.25,
            "trimEnd": 4.5,
        },
    )

    assert response.status_code == 200
    assert response.json()["id"] == "f_001"
    assert ("set_prompt", ("f_001", "New prompt")) in calls
    assert ("set_dialogue", ("f_001", "dlg_2")) in calls
    assert ("redistribute", ("project-a", "dlg_1", {})) in calls
    assert ("redistribute", ("project-a", "dlg_2", {"pinned_frame_id": "f_001", "pinned_duration": 7.0})) in calls
    assert ("set_trim", ("f_001", {"trim_start": 0.25, "trim_end": 4.5})) in calls
    assert calls[-1] == ("catchup", "project-a")


def test_timeline_regenerate_uses_prompt_payload_and_marks_video_dirty(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    prompt_path = project_dir / "prompts" / "f_001_image.json"
    prompt_path.parent.mkdir(parents=True)
    prompt_path.write_text(
        json.dumps({"prompt": "Frame prompt", "size": "landscape_16_9", "reference_images": ["ref.png"]}),
        encoding="utf-8",
    )
    calls: list[tuple[str, Any]] = []

    response = _client_for(project_dir, calls=calls).post(
        "/api/projects/project-a/timeline/f_001/regenerate"
    )

    assert response.status_code == 200
    assert response.json()["id"] == "f_001"
    assert ("generate_frame", {
        "prompt": "Frame prompt",
        "size": "landscape_16_9",
        "output_path": "frames/composed/f_001.png",
        "output_format": "png",
        "reference_images": ["ref.png"],
        "frame_id": "f_001",
        "phase": "ui_regenerate_frame",
    }) in calls
    assert ("dirty", ("timeline_frame_regenerated", {"source": "ui_timeline_regenerate", "subject_id": "f_001"})) in calls


def test_timeline_expand_dialogue_edit_and_upload_routes(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    prompt_path = project_dir / "prompts" / "f_001_image.json"
    prompt_path.parent.mkdir(parents=True)
    prompt_path.write_text(json.dumps({"prompt": "Base prompt"}), encoding="utf-8")
    calls: list[tuple[str, Any]] = []
    client = _client_for(project_dir, calls=calls)

    expand_response = client.post("/api/projects/project-a/timeline/f_001/expand", json={"direction": "before"})
    dialogue_response = client.put(
        "/api/projects/project-a/timeline/dialogue/dlg_1",
        json={"text": "Line", "duration": 3},
    )
    edit_response = client.post(
        "/api/projects/project-a/timeline/f_001/edit",
        json={"prompt": "Make it warmer"},
    )
    upload_response = client.post(
        "/api/projects/project-a/timeline/f_001_before_01/upload",
        files={"image": ("upload.png", b"png-bytes", "image/png")},
    )

    assert expand_response.status_code == 200
    assert expand_response.json()[0]["id"] == "f_001_before_01"
    assert dialogue_response.status_code == 200
    assert dialogue_response.json()["id"] == "dlg_1"
    assert edit_response.status_code == 200
    assert edit_response.json()["id"] == "f_001"
    assert upload_response.status_code == 200
    assert upload_response.json() == {"imageUrl": "/api/project/file/frames/uploads/f_001_before_01_upload.png"}
    assert (project_dir / "frames" / "uploads" / "f_001_before_01_upload.png").read_bytes() == b"png-bytes"
    assert any(call[0] == "edit_image" and "Preserve continuity" in call[1]["prompt"] for call in calls)
    assert ("sync_asset", "frames/uploads/f_001_before_01_upload.png") in calls
    assert ("dirty", ("timeline_frame_uploaded", {"source": "ui_timeline_upload", "subject_id": "f_001_before_01"})) in calls


def test_timeline_delete_protects_last_dialogue_frame(tmp_path: Path) -> None:
    response = _client_for(
        tmp_path / "project-a",
        snapshot={
            "timelineFrames": [{"id": "f_001", "dialogueId": "dlg_1"}],
            "dialogueBlocks": [{"id": "dlg_1", "linkedFrameIds": ["f_001"]}],
        },
    ).delete("/api/projects/project-a/timeline/f_001")

    assert response.status_code == 400
    assert response.json()["detail"] == "A dialogue block must keep at least one linked frame"
