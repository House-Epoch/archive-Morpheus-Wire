from __future__ import annotations

import json

from web import workspace_api, workspace_timeline
from pipeline.storyatom.production_state import empty_state, save_production_state
from web.workspace_sockets import surface_for_project


def _touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"media")


def _write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_workspace_api_reexports_timeline_helpers_for_compatibility():
    helper_names = [
        "_build_beat_frame_sets",
        "_build_storyboard_frames",
        "_build_timeline_frames",
        "_materialized_manifest_frames",
        "_prompt_path",
        "_prop_ids_for_frame",
        "_sequence_for_frame",
        "_visible_cast_ids_for_frame",
    ]

    for helper_name in helper_names:
        assert getattr(workspace_api, helper_name) is getattr(workspace_timeline, helper_name)


def test_sequence_and_frame_presence_helpers():
    graph = {
        "frames": {
            "f_001": {
                "cast_visible": [
                    {"cast_id": "cast_nova", "frame_role": "foreground"},
                    {"cast_id": "cast_nova", "frame_role": "foreground"},
                    {"cast_id": "cast_echo", "frame_role": "referenced"},
                ],
                "prop_visible": [
                    {"prop_id": "prop_signal"},
                    {"prop_id": "prop_signal"},
                    {"prop_id": "prop_key"},
                ],
            }
        }
    }

    assert workspace_timeline._sequence_for_frame({"sequenceIndex": "4"}, 9) == 4
    assert workspace_timeline._sequence_for_frame({"sequenceIndex": "bad"}, 9) == 9
    assert workspace_timeline._visible_cast_ids_for_frame(graph, "f_001") == ["cast_nova"]
    assert workspace_timeline._prop_ids_for_frame(graph, "f_001") == ["prop_key", "prop_signal"]


def test_materialized_manifest_frames_merge_graph_storage_and_graph_only_frames():
    graph = {
        "frame_order": ["f_001", "f_002"],
        "scenes": {"scene_1": {"cast_present": ["cast_scene"]}},
        "frames": {
            "f_001": {
                "composed_image_path": "frames/composed/f_001_gen.png",
                "storage_object_path": "storage/frames/f_001.png",
                "video_storage_object_path": "storage/video/f_001.mp4",
            },
            "f_002": {
                "scene_id": "scene_1",
                "sequence_index": 2,
                "location_id": "loc_rooftop",
                "source_text": "Graph-only frame.",
                "dialogue_ids": ["dlg_001"],
                "cast_visible": [{"cast_id": "cast_nova", "frame_role": "foreground"}],
                "prop_visible": [{"prop_id": "prop_signal"}],
                "composed_image_path": "frames/composed/f_002_gen.png",
            },
        },
    }
    manifest = {"frames": [{"frameId": "f_001", "sequenceIndex": 1}]}

    frames = workspace_timeline._materialized_manifest_frames(manifest, graph)

    assert frames[0]["generatedImagePath"] == "frames/composed/f_001_gen.png"
    assert frames[0]["storage_object_path"] == "storage/frames/f_001.png"
    assert frames[0]["video_storage_object_path"] == "storage/video/f_001.mp4"
    assert frames[1]["frameId"] == "f_002"
    assert frames[1]["castIds"] == ["cast_nova"]
    assert frames[1]["propIds"] == ["prop_signal"]
    assert frames[1]["dialogueRef"] == "dlg_001"


def test_materialized_manifest_frames_reads_frame_owned_dialogue_coordinates():
    graph = {
        "frame_order": ["f_001"],
        "frames": {
            "f_001": {
                "frame_id": "f_001",
                "scene_id": "scene_1",
                "sequence_index": 1,
                "dialogue": [
                    {
                        "speaker_tag": "Nova",
                        "cast_id": "cast_nova",
                        "text": "Coordinates should feed the UI.",
                        "text_coordinate": "dlg_f_001_01",
                    }
                ],
            },
        },
    }

    frames = workspace_timeline._materialized_manifest_frames({"frames": []}, graph)

    assert frames[0]["dialogueIds"] == ["dlg_f_001_01"]
    assert frames[0]["dialogueRef"] == "dlg_f_001_01"


