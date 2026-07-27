"""Studio graph CRUD must never open the legacy GraphStore on a direct v5 project.

On a direct project `graph/narrative_graph.json` is a byte-for-byte mirror of
`graph/narrative_graph.v5.json` (the snapshot dual-write), so the legacy loader
validates v5 lists against legacy dict registries and raises
GraphSchemaDriftError. Every test here lays the project out that way, which is
exactly how production looks, and fails against the pre-fix code.

The patch case is the one that mattered live on 2026-07-27: patch_direct_graph_node
had already written v5 and emitted the phase-4 `entity_graph_updated` projection
before the legacy load blew up, so the edit committed, the request 500'd, and the
stranded invalidation then drove the frame-generation prelaunch into the same drift.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import persistence.runtime as persistence_runtime
from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.graph.v5.models import (
    BeatNode,
    CastNode,
    LocationNode,
    NarrativeGraphV5,
    ProjectNode,
    PropNode,
    SceneNode,
    stamp_content_hash,
)
from web.workspace_graph import (
    create_graph_node,
    delete_graph_node,
    patch_graph_node,
)


@pytest.fixture(autouse=True)
def _no_remote(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep these unit tests off the network."""
    monkeypatch.setattr(persistence_runtime, "get_persistence_client", lambda: None)
    monkeypatch.setattr(persistence_runtime, "prefer_remote_graph_source", lambda: False)


def _direct_project(project_dir: Path) -> NarrativeGraphV5:
    source_dir = project_dir / "source_files"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "onboarding_config.json").write_text(
        json.dumps({"pipelineEngine": PIPELINE_ENGINE}),
        encoding="utf-8",
    )
    graph = stamp_content_hash(
        NarrativeGraphV5(
            project=ProjectNode(
                project_id="project_1",
                title="Signal",
                pipeline_engine=PIPELINE_ENGINE,
                pipeline_spec_version="0.2.1",
            ),
            cast=[CastNode(cast_id="cast_nova", name="Nova")],
            locations=[
                LocationNode(location_id="loc_atrium", name="Atrium"),
                LocationNode(location_id="loc_vault", name="Vault"),
            ],
            props=[PropNode(prop_id="prop_key", name="Key")],
            scenes=[
                SceneNode(
                    scene_id="scene_1",
                    ordinal=1,
                    title="Arrival",
                    cast_ids=["cast_nova"],
                    location_ids=["loc_atrium"],
                )
            ],
            beats=[
                BeatNode(
                    beat_id="beat_1",
                    scene_id="scene_1",
                    ordinal=1,
                    location_id="loc_atrium",
                    initial_action="Nova enters the atrium.",
                    resolving_action="She finds the source.",
                )
            ],
        )
    )
    raw = graph.model_dump_json(indent=2)
    graph_dir = project_dir / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "narrative_graph.v5.json").write_text(raw, encoding="utf-8")
    # The production dual-write: the legacy filename holds the v5 payload, which
    # is precisely what makes GraphStore.load() raise.
    (graph_dir / "narrative_graph.json").write_text(raw, encoding="utf-8")
    return graph


def _v5(project_dir: Path) -> dict:
    return json.loads((project_dir / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8"))


def test_patch_graph_node_on_direct_v5_commits_without_the_legacy_store(tmp_path: Path) -> None:
    _direct_project(tmp_path)

    updated = patch_graph_node(tmp_path, "cast", "cast_nova", {"name": "Nova Vance"})

    assert updated["name"] == "Nova Vance"
    cast = {item["cast_id"]: item for item in _v5(tmp_path)["cast"]}
    assert cast["cast_nova"]["name"] == "Nova Vance"


def test_patch_graph_node_on_direct_v5_still_404s_a_missing_node(tmp_path: Path) -> None:
    """The route maps KeyError to 404; the v5 branch must not swallow that."""
    _direct_project(tmp_path)

    with pytest.raises(KeyError):
        patch_graph_node(tmp_path, "cast", "cast_missing", {"name": "Ghost"})


def test_patch_graph_node_rejects_an_unsupported_type_before_mutating(tmp_path: Path) -> None:
    _direct_project(tmp_path)
    before = _v5(tmp_path)

    with pytest.raises(ValueError):
        patch_graph_node(tmp_path, "spaceship", "ship_1", {"name": "Nope"})

    assert _v5(tmp_path) == before


def test_create_graph_node_on_direct_v5_lands_in_the_v5_registry(tmp_path: Path) -> None:
    _direct_project(tmp_path)

    created = create_graph_node(tmp_path, "location", {"name": "Signal Tower"})

    assert created["name"] == "Signal Tower"
    location_ids = {item["location_id"] for item in _v5(tmp_path)["locations"]}
    assert created["location_id"] in location_ids
    # The id is allocated against the v5 registry, not a legacy one.
    assert created["location_id"] not in {"loc_atrium", "loc_vault"}


def test_delete_graph_node_on_direct_v5_removes_an_unreferenced_entity(tmp_path: Path) -> None:
    _direct_project(tmp_path)

    delete_graph_node(tmp_path, "location", "loc_vault")

    assert {item["location_id"] for item in _v5(tmp_path)["locations"]} == {"loc_atrium"}


def test_delete_graph_node_on_direct_v5_refuses_a_referenced_location(tmp_path: Path) -> None:
    """delete_direct_entity CASCADES -- it would drop beat_1 with the location.

    The legacy contract refused instead, and that refusal has been what users
    actually got, because the legacy load raised before reaching the cascade.
    Enabling the cascade silently would turn a 409 into data loss.
    """
    _direct_project(tmp_path)
    before = _v5(tmp_path)

    with pytest.raises(ValueError, match="still reference it"):
        delete_graph_node(tmp_path, "location", "loc_atrium")

    assert _v5(tmp_path) == before


def test_delete_graph_node_on_direct_v5_404s_a_missing_entity(tmp_path: Path) -> None:
    _direct_project(tmp_path)

    with pytest.raises(KeyError):
        delete_graph_node(tmp_path, "prop", "prop_missing")
