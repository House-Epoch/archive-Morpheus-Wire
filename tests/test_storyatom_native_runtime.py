from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from pipeline.media.reference_workflow import run_reference_generation
from pipeline.media.restyle import run_media_restyle
from pipeline.storyatom.graph_handle import open_story_atom_graph
from pipeline.storyatom.production_state import (
    empty_state,
    load_production_state,
    save_production_state,
    stamp_indexed_asset,
)
from web.media_style_service import apply_style_change
from web.workspace_progress_storyatom import derive_storyatom_status
from web.routes.media_tools import _direct_graph_model, _edit_preset_payloads


def _project(tmp_path: Path, nodes: list[dict[str, Any]], scope: str = "film") -> Path:
    project = tmp_path / "project"
    graph_dir = project / "story_atom" / "sa_project" / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps({"schema": "storyatom.graph/v1.5", "nodes": nodes}),
        encoding="utf-8",
    )
    config = project / "source_files" / "onboarding_config.json"
    config.parent.mkdir(parents=True)
    config.write_text(
        json.dumps({"projectScope": scope, "projectScopes": [scope], "mediaStyle": "live_clear"}),
        encoding="utf-8",
    )
    return project


def _film_nodes(count: int = 3) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = [
        {"cid": "scene_one", "fields": {"number": 1, "title": "One"}},
        {"cid": "beat_one", "fields": {"ordinal": 1, "summary": "A turn."}},
    ]
    for index in range(1, count + 1):
        cid = f"frame_{index:04d}"
        nodes.extend(
            [
                {"cid": cid, "fields": {"delivery_order": index, "composition": cid}},
                {"cid": f"image_{cid}", "fields": {"of": cid, "prompt": f"draw {cid}"}},
                {"cid": f"video_{cid}", "fields": {"of": cid, "prompt": f"move {cid}"}},
            ]
        )
    return nodes


def test_story_atom_project_never_backfills_production_from_v5(tmp_path: Path) -> None:
    project = _project(tmp_path, _film_nodes(1))
    legacy = project / "graph" / "narrative_graph.v5.json"
    legacy.parent.mkdir(parents=True)
    legacy.write_text(
        json.dumps({"schema_version": 5, "frames": [{"frame_id": "legacy", "image_artifact_id": "legacy.png"}]}),
        encoding="utf-8",
    )

    state = load_production_state(project)

    assert state["artifacts"] == {}
    assert not (project / "graph" / "production_state.json").exists()


def test_partial_canonical_clips_advance_to_video_generation_but_not_review(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path, _film_nodes(3))
    sa = open_story_atom_graph(project)
    for picture in sa.frames():
        image = project / "frames" / f"{picture.cid}.png"
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_bytes(b"image")
        sa.stamp_image(picture.cid, image_artifact_id=f"frames/{picture.cid}.png")
    for picture in sa.frames()[:2]:
        clip = project / "video" / f"{picture.cid}.mp4"
        clip.parent.mkdir(parents=True, exist_ok=True)
        clip.write_bytes(b"video")
        sa.stamp_video(f"video_{picture.cid}", video_artifact_id=f"video/{picture.cid}.mp4")
    sa.save_production()

    facts = open_story_atom_graph(project).gate_facts()

    assert facts["expected_clip_count"] == 3
    assert facts["rendered_clip_count"] == 2
    assert facts["clips_complete"] is False
    assert derive_storyatom_status(project) == ("generating_video", 85)

    final_picture = sa.frames()[2]
    final_clip = project / "video" / f"{final_picture.cid}.mp4"
    final_clip.write_bytes(b"video")
    sa.stamp_video(
        f"video_{final_picture.cid}",
        video_artifact_id=f"video/{final_picture.cid}.mp4",
    )
    sa.save_production()
    assert derive_storyatom_status(project) == ("video_review", 92)


def test_outline_movements_do_not_impersonate_comic_layout_authoring(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "chr_0001", "fields": {"text": "Ada turns toward the window."}},
            {"cid": "cast_ada", "fields": {"name": "Ada"}},
            {"cid": "loc_shop", "fields": {"name": "Shop"}},
            {
                "cid": "mov_chr_0001_0001",
                "fields": {"action": "Ada turns toward the window."},
            },
        ],
        scope="comic",
    )

    facts = open_story_atom_graph(project).gate_facts()

    assert facts["stage3_authored"] is False
    assert facts["beats_authored"] is False
    assert facts["beats_compiled"] is False
    assert derive_storyatom_status(project) == ("skeleton_review", 20)


