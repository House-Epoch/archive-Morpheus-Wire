# SpatialLang (`spx`) — Complete Engine, CLI, Declarative MCP & Dual-Viewport Usage Guide

**SpatialLang (`spx`)** is a hierarchical **2D-to-3D Spatial Scene-Graph & World-Building Engine** implementing all 15 sections of `docs/MASTER_PLAN.md`:
- **Agent-First 2D Authoring Engine**: Agents author scenes as a **Hierarchical 2D Spatial Canvas** (like a multi-page Figma document with nested scopes, `fill`/`stroke` frames, enum-typed stickers, affordance sockets, smart repeaters, prefabs, and timelines) where **Y is depth (North-to-South)** and **Z is a discrete property badge (`heightZ`, `elevationZ`, `z`)**.
- **Deterministic 3D Hydration Compiler & Live Renderer**: A deterministic compiler (`src/core/compiler3d.ts` + `src/web/hydration3D.ts`) extrudes walls (`stroke`), deduplicates co-linear shared partitions, carves portals, projects vertical connectors across building levels, generates ceiling light grids, synthesizes 1-pixel PCG zones with Hero Exclusion Masks, solves multi-effector IK poses (`0.90m` reach & two-actor midpoint handshakes), and exports **Three.js JSON (`.hydrate.json`)**, **glTF 2.0 (`.gltf`)**, and **OpenUSD (`.usda`)**.
- **Self-Describing Model Context Protocol (MCP) Server**: Any AI agent connecting to `spx-mcp` immediately receives the full `SpatialLang` operating manual via MCP `instructions`, **6 live MCP Resources** (`spatial://guide/master-manual`, `spatial://registry/stickers`, `spatial://registry/materials-and-zones`, `spatial://registry/prefabs`, `spatial://state/ledger`, `spatial://scope/...`), **4 workflow MCP Prompts**, and **23 declarative MCP tools**.

---

## 1. Quick Start

```bash
# Install dependencies
npm install

# Start the Dual-Viewport Web Studio (2D Figma Canvas + 3D Unreal Viewport)
npm run dev

# Build TypeScript CLI/MCP + Web Production Bundle
npm run build

# Run the 12-test Vitest suite (Parser, Linter, 4D Collisions, Seam Solver, BOM, Pathfinding, 3D Hydration)
npm test
```

---

## 2. The Disjoint Vocabulary Law

To prevent agent hallucination, SpatialLang enforces strict noun separation across 4 orthogonal concepts:
1. **`<Scope>` (`spx scope` / `spatial_scope`)**: A bounded 2D canvas / viewport page (`/world`, `/world/plaza_hotel`, `/world/plaza_hotel/f1`, `/world/plaza_hotel/f1/office`).
2. **`<Route>`**: Static physical circulation surfaces in the world (`ASPHALT_STREET`, `PEDESTRIAN_SIDEWALK`, `DIRT_TRAIL`, `INTERIOR_HALLWAY`).
3. **`<Pathing>` (`spx pathing` / `spatial_pathing`)**: Dynamic actor movement trajectories & A* waypoint curves over time (`PREFER_ROUTES`, `STRICT_ROUTE`, `OFF_ROUTE_DIRECT`).
4. **`Level` (`spx level` / `spatial_level`) vs. `Layer` (`L0`–`L6`)**:
   - **Level**: Vertical building floor story (`level={1}`, `level={2}`, `level={-1}`).
   - **Layer (`L0`–`L6`)**: Semantic drawing stack inside a single 2D canvas:
     - `L0 TERRAIN_BIOME`: `<World>`, `<Environment>`, `<Region>`, `<WorldEdge>`
     - `L1 ZONING_PCG`: `<Zone>` (1px zero-fill PCG bounding volumes), `<BrushRegion>`
     - `L2 ROUTES_INFRA`: `<Route>` / `<Spline>` (with `repeatStickers`)
     - `L3 SHELL_STRUCT`: `<Building>`, `<Floor>`, `<Frame>`, `<Portal>`, `<VerticalConnector>`, `<VerticalLanding>`
     - `L4 STICKERS_PROPS`: `<Sticker>`, `<UsePrefab>`, `<Repeat>`, `<LinearArray>`, `<GridArray>`
     - `L5 LIFE_ACTORS`: `<Actor>`, `<Pose>`, `<Timeline>`, `<Track>`, `<Pathing>`, `<CameraTrack>`
     - `L6 CEILING_ATMOS`: `<Pin>`, `ceiling={{...}}`, `<LayerVariant>`

---

## 3. Complete CLI (`spx`) & MCP Tool Reference (23 Operations)

Every CLI subcommand has a 1-to-1 declarative MCP tool counterpart with identical semantics and perception bundle output:

