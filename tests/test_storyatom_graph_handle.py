"""Story Atom graph handle + production state + style-led prompts."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.media_style import lead_with_media_style_prefix, resolve_media_style_prefix
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.production_state import (
    empty_state,
    load_production_state,
    save_production_state,
    stamp_artifact,
)


def _write_sa_sandbox(project_dir: Path, nodes: list[dict]) -> Path:
    sandbox = project_dir / "story_atom" / "sw_test"
    graph_dir = sandbox / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    payload = {"schema": "storyatom.graph/v1.5", "nodes": nodes}
    (graph_dir / "project_graph.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    # Scoped package with media leaves preferred by load_project_graph
    (graph_dir / "project_graph.short-film.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    return sandbox


def test_handle_caches_flattened_prefixes_and_picture_units(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from collections import Counter

    from pipeline.storyatom import graph_handle

    calls: Counter[str] = Counter()
    original = graph_handle._nodes_by_prefix

    def tracking_nodes(graph: dict, prefix: str):
        calls[prefix] += 1
        return original(graph, prefix)

    monkeypatch.setattr(graph_handle, "_nodes_by_prefix", tracking_nodes)
    graph = {
        "nodes": [
            {"cid": "panel_1", "fields": {"dialogue": ["dlg_1"]}},
            {"cid": "image_panel_1", "fields": {"prompt": "draw it"}},
            {"cid": "dlg_1", "fields": {"panel_id": "panel_1", "line": "Hello"}},
        ]
    }
    handle = graph_handle.StoryAtomGraph(
        project_dir=tmp_path,
        sandbox_dir=None,
        graph=graph,
        production={"artifacts": {}},
    )

    first = handle.panels()
    second = handle.panels()

    assert [panel.cid for panel in first] == ["panel_1"]
    assert first == second
    assert calls["panel_"] == 1
    assert calls["image_"] == 1
    assert calls["video_"] == 1
    assert calls["sound_"] == 1
    assert calls["dlg_"] == 1
    assert calls["dlgx_"] == 1


def test_open_graph_and_script_from_scenes_and_movements(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    _write_sa_sandbox(
        project,
        [
            {
                "cid": "syn_main",
                "fields": {"premise": "A keeper finds a sealed tube."},
            },
            {
                "cid": "scene_0001",
                "fields": {
                    "title": "Tube at Dawn",
                    "number": 1,
                    "events": ["chr_0001"],
                },
            },
            {
                "cid": "chr_0001",
                "fields": {
                    "line": "cast_lira finds prop_tube",
                    "line_display": "Lira finds the tube",
                    "lane_seq": 1,
                },
                "rehydrated": {
                    "fields": {"line": "Lira finds the tube"}
                },
            },
            {
                "cid": "mov_chr_0001_0001",
                "fields": {
                    "description": "Lira kneels and lifts the tube.",
                    "chr_events": ["chr_0001"],
                },
            },
            {
                "cid": "cast_lira",
                "fields": {"name": "Lira", "role": "protagonist"},
            },
            {
                "cid": "loc_shore",
                "fields": {"name": "the shore"},
            },
        ],
    )
    sa = open_story_atom_graph(project)
    assert sa.ready
    assert sa.counts()["scenes"] == 1
    assert sa.counts()["cast"] == 1
    script = sa.script_markdown()
    assert "Tube at Dawn" in script
    assert "Lira kneels" in script


def test_pictures_read_image_and_video_leaves(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    _write_sa_sandbox(
        project,
        [
            {
                "cid": "frame_scene1_01",
                "fields": {
                    "composition": "wide dawn shore",
                    "delivery_order": 1,
                    "location": "loc_shore",
                    "subjects": ["cast_lira"],
                },
            },
            {
                "cid": "image_frame_scene1_01",
                "fields": {
                    "prompt": "Lira kneels at the waterline holding brass.",
                    "of": "frame_scene1_01",
                },
            },
            {
                "cid": "video_frame_scene1_01",
                "fields": {
                    "prompt": "slow push in as she turns the tube",
                    "video_prompt": "t=0-2s frame=frame_scene1_01\nevent=lifts tube\nmotion=kneels",
                    "of": "frame_scene1_01",
                },
            },
        ],
    )
    sa = open_story_atom_graph(project)
    frames = sa.frames()
    assert len(frames) == 1
    pic = frames[0]
    assert pic.cid == "frame_scene1_01"
    assert "kneels at the waterline" in pic.image_prompt
    assert "video_prompt" in pic.video_prompt or "push in" in pic.video_prompt or "lifts" in pic.video_prompt

    still = sa.frame_generation_prompt(pic)
    style = sa.media_style_prefix
    assert style
    # Style must appear in the still prompt (after the still instruction).
    assert style.strip()[:20].lower() in still.lower() or style.strip() in still

    motion = sa.video_generation_prompt(pic)
    assert lead_with_media_style_prefix(motion, style) == motion  # already led


def test_production_state_stamp_and_gate_facts(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    _write_sa_sandbox(
        project,
        [
            {
                "cid": "frame_a",
                "fields": {"composition": "a", "delivery_order": 1},
            },
            {
                "cid": "image_frame_a",
                "fields": {"prompt": "shot a", "of": "frame_a"},
            },
        ],
    )
    sa = open_story_atom_graph(project)
    out = project / "frames" / "composed" / "frame_a_gen.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"fake")
    sa.stamp_image("frame_a", image_artifact_id="frames/composed/frame_a_gen.png")
    sa.save_production()

    reloaded = load_production_state(project)
    assert reloaded["artifacts"]["frame_a"]["image_artifact_id"].endswith("frame_a_gen.png")
    assert reloaded["revision"] == 1
    assert "gates" not in reloaded

    sa2 = open_story_atom_graph(project)
    facts = sa2.gate_facts()
    assert facts["has_frames"] is True
    assert facts["frames_rendered"] is True


def test_gate_facts_do_not_require_aliased_lone_age_plates(tmp_path: Path) -> None:
    """A lone adult/child age is the base. It must not hold the references gate."""
    project = tmp_path / "proj"
    project.mkdir()
    _write_sa_sandbox(
        project,
        [
            {"cid": "cast_ren", "fields": {"name": "Ren"}},
            {
                "cid": "age_ren_adult",
                "fields": {
                    "band": "adult",
                    "edges": [{"type": "belongs_to", "to": "cast_ren"}],
                },
            },
            {"cid": "state_ren_apron", "fields": {"cast_id": "cast_ren"}},
            {"cid": "loc_bakery", "fields": {"name": "bakery"}},
        ],
    )
    sa = open_story_atom_graph(project)
    plates = {
        "cast_ren": "cast/composites/cast_ren_ref.png",
        "state_ren_apron": "cast/variants/apron.png",
        "loc_bakery": "locations/primary/loc_bakery.png",
    }
    for cid, rel in plates.items():
        path = project / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"img")
        sa.stamp_image(cid, image_artifact_id=rel)
    sa.save_production()

    facts = open_story_atom_graph(project).gate_facts()
    assert facts["expected_reference_count"] == 3
    assert facts["rendered_reference_count"] == 3
    assert facts["references_complete"] is True


def test_export_retry_failure_clears_previous_deliverable(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    _write_sa_sandbox(project, [])
    sa = open_story_atom_graph(project)

    sa.stamp_export("film", artifact_id="export/final.mp4")
    sa.stamp_export("film", status="failed", error="clip unavailable")

    row = sa.production["artifacts"]["export_film"]
    assert row["status"] == "failed"
    assert row["artifact_id"] == ""


def test_export_gate_requires_every_selected_scope(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    _write_sa_sandbox(project, [])
    config = project / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        json.dumps({"projectScopes": ["film", "comic"]}),
        encoding="utf-8",
    )
    sa = open_story_atom_graph(project)
    sa.stamp_export("film", artifact_id="export/final.mp4")

    assert sa.gate_facts()["exports_done"] is False

    sa.stamp_export("comic", artifact_id="comic/export/final.pdf")
    assert sa.gate_facts()["exports_done"] is True


def test_production_state_revision_bumps_on_every_save(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    state = empty_state()

    save_production_state(project, state)
    assert state["revision"] == 1

    save_production_state(project, state)
    assert state["revision"] == 2
    assert load_production_state(project)["revision"] == 2


def test_stale_production_state_save_merges_concurrent_artifact(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    worker = load_production_state(project)
    sidecar = load_production_state(project)

    stamp_artifact(
        worker,
        "frame_worker",
        kind="image",
        image_artifact_id="frames/composed/frame_worker.png",
    )
    save_production_state(project, worker)

    stamp_artifact(
        sidecar,
        "frame_sidecar",
        kind="image",
        storage_object_path="owner/project/frames/frame_sidecar.png",
    )
    save_production_state(project, sidecar)

    merged = load_production_state(project)
    assert merged["revision"] == 2
    assert set(merged["artifacts"]) == {"frame_worker", "frame_sidecar"}
    assert merged["artifacts"]["frame_worker"]["image_artifact_id"].endswith(
        "frame_worker.png"
    )


def test_style_prefix_insertion_idempotent() -> None:
    prefix = resolve_media_style_prefix(None, "western_comic")
    body = "panel of a lighthouse at dawn"
    once = lead_with_media_style_prefix(body, prefix)
    twice = lead_with_media_style_prefix(once, prefix)
    assert once == twice
    assert once.lower().startswith(prefix.strip().lower())