def test_short_story_outline_stays_at_skeleton_until_prior_gates(
    tmp_path: Path,
) -> None:
    """atom_outline writes scenes + chr_ chrono. That is not Script Review.

    Live: The Orchids Gambit (2026-08-14) finished outline, workspace said
    script_review, Approve sent gate=script, sidecar 409d
    approval_gate_out_of_sequence.
    """
    project = _project(
        tmp_path,
        [
            {"cid": "scene_0001", "fields": {"title": "The pavilion"}},
            {"cid": "chr_0001", "fields": {"text": "Mei watches Lin tend orchids."}},
            {"cid": "cast_mei", "fields": {"name": "Mei"}},
            {"cid": "loc_pavilion", "fields": {"name": "The pavilion"}},
        ],
        scope="short_story",
    )

    facts = open_story_atom_graph(project).gate_facts()
    assert facts["has_story"] is True
    assert facts["outline_authored"] is True
    assert facts["stage3_authored"] is False
    assert facts["script_authored"] is False
    assert derive_storyatom_status(project) == ("skeleton_review", 20)
    assert derive_storyatom_status(
        project, {"skeletonApprovedAt": "one"}
    ) == ("entity_review", 42)
    assert derive_storyatom_status(
        project,
        {
            "skeletonApprovedAt": "one",
            "preAssetsApprovedAt": "two",
        },
    ) == ("generating_references", 50)
    assert derive_storyatom_status(
        project,
        {
            "skeletonApprovedAt": "one",
            "preAssetsApprovedAt": "two",
            "referencesApprovedAt": "three",
        },
    ) == ("generating_script", 62)


def test_trailer_stage3_requires_authored_cuts_not_outline_scenes(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        [{"cid": "scene_0001", "fields": {"title": "Outline container"}}],
        scope="trailer",
    )
    graph_path = project / "story_atom" / "sa_project" / "graph" / "project_graph.json"

    assert open_story_atom_graph(project).stage3_authored() is False

    payload = json.loads(graph_path.read_text(encoding="utf-8"))
    payload["nodes"].append(
        {"cid": "cut_0001", "fields": {"summary": "The authored trailer cut."}}
    )
    graph_path.write_text(json.dumps(payload), encoding="utf-8")

    assert open_story_atom_graph(project).stage3_authored() is True


def test_film_stage3_opens_when_beats_are_only_in_the_store(tmp_path: Path) -> None:
    import sqlite3

    project = _project(
        tmp_path,
        [{"cid": "scene_0001", "fields": {"title": "Outline container"}}],
        scope="film",
    )
    sandbox = project / "story_atom" / "sa_project"
    con = sqlite3.connect(sandbox / "store.db")
    con.execute(
        "CREATE TABLE nodes (cid TEXT, type TEXT, is_current INTEGER, fields TEXT)"
    )
    con.execute(
        "INSERT INTO nodes VALUES ('beat_scene_0001_0001', 'beat', 1, '{\"ordinal\":1}')"
    )
    con.commit()
    con.close()

    graph = open_story_atom_graph(project)
    assert graph.stage3_authored() is True
    assert graph.gate_facts()["beats_compiled"] is True


def test_gate_facts_count_the_graph_already_loaded_on_the_handle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "scene_0001", "fields": {"title": "Scene"}},
            {"cid": "chr_0001", "fields": {"line": "A moment"}},
            {"cid": "cast_ada", "fields": {"name": "Ada"}},
        ],
        scope="short_story",
    )
    graph = open_story_atom_graph(project)

    monkeypatch.setattr(
        "pipeline.storyatom.v15_graph.load_project_graph",
        lambda _sandbox: (_ for _ in ()).throw(
            AssertionError("gate facts must reuse the handle's loaded graph")
        ),
    )

    facts = graph.gate_facts()
    assert facts["has_story"] is True
    assert facts["has_cast"] is True


def test_evt_nodes_are_film_frames_when_wave_six_did_not_write_frame_cids(
    tmp_path: Path,
) -> None:
    """SA v1.5 packages events. The still renderer must not look only for frame_.

    Live: The Orchids Gambit finished waves 6–8 with 54 evt_ and 0 frame_,
    so run_image_generation planned an empty set and Replicate was never called.
    """
    from pipeline.media.items import expected_items

    project = _project(
        tmp_path,
        [
            {
                "cid": "beat_scene_0001_0001",
                "fields": {"ordinal": 1, "summary": "Mei watches."},
            },
            {
                "cid": "evt_0001",
                "fields": {
                    "shot_description": "Mei watches Lin from the balcony.",
                    "beat_id": "beat_scene_0001_0001",
                },
            },
            {
                "cid": "evt_0002",
                "fields": {
                    "shot_description": "Lin moves an orchid pot.",
                    "beat_id": "beat_scene_0001_0001",
                },
            },
        ],
        scope="short_story",
    )
    sa = open_story_atom_graph(project)
    assert [unit.cid for unit in sa.frames()] == ["evt_0001", "evt_0002"]
    assert expected_items(sa, "frames") == ("frame:evt_0001", "frame:evt_0002")


