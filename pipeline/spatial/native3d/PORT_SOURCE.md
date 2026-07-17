# Native 3D kernel provenance

The low-level geometry, world-graph, act-placement, and software-rendering
modules in this directory were factored from the sibling MapCog.ai repository
at commit `1d0424f530db229c817ce5950206a3a00fe822fe` on 2026-07-10.

2026-07-12 mapcog_v2 sync (prefix-form): expanded `vocab.STRUCT_SHAPES` (48
unique meshes), plus `geom_prefabs`, `camera_labels`, `interaction`, and
`world_vocab` refresh. Product API lives at `pipeline.spatial.spatial3d`.

Only deterministic, in-process Python modules are included. Service, HTTP,
database, CLI, and agent orchestration code are deliberately excluded. The
Morpheuse integration contracts and persistence pipeline remain native to this
repository.

Coordinate convention inherited by the kernel is XZ ground plane with Y up.
Morpheuse's canonical contract converts boundary data explicitly and records
the convention/version in every persisted construct and act-frame.

The port is maintained in-process under `pipeline/spatial/`; there is no
external re-sync helper.
