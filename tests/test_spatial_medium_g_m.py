"""G-M4/M5/M6/M7 + D1 medium spatial slices."""

from __future__ import annotations

from pathlib import Path

from pipeline.spatial.dirty import (
    apply_graph_edit_cascade,
    banners_for_ui,
    confirm_world_rebuild,
    load_spatial_dirty,
    mark_world_stale,
    on_scene_location_changed,
)
from pipeline.spatial.mapcog_client import mapcog_base_url, probe_health
from pipeline.spatial.stamp_policy import (
    apply_stamp_policy_to_continuity_prompt,
    lock_prompt_geometry_from_stamp,
    prior_frame_may_override_geometry,
    stamp_geometry_present,
)
from web.gateway_write_leases import (
    active_resource_lease,
    release_resource_lease,
    resource_lease_key,
    upsert_resource_lease,
)


def test_gm5_stamp_locks_facing() -> None:
    prompt: dict = {
        "prompt": "A clerk at a desk.",
        "camera_facing": "north",
        "reference_images": ["frames/composed/prev.png"],
    }
    stamp = {
        "camera_facing": "east",
        "cast": {"cast_lin": {"screen": {"position": "center"}}},
    }
    summary = lock_prompt_geometry_from_stamp(prompt, stamp)
    assert summary["geometryLocked"] is True
    assert prompt["camera_facing"] == "east"
    assert prompt["stamp_geometry_locked"] is True
    assert prior_frame_may_override_geometry(prompt) is False
    apply_stamp_policy_to_continuity_prompt(prompt, stamp=stamp)
    assert "SPATIAL STAMP LOCK" in prompt["prompt"]


def test_gm5_no_stamp_allows_prior_geometry_policy() -> None:
    prompt = {"prompt": "x", "camera_facing": "south"}
    assert stamp_geometry_present(None) is False
    lock_prompt_geometry_from_stamp(prompt, None)
    assert prior_frame_may_override_geometry(prompt) is True


def test_gm6_location_edit_marks_scope_and_world(tmp_path: Path) -> None:
    state = on_scene_location_changed(
        tmp_path,
        "beat_001",
        old_location="loc_a",
        new_location="loc_b",
        world_version="3",
    )
    assert state["world_stale"] is True
    assert state["pending_rebuild"] is True
    assert "beat_001" in (state.get("stale_scopes") or {})
    banners = banners_for_ui(tmp_path)
    kinds = {b["kind"] for b in banners}
    assert "world_stale" in kinds
    # Rebuild only after confirm
    confirmed = confirm_world_rebuild(tmp_path)
    assert confirmed["confirmed"] is True
    assert confirmed["pending_rebuild"] is False
    assert confirmed["world_stale"] is True  # still stale until rebuild completes


def test_gm6_cast_edit_scope_only(tmp_path: Path) -> None:
    state = apply_graph_edit_cascade(
        tmp_path,
        beat_id="beat_002",
        field="cast_present",
        old_value=["cast_a"],
        new_value=["cast_a", "cast_b"],
        world_version="",
    )
    assert state.get("world_stale") is not True
    assert "beat_002" in (state.get("stale_scopes") or {})


def test_gm7_resource_lease_conflict() -> None:
    key = resource_lease_key("scene", "scene_01")
    # clear any leftover
    release_resource_lease(key, "user_a", "sess_a")
    mine = upsert_resource_lease(key, "user_a", "a@x.com", "sess_a", claim_if_missing=True)
    assert mine is not None
    assert mine.is_owned_by("user_a", "sess_a")
    foreign = upsert_resource_lease(key, "user_b", "b@x.com", "sess_b", claim_if_missing=True)
    assert foreign is not None
    assert not foreign.is_owned_by("user_b", "sess_b")
    # still held by a
    held = active_resource_lease(key)
    assert held is not None
    assert held.owner_user_id == "user_a"
    assert release_resource_lease(key, "user_b", "sess_b") is False
    assert release_resource_lease(key, "user_a", "sess_a") is True
    assert active_resource_lease(key) is None


def test_d1_mapcog_unconfigured_soft_fail() -> None:
    # Without URL → unconfigured soft-fail, never raises
    # Ensure no URL from env for this process snapshot
    import os

    old = os.environ.pop("MORPHEUSWIRE_MAPCOG_URL", None)
    old2 = os.environ.pop("MAPCOG_URL", None)
    try:
        assert mapcog_base_url() == ""
        health = probe_health()
        assert health.ok is False
        assert health.status == "unconfigured"
        assert health.soft_fail  # G-H8 matrix attached
    finally:
        if old is not None:
            os.environ["MORPHEUSWIRE_MAPCOG_URL"] = old
        if old2 is not None:
            os.environ["MAPCOG_URL"] = old2


def test_field_enrich_completer_resolver_defaults_mock() -> None:
    from pipeline.graph.field_enrich_llm import enrich_llm_enabled, resolve_enrich_completer
    from pipeline.graph.field_enrichment import mock_field_completer

    import os

    os.environ["MORPHEUSWIRE_STAGE1_ENRICH_MOCK"] = "1"
    assert enrich_llm_enabled() is False
    assert resolve_enrich_completer() is mock_field_completer


def test_d2_spatial_backend_defaults_mapcog() -> None:
    import os

    from pipeline.spatial.backend import resolve_spatial_backend, spatial_backend

    os.environ.pop("MORPHEUSWIRE_SPATIAL_BACKEND", None)
    os.environ.pop("SPATIAL_BACKEND", None)
    # D7 default
    assert spatial_backend() == "mapcog"
    resolved = resolve_spatial_backend(probe=False)
    assert resolved["active"] == "mapcog"
    assert resolved["softSkipped"] is False


def test_d2_leaf_http_soft_skips_without_mapcog() -> None:
    import os

    from pipeline.spatial.backend import resolve_spatial_backend

    os.environ["MORPHEUSWIRE_SPATIAL_BACKEND"] = "leaf_http"
    os.environ.pop("MORPHEUSWIRE_MAPCOG_URL", None)
    os.environ.pop("MAPCOG_URL", None)
    try:
        resolved = resolve_spatial_backend(probe=True)
        assert resolved["requested"] == "leaf_http"
        assert resolved["active"] == "leaf"
        assert resolved["softSkipped"] is True
    finally:
        os.environ.pop("MORPHEUSWIRE_SPATIAL_BACKEND", None)
