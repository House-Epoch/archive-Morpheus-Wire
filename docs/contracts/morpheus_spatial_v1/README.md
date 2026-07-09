# MapCog ↔ Morpheus spatial contract fixtures (v1)

Authoritative prose: MapCog `docs/MAPCOG_MORPHEUS_API_SPEC.md`.

These JSON files are the **shared golden vectors** for:

1. Morpheus client builders / parsers (`pipeline/spatial/`)
2. MapCog route handlers (Railway service)
3. CI on both sides (gap **G-H3**)

## Endpoints covered

| File pair | HTTP |
|---|---|
| `scope_scene_*` | `POST /v1/scope/scene` (Gate A) |
| `worlds_build_*` | `POST /v1/worlds/build` (Gate B) |
| `acts_place_*` | `POST /v1/acts/place` |
| `acts_camera_*` | `POST /v1/acts/camera` |
| `health_response` | `GET /health` |
| `error_camera_in_place` | place validation 422 |

## Invariants encoded in fixtures

- Place request has **no** cameras / `kind: camera` items.
- Build response maps every location id into `construct_ref_map` or `unmapped_location_ids`.
- Scope response `status` is `"draft"` (must not look like a world pin).
- Camera response includes frame stamps + previs URL or base64 placeholders.
- Errors use envelope: `ok=false`, `code`, `error_class`, `where.route`.