def test_comic_layout_and_package_open_their_review_gates_in_order(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "page_0001", "fields": {"number": 1}},
            {
                "cid": "panel_0001",
                "fields": {"page_id": "page_0001", "delivery_order": 1},
            },
        ],
        scope="comic",
    )
    through_references = {
        "skeletonApprovedAt": "one",
        "preAssetsApprovedAt": "two",
        "referencesApprovedAt": "three",
    }

    facts = open_story_atom_graph(project).gate_facts()
    assert facts["stage3_authored"] is True
    assert facts["stage4_packaged"] is False
    assert derive_storyatom_status(project, through_references) == ("script_review", 66)

    through_script = {**through_references, "scriptApprovedAt": "four"}
    assert derive_storyatom_status(project, through_script) == ("generating_frames", 70)

    graph_path = project / "story_atom" / "sa_project" / "graph" / "project_graph.json"
    payload = json.loads(graph_path.read_text(encoding="utf-8"))
    payload["nodes"].append(
        {
            "cid": "image_panel_0001",
            "fields": {"of": "panel_0001", "prompt": "Draw the first panel."},
        }
    )
    graph_path.write_text(json.dumps(payload), encoding="utf-8")

    assert open_story_atom_graph(project).gate_facts()["stage4_packaged"] is True
    # Packaging is durable forward evidence, not a synthetic user approval.
    # The script gate must remain open until the operator explicitly accepts
    # it, even when the same worker attempt already built the panel package.
    assert derive_storyatom_status(project, through_references) == ("script_review", 66)
    assert derive_storyatom_status(project, through_script) == ("timeline_review", 75)
    assert derive_storyatom_status(
        project,
        {**through_script, "timelineApprovedAt": "five"},
    ) == ("generating_video", 85)


def test_comic_primary_mixed_scope_uses_the_comic_package_gate(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "page_0001", "fields": {"number": 1}},
            {
                "cid": "panel_0001",
                "fields": {"page_id": "page_0001", "delivery_order": 1},
            },
            {
                "cid": "image_panel_0001",
                "fields": {"of": "panel_0001", "prompt": "Draw it."},
            },
        ],
        scope="comic",
    )
    config_path = project / "source_files" / "onboarding_config.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    config["projectScopes"] = ["comic", "film"]
    config_path.write_text(json.dumps(config), encoding="utf-8")
    approvals = {
        "skeletonApprovedAt": "one",
        "preAssetsApprovedAt": "two",
        "referencesApprovedAt": "three",
        "scriptApprovedAt": "four",
    }

    assert open_story_atom_graph(project).gate_facts()["stage4_packaged"] is True
    assert derive_storyatom_status(project, approvals) == ("timeline_review", 75)


def test_damaged_scope_config_fails_story_atom_authoring_facts_closed(
    tmp_path: Path,
    monkeypatch,
) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "beat_0001", "fields": {"summary": "A stale beat."}},
            {"cid": "frame_0001", "fields": {"delivery_order": 1}},
            {
                "cid": "image_frame_0001",
                "fields": {"of": "frame_0001", "prompt": "Draw it."},
            },
        ],
    )

    def _broken_scope(*_args, **_kwargs):
        raise ValueError("damaged onboarding config")

    monkeypatch.setattr("pipeline.storyatom.adapter.project_scope", _broken_scope)
    graph = open_story_atom_graph(project)

    assert graph.stage3_authored() is False
    assert graph.stage4_packaged() is False
    assert derive_storyatom_status(project) is None


