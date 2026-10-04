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
    publish_checkpoint_edit: Any = None,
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
                publish_checkpoint_edit=publish_checkpoint_edit,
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


def _edit_headers() -> dict[str, str]:
    return {"X-Morpheus-Command-Id": "12345678-1111-4111-8111-111111111111",
        "X-Morpheus-Edit-Authority": json.dumps({"approvalRevision": 4,
            "publication": {"publicationId": "12345678-2222-4222-8222-222222222222",
                "inputRevision": "input", "outputRevision": "output", "reviewAssets": [],
                "affectedPublications": [], "nativeRun": None}, "sourceAssets": [], "sourceContext": {}})}


def test_select_beat_hero_publishes_exact_command_and_returns_accepted_selection(tmp_path: Path) -> None:
    calls = []
    published = []
    async def publish(**kwargs):
        published.append(kwargs)
        return {"value": {"beatId": "beat_1", "selectedFrameId": "f_004"}}
    overrides = {"heroFrameByBeat": {"beat_1": "f_001"}}
    response = _client_for(tmp_path / "project-a", overrides=overrides, calls=calls,
        publish_checkpoint_edit=publish).put("/api/projects/project-a/timeline/beats/beat_1/hero-frame",
            json={"frameId": "f_004"}, headers=_edit_headers())
    assert response.status_code == 200 and response.json()["selectedFrameId"] == "f_004"
    assert published[0]["operation"] == "hero" and published[0]["payload"] == {"beatId": "beat_1", "frameId": "f_004"}
    assert overrides == {"heroFrameByBeat": {"beat_1": "f_001"}} and calls == []


def test_timeline_frame_update_publishes_one_batch_and_returns_accepted_frame(tmp_path: Path) -> None:
    calls = []
    published = []
    async def publish(**kwargs):
        published.append(kwargs)
        return {"value": {"id": "f_001", "prompt": "New prompt"}}
    payload = {"prompt": "New prompt", "dialogueId": "dlg_2", "duration": 7,
        "trimStart": 0.25, "trimEnd": 4.5}
    response = _client_for(tmp_path / "project-a", calls=calls, publish_checkpoint_edit=publish).put(
        "/api/projects/project-a/timeline/f_001", json=payload, headers=_edit_headers())
    assert response.status_code == 200 and response.json()["id"] == "f_001"
    assert published[0]["operation"] == "frame" and published[0]["payload"] == {"frameId": "f_001", **payload}
    assert published[0]["expected_authority"] == json.loads(_edit_headers()["X-Morpheus-Edit-Authority"])
    assert calls == []


def test_timeline_regenerate_requires_paid_execution_binding(tmp_path: Path) -> None:
    calls = []
    response = _client_for(tmp_path / "project-a", calls=calls).post(
        "/api/projects/project-a/timeline/f_001/regenerate")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "human_edit_paid_execution_binding_required"
    assert calls == []


def test_timeline_expand_dialogue_and_upload_delegate_but_paid_edit_is_closed(tmp_path: Path) -> None:
    project_dir = tmp_path / "project-a"
    calls = []
    published = []
    new_id = "f_001_before_12345678111141118111111111111111"
    async def publish(**kwargs):
        published.append(kwargs)
        values = {"expand": [{"id": new_id}], "dialogue": {"id": "dlg_1"},
            "upload": {"imageUrl": "/api/project/file/current.png"}}
        return {"value": values[kwargs["operation"]]}
    client = _client_for(project_dir, calls=calls, publish_checkpoint_edit=publish)
    expand = client.post("/api/projects/project-a/timeline/f_001/expand", json={"direction": "before"}, headers=_edit_headers())
    dialogue = client.put("/api/projects/project-a/timeline/dialogue/dlg_1", json={"text": "Line", "duration": 3}, headers=_edit_headers())
    edit = client.post("/api/projects/project-a/timeline/f_001/edit", json={"prompt": "Make it warmer"})
    upload = client.post(f"/api/projects/project-a/timeline/{new_id}/upload", headers=_edit_headers(),
        files={"image": ("upload.png", b"png-bytes", "image/png")})
    assert expand.status_code == 200 and expand.json()[0]["id"] == new_id
    assert dialogue.status_code == 200 and dialogue.json()["id"] == "dlg_1"
    assert edit.status_code == 409 and edit.json()["detail"]["code"] == "human_edit_paid_execution_binding_required"
    assert upload.status_code == 200 and upload.json() == {"imageUrl": "/api/project/file/current.png"}
    assert [x["operation"] for x in published] == ["expand", "dialogue", "upload"]
    assert published[2]["content"] == b"png-bytes" and calls == []
    assert not project_dir.exists()


def test_timeline_delete_protects_last_dialogue_frame_in_clone_publication(tmp_path: Path) -> None:
    from fastapi import HTTPException
    from web.checkpoint_edit_publication import _apply
    from tempfile import TemporaryDirectory
    snapshot = {"timelineFrames": [{"id": "f_001", "dialogueId": "dlg_1"}],
        "dialogueBlocks": [{"id": "dlg_1", "linkedFrameIds": ["f_001"]}]}
    async def publish(**kwargs):
        with TemporaryDirectory() as temp:
            _apply(Path(temp), kwargs["project_id"], kwargs["command_id"], kwargs["operation"],
                kwargs["payload"], None, lambda _pid, _root: snapshot)
        raise AssertionError("last dialogue frame was removed")
    response = _client_for(tmp_path / "project-a", snapshot=snapshot, publish_checkpoint_edit=publish).delete(
        "/api/projects/project-a/timeline/f_001", headers=_edit_headers())
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "human_edit_dialogue_requires_link"
    assert not (tmp_path / "project-a").exists()
