# morpheus_spatial_v1 — versioning rule

**Owner:** morpheuse-wire (Q-G locked)  
**Gap:** G-H3  

## Rule

| Change | Action |
|---|---|
| Additive optional fields | Stay in `v1`; update fixtures + both-repo consumers |
| Breaking rename / required field / semantic flip | New folder `morpheus_spatial_v2/`; freeze `v1` |
| Deprecate v1 | Keep fixtures forever for dual-read period; MapCog may still serve v1 |

## Paths

```text
docs/contracts/morpheus_spatial_v1/
  VERSIONING.md          ← this file
  README.md
  health_response.json
  scope_scene_request.json
  scope_scene_response.json
  worlds_build_request.json
  worlds_build_response.json
  acts_place_request.json
  acts_place_response.json
  acts_camera_request.json
  acts_camera_response.json
  error_camera_in_place.json
```

## Validation

Morpheus: `tests/test_spatial_contracts_g_h3.py` loads every fixture and runs
`pipeline.spatial.contracts_v1.validate_fixture`.

MapCog: copy or subtree this directory; CI must load the same JSON filenames.
Do **not** fork field names silently — open a PR on morpheuse-wire first.
