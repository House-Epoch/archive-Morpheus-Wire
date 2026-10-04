from __future__ import annotations

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.checkpoint_edit_runtime import checkpoint_actor_middleware
from web.gateway_write_leases import _write_leases, upsert_write_lease


def observed():
    return {"approvalRevision": 4, "publication": {"publicationId": str(uuid4()),
        "inputRevision": "input", "outputRevision": "output", "reviewAssets": [],
        "affectedPublications": [], "nativeRun": None}, "sourceAssets": [], "sourceContext": {}}


def edit_headers():
    return {"X-Morpheus-Command-Id": str(uuid4()), "X-Morpheus-Edit-Authority": json.dumps(observed())}


@pytest.fixture
def gateway_bridge(monkeypatch, tmp_path):
    from web import gateway_app
    from web.routes.media_tools import register_media_tools_routes
    owner = str(uuid4())
    calls = []
    async def auth(_):
        return {"id": owner, "email": "owner@example.invalid"}
    async def resolve(actor, project):
        assert actor == owner and project == "p"
        calls.append("owner")
        return tmp_path
    async def publish(**kwargs):
        calls.append(kwargs)
        return {"value": {"imageUrl": "/accepted.png"}, "receipt": {"accepted": True}}
    async def paired(**kwargs):
        calls.append(kwargs)
        return {"workspace": {"timelineFrames": []}, "authority": {"ownerUserId": owner}}
    monkeypatch.setattr(gateway_app, "require_authenticated_user", auth)
    monkeypatch.setattr(gateway_app, "resolve_authorized_project_dir", resolve)
    app = FastAPI()
    register_media_tools_routes(app, checkpoint_edits=SimpleNamespace(publish=publish, paired_workspace=paired))
    _write_leases.clear()
    yield TestClient(app), owner, calls, tmp_path
    _write_leases.clear()


def test_bridge_upload_requires_observed_authority_before_owner_resolution(gateway_bridge):
    client, _, calls, root = gateway_bridge
    response = client.post("/bridge/projects/p/frames/f/upload", files={"image": ("f.png", b"bytes")})
    assert response.status_code == 428 and calls == [] and list(root.iterdir()) == []


def test_bridge_upload_rejects_other_editor_session_before_publication(gateway_bridge):
    client, owner, calls, root = gateway_bridge
    upsert_write_lease("p", owner, "owner@example.invalid", "active-session", claim_if_missing=True)
    response = client.post("/bridge/projects/p/frames/f/upload",
        headers={**edit_headers(), "X-Morpheuswire-Session-Id": "lost-session"},
        files={"image": ("f.png", b"bytes")})
    assert response.status_code == 409 and response.json()["error"] == "write_lease_held"
    assert response.json()["lease"]["mine"] is False and calls == ["owner"]
    assert list(root.iterdir()) == []


def test_bridge_upload_uses_exact_owner_command_and_publication(gateway_bridge):
    client, owner, calls, root = gateway_bridge
    headers = edit_headers()
    response = client.post("/bridge/projects/p/frames/f/upload", headers=headers,
        files={"image": ("f.png", b"original", "image/png")})
    assert response.status_code == 200 and response.json()["image_url"] == "/accepted.png"
    forwarded = calls[1]
    assert forwarded["actor_user_id"] == owner and forwarded["project_dir"] == root
    assert forwarded["command_id"] == headers["X-Morpheus-Command-Id"]
    assert forwarded["expected_authority"] == json.loads(headers["X-Morpheus-Edit-Authority"])
    assert forwarded["content"] == b"original" and list(root.iterdir()) == []
    assert "manifest_commit_id" not in response.json()


def test_bridge_pair_returns_workspace_and_owner_authority(gateway_bridge):
    client, owner, calls, _ = gateway_bridge
    response = client.get("/bridge/projects/p/edit-workspace")
    assert response.status_code == 200 and response.json()["authority"]["ownerUserId"] == owner
    assert calls[1]["actor_user_id"] == owner


@pytest.mark.parametrize("path,body", [("frames/f/edit", {"user_prompt": "new"}),
    ("frames/f/regenerate", {}), ("frames/f/revert", {})])
def test_bridge_unbound_mutations_refuse_before_filesystem_provider(gateway_bridge, path, body):
    client, _, calls, root = gateway_bridge
    response = client.post("/bridge/projects/p/" + path, json=body)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "human_edit_paid_execution_binding_required"
    assert calls == [] and list(root.iterdir()) == []


def test_actual_sidecar_route_bindings_require_request_actor_and_forward_exact_envelope(monkeypatch, tmp_path):
    from web import sidecar_app
    owner = str(uuid4())
    calls = []
    class Runtime:
        def __init__(self, persistence):
            self.persistence = persistence
        async def publish(self, **kwargs):
            calls.append(kwargs)
            assert self.persistence() == "fixture-persistence"
            return {"receipt": {"accepted": True}, "value": {"id": "f", "prompt": "accepted"}}
        async def paired_workspace(self, **kwargs):
            calls.append(kwargs)
            return {"workspace": {"timelineFrames": []}, "authority": {"ownerUserId": kwargs["actor_user_id"]}}
    monkeypatch.setattr(sidecar_app, "CheckpointEditRuntime", Runtime)
    monkeypatch.setattr(sidecar_app, "get_assets_persistence", lambda _: "fixture-persistence")
    monkeypatch.setattr(sidecar_app, "current_request_user_ctx", lambda: {"id": owner})
    monkeypatch.setattr(sidecar_app, "_assert_project", lambda _: tmp_path)
    monkeypatch.setattr(sidecar_app, "_current_project_dir", lambda: tmp_path / "p")
    app = FastAPI()
    app.middleware("http")(checkpoint_actor_middleware)
    wanted = {"/api/projects/{project_id}/timeline/{frame_id}", "/api/projects/{project_id}/timeline/edit-authority"}
    app.router.routes.extend(route for route in sidecar_app.app.routes if getattr(route, "path", "") in wanted)
    client = TestClient(app)
    headers = edit_headers()
    assert client.put("/api/projects/p/timeline/f", headers=headers, json={"prompt": "new"}).status_code == 401
    assert client.put("/api/projects/p/timeline/f", headers={**headers,
        "X-Morpheuswire-User-Id": owner, "X-Morpheuswire-Observer": "1"}, json={"prompt": "new"}).status_code == 403
    assert calls == []
    headers["X-Morpheuswire-User-Id"] = owner
    response = client.put("/api/projects/p/timeline/f", headers=headers, json={"prompt": "new"})
    assert response.status_code == 200 and response.json()["prompt"] == "accepted"
    assert calls[0]["actor_user_id"] == owner and calls[0]["expected_authority"] == json.loads(headers["X-Morpheus-Edit-Authority"])
    pair = client.get("/api/projects/p/timeline/edit-authority", headers={"X-Morpheuswire-User-Id": owner})
    assert pair.status_code == 200 and pair.json()["authority"]["ownerUserId"] == owner
    assert list(tmp_path.iterdir()) == []