def test_whisper_no_progress_audit_reconciles_clip_to_dialogue_warning(
    tmp_path: Path,
) -> None:
    project = _project(tmp_path, _film_nodes(1))
    clip_rel = "video/clips/frame_0001.mp4"
    clip = project / clip_rel
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"two-second-video")
    state = empty_state()
    state["artifacts"]["video_frame_0001"] = {
        "kind": "video",
        "status": "complete",
        "video_artifact_id": clip_rel,
    }
    save_production_state(project, state)
    audit = project / "video/clips/transcripts/frame_0001_dialogue_extension.json"
    audit.parent.mkdir(parents=True)
    audit.write_text(
        json.dumps(
            [
                {
                    "segment_index": 0,
                    "completion": {
                        "status": "needs_extension",
                        "is_green": False,
                    },
                },
                {
                    "segment_index": 1,
                    "no_progress": True,
                    "completion": {
                        "status": "needs_extension",
                        "is_green": False,
                    },
                },
            ]
        ),
        encoding="utf-8",
    )

    reconciled = load_production_state(project)
    record = reconciled["artifacts"]["video_frame_0001"]

    # The audit is advisory (docs/Architecture/PIPELINE_RELIABILITY.md rule 2):
    # the durable clip stays delivered and carries the verdict as a warning.
    assert record["status"] == "complete_with_dialogue_verification_warning"
    assert record["dialogue_status"] == "dialogue_incomplete"
    assert record["dialogue_verified"] is False
    assert record["dialogue_detail"] == "no_transcript_progress"
    assert record["dialogue_audit_path"].endswith("_dialogue_extension.json")
    # Storage hydration enriches the same record; it must not erase the
    # authoritative dialogue verdict merely because an MP4 exists. The stale
    # status assignment reproduces a web replica written before dialogue
    # reconciliation; the explicit dialogue verdict is the stronger fact.
    reconciled["artifacts"]["video_frame_0001"]["status"] = "complete"
    stamp_indexed_asset(
        reconciled,
        "video_frame_0001",
        asset_kind="video_clip",
        logical_path=clip_rel,
        storage_bucket="project-assets",
        storage_object_path=f"project/{clip_rel}",
    )
    assert (
        reconciled["artifacts"]["video_frame_0001"]["status"]
        == "complete_with_dialogue_verification_warning"
    )
    # Delivered with a warning is still delivered: the next run must not
    # silently re-bill the clip. A re-roll is an explicit per-clip action.
    sa = open_story_atom_graph(project)
    assert sa.unit_is_current(sa.frames()[0], video=True) is True


def test_indexed_asset_preserves_locked_reference_status() -> None:
    cases = (
        ("user_uploaded", "ui_upload", "user_uploaded"),
        ("agent_locked", "agent_upload", "agent_locked"),
        ("complete", "ui_upload", "user_uploaded"),
        ("complete", "agent_upload", "agent_locked"),
    )
    for status, modified_by, expected in cases:
        state = empty_state()
        state["artifacts"]["cast_1"] = {
            "kind": "cast",
            "status": status,
            "image_artifact_id": "cast/composites/cast_1.png",
            "modified_by": modified_by,
        }

        stamp_indexed_asset(
            state,
            "cast_1",
            asset_kind="cast_reference",
            logical_path="cast/composites/cast_1.png",
            storage_bucket="project-assets",
            storage_object_path="projects/test/cast/composites/cast_1.png",
        )

        assert state["artifacts"]["cast_1"]["status"] == expected
        assert state["artifacts"]["cast_1"]["storage_bucket"] == "project-assets"


def test_clip_alias_does_not_clobber_a_frame_row_image_pointer() -> None:
    """A clip stamp onto a frame row must not steal the scalar image path.

    ``stamp_indexed_asset`` is called once per cid that the object maps to.
    A clip mp4 resolves to both ``clip_scene_*`` and ``frame_scene_*``. The
    frame row already owns a PNG; the map should grow the mp4 entry, but the
    scalar ``storage_object_path`` and ``kind`` stay with the still. Live
    Sinatra frames kept ``image_artifact_id`` on the PNG while the scalar
    pointed at the clip, so any consumer reading the scalar for a frame
    image received a video file.
    """
    state = empty_state()
    frame_id = "frame_scene_0001_0001"
    still = "frames/composed/frame_scene_0001_0001_gen.png"
    clip = "video/clips/clip_scene_0001_0001.mp4"
    state["artifacts"][frame_id] = {
        "kind": "image",
        "package_kind": "frame",
        "status": "complete",
        "image_artifact_id": still,
        "storage_bucket": "project-assets",
        "storage_object_path": f"project/{still}",
        "storage_objects": {
            still: {
                "storage_bucket": "project-assets",
                "storage_object_path": f"project/{still}",
            }
        },
    }

    stamp_indexed_asset(
        state,
        frame_id,
        asset_kind="video_clip",
        logical_path=clip,
        storage_bucket="project-assets",
        storage_object_path=f"project/{clip}",
    )

    row = state["artifacts"][frame_id]
    assert row["image_artifact_id"] == still
    assert row["video_artifact_id"] == clip
    assert row["kind"] == "image"
    assert row["storage_object_path"] == f"project/{still}"
    assert row["storage_objects"][still]["storage_object_path"] == f"project/{still}"
    assert row["storage_objects"][clip]["storage_object_path"] == f"project/{clip}"


