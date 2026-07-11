# Native 3D Engine and Spatial Handoff

Status: implemented product path. The native engine is packaged in this
repository and runs in the Morpheuse Python process. It does not launch Node,
Chromium, a sidecar, an HTTP spatial service, or a sibling checkout.

This document is the stable contract for location construction, per-frame 3D
previs, persistence, image-reference conditioning, and regeneration.

## Product decision

Authored spatial intent is authoritative data, not a hint from which later
stages may reconstruct a heuristic layout. The pipeline must preserve this
chain without flattening or reinterpretation:

```text
authored Floorplan + FrameSceneIntent
  -> content-addressed LocationConstruct
  -> exact native solve
  -> ActFrame v2 + clean/review/plan artifacts
  -> saved FrameNode pointers and grounding text
  -> Phase 4 location references + Phase 5 clean POV reference
  -> generated frame
```

The native renderer is deterministic previs massing. It establishes camera,
architecture, scale, silhouette, blocking, elevation, and prop placement; it
is not intended to replace the final image model or a production DCC renderer.

## Runtime ownership

| Concern | Owner |
|---|---|
| Geometry, world graph, acts, camera solve, software render | `pipeline/spatial/native3d/` |
| Public in-process provider | `pipeline/spatial/native_provider.py` |
| Location construct compile/persist/hash | `pipeline/spatial/constructs.py` |
| Frame solve, validation, clean/review/plan render | `pipeline/spatial/native_provider.py` |
| Project-wide construct/act handoff | `pipeline/spatial/grounding_pipeline.py` |
| ActFrame model, write/load, lineage validation | `pipeline/spatial/act_frame.py` |
| Cloud upload and full-lineage rehydration | `pipeline/spatial/artifact_store.py` |
| Phase 2 authored floorplan/camera/placements | `pipeline/graph/phase2_node_rep.py` |
| Phase 3 solve-before-prompt order and postcondition | `pipeline/phases/phase_3_graph.py` |
| Phase 4 construct-conditioned location generation | `pipeline/phases/phase_4_references.py`, `web/sidecar_internal_generation.py` |
| Phase 5 reference ordering and generation gate | `pipeline/graph/prompt_assembler/core.py`, `pipeline/phases/phase_5_frames.py` |
| Read-only legacy/new-project audit | `scripts/audit_native3d_handoff.py` |

The low-level kernel was factored from MapCog at the pinned provenance recorded
in `pipeline/spatial/native3d/PORT_SOURCE.md`. Service, database, CLI, agent,
and network code were deliberately excluded. The retired
`pipeline.spatial.mapcog_client` name is a non-network compatibility tombstone:
its remote methods always raise `REMOTE_SPATIAL_DISABLED`.

## Coordinate contract

There is one public coordinate system and one declared internal boundary.

| Space | Units/range | Axes | Use |
|---|---|---|---|
| `morpheus_normalized_location_v1` | `x,z` in `[-1, 1]` | `+X east`, `+Z north` | Phase 2 authoring relative to a floorplan or zone |
| `morpheus_world_v1` | meters | right-handed, `+X east`, `+Y up`, `+Z north` | persisted constructs, cameras, placements, grounding |
| `native3d_engine_xz_v1` | meters | right-handed, `+X east`, `+Y up`, `+Z south` | private kernel input/output |

The bridge performs the Z inversion exactly once. Persisted contracts always
declare their coordinate system. No consumer may infer an axis convention from
field names.

An authored placement is normalized within the owning floorplan. `zone` moves
that normalization into a named external/adjacent zone; `elevation_m` remains a
signed metric offset. A sub-location with no floorplan may share its parent's
exact geometry while retaining its own construct id and view anchor.

## Authoring schema

### Location geometry

`Floorplan` is authored in Phase 2 and contains metric extent plus structural
records: walls/openings, objects, marks, zones, buildings, stairs, barriers,
paths, and floor patches. Native-required mode rejects a missing or invalid
floorplan. It never synthesizes room geometry from prose.

### Per-frame intent

`FrameNode.scene_intent: FrameSceneIntent` contains:

- `placements[]: EntityPlacement` for every visible cast member and prop;
- an authored `x,z` for every placement;
- facing/look target, posture, support surface, zone/elevation, and optional
  articulated mannequin pose;
- `camera: CameraIntent` for every frame, including environment-only frames;
- camera mode `global`, `focus`, or `rig`, authored position fields, facing,
  targets, and optional height/orbit/zone controls.

Native-required authoring is fail-closed. Invalid set design, missing camera,
missing placement coordinates, or an incomplete frame contract is repushed and
then blocks; it is not replaced with a ring/grid heuristic. A frame may have no
placements only when it is intentionally environment-only and still has a
camera.