def test_build_timeline_frames_uses_graph_prompts_and_storage_paths(tmp_path):
    _write_json(
        tmp_path / "graph/narrative_graph.json",
        {
            "frame_order": ["f_001"],
            "frames": {
                "f_001": {
                    "scene_id": "scene_1",
                    "sequence_index": 1,
                    "source_text": "Graph source text.",
                    "suggested_duration": 4,
                    "dialogue_ids": ["dlg_001", "dlg_002"],
                    "composed_image_path": "frames/composed/f_001_gen.png",
                    "storage_object_path": "storage/frames/f_001.png",
                    "video_storage_object_path": "storage/video/f_001.webm",
                }
            },
        },
    )
    _write_json(tmp_path / "frames/prompts/f_001_image.json", {"prompt": "Prompt from file."})
    _write_json(tmp_path / "video/prompts/f_001_video.json", {"duration": 7})

    frames = workspace_timeline._build_timeline_frames(tmp_path, {"frames": []})

    assert len(frames) == 1
    assert frames[0]["id"] == "f_001"
    assert frames[0]["sceneId"] == "scene_1"
    assert frames[0]["prompt"] == "Prompt from file."
    assert frames[0]["status"] == "complete"
    assert frames[0]["duration"] == 7.0
    assert frames[0]["dialogueId"] == "dlg_001"
    assert frames[0]["dialogueIds"] == ["dlg_001", "dlg_002"]
    assert frames[0]["imageUrl"] == f"/api/projects/{tmp_path.name}/file/frames/composed/f_001_gen.png"
    assert frames[0]["videoPath"] == "video/clips/f_001.webm"


def test_declared_missing_frame_renders_pending_without_broken_media_url(tmp_path):
    manifest = {
        "frames": [
            {
                "frameId": "f_missing",
                "sequenceIndex": 1,
                "generatedImagePath": "frames/composed/f_missing_gen.png",
            }
        ]
    }

    frames = workspace_timeline._build_timeline_frames(tmp_path, manifest)

    assert frames[0]["status"] == "pending"
    assert frames[0]["imageUrl"] is None
    assert frames[0]["thumbnailUrl"] is None
    assert frames[0]["imagePath"] == "frames/composed/f_missing_gen.png"


def test_story_atom_production_path_populates_the_frame_and_video_urls(tmp_path):
    _write_json(
        tmp_path / "story_atom/sw/graph/project_graph.json",
        {
            "schema": "storyatom.graph/v1.5",
            "nodes": [
                {
                    "cid": "frame_scene_0001_0001",
                    "fields": {"delivery_order": 1, "composition": "shore at dawn"},
                },
                {
                    "cid": "image_frame_scene_0001_0001",
                    "fields": {"of": "frame_scene_0001_0001", "prompt": "shore at dawn"},
                },
                {
                    "cid": "video_frame_scene_0001_0001",
                    "fields": {"of": "frame_scene_0001_0001", "prompt": "slow push"},
                },
            ],
        },
    )
    image_rel = "frames/composed/translated_frame_scene_0001_0001_gen.png"
    video_rel = "video/clips/translated_frame_scene_0001_0001.mp4"
    _touch(tmp_path / image_rel)
    _touch(tmp_path / video_rel)
    state = empty_state()
    state["artifacts"] = {
        "frame_scene_0001_0001": {
            "kind": "image",
            "status": "complete",
            "image_artifact_id": image_rel,
        },
        "video_frame_scene_0001_0001": {
            "kind": "video",
            "status": "complete",
            "video_artifact_id": video_rel,
        },
    }
    save_production_state(tmp_path, state)

    media_surface = surface_for_project(tmp_path, "media")
    frames = workspace_timeline._build_timeline_frames(
        tmp_path,
        {},
        media_surface=media_surface,
        script_surface=surface_for_project(tmp_path, "script"),
    )

    assert len(frames) == 1
    assert frames[0]["status"] == "complete"
    assert image_rel in frames[0]["imageUrl"]
    assert frames[0]["imagePath"] == image_rel
    assert video_rel in frames[0]["videoUrl"]


