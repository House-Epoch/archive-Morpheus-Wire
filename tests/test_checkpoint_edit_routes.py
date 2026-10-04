from __future__ import annotations

import asyncio
import copy
import hashlib
import io
import json
from dataclasses import MISSING, fields
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from web.checkpoint_edit_publication import CheckpointEditPublisher, _apply
from web.routes.frame_review import FrameReviewRouteDependencies, create_frame_review_router
from web.routes.timeline import TimelineRouteDependencies, create_timeline_router


def authority():
    return dict(approvalRevision=4, publication=dict(publicationId=str(uuid4()),
        inputRevision="input", outputRevision="output", reviewAssets=[],
        affectedPublications=[], nativeRun=None), sourceAssets=[], sourceContext={})


def client(tmp_path, callback=None):
    def forbidden(*args, **kwargs):
        raise AssertionError("A legacy live writer/provider was called")
    app = FastAPI()
    for kind, router in ((TimelineRouteDependencies, create_timeline_router),
                         (FrameReviewRouteDependencies, create_frame_review_router)):
        kwargs = {f.name: forbidden for f in fields(kind) if f.default is MISSING and f.default_factory is MISSING}
        kwargs.update(assert_project=lambda _: tmp_path, publish_checkpoint_edit=callback)
        app.include_router(router(kind(**kwargs)))
    return TestClient(app)


@pytest.mark.parametrize("method,path,body", [
    ("put", "timeline/f_one", {"prompt": "edited"}),
    ("put", "timeline/beats/beat_one/hero-frame", {"frameId": "f_one"}),
    ("delete", "timeline/f_one", None),
    ("post", "timeline/f_one/expand", {"direction": "after"}),
    ("put", "timeline/dialogue/dlg_one", {"text": "edited"}),
])
def test_edits_require_observed_authority_before_any_writer(tmp_path, method, path, body):
    calls = []
    async def publish(**kwargs):
        calls.append(kwargs)
        raise AssertionError("must not publish")
    c = client(tmp_path, publish)
    endpoint = "/api/projects/p/" + path
    assert c.request(method, endpoint, json=body).status_code == 428
    headers = {"X-Morpheus-Command-Id": str(uuid4())}
    assert c.request(method, endpoint, json=body, headers=headers).json()["detail"]["code"] == "human_edit_observed_authority_required"
    headers["X-Morpheus-Edit-Authority"] = "{}"
    assert c.request(method, endpoint, json=body, headers=headers).status_code == 400
    assert calls == []
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("path", ["timeline/f_one/upload", "storyboard/f_one/upload"])
def test_upload_does_not_write_before_publication(tmp_path, path):
    calls = []
    expected = authority()
    command = str(uuid4())
    async def reject(**kwargs):
        calls.append(kwargs)
        raise HTTPException(409, {"code": "approval_revision_conflict"})
    c = client(tmp_path, reject)
    assert c.post("/api/projects/p/" + path, files={"image": ("one.png", b"bytes", "image/png")}).status_code == 428
    response = c.post("/api/projects/p/" + path,
        headers={"X-Morpheus-Command-Id": command, "X-Morpheus-Edit-Authority": json.dumps(expected)},
        files={"image": ("one.png", b"bytes", "image/png")})
    assert response.status_code == 409
    assert calls[0]["expected_authority"] == expected
    assert calls[0]["command_id"] == command and calls[0]["content"] == b"bytes"
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("path,body", [("regenerate", None), ("edit", {"prompt": "change"})])
def test_paid_routes_closed_before_any_provider(tmp_path, path, body):
    response = client(tmp_path).post(f"/api/projects/p/timeline/f_one/{path}", json=body)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "human_edit_paid_execution_binding_required"
    assert list(tmp_path.iterdir()) == []


def test_valid_route_forwards_exact_observed_authority_and_returns_committed_projection(tmp_path):
    calls = []
    expected = authority()
    async def publish(**kwargs):
        calls.append(kwargs)
        return {"receipt": {"replayed": False}, "value": {"id": "f_one", "prompt": "committed"}}
    response = client(tmp_path, publish).put("/api/projects/p/timeline/f_one", json={"prompt": "edited"},
        headers={"X-Morpheus-Command-Id": str(uuid4()), "X-Morpheus-Edit-Authority": json.dumps(expected)})
    assert response.status_code == 200 and response.json()["prompt"] == "committed"
    assert calls[0]["expected_authority"] == expected
    assert calls[0]["payload"] == {"frameId": "f_one", "prompt": "edited"}
    assert list(tmp_path.iterdir()) == []


