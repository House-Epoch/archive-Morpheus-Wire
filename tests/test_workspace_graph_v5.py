from __future__ import annotations

import json
from pathlib import Path

import pytest

import persistence.runtime as persistence_runtime
from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.graph.schema import NarrativeGraph, ProjectNode as LegacyProjectNode
from pipeline.graph.store import GraphStore
from pipeline.graph.v5.models import (
    BeatNode,
    CastNode,
    DialogueLine,
    LocationNode,
    NarrativeGraphV5,
    ProjectNode,
    SceneNode,
    stamp_content_hash,
)
from web.workspace_graph_data import load_workspace_graph_data
from web.workspace_entities import _build_entities
from web.workspace_outline import _build_outline_bible, _build_skeleton_plan
from web.workspace_timeline import _build_storyboard_frames, _build_timeline_frames
from web.workspace_graph_v5 import (
    attach_direct_entity_image,
    create_direct_entity,
    delete_direct_entity,
    direct_script_status,
    load_graph_v5,
    patch_direct_graph_node,
    project_graph_v5_for_workspace,
    render_script_markdown,
)


def _write_direct_graph(project_dir: Path) -> NarrativeGraphV5:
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
            locations=[LocationNode(location_id="loc_atrium", name="Atrium")],
            dialogue=[
                DialogueLine(
                    dialogue_id="dlg_1",
                    speaker_id="cast_nova",
                    text="The signal is here.",
                )
            ],
            scenes=[
                SceneNode(
                    scene_id="scene_1",
                    ordinal=1,
                    title="Arrival",
                    cast_ids=["cast_nova"],
                    location_ids=["loc_atrium"],
                    dialogue_ids=["dlg_1"],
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
                    dialogue_ids=["dlg_1"],
                    act={"status": "compiled", "lines": ["W: wait 1"]},
                )
            ],
        )
    )
    graph_path = project_dir / "graph" / "narrative_graph.v5.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    return graph


def test_direct_entity_uploads_persist_in_native_graph_and_read_model(tmp_path: Path) -> None:
    _write_direct_graph(tmp_path)

    cast = attach_direct_entity_image(
        tmp_path,
        "cast",
        "cast_nova",
        "cast/composites/cast_nova_ref.png",
    )
    location = attach_direct_entity_image(
        tmp_path,
        "location",
        "loc_atrium",
        "locations/primary/loc_atrium.png",
    )

    assert cast is not None
    assert cast["states"][0]["reference_artifact_ids"] == [
        "cast/composites/cast_nova_ref.png"
    ]
    assert cast["uploaded_base_identity"] == "cast/composites/cast_nova_ref.png"
    assert cast["states"][0]["user_uploaded_reference"] is True
    assert location is not None
    assert location["uploaded_base_identity"] == "locations/primary/loc_atrium.png"

    projected = project_graph_v5_for_workspace(load_graph_v5(tmp_path))
    assert projected["cast"]["cast_nova"]["composite_path"] == "cast/composites/cast_nova_ref.png"
    assert projected["locations"]["loc_atrium"]["primary_image_path"] == "locations/primary/loc_atrium.png"


def test_state_upload_targets_only_the_addressed_age(tmp_path: Path) -> None:
    from pipeline.graph.v5.models import CastAgeNode, EntityState
    from web.workspace_graph_v5 import (
        attach_direct_entity_state_image,
        resolve_direct_entity_state_upload,
    )

    graph = _write_direct_graph(tmp_path)
    cast = graph.cast[0].model_copy(
        update={
            "states": [
                EntityState(state_id="on_duty", age_id="age_young"),
                EntityState(state_id="on_duty", age_id="age_old"),
            ],
        }
    )
    updated = graph.model_copy(
        update={
            "cast": [cast],
            "ages": [
                CastAgeNode(
                    age_id="age_young",
                    cast_id="cast_nova",
                    source_age_id="age_young",
                    states=[EntityState(state_id="on_duty", age_id="age_young")],
                ),
                CastAgeNode(
                    age_id="age_old",
                    cast_id="cast_nova",
                    source_age_id="age_old",
                    states=[EntityState(state_id="on_duty", age_id="age_old")],
                ),
            ],
        }
    )
    graph_path = tmp_path / "graph" / "narrative_graph.v5.json"
    graph_path.write_text(
        stamp_content_hash(NarrativeGraphV5.model_validate(updated)).model_dump_json(indent=2),
        encoding="utf-8",
    )

    resolved = resolve_direct_entity_state_upload(tmp_path, "cast", "cast_nova", "age_old:on_duty")
    assert resolved is not None
    rel, _label = resolved
    assert rel == "cast/variants/cast_nova_age_old_on_duty.png"

    attached = attach_direct_entity_state_image(
        tmp_path, "cast", "cast_nova", "age_old:on_duty", rel
    )
    assert attached is not None

    saved = load_graph_v5(tmp_path)
    ages = {item["age_id"]: item for item in saved["ages"]}
    assert ages["age_old"]["states"][0]["reference_artifact_ids"] == [rel]
    # The sibling age sharing the state id must stay untouched: stamping it
    # would show age_old's artifact on age_young's card and corrupt the
    # per-state reference bookkeeping.
    assert ages["age_young"]["states"][0]["reference_artifact_ids"] == []
    mirror = {
        (state["age_id"], state["state_id"]): state for state in saved["cast"][0]["states"]
    }
    assert mirror[("age_old", "on_duty")]["reference_artifact_ids"] == [rel]
    assert mirror[("age_young", "on_duty")]["reference_artifact_ids"] == []

    # A bare (age-less) tag addresses the default age only — it must not
    # resolve to (or stamp) a named age's slot.
    assert resolve_direct_entity_state_upload(tmp_path, "cast", "cast_nova", "on_duty") is None
    assert (
        attach_direct_entity_state_image(tmp_path, "cast", "cast_nova", "on_duty", rel) is None
    )

    # Replacement upload: the state is already stamped with this rel path, so
    # the graph needs no rewrite — but the attach must still report success
    # (the new bytes already overwrote the canonical file, and a None here
    # made the route 404 after the fact, skipping tagging and asset sync).
    replayed = attach_direct_entity_state_image(
        tmp_path, "cast", "cast_nova", "age_old:on_duty", rel
    )
    assert replayed is not None
    saved_again = load_graph_v5(tmp_path)
    ages_again = {item["age_id"]: item for item in saved_again["ages"]}
    assert ages_again["age_old"]["states"][0]["reference_artifact_ids"] == [rel]


