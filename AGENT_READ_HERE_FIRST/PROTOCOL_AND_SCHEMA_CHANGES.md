# Protocol & Schema Changes

> **Priority 0 — Agents read this FIRST.**
>
> Tracks changes to protocols, schemas, external tool behaviors, CLI interfaces,
> and any other dependency that behaves differently from what agents might expect
> based on training data.

---

## 2026-05-30 — Sub-location DIRECTION VARIANTS (canonical, persisted, first-class)

### What it is
A `(sub)location`'s four cardinal directional views (`north | east | west | south`)
are now FIRST-CLASS, PERSISTED node state — `LocationDirectionVariant` records stored
on `LocationNode.direction_variants` / `SubLocationNode.direction_variants`
(`dict[facing -> LocationDirectionVariant]`). This mirrors the proven
`CastNode.state_variants` / `PropNode.state_variants` pointing pattern.

Each record's `media_path` is the canonical dissected cell
`locations/variants/{(sub)location_id}_{facing}.png` (via
`media.paths.location_variant_path`). It is the SAME image the directional 2x2 grid
tagger cuts — but recorded ON THE NODE so it is durable (survives the
asset unlink-after-sync) and addressable, instead of an ephemeral on-disk crop that
the resolver has to re-cut on demand.

### The full pointing contract (5 tiers — identical to cast/prop)
1. **STORE** — `node.direction_variants[facing] = LocationDirectionVariant(parent_node_id, state_tag=facing, media_path, image_path)` (`pipeline/graph/schema_support.py:LocationDirectionVariant`; field on `schema.py` LocationNode + SubLocationNode).
2. **CANONICAL PATH** — `media.paths.location_variant_path(location_id, facing)` (normalized via `safe_state_tag`). Single source of truth shared by writer + readers.
3. **POINT (per frame)** — `ReferenceImageCollector._resolve_location()` resolves the frame's `camera_facing` (directional-engine solve, else authored), then **prefers** `node.direction_variants[facing].media_path` over the ephemeral grid-cut lookup; records `CP_CARDINAL_LOCATION` with `note="persisted direction_variant"`. Falls through to the grid-cut chain when absent.
4. **PERSIST** — `pipeline.graph.runtime_state.mark_location_direction_variant_asset(graph, location_id, direction)` stamps the pointer. Called in Phase-4 (`pipeline/phases/phase_4_references.py::_build_directional_location_variants`) right after `extract_directional_location_variants` cuts the grid; the graph is then saved.
5. **SURFACE** — `web/workspace_entities.py::_build_location_directional_cells` prefers `direction_variants[facing].media_path` and marks the cell `available` when a record exists (so cloud/cold-pod cells stay visible). The studio Locations tab renders the dissected cells ALONE.

### How to use (for agents/devs)
- To get a frame's location reference image: it is resolved automatically by
  `_resolve_location` — do NOT hand-pick a path. The canonical tag is
  `location_variant_path((sub)location_id, facing)`.
- To (re)record a cardinal cell after generating/cutting it: call
  `mark_location_direction_variant_asset(graph, location_id, direction)` then save the
  graph. Never write `node.direction_variants` ad-hoc — go through the mark helper so
  the path stays canonical.
- ADDITIVE + FAIL-SAFE: graphs without `direction_variants` resolve exactly as before
  (deterministic grid-cut → default cardinal → grid composite → primary fallback).

### Upstream dependency (the distinct grids that feed this)
Distinct per-sub-location grids require per-sub floorplans. The Phase-2 set-designer
authors a floorplan per scene keyed to the scene's `location_id` (the sub); the
aggregation in `phase2_node_rep.py` now keys `floorplan_by_location` off the
set-designer payload's `location_id` (not the often-empty `scene.location`), and
`parser/core.py::_attach_location_floorplans` attaches floorplans to SUB-location
nodes too. Without those, sub-locations have no geometry and their grids/cells
collapse to the parent room.

### Files
- `pipeline/graph/schema_support.py` — `LocationDirectionVariant`
- `pipeline/graph/schema.py` — `direction_variants` on LocationNode + SubLocationNode
- `pipeline/graph/runtime_state.py` — `mark_location_direction_variant_asset`
- `pipeline/phases/phase_4_references.py` — persist after cut
- `pipeline/graph/reference_collector.py::_resolve_location` — prefer persisted pointer
- `web/workspace_entities.py` — surface persisted cells
- `media/paths.py::location_variant_path` — canonical tag (since commit 226039f)