Non-zero authored global/rig positions, and non-zero explicit focus positions,
are exact. Auto-positioning is permitted only when the camera mode intentionally
leaves position to the solver. The final handoff rejects a changed authored
facing, a moved exact camera, or a required target that solves off-screen.

## Persisted schemas

Stable examples live in `docs/contracts/morpheus_spatial_v1/` and are validated
by `pipeline.spatial.contracts_v1`.

### `morpheus.location_construct/v1`

Path: `spatial/constructs/{location_id}/location_construct.json`.

It stores the authored floorplan, canonical metric geometry, exact internal
engine environment, derived location views, coordinate declarations,
provenance, and hashes. `source_hash` covers the authored floorplan.
`construct_hash` covers immutable geometry/provenance and deliberately excludes
the mutable Phase 4 `artifacts` map, so attaching image references does not
change spatial identity.

Graph pointers:

- `LocationNode.spatial_construct`;
- `SubLocationNode.spatial_construct`;
- `NarrativeGraph.spatial_world.construct_ref_map[location_id]`.

The project `world_hash` is the hash of the sorted
`location_id -> construct_hash` index.

### `morpheus.act_frame/v2`

Path: `spatial/acts/{scene_id}/{beat_id}/{frame_id}/act_frame.json`.

`FrameNode.act_frame` points to the exact realization and records:

- construct path/hash and project world version;
- canonicalized authored intent hash and native solve hash;
- authored camera intent plus resolved metric eye/look/up/forward/FOV;
- exact cast and prop world placements with screen projections;
- clean POV, review POV, plan, and optional depth/segmentation/labels paths;
- SHA-256 artifact records and validation results;
- a content hash of the serialized ActFrame itself.

Native lineage validation requires schema v2, `morpheus_world_v1`, valid
construct/intent/solve hashes, authored and resolved camera records, matching
graph/ref fields, clean/review/plan artifacts, and matching local content
hashes. A stale or incomplete native record cannot be used for generation.

### `morpheus.frame_grounding/v2`

Path: `frames/grounding/{frame_id}_pack.json`.

This compact frame-side record repeats the construct/intent/solve/ActFrame hash
chain, canonical camera, placements, artifact map, and validation report. The
adjacent lead-instruction text is derived from the same solve and describes
camera and placements in meters; it cannot contradict the previs geometry.

### Artifact roles

| Artifact | Canonical path | Consumer |
|---|---|---|
| Clean POV | `frames/grounding/{frame_id}_cam.png` | First Phase 5 image reference; text-free neutral massing |
| Review POV | `frames/grounding/{frame_id}_review.png` | Human/debug review only; labels allowed |
| Plan | `frames/grounding/{frame_id}_plan.png` | Human/debug top-down camera cone and placement review only |
| Grounding pack | `frames/grounding/{frame_id}_pack.json` | Audit and lineage |
| Lead instruction | `frames/grounding/{frame_id}_lead_instruction.txt` | Prompt grounding text |

Review and plan images must never enter the image model's reference list.

## Phase workflow

### Phase 1: declaration

The outline declares locations, sub-locations, visible entities, and frame
blueprints. It does not solve geometry.

### Phase 2: authoring and iterative previs

The set designer emits a real floorplan per addressable scene location. The
frame writer emits a full camera and `x,z` placement for each visible cast/prop.
In full specialist mode, per-cast and per-prop writers enrich bundle fields,
while the frame contract still owns the coordinates needed for native solve.
Multi-round authoring uses floorplan, solved camera view, and scene board to
correct invalid framing before persistence.

Phase 2 persists `creative_output/room_intent.json` and
`creative_output/frame_intent.json`; its quality gate checks those sidecars
against every expected location/frame/entity.

### Phase 3: authoritative handoff before prompts

The ordering is mandatory:

1. Load the graph and compile every location construct.
2. Solve and render every frame against its referenced construct.
3. Persist ActFrame v2, grounding, hashes, and graph pointers.
4. Assemble/materialize image and video prompts.
5. Run `_assert_native_prompt_handoff`.
6. Advance only if every frame has an ActFrame and grounding, every image
   prompt contains native previs, camera mismatches are zero, and lineage is
   valid.

This ordering repairs the benchmark seam where prompts were materialized before
the spatial act existed.

### Phase 4: location reference construction

Every location-grid request carries its `LocationConstructRef`, construct hash,
and exact `engine_env`. Native-required mode returns a contract error when the
construct is absent or invalid. The handler may change visual materials/style,
but it may not rebuild geometry from the location prose. Generated primary,
cardinal, and coverage images are attached back to the construct as hashed
artifacts without changing `construct_hash`.

### Phase 5: frame generation

