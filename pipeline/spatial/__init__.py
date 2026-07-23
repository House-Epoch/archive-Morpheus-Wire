"""Native location constructs, exact act frames, artifacts, and spatial gates."""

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
from pipeline.spatial.native_provider import native3d_health as spatial_probe_health
from pipeline.spatial.constructs import (
    LocationConstruct,
    build_project_location_constructs,
    load_location_construct,
)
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
    "LocationConstruct",
    "act_frame_dir",
    "act_frame_path",
    "approve_graph_gate_b",
    "approve_scene_gate_a",
    "build_project_location_constructs",
    "ensure_fcw_shell_act_frames",
    "ensure_frame_cam_previs",
    "ensure_pipeline_visual_standards",
    "load_act_frame",
    "load_act_frame_for_generation",
    "load_gate_state",
    "load_location_construct",
    "phase2_allowed_after_gate_b",
    "run_preferred_spatial_path",
    "run_scope_s0",
    "soft_fail_decide",
    "soft_fail_matrix",
    "spatial_probe_health",
    "spatial_dirty_banners",
    "upload_act_artifacts",
    "write_act_frame",
]
