"""MapCog client HTTP unit tests (mock transport — no network)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from pipeline.spatial.mapcog_client import (
    MapCogClient,
    MapCogError,
    MapCogUnavailable,
    project_token_for,
)
from pipeline.spatial.world_export import build_world_build_request, run_world_build
from pipeline.spatial.scope_export import build_scope_scene_request
from pipeline.graph.claim_builder import build_graph_from_claims
from pathlib import Path


FIXTURES = Path(__file__).resolve().parent / "fixtures" / "claims"


def _graph():
    bible = json.loads((FIXTURES / "canned_bible.json").read_text(encoding="utf-8"))
    story = json.loads((FIXTURES / "canned_story.json").read_text(encoding="utf-8"))
    return build_graph_from_claims(bible, story, project_id="mw_test")


def test_project_token_prefix() -> None:
    assert project_token_for("abc") == "mw_abc"
    assert project_token_for("mw_abc") == "mw_abc"


def test_client_worlds_build_via_transport() -> None:
    def transport(method, url, headers, body, timeout):
        assert method == "POST"
        assert url.endswith("/v1/worlds/build")
        assert headers.get("Authorization", "").startswith("Bearer ")
        assert headers.get("X-MorpheusWire-Project-Id") == "proj1"
        payload = json.loads(body.decode("utf-8"))
        assert payload["project_token"].startswith("mw_")
        return 200, json.dumps(
            {
                "ok": True,
                "project_token": payload["project_token"],
                "world_version": 7,
                "world_url": "worlds/mw_x?v=7",
                "construct_ref_map": {"loc_harbor_customs_desk": "node://desk"},
                "unmapped_location_ids": [],
            }
        )

    client = MapCogClient(
        base_url="https://mapcog.example",
        token="secret",
        project_id="proj1",
        run_id="run1",
        transport=transport,
    )
    g = _graph()
    body = build_world_build_request(g, project_token="mw_proj1", run_id="run1")
    resp = client.worlds_build(body)
    assert resp["world_version"] == 7
    assert "loc_harbor_customs_desk" in resp["construct_ref_map"]


def test_client_401_raises() -> None:
    def transport(method, url, headers, body, timeout):
        return 401, json.dumps({"ok": False, "code": "UNAUTHORIZED", "message": "bad token"})

    client = MapCogClient(base_url="https://mapcog.example", token="x", transport=transport)
    with pytest.raises(MapCogError) as ei:
        client.scope_scene({"project_token": "mw_x", "scene_id": "s1"})
    assert ei.value.status_code == 401


def test_client_5xx_unavailable() -> None:
    def transport(method, url, headers, body, timeout):
        return 503, json.dumps({"ok": False, "code": "INTERNAL_ERROR", "message": "down"})

    client = MapCogClient(base_url="https://mapcog.example", token="x", transport=transport)
    with pytest.raises(MapCogUnavailable):
        client.acts_place({"project_token": "mw_x", "beats": []})


def test_run_world_build_uses_live_when_transport_ok(tmp_path, monkeypatch) -> None:
    g = _graph()
    calls: list[str] = []

    def transport(method, url, headers, body, timeout):
        calls.append(url)
        if url.endswith("/health"):
            return 200, json.dumps({"status": "ok", "service": "mapcog-spatial", "version": "1"})
        if "/v1/worlds/build" in url:
            payload = json.loads(body.decode("utf-8"))
            return 200, json.dumps(
                {
                    "ok": True,
                    "project_token": payload["project_token"],
                    "world_version": 3,
                    "world_url": "worlds/mw?v=3",
                    "construct_ref_map": {
                        "loc_harbor_customs_desk": "node://a",
                        "loc_harbor_quay": "node://b",
                    },
                    "unmapped_location_ids": [],
                }
            )
        return 404, "{}"

    monkeypatch.setenv("MORPHEUSWIRE_MAPCOG_URL", "https://mapcog.example")
    monkeypatch.setenv("MORPHEUSWIRE_MAPCOG_TOKEN", "tok")
    # Patch MapCogClient used inside run_world_build
    from pipeline.spatial import mapcog_client as mc

    real_client = mc.MapCogClient

    def factory(*args, **kwargs):
        c = real_client(*args, **kwargs)
        c.transport = transport
        c.base_url = "https://mapcog.example"
        c.token = "tok"
        return c

    monkeypatch.setattr(mc, "MapCogClient", factory)
    monkeypatch.setattr(mc, "probe_health", lambda **kw: factory().health())

    result = run_world_build(tmp_path, g, force_mock=False, run_id="t1")
    assert result["mock"] is False
    assert result["pin"]["world_version"] == 3
    assert result["response"]["source"] == "mapcog_live"
    assert any("/v1/worlds/build" in u for u in calls)


def test_scope_export_shape() -> None:
    g = _graph()
    body = build_scope_scene_request(g, "beat_001", project_id="p1", run_id="r1")
    assert body["scene_id"] == "beat_001"
    assert body["project_token"] == "mw_p1"
    assert body["mode"] == "draft"
    assert isinstance(body["locations"], list)
    assert isinstance(body["beats"], list)