Before generation, missing/stale acts are regenerated from the authored graph
when possible. `load_act_frame_for_generation` then verifies the complete local
or cloud-rehydrated lineage. In native-required mode, missing or invalid lineage
blocks the frame.

Reference order begins with the clean native POV, followed by cast identity/
state, location, and prop references. The clean POV controls geometry; the later
references and prompt control identity, wardrobe, materials, lighting, and
style. The prior composed frame is disabled by default and, if explicitly
enabled, is appended last as a soft continuity anchor—it never replaces the
native camera reference.

## Cloud lineage

`upload_act_artifacts` uploads the ActFrame JSON, referenced location construct,
and all declared render artifacts to deterministic keys under
`project-assets/{project_id}/{logical_path}`. Rehydration is project-root
bounded, verifies the cloud ActFrame hash and every artifact hash before
writing, and leaves a mismatched artifact absent. Generation then blocks rather
than using corrupt or partial data. With cloud-first resolution, a stale local
cache cannot shadow a valid cloud record.

## Failure and degraded-mode policy

Defaults:

```text
MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE=full
MORPHEUSWIRE_PREFERRED_SPATIAL=1
MORPHEUSWIRE_SPATIAL_BACKEND=native3d
MORPHEUSWIRE_NATIVE3D_REQUIRED=1
MORPHEUSWIRE_REQUIRE_FRAME_SPATIAL_REFERENCE=1
```

Native failure is blocking at Gate B, Phase 2 authoring, Phase 3 handoff, and
Phase 5 generation. No automatic HTTP, Node, heuristic-room, shell-ActFrame, or
text-only fallback is allowed.

`MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE=bypass` (or an explicitly selected
degraded text-only mode) is an operator decision. `force_spatial_mode="mock"`
is the only explicit degraded Gate B pin. Degraded records are never presented
as native lineage.

## Benchmark regression target

The preserved legacy benchmark at
`interknotted_ep1_bench_20260710-145153` demonstrates the old broken handoff:

| Signal | Legacy benchmark | Native invariant |
|---|---:|---:|
| Frames with authored placements | 114/114 | all authored frames |
| Non-zero placements | 149/179 | preserved exactly |
| Frames with non-zero camera coordinates | 77/114 | preserved when explicitly authored |
| Persisted camera facing | north 114/114 | native solve, matching authored facing |
| Facing mismatches | 47 | 0 |
| Frames with ActFrame | 0 | all frames |
| Frames with spatial grounding | 0 | all frames |
| Image prompts with native previs | 0/114 | all prompts |

Audit without mutating the benchmark:

```powershell
.\venv\Scripts\python.exe scripts\audit_native3d_handoff.py `
  "$env:USERPROFILE\.morpheuswire-local-data\projects\interknotted_ep1_bench_20260710-145153"
```

Use `--strict` for a non-zero exit when the handoff is incomplete.

## Verification

```powershell
# Stable native fixtures
.\venv\Scripts\python.exe -c "from pipeline.spatial.contracts_v1 import assert_all_valid; assert_all_valid()"

# Native, authoring, phase, and lineage regression surface
.\venv\Scripts\python.exe -m pytest -q tests -k `
  "native3d or spatial or directional or scene_construction or phase2 or phase_3 or phase_4 or phase_5"

# Entire repository
.\venv\Scripts\python.exe -m pytest -q
```

The port is also run against the 61 original geometry/worldgraph/act/render/
scene/assets/scales tests from the pinned source revision.

## Recommended next increments

The authoritative handoff is complete. The next engine investments should add
capability without weakening it:

1. Add a Studio 3D editor with camera/figure gizmos that writes the existing
   `Floorplan` and `FrameSceneIntent` schemas, with undo and hash-visible saves.
2. Add optional GLTF/USD asset bindings and material ids to constructs while
   retaining primitive massing as a deterministic fallback renderer.
3. Add collision, support-surface, navigation, and line-of-sight validation as
   explicit validation records—not silent coordinate repair.
4. Add temporal Act sequences for movement interpolation while keeping each
   still-frame ActFrame immutable and independently hashable.
5. Add lens/sensor/distortion and exposure metadata to camera v3 with an
   explicit migration from v2.
6. Add golden-image/perceptual regressions for clean POV and plan plates across
   Windows/Linux; keep the 61 numerical/kernel parity tests.
7. Build a deliberate migration command for legacy projects: report missing
   floorplans or intent, require operator approval for any newly authored
   geometry, then regenerate constructs/acts/prompts. Never silently rewrite a
   historical benchmark.
8. Cache renders by `(construct_hash, intent_hash, renderer_version)` and
   parallelize independent frames in-process once deterministic ordering and
   memory limits are measured.
