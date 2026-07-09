# MapCog ↔ Morpheus contract (v1)

**Authoritative implementable API for MapCog service:**

`C:\Users\Nikoles\Documents\0.Blackbox\0.creation_engine\MapCog.ai\docs\MAPCOG_MORPHEUS_API_SPEC.md`

(Relative from this monorepo sibling: `../../0.creation_engine/MapCog.ai/docs/MAPCOG_MORPHEUS_API_SPEC.md`)

That document is what MapCog agents should implement against: routes, request/response JSON, error codes, auth, multi-tenant rules, and locked soft-fail/storage decisions.

**Fixtures landed (G-H3):** `docs/contracts/morpheus_spatial_v1/`

```text
docs/contracts/morpheus_spatial_v1/
  VERSIONING.md
  README.md
  health_response.json
  scope_scene_request.json / scope_scene_response.json
  worlds_build_request.json / worlds_build_response.json
  acts_place_request.json / acts_place_response.json
  acts_camera_request.json / acts_camera_response.json
  error_camera_in_place.json
```

Morpheus validates via `pipeline/spatial/contracts_v1.py` and
`tests/test_spatial_contracts_g_h3.py`. MapCog CI should load the same
directory (copy or subtree). Breaking changes → `morpheus_spatial_v2/`.
