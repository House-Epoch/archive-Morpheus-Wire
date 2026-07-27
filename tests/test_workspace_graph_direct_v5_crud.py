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
    CastAgeNode,
    CastNode,
    DialogueLine,
    LocationNode,
    NarrativeGraphV5,
    ProjectNode,
    PropNode,
    SceneNode,
    SubLocationNode,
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


def _direct_project(
    project_dir: Path,
    *,
    with_cast_age: bool = False,
    critical_prop: str = "",
    dialogue_speaker: str = "",
    sublocation_of: str = "",
) -> NarrativeGraphV5:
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
            cast=[
                CastNode(
                    cast_id="cast_nova",
                    name="Nova",
                    age_ids=["age_nova_adult"] if with_cast_age else [],
                )
            ],
            ages=(
                [CastAgeNode(age_id="age_nova_adult", cast_id="cast_nova", label="adult")]
                if with_cast_age
                else []
            ),
            locations=[
                LocationNode(location_id="loc_atrium", name="Atrium"),
                LocationNode(
                    location_id="loc_vault",
                    name="Vault",
                    critical_prop_ids=[critical_prop] if critical_prop else [],
                ),
            ],
            sublocations=(
                [
                    SubLocationNode(
                        location_id="subloc_vault_safe",
                        parent_location_id=sublocation_of,
                        name="Safe",
                    )
                ]
                if sublocation_of
                else []
            ),
            dialogue=(
                [
                    DialogueLine(
                        dialogue_id="dlg_1",
                        speaker_id=dialogue_speaker,
                        text="The signal is here.",
                    )
                ]
                if dialogue_speaker
                else []
            ),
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


# --- reviewer findings on the delete path (PR #248) -------------------------
#
# `delete_direct_entity` rewrites only the collection, scenes, beats and frames.
# Rows it never reached are either cross-checked by NarrativeGraphV5._validate_graph
# -- so a legitimate delete came back as an opaque 409 -- or not validated at all,
# which is worse: the delete succeeds and strands a reference.


def test_deleting_cast_takes_its_age_rows_with_it(tmp_path: Path) -> None:
    """Ages are OWNED by their cast (`age.cast_id`), validated at models.py:705.

    Refusing here instead would make cast deletion impossible in practice --
    pipeline-authored cast always carry ages.
    """
    _direct_project(tmp_path, with_cast_age=True)

    delete_graph_node(tmp_path, "cast", "cast_nova")

    graph = _v5(tmp_path)
    assert [item["cast_id"] for item in graph["cast"]] == []
    assert graph["ages"] == []


def test_deleting_a_prop_strips_it_from_location_critical_props(tmp_path: Path) -> None:
    """A critical-prop pointer is a reference, so it is stripped like scene/frame
    pointers -- not a reason to refuse. Validated at models.py:727."""
    _direct_project(tmp_path, critical_prop="prop_key")

    delete_graph_node(tmp_path, "prop", "prop_key")

    graph = _v5(tmp_path)
    assert [item["prop_id"] for item in graph["props"]] == []
    for location in graph["locations"]:
        assert "prop_key" not in (location.get("critical_prop_ids") or [])


def test_deleting_cast_is_refused_while_top_level_dialogue_names_it(tmp_path: Path) -> None:
    """`dialogue.speaker_id` carries NO validator, so nothing downstream would
    catch this -- the delete would silently strand the speaker."""
    _direct_project(tmp_path, dialogue_speaker="cast_nova")
    before = _v5(tmp_path)

    with pytest.raises(ValueError, match="dialogue still references it"):
        delete_graph_node(tmp_path, "cast", "cast_nova")

    assert _v5(tmp_path) == before


def test_deleting_a_location_is_refused_while_it_has_sublocations(tmp_path: Path) -> None:
    """Validated at models.py:731; the alternative is cascade-deleting children."""
    _direct_project(tmp_path, sublocation_of="loc_vault")
    before = _v5(tmp_path)

    with pytest.raises(ValueError, match="sublocations still reference it"):
        delete_graph_node(tmp_path, "location", "loc_vault")

    assert _v5(tmp_path) == before


def test_patch_that_lands_no_v5_field_fails_instead_of_reporting_success(tmp_path: Path) -> None:
    """Returning the unchanged node here would be a silent data-loss 200.

    `_normalize_v5_updates` aliases only part of the legacy workspace write
    model, so a real Studio edit -- cast `personality` / `identity` -- reaches
    the writer with nothing it can apply. Answering 200 with the node unchanged
    shows the user a saved edit the graph never received, which is worse than
    the pre-fix 500. Route maps ValueError to 400.
    """
    _direct_project(tmp_path)
    before = _v5(tmp_path)

    with pytest.raises(ValueError, match="writable on the graph-v5"):
        patch_graph_node(tmp_path, "cast", "cast_nova", {"personality": "wry, guarded"})

    assert _v5(tmp_path) == before


def test_direct_create_and_delete_force_sync_before_reading_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The legacy branch always force-synced; the direct branch must too.

    Without it a pod with a stale local v5 hands out an id the remote already
    used, or 404s an entity that exists only on the hydrated remote graph.
    """
    _direct_project(tmp_path)
    calls: list[tuple[Path, bool]] = []

    import web.workspace_graph as workspace_graph

    monkeypatch.setattr(
        workspace_graph,
        "sync_graph_snapshot_to_local",
        lambda project_dir, force=False: calls.append((project_dir, force)),
    )

    create_graph_node(tmp_path, "location", {"name": "Signal Tower"})
    assert (tmp_path, True) in calls, "create must force-sync on the direct branch"

    calls.clear()
    delete_graph_node(tmp_path, "location", "loc_vault")
    assert (tmp_path, True) in calls, "delete must force-sync on the direct branch"
