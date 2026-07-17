# SpatialLang vendor pin

- Source checkout: `C:\Users\Nikoles\Documents\0.Blackbox\0.creation_engine\SpatialLang`
- Source commit: `7e532914933fda0beb656d1480092c1c0178f9a2`
- Design/profile version: `3.8.0`
- Wire revision: `0.1.1`
- Registry SHA-256: `04b1faf4ff809215937765b33f1ea8df887d4bad4678f353097b2093991ddb61`
- BUILD prompt SHA-256: `29bd30de6a0074185b1d51a681e8f51514ea193ad91cb005c386af9168996f88`
- ACTS prompt SHA-256: `b6ed8e2d4c0c1f30cacc8742f890837489432207e21e422f95a3770ea34a8857`

Vendored content includes the complete non-frontend SpatialLang processor,
specifications, registry, conformance tooling, generated prompt artifacts,
fixtures, backend tests, and the named-cast mannequin asset used by backend
world/act operations. Browser UI assets, frontend tests, the standalone HTTP
server, and frontend-only dependencies are intentionally excluded. The
backend asset is retained under `assets/`, outside the removed `public/`
frontend tree.

Generated target-tokenizer certificates are also excluded. The default
`npm test` command uses `scripts/test-backend.mjs` to omit the two tests that
require those non-runtime evidence artifacts.

Morpheus Wire executes through the in-process Python boundary in this package;
it does not launch a MapCog service, Node sidecar, or sibling-repository
runtime. The JavaScript reference processor is retained for conformance and
library validation, while `src/render/cutaway-policy.mjs` carries the
renderer-independent policy needed by the server-safe soft renderer.

Generated prompt files are copied to `agent_prompts/spatial3d/` and remain
build artifacts. Do not hand-edit them.
