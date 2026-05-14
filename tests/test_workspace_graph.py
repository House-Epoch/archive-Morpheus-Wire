from __future__ import annotations

from pathlib import Path

import pytest

import web.workspace_api as workspace_api
import web.workspace_graph as workspace_graph


def test_graph_file_helpers_round_trip_and_lookup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sync_calls: list[tuple[Path, dict[str, object]]] = []
    monkeypatch.setattr(
        workspace_graph,
        "sync_graph_snapshot_to_local",
        lambda project_dir, **kwargs: sync_calls.append((project_dir, kwargs)),
    )

    graph = {
        "cast": {
            "cast_nova": {
                "cast_id": "cast_nova",
                "name": "Nova",
            },
        },
        "props": {
            "prop_signal": "not-a-node",
        },
    }
    workspace_graph.save_graph(tmp_path, graph)

    assert workspace_graph.graph_path(tmp_path) == tmp_path / "graph" / "narrative_graph.json"
    assert workspace_graph.graph_collection_name("locations") == "locations"
    assert workspace_graph.load_graph(tmp_path) == graph
    assert sync_calls == [(tmp_path, {})]
    assert workspace_graph.get_graph_node(tmp_path, "cast", "cast_nova") == graph["cast"]["cast_nova"]
    assert workspace_graph.get_graph_node(tmp_path, "prop", "prop_signal") is None

    with pytest.raises(ValueError, match="Unsupported graph node type"):
        workspace_graph.graph_collection_name("unknown")


def test_review_entity_changes_deduplicate_actions_and_clear(tmp_path: Path) -> None:
    workspace_graph.record_review_entity_change(tmp_path, "cast", "cast_nova", action="created")
    workspace_graph.record_review_entity_change(tmp_path, "cast", "cast_nova", action="created")
    workspace_graph.record_review_entity_change(
        tmp_path,
        "cast",
        "cast_nova",
        action="image_updated",
        image_path="cast/composites/cast_nova_ref.png",
    )
    workspace_graph.record_review_entity_change(tmp_path, "frame", "f_001", action="ignored")

    changes = workspace_graph.load_review_entity_changes(tmp_path)
    assert len(changes) == 1
    assert changes[0]["nodeType"] == "cast"
    assert changes[0]["nodeId"] == "cast_nova"
    assert changes[0]["actions"] == ["created", "image_updated"]
    assert changes[0]["imagePath"] == "cast/composites/cast_nova_ref.png"
    assert changes[0]["updatedAt"]

    workspace_graph.clear_review_entity_changes(tmp_path)

    assert workspace_graph.load_review_entity_changes(tmp_path) == []


def test_workspace_api_reexports_workspace_graph_helpers() -> None:
    assert workspace_api.load_graph is workspace_graph.load_graph
    assert workspace_api.get_graph_node is workspace_graph.get_graph_node
    assert workspace_api.patch_graph_node is workspace_graph.patch_graph_node
    assert workspace_api.create_graph_node is workspace_graph.create_graph_node
    assert workspace_api.delete_graph_node is workspace_graph.delete_graph_node
    assert workspace_api.attach_entity_image is workspace_graph.attach_entity_image