def test_build_storyboard_frames_projects_timeline_status_and_shot_type(tmp_path):
    _touch(tmp_path / "frames/composed/f_001.png")
    manifest = {
        "frames": [
            {
                "frameId": "f_001",
                "sequenceIndex": 2,
                "sceneId": "scene_1",
                "generatedImagePath": "frames/composed/f_001.png",
                "narrativeBeat": "A rooftop signal blinks.",
                "shotDescription": "close-up | signal light",
            }
        ]
    }

    storyboard = workspace_timeline._build_storyboard_frames(tmp_path, manifest)

    assert storyboard[0] == {
        "id": "f_001",
        "sceneId": "scene_1",
        "sequence": 1,
        "description": "A rooftop signal blinks.",
        "prompt": "close-up | signal light",
        "shotDescription": "close-up | signal light",
        "beatId": "scene_1",
        "locationId": "",
        "sublocationId": "",
        "castIds": [],
        "propIds": [],
        "dialogueIds": [],
        "shotType": "Frame",
        # The authored Story Atom node travels with the storyboard record,
        # because the Frames tab renders these and not the timeline ones. This
        # manifest has no Story Atom graph behind it, so it arrives empty.
        "storyAtom": {},
        "imageUrl": storyboard[0]["imageUrl"],
        "thumbnailUrl": storyboard[0]["thumbnailUrl"],
        "status": "approved",
    }
    assert storyboard[0]["imageUrl"].startswith(f"/api/projects/{tmp_path.name}/file/frames/composed/f_001.png?v=")


def test_authored_frames_group_by_semantic_beat_and_persist_one_hero(tmp_path):
    frames = {}
    for index in range(1, 7):
        frame_id = f"f_{index:03d}"
        rel = f"frames/composed/{frame_id}.png"
        _touch(tmp_path / rel)
        frames[frame_id] = {
            "frame_id": frame_id,
            "scene_id": "scene_1",
            "parent_beat_id": "beat_1",
            "sequence_index": index,
            "composed_image_path": rel,
        }
    _write_json(
        tmp_path / "graph/narrative_graph.json",
        {"frame_order": list(frames), "frames": frames},
    )
    _write_json(
        tmp_path / "logs/ui_timeline_overrides.json",
        {"heroFrameByBeat": {"beat_1": "f_004"}},
    )

    timeline = workspace_timeline._build_timeline_frames(tmp_path, {"frames": []})
    beat_sets = workspace_timeline._build_beat_frame_sets(timeline)

    assert [frame["beatId"] for frame in timeline] == ["beat_1"] * 6
    assert [frame["cameraOrdinal"] for frame in timeline] == [0, 0, 0, 0, 0, 0]
    assert [frame["id"] for frame in timeline if frame["isHero"]] == ["f_004"]
    assert beat_sets == [
        {
            "beatId": "beat_1",
                "sequence": 1,
                "sceneId": "scene_1",
                "sceneOrdinal": 0,
                "beatOrdinal": 1,
                "frameIds": [f"f_{index:03d}" for index in range(1, 7)],
            "selectedFrameId": "f_004",
            "expectedFrameCount": 6,
            "readyFrameCount": 6,
            "boardApproved": True,
            "ready": True,
        }
    ]


def test_comic_page_thumbnails_are_portrait_not_the_frame_tile_shape(tmp_path):
    """A page is drawn 3:4; the 16:9 timeline-tile default would crop it.

    project_thumbnail_url defaults to 200x113 `cover` -- the frame-tile policy.
    Applied to a comic page that is exactly the wrong aspect, so every page in
    the strip would be a letterboxed middle band of the real drawing.
    """
    # The projection reads the legacy mirror the v5 dual-write produces
    # (persistence/graph_snapshots.py), which is where `pages` reaches Studio.
    _write_json(
        tmp_path / "graph/narrative_graph.json",
        {
            "schema_version": 5,
            "project": {
                "project_id": tmp_path.name,
                "scope": "comic",
                "pipeline_engine": "ensemble_v0_2_1",
            },
            "pages": [
                {
                    "page_id": "page_001",
                    "scene_id": "scene_001",
                    "number": 1,
                    "beat_ids": ["beat_1"],
                    "frame_ids": ["frame_1"],
                    "media_artifact_id": "comic/pages/page_001.png",
                    "render_status": "complete",
                }
            ],
        },
    )
    (tmp_path / "comic/pages").mkdir(parents=True, exist_ok=True)
    (tmp_path / "comic/pages/page_001.png").write_bytes(b"png")

    pages = workspace_timeline._build_comic_pages(tmp_path)

    assert len(pages) == 1
    thumb = pages[0]["thumbnailUrl"]
    assert "w=240" in thumb and "h=320" in thumb, thumb
    # The frame-tile default must not survive here.
    assert "w=200" not in thumb and "h=113" not in thumb, thumb
    # The full-size page still points at the real file (plus its cache-buster).
    assert "/file/comic/pages/page_001.png" in pages[0]["imageUrl"]


