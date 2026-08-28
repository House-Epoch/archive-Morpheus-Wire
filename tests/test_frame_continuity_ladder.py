from __future__ import annotations

from pathlib import Path

from PIL import Image

from pipeline.handlers.reference_pack import build_reference_pack
from pipeline.frame_continuity import (
    location_reference_path,
    apply_frame_continuity_ladder,
    existing_frame_image_reuse_reason,
    prior_frame_ladder_references,
)
from tests.test_pipeline_smoke_e2e import build_live_smoke_graph
from workers.supabase_pipeline_worker import JobProgressState


def _write_frame(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (640, 360), (30, 60, 90))
    pixels = image.load()
    for x in range(0, 640, 8):
        for y in range(0, 360, 8):
            pixels[x, y] = ((x * 3) % 255, (y * 5) % 255, (x + y) % 255)
    image.save(path, format="PNG")


def test_selects_up_to_four_immediate_prior_frames_as_ladder_references(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    graph.frames["f_001"].status = "image_composed"
    graph.frames["f_001"].composed_image_path = "frames/composed/f_001_gen.png"
    graph.frames["f_002"].status = "image_composed"
    graph.frames["f_002"].composed_image_path = "frames/composed/f_002_gen.png"

    for idx in range(3, 7):
        frame_id = f"f_{idx:03d}"
        previous_id = f"f_{idx - 1:03d}"
        graph.frames[frame_id] = graph.frames[previous_id].model_copy(
            update={
                "frame_id": frame_id,
                "sequence_index": idx,
                "previous_frame_id": previous_id,
                "next_frame_id": f"f_{idx + 1:03d}" if idx < 6 else None,
                "composed_image_path": f"frames/composed/{frame_id}_gen.png",
                "status": "pending" if idx == 6 else "image_composed",
            }
        )
    graph.frame_order = [f"f_{idx:03d}" for idx in range(1, 7)]

    for idx in range(1, 6):
        _write_frame(tmp_path / f"frames/composed/f_{idx:03d}_gen.png")

    selected = prior_frame_ladder_references(
        graph,
        "f_006",
        project_dir=tmp_path,
    )

    assert selected == [
        ("f_005", "frames/composed/f_005_gen.png"),
        ("f_004", "frames/composed/f_004_gen.png"),
        ("f_003", "frames/composed/f_003_gen.png"),
        ("f_002", "frames/composed/f_002_gen.png"),
    ]


import pytest


@pytest.mark.skip(reason="prepend route stays retired: the prior frame attaches append-LAST only (see test_apply_frame_continuity_ladder_append_places_prior_frame_last)")
def test_apply_frame_continuity_ladder_promotes_previous_frame_to_primary_input(monkeypatch) -> None:
    prompt_data = {
        "prompt": "Generate one final cinematic frame.",
        "reference_images": [
            "cast/composites/cast_nova_ref.png",
            "frames/composed/f_001_gen.png",
        ],
    }

    updated = apply_frame_continuity_ladder(
        prompt_data,
        prior_frames=[
            ("f_002", "frames/composed/f_002_gen.png"),
            ("f_001", "frames/composed/f_001_gen.png"),
        ],
    )

    assert updated["reference_images"] == [
        "frames/composed/f_002_gen.png",
        "frames/composed/f_001_gen.png",
        "cast/composites/cast_nova_ref.png",
    ]
    assert updated["continuity_ladder_references"] == [
        {"frame_id": "f_002", "path": "frames/composed/f_002_gen.png"},
        {"frame_id": "f_001", "path": "frames/composed/f_001_gen.png"},
    ]
    assert "CONTINUITY LADDER" in updated["prompt"]
    assert "cast_visible" in updated["prompt"]
    assert "state-level reference images remain authoritative" in updated["prompt"]
    assert "f_002" in updated["prompt"]
    assert "f_001" in updated["prompt"]


def test_reference_pack_ships_prior_frames_last_behind_state_refs(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PRIOR_FRAME_REF", "1")
    refs: list[Path] = []
    for idx in range(4, 0, -1):
        rel = Path("frames") / "composed" / f"f_{idx:03d}_gen.png"
        _write_frame(tmp_path / rel)
        refs.append(tmp_path / rel)

    cast_ref = tmp_path / "cast" / "states" / "cast_nova_state_wet_coat.png"
    _write_frame(cast_ref)
    refs.append(cast_ref)

    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Generate one final cinematic frame.",
        reference_images=refs,
    )

    # Prior frames are soft continuity anchors: they ship LAST, after the
    # canonical state refs, so they never own identity or positioning.
    packed_names = [path.name for path in packed.reference_images]
    assert packed_names[0] == "cast.jpg"
    assert packed_names[-4:] == [
        "previous_1.jpg",
        "previous_2.jpg",
        "previous_3.jpg",
        "previous_4.jpg",
    ]
    assert 'previous-frame continuity guide (most recent, center-stamped "(prior frame)")' in packed.prompt_text
    assert 'previous-frame continuity guide (4 back, center-stamped "(prior frame)")' in packed.prompt_text
    assert "do NOT copy" in packed.prompt_text
    assert "never render the stamp text" in packed.prompt_text


def test_reference_pack_ships_directional_camera_view_first(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PRIOR_FRAME_REF", "1")
    prior = tmp_path / "frames" / "composed" / "f_001_gen.png"
    _write_frame(prior)
    cast_ref = tmp_path / "cast" / "states" / "cast_nova_state_wet_coat.png"
    _write_frame(cast_ref)
    directional = tmp_path / "frames" / "blocking" / "f_002_cam.png"
    _write_frame(directional)

    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Generate one final cinematic frame.",
        reference_images=[prior, cast_ref, directional],
    )

    packed_names = [path.name for path in packed.reference_images]
    assert packed_names[0] == "directional.jpg"
    assert packed_names[-1] == "previous_1.jpg"
    assert 0 <= packed.prompt_text.find("clean native 3D camera POV") < packed.prompt_text.find(
        "previous-frame continuity guide"
    )


def test_reference_pack_preserves_unified_spatial_identity_location_order(tmp_path: Path) -> None:
    # Northstar Stage-4 send order: previs POV -> location -> cast_state -> prop.
    spatial = tmp_path / "frames" / "grounding" / "f_002_cam.png"
    cast_ref = tmp_path / "cast" / "states" / "cast_nova_state_alert.png"
    prop_ref = tmp_path / "props" / "variants" / "prop_key_state_held.png"
    location_ref = tmp_path / "locations" / "variants" / "loc_lab_mid_eye.png"
    for path in (spatial, cast_ref, prop_ref, location_ref):
        _write_frame(path)

    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Generate one final cinematic frame.",
        reference_images=[spatial, cast_ref, prop_ref, location_ref],
    )

    assert [path.name for path in packed.reference_images] == [
        "directional.jpg",
        "location.jpg",
        "cast.jpg",
        "prop.jpg",
    ]
    protocol = packed.prompt_text
    assert 0 <= protocol.find("clean native 3D camera POV") < protocol.find("location view reference")
    assert protocol.find("location view reference") < protocol.find("cast state reference")
    assert protocol.find("cast state reference") < protocol.find("prop reference")


