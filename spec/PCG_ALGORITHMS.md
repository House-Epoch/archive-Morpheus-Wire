# SpatialLang 0.1.1 PCG algorithms (published)

Status: **normative for SpatialLang wire 0.1.1**  
Implements MCG-GATE-05 / ND-005 / ND-006 / ND-007.

## PRNG — SpatialLangPRNG-0.1.1

| Item | Value |
|---|---|
| ID | `SpatialLangPRNG-0.1.1` |
| Module | `src/pcg/prng.mjs` |
| Stream | Mulberry-style 32-bit → `[0,1)` via `seeded(seed)` |
| Derive | `deriveSeed(parent, ...salts)` = chained FNV-1a style `hash32` |
| Rule | Identical seeds MUST yield identical float sequences across platforms |

## Building solver — `bld()`

Module: `src/pcg/building.mjs` · contract: `spec/rule-contracts.json` → `bld`

1. Resolve story totals per **ND-001** (`^N` / `story=` total above-ground; `vN` basements).
2. Emit shell AABB, per-floor room modules, exterior walls, doors, hallways, stairs.
3. Room-type mix from call parameters (`rm`, `kit`, `liv`, `bath=auto`, …).
4. `*` autofill places furniture with affordances on room anchors.
5. Generated IDs: stable ordinals under rule root (`ruleId` + `stableOrdinal`); independent of JS object key order.

### Interior metric contract — `spatiallang.interior.anchor-first.0.2.0`

- One world/runtime unit is exactly one meter. Entity positions are base centers; primitive positions are geometric centers.
- Default room wall-center envelope: `4.5 m × 4.5 m`; 150 mm walls yield a `4.35 m × 4.35 m` clear envelope (`18.9225 m²`).
- The 250 mm placement grid exposes a `4.25 m × 4.25 m` solver envelope, distinct from the architectural clear envelope.
- Hallways are `1.2 m` wide and use at most two room columns. Multi-level plans reserve aligned stair cores, `1.2 m` landings, and `2.5 m` stair runs before furnishing.
- Adjacent rooms share one physical partition with two-sided ownership metadata; door/window apertures split the wall into non-overlapping frame pieces.

## Fence path solver

Module: `src/pcg/fence.mjs`

1. One related fence is one ordered open or closed path and one semantic/legend root.
2. Posts are deduplicated at joins and spaced no more than `2 m` apart.
3. Two rails follow each full 3D segment tangent; closed paths repeat no terminal post.
4. Explicit `~(@point ...)` controls preserve authored turns. Counted legacy fences resolve to one continuous run instead of scattered panels.

## Actor fidelity and facing

Module: `src/render/mesh-prototypes.mjs`

1. Named `C` cast use the `key-cast` body: 20 grounded parts with articulated limbs, hands, feet, eyes, and a projecting nose.
2. Background `X` extras retain the four-part `representative` body so crowds remain inexpensive.
3. Actor-local `+Z` is forward. Static `C`/`L` `face=` rotates the complete assembly yaw toward its target, making the nose and forward-projecting feet a visible direction cue.
4. Frozen `A` frames preserve `face=` as timeline metadata without letting the final frame globally overwrite the canonical body heading.
5. `D pro` replaces the representative extra geometry with the key-cast body when an extra becomes named and rewrites references to the promoted ID.
6. Both fidelity levels preserve the authored meter envelope and one semantic label per person.

## Settlement solver — `stl()`

Module: `src/pcg/city.mjs` · contract: `stl`

1. Reserve a deterministic context at least `1609.344 m × 1609.344 m` (one square mile) even when generated occupancy is sparse.
2. Derive independent seed streams for roads, density, parcels, buildings, infrastructure, terrain, and vegetation so one layer can evolve without reshuffling every other layer.
3. Select a rural branching, suburban organic, or warped urban-grid street grammar from `dn`; classify arterial, collector, and local corridors before placing parcels.
4. Sample a population-sensitive density field and land-cover plan. Barren zones, meadows, greenbelts, relief samples, rocks, and vegetation intentionally leave credible negative space.
5. Place houses (`hs`), towers (`sy`), and plazas (`pz`) on frontage parcels. Buildings face their roads, respect corridor clearance, and vary footprint, height, spacing, and clustering with population and density.
6. Add tiered infrastructure from population and road hierarchy while honoring authored overrides and disclosures.
7. Use district-correlated width, depth, and height profiles for houses (`hs`), towers (`sy`), and plazas (`pz`) so building massing is varied without losing density intent.
8. `morph=auto|rural|suburban|urban` selects the settlement street character; `auto` derives it from density without changing the requested primary stock.
9. `fill=0..3` controls a capped set of secondary `district-fill` building shells. Omitted `fill` is density-aware; low-density settlements stay sparse while dense settlements receive readable overview fabric. Fill uses `lod: far`, never replaces primary or disclosed `module` entities, and is capped at `72` entities.
10. Maintain a road-graph spine between clusters; tag road and plaza modules as `road` / `plaza`.
11. Derive child seeds with `deriveSeed(worldSeed, 'city', ordinal, kind)`.
12. Publish an **occupied-core focus envelope** (`context.occupiedCore`): the rotation-safe AABB of every placed primary and district-fill building plus a clamped `24–96 m` block margin. The compiler auto-maps it onto the settlement root as `focusCenterM` / `focusEnvelopeM`, and camera anchors frame that built extent — natural land cover, relief, vegetation, and mile-spanning corridors never inflate a settlement shot back to the reserved context.

## Path spline — `path()`

Module: `src/pcg/path.mjs`

1. Control points from explicit spline or deterministic `rd~token` / straight corridor.
2. **Catmull-Rom** sampling (`sampleSpline`) → `pathPoints` / `spline` on the road entity.
3. `anchor=rd` vs `anchor=geo` shifts corridor origin (lattice vs geo offset).
4. Geometry is deterministic for the same controls + seed + anchor.

## Settlement road graph extras

- Every generated road has a stable class, tier, width, path, and junction identity.
- Arterials establish the regional frame; collectors connect occupied bands; local roads branch only where the seeded density field warrants them.
- Frontage parcels are derived after corridors, preventing buildings from occupying road clearances.
- Identical world seed, statement ordinal, population, density, and authored counts produce identical geometry and metadata.

The legacy `city()` contract is materialized by `src/pcg/city-legacy.mjs`. Its expansion is deliberately frozen so existing canonical worlds and the independently certified Gate 4 fixture retain their exact solve; new population-led generation should use `stl(pop=N,dn=D)`.

## Precedence (default)

Machine-readable table: `src/world/precedence.mjs` (`PRECEDENCE_TABLE`).

1. Explicit `P` / `C` / `X` placements.
2. Rule expansions (`R`) in source order; local `anchor=` overrides placement origin.
3. Structural `L +` adjoin / `L |` separate (`src/world/structural.mjs`).
4. Materials `M`.
5. Deltas (`D`) last among mutations; tombstones never reuse IDs (**MCG305**).
6. Acts/cameras `A`/`K`.
7. Spatial queries `Q` after geometry finalization (shared spatial index).

## Generated ID rules

- Canonical source **preserves** `R` lines (ND-002); expansion lives in resolution manifest only.
- IDs are stable for fixed seed + registry + profile when author deltas do not tombstone them.
- Provenance fields: `origin`, `ruleId`, `stableOrdinal`, `semanticId`.