def test_comic_page_panel_count_falls_back_to_its_beats(tmp_path):
    """A beats-authored page reports the panels it is actually drawn from.

    `page_panel_frame_ids` -- the single definition of what a page renders and
    what the pages spend plan prices -- falls back to the page's beats'
    timeline-curated frames when `frame_ids` is empty. The read model emitted
    the raw `frame_ids` field instead, so such a page reached the studio with
    `frameIds: []` and its card read "0 panels" under a page that had just been
    drawn from three of them.
    """
    _write_json(
        tmp_path / "graph/narrative_graph.json",
        {
            "schema_version": 5,
            "project": {
                "project_id": tmp_path.name,
                "scope": "comic",
                "pipeline_engine": "ensemble_v0_2_1",
            },
            "beats": [
                {
                    "beat_id": "beat_1",
                    "frame_ids": ["frame_a", "frame_b"],
                    "timeline_slot": {"frames": [{"frame_id": "frame_a"}, {"frame_id": "frame_b"}]},
                },
                {
                    "beat_id": "beat_2",
                    "frame_ids": ["frame_c"],
                    "timeline_slot": {"frames": [{"frame_id": "frame_c"}]},
                },
            ],
            "pages": [
                {
                    "page_id": "page_001",
                    "scene_id": "scene_001",
                    "number": 1,
                    "beat_ids": ["beat_1", "beat_2"],
                    # No authored frame_ids: the panels come from the beats.
                    "frame_ids": [],
                    "media_artifact_id": "comic/pages/page_001.png",
                    "render_status": "complete",
                }
            ],
        },
    )
    (tmp_path / "comic/pages").mkdir(parents=True, exist_ok=True)
    (tmp_path / "comic/pages/page_001.png").write_bytes(b"png")

    pages = workspace_timeline._build_comic_pages(tmp_path)

    assert [page["frameIds"] for page in pages] == [["frame_a", "frame_b", "frame_c"]]


def test_comic_page_authored_panels_still_win(tmp_path):
    # The fallback must stay a fallback: an authored panel list is the page's
    # own composition and must not be widened by its beats.
    _write_json(
        tmp_path / "graph/narrative_graph.json",
        {
            "schema_version": 5,
            "project": {
                "project_id": tmp_path.name,
                "scope": "comic",
                "pipeline_engine": "ensemble_v0_2_1",
            },
            "beats": [
                {
                    "beat_id": "beat_1",
                    "frame_ids": ["frame_a", "frame_b"],
                    "timeline_slot": {"frames": [{"frame_id": "frame_a"}, {"frame_id": "frame_b"}]},
                }
            ],
            "pages": [
                {
                    "page_id": "page_001",
                    "scene_id": "scene_001",
                    "number": 1,
                    "beat_ids": ["beat_1"],
                    "frame_ids": ["frame_b"],
                    "media_artifact_id": "comic/pages/page_001.png",
                    "render_status": "complete",
                }
            ],
        },
    )
    (tmp_path / "comic/pages").mkdir(parents=True, exist_ok=True)
    (tmp_path / "comic/pages/page_001.png").write_bytes(b"png")

    pages = workspace_timeline._build_comic_pages(tmp_path)

    assert [page["frameIds"] for page in pages] == [["frame_b"]]