def test_reference_pack_keeps_multiple_cast_state_refs_separate(tmp_path: Path) -> None:
    cast_refs: list[Path] = []
    for name in ("cast_nova_alert.png", "cast_orion_wounded.png"):
        ref = tmp_path / "cast" / "variants" / name
        _write_frame(ref)
        cast_refs.append(ref)

    packed = build_reference_pack(
        pack_dir=tmp_path / "pack",
        prompt_text="Generate one final cinematic frame.",
        reference_images=cast_refs,
    )

    packed_names = [path.name for path in packed.reference_images]
    assert packed_names == ["cast_01.jpg", "cast_02.jpg"]
    assert "cast_sheet.jpg" not in packed_names
    assert "cast state reference 1" in packed.prompt_text
    assert "cast state reference 2" in packed.prompt_text


def test_existing_frame_image_reuse_requires_graph_owned_current_path(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    out_rel = "frames/composed/f_001_gen.png"
    out_path = tmp_path / out_rel
    _write_frame(out_path)

    graph.frames["f_001"].status = "pending"
    graph.frames["f_001"].composed_image_path = None

    assert existing_frame_image_reuse_reason(graph, "f_001", out_rel, out_path) is None

    graph.frames["f_001"].status = "image_composed"
    graph.frames["f_001"].composed_image_path = out_rel

    assert existing_frame_image_reuse_reason(graph, "f_001", out_rel, out_path)


def test_existing_frame_image_reuse_rejects_remake_and_path_mismatch(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    out_rel = "frames/composed/f_001_gen.png"
    out_path = tmp_path / out_rel
    _write_frame(out_path)

    graph.frames["f_001"].status = "image_composed"
    graph.frames["f_001"].composed_image_path = "frames/composed/old_f_001.png"
    assert existing_frame_image_reuse_reason(graph, "f_001", out_rel, out_path) is None

    graph.frames["f_001"].composed_image_path = out_rel
    graph.frames["f_001"].remake = True
    assert existing_frame_image_reuse_reason(graph, "f_001", out_rel, out_path) is None


def test_phase5_frame_checkpoint_requests_immediate_sync() -> None:
    state = JobProgressState(target_phase=5)

    state.apply_checkpoint(
        {
            "kind": "frame",
            "id": "f_001",
            "status": "succeeded",
            "path": "frames/composed/f_001_gen.png",
        }
    )

    assert state.sync_requested is True


def test_each_completed_media_checkpoint_requests_item_scoped_sync() -> None:
    state = JobProgressState(target_phase=4)

    state.apply_checkpoint(
        {
            "kind": "cast",
            "id": "cast_nova",
            "status": "succeeded",
            "path": "cast/composites/cast_nova_ref.png",
        }
    )

    assert state.sync_requested is True
    assert state.take_pending_sync_paths() == ["cast/composites/cast_nova_ref.png"]
    assert state.pending_sync_paths == []


def test_failed_or_pathless_checkpoint_does_not_request_asset_sync() -> None:
    state = JobProgressState(target_phase=5)

    state.apply_checkpoint({"kind": "frame", "id": "f_001", "status": "failed"})

    assert state.sync_requested is False
    assert state.take_pending_sync_paths() == []


def test_apply_frame_continuity_ladder_append_places_prior_frame_last(monkeypatch) -> None:
    # append=True keeps the canonical refs authoritative (first) and adds the
    # prior generated frame as the LAST reference when the experimental flag is on.
    monkeypatch.setenv("MORPHEUSWIRE_PRIOR_FRAME_REF", "1")
    prompt_data = {
        "prompt": "Generate one final cinematic frame.",
        "reference_images": [
            "cast/composites/cast_nova_ref.png",
            "locations/variants/loc_main_hall_north.png",
        ],
    }
    updated = apply_frame_continuity_ladder(
        prompt_data,
        prior_frames=[("f_005", "frames/composed/f_005_gen.png")],
        append=True,
    )
    assert updated["reference_images"] == [
        "cast/composites/cast_nova_ref.png",
        "locations/variants/loc_main_hall_north.png",
        "frames/composed/f_005_gen.png",
    ]
    assert "last image input" in updated["prompt"]
    assert '(prior frame)' in updated["prompt"]
    # The anti-copy mitigation for the test_37 composition lock must survive.
    assert "Do NOT copy camera framing" in updated["prompt"]


def test_prior_frame_ladder_same_scene_only_stops_at_scene_boundary(tmp_path: Path) -> None:
    graph = build_live_smoke_graph(tmp_path)
    # Build f_001..f_004 across TWO scenes: scene_a (f_001,f_002), scene_b (f_003,f_004).
    base = graph.frames["f_001"]
    for idx, scene in ((1, "scene_a"), (2, "scene_a"), (3, "scene_b"), (4, "scene_b")):
        fid = f"f_{idx:03d}"
        graph.frames[fid] = base.model_copy(
            update={
                "frame_id": fid,
                "scene_id": scene,
                "beat_id": scene,
                "sequence_index": idx,
                "composed_image_path": f"frames/composed/{fid}_gen.png",
                "status": "image_composed",
            }
        )
    graph.frame_order = ["f_001", "f_002", "f_003", "f_004"]
    for idx in range(1, 5):
        _write_frame(tmp_path / f"frames/composed/f_{idx:03d}_gen.png")

    # f_004 is the 2nd shot of scene_b: its only same-scene prior is f_003.
    selected = prior_frame_ladder_references(
        graph, "f_004", project_dir=tmp_path, lookback=4, same_scene_only=True
    )
    assert selected == [("f_003", "frames/composed/f_003_gen.png")]

    # f_003 opens scene_b: no same-scene prior -> anchors to nothing (no cross-scene leak).
    assert prior_frame_ladder_references(
        graph, "f_003", project_dir=tmp_path, lookback=4, same_scene_only=True
    ) == []


def test_ladder_append_adds_camera_edit_suffix_without_location_change() -> None:
    updated = apply_frame_continuity_ladder(
        {"prompt": "packet", "reference_images": ["locations/variants/loc_a_east.png"]},
        prior_frames=[("f_001", "frames/composed/f_001_gen.png")],
        append=True,
        location_changed=False,
        camera_text="low-angle medium shot from the lane",
    )
    prompt = updated["prompt"]
    assert "EDIT (apply to this frame):" in prompt
    assert "- change camera angle to: low-angle medium shot from the lane" in prompt
    assert "change background to match the new LOCATION reference image" not in prompt


def test_ladder_append_adds_background_edit_on_location_change() -> None:
    updated = apply_frame_continuity_ladder(
        {"prompt": "packet", "reference_images": ["locations/variants/loc_a_north.png"]},
        prior_frames=[("f_002", "frames/composed/f_002_gen.png")],
        append=True,
        location_changed=True,
    )
    prompt = updated["prompt"]
    assert "EDIT (apply to this frame):" in prompt
    # No shot description supplied -> generic strong camera-difference line.
    assert "- change camera angle and shot size to a clearly different setup than the previous frame" in prompt
    assert "- change background to match the new LOCATION reference image exactly" in prompt
    assert "the previous frame's background is obsolete for this shot" in prompt


def test_location_reference_path_picks_location_bucket() -> None:
    refs = [
        "cast/variants/cast_mei_attire.png",
        "frames/composed/f_001_gen.png",
        "locations/variants/loc_pavilion_balcony_east.png",
        "props/prop_orchid.png",
    ]
    assert location_reference_path(refs) == "locations/variants/loc_pavilion_balcony_east.png"
    assert location_reference_path([]) == ""
    assert location_reference_path(["cast/variants/cast_mei_attire.png"]) == ""


def test_apply_frame_continuity_ladder_prior_image_off_by_default(monkeypatch) -> None:
    """Product default: prior composed frame is NOT attached (KD-4)."""
    from pipeline.frame_continuity import apply_frame_continuity_ladder

    monkeypatch.delenv("MORPHEUSWIRE_PRIOR_FRAME_REF", raising=False)
    prompt_data = {
        "prompt": "base prompt",
        "reference_images": ["frames/blocking/f_002_cam.png", "cast/variants/cast_a_base.png"],
    }
    out = apply_frame_continuity_ladder(
        prompt_data,
        prior_frames=[("f_001", "frames/composed/f_001_gen.png")],
        append=True,
        camera_text="wide; high",
    )
    assert "frames/composed/f_001_gen.png" not in out["reference_images"]
    assert out["continuity_ladder_references"][0]["frame_id"] == "f_001"
    assert "no prior image is attached" in out["prompt"]
    assert "EDIT (apply to this frame):" in out["prompt"]


def test_apply_frame_continuity_ladder_opt_in_attaches_prior_image(monkeypatch) -> None:
    """MORPHEUSWIRE_PRIOR_FRAME_REF=1 re-enables experimental prior texture."""
    from pipeline.frame_continuity import apply_frame_continuity_ladder

    monkeypatch.setenv("MORPHEUSWIRE_PRIOR_FRAME_REF", "1")
    prompt_data = {
        "prompt": "base prompt",
        "reference_images": ["frames/blocking/f_002_cam.png", "cast/variants/cast_a_base.png"],
    }
    out = apply_frame_continuity_ladder(
        prompt_data,
        prior_frames=[("f_001", "frames/composed/f_001_gen.png")],
        append=True,
        camera_text="wide; high",
    )
    assert out["reference_images"][-1] == "frames/composed/f_001_gen.png"
    assert out["reference_images"][0] == "frames/blocking/f_002_cam.png"
    assert out["continuity_ladder_references"][0]["frame_id"] == "f_001"
    assert '(prior frame)' in out["prompt"]
    assert "EDIT (apply to this frame):" in out["prompt"]


def test_apply_frame_continuity_ladder_env_gate_detaches_prior_image(monkeypatch) -> None:
    """MORPHEUSWIRE_PRIOR_FRAME_REF=0 detaches the prior-frame image."""
    from pipeline.frame_continuity import apply_frame_continuity_ladder

    monkeypatch.setenv("MORPHEUSWIRE_PRIOR_FRAME_REF", "0")
    prompt_data = {
        "prompt": "base prompt",
        "reference_images": ["frames/blocking/f_002_cam.png", "cast/variants/cast_a_base.png"],
    }
    out = apply_frame_continuity_ladder(
        prompt_data,
        prior_frames=[("f_001", "frames/composed/f_001_gen.png")],
        append=True,
        camera_text="wide; high",
    )
    assert "frames/composed/f_001_gen.png" not in out["reference_images"]
    assert out["continuity_ladder_references"][0]["frame_id"] == "f_001"
    assert "no prior image is attached" in out["prompt"]
    assert "EDIT (apply to this frame):" in out["prompt"]


def test_apply_frame_continuity_ladder_never_attaches_same_view_anchor(monkeypatch) -> None:
    """The same-view anchor stays retired: even when passed in, it is NOT
    attached. Only the immediate prior frame(s) from prior_frames attach
    when prior-frame texture is opted in."""
    from pipeline.frame_continuity import apply_frame_continuity_ladder

    monkeypatch.setenv("MORPHEUSWIRE_PRIOR_FRAME_REF", "1")
    prompt_data = {
        "prompt": "base prompt",
        "reference_images": ["frames/blocking/f_004_cam.png", "cast/variants/cast_a_base.png"],
    }
    out = apply_frame_continuity_ladder(
        prompt_data,
        prior_frames=[("f_003", "frames/composed/f_003_gen.png")],
        append=True,
        camera_text="wide; high",
        view_anchor=("f_001", "frames/composed/f_001_gen.png"),
    )
    refs = out["reference_images"]
    assert "frames/composed/f_001_gen.png" not in refs    # same-view anchor NOT attached
    assert refs[-1] == "frames/composed/f_003_gen.png"    # immediate prior attached LAST
    assert "THIS SAME VIEW" not in out["prompt"]


def test_same_view_prior_reference_matches_only_same_view(tmp_path) -> None:
    from pipeline.frame_continuity import same_view_prior_reference
    from pipeline.graph.schema import NarrativeGraph

    def frame(fid, seq, scene, loc, facing):
        return {
            "frame_id": fid, "sequence_index": seq, "scene_id": scene,
            "location_id": loc, "camera_facing": facing,
            "provenance": {"source_prose_chunk": f"c_{fid}"},
        }
    g = NarrativeGraph.model_validate({
        "project": {"project_id": "view_anchor_test"},
        "frames": {
            "f_001": frame("f_001", 1, "s1", "loc_a", "south"),
            "f_002": frame("f_002", 2, "s1", "loc_a", "north"),
            "f_003": frame("f_003", 3, "s1", "loc_a", "south"),
            "f_004": frame("f_004", 4, "s2", "loc_a", "south"),
        },
        "frame_order": ["f_001", "f_002", "f_003", "f_004"],
    })
    fn = lambda fid: f"frames/composed/{fid}_gen.png"
    (tmp_path / "frames" / "composed").mkdir(parents=True)
    for fid in ("f_001", "f_002"):
        (tmp_path / "frames" / "composed" / f"{fid}_gen.png").write_bytes(b"x" * 2048)
    # f_003 (south) anchors to f_001 (south), skipping f_002 (north)
    got = same_view_prior_reference(g, "f_003", project_dir=tmp_path, frame_image_path_fn=fn)
    assert got is not None and got[0] == "f_001"
    # f_002 (north) has no prior north shot -> None
    assert same_view_prior_reference(g, "f_002", project_dir=tmp_path, frame_image_path_fn=fn) is None
    # f_004 opens scene s2 -> never anchors across the boundary
    assert same_view_prior_reference(g, "f_004", project_dir=tmp_path, frame_image_path_fn=fn) is None
