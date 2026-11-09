# Build Brief — SpatialLang v0 (Phases 1–3)

Read `README.md` first; it is the product definition. This brief scopes the first build.

## Goal
A working TypeScript engine an AI agent can drive via **`spx` CLI** and an **MCP stdio server** (identical commands, one core) to build a multi-level map in 2D JSX, receiving a perception bundle after every call.

## Hard rules
- Node 26, TypeScript, ESM, npm. Tests with vitest. No game engine.
- One core `SpatialRuntime` class; `src/cli.ts` (commander) and `src/mcp.ts` (@modelcontextprotocol/sdk, stdio) are thin adapters with 1:1 command parity.
- Vocabulary is law: **Scope** = zoom/page hierarchy, **Route** = physical circulation surface (streets, sidewalks, hallways), **Pathing** = animation movement. **Level** = floor, **Layer** = L0–L6. Never mix.
- Coordinates: X right, Y down (2D depth), Z = height only (via `scale3d` / `elevationZ`). Units meters. Structural snap 0.25 m.
- Every scope has local (0,0). Scope ids are paths: `/world`, `/world/hotel/f1`, `/world/hotel/f1/lobby`.
- State on disk under `<project>/.spatial/`: one `.spatial.jsx` file per page scope (world, building shell, each floor) + `state.json` (cursor, scope stack, ledger) + revision ring buffer for `snapshot`/`rollback`. Files must be git-diffable and round-trip (parse → serialize stable).
- Parse JSX with a real parser (e.g. @babel/parser) into an AST of elements with props; merge by `id`.

## Phase 1 — schema + perception renderer
Components (props validated with zod): `World(baseBiome,w,d)`, `Region`, `WorldEdge(from,to,access,barrier,corridor)`, `Zone(shape,zoneType,pcg)`, `Route(kind,points,width)`, `Building(levels,x,y,w,d,entryPortals)`, `Floor(level,w,d,heightZ,fill,stroke)`, `Frame(x,y,w,d,fill,stroke,strokeMeta,portals,ceiling,enclosure)`, `Portal(stitchId,edge,offset,width,type,connectsTo)`, `VerticalConnector(type,x,y,w,d,fromLevel,toLevel)`, `Sticker(type,x,y,facing,snap,stack,relations,meta)`, `Actor` + `Pose`, `Pin`, `Timeline/Track/Pathing` (schema only in v0).
Sticker registry: JSON with ≥25 enums across PLUMBING_, KITCHEN_, FURN_, STRUCT_, ACTOR_, EXT_, DECOR_ with default footprint, `scale3d`, `shape3d`, physics mode, clearance halo, sockets (e.g. FURN_CHAIR seat_0 z 0.45; FURN_SOFA_3SEAT seat_left/center/right; FURN_BED_QUEEN sleep_left/right z 0.55; PLUMBING_BATHTUB basin_recline z 0.12), and `CUSTOM` escape hatch.
Perception bundle for a scope:
1. Scoped JSX (active node + direct children; deeper collapsed to self-closing).
2. ASCII grid with coordinate rulers and a legend (`#` wall, `.` floor, `+` door, `@` person, sticker letters, `[@]` seated).
3. PNG: render scope to SVG via React `renderToStaticMarkup`, rasterize with `@resvg/resvg-js`; numbered grid lines, id labels, halos dashed, zones as 1-px zero-fill outlines. CLI writes `.spatial/snapshots/<scope>.png` and prints the path; MCP returns a base64 image content block.
4. Manifest JSON: scope, scope_stack, available components at this zoom, entities in view with bounds, telemetry (area m², % occupied), lint results, and `completion_ledger` (pending empty scopes, unresolved world edges, broken portals/connectors, ready_for_final_hydrate).
Verbosity: `full` on scope/open, `delta` on mutations.

## Phase 2 — commands (CLI ↔ MCP)
`scope`, `open`/`next`, `apply --jsx|--file [--mode merge|replace]`, `stamp`, `rm`, `edge`, `scaffold (home|multiplex)`, `close` (refuses if lint errors; marks COMMITTED; pops), `status`, `snapshot`, `rollback`, `lock`. Every command returns the perception bundle (implicit GET). `--json` flag for machine output. `--active-layer` / `--context-layers` filters.
`VerticalConnector` on level n auto-projects a locked `VerticalLanding` on level `toLevel`.

## Phase 3 — linter
Overlap of physical footprints (respecting `stack`/relations/sockets), clearance-halo intrusion (incl. door swing), out of bounds, unreachable frames (flood fill from entry portals through portals/connectors), unlinked stitchIds, undeclared adjacent region borders (UNDECLARED), reach > 0.9 m for Pose hand ops.

## Done means
- `npm test` green with tests for parse round-trip, merge-by-id, each lint rule, landing projection, CLI and MCP parity (same input → same manifest).
- `examples/hotel/` built by a scripted run of `spx` commands: world with 2 regions + WorldEdge, a 2-floor hotel with lobby, stairs, one furnished room with a seated actor. Commit its PNG snapshots.
- `docs/USAGE.md` with CLI + MCP config snippet (Claude Code `claude mcp add`).
- Commit in small logical commits with clear messages; push to `origin main`. Never force-push. Do not touch files outside this repo.
- Finish by writing `docs/BUILD_REPORT.md`: what works, test count, what is stubbed, next phase.

## Source of truth
`docs/MASTER_PLAN.md` is the full verbatim plan (15 sections). This brief scopes v0; where they differ on detail, the master plan wins, and later master-plan sections win over earlier ones.
