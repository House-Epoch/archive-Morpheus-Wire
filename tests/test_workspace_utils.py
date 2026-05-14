from __future__ import annotations

import web.workspace_api as workspace_api
import web.workspace_utils as workspace_utils


def test_safe_number_helpers_preserve_workspace_api_surface() -> None:
    assert workspace_utils._safe_int("12.8", 0) == 12
    assert workspace_utils._safe_int("nope", 7) == 7
    assert workspace_utils._safe_float("3.5", 0.0) == 3.5
    assert workspace_utils._safe_float("nope", 2.25) == 2.25
    assert workspace_api._safe_int is workspace_utils._safe_int
    assert workspace_api._safe_float is workspace_utils._safe_float


def test_graph_registry_filters_to_dict_nodes() -> None:
    graph = {
        "frames": {
            1: {"frame_id": "f_001"},
            "bad": "not-a-node",
        },
    }

    assert workspace_utils._graph_registry(graph, "frames") == {"1": {"frame_id": "f_001"}}
    assert workspace_utils._graph_registry({"frames": []}, "frames") == {}
    assert workspace_api._graph_registry is workspace_utils._graph_registry


def test_sentence_limited_summary_keeps_first_two_sentences() -> None:
    assert workspace_utils._sentence_limited_summary("One. Two.", "Three.") == "One. Two."
    assert workspace_utils._sentence_limited_summary("", None) == ""
    assert workspace_api._sentence_limited_summary is workspace_utils._sentence_limited_summary
