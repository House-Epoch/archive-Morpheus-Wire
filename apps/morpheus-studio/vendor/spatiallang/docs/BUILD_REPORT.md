# SpatialLang (`spx`) — Full-Operation Backend, 2D Engine, 3D Compiler, CLI & Declarative MCP Build Report

## 1. Architecture & Master Plan Implementation Summary

All **15 Sections** of `docs/MASTER_PLAN.md` are implemented and verified across the shared TypeScript engine (`src/core/`), CLI (`src/cli.ts`), Declarative MCP Server (`src/mcp.ts`), and Dual-Viewport Web Studio (`src/web/`):

### 1.1 Complete 2D Library & JSX Grammar (`src/core/registry.ts`, `src/core/schema.ts`, `src/core/parser.ts`)
- **7-Layer Drawing Stack (`L0`–`L6`)** with **Seam 2 Stencil Elevation Hierarchy**:
  - `L0 TERRAIN_BIOME` (`0.00m`): `<World>`, `<Environment>`, `<Region>`, `<WorldEdge>`
  - `L1 ZONING_PCG` (`0.005m`): `<Zone>` (1px zero-fill bounding volumes triggering 3D PCG with Hero Exclusion Masks), `<BrushRegion>`
  - `L2 ROUTES_INFRA` (`0.02m`): `<Route>` / `<Spline>` (with `repeatStickers` along curves)
  - `L3 SHELL_STRUCT` (`0.15m`): `<Building>`, `<Floor>`, `<Frame>` (`fill`, `stroke`, `strokeAlign`, `ceiling`, `enclosure`, `foundation`), `<Portal>`, `<VerticalConnector>`, auto-projected `<VerticalLanding>`
  - `L4 STICKERS_PROPS` (`0.15m + z`): 48+ enum-typed `<Sticker>` definitions across 9 categories (`PLUMBING_`, `KITCHEN_`, `FURN_`, `STRUCT_`, `TECH_`, `DECOR_`, `ITEM_`, `EXT_`, `ACTOR_`, `CUSTOM`), `<UsePrefab>` (with `mirror="X|Y"` & `overrides`), `<Repeat>`, `<LinearArray>`, `<GridArray>`, `childrenRepeat`, and `articulation`
  - `L5 LIFE_ACTORS` (`0.15m + z`): `<Actor>`, `<Pose>` (multi-effector IK + two-actor handshake midpoint solver), `<Timeline>`, `<Track>`, `<Pathing>`, `<CameraTrack>`
  - `L6 CEILING_ATMOS` (`2.80m`): `<Pin>`, `ceiling` auto-light grids, `<LayerVariant>`
- **Cross-Layer Seam Solver**:
  - **Seam 1 (Transform Cascade)**: Shifting an `L3 <Frame>` wall automatically cascades `(dx, dy)` to wall-attached `L4 <Sticker>` props (`attachedWall`) and docked `L5 <Actor>` characters.
  - **Seam 2 (Stencil Elevation Hierarchy)**: Deterministic vertical offset hierarchy prevents co-planar Z-fighting.
  - **Seam 3 (Cross-Layer Pathing Collision)**: Flags `CROSS_LAYER_PATH_BLOCKED` when an `L5 <Track>` or `<Pathing>` trajectory intersects an `L3` wall or `L4` static prop.
  - **Seam 4 (`<LayerVariant>`)**: Switches named L4/L5 furnishing and story states over shared L3 architecture via `spx variant` / `spatial_variant`.

### 1.2 5-Pass Spatial Linter, 4D Temporal Collision Linter, Pathfinding & BOM (`src/core/linter.ts`)
- **Pass 1**: `OUT_OF_BOUNDS` check against scope canvas `(w, d)`.
- **Pass 2**: `PHYSICAL_OVERLAP` 2.5D AABB collision check (exempting intentional `stackedOn` / `tuckedUnder` / `sitting_on` relations).
- **Pass 3**: `HALO_INTRUSION` clearance & door swing arc check (including dynamic articulated door sweep expansion when `articulationAngle > 0`).
- **Pass 4**: `UNREACHABLE_FRAME` connectivity graph check across portals and stairs, plus `UNDECLARED_WORLD_EDGE` border check on `L0 /world`.
- **Pass 5**: `IK_REACH_EXCEEDED` (`0.90m` max arm reach from seated/standing pelvis) and `MISSING_SOCKET_TARGET`.
- **Pass 6 (4D Space-Time Linter)**: Samples `<Timeline>` tracks at `250ms` intervals to flag actor-to-actor `TEMPORAL_COLLISION` (`< 0.55m` separation) and `CROSS_LAYER_PATH_BLOCKED`.
- **Multi-Scope A* Pathfinding (`computeMultiScopePath`)**: Solves shortest paths within a scope or across stitched portals and `<VerticalConnector>` stairs (`PREFER_ROUTES`, `STRICT_ROUTE`, `OFF_ROUTE_DIRECT`).
- **Bill of Materials (`calculateScopeBOM`)**: Computes exact floor `m²` per material, wall linear `m` (minus portal cutouts), sticker counts, and ceiling light fixture counts.

### 1.3 Full 3D Hydration Compiler & Exporters (`src/core/compiler3d.ts` & `src/web/hydration3D.ts`)
- **Co-Linear Shared Wall Deduplication**: Merges overlapping interior walls between adjacent `<Frame>` rooms into a single partition and unions their portal cutouts.
- **PCG Zone Synthesis with Hero Exclusion Masks**: Generates procedural city blocks, parking stalls/sedans, pine forests, or cubicle clusters inside 1px `<Zone>` bounds while carving out `1.5m` exclusion buffers around explicit `L3`/`L4` hero assets.
- **Multi-Format 3D Export**:
  - `threejs_json` (`.hydrate.json`)
  - `gltf` (Embedded glTF 2.0 `.gltf` with triangle meshes for floors, deduplicated walls, stickers, and actors)
  - `usd` / `usda` (ASCII OpenUSD `.usda` stage with `Xform`, `Cube`, and `Material` prims)
  - `svg_blueprint` (`.svg` vector blueprint)

### 1.4 Declarative MCP Server & CLI (`src/mcp.ts`, `src/cli.ts`, `src/core/guide.ts`)
- **23 Parity Tools** across CLI (`spx`) and MCP (`spatial_*`).
- **Self-Describing MCP Onboarding**: Server-level `instructions`, 6 MCP Resources (`spatial://guide/master-manual`, `spatial://registry/stickers`, `spatial://registry/materials-and-zones`, `spatial://registry/prefabs`, `spatial://state/ledger`, `spatial://scope/{scopePath}`), and 4 MCP Prompts (`spatial_agent_quickstart`, `spatial_fulfill_queue`, `spatial_build_multiplex`, `spatial_choreograph_animation`).

## 2. Verification Results
- `npm run build` (`tsc -p tsconfig.build.json && vite build`): **0 errors**
- `npm test` (`vitest run`): **12 / 12 tests passed**
- `examples/hotel/`: Generated with all 5 scopes, PNG snapshots (`examples/hotel/snapshots/`), and 3D exports (`examples/hotel/exports/*.gltf`, `*.usda`, `*.hydrate.json`).
