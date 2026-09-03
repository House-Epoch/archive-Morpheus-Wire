---
tags: [type/decision, project/morpheus-wire, project/spatiallang, status/ratified]
status: ratified
date: 2026-09-03
supersedes: Creation Engine vault "Decision — SpatialLang is optional branch lane" (2026-08)
---
# ADR-007 SpatialLang lane removed from Morpheus

## Decision

The SpatialLang / native3d previz lane is removed from the Morpheus Wire
runtime: the inline `pipeline/spatial/spatiallang` copy, `worldform`,
`spatial3d`, the unreachable `native3d` modules, floorplan/directional camera
bridges, the `vendors/spatial_lang` submodule and its pin checks. Location
references use the descriptive multi-view grid path that production has always
run with `MORPHEUSWIRE_PREFERRED_SPATIAL=0`.

## Context

The lane was 41 k lines, default-off in the image and in CI, and its only live
tethers were flag-guarded branches inside the location grid handler, the
sidecar's internal generation and the retired ensemble engine. SpatialLang
remains its own product in its own repository.

## Consequences

- `MORPHEUSWIRE_PREFERRED_SPATIAL`, `_SPATIAL_BACKEND`, `_NATIVE3D_REQUIRED`,
  `_FRAME_SPATIAL_REFERENCE`, `_REQUIRE_FRAME_SPATIAL_REFERENCE`,
  `_FRAME_BLOCKING_REFERENCE`, `_SCENE_CONSTRUCTION_MODE`, `_MAPCOG_*` are
  dead and removed from the Dockerfile and Railway (WP-2).
- Reintroducing 3D grounding later is a vendor integration through Story
  Atom's package leaves, not a Morpheus-side engine.

Related: [[Media Layer]] · [[Deletion Ledger]]
