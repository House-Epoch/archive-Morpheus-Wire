# SpatialLang vendor pin

- Source checkout: `0.creation_engine/SpatialLang`
- Source commit: `d4753157b85e6f606fdcca27178fee2d31f6e2af`
- Design/profile version: `3.8.0`
- Wire revision: `0.1.1`
- Registry SHA-256: `0dce98c677ccea1a44a053a18bcf75937b260a5c7e182b136b2fde6a9ce8119e`
- BUILD prompt SHA-256: `a3c1566136e12e94a49d6dcde28e17f4b4d10d8984d6c6566ef7cbfd38a4851f`
- ACTS prompt SHA-256: `c9d357328d0fe083ad0465a2fef35eed8f6086234c68aeecd40d9b5e930195aa`

Vendored content includes the published processor source, specifications,
registry staging valve, and prompt generators. Morpheus Wire executes through
the in-process Python boundary in this package; it does not launch a MapCog
service, Node sidecar, or sibling-repository runtime.

Generated prompt files are copied to `agent_prompts/spatial3d/` and remain
build artifacts. Do not hand-edit them.