| CLI Command (`spx ...`) | MCP Tool Name | Description |
| :--- | :--- | :--- |
| `spx guide [topic]` | `spatial_guide` | Returns the Declarative Agent Operating Manual (`all`, `jsx`, `stickers`, `materials`, `loop`, `tools`). |
| `spx scope <target>` | `spatial_scope` | Opens a scope (`/world`, `..`, or `#id`) and returns the Multimodal Perception Bundle (JSX + ASCII + PNG + Lint). |
| `spx next` | `spatial_next` | Auto-advances to the next `EMPTY` or `ACTIVE` child scope in breadth-first order. |
| `spx apply '<jsx>'` | `spatial_apply` | Parses & merges (or `--mode replace`) JSX components, runs Cross-Layer Seam 1 cascading, projects `<VerticalLanding>`s, and runs the 5-Pass + 4D Linter. |
| `spx batch '<jsx>'` | `spatial_batch` | Applies multiple JSX tags atomically in a single turn (`<Batch>...</Batch>`). |
| `spx stamp <TYPE> --at x,y` | `spatial_stamp` | Fast-path single `<Sticker>` placement with grid-snapping, `z` stacking, and `facing`. |
| `spx rm <id>` | `spatial_rm` | Removes any entity (`Region`, `Zone`, `Route`, `Frame`, `Portal`, `Sticker`, `Actor`, `Pin`, `Timeline`) by ID. |
| `spx edge <from> <to>` | `spatial_edge` | Declares an L0 `<WorldEdge>` boundary (`ACCESSIBLE`, `INACCESSIBLE`, `CHOKEPOINT`) between Voronoi regions. |
| `spx autofill` | `spatial_autofill` | Auto-generates default `ACCESSIBLE` `<WorldEdge>` declarations for all undeclared adjacent L0 region borders. |
| `spx scaffold <bldg>` | `spatial_scaffold` | Scaffolds a multi-floor building (`--floors`, `--Floor1`, `--Floor2`, `--stairs`, `--elevator`) and projects landings. |
| `spx prefab <action>` | `spatial_prefab` | Lists built-in prefabs (`standard_hotel_suite`, `bathroom_compact`, `executive_office`, `kitchen_galley`) or stamps `<UsePrefab>` with `mirror="X\|Y"`. |
| `spx level <action>` | `spatial_level` | Lists, adds, or clones vertical floors (`list`, `add`, `clone --from 1 --to 3`) while preserving vertical shafts. |
| `spx pathing <from> <to>` | `spatial_pathing` | Computes 2D/3D A* pathfinding across scopes, portals, and stairs (`PREFER_ROUTES`, `STRICT_ROUTE`, `OFF_ROUTE_DIRECT`). |
| `spx calc [scope]` | `spatial_calc` | Computes the exact Bill of Materials (BOM): floor `m²` by material, wall linear `m`, sticker counts, and light fixtures. |
| `spx hydrate [scope]` | `spatial_hydrate` | Compiles the 2D scope into a 3D Hydration Package and exports `threejs_json` (`.hydrate.json`), `gltf` (`.gltf`), `usd` (`.usda`), or `svg_blueprint`. |
| `spx preview-anim [scope]` | `spatial_preview_anim` | Renders a 2×2 **4-Beat Animation Contact Sheet PNG** (`t = 0%, 33%, 66%, 100%`) with ghost trails and collision markers. |
| `spx variant <action>` | `spatial_variant` | Lists, saves, or switches named `<LayerVariant>` states (`day_shift`, `crime_scene_aftermath`) over shared L3 walls. |
| `spx close` | `spatial_close` | Validates the active scope (`0` lint errors required), marks it `COMMITTED`, and pops back to the parent scope. |
| `spx status` | `spatial_status` | Returns the global Scope Ledger table (`EMPTY` / `ACTIVE` / `COMMITTED`), pending Scope Prompts, and revision count. |
| `spx snapshot [label]` | `spatial_snapshot` | Saves a named revision snapshot into `.spatial/state.json`. |
| `spx rollback [revId]` | `spatial_rollback` | Rolls back the entire multi-scope world state to a prior revision. |
| `spx lock <id>` / `unlock` | `spatial_lock` | Locks or unlocks a scope or individual entity ID against agent overwrite. |
| `spx queue <action>` | `spatial_queue` | Lists, adds, fulfills, or deletes user-drawn **Scope Prompts** from the 2D/3D viewport queue. |

---

## 4. Declarative MCP Server Onboarding (`spx-mcp`)

Start the stdio MCP server for Claude Desktop, Cursor, Windsurf, or any MCP client:

```json
{
  "mcpServers": {
    "spatiallang": {
      "command": "npx",
      "args": ["tsx", "d:/Luna Portal/Repos/House-Epoch/SpatialLang/src/mcp.ts"]
    }
  }
}
```

### Exposed MCP Resources
- `spatial://guide/master-manual` — Complete Declarative Agent Operating Manual & JSX grammar
- `spatial://registry/stickers` — All 48+ Sticker definitions with `w/d/h`, `shape3d`, `clearance`, and affordance `sockets`
- `spatial://registry/materials-and-zones` — All Floor/Wall materials, Biomes, and 1-Pixel PCG Zone definitions
- `spatial://registry/prefabs` — Built-in reusable `<UsePrefab>` room templates
- `spatial://state/ledger` — Live Scope Ledger, active scope, and pending Scope Prompts queue
- `spatial://scope/{scopePath}` — Live scoped JSX + ASCII blueprint for any scope

### Exposed MCP Prompts
- `spatial_agent_quickstart` — Onboards any agent with the 4-phase SpatialLang workflow and current world status
- `spatial_fulfill_queue` — Instructs an agent to inspect and fulfill all pending user Scope Prompts
- `spatial_build_multiplex` — Step-by-step recipe for scaffolding a multi-story building with vertical connectors
- `spatial_choreograph_animation` — Recipe for authoring `<Actor>`, `<Pose>`, and `<Timeline>` tracks with 4-beat previewing