def test_rendered_comic_pages_and_export_reconcile_to_complete(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "page_0001", "fields": {"number": 1}},
            {"cid": "page_0002", "fields": {"number": 2}},
            {"cid": "panel_0001", "fields": {"page_id": "page_0001"}},
            {"cid": "panel_0002", "fields": {"page_id": "page_0002"}},
        ],
        scope="comic",
    )
    sa = open_story_atom_graph(project)
    sa.stamp_page("page_0001", image_artifact_id="comic/pages/page_0001.png")
    sa.stamp_page("page_0002", image_artifact_id="comic/pages/page_0002.png")
    sa.production["artifacts"]["export_comic"] = {
        "status": "complete",
        "artifact_id": "comic/export/project_comic.pdf",
    }
    sa.save_production()

    assert derive_storyatom_status(project) == ("complete", 100)


def test_style_change_updates_production_without_mutating_v5(tmp_path: Path) -> None:
    project = _project(tmp_path, _film_nodes(1))
    v5 = project / "graph" / "narrative_graph.v5.json"
    v5.parent.mkdir(parents=True)
    v5.write_text('{"sentinel":"unchanged"}\n', encoding="utf-8")

    apply_style_change(project, "new_digital_anime")

    state = load_production_state(project)
    assert state["media_style"] == "new_digital_anime"
    assert v5.read_text(encoding="utf-8") == '{"sentinel":"unchanged"}\n'


class _ReferenceHandler:
    supports_location_grid = True

    def __init__(self) -> None:
        self.calls: list[Any] = []

    async def __aenter__(self) -> "_ReferenceHandler":
        return self

    async def __aexit__(self, *_: object) -> bool:
        return False

    async def generate(self, payload: Any) -> Any:
        self.calls.append(payload)
        path = getattr(payload, "output_path", None)
        if path is None:
            from media.paths import location_photo_grid_path

            path = Path(payload.output_dir) / location_photo_grid_path(
                payload.location_id,
                view_class=getattr(payload, "grid_role", "") or "",
            )
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"reference")
        return type("Output", (), {"image_path": path, "error": None})()


def test_reference_generation_stamps_story_atom_cids_only(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "cast_ada", "fields": {"name": "Ada"}},
            {"cid": "prop_key", "fields": {"name": "Key"}},
            {"cid": "loc_hall", "fields": {"name": "Hall"}},
        ],
    )
    handler = _ReferenceHandler()

    report = asyncio.run(
        run_reference_generation(project, handler=handler, require_spend=False)
    )

    assert report.failed == []
    assert set(report.planned) == {"cast_ada", "prop_key", "loc_hall"}
    state = load_production_state(project)
    assert set(state["artifacts"]) == {"cast_ada", "prop_key", "loc_hall"}
    assert not (project / "graph" / "narrative_graph.v5.json").exists()


def test_reference_generation_draws_described_location_and_subloc_grid(
    tmp_path: Path,
) -> None:
    project = _project(
        tmp_path,
        [
            {
                "cid": "loc_high_forest",
                "fields": {
                    "name": "High Forest",
                    "description": "braided living branches with blue-green veins",
                    "sub_locations": ["subloc_high_forest_dance_terrace"],
                },
            },
            {
                "cid": "subloc_high_forest_dance_terrace",
                "fields": {
                    "name": "dance terrace",
                    "description": "glowing bark dance floor",
                    "radial": {"000": "the descending stair", "180": "the rail"},
                },
                "edges": [{"to": "loc_high_forest", "type": "belongs_to"}],
            },
        ],
    )
    handler = _ReferenceHandler()

    report = asyncio.run(
        run_reference_generation(project, handler=handler, require_spend=False)
    )

    assert report.failed == []
    assert set(report.planned) == {
        "loc_high_forest",
        "subloc_high_forest_dance_terrace",
    }
    still = project / "locations" / "primary" / "loc_high_forest.png"
    grid = project / "locations" / "subloc_high_forest_dance_terrace_interior_grid.png"
    assert still.is_file()
    assert grid.is_file()
    still_prompt = next(
        call.prompt for call in handler.calls if getattr(call, "cast_id", "") == "loc_high_forest"
    )
    tour_prompt = next(
        call.prompt
        for call in handler.calls
        if getattr(call, "location_id", "") == "subloc_high_forest_dance_terrace"
    )
    assert "braided living branches" in still_prompt
    assert "High Forest" in still_prompt
    assert "glowing bark dance floor" in tour_prompt
    assert "descending stair" in tour_prompt
    assert "21:9 2x3" in tour_prompt
    tour_call = next(
        call
        for call in handler.calls
        if getattr(call, "location_id", "") == "subloc_high_forest_dance_terrace"
    )
    assert Path(tour_call.base_image) == still