def test_frame_timing_batch_forwards_one_immutable_command_and_returns_list(tmp_path):
    calls = []
    expected = authority()
    frames = [{"frameId": "f_one", "duration": 4}, {"frameId": "f_two", "duration": 6}]
    async def publish(**kwargs):
        calls.append(kwargs)
        return {"receipt": {"accepted": True}, "value": [{"id": "f_one", "duration": 4}, {"id": "f_two", "duration": 6}]}
    c = client(tmp_path, publish)
    assert c.put("/api/projects/p/timeline/frames/batch", json={"frames": frames}).status_code == 428
    response = c.put("/api/projects/p/timeline/frames/batch", json={"frames": frames},
        headers={"X-Morpheus-Command-Id": str(uuid4()), "X-Morpheus-Edit-Authority": json.dumps(expected)})
    assert response.status_code == 200 and [f["duration"] for f in response.json()] == [4, 6]
    assert len(calls) == 1 and calls[0]["operation"] == "frame_batch"
    assert calls[0]["payload"] == {"frames": frames} and calls[0]["expected_authority"] == expected
    assert list(tmp_path.iterdir()) == []


def test_batch_planner_writes_all_timings_in_one_isolated_clone_and_refuses_duplicate_ids(tmp_path):
    def two_frames(pid, root):
        return {"timelineFrames": [{"id": "f_one", "duration": 5}, {"id": "f_two", "duration": 5}]}
    _apply(tmp_path, "p", str(uuid4()), "frame_batch",
        {"frames": [{"frameId": "f_one", "duration": 4}, {"frameId": "f_two", "duration": 6}]}, None, two_frames)
    assert json.loads((tmp_path / "video/prompts/f_one_video.json").read_text())["duration"] == 4
    assert json.loads((tmp_path / "video/prompts/f_two_video.json").read_text())["duration"] == 6
    prior = (tmp_path / "video/prompts/f_one_video.json").read_bytes()
    with pytest.raises(HTTPException) as exc:
        _apply(tmp_path, "p", str(uuid4()), "frame_batch",
            {"frames": [{"frameId": "f_one", "duration": 9}, {"frameId": "f_one", "duration": 1}]}, None, two_frames)
    assert exc.value.detail["code"] == "human_edit_frame_batch_invalid"
    assert (tmp_path / "video/prompts/f_one_video.json").read_bytes() == prior


def snapshot(_pid, root):
    overrides_path = root / "logs/ui_timeline_overrides.json"
    overrides = json.loads(overrides_path.read_text()) if overrides_path.exists() else {}
    prompts = root / "frames/prompts/f_one_image.json"
    prompt = json.loads(prompts.read_text())["prompt"] if prompts.exists() else "original"
    frames = [dict(id="f_one", prompt=prompt, status="complete", imageUrl="/api/project/file/frames/composed/f_one.png", duration=5)]
    frames.extend(copy.deepcopy(overrides.get("expandedFrames") or []))
    state_path = root / "graph/production_state.json"
    if state_path.exists():
        state = json.loads(state_path.read_text())
        row = state.get("artifacts", {}).get("f_one", {})
        if row.get("image_artifact_id"):
            frames[0]["imageUrl"] = "/api/project/file/" + row["image_artifact_id"]
    return dict(timelineFrames=frames, dialogueBlocks=[],
        beatFrameSets=[dict(beatId="beat_one", frameIds=["f_one"], heroFrameId=(overrides.get("heroFrameByBeat") or {}).get("beat_one"))])


def test_clone_hero_uses_beat_identity_and_never_changes_live_tree(tmp_path):
    live = tmp_path / "live"
    live.mkdir()
    clone = tmp_path / "clone"
    clone.mkdir()
    _apply(clone, "p", str(uuid4()), "hero", {"beatId": "beat_one", "frameId": "f_one"}, None, snapshot)
    assert json.loads((clone / "logs/ui_timeline_overrides.json").read_text())["heroFrameByBeat"] == {"beat_one": "f_one"}
    assert list(live.iterdir()) == []


