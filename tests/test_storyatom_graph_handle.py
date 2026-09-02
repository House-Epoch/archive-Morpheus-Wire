"""Story Atom graph handle + production state + style-led prompts."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.storyatom import production_state as production_state_module

from pipeline.media_style import lead_with_media_style_prefix, resolve_media_style_prefix
from pipeline.storyatom.graph_handle import export_record_is_ready, open_story_atom_graph
from pipeline.storyatom.production_state import (
    empty_state,
    load_production_state,
    save_production_state,
    stamp_artifact,
)
from pipeline.storyatom.recovery import reconcile_storyatom_production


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


def test_pictures_read_map_image_documents_when_json_dropped_the_leaves(
    tmp_path: Path,
) -> None:
    """The render must see wave-8 map/image prompts, not just JSON image_ rows."""
    project = tmp_path / "proj"
    project.mkdir()
    sandbox = _write_sa_sandbox(
        project,
        [
            {
                "cid": "frame_scene1_01",
                "fields": {
                    "composition": "wide dawn shore",
                    "delivery_order": 1,
                },
            }
        ],
    )
    image_dir = sandbox / "map" / "image"
    image_dir.mkdir(parents=True)
    (image_dir / "image_frame_scene1_01.md").write_text(
        "---\n"
        "id: image_frame_scene1_01\n"
        "type: image\n"
        "picture: [[frame_scene1_01]]\n"
        "prompt: |-\n"
        "  composition\n"
        "  Lira kneels at the waterline holding brass.\n",
        encoding="utf-8",
    )
    sa = open_story_atom_graph(project)
    frames = sa.frames()
    assert len(frames) == 1
    pic = frames[0]
    assert pic.image_cid == "image_frame_scene1_01"
    assert "kneels at the waterline" in pic.image_prompt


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


def test_video_export_gate_accepts_browser_assembly_stamp(tmp_path: Path) -> None:
    """Native video export stamps complete without a stored MP4."""
    project = tmp_path / "proj"
    project.mkdir()
    _write_sa_sandbox(project, [{"cid": "syn_main", "fields": {"premise": "A short."}}])
    config = project / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        json.dumps({"projectScopes": ["short_story"]}),
        encoding="utf-8",
    )
    sa = open_story_atom_graph(project)
    sa.stamp_export(
        "short_story",
        artifact_id="",
        status="complete",
        ordered_clip_ids=["clip_scene_0001_0001", "clip_scene_0002_0001"],
    )

    assert export_record_is_ready(sa.production["artifacts"]["export_short_story"], "short_story")
    assert sa.gate_facts()["exports_done"] is True
    assert reconcile_storyatom_production(project, graph=sa)["exports"]["ready"] is True


def test_video_export_gate_rejects_failed_or_empty_stamp(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    _write_sa_sandbox(project, [])
    config = project / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(
        json.dumps({"projectScopes": ["film"]}),
        encoding="utf-8",
    )
    sa = open_story_atom_graph(project)
    sa.stamp_export("film", artifact_id="", status="failed", error="clips missing")
    assert sa.gate_facts()["exports_done"] is False

    sa.stamp_export("film", artifact_id="", status="complete")
    assert sa.gate_facts()["exports_done"] is False


def test_production_state_revision_bumps_on_every_save(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    state = empty_state()

    save_production_state(project, state)
    assert state["revision"] == 1

    save_production_state(project, state)
    assert state["revision"] == 2
    assert load_production_state(project)["revision"] == 2


def test_windows_state_promotion_retries_transient_reader_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "source.tmp"
    destination = tmp_path / "state.json"
    source.write_text("ok", encoding="utf-8")
    real_replace = production_state_module.os.replace
    calls = 0

    def flaky_replace(src, dst):
        nonlocal calls
        calls += 1
        if calls < 3:
            raise PermissionError("brief reader lock")
        return real_replace(src, dst)

    # Patch the module's own ``os`` reference rather than the global module:
    # setting the real ``os.name`` to "nt" on POSIX makes ``pathlib.Path()``
    # resolve to WindowsPath, which also breaks pytest's failure formatting
    # and aborts the whole session with an INTERNALERROR.
    monkeypatch.setattr(
        production_state_module,
        "os",
        SimpleNamespace(name="nt", replace=flaky_replace, fspath=os.fspath),
    )
    monkeypatch.setattr(production_state_module.time, "sleep", lambda _seconds: None)

    production_state_module._replace_state_file(str(source), destination)

    assert calls == 3
    assert destination.read_text(encoding="utf-8") == "ok"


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


def test_stale_same_cid_save_cannot_replace_a_newer_artifact_row(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    durable = empty_state()
    durable["artifacts"] = {
        "export_film": {
            "status": "degraded",
            "artifact_id": "video/export/correct.mp4",
            "ordered_clip_ids": ["clip_1", "clip_2", "clip_3"],
            "updated_at": "2026-08-19T14:00:00+00:00",
        }
    }
    save_production_state(project, durable)

    stale = empty_state()
    stale["artifacts"] = {
        "export_film": {
            "status": "degraded",
            "artifact_id": "video/export/stale.mp4",
            "ordered_clip_ids": ["clip_1", "clip_3", "clip_2"],
            "updated_at": "2026-08-19T13:00:00+00:00",
        }
    }
    save_production_state(project, stale)

    row = load_production_state(project)["artifacts"]["export_film"]
    assert row["artifact_id"] == "video/export/correct.mp4"
    assert row["ordered_clip_ids"] == ["clip_1", "clip_2", "clip_3"]


def test_style_prefix_insertion_idempotent() -> None:
    prefix = resolve_media_style_prefix(None, "western_comic")
    body = "panel of a lighthouse at dawn"
    once = lead_with_media_style_prefix(body, prefix)
    twice = lead_with_media_style_prefix(once, prefix)
    assert once == twice
    assert once.lower().startswith(prefix.strip().lower())


def test_clip_extension_duration_is_this_clip_only(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    plan = {
        "format": "storyatom.clip_plan.v1",
        "clip_count": 2,
        "clips": [
            {
                "clip_id": "clip_scene_0001_0001",
                "frame_ids": ["frame_scene1_01"],
                "duration_s": 6,
                "extension": {"required": True, "duration_s": 8},
            },
            {
                "clip_id": "clip_scene_0001_0002",
                "frame_ids": ["frame_scene1_02"],
                "duration_s": 4,
                "extension": None,
            },
        ],
    }
    _write_sa_sandbox(
        project,
        [
            {"cid": "frame_scene1_01", "fields": {"delivery_order": 1}},
            {
                "cid": "video_frame_scene1_01",
                "fields": {
                    "of": "frame_scene1_01",
                    "video_prompt": "clip one",
                    "video_prompt_plan": plan,
                },
            },
            {"cid": "frame_scene1_02", "fields": {"delivery_order": 2}},
            {
                "cid": "video_frame_scene1_02",
                "fields": {
                    "of": "frame_scene1_02",
                    "video_prompt": "clip two",
                    "video_prompt_plan": plan,
                },
            },
        ],
    )
    sa = open_story_atom_graph(project)
    first, second = sa.frames()
    assert sa.clip_plan_row_for("frame_scene1_01")["clip_id"] == "clip_scene_0001_0001"
    assert sa.video_extension_generation_durations(first) == (8.0,)
    assert sa.video_extension_generation_durations(second) == ()


def test_legacy_v2_follow_on_durations_are_honoured(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    plan = {
        "format": "storyatom.video_prompt_plan.v2",
        "frame_id": "frame_scene1_01",
        "total_duration_s": 6.0,
        "clip_count": 2,
        "clips": [
            {"index": 1, "duration_s": 4.0, "source": "initial_frame"},
            {"index": 2, "duration_s": 2.0, "source": "previous_clip_tail"},
        ],
    }
    _write_sa_sandbox(
        project,
        [
            {"cid": "frame_scene1_01", "fields": {"delivery_order": 1}},
            {
                "cid": "video_frame_scene1_01",
                "fields": {
                    "of": "frame_scene1_01",
                    "video_prompt": "legacy v2",
                    "video_extension_prompts": ["continue the chin lift"],
                    "video_prompt_plan": plan,
                },
            },
        ],
    )
    sa = open_story_atom_graph(project)
    picture = sa.frames()[0]
    assert sa.clip_plan_row_for(picture.cid) is None
    assert sa.video_extension_generation_durations(picture) == (2.0,)
