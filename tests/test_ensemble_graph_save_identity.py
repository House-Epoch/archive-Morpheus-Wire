"""Regression: _save_graph must not detach live graph node references.

`_save_graph` used to rebind `self.graph` to a freshly validated object tree.
Render loops hold direct references to child nodes (props, frames, locations)
and stamp artifact ids onto them as each item finishes, while
`_publish_live_media` calls `_save_graph` once per item. The rebind therefore
orphaned every held reference after the FIRST item, so items 2..N stamped a
detached tree that was never serialized again.

Observed live on railway-dev 2026-07-24: a project had 1 of 2 props stamped and
1 of 114 frames stamped while all 114 frame images sat in Supabase Storage. The
gate facts in web/workspace_progress_v5.py are all-must-pass conjunctions, so a
single lost stamp wedges the project at `generating_references` /
`generating_frames` forever -- and the pipeline job still reported
status=complete with failedCount=0.

These tests fail on the pre-fix runner and pass after it.
"""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.ensemble.runner import EnsemblePipeline

from tests.test_ensemble_pipeline_v31 import FakeClient, _project


def _built_pipeline(tmp_path: Path) -> EnsemblePipeline:
    project, document_id = _project(tmp_path)
    pipeline = EnsemblePipeline(project, client=FakeClient(document_id), model="grok-4.3")
    pipeline.run(through_phase=3, auto_approve=True, approval_actor="test")
    return pipeline


def test_save_graph_keeps_live_node_identity(tmp_path: Path) -> None:
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    assert graph.props, "fixture must have at least one prop to exercise identity"

    held_graph = graph
    held_prop = graph.props[0]

    pipeline._save_graph()

    assert pipeline._graph() is held_graph, "_save_graph rebound the live graph"
    assert pipeline._graph().props[0] is held_prop, "_save_graph detached child nodes"


def test_stamp_written_after_a_save_still_reaches_disk(tmp_path: Path) -> None:
    """The exact shape of the live bug: stamp -> save -> stamp -> save."""
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    prop = graph.props[0]
    assert prop.states, "fixture prop must carry a base state"

    # First save mimics the publish that follows item #1 in a render loop.
    pipeline._save_graph()

    # Item #2 stamps the node reference the loop is still holding.
    prop.states[0].reference_artifact_ids.append("props/generated/second_item.png")
    pipeline._save_graph()

    on_disk = json.loads(Path(pipeline.graph_path).read_text(encoding="utf-8"))
    stamped = on_disk["props"][0]["states"][0]["reference_artifact_ids"]
    assert "props/generated/second_item.png" in stamped, (
        "a stamp applied after an earlier _save_graph was lost -- node references "
        "held by the render loop were detached"
    )


def test_every_item_in_a_multi_stamp_loop_survives(tmp_path: Path) -> None:
    """Generalized: N stamps interleaved with N saves must all persist.

    Guards the 'exactly one item survives' signature directly. The shared
    fixture carries a single prop, and N=1 is precisely the case the detach bug
    does NOT break -- which is why the existing media-runtime tests never caught
    it. So this test explicitly grows the graph to three props first.
    """
    pipeline = _built_pipeline(tmp_path)
    graph = pipeline._graph()
    assert graph.props and graph.props[0].states, "fixture must carry a stateful prop"

    while len(graph.props) < 3:
        clone = graph.props[0].model_copy(deep=True)
        clone.prop_id = f"{graph.props[0].prop_id}_clone_{len(graph.props)}"
        clone.states[0].reference_artifact_ids = []
        graph.props.append(clone)

    # Hold the node references exactly as a render loop does, then stamp and
    # publish one item at a time.
    carriers = list(graph.props)
    for index, prop in enumerate(carriers):
        prop.states[0].reference_artifact_ids.append(f"props/generated/item_{index}.png")
        pipeline._save_graph()

    on_disk = json.loads(Path(pipeline.graph_path).read_text(encoding="utf-8"))
    assert len(on_disk["props"]) == len(carriers)
    for index, prop in enumerate(on_disk["props"]):
        assert f"props/generated/item_{index}.png" in prop["states"][0][
            "reference_artifact_ids"
        ], f"prop #{index} stamp was lost -- only the first survived"