def test_clone_prompt_writes_actual_prompt_path_and_expand_identity_is_retry_stable(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir(); second.mkdir()
    command = str(uuid4())
    for root in (first, second):
        _apply(root, "p", command, "frame", {"frameId": "f_one", "prompt": "new"}, None, snapshot)
        assert json.loads((root / "frames/prompts/f_one_image.json").read_text())["prompt"] == "new"
        _apply(root, "p", command, "expand", {"frameId": "f_one", "direction": "before"}, None, snapshot)
    assert (first / "logs/ui_timeline_overrides.json").read_bytes() == (second / "logs/ui_timeline_overrides.json").read_bytes()


def test_expansions_with_shared_uuid_prefix_have_distinct_identities(tmp_path):
    commands = ["12345678-1111-4111-8111-111111111111", "12345678-2222-4222-8222-222222222222"]
    for command in commands:
        _apply(tmp_path, "p", command, "expand", {"frameId": "f_one", "direction": "after"}, None, snapshot)
    frames = json.loads((tmp_path / "logs/ui_timeline_overrides.json").read_text())["expandedFrames"]
    assert len({row["id"] for row in frames}) == 2


def test_upload_clone_preserves_paid_facts_and_changes_exact_production_pointer(tmp_path):
    (tmp_path / "graph").mkdir()
    original = {"schema": "morpheus.production_state/v1", "revision": 8,
        "artifacts": {"f_one": {"image_artifact_id": "old.png", "provider_request_id": "purchased", "charged_credits": 7}}, "meta": {"retain": True}}
    (tmp_path / "graph/production_state.json").write_text(json.dumps(original))
    image = io.BytesIO()
    Image.new("RGB", (2, 2)).save(image, "PNG")
    _apply(tmp_path, "p", str(uuid4()), "upload", {"frameId": "f_one", "filename": "new.png"}, image.getvalue(), snapshot)
    state = json.loads((tmp_path / "graph/production_state.json").read_text())
    assert state["artifacts"]["f_one"]["provider_request_id"] == "purchased"
    assert state["artifacts"]["f_one"]["charged_credits"] == 7 and state["revision"] == 9
    assert state["artifacts"]["f_one"]["image_artifact_id"] == "frames/composed/f_one_gen.png"


class Persistence:
    def __init__(self, expected):
        self.expected = copy.deepcopy(expected)
        self.records = []
        self.assets = []
        self.snapshot_reads = 0
        self.downloads = 0
        self.published = []
    async def select_rows(self, *_args, **_kwargs):
        return copy.deepcopy(self.records)
    async def list_project_assets(self, _pid):
        return copy.deepcopy(self.assets)
    def _headers(self, value):
        return value
    async def download_storage_object(self, *_args):
        self.downloads += 1
        return b"wrong"
    async def _request(self, _method, path, **kwargs):
        assert path.endswith("morpheuswire_human_edit_snapshot")
        self.snapshot_reads += 1
        p = self.expected["publication"]
        data = {"approvalRevision": self.expected["approvalRevision"], "sourceAssets": self.expected["sourceAssets"],
            "sourceContext": self.expected["sourceContext"], "nativeRun": p["nativeRun"],
            "publications": [{k: p[k] for k in ("publicationId", "inputRevision", "outputRevision", "reviewAssets")}]}
        return SimpleNamespace(json=lambda: copy.deepcopy(data))


@pytest.mark.parametrize("lost_ack", [False, True])
def test_publisher_recovers_original_envelope_without_rebase_or_restaging(monkeypatch, lost_ack):
    import web.checkpoint_edit_publication as module
    expected = authority()
    store = Persistence(expected)
    owner = str(uuid4())
    command = str(uuid4())
    events = []
    async def stage(_store, **kwargs):
        events.append("stage")
        return {"logicalPath": kwargs["logical_path"], "sha256": hashlib.sha256(kwargs["content"]).hexdigest()}
    async def publish(_store, **kwargs):
        events.append("publish")
        store.published.append(copy.deepcopy(kwargs))
        envelope = dict(revision=kwargs["expected_approval_revision"], publication=kwargs["expected_publication"],
            source_assets=kwargs["expected_source_assets"], source_context=kwargs["expected_source_context"], changes=kwargs["changes"])
        store.records = [dict(action="human_edit", actor_user_id=owner, evidence=envelope)]
        if lost_ack and len(store.published) == 1:
            raise HTTPException(503, {"code": "fixture_lost_ack"})
        return {"replayed": len(store.published) > 1}
    async def refresh(_pid):
        events.append("refresh")
        return dict(timelineFrames=[dict(id="f_one", prompt="new")])
    monkeypatch.setattr(module, "stage_reviewed_asset", stage)
    monkeypatch.setattr(module, "publish_human_edit", publish)
    publisher = CheckpointEditPublisher(store, owner,
        lambda rel: dict(asset_kind="fixture", bucket="fixture", content_type="application/json"), refresh, snapshot)
    request = dict(project_id="p", command_id=command, operation="frame", payload={"frameId": "f_one", "prompt": "new"}, expected_authority=expected)
    if lost_ack:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(publisher.publish(**request))
        assert exc.value.status_code == 503 and "refresh" not in events
        first = None
    else:
        first = asyncio.run(publisher.publish(**request))
    stages = events.count("stage")
    # Server authority has advanced after acceptance. Exact retry must still
    # consume the immutable original command rather than recapture authority.
    store.expected["approvalRevision"] += 1
    second = asyncio.run(publisher.publish(**request))
    assert (first is None or first["receipt"]["replayed"] is False) and second["receipt"]["replayed"] is True
    assert store.published[0] == store.published[1]
    assert store.snapshot_reads == 1 and events.count("stage") == stages
    assert events[-2:] == ["publish", "refresh"]
    with pytest.raises(HTTPException) as exc:
        asyncio.run(publisher.publish(**{**request, "payload": {"frameId": "f_one", "prompt": "different"}}))
    assert exc.value.detail["code"] == "human_edit_command_identity_conflict"
    assert len(store.published) == 2


def test_stale_authority_and_unregistered_paths_fail_before_stage_or_refresh(monkeypatch):
    import web.checkpoint_edit_publication as module
    expected = authority()
    store = Persistence(expected)
    events = []
    async def forbidden(*_args, **_kwargs):
        events.append("forbidden")
        raise AssertionError("stage/publish/refresh must not run")
    monkeypatch.setattr(module, "stage_reviewed_asset", forbidden)
    monkeypatch.setattr(module, "publish_human_edit", forbidden)
    publisher = CheckpointEditPublisher(store, str(uuid4()), lambda _: None, forbidden, snapshot)
    request = dict(project_id="p", command_id=str(uuid4()), operation="frame", payload={"frameId": "f_one", "prompt": "new"}, expected_authority=expected)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(publisher.publish(**request))
    assert exc.value.detail["code"] == "human_edit_path_unregistered"
    store.expected["approvalRevision"] += 1
    with pytest.raises(HTTPException) as exc:
        asyncio.run(publisher.publish(**request))
    assert exc.value.detail["code"] == "human_edit_observed_authority_stale"
    assert events == [] and store.downloads == 0


def test_batch_publishes_once_and_obsolete_replay_refreshes_without_restaging(monkeypatch):
    import web.checkpoint_edit_publication as module
    expected, owner, command = authority(), str(uuid4()), str(uuid4())
    store = Persistence(expected)
    events, staged = [], {}
    def two_frames(pid, root):
        return {"timelineFrames": [{"id": "f_one", "duration": 5}, {"id": "f_two", "duration": 5}]}
    async def stage(_store, **kwargs):
        events.append("stage")
        staged[kwargs["logical_path"]] = json.loads(kwargs["content"])
        return {"logicalPath": kwargs["logical_path"]}
    async def publish(_store, **kwargs):
        events.append("publish")
        store.published.append(copy.deepcopy(kwargs))
        store.records = [{"action": "human_edit", "actor_user_id": owner, "evidence": {
            "revision": kwargs["expected_approval_revision"], "publication": kwargs["expected_publication"],
            "source_assets": kwargs["expected_source_assets"], "source_context": kwargs["expected_source_context"], "changes": kwargs["changes"]}}]
        return {"replayed": len(store.published) > 1, "pointersCurrent": len(store.published) == 1}
    async def refresh(_pid):
        events.append("refresh")
        return {"timelineFrames": [{"id": "f_one", "duration": 4}, {"id": "f_two", "duration": 6}]}
    monkeypatch.setattr(module, "stage_reviewed_asset", stage)
    monkeypatch.setattr(module, "publish_human_edit", publish)
    publisher = CheckpointEditPublisher(store, owner,
        lambda _: {"asset_kind": "fixture", "bucket": "fixture", "content_type": "application/json"}, refresh, two_frames)
    request = {"project_id": "p", "command_id": command, "operation": "frame_batch", "expected_authority": expected,
        "payload": {"frames": [{"frameId": "f_one", "duration": 4}, {"frameId": "f_two", "duration": 6}]}}
    result = asyncio.run(publisher.publish(**request))
    assert [f["duration"] for f in result["value"]] == [4, 6]
    assert events.count("publish") == 1 and len(store.published[0]["changes"]) == len(staged)
    assert staged["video/prompts/f_one_video.json"]["duration"] == 4
    assert staged["video/prompts/f_two_video.json"]["duration"] == 6
    before = events.count("stage")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(publisher.publish(**request))
    assert exc.value.status_code == 409 and exc.value.detail == {"code": "human_edit_replayed_obsolete",
        "receipt": {"replayed": True, "pointersCurrent": False}}
    assert events[-2:] == ["publish", "refresh"] and events.count("stage") == before
    assert store.published[0] == store.published[1]


@pytest.mark.parametrize("corrupt", [False, True])
def test_indexed_media_without_storage_hint_is_verified_for_real_readiness_resolver(monkeypatch, corrupt):
    import web.checkpoint_edit_publication as module
    from web.workspace_media import _resolve_frame_image_rel
    expected = authority()
    store = Persistence(expected)
    media = b"verified original image"
    rel = "frames/composed/f_one_gen.png"
    store.assets = [dict(id=str(uuid4()), logical_path=rel, storage_bucket="fixture", storage_object_path="immutable/image",
        byte_size=len(media), checksum_sha256=hashlib.sha256(media).hexdigest())]
    downloads, publications = [], []
    async def download(bucket, path):
        downloads.append((bucket, path))
        return b"forged" if corrupt else media
    store.download_storage_object = download
    def real_readiness(pid, root):
        # Use the exact production resolver with no storage object hint.
        ready = _resolve_frame_image_rel(root, "f_one", rel, storage_object_path=None)
        return dict(timelineFrames=[dict(id="f_one", imagePath=rel,
            imageUrl=f"/api/project/file/{ready}" if ready else None,
            status="complete" if ready else "pending")],
            beatFrameSets=[dict(beatId="beat_one", frameIds=["f_one"])])
    async def stage(_store, **kwargs):
        return dict(logicalPath=kwargs["logical_path"])
    async def publish(_store, **kwargs):
        publications.append(kwargs)
        return {"accepted": True}
    async def refresh(_pid):
        assert publications
        return {"beatFrameSets": [dict(beatId="beat_one", heroFrameId="f_one")]}
    monkeypatch.setattr(module, "stage_reviewed_asset", stage)
    monkeypatch.setattr(module, "publish_human_edit", publish)
    publisher = CheckpointEditPublisher(store, str(uuid4()),
        lambda _: dict(asset_kind="fixture", bucket="fixture", content_type="application/json"), refresh, real_readiness)
    request = dict(project_id="p", command_id=str(uuid4()), operation="hero",
        payload={"beatId": "beat_one", "frameId": "f_one"}, expected_authority=expected)
    if corrupt:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(publisher.publish(**request))
        assert exc.value.detail["code"] == "human_edit_indexed_bytes_mismatch"
        assert publications == []
    else:
        result = asyncio.run(publisher.publish(**request))
        assert result["value"]["heroFrameId"] == "f_one"
        assert [change["logicalPath"] for change in publications[0]["changes"]] == ["logs/ui_timeline_overrides.json"]
    assert downloads == [("fixture", "immutable/image")]


@pytest.mark.parametrize("operation", ["hero", "expand"])
def test_actual_workspace_snapshot_selected_indexed_media_has_no_storage_hint(monkeypatch, operation):
    import web.checkpoint_edit_publication as module
    expected = authority()
    store = Persistence(expected)
    frame_id = "frame_scene_0001_0001"
    rel = "frames/composed/translated_frame_scene_0001_0001_gen.png"
    graph = {"schema": "storyatom.graph/v1.5", "nodes": [
        {"cid": frame_id, "fields": {"delivery_order": 1, "composition": "shore at dawn"}},
        {"cid": "image_" + frame_id, "fields": {"of": frame_id, "prompt": "shore at dawn"}}]}
    production = {"schema": "morpheus.production_state/v1", "revision": 1,
        "artifacts": {frame_id: {"kind": "image", "status": "complete", "image_artifact_id": rel}}, "meta": {}}
    picture = io.BytesIO()
    Image.new("RGB", (2, 2)).save(picture, "PNG")
    content = {"story_atom/sw/graph/project_graph.json": json.dumps(graph).encode(),
        "graph/production_state.json": json.dumps(production).encode(), rel: picture.getvalue()}
    store.assets = [dict(id=str(uuid4()), logical_path=path, storage_bucket="fixture", storage_object_path=path,
        byte_size=len(data), checksum_sha256=hashlib.sha256(data).hexdigest()) for path, data in content.items()]
    async def download(_bucket, path):
        return content[path]
    store.download_storage_object = download
    stages = {}
    async def stage(_store, **kwargs):
        stages[kwargs["logical_path"]] = kwargs["content"]
        return {"logicalPath": kwargs["logical_path"]}
    async def publish(_store, **kwargs):
        return {"accepted": True}
    command_id = str(uuid4())
    new_id = frame_id + "_after_" + command_id.replace("-", "")
    async def refresh(_pid):
        return dict(beatFrameSets=[dict(beatId="legacy_beat_unknown_01", selectedFrameId=frame_id)],
            timelineFrames=[dict(id=new_id, imageUrl="/api/project/file/" + rel)])
    monkeypatch.setattr(module, "stage_reviewed_asset", stage)
    monkeypatch.setattr(module, "publish_human_edit", publish)
    # Keep the real build_workspace_snapshot default, including real sockets,
    # production-state reads, frame readiness and hero/expanded projection.
    publisher = CheckpointEditPublisher(store, str(uuid4()),
        lambda _: dict(asset_kind="fixture", bucket="fixture", content_type="application/json"), refresh)
    payload = dict(frameId=frame_id, beatId="legacy_beat_unknown_01") if operation == "hero" else dict(frameId=frame_id, direction="after")
    result = asyncio.run(publisher.publish(project_id="p", command_id=command_id, operation=operation,
        payload=payload, expected_authority=expected))
    assert result["receipt"]["accepted"] is True
    assert list(stages) == ["logs/ui_timeline_overrides.json"]
    overrides = json.loads(stages["logs/ui_timeline_overrides.json"])
    if operation == "hero":
        assert overrides["heroFrameByBeat"] == {"legacy_beat_unknown_01": frame_id}
    else:
        assert overrides["expandedFrames"][0]["id"] == new_id
        assert overrides["expandedFrames"][0]["imageRel"] == rel


def test_deep_indexed_json_hydration_and_disposable_cleanup_on_windows(monkeypatch):
    import web.checkpoint_edit_publication as module
    from core.windows_path import path_for_io
    expected = authority()
    store = Persistence(expected)
    rel = "story_atom/sw/" + "/".join(["deep_" + "x" * 85] * 3) + "/observed.json"
    data = b'{"verified":"deep"}'
    store.assets = [dict(id=str(uuid4()), logical_path=rel, storage_bucket="fixture", storage_object_path="deep",
        byte_size=len(data), checksum_sha256=hashlib.sha256(data).hexdigest())]
    async def download(*_args):
        return data
    store.download_storage_object = download
    observed_roots = []
    def read_deep(pid, root):
        target = root / rel
        assert len(str(target)) > 260
        assert path_for_io(target).read_bytes() == data
        observed_roots.append(root)
        return snapshot(pid, root)
    async def stage(_store, **kwargs):
        return {"logicalPath": kwargs["logical_path"]}
    async def publish(_store, **kwargs):
        assert rel not in [x["logicalPath"] for x in kwargs["changes"]]
        return {"accepted": True}
    async def refresh(_pid):
        return {"timelineFrames": [dict(id="f_one", prompt="new")]}
    monkeypatch.setattr(module, "stage_reviewed_asset", stage)
    monkeypatch.setattr(module, "publish_human_edit", publish)
    publisher = CheckpointEditPublisher(store, str(uuid4()),
        lambda _: dict(asset_kind="fixture", bucket="fixture", content_type="application/json"), refresh, read_deep)
    asyncio.run(publisher.publish(project_id="p", command_id=str(uuid4()), operation="frame",
        payload={"frameId": "f_one", "prompt": "new"}, expected_authority=expected))
    assert observed_roots and all(not path_for_io(root).exists() for root in observed_roots)


@pytest.mark.parametrize("logical_path", ["../outside.json", "C:/outside.json", "logs/NUL.json", "logs/name. /bad.json"])
def test_clone_index_paths_cannot_escape_or_alias_windows_files(tmp_path, logical_path):
    from web.checkpoint_edit_publication import _path
    with pytest.raises(HTTPException) as exc:
        _path(tmp_path, logical_path)
    assert exc.value.detail["code"] == "human_edit_index_identity_invalid"
