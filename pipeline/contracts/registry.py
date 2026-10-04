"""Historical Stage 0-7 metadata retained for compatibility readers.

Retired compiler entries do not authorize current execution or completion.
Live operations are defined by pipeline.storyatom.operation_contracts.
"""

from __future__ import annotations

from pipeline.contracts.models import (
    ArtifactContract,
    ConcurrencyPolicy,
    StageDefinition,
)


def _artifact(
    name: str,
    *patterns: str,
    kind: str,
    description: str,
    required: bool = True,
    min_count: int = 1,
    content_type: str | None = None,
    canonical: bool = False,
) -> ArtifactContract:
    return ArtifactContract(
        name=name,
        patterns=patterns,
        kind=kind,
        description=description,
        required=required,
        min_count=min_count,
        content_type=content_type,
        canonical=canonical,
    )


STAGES: tuple[StageDefinition, ...] = (
    StageDefinition(
        phase_number=0,
        key="phase_0_onboard",
        version="v2",
        label="Project Setup",
        purpose="Normalize user intent and source material into a project manifest.",
        inputs=(_artifact("source", "source_files/*", kind="source", description="User source material"),),
        outputs=(_artifact("project_manifest", "project_manifest.json", kind="manifest", description="Canonical project lifecycle manifest", content_type="application/json", canonical=True),),
        compiler="retired:2026-09-03 (Story Atom stages run through pipeline.ensemble.worker_bridge)",
    ),
    StageDefinition(
        phase_number=1,
        key="phase_1_outline",
        version="v1",
        label="Outline",
        purpose="Author the stable narrative outline, entity bible, and frame intent.",
        dependencies=("phase_0_onboard",),
        inputs=(_artifact("project_source", "source_files/*", kind="source", description="Normalized project sources"),),
        outputs=(
            _artifact("outline", "creative_output/outline_skeleton.md", kind="authored_outline", description="Authored outline", canonical=True),
            _artifact("manifest", "creative_output/manifest.md", kind="authored_manifest", description="Authored single-manifest document", canonical=True),
            _artifact("frame_intent", "creative_output/frame_intent.json", kind="authored_frame_intent", description="Authored frame declarations", content_type="application/json"),
        ),
        compiler="retired:2026-09-03 (Story Atom stages run through pipeline.ensemble.worker_bridge)",
        concurrency=ConcurrencyPolicy(max_parallel_items=12, max_parallel_provider_calls=8, item_timeout_seconds=1800),
    ),
    StageDefinition(
        phase_number=2,
        key="phase_2_writer",
        version="v1",
        label="Spatial Scene Plan",
        purpose="Compile authored scene prose and structured frame contracts without duplicating graph projections.",
        dependencies=("phase_1_outline",),
        inputs=(
            _artifact("outline", "creative_output/outline_skeleton.md", kind="authored_outline", description="Stage 1 outline", canonical=True),
            _artifact("manifest", "creative_output/manifest.md", kind="authored_manifest", description="Stage 1 manifest", canonical=True),
        ),
        outputs=(
            _artifact("stage2_bundle", "creative_output/stage2_bundle.json", kind="stage_handoff", description="Canonical Stage 2 to Stage 3 handoff", content_type="application/json", canonical=True),
            _artifact("frame_contracts", "creative_output/phase2_node_rep_frame_contracts.json", kind="authored_frame_contracts", description="Structured authored frame contracts", content_type="application/json", canonical=True),
            _artifact("creative_projection", "creative_output/creative_output.md", kind="derived_projection", description="Deterministic parser-compatible projection"),
            _artifact("scene_projections", "creative_output/scenes/*.md", kind="derived_projection", description="Deterministic per-scene projections", min_count=1),
        ),
        validators=(),
        compiler="retired:2026-09-03 (Story Atom stages run through pipeline.ensemble.worker_bridge)",
        concurrency=ConcurrencyPolicy(max_parallel_items=24, max_parallel_provider_calls=16, item_timeout_seconds=1800),
    ),
    StageDefinition(
        phase_number=3,
        key="phase_3_graph",
        version="v2",
        label="Spatial Scene Graph",
        purpose="Compile the committed Stage 2 bundle into the direct schema-v5 graph and native-3D projections.",
        dependencies=("phase_2_writer",),
        inputs=(_artifact("stage2_bundle", "creative_output/stage2_bundle.json", kind="stage_handoff", description="Verified Stage 2 handoff", content_type="application/json", canonical=True),),
        outputs=(
            _artifact("graph", "graph/narrative_graph.json", kind="graph", description="Canonical narrative graph", content_type="application/json", canonical=True),
            _artifact("authored_graph_v4", "graph/narrative_graph.v4.json", kind="authored_graph", description="Compatibility authored graph with projection references", content_type="application/json"),
            _artifact("authored_graph_v5", "graph/narrative_graph.v5.json", kind="authored_graph_v5", description="Direct typed scene, beat, and Story Atom frame graph", content_type="application/json", canonical=True),
            _artifact("schema_overlap_audit", "graph/schema_v4_overlap_audit.json", kind="schema_audit", description="Merged/retired overlap evidence", content_type="application/json"),
            _artifact("frame_prompts", "frames/prompts/*_image.json", kind="derived_prompt", description="Frame prompt projections", content_type="application/json", min_count=1),
            _artifact("spatial_constructs", "spatial/constructs/**/*", kind="native3d", description="Native 3D constructs", min_count=1),
        ),
        validators=(),
        compiler="retired:2026-09-03 (Story Atom stages run through pipeline.ensemble.worker_bridge)",
        requires_native_3d=True,
        concurrency=ConcurrencyPolicy(max_parallel_items=24, max_parallel_provider_calls=12, item_timeout_seconds=2400),
    ),
    StageDefinition(
        phase_number=4,
        key="phase_4_references",
        version="v1",
        label="Entity References",
        purpose="Generate content-addressed cast, location, prop, and frame reference assets.",
        dependencies=("phase_3_graph",),
        inputs=(
            _artifact("graph", "graph/narrative_graph.json", kind="graph", description="Stage 3 graph", content_type="application/json", canonical=True),
            _artifact("frame_prompts", "frames/prompts/*_image.json", kind="derived_prompt", description="Frame prompts", min_count=1),
        ),
        outputs=(
            _artifact("cast_references", "cast/composites/**/*", kind="reference_image", description="Cast reference assets", min_count=1),
            _artifact("location_references", "locations/primary/**/*", kind="reference_image", description="Location reference assets", min_count=1),
            _artifact("reference_packs", "frames/ref_packs/**/*", kind="reference_pack", description="Per-frame reference packs", min_count=1),
        ),
        compiler="retired:2026-09-03 (Story Atom stages run through pipeline.ensemble.worker_bridge)",
        concurrency=ConcurrencyPolicy(max_parallel_items=24, max_parallel_provider_calls=12, item_timeout_seconds=2400),
    ),
    StageDefinition(
        phase_number=5,
        key="phase_5_frames",
        version="v2",
        label="Story Atom Frame Images",
        purpose="Generate and quality-check one direct image for every authored Story Atom frame.",
        dependencies=("phase_4_references",),
        inputs=(
            _artifact("graph", "graph/narrative_graph.json", kind="graph", description="Canonical graph", content_type="application/json", canonical=True),
            _artifact("reference_packs", "frames/ref_packs/**/*", kind="reference_pack", description="Frame reference packs", min_count=1),
        ),
        outputs=(
            _artifact("frames", "frames/composed/**/*", kind="frame_image", description="Composed frame images", min_count=1, canonical=True),
            _artifact("frame_qc", "frames/qc/**/*", kind="quality_evidence", description="Frame QC evidence", required=False, min_count=0),
        ),
        compiler="retired:2026-09-03 (Story Atom stages run through pipeline.ensemble.worker_bridge)",
        concurrency=ConcurrencyPolicy(max_parallel_items=16, max_parallel_provider_calls=8, item_timeout_seconds=2400),
        prior_frame_conditioning=False,
    ),
    StageDefinition(
        phase_number=6,
        key="phase_6_video",
        version="v1",
        label="Film Render",
        purpose="Generate video clips from committed frames and deterministic motion prompts.",
        dependencies=("phase_5_frames",),
        inputs=(
            _artifact("frames", "frames/composed/**/*", kind="frame_image", description="Committed frame images", min_count=1, canonical=True),
            _artifact("video_prompts", "video/prompts/*_video.json", kind="derived_prompt", description="Video prompts", min_count=1),
        ),
        outputs=(_artifact("clips", "video/clips/**/*", kind="video_clip", description="Generated clips", min_count=1, canonical=True),),
        compiler="retired:2026-09-03 (Story Atom stages run through pipeline.ensemble.worker_bridge)",
        concurrency=ConcurrencyPolicy(max_parallel_items=8, max_parallel_provider_calls=4, item_timeout_seconds=3600),
        prior_frame_conditioning=False,
    ),
    StageDefinition(
        phase_number=7,
        key="phase_7_export",
        version="v1",
        label="Film Export",
        purpose="Assemble verified clips into the user-facing export and operations evidence.",
        dependencies=("phase_6_video",),
        inputs=(_artifact("clips", "video/clips/**/*", kind="video_clip", description="Committed video clips", min_count=1, canonical=True),),
        outputs=(
            _artifact("export", "video/export/**/*", kind="video_export", description="Final exported video", min_count=1, canonical=True),
            _artifact("reports", "reports/**/*", kind="report", description="Content-free operational reports", required=False, min_count=0),
        ),
        compiler="retired:2026-09-03 (Story Atom stages run through pipeline.ensemble.worker_bridge)",
    ),
)

STAGES_BY_PHASE = {stage.phase_number: stage for stage in STAGES}
STAGES_BY_KEY = {stage.key: stage for stage in STAGES}

if len(STAGES_BY_PHASE) != 8 or len(STAGES_BY_KEY) != 8:
    raise RuntimeError("pipeline stage registry must define exactly one stage for phases 0-7")

for stage in STAGES:
    for dependency in stage.dependencies:
        dependency_stage = STAGES_BY_KEY.get(dependency)
        if dependency_stage is None or dependency_stage.phase_number >= stage.phase_number:
            raise RuntimeError(f"invalid dependency {dependency!r} for {stage.key}")


def get_stage(value: int | str) -> StageDefinition:
    if isinstance(value, int) or str(value).isdigit():
        phase = int(value)
        try:
            return STAGES_BY_PHASE[phase]
        except KeyError as exc:
            raise KeyError(f"unknown pipeline phase: {phase}") from exc
    try:
        return STAGES_BY_KEY[str(value)]
    except KeyError as exc:
        raise KeyError(f"unknown pipeline stage: {value}") from exc


__all__ = ["STAGES", "STAGES_BY_KEY", "STAGES_BY_PHASE", "get_stage"]