def test_story_atom_socket_page_includes_its_native_panels(tmp_path):
    sandbox = tmp_path / "story_atom" / "sw_test" / "graph"
    _write_json(
        sandbox / "project_graph.json",
        {
            "schema": "storyatom.graph/v1.5",
            "nodes": [
                {"cid": "page_0001", "fields": {"number": 1}},
                {
                    "cid": "panel_page_0001_0001",
                    "fields": {
                        "page_id": "page_0001",
                        "beat_id": "beat_0001",
                        "delivery_order": 1,
                    },
                },
                {
                    "cid": "panel_page_0001_0002",
                    "fields": {
                        "page_id": "page_0001",
                        "beat_id": "beat_0001",
                        "delivery_order": 2,
                    },
                },
            ],
        },
    )
    state = empty_state()
    state["artifacts"]["page_0001"] = {
        "kind": "comic_page",
        "status": "complete",
        "image_artifact_id": "comic/pages/page_0001.png",
    }
    save_production_state(tmp_path, state)

    pages = workspace_timeline._build_comic_pages(
        tmp_path,
        media_surface={
            "ready": True,
            "values": {"media.pages": [{"id": "page_0001", "number": 1}]},
        },
    )

    assert pages[0]["frameIds"] == [
        "panel_page_0001_0001",
        "panel_page_0001_0002",
    ]
    assert pages[0]["beatIds"] == ["beat_0001"]


def test_comic_pages_fall_back_to_durable_production_when_graph_is_unreadable(tmp_path):
    """Paid page images remain visible on a cold replica without sockets."""
    state = empty_state()
    state["artifacts"] = {
        "page_010": {
            "kind": "comic_page",
            "status": "complete",
            "image_artifact_id": "comic/pages/page_010.png",
        },
        "page_002": {
            "kind": "comic_page",
            "status": "complete",
            "image_artifact_id": "comic/pages/page_002.png",
        },
    }
    save_production_state(tmp_path, state)

    pages = workspace_timeline._build_comic_pages(
        tmp_path,
        media_surface={"ready": False, "values": {}},
    )

    assert [page["id"] for page in pages] == ["page_002", "page_010"]
    assert [page["number"] for page in pages] == [2, 10]
    assert pages[0]["imageUrl"].endswith("/file/comic/pages/page_002.png")
    assert "w=240" in pages[0]["thumbnailUrl"]
    assert "h=320" in pages[0]["thumbnailUrl"]


def test_story_atom_event_pictures_appear_when_frame_nodes_are_absent(tmp_path):
    """Film graphs that authored evt_ stills must still fill the timeline.

    media.frames only reads frame_ sockets. Live Orchids-style projects
    packaged events and zero frame_ nodes, so the strip showed nothing.
    """
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    _write_json(
        tmp_path / "story_atom/sw/graph/project_graph.json",
        {
            "schema": "storyatom.graph/v1.5",
            "nodes": [
                {
                    "cid": "evt_beat_scene_0001_0001_0001",
                    "fields": {
                        "delivery_order": 1,
                        "composition": "door opens",
                        "evt_id": "evt_beat_scene_0001_0001_0001",
                    },
                },
                {
                    "cid": "evt_beat_scene_0001_0001_0002",
                    "fields": {
                        "delivery_order": 2,
                        "composition": "she steps in",
                        "evt_id": "evt_beat_scene_0001_0001_0002",
                    },
                },
                {
                    "cid": "image_evt_beat_scene_0001_0001_0001",
                    "fields": {"of": "evt_beat_scene_0001_0001_0001", "prompt": "door"},
                },
                {
                    "cid": "image_evt_beat_scene_0001_0001_0002",
                    "fields": {"of": "evt_beat_scene_0001_0001_0002", "prompt": "step"},
                },
            ],
        },
    )
    first = "frames/composed/evt_beat_scene_0001_0001_0001_gen.png"
    second = "frames/composed/evt_beat_scene_0001_0001_0002_gen.png"
    _touch(tmp_path / first)
    _touch(tmp_path / second)
    state = empty_state()
    state["artifacts"] = {
        "evt_beat_scene_0001_0001_0001": {
            "kind": "image",
            "status": "complete",
            "image_artifact_id": first,
        },
        "evt_beat_scene_0001_0001_0002": {
            "kind": "image",
            "status": "complete",
            "image_artifact_id": second,
        },
    }
    save_production_state(tmp_path, state)
    _write_json(
        tmp_path / "story_atom/sw/graph/generation_packages.json",
        {
            "format": HANDOFF_FORMAT,
            "authoring_revision": "rev-evt",
            "families": [],
            "package_count": 0,
            "packages": [],
            "gaps": [],
        },
    )

    media_surface = surface_for_project(tmp_path, "media")
    frames = workspace_timeline._build_timeline_frames(
        tmp_path,
        {},
        media_surface=media_surface,
        script_surface=surface_for_project(tmp_path, "script"),
    )

    assert [frame["id"] for frame in frames] == [
        "evt_beat_scene_0001_0001_0001",
        "evt_beat_scene_0001_0001_0002",
    ]
    assert first in (frames[0]["imageUrl"] or "")
    assert second in (frames[1]["imageUrl"] or "")


