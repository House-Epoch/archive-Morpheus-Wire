# WorldForm port provenance

Source repository:

`C:\Users\Nikoles\Documents\0.Blackbox\0.creation_engine\MapCog.ai-prefix-form`

Ported into Morpheuse as an **in-process** package under
`pipeline/spatial/worldform/` on 2026-07-12.

## Included

| Module | Role |
|--------|------|
| `worldform.py` | Parse / plan / compile / primer |
| `worldform_catalog.py` | Pinned plate/static/actor/camera registry |
| `form/*` | modular_building, terrain, road_parcel, microform, symbols |
| `form_agent.py` / `form_emit.py` | Symbolic emit path (command-only) |
| `default_cameras.py` | Orbit recipes |
| `render_policy.py` | Render budgets |
| `envelopes.py` | Cut machine envelopes (`spatial_cmd_result/v1`) |
| `adapters/geometry_index.py` | geometry_index + mesh_index + symbol_bindings |

## Import rewrite

`directional_engine.*` → `pipeline.spatial.native3d.*`

## Excluded (streamlined)

- `mapcog_service` HTTP API
- `mapcog_delivery` SPA / viewer HTML product
- Full `construct_world` architect + city enrichment cascade (replaced by slim stub)
- `measure.py` product measurement pack
- `worldagent` / `worldloom` orchestration agents

## Doctrine

Symbols point to **geometry and meshes** when each applies. Public ops return
cut envelopes only (hashes + indices), never worldgraph dumps or mesh buffers.
