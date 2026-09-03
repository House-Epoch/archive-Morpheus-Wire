from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from web.routes.graph import GraphRouteDependencies, create_graph_router


def _client_for(
    project_dir: Path,
    *,
    nodes: dict[tuple[str, str], dict[str, Any]] | None = None,
    frame_contexts: dict[str, dict[str, Any]] | None = None,
    patched: list[tuple[str, str, dict[str, Any], str]] | None = None,
    side_effects: list[tuple[str, str | None]] | None = None,
) -> TestClient:
    node_map = nodes or {("cast", "cast_nova"): {"cast_id": "cast_nova", "name": "Nova"}}
    context_map = frame_contexts or {"f_001": {"frameId": "f_001", "prompt": "Look up."}}

    def graph_collection_name(node_type: str) -> str:
        if node_type == "bad":
            raise ValueError("bad node type")
        return f"{node_type}s"

    def get_graph_node(_project_dir: Path, node_type: str, node_id: str) -> dict[str, Any] | None:
        return node_map.get((node_type, node_id))

    def build_frame_context(_project_dir: Path, frame_id: str) -> dict[str, Any] | None:
        return context_map.get(frame_id)

    def patch_graph_node(
        _project_dir: Path,
        node_type: str,
        node_id: str,
        updates: dict[str, Any],
        *,
        modified_by: str,
    ) -> None:
        if patched is not None:
            patched.append((node_type, node_id, updates, modified_by))

    async def sync_context_review() -> None:
        if side_effects is not None:
            side_effects.append(("context", None))

    async def sync_story_atom_graph_edit(_project_dir: Path) -> None:
        if side_effects is not None:
            side_effects.append(("graph", None))

    async def ensure_pipeline_catchup(project_id: str) -> None:
        if side_effects is not None:
            side_effects.append(("catchup", project_id))

    async def workspace_snapshot(project_id: str) -> dict[str, Any]:
        return {"projectId": project_id, "workspace": True}

    app = FastAPI()
    app.include_router(
        create_graph_router(
            GraphRouteDependencies(
                assert_project=lambda _project_id: project_dir,
                graph_collection_name=graph_collection_name,
                get_graph_node=get_graph_node,
                build_frame_context=build_frame_context,
                patch_graph_node=patch_graph_node,
                sync_story_atom_graph_edit=sync_story_atom_graph_edit,
                sync_context_review_if_needed=sync_context_review,
                ensure_pipeline_catchup=ensure_pipeline_catchup,
                workspace_snapshot=workspace_snapshot,
            )
        )
    )
    return TestClient(app)


def test_graph_node_and_frame_context_reads(tmp_path: Path) -> None:
    client = _client_for(tmp_path / "project-a")

    node_response = client.get("/api/projects/project-a/graph/cast/cast_nova")
    context_response = client.get("/api/projects/project-a/graph/frame/f_001/context")

    assert node_response.status_code == 200
    assert node_response.json() == {"cast_id": "cast_nova", "name": "Nova"}
    assert context_response.status_code == 200
    assert context_response.json() == {"frameId": "f_001", "prompt": "Look up."}


def test_graph_reads_return_http_errors(tmp_path: Path) -> None:
    client = _client_for(tmp_path / "project-a", nodes={}, frame_contexts={})

    bad_type_response = client.get("/api/projects/project-a/graph/bad/node-1")
    missing_node_response = client.get("/api/projects/project-a/graph/cast/missing")
    missing_context_response = client.get("/api/projects/project-a/graph/frame/missing/context")

    assert bad_type_response.status_code == 400
    assert bad_type_response.json()["detail"] == "bad node type"
    assert missing_node_response.status_code == 404
    assert missing_node_response.json()["detail"] == "cast:missing not found"
    assert missing_context_response.status_code == 404
    assert missing_context_response.json()["detail"] == "frame:missing not found"


def test_graph_patch_syncs_entity_context_and_returns_workspace(tmp_path: Path) -> None:
    patched: list[tuple[str, str, dict[str, Any], str]] = []
    side_effects: list[tuple[str, str | None]] = []

    response = _client_for(
        tmp_path / "project-a",
        patched=patched,
        side_effects=side_effects,
    ).patch(
        "/api/projects/project-a/graph/cast/cast_nova",
        json={"updates": {"name": "Nova Prime"}},
    )

    assert response.status_code == 200
    assert response.json() == {"projectId": "project-a", "workspace": True}
    assert patched == [("cast", "cast_nova", {"name": "Nova Prime"}, "ui")]
    assert side_effects == [
        ("graph", None),
        ("context", None),
        ("catchup", "project-a"),
    ]


def test_graph_patch_skips_context_sync_for_non_entity_nodes(tmp_path: Path) -> None:
    side_effects: list[tuple[str, str | None]] = []

    response = _client_for(tmp_path / "project-a", side_effects=side_effects).patch(
        "/api/projects/project-a/graph/frame/f_001",
        json={"updates": {"prompt": "Look up."}},
    )

    assert response.status_code == 200
    assert side_effects == [("graph", None), ("catchup", "project-a")]