def test_consumed_clip_video_paints_every_owned_frame(tmp_path):
    """A clip that owns three stills must show on all three timeline cells.

    Hero-only overlays used to attach the mp4 to the opening frame. Video
    view then skipped the later owned stills.
    """
    from pipeline.storyatom.packages.reader import HANDOFF_FORMAT

    nodes = []
    for index in range(1, 4):
        frame_id = f"frame_scene_0001_000{index}"
        nodes.append(
            {
                "cid": frame_id,
                "fields": {"delivery_order": index, "composition": f"shot {index}"},
            }
        )
        nodes.append(
            {
                "cid": f"image_{frame_id}",
                "fields": {"of": frame_id, "prompt": f"shot {index}"},
            }
        )
    _write_json(
        tmp_path / "story_atom/sw/graph/project_graph.json",
        {"schema": "storyatom.graph/v1.5", "nodes": nodes},
    )
    clip_rel = "video/clips/clip_scene_0001_0001.mp4"
    _touch(tmp_path / clip_rel)
    for index in range(1, 4):
        _touch(tmp_path / f"frames/composed/frame_scene_0001_000{index}_gen.png")
    state = empty_state()
    state["artifacts"] = {
        "clip_scene_0001_0001": {
            "kind": "video",
            "status": "complete",
            "video_artifact_id": clip_rel,
        }
    }
    for index in range(1, 4):
        frame_id = f"frame_scene_0001_000{index}"
        state["artifacts"][frame_id] = {
            "kind": "image",
            "status": "complete",
            "image_artifact_id": f"frames/composed/{frame_id}_gen.png",
        }
    save_production_state(tmp_path, state)
    _write_json(
        tmp_path / "story_atom/sw/graph/generation_packages.json",
        {
            "format": HANDOFF_FORMAT,
            "authoring_revision": "rev-clip",
            "families": ["clip"],
            "package_count": 1,
            "packages": [
                {
                    "schema": "storyatom.video_generation.v2",
                    "package_kind": "clip",
                    "package_id": "clip_scene_0001_0001",
                    "clip_id": "clip_scene_0001_0001",
                    "sequence": 1,
                    "provider_ready": True,
                    "frames": [
                        {"frame_id": "frame_scene_0001_0001", "role": "opening_anchor", "order": 1},
                        {"frame_id": "frame_scene_0001_0002", "role": "intermediate_anchor", "order": 2},
                        {"frame_id": "frame_scene_0001_0003", "role": "terminal_anchor", "order": 3},
                    ],
                    "frames_consumed": [
                        "frame_scene_0001_0001",
                        "frame_scene_0001_0002",
                        "frame_scene_0001_0003",
                    ],
                    "references": {"required": [], "optional": []},
                }
            ],
            "gaps": [],
        },
    )

    media_surface = surface_for_project(tmp_path, "media")
    frames = workspace_timeline._build_timeline_frames(
        tmp_path,
        {},
        media_surface=media_surface,
        script_surface=surface_for_project(tmp_path, "script"),
    )

    assert [frame["id"] for frame in frames] == [
        "frame_scene_0001_0001",
        "frame_scene_0001_0002",
        "frame_scene_0001_0003",
    ]
    assert all(clip_rel in (frame["videoUrl"] or "") for frame in frames)
    assert frames[0]["videoPushFrameIds"] == [
        "frame_scene_0001_0001",
        "frame_scene_0001_0002",
        "frame_scene_0001_0003",
    ]
    assert frames[0]["videoPushSpan"] == 3


