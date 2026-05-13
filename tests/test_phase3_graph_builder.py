from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from pipeline.phase3_graph_builder import (
    Phase3GraphBuildContext,
    phase_3a_build_or_resume_graph,
)


class FakeStore:
    def __init__(self, project_dir: Path, *, exists: bool, graph: Any):
        self.graph_path = project_dir / "graph" / "narrative_graph.json"
        self.graph_path.parent.mkdir(parents=True, exist_ok=True)
        if exists:
            self.graph_path.write_text("{}", encoding="utf-8")
        self.graph = graph
        self.saved: list[Any] = []

    def load(self):
        return self.graph

    def save(self, graph):
        self.saved.append(graph)


def populated_graph() -> SimpleNamespace:
    return SimpleNamespace(
        frames={"f_001": object()},
        cast={"cast_a": object()},
        locations={"loc_a": object()},
        props={"prop_a": object()},
        edges={"edge_a": object()},
    )


def empty_graph() -> SimpleNamespace:
    return SimpleNamespace(frames={}, cast={}, locations={}, props={}, edges={})


def build_context(
    tmp_path: Path,
    store: FakeStore,
    *,
    parsed_graph: Any | None = None,
    source_dirty: bool = False,
    media_restored: int = 0,
):
    events: dict[str, Any] = {
        "parse_calls": [],
        "sidecar_calls": [],
        "media_snapshots": [],
        "reference_syncs": [],
        "ok": [],
        "warn": [],
    }
    parsed = parsed_graph if parsed_graph is not None else populated_graph()

    class FakeReferenceCollector:
        def __init__(self, graph, project_dir):
            self.graph = graph
            self.project_dir = project_dir

        def sync_cast_bible(self, *, store, run_id, sequence_id):
            events["reference_syncs"].append(
                {"store": store, "run_id": run_id, "sequence_id": sequence_id}
            )

    def project_node_factory(**kwargs):
        return SimpleNamespace(**kwargs)

    def parse_cc_output(project_dir, project_node):
        events["parse_calls"].append((project_dir, project_node))
        return parsed

    def graph_media_snapshot(graph):
        events["media_snapshots"].append(graph)
        return {"media": "snapshot"}

    def text_sources_newer_than_graph(project_dir):
        source_path = project_dir / "creative_output" / "creative_output.md"
        return source_dirty, source_path, 120.0, 100.0

    context = Phase3GraphBuildContext(
        graph_store_factory=lambda project_dir: store,
        project_node_factory=project_node_factory,
        parse_cc_output=parse_cc_output,
        reference_collector_factory=FakeReferenceCollector,
        dirty_pipeline_phases=lambda project_dir: [],
        text_sources_newer_than_graph=text_sources_newer_than_graph,
        resumed_graph_missing_world_lock=lambda project_dir, graph: 0,
        read_onboarding_config=lambda project_dir: {
            "projectId": "project_1",
            "projectName": "Project One",
            "frameBudget": "short",
        },
        project_frame_budget=lambda project_dir: 12,
        derive_output_size_from_frame_budget=lambda value: "1024x576",
        derive_output_size_label_from_frame_budget=lambda value: "landscape",
        derive_frame_range_from_budget=lambda value: "10-15",
        graph_media_snapshot=graph_media_snapshot,
        apply_graph_media_snapshot=lambda graph, snapshot: media_restored,
        write_parser_seed_sidecar=lambda store, graph: events["sidecar_calls"].append((store, graph)),
        log_ok=lambda message: events["ok"].append(message),
        log_warn=lambda message: events["warn"].append(message),
    )
    return context, events


def test_phase3_graph_builder_resumes_existing_populated_graph(tmp_path: Path) -> None:
    graph = populated_graph()
    store = FakeStore(tmp_path, exists=True, graph=graph)
    context, events = build_context(tmp_path, store)

    result_graph, result_store, origin = phase_3a_build_or_resume_graph(
        tmp_path,
        rebuild_forced=False,
        run_id="run_1",
        context=context,
    )

    assert result_graph is graph
    assert result_store is store
    assert origin == "resumed_from_disk"
    assert events["parse_calls"] == []
    assert store.saved == []


def test_phase3_graph_builder_rebuilds_when_text_sources_are_newer(tmp_path: Path) -> None:
    old_graph = populated_graph()
    new_graph = populated_graph()
    store = FakeStore(tmp_path, exists=True, graph=old_graph)
    context, events = build_context(
        tmp_path,
        store,
        parsed_graph=new_graph,
        source_dirty=True,
        media_restored=2,
    )

    result_graph, result_store, origin = phase_3a_build_or_resume_graph(
        tmp_path,
        rebuild_forced=False,
        run_id="run_2",
        context=context,
    )

    assert result_graph is new_graph
    assert result_store is store
    assert origin == "parsed_rebuild"
    assert store.saved == [new_graph]
    assert events["media_snapshots"] == [old_graph]
    assert events["sidecar_calls"] == [(store, new_graph)]
    assert events["reference_syncs"] == [
        {"store": store, "run_id": "run_2", "sequence_id": "project_1"}
    ]
    assert events["parse_calls"][0][1].output_size == "1024x576"


def test_phase3_graph_builder_rebuilds_empty_existing_graph_as_fallback(tmp_path: Path) -> None:
    old_graph = empty_graph()
    new_graph = populated_graph()
    store = FakeStore(tmp_path, exists=True, graph=old_graph)
    context, events = build_context(tmp_path, store, parsed_graph=new_graph)

    _result_graph, _result_store, origin = phase_3a_build_or_resume_graph(
        tmp_path,
        rebuild_forced=False,
        run_id="run_3",
        context=context,
    )

    assert origin == "parsed_fallback"
    assert store.saved == [new_graph]
    assert events["parse_calls"]