def test_childless_location_tour_edits_the_primary_still(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {
                "cid": "loc_quay",
                "fields": {
                    "name": "Grey Reach quay",
                    "description": "wooden kiosk and brass bell",
                    "radial": {"000": "the bell", "180": "the water"},
                },
            }
        ],
    )
    handler = _ReferenceHandler()

    report = asyncio.run(
        run_reference_generation(project, handler=handler, require_spend=False)
    )

    assert report.failed == []
    still = project / "locations" / "primary" / "loc_quay.png"
    assert still.is_file()
    still_call = next(
        call
        for call in handler.calls
        if getattr(call, "cast_id", "") == "loc_quay"
    )
    tour_call = next(
        call
        for call in handler.calls
        if getattr(call, "location_id", "") == "loc_quay"
    )
    assert still_call.base_image is None
    assert Path(tour_call.base_image) == still
    assert "the bell" in tour_call.prompt


def test_location_without_multiview_skips_the_tour(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {
                "cid": "loc_hall",
                "fields": {"name": "Hall", "description": "a corridor with no wrap"},
            }
        ],
    )
    handler = _ReferenceHandler()
    report = asyncio.run(
        run_reference_generation(project, handler=handler, require_spend=False)
    )
    assert report.failed == []
    assert [getattr(call, "location_id", "") for call in handler.calls] == [""]
    still = project / "locations" / "primary" / "loc_hall.png"
    assert still.is_file()
    assert not list((project / "locations").glob("*_grid.png"))


def test_wrap_option_without_bags_still_tours(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {
                "cid": "loc_plaza",
                "fields": {"name": "Plaza", "wrap": "six radial slices"},
            }
        ],
    )
    handler = _ReferenceHandler()
    report = asyncio.run(
        run_reference_generation(project, handler=handler, require_spend=False)
    )
    assert report.failed == []
    assert any(getattr(call, "location_id", "") == "loc_plaza" for call in handler.calls)
    assert (project / "locations" / "loc_plaza_interior_grid.png").is_file()


def test_multiview_splits_grid_and_assigns_segments_to_views(tmp_path: Path) -> None:
    from PIL import Image

    from media.paths import location_photo_grid_path
    from pipeline.handlers.location_grid import ensure_location_grid_guide

    class _GridHandler(_ReferenceHandler):
        async def generate(self, payload: Any) -> Any:
            self.calls.append(payload)
            if getattr(payload, "location_id", ""):
                path = Path(payload.output_dir) / location_photo_grid_path(
                    payload.location_id,
                    view_class=getattr(payload, "grid_role", "") or "",
                )
                path.parent.mkdir(parents=True, exist_ok=True)
                guide = ensure_location_grid_guide(payload.output_dir)
                with Image.open(guide) as img:
                    Image.new("RGB", img.size, (40, 40, 40)).save(path)
                return type("Output", (), {"image_path": path, "error": None, "variant_paths": {}})()
            return await super().generate(payload)

    project = _project(
        tmp_path,
        [
            {
                "cid": "loc_loft",
                "fields": {
                    "name": "Loft",
                    "description": "a photography studio",
                    "radial": {
                        "000": "the door",
                        "060": "the side wall",
                        "120": "the far corner",
                        "180": "the window",
                        "240": "the return wall",
                        "300": "the entrance wall",
                    },
                },
            }
        ],
    )
    report = asyncio.run(
        run_reference_generation(project, handler=_GridHandler(), require_spend=False)
    )
    assert report.failed == []
    still = project / "locations" / "primary" / "loc_loft.png"
    assert still.is_file()
    state = load_production_state(project)
    row = state["artifacts"]["loc_loft"]
    assert row["image_artifact_id"] == "locations/primary/loc_loft.png"
    assert "locations/loc_loft_interior_grid.png" in row["grid_artifact_ids"]
    views = [item["view_id"] for item in row["camera_views"]]
    assert views == [
        "rad_000",
        "rad_060",
        "rad_120",
        "rad_180",
        "rad_240",
        "rad_300",
    ]
    assert row["direction_variants"]["rad_000"]["media_path"].endswith("loc_loft_rad_000.png")
    assert row["camera_views"][0]["asset_path"].endswith("loc_loft_rad_000.png")
    assert row["camera_views"][0]["label"] == "the door"
    assert (project / "locations" / "variants" / "loc_loft_rad_000.png").is_file()


