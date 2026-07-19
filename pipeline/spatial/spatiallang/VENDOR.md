# SpatialLang vendor pin

- Source submodule: `vendors/spatial_lang` (https://github.com/houseepoch/SpatialLang.git, branch `morpheus`)
- Source commit: `aeb07720603403ffcca0b09878a56cefcd79da4b`
- Design/profile version: `3.8.0`
- Wire revision: `0.1.1`
- Registry SHA-256: `04b1faf4ff809215937765b33f1ea8df887d4bad4678f353097b2093991ddb61`
- BUILD prompt SHA-256: `29bd30de6a0074185b1d51a681e8f51514ea193ad91cb005c386af9168996f88`
- ACTS prompt SHA-256: `b6ed8e2d4c0c1f30cacc8742f890837489432207e21e422f95a3770ea34a8857`

Hashes are SHA-256 over LF-normalized file content (CRLF folded to LF), equal
to hashing the git blob content of the text files. `core/vendor_pins.py`
applies the same rule when verifying this pin, and the terminal testbed
surfaces it through `python -m pipeline.testbed --doctor` and the per-run
`vendor lineage` evidence check.

The upstream repository is vendored as the git submodule `vendors/spatial_lang`
tracking the dedicated `morpheus` branch. The submodule commit must equal the
source commit above, and the three pinned artifacts (registry plus generated
BUILD/ACTS prompts) must stay byte-identical between the submodule and this
package. After a deliberate submodule update, run
`python scripts/sync_spatial_vendor.py --apply` to refresh the pinned
artifacts, the `agent_prompts/spatial3d/` copies, and this pin block. See
`docs/VENDORS.md` for the full update workflow.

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

Local adaptations: `src/render/softpng.mjs` and
`spec/v38-conformance-matrix.json` intentionally diverge from the upstream
commit (server-safe soft-renderer policy and the excluded tokenizer
certificate tests). Only the three pinned artifacts listed above are
byte-pinned; engine and renderer changes are ported by hand when the pin
advances.

Morpheus Wire executes through the in-process Python boundary in this package;
it does not launch a MapCog service, Node sidecar, or sibling-repository
runtime. The JavaScript reference processor is retained for conformance and
library validation, while `src/render/cutaway-policy.mjs` carries the
renderer-independent policy needed by the server-safe soft renderer.

Generated prompt files are copied to `agent_prompts/spatial3d/` and remain
build artifacts. Do not hand-edit them.