def test_direct_graph_projects_authored_facts_and_preserves_legacy_media(tmp_path: Path) -> None:
    _write_direct_graph(tmp_path)
    legacy_path = tmp_path / "graph" / "narrative_graph.json"
    legacy_path.write_text(
        json.dumps(
            {
                "cast": {
                    "cast_nova": {
                        "cast_id": "cast_nova",
                        "name": "Stale Name",
                        "reference_image_path": "cast/cast_nova.png",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    projected = load_workspace_graph_data(tmp_path)

    assert projected["cast"]["cast_nova"]["name"] == "Nova"
    assert projected["cast"]["cast_nova"]["reference_image_path"] == "cast/cast_nova.png"
    assert projected["dialogue"]["dlg_1"]["speaker"] == "Nova"
    assert projected["beats"]["beat_1"]["act"]["status"] == "compiled"


def test_studio_read_surfaces_materialize_story_atom_graph_without_manifest(tmp_path: Path) -> None:
    _write_direct_graph(tmp_path)
    graph_path = tmp_path / "graph" / "narrative_graph.v5.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    graph["frames"] = [
        {
            "frame_id": "frame_1",
            "scene_id": "scene_1",
            "beat_id": "beat_1",
            "source_ordinal": 1,
            "image_prompt": "Nova enters the atrium beneath a cold signal glow.",
            "visible_entity_ids": ["cast_nova"],
        }
    ]
    graph_path.write_text(json.dumps(graph), encoding="utf-8")

    plan = _build_skeleton_plan(tmp_path)
    entities = _build_entities(tmp_path, {})
    timeline = _build_timeline_frames(tmp_path, {})
    storyboard = _build_storyboard_frames(tmp_path, {})

    assert plan["source"] == "atom_outline"
    assert plan["scenes"][0]["frames"][0]["candidateFrameIds"] == ["frame_1"]
    assert {item["id"] for item in entities} >= {"cast_nova", "loc_atrium"}
    assert timeline[0]["id"] == "frame_1"
    assert timeline[0]["prompt"] == "Nova enters the atrium beneath a cold signal glow."
    assert storyboard[0]["id"] == "frame_1"
    assert storyboard[0]["prompt"] == "Nova enters the atrium beneath a cold signal glow."


def test_completed_graph_v5_video_clip_projects_to_timeline_frame(tmp_path: Path) -> None:
    _write_direct_graph(tmp_path)
    graph_path = tmp_path / "graph" / "narrative_graph.v5.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    graph["frames"] = [
        {
            "frame_id": "frame_1",
            "scene_id": "scene_1",
            "beat_id": "beat_1",
            "source_ordinal": 1,
            "image_prompt": "Nova enters the atrium.",
        }
    ]
    graph["video_clips"] = [
        {
            "clip_id": "clip_1",
            "beat_id": "beat_1",
            "hero_frame_id": "frame_1",
            "video_artifact_id": "video/clips/frame_1.webm",
            "status": "complete",
        }
    ]
    graph_path.write_text(json.dumps(graph), encoding="utf-8")

    projected = project_graph_v5_for_workspace(load_graph_v5(tmp_path))
    projected_frame = projected["frames"]["frame_1"]
    assert projected_frame["video_path"] == "video/clips/frame_1.webm"
    assert projected_frame["video_storage_object_path"] == "video/clips/frame_1.webm"

    timeline = _build_timeline_frames(tmp_path, {})
    assert timeline[0]["videoPath"] == "video/clips/frame_1.webm"
    assert timeline[0]["videoUrl"] == (
        f"/api/projects/{tmp_path.name}/file/video/clips/frame_1.webm"
    )


def test_outline_narratives_roll_up_story_atom_scene_edges(tmp_path: Path) -> None:
    _write_direct_graph(tmp_path)
    graph_path = tmp_path / "graph" / "narrative_graph.v5.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    graph["story"] = {
        "narratives": [
            {
                "narrative_id": "nar_signal",
                "description": "Nova follows the signal into the atrium.",
            }
        ]
    }
    graph["scenes"][0]["narrative_id"] = "nar_signal"
    graph_path.write_text(json.dumps(graph), encoding="utf-8")

    narrative = _build_outline_bible(tmp_path)["narratives"][0]

    assert narrative["sceneIds"] == ["scene_1"]
    assert narrative["castIds"] == ["cast_nova"]
    assert narrative["locationIds"] == ["loc_atrium"]
    assert narrative["entityIds"] == ["cast_nova", "loc_atrium"]
    # Header must be a human title/name, never the raw nar_* id.
    assert narrative["title"] == "Signal"
    assert narrative["description"] == "Nova follows the signal into the atrium."


def test_outline_narrative_title_splits_legacy_joined_description(tmp_path: Path) -> None:
    _write_direct_graph(tmp_path)
    graph_path = tmp_path / "graph" / "narrative_graph.v5.json"
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    graph["story"] = {
        "narratives": [
            {
                "narrative_id": "nar_main",
                # Older Story Atom translate joined title + synopsis into description.
                "description": "The Silent Signal: Nova follows the beacon into the atrium.",
            }
        ]
    }
    graph_path.write_text(json.dumps(graph), encoding="utf-8")

    narrative = _build_outline_bible(tmp_path)["narratives"][0]

    assert narrative["title"] == "The Silent Signal"
    assert narrative["description"] == "Nova follows the beacon into the atrium."


def test_direct_script_is_rendered_from_beat_owned_act_output(tmp_path: Path) -> None:
    graph = _write_direct_graph(tmp_path).model_dump(mode="json")

    script = render_script_markdown(graph)

    assert "## Scene 1: Arrival" in script
    assert "**Nova:** The signal is here." in script
    assert "```spatial\nW: wait 1\n```" in script
    assert direct_script_status(graph, {"referencesApprovedAt": "now"}) == "script_review"


def test_direct_authored_patch_updates_v5_and_marks_downstream_dirty(tmp_path: Path) -> None:
    _write_direct_graph(tmp_path)

    updated = patch_direct_graph_node(
        tmp_path,
        "cast",
        "cast_nova",
        {"display_name": "Nova Prime"},
        reason="ui_graph_patch",
    )
    media_only = patch_direct_graph_node(
        tmp_path,
        "cast",
        "cast_nova",
        {"reference_image_path": "cast/new.png"},
        reason="ui_media_patch",
    )
    graph = load_graph_v5(tmp_path)

    assert updated is not None and updated["name"] == "Nova Prime"
    assert media_only is None
    assert graph["cast"][0]["name"] == "Nova Prime"
    assert any(item["kind"] == "entity" and item["target_id"] == "cast_nova" for item in graph["dirty"])
    assert any(item["kind"] == "act" and item["target_id"] == "beat_1" for item in graph["dirty"])
    assert direct_script_status(graph, {"referencesApprovedAt": "now"}) == "generating_script"


def test_direct_entity_create_and_delete_round_trip(tmp_path: Path) -> None:
    _write_direct_graph(tmp_path)

    created = create_direct_entity(
        tmp_path,
        "prop",
        {"id": "prop_key", "name": "Signal Key", "appearance": "Black crystal"},
    )

    assert created is not None and created["prop_id"] == "prop_key"
    assert delete_direct_entity(tmp_path, "prop", "prop_key")
    assert load_graph_v5(tmp_path)["props"] == []


def test_legacy_graph_store_does_not_overwrite_direct_v5_checkpoint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_direct_graph(tmp_path)
    v5_path = tmp_path / "graph" / "narrative_graph.v5.json"
    before = v5_path.read_bytes()
    monkeypatch.setattr(persistence_runtime, "schedule_graph_snapshot_sync", lambda *_args, **_kwargs: None)

    GraphStore(tmp_path).save(
        NarrativeGraph(project=LegacyProjectNode(project_id="project_1", title="Compatibility"))
    )

    assert v5_path.read_bytes() == before