def test_requested_subloc_draws_the_parent_still_first(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {
                "cid": "loc_high_forest",
                "fields": {
                    "name": "High Forest",
                    "description": "braided living branches",
                    "sub_locations": ["subloc_high_forest_dance_terrace"],
                },
            },
            {
                "cid": "subloc_high_forest_dance_terrace",
                "fields": {
                    "name": "dance terrace",
                    "description": "glowing bark dance floor",
                    "radial": {"000": "the descending stair"},
                },
                "edges": [{"to": "loc_high_forest", "type": "belongs_to"}],
            },
        ],
    )
    handler = _ReferenceHandler()

    report = asyncio.run(
        run_reference_generation(
            project,
            handler=handler,
            only=["subloc_high_forest_dance_terrace"],
            require_spend=False,
        )
    )

    assert report.failed == []
    still = project / "locations" / "primary" / "loc_high_forest.png"
    assert still.is_file()
    tour_call = next(
        call
        for call in handler.calls
        if getattr(call, "location_id", "") == "subloc_high_forest_dance_terrace"
    )
    assert Path(tour_call.base_image) == still


def test_state_reference_refuses_to_draw_without_the_base_still(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "cast_lyra", "fields": {"name": "Lyra"}},
            {
                "cid": "age_lyra_adult",
                "fields": {"cast_id": "cast_lyra", "band": "adult", "label": "Adult"},
            },
            {
                "cid": "state_lyra_party",
                "fields": {
                    "cast_id": "cast_lyra",
                    "age_id": "age_lyra_adult",
                    "wardrobe": {"top": "woven tunic"},
                },
            },
        ],
    )
    handler = _ReferenceHandler()

    report = asyncio.run(
        run_reference_generation(
            project,
            handler=handler,
            only=["state_lyra_party"],
            require_spend=False,
        )
    )

    assert any("missing base image" in str(item.get("error", "")) for item in report.failed)
    assert handler.calls == []
    assert not (project / "cast" / "variants" / "cast_lyra_age_lyra_adult_state_lyra_party.png").exists()


def test_state_reference_edits_the_age_plate_when_present(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "cast_lyra", "fields": {"name": "Lyra"}},
            {
                "cid": "age_lyra_adult",
                "fields": {"cast_id": "cast_lyra", "band": "adult", "label": "Adult"},
            },
            {
                "cid": "state_lyra_party",
                "fields": {
                    "cast_id": "cast_lyra",
                    "age_id": "age_lyra_adult",
                    "wardrobe": {"top": "woven tunic"},
                },
            },
        ],
    )
    age_plate = project / "cast" / "composites" / "cast_lyra_age_lyra_adult_ref.png"
    age_plate.parent.mkdir(parents=True)
    age_plate.write_bytes(b"age-still")
    handler = _ReferenceHandler()

    report = asyncio.run(
        run_reference_generation(
            project,
            handler=handler,
            only=["state_lyra_party"],
            require_spend=False,
        )
    )

    assert report.failed == []
    assert len(handler.calls) == 1
    assert Path(handler.calls[0].base_image) == age_plate
    assert "change the outfit of the entity" in handler.calls[0].prompt


def test_generated_chain_base_then_state_when_there_is_one_age(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "cast_ren", "fields": {"name": "Ren"}},
            {
                "cid": "age_ren_adult",
                "fields": {
                    "cast_id": "cast_ren",
                    "band": "adult",
                    "label": "Adult",
                },
            },
            {
                "cid": "state_ren_in_rain",
                "fields": {
                    "cast_id": "cast_ren",
                    "age_id": "age_ren_adult",
                    "wardrobe": {"top": "green cloak"},
                },
            },
        ],
    )
    handler = _ReferenceHandler()

    report = asyncio.run(
        run_reference_generation(project, handler=handler, require_spend=False)
    )

    assert report.failed == []
    base_call = next(
        call
        for call in handler.calls
        # Provider writes are revision-staged until the post-call authority
        # check succeeds, so the transient output filename is intentionally
        # not the canonical project-head filename. Identify the semantic base
        # operation by its unconditioned input instead.
        if getattr(call, "cast_id", "") == "cast_ren"
        and getattr(call, "base_image", None) is None
    )
    age_calls = [
        call
        for call in handler.calls
        if getattr(call, "output_path", None)
        and "age_ren_adult" in Path(call.output_path).name
        and "state_" not in Path(call.output_path).name
    ]
    state_call = next(
        call
        for call in handler.calls
        if getattr(call, "output_path", None)
        and "state_ren_in_rain" in Path(call.output_path).name
    )
    assert base_call.base_image is None
    assert age_calls == []
    assert (project / "cast" / "composites" / "cast_ren_ref.png").is_file()
    assert Path(state_call.base_image) == project / "cast" / "composites" / "cast_ren_ref.png"
    assert "change the outfit of the entity" in state_call.prompt
    assert "different age of life" not in state_call.prompt


