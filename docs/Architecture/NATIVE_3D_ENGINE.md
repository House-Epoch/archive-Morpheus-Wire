# Native 3D Engine Contract

The production spatial runtime is the packaged, in-process `native3d` engine.
It is selected through `pipeline.spatial` and does not require a MapCog HTTP
service, a sibling checkout, Node, Chromium, or IPC for the production path.

## Ownership

- Phase 2 authors the explicit world, geometry, camera, and visible-entity
  placement facts.
- Phase 3 compiles the content-addressed `LocationConstruct` and `ActFrame`.
- Phase 4 renders location and entity reference assets with construct lineage.
- Phase 5 uses the verified clean point-of-view artifact as its spatial
  generation reference.

Camera roles and spatial placement are mechanical outputs. Agents may author
world and beat facts, but they must not invent camera geometry during ACTS or
replace verified native handoff artifacts with inferred text.

## Failure behavior

Required native-3D mode fails closed when the packaged engine, construct,
ActFrame, grounding evidence, or content hash is unavailable or invalid.
Optional observability and review plates may degrade without blocking the
pipeline, but a missing required spatial handoff must remain visible as a
failed quality gate.

The active implementation and validation surface is under
`pipeline/spatial/`, `pipeline/graph/`, and `tests/test_native3d_contracts.py`.
The graph-v5 pipeline contract remains the source of phase ordering and gate
ownership.
