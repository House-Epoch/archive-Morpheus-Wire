"""Spatial act storage (MapCog stamps + act_frame gen instances) + Gate A/B."""

from pipeline.spatial.act_frame import (
    ActFramePayload,
    ActFrameRef,
    act_frame_dir,
    act_frame_path,
    load_act_frame,
    load_act_frame_for_generation,
    write_act_frame,
)
from pipeline.spatial.artifact_store import (
    InMemoryCloudStore,
    upload_act_artifacts,
)
from pipeline.spatial.gates import (
    approve_graph_gate_b,
    approve_scene_gate_a,
    load_gate_state,
    run_scope_s0,
)
from pipeline.spatial.soft_fail import (
    decide as soft_fail_decide,
    phase2_allowed_after_gate_b,
    soft_fail_matrix,
)
from pipeline.spatial.mapcog_client import probe_health as mapcog_probe_health
from pipeline.spatial.dirty import banners_for_ui as spatial_dirty_banners
from pipeline.spatial.preferred_path import (
    ensure_fcw_shell_act_frames,
    run_preferred_spatial_path,
)
from pipeline.spatial.runtime_defaults import (
    ensure_frame_cam_previs,
    ensure_pipeline_visual_standards,
)

__all__ = [
    "ActFramePayload",
    "ActFrameRef",
    "InMemoryCloudStore",
    "act_frame_dir",
    "act_frame_path",
    "approve_graph_gate_b",
    "approve_scene_gate_a",
    "ensure_fcw_shell_act_frames",
    "ensure_frame_cam_previs",
    "ensure_pipeline_visual_standards",
    "load_act_frame",
    "load_act_frame_for_generation",
    "load_gate_state",
    "phase2_allowed_after_gate_b",
    "run_preferred_spatial_path",
    "run_scope_s0",
    "soft_fail_decide",
    "soft_fail_matrix",
    "mapcog_probe_health",
    "spatial_dirty_banners",
    "upload_act_artifacts",
    "write_act_frame",
]