def test_multi_age_state_edits_the_age_plate_not_the_base(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "cast_lyra", "fields": {"name": "Lyra"}},
            {
                "cid": "age_lyra_child",
                "fields": {"cast_id": "cast_lyra", "band": "child", "label": "Child"},
            },
            {
                "cid": "age_lyra_adult",
                "fields": {"cast_id": "cast_lyra", "band": "adult", "label": "Adult"},
            },
            {
                "cid": "state_lyra_party",
                "fields": {
                    "cast_id": "cast_lyra",
                    "age_id": "age_lyra_child",
                    "wardrobe": {"top": "woven tunic"},
                },
            },
        ],
    )
    composite = project / "cast" / "composites" / "cast_lyra_ref.png"
    age_plate = project / "cast" / "composites" / "cast_lyra_age_lyra_child_ref.png"
    composite.parent.mkdir(parents=True)
    composite.write_bytes(b"base-still")
    age_plate.write_bytes(b"child-still")
    handler = _ReferenceHandler()

    report = asyncio.run(
        run_reference_generation(
            project,
            handler=handler,
            only=["state_lyra_party"],
            require_spend=False,
        )
    )

    assert report.failed == []
    assert len(handler.calls) == 1
    assert Path(handler.calls[0].base_image) == age_plate


def test_frame_reference_ids_resolve_place_and_keep_extras(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "cast_lyra", "fields": {"name": "Lyra"}},
            {"cid": "xtr_cook", "fields": {"name": "cook"}},
            {"cid": "subloc_high_forest_dance_terrace", "fields": {"name": "dance terrace"}},
            {
                "cid": "panel_0001",
                "fields": {
                    "cast_age_state": ["cast_lyra at age_lyra_adult in state_lyra_high_forest_party"],
                    "extras": ["xtr_cook"],
                    "location": "rad_180",
                    "edges": [{"type": "views", "to": "rad_180"}],
                },
            },
            {
                "cid": "rad_180",
                "fields": {"name": "rail"},
                "edges": [{"type": "belongs_to", "to": "subloc_high_forest_dance_terrace"}],
            },
            {
                "cid": "image_panel_0001",
                "fields": {"of": "panel_0001", "prompt": "Lyra dances"},
            },
        ],
        scope="comic",
    )
    sa = open_story_atom_graph(project)
    panels = sa.panels()
    assert panels
    ids = sa.frame_reference_ids(panels[0])
    assert ids["location"] == "subloc_high_forest_dance_terrace"
    cast_ids = {entry["cast_id"] for entry in ids["cast"]}
    assert "cast_lyra" in cast_ids
    assert "xtr_cook" in cast_ids


def test_native_restyle_keeps_still_current_and_invalidates_clip(tmp_path: Path) -> None:
    project = _project(tmp_path, _film_nodes(1))
    sa = open_story_atom_graph(project)
    picture = sa.frames()[0]
    image = project / "frames" / "composed" / f"{picture.cid}.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"before")
    sa.stamp_image(
        picture.cid,
        image_artifact_id=image.relative_to(project).as_posix(),
        input_hash=sa.unit_input_hash(picture),
    )
    sa.stamp_video(
        f"video_{picture.cid}",
        video_artifact_id=f"video/clips/{picture.cid}.mp4",
        input_hash=sa.unit_input_hash(picture, video=True),
    )
    sa.save_production()

    class RestyleHandler(_ReferenceHandler):
        async def generate(self, payload: Any) -> Any:
            payload.output_path.write_bytes(b"after")
            return type("Output", (), {"image_path": payload.output_path, "error": None})()

    report = asyncio.run(
        run_media_restyle(
            project,
            handler=RestyleHandler(),
            require_spend=False,
        )
    )
    after = open_story_atom_graph(project)

    assert report.failed == []
    assert image.read_bytes() == b"after"
    assert after.unit_is_current(after.frames()[0]) is True
    assert after.unit_is_current(after.frames()[0], video=True) is False


def test_edit_presets_read_visible_entities_from_story_atom_not_v5(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        [
            {"cid": "cast_ada", "fields": {"name": "Ada", "station": "Navigator"}},
            {
                "cid": "frame_0001",
                "fields": {"composition": "Ada studies the stars", "subjects": ["cast_ada"]},
            },
            {"cid": "image_frame_0001", "fields": {"of": "frame_0001", "prompt": "Ada"}},
        ],
    )
    v5 = project / "graph" / "narrative_graph.v5.json"
    v5.parent.mkdir(parents=True)
    v5.write_text('{"schema_version":5,"cast":[]}', encoding="utf-8")

    presets = _edit_preset_payloads(project, "frame_0001")
    replace = next(item for item in presets if item["preset_id"] == "replace_entity")

    assert _direct_graph_model(project) is None
    assert replace["prompt_candidates"][0]["entity_id"] == "cast_ada"
    assert replace["prompt_candidates"][0]["entity_name"] == "Ada"