def test_v2_package_duration_reaches_timeline_before_media_is_ready() -> None:
    frame_id = "frame_scene_0001_0001"
    graph = {
        "frames": {frame_id: {"id": frame_id}},
        "packages": [
            {
                "schema": "storyatom.video_generation.v2",
                "package_kind": "clip",
                "clip_id": "clip_scene_0001_0001",
                "frames_consumed": [frame_id],
                "duration_s": 2,
            }
        ],
        "production_state": {"artifacts": {}},
    }
    timeline = [{"id": frame_id, "sequence": 1, "duration": 5}]

    workspace_timeline._annotate_planned_video_clips(timeline, graph)

    assert timeline[0]["videoPushDuration"] == 2.0
    assert timeline[0]["videoGenerationStatus"] == "pending"


def test_timeline_frame_carries_the_advisory_dialogue_warning(tmp_path):
    """A delivered clip whose line did not verify is badged, not hidden or failed.

    docs/Architecture/PIPELINE_RELIABILITY.md rule 2: the Whisper verdict is
    advisory. The timeline payload must expose it so the Studio can badge the
    clip and offer a re-roll; a clean clip carries no warning.
    """
    _write_json(
        tmp_path / "story_atom/sw/graph/project_graph.json",
        {
            "schema": "storyatom.graph/v1.5",
            "nodes": [
                {"cid": "frame_scene_0001_0001", "fields": {"delivery_order": 1}},
                {"cid": "frame_scene_0001_0002", "fields": {"delivery_order": 2}},
                {
                    "cid": "image_frame_scene_0001_0001",
                    "fields": {"of": "frame_scene_0001_0001", "prompt": "a"},
                },
                {
                    "cid": "image_frame_scene_0001_0002",
                    "fields": {"of": "frame_scene_0001_0002", "prompt": "b"},
                },
                {
                    "cid": "video_frame_scene_0001_0001",
                    "fields": {"of": "frame_scene_0001_0001", "prompt": "push"},
                },
                {
                    "cid": "video_frame_scene_0001_0002",
                    "fields": {"of": "frame_scene_0001_0002", "prompt": "pull"},
                },
            ],
        },
    )
    warned_rel = "video/clips/translated_frame_scene_0001_0001.mp4"
    clean_rel = "video/clips/translated_frame_scene_0001_0002.mp4"
    _touch(tmp_path / warned_rel)
    _touch(tmp_path / clean_rel)
    state = empty_state()
    state["artifacts"] = {
        "video_frame_scene_0001_0001": {
            "kind": "video",
            "status": "complete_with_dialogue_verification_warning",
            "video_artifact_id": warned_rel,
            "dialogue_status": "dialogue_incomplete",
            "dialogue_verified": False,
            "dialogue_warning": "no_transcript_progress: needs_extension",
        },
        "video_frame_scene_0001_0002": {
            "kind": "video",
            "status": "complete",
            "video_artifact_id": clean_rel,
            "dialogue_status": "complete",
            "dialogue_verified": True,
        },
    }
    save_production_state(tmp_path, state)

    frames = workspace_timeline._build_timeline_frames(
        tmp_path,
        {},
        media_surface=surface_for_project(tmp_path, "media"),
        script_surface=surface_for_project(tmp_path, "script"),
    )
    by_id = {frame["id"]: frame for frame in frames}
    warned = by_id["frame_scene_0001_0001"]
    clean = by_id["frame_scene_0001_0002"]

    assert warned_rel in warned["videoUrl"]
    assert warned["videoDialogueStatus"] == "dialogue_incomplete"
    assert warned["videoDialogueWarning"] == "no_transcript_progress: needs_extension"
    assert clean_rel in clean["videoUrl"]
    assert clean["videoDialogueWarning"] == ""
